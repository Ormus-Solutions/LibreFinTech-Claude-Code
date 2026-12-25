import hashlib
import hmac
import json
import os
import sqlite3
import sys
import tempfile
import threading
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import webhook_handler  # noqa: E402

SECRET = b"test_secret"
NOW = 1_700_000_000
TIMEOUT = 0.05  # seconds a connection waits for a lock in these tests


class FailingRollbackStore(webhook_handler.EventStore):
    """A store whose next ROLLBACK raises instead of rolling back."""

    fail_next_rollback = False

    def _rollback(self):
        if self.fail_next_rollback:
            self.fail_next_rollback = False
            raise sqlite3.OperationalError("disk I/O error")
        super()._rollback()


class WebhookHandlerTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = os.path.join(folder.name, "events.db")
        self.store = self.open_store()
        # A second connection, as another process has one: it reads what is
        # committed, and holds the locks in the lock tests.
        self.other = sqlite3.connect(
            self.path, timeout=TIMEOUT, isolation_level=None)
        self.addCleanup(self.other.close)
        self.other.execute("CREATE TABLE app (note TEXT)")
        self.seen = []

    def open_store(self, cls=webhook_handler.EventStore, path=None):
        store = cls(path or self.path, timeout=TIMEOUT)
        self.addCleanup(store.close)
        return store

    def apply(self, event, transaction):
        """The work of these tests: one row, written through the store."""
        self.seen.append(event)
        transaction.execute("INSERT INTO app VALUES (?)", (event["id"],))

    def deliver(self, event_id="evt_1", timestamp=None, signature=None,
                body=None, process=None, store=None):
        timestamp = str(NOW) if timestamp is None else timestamp
        if body is None:
            body = json.dumps({"id": event_id, "type": "payment.settled"})
            body = body.encode("utf-8")
        if signature is None:
            signature = webhook_handler.sign(SECRET, timestamp, body)
        return webhook_handler.handle(
            SECRET, store or self.store, timestamp, signature, body,
            process or self.apply, now=NOW)

    def recorded(self):
        rows = self.other.execute(
            "SELECT event_id FROM webhook_events ORDER BY event_id")
        return [row[0] for row in rows]

    def applied(self):
        rows = self.other.execute("SELECT note FROM app ORDER BY rowid")
        return [row[0] for row in rows]

    def assert_left_for_a_retry(self):
        """Nothing of evt_1 is committed, and its retry is processed once."""
        self.assertFalse(self.store._connection.in_transaction)
        self.assertEqual(self.recorded(), [])
        self.assertEqual(self.applied(), [])
        self.assertEqual(self.deliver(), (200, "processed"))
        self.assertEqual(self.deliver(), (200, "duplicate"))
        self.assertEqual(self.recorded(), ["evt_1"])
        self.assertEqual(self.applied(), ["evt_1"])

    def test_valid_signature_is_accepted(self):
        self.assertEqual(self.deliver(), (200, "processed"))
        self.assertEqual([event["id"] for event in self.seen], ["evt_1"])

    def test_bad_signature_is_refused(self):
        status, reason = self.deliver(signature="0" * 64)
        self.assertEqual((status, reason), (400, "bad signature"))
        self.assertEqual(self.seen, [])
        self.assertEqual(self.recorded(), [])

    def test_signature_from_another_secret_is_refused(self):
        timestamp = str(NOW)
        body = b'{"id": "evt_1"}'
        signature = webhook_handler.sign(b"other_secret", timestamp, body)
        status, reason = self.deliver(body=body, signature=signature)
        self.assertEqual((status, reason), (400, "bad signature"))

    def test_changed_body_is_refused(self):
        timestamp = str(NOW)
        signature = webhook_handler.sign(SECRET, timestamp, b'{"id": "evt_1"}')
        status, reason = self.deliver(
            body=b'{"id": "evt_2"}', signature=signature)
        self.assertEqual((status, reason), (400, "bad signature"))

    def test_non_ascii_signature_is_refused(self):
        status, reason = self.deliver(signature="\u00e9" * 64)
        self.assertEqual((status, reason), (400, "bad signature"))

    def test_signature_that_cannot_be_encoded_is_refused(self):
        # A lone surrogate, as a server that decodes headers with
        # surrogateescape passes it on.
        status, reason = self.deliver(signature="\udcff" * 64)
        self.assertEqual((status, reason), (400, "bad signature"))

    def test_signature_covers_the_timestamp_a_dot_and_the_body(self):
        body = b'{"id": "evt_1"}'
        self.assertEqual(
            webhook_handler.sign(SECRET, "1700000000", body),
            hmac.new(SECRET, b"1700000000." + body,
                     hashlib.sha256).hexdigest())

    def test_signature_with_another_timestamp_is_refused(self):
        # A captured delivery sent again under a fresh timestamp.
        body = b'{"id": "evt_1"}'
        captured = webhook_handler.sign(SECRET, str(NOW - 60), body)
        status, reason = self.deliver(
            timestamp=str(NOW), signature=captured, body=body)
        self.assertEqual((status, reason), (400, "bad signature"))
        self.assertEqual(self.seen, [])

    def test_missing_headers_are_refused(self):
        self.assertEqual(self.deliver(signature="")[0], 400)
        self.assertEqual(self.deliver(timestamp="")[0], 400)

    def test_stale_timestamp_is_refused(self):
        old = str(NOW - webhook_handler.TOLERANCE_SECONDS - 1)
        status, reason = self.deliver(timestamp=old)
        self.assertEqual((status, reason), (400, "stale timestamp"))
        self.assertEqual(self.seen, [])

    def test_timestamp_inside_the_window_is_accepted(self):
        edge = str(NOW - webhook_handler.TOLERANCE_SECONDS)
        self.assertEqual(self.deliver(timestamp=edge), (200, "processed"))

    def test_window_is_300_seconds_before_and_after_now(self):
        self.assertEqual(webhook_handler.TOLERANCE_SECONDS, 300)
        self.assertEqual(
            self.deliver(event_id="evt_2", timestamp=str(NOW + 300)),
            (200, "processed"))
        status, reason = self.deliver(
            event_id="evt_3", timestamp=str(NOW + 301))
        self.assertEqual((status, reason), (400, "stale timestamp"))
        self.assertEqual(len(self.seen), 1)

    def test_timestamp_that_is_not_a_number_is_refused(self):
        status, reason = self.deliver(timestamp="yesterday")
        self.assertEqual((status, reason), (400, "bad timestamp"))

    def test_repeated_event_id_is_processed_once(self):
        self.assertEqual(self.deliver(), (200, "processed"))
        self.assertEqual(self.deliver(), (200, "duplicate"))
        self.assertEqual(len(self.seen), 1)
        self.assertEqual(self.recorded(), ["evt_1"])
        self.assertEqual(self.applied(), ["evt_1"])
        self.assertFalse(self.store._connection.in_transaction)

    def test_store_refuses_a_second_row_for_one_event_id(self):
        self.deliver()
        with self.assertRaises(sqlite3.IntegrityError):
            self.other.execute(
                "INSERT INTO webhook_events VALUES ('evt_1', 0)")

    def test_store_opens_its_own_connection_in_one_mode(self):
        self.assertIsNone(self.store._connection.isolation_level)
        self.assertFalse(self.store._connection.in_transaction)
        # There is no way to hand it a connection in another mode, or one
        # with an open transaction.
        connection = sqlite3.connect(":memory:")
        self.addCleanup(connection.close)
        with self.assertRaises(TypeError):
            webhook_handler.EventStore(connection)

    def test_store_sends_begin_immediate_commit_and_rollback(self):
        sent = []
        self.store._connection.set_trace_callback(sent.append)
        self.deliver()
        self.assertEqual(sent[0], "BEGIN IMMEDIATE")
        self.assertEqual(
            [statement.split()[0] for statement in sent[1:]],
            ["INSERT", "INSERT", "SELECT", "COMMIT"])
        del sent[:]
        self.deliver()
        self.assertEqual(sent[0], "BEGIN IMMEDIATE")
        self.assertEqual(
            [statement.split()[0] for statement in sent[1:]],
            ["INSERT", "SELECT", "ROLLBACK"])

    def test_work_and_record_are_committed_together(self):
        inside = []

        def process(event, transaction):
            self.apply(event, transaction)
            transaction.executemany(
                "INSERT INTO app VALUES (?)", (("m%d" % n,) for n in (1, 2)))
            inside.append((self.store._connection.in_transaction,
                           transaction.execute("SELECT note FROM app"),
                           self.recorded(), self.applied()))

        self.assertEqual(self.deliver(process=process), (200, "processed"))
        # During the work the transaction is open, the work reads its own
        # rows as a list, and nothing is committed.
        self.assertEqual(
            inside, [(True, [("evt_1",), ("m1",), ("m2",)], [], [])])
        self.assertEqual(self.recorded(), ["evt_1"])
        self.assertEqual(self.applied(), ["evt_1", "m1", "m2"])

    def test_work_gets_two_methods_and_no_connection(self):
        given = []
        self.deliver(process=lambda event, transaction:
                     given.append(transaction))
        transaction = given[0]
        self.assertIs(type(transaction), webhook_handler.Transaction)
        self.assertEqual(
            [name for name in dir(transaction) if not name.startswith("_")],
            ["execute", "executemany"])
        # Kept after the work, it runs nothing more.
        for late in (lambda: transaction.execute("INSERT INTO app VALUES (1)"),
                     lambda: transaction.executemany(
                         "INSERT INTO app VALUES (?)", [("late",)])):
            with self.assertRaises(RuntimeError) as caught:
                late()
            self.assertIn("has ended", str(caught.exception))
        self.assertEqual(self.applied(), [])

    def test_work_that_raises_leaves_the_event_for_a_retry(self):
        for error in (RuntimeError, KeyboardInterrupt):
            with self.subTest(error=error.__name__):
                def fail(event, transaction):
                    self.apply(event, transaction)
                    raise error("downstream is down")

                with self.assertRaises(error):
                    self.deliver(event_id="evt_x", process=fail)
                self.assertFalse(self.store._connection.in_transaction)
                self.assertEqual(self.recorded(), [])
                self.assertEqual(self.applied(), [])
        self.assert_left_for_a_retry()

    def test_begin_on_a_locked_database_leaves_the_event_for_a_retry(self):
        # Another connection is writing. BEGIN IMMEDIATE asks for the write
        # lock first, so the lock is met there and not at the insert.
        self.other.execute("BEGIN IMMEDIATE")
        with self.assertRaises(sqlite3.OperationalError) as caught:
            self.deliver()
        self.assertIn("locked", str(caught.exception))
        self.assertEqual(self.seen, [])
        self.other.execute("ROLLBACK")
        self.assert_left_for_a_retry()

    def test_commit_on_a_locked_database_leaves_the_event_for_a_retry(self):
        # Another connection is reading (SQLite's default journal mode): the
        # insert and the work go through, and the COMMIT is stopped.
        self.other.execute("BEGIN")
        self.other.execute("SELECT * FROM app").fetchall()
        with self.assertRaises(sqlite3.OperationalError) as caught:
            self.deliver()
        self.assertIn("locked", str(caught.exception))
        self.assertEqual(len(self.seen), 1)
        self.other.execute("ROLLBACK")
        self.assert_left_for_a_retry()
        self.assertEqual(len(self.seen), 2)

    def assert_refused(self, statements):
        """Each statement of a work is refused, and nothing is committed."""
        self.assertEqual(self.deliver(event_id="evt_0"), (200, "processed"))
        self.assertEqual(self.deliver(event_id="evt_0"), (200, "duplicate"))
        for statement in statements:
            with self.subTest(statement=statement):
                def process(event, transaction):
                    self.apply(event, transaction)
                    transaction.execute(statement)

                with self.assertRaises(sqlite3.DatabaseError) as caught:
                    self.deliver(process=process)
                self.assertIn("not authorized", str(caught.exception))
                self.assertFalse(self.store._connection.in_transaction)
                self.assertEqual(self.recorded(), ["evt_0"])
                self.assertEqual(self.applied(), ["evt_0"])
        self.assertEqual(self.deliver(), (200, "processed"))
        self.assertEqual(self.deliver(), (200, "duplicate"))
        self.assertEqual(self.recorded(), ["evt_0", "evt_1"])
        self.assertEqual(self.applied(), ["evt_0", "evt_1"])

    def test_work_cannot_end_the_transaction(self):
        # The store ran COMMIT and ROLLBACK itself before: the same text
        # from the work must be refused all the same.
        self.assert_refused((
            "COMMIT", "commit", "END", "ROLLBACK", "BEGIN",
            "BEGIN IMMEDIATE", "COMMIT; INSERT INTO app VALUES ('s')"))

    def test_work_cannot_change_the_connection(self):
        self.assert_refused((
            "PRAGMA query_only = 1",
            "PRAGMA writable_schema = 1",
            "pragma main.synchronous = 0",
            "SELECT * FROM pragma_table_info('app')",
            "ATTACH ':memory:' AS second",
        ))

    def test_work_that_swallows_the_refusal_is_committed_whole(self):
        def process(event, transaction):
            self.apply(event, transaction)
            for statement in ("COMMIT", "ROLLBACK"):
                with self.assertRaises(sqlite3.DatabaseError):
                    transaction.execute(statement)
            transaction.execute("INSERT INTO app VALUES ('after')")

        self.assertEqual(self.deliver(process=process), (200, "processed"))
        self.assertEqual(self.recorded(), ["evt_1"])
        self.assertEqual(self.applied(), ["evt_1", "after"])
        self.assertEqual(self.deliver(process=process), (200, "duplicate"))
        self.assertEqual(self.applied(), ["evt_1", "after"])

    def test_savepoint_of_the_work_cannot_reach_the_record(self):
        # The store has no savepoint, so any name is the work's own. The
        # names here are the ones a store could have used.
        for name in ("webhook_event", "webhook_events", "s"):
            with self.subTest(savepoint=name, work="raises"):
                def fail(event, transaction):
                    self.apply(event, transaction)
                    transaction.execute("SAVEPOINT " + name)
                    transaction.execute("INSERT INTO app VALUES ('B')")
                    raise ValueError("failed inside its savepoint")

                with self.assertRaises(ValueError):
                    self.deliver(event_id="evt_x", process=fail)
                self.assertFalse(self.store._connection.in_transaction)
                self.assertEqual(self.recorded(), [])
                self.assertEqual(self.applied(), [])
                # The next new event commits nothing of the failed one.
                self.assertEqual(
                    self.deliver(event_id="evt_y_" + name), (200, "processed"))
                self.assertEqual(self.recorded(), ["evt_y_" + name])
                self.assertEqual(self.applied(), ["evt_y_" + name])
                self.other.execute("DELETE FROM webhook_events")
                self.other.execute("DELETE FROM app")
            with self.subTest(savepoint=name, work="rolls back to it"):
                def process(event, transaction):
                    self.apply(event, transaction)
                    transaction.execute("SAVEPOINT " + name)
                    transaction.execute("INSERT INTO app VALUES ('B')")
                    transaction.execute("ROLLBACK TO " + name)
                    transaction.execute("RELEASE " + name)

                self.assertEqual(
                    self.deliver(process=process), (200, "processed"))
                self.assertEqual(
                    self.deliver(process=process), (200, "duplicate"))
                self.assertEqual(self.recorded(), ["evt_1"])
                self.assertEqual(self.applied(), ["evt_1"])
                self.other.execute("DELETE FROM webhook_events")
                self.other.execute("DELETE FROM app")

    def make_once(self):
        """A table with two ways for a statement to roll back by itself."""
        self.other.execute("CREATE TABLE once (n INTEGER PRIMARY KEY)")
        self.other.execute("INSERT INTO once VALUES (1)")
        self.other.execute(
            "CREATE TRIGGER no_two BEFORE INSERT ON once WHEN NEW.n = 2"
            " BEGIN SELECT RAISE(ROLLBACK, 'two is refused'); END")
        return ("INSERT OR ROLLBACK INTO once VALUES (1)",
                "INSERT INTO once VALUES (2)")

    def test_statement_that_rolls_back_by_itself_ends_the_work(self):
        for statement in self.make_once():
            for catches in (False, True):
                with self.subTest(statement=statement, catches=catches):
                    refused = []

                    def process(event, transaction):
                        self.apply(event, transaction)
                        try:
                            transaction.execute(statement)
                        except sqlite3.IntegrityError:
                            if not catches:
                                raise
                        # The transaction is gone: without the refusal
                        # this row would be committed at once.
                        # The first is the text `apply` ran before, so
                        # a statement kept compiled would slip through.
                        for late in ("INSERT INTO app VALUES (?)",
                                     "SELECT ? FROM app", "BEGIN -- ?"):
                            with self.assertRaises(
                                    sqlite3.DatabaseError) as caught:
                                transaction.execute(late, ("late",))
                            refused.append(str(caught.exception))
                        with self.assertRaises(
                                sqlite3.DatabaseError) as caught:
                            transaction.executemany(
                                "INSERT INTO app VALUES (?)", [("late",)])
                        refused.append(str(caught.exception))

                    error = RuntimeError if catches else sqlite3.IntegrityError
                    with self.assertRaises(error):
                        self.deliver(process=process)
                    self.assertEqual(
                        refused, ["not authorized"] * 4 if catches else [])
                    self.assertFalse(self.store._connection.in_transaction)
                    self.assertEqual(self.recorded(), [])
                    self.assertEqual(self.applied(), [])
        self.assert_left_for_a_retry()

    def test_rows_are_read_before_executemany_starts(self):
        # A generator that rolls the transaction back between two rows. On
        # a bare connection the statement is running by then and goes on
        # outside the transaction: its other rows would be committed, and
        # committed again by the retry.
        for statement in self.make_once():
            with self.subTest(statement=statement):
                def process(event, transaction):
                    def rows():
                        yield ("G1",)
                        try:
                            transaction.execute(statement)
                        except sqlite3.IntegrityError:
                            pass
                        yield ("G2",)
                        yield ("G3",)

                    self.apply(event, transaction)
                    transaction.executemany(
                        "INSERT INTO app VALUES (?)", rows())

                with self.assertRaises(sqlite3.DatabaseError) as caught:
                    self.deliver(process=process)
                self.assertIn("not authorized", str(caught.exception))
                self.assertFalse(self.store._connection.in_transaction)
                self.assertEqual(self.recorded(), [])
                self.assertEqual(self.applied(), [])
        self.assert_left_for_a_retry()

    def test_parameter_that_needs_an_adapter_is_refused(self):
        # sqlite3 hands any other type to an adapter while the statement
        # is running; an adapter is Python code and could do what the
        # generator above does.
        ran = []

        class Amount:
            def __conform__(self, protocol):
                ran.append("__conform__")
                return "1.00"

        class Text(str):
            pass

        class Cents(int):
            pass

        sqlite3.register_adapter(Cents, lambda cents: ran.append("adapter"))
        self.addCleanup(
            sqlite3.adapters.pop, (Cents, sqlite3.PrepareProtocol), None)
        for value in (Amount(), Text("a"), Cents(1), True, 1j, ["a"]):
            for many in (False, True):
                with self.subTest(type=type(value).__name__, many=many):
                    def process(event, transaction):
                        self.apply(event, transaction)
                        if many:
                            transaction.executemany(
                                "INSERT INTO app VALUES (?)",
                                [("ok",), (value,)])
                        else:
                            transaction.execute(
                                "INSERT INTO app VALUES (?)", (value,))

                    with self.assertRaises(TypeError) as caught:
                        self.deliver(process=process)
                    self.assertIn("a parameter must be", str(caught.exception))
                    self.assertEqual(ran, [])
                    self.assertEqual(self.recorded(), [])
                    self.assertEqual(self.applied(), [])

        plain = (None, 7, 1.5, "text", b"bytes")
        back = []
        # The retry is processed, with the five types that are bound as is.
        self.assertEqual(
            self.deliver(process=lambda event, transaction: back.extend(
                transaction.execute("SELECT ?, ?, ?, ?, ?", plain))),
            (200, "processed"))
        self.assertEqual(back, [plain])
        self.assertEqual(self.recorded(), ["evt_1"])

    def test_work_cannot_change_the_store_table(self):
        self.other.execute("CREATE TABLE webhook_events_log (note TEXT)")
        self.assert_refused((
            "DELETE FROM webhook_events",
            "DELETE FROM WEBHOOK_EVENTS WHERE event_id = 'evt_0'",
            "UPDATE webhook_events SET event_id = 'evt_9'",
            "INSERT INTO webhook_events VALUES ('evt_9', 0)",
            "INSERT OR REPLACE INTO webhook_events VALUES ('evt_0', 0)",
            "DROP TABLE webhook_events",
            "ALTER TABLE webhook_events RENAME TO moved",
            "CREATE INDEX i ON webhook_events (received_at)",
            "CREATE TRIGGER t AFTER INSERT ON webhook_events BEGIN"
            " DELETE FROM webhook_events; END",
            "CREATE TEMP TRIGGER t AFTER INSERT ON webhook_events BEGIN"
            " DELETE FROM webhook_events; END",
            # A temporary table or view of the name would be found before
            # the store's table by a statement that does not say `main.`.
            "CREATE TEMP TABLE webhook_events (event_id, received_at)",
            "CREATE TEMP TABLE webhook_events AS"
            " SELECT * FROM main.webhook_events",
            "CREATE TABLE temp.WEBHOOK_EVENTS (event_id, received_at)",
            "CREATE TEMP VIEW webhook_events AS"
            " SELECT * FROM main.webhook_events",
            "CREATE VIEW temp.Webhook_Events AS SELECT 1 AS event_id",
        ))

        def process(event, transaction):
            # Reading the table, and writing a table of the work whose name
            # only starts like the store's, are allowed.
            self.apply(event, transaction)
            rows = transaction.execute(
                "SELECT event_id FROM webhook_events ORDER BY event_id")
            transaction.execute(
                "INSERT INTO webhook_events_log VALUES (?)",
                (",".join(row[0] for row in rows),))

        self.assertEqual(
            self.deliver(event_id="evt_2", process=process),
            (200, "processed"))
        self.assertEqual(self.recorded(), ["evt_0", "evt_1", "evt_2"])
        self.assertEqual(
            self.other.execute("SELECT note FROM webhook_events_log")
            .fetchall(), [("evt_0,evt_1,evt_2",)])

    def test_trigger_that_deletes_the_record_is_refused(self):
        # A trigger on a table of the work, made by another connection.
        self.other.execute(
            "CREATE TRIGGER forget AFTER INSERT ON app BEGIN"
            " DELETE FROM webhook_events; END")
        with self.assertRaises(sqlite3.DatabaseError) as caught:
            self.deliver()
        self.assertIn("not authorized", str(caught.exception))
        self.other.execute("DROP TRIGGER forget")
        self.assert_left_for_a_retry()

    def test_temporary_table_of_the_same_name_is_not_the_stores(self):
        # CREATE of the name is refused; a rename gets there all the same.
        # The store names `main.webhook_events`, so it does not follow.
        def process(event, transaction):
            self.apply(event, transaction)
            transaction.execute(
                "CREATE TEMP TABLE shadow AS"
                " SELECT * FROM main.webhook_events WHERE 0")
            transaction.execute("ALTER TABLE shadow RENAME TO webhook_events")

        self.assertEqual(self.deliver(process=process), (200, "processed"))
        self.assertEqual(
            self.store._connection.execute(
                "SELECT count(*) FROM temp.webhook_events").fetchall(),
            [(0,)])
        self.assertEqual(self.deliver(), (200, "duplicate"))
        self.assertEqual(self.deliver(event_id="evt_2"), (200, "processed"))
        self.assertEqual(self.deliver(event_id="evt_2"), (200, "duplicate"))
        self.assertEqual(self.recorded(), ["evt_1", "evt_2"])
        self.assertEqual(self.applied(), ["evt_1", "evt_2"])

    def test_work_cannot_call_the_store_again(self):
        def process(event, transaction):
            self.apply(event, transaction)
            self.deliver(event_id="evt_2")

        with self.assertRaises(sqlite3.DatabaseError) as caught:
            self.deliver(process=process)
        self.assertIn("not authorized", str(caught.exception))
        self.assert_left_for_a_retry()

    def test_work_that_closes_the_store_ends_it(self):
        def process(event, transaction):
            self.apply(event, transaction)
            self.store.close()

        with self.assertRaises(sqlite3.ProgrammingError):
            self.deliver(process=process)
        self.assertEqual(self.recorded(), [])
        self.assertEqual(self.applied(), [])
        with self.assertRaises(sqlite3.ProgrammingError):
            self.deliver()
        self.store = self.open_store()
        self.assert_left_for_a_retry()

    def test_check_after_a_work_that_reaches_the_connection(self):
        # Only a work that goes past the two methods, to the connection
        # behind them, and takes the store's authorizer off gets this far.
        # The check after the work is what is left then.
        def bare(transaction):
            connection = transaction._connection
            connection.set_authorizer(None)
            return connection

        def deletes_the_record(event, transaction):
            self.apply(event, transaction)
            bare(transaction).execute("DELETE FROM webhook_events")

        def rolls_back(event, transaction):
            self.apply(event, transaction)
            bare(transaction).execute("ROLLBACK")

        def rolls_back_and_begins(event, transaction):
            self.apply(event, transaction)
            connection = bare(transaction)
            connection.execute("ROLLBACK")
            connection.execute("BEGIN")
            connection.execute("INSERT INTO app VALUES ('second')")

        def drops_the_table(event, transaction):
            self.apply(event, transaction)
            bare(transaction).execute("DROP TABLE webhook_events")

        for process, error in ((deletes_the_record, RuntimeError),
                               (rolls_back, RuntimeError),
                               (rolls_back_and_begins, RuntimeError),
                               (drops_the_table, sqlite3.OperationalError)):
            with self.subTest(work=process.__name__):
                with self.assertRaises(error):
                    self.deliver(event_id="evt_x", process=process)
                self.assertFalse(self.store._connection.in_transaction)
                self.assertEqual(self.recorded(), [])
                self.assertEqual(self.applied(), [])
        # The authorizer is the store's again for the next event.
        with self.assertRaises(sqlite3.DatabaseError):
            self.deliver(process=lambda event, t: t.execute("COMMIT"))
        self.assert_left_for_a_retry()

    def test_commit_of_a_work_that_reached_the_connection_stays(self):
        # The one thing the check cannot undo, as the README says.
        def commits(event, transaction):
            self.apply(event, transaction)
            connection = transaction._connection
            connection.set_authorizer(None)
            connection.execute("COMMIT")

        def commits_and_fails(event, transaction):
            commits(event, transaction)
            raise ValueError("failed after its own commit")

        with self.assertRaises(RuntimeError) as caught:
            self.deliver(process=commits)
        self.assertIn("ended the store's transaction", str(caught.exception))
        with self.assertRaises(ValueError):
            self.deliver(event_id="evt_2", process=commits_and_fails)
        self.assertFalse(self.store._connection.in_transaction)
        self.assertEqual(self.recorded(), ["evt_1", "evt_2"])
        self.assertEqual(self.applied(), ["evt_1", "evt_2"])
        self.assertEqual(self.deliver(), (200, "duplicate"))
        self.assertEqual(self.deliver(event_id="evt_2"), (200, "duplicate"))

    def test_rollback_that_fails_is_made_up_by_the_next_call(self):
        store = self.open_store(FailingRollbackStore)

        def fail(event, transaction):
            self.apply(event, transaction)
            raise ValueError("downstream is down")

        store.fail_next_rollback = True
        with self.assertRaises(sqlite3.OperationalError) as caught:
            self.deliver(process=fail, store=store)
        self.assertIn("disk I/O error", str(caught.exception))
        self.assertTrue(store._connection.in_transaction)
        self.assertEqual(self.recorded(), [])
        self.assertEqual(self.deliver(store=store), (200, "processed"))
        self.assertFalse(store._connection.in_transaction)
        self.assertEqual(self.recorded(), ["evt_1"])
        self.assertEqual(self.applied(), ["evt_1"])
        self.assertEqual(len(self.seen), 2)

    def test_refused_insert_that_is_no_duplicate_is_an_error(self):
        # Only the unique key means "already recorded". Another refusal
        # answered as a duplicate would drop an event that is not recorded.
        ran = []
        with self.assertRaises(sqlite3.IntegrityError) as caught:
            self.store.process_once("evt_1", None, ran.append)
        self.assertIn("NOT NULL", str(caught.exception))
        self.assertEqual(ran, [])
        self.assertFalse(self.store._connection.in_transaction)
        # A rule that the adapter added to the table.
        self.other.execute(
            "CREATE TRIGGER no_test_events BEFORE INSERT ON"
            " webhook_events WHEN NEW.event_id LIKE 'test_%' BEGIN"
            " SELECT RAISE(ABORT, 'test events are refused'); END")
        with self.assertRaises(sqlite3.IntegrityError) as caught:
            self.deliver(event_id="test_1")
        self.assertIn("test events", str(caught.exception))
        self.assertEqual(self.seen, [])
        self.assert_left_for_a_retry()

    def test_two_stores_on_one_file_process_an_event_once(self):
        second = self.open_store()
        self.assertEqual(self.deliver(), (200, "processed"))
        self.assertEqual(self.deliver(store=second), (200, "duplicate"))
        self.assertEqual(
            self.deliver(event_id="evt_2", store=second), (200, "processed"))
        self.assertEqual(self.deliver(event_id="evt_2"), (200, "duplicate"))
        self.assertEqual(self.recorded(), ["evt_1", "evt_2"])
        self.assertEqual(self.applied(), ["evt_1", "evt_2"])

    def test_two_stores_get_one_event_at_the_same_moment(self):
        second = self.open_store()
        answers = []

        def process(event, transaction):
            # The same event reaches the second store while the first is
            # at work on it: neither "processed" nor "duplicate" yet.
            self.apply(event, transaction)
            with self.assertRaises(sqlite3.OperationalError) as caught:
                self.deliver(store=second)
            answers.append(str(caught.exception))

        self.assertEqual(self.deliver(process=process), (200, "processed"))
        self.assertEqual(answers, ["database is locked"])
        self.assertFalse(second._connection.in_transaction)
        self.assertEqual(self.deliver(store=second), (200, "duplicate"))
        self.assertEqual(self.applied(), ["evt_1"])

        def fail(event, transaction):
            process(event, transaction)
            raise ValueError("downstream is down")

        # When the first store's work fails, the second processes the retry.
        with self.assertRaises(ValueError):
            self.deliver(event_id="evt_2", process=fail)
        self.assertEqual(
            self.deliver(event_id="evt_2", store=second), (200, "processed"))
        self.assertEqual(self.deliver(event_id="evt_2"), (200, "duplicate"))
        self.assertEqual(self.recorded(), ["evt_1", "evt_2"])
        self.assertEqual(self.applied(), ["evt_1", "evt_2"])

    def test_store_belongs_to_the_thread_that_made_it(self):
        caught = []

        def run():
            try:
                self.deliver()
            except sqlite3.ProgrammingError as error:
                caught.append(error)

        thread = threading.Thread(target=run)
        thread.start()
        thread.join()
        self.assertEqual(len(caught), 1)
        self.assert_left_for_a_retry()

    def test_store_that_cannot_make_its_table_raises(self):
        path = os.path.join(os.path.dirname(self.path), "new.db")
        holder = sqlite3.connect(path, timeout=TIMEOUT, isolation_level=None)
        self.addCleanup(holder.close)
        holder.execute("BEGIN IMMEDIATE")
        with self.assertRaises(sqlite3.OperationalError) as caught:
            webhook_handler.EventStore(path, timeout=TIMEOUT)
        self.assertIn("locked", str(caught.exception))
        holder.execute("ROLLBACK")
        store = self.open_store(path=path)
        ran = []
        self.assertTrue(store.process_once("evt_1", NOW, ran.append))
        self.assertFalse(store.process_once("evt_1", NOW, ran.append))
        self.assertEqual(len(ran), 1)

    def test_payload_without_an_id_is_refused(self):
        status, reason = self.deliver(body=b'{"type": "payment.settled"}')
        self.assertEqual((status, reason), (400, "bad payload"))
        status, reason = self.deliver(body=b"not json")
        self.assertEqual((status, reason), (400, "bad payload"))
        for body in (b'{"id": ""}', b'{"id": 7}', b'{"id": null}', b"[]"):
            with self.subTest(body=body):
                self.assertEqual(self.deliver(body=body), (400, "bad payload"))
        self.assertEqual(self.recorded(), [])

    def test_payload_that_cannot_be_read_or_stored_is_refused(self):
        # Both are signed, so they reach the parser. Nesting past the
        # parser's limit raises RecursionError there, and an id with a lone
        # surrogate cannot be written as UTF-8 text.
        bodies = (b"[" * 200000, b'{"a":' * 200000, b'{"id": "\\ud800"}',
                  b'{"id": "evt_\\udfff"}')
        for body in bodies:
            with self.subTest(body=body[:20]):
                self.assertEqual(
                    self.deliver(body=body), (400, "bad payload"))
                self.assertEqual(self.seen, [])
        self.assert_left_for_a_retry()


if __name__ == "__main__":
    unittest.main()
