import hashlib
import hmac
import json
import os
import sqlite3
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import webhook_handler  # noqa: E402

SECRET = b"test_secret"
NOW = 1_700_000_000
MODES = [{}, {"isolation_level": None}]
if sys.version_info >= (3, 12):
    MODES += [{"autocommit": True}, {"autocommit": False}]


class FailingConnection(sqlite3.Connection):
    """Raises once, in place of the first statement that starts with `fail_on`."""

    fail_on = None
    error = sqlite3.OperationalError

    def _maybe_fail(self, statement):
        if self.fail_on and statement.startswith(self.fail_on):
            self.fail_on = None
            raise self.error("injected failure")

    def execute(self, statement, *parameters):
        self._maybe_fail(statement)
        return super().execute(statement, *parameters)

    def commit(self):
        self._maybe_fail("COMMIT")
        return super().commit()


class WebhookHandlerTest(unittest.TestCase):
    def setUp(self):
        self.connection = sqlite3.connect(":memory:")
        self.addCleanup(self.connection.close)
        self.store = webhook_handler.EventStore(self.connection)
        self.seen = []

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
            process or self.seen.append, now=NOW)

    def recorded(self):
        rows = self.connection.execute(
            "SELECT event_id FROM webhook_events ORDER BY event_id")
        return [row[0] for row in rows]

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

    def test_store_refuses_a_second_row_for_one_event_id(self):
        self.deliver()
        with self.assertRaises(sqlite3.IntegrityError):
            self.connection.execute(
                "INSERT INTO webhook_events VALUES ('evt_1', 0)")

    def test_failed_processing_leaves_the_event_for_a_retry(self):
        def fail(event):
            raise RuntimeError("downstream is down")

        with self.assertRaises(RuntimeError):
            self.deliver(process=fail)
        self.assertEqual(self.recorded(), [])
        self.assertEqual(self.deliver(), (200, "processed"))
        self.assertEqual(len(self.seen), 1)

    def test_failed_processing_is_rolled_back_in_each_connection_mode(self):
        def fail(event):
            raise RuntimeError("downstream is down")

        for mode in MODES:
            with self.subTest(mode=mode):
                self.connection = sqlite3.connect(":memory:", **mode)
                self.addCleanup(self.connection.close)
                self.store = webhook_handler.EventStore(self.connection)
                self.seen = []
                with self.assertRaises(RuntimeError):
                    self.deliver(process=fail)
                self.assertEqual(self.recorded(), [])
                self.assertEqual(self.deliver(), (200, "processed"))
                self.assertEqual(self.deliver(), (200, "duplicate"))
                self.assertEqual(len(self.seen), 1)
                self.assertEqual(self.recorded(), ["evt_1"])

    def connect(self, mode, path=":memory:", **options):
        self.connection = sqlite3.connect(path, **mode, **options)
        self.addCleanup(self.connection.close)
        self.store = webhook_handler.EventStore(self.connection)
        self.seen = []
        self.connection.execute("CREATE TABLE app (note TEXT)")
        if self.connection.in_transaction:
            self.end("COMMIT")

    def end(self, statement):
        # A connection with autocommit=False is ended through its methods.
        if getattr(self.connection, "autocommit", None) is False:
            if statement == "COMMIT":
                self.connection.commit()
            else:
                self.connection.rollback()
        else:
            self.connection.execute(statement)

    def drop_pending(self):
        if self.connection.in_transaction:
            self.end("ROLLBACK")

    def notes(self):
        rows = self.connection.execute("SELECT note FROM app ORDER BY note")
        return [row[0] for row in rows]

    def test_work_that_commits_and_then_fails_leaves_the_event(self):
        # `with connection:` commits on the store's connection, so the
        # record is committed with it before the work fails.
        self.connect({})

        def commit_then_fail(event):
            with self.connection:
                self.connection.execute("INSERT INTO app VALUES ('half')")
            raise RuntimeError("downstream is down")

        with self.assertRaises(RuntimeError) as caught:
            self.deliver(process=commit_then_fail)
        self.assertEqual(str(caught.exception), "downstream is down")
        self.assertEqual(self.recorded(), [])
        self.assertFalse(self.connection.in_transaction)
        self.assertEqual(self.deliver(), (200, "processed"))
        self.assertEqual(self.recorded(), ["evt_1"])

    def test_work_that_ends_the_transaction_is_left_for_a_retry(self):
        def fail_after(statement):
            def work(event):
                self.connection.execute("INSERT INTO app VALUES ('half')")
                self.end(statement)
                raise RuntimeError("downstream is down")
            return work

        def return_after(statement):
            def work(event):
                self.connection.execute("INSERT INTO app VALUES ('half')")
                self.end(statement)
            return work

        for mode in MODES:
            for statement in ("COMMIT", "ROLLBACK"):
                kept = ["half"] if statement == "COMMIT" else []
                with self.subTest(mode=mode, statement=statement, ends="raise"):
                    self.connect(mode)
                    with self.assertRaises(RuntimeError) as caught:
                        self.deliver(process=fail_after(statement))
                    self.assertEqual(str(caught.exception),
                                     "downstream is down")
                    self.drop_pending()
                    self.assertEqual(self.recorded(), [])
                    self.assertEqual(self.notes(), kept)
                    self.assertEqual(self.deliver(), (200, "processed"))
                with self.subTest(mode=mode, statement=statement, ends="return"):
                    self.connect(mode)
                    with self.assertRaises(RuntimeError) as caught:
                        self.deliver(process=return_after(statement))
                    self.assertIn("must not commit or roll back",
                                  str(caught.exception))
                    self.drop_pending()
                    self.assertEqual(self.recorded(), [])
                    self.assertEqual(self.notes(), kept)
                    self.assertEqual(self.deliver(), (200, "processed"))
                    self.assertEqual(self.deliver(), (200, "duplicate"))

    def test_open_transaction_of_the_caller_is_refused(self):
        for mode in ({}, {"isolation_level": None}):
            for event_id in ("evt_1", "evt_2"):
                with self.subTest(mode=mode, event_id=event_id):
                    self.connect(mode)
                    self.deliver(event_id="evt_1")
                    if not self.connection.in_transaction:
                        self.connection.execute("BEGIN")
                    self.connection.execute(
                        "INSERT INTO app VALUES ('pending')")
                    with self.assertRaises(RuntimeError) as caught:
                        self.deliver(event_id=event_id)
                    self.assertIn("open transaction", str(caught.exception))
                    self.assertEqual(len(self.seen), 1)
                    self.assertTrue(self.connection.in_transaction)
                    self.assertEqual(self.notes(), ["pending"])
                    self.connection.execute("ROLLBACK")
                    self.assertEqual(self.notes(), [])
                    self.assertEqual(self.recorded(), ["evt_1"])

    @unittest.skipIf(sys.version_info < (3, 12), "autocommit needs 3.12")
    def test_pending_work_where_a_transaction_is_always_open(self):
        # With autocommit=False sqlite3 keeps a transaction open, so the
        # store cannot tell whether the caller has pending work in it.
        self.connect({"autocommit": False})
        self.deliver(event_id="evt_1")
        self.assertTrue(self.connection.in_transaction)
        self.connection.execute("INSERT INTO app VALUES ('pending')")
        self.assertEqual(self.deliver(event_id="evt_1"), (200, "duplicate"))
        self.assertEqual(self.notes(), ["pending"])
        self.drop_pending()
        self.assertEqual(self.notes(), [])
        self.connection.execute("INSERT INTO app VALUES ('pending')")
        self.assertEqual(self.deliver(event_id="evt_2"), (200, "processed"))
        self.drop_pending()
        self.assertEqual(self.notes(), ["pending"])
        self.assertEqual(self.recorded(), ["evt_1", "evt_2"])

    def test_locked_database_leaves_the_connection_usable(self):
        # Two deliveries at the same moment, each on a connection of its
        # own: the second finds the database locked by the first.
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        for number, mode in enumerate(MODES):
            with self.subTest(mode=mode):
                path = os.path.join(folder.name, "events%d.db" % number)
                first = sqlite3.connect(path)
                self.addCleanup(first.close)
                first_store = webhook_handler.EventStore(first)
                self.connection = sqlite3.connect(path, timeout=0.2, **mode)
                self.addCleanup(self.connection.close)
                self.store = webhook_handler.EventStore(self.connection)
                self.seen = []
                always_open = mode.get("autocommit") is False
                if always_open:
                    self.connection.commit()

                def work(event):
                    with self.assertRaises(sqlite3.OperationalError) as lock:
                        self.deliver(event_id="evt_2")
                    self.assertIn("locked", str(lock.exception))
                    self.assertEqual(
                        self.connection.in_transaction, always_open)

                self.assertEqual(
                    self.deliver(event_id="evt_1", process=work,
                                 store=first_store),
                    (200, "processed"))
                self.assertEqual(self.seen, [])
                self.assertEqual(
                    self.deliver(event_id="evt_2"), (200, "processed"))
                self.assertEqual(
                    self.deliver(event_id="evt_2"), (200, "duplicate"))
                self.assertEqual(len(self.seen), 1)
                self.assertEqual(self.recorded(), ["evt_1", "evt_2"])

    def test_failed_commit_leaves_the_event_for_a_retry(self):
        # A second connection holds a read transaction, so the insert and
        # the work go through and the COMMIT finds the database locked.
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        for number, mode in enumerate(MODES):
            with self.subTest(mode=mode):
                path = os.path.join(folder.name, "events%d.db" % number)
                self.connection = sqlite3.connect(path, timeout=0.2, **mode)
                self.addCleanup(self.connection.close)
                self.store = webhook_handler.EventStore(self.connection)
                self.seen = []
                always_open = mode.get("autocommit") is False
                if always_open:
                    self.connection.commit()
                reader = sqlite3.connect(path, isolation_level=None)
                self.addCleanup(reader.close)
                reader.execute("BEGIN")
                reader.execute("SELECT count(*) FROM webhook_events").fetchall()

                with self.assertRaises(sqlite3.OperationalError) as lock:
                    self.deliver(event_id="evt_1")
                self.assertIn("locked", str(lock.exception))
                self.assertEqual(len(self.seen), 1)
                self.assertEqual(self.connection.in_transaction, always_open)
                reader.execute("ROLLBACK")
                self.assertEqual(self.recorded(), [])
                self.assertEqual(
                    self.deliver(event_id="evt_1"), (200, "processed"))
                self.assertEqual(
                    self.deliver(event_id="evt_1"), (200, "duplicate"))
                self.assertEqual(
                    self.deliver(event_id="evt_2"), (200, "processed"))
                self.assertEqual(len(self.seen), 3)
                self.drop_pending()
                self.assertEqual(self.recorded(), ["evt_1", "evt_2"])

    @unittest.skipIf(sys.version_info < (3, 12), "autocommit needs 3.12")
    def test_failed_commit_where_a_transaction_is_always_open(self):
        # With autocommit=False the caller's pending work is in the same
        # transaction, so a failed commit rolls it back with the event.
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        path = os.path.join(folder.name, "events.db")
        self.connect({"autocommit": False}, path, timeout=0.2)
        self.connection.execute("INSERT INTO app VALUES ('pending')")
        reader = sqlite3.connect(path, isolation_level=None)
        self.addCleanup(reader.close)
        reader.execute("BEGIN")
        reader.execute("SELECT count(*) FROM webhook_events").fetchall()
        with self.assertRaises(sqlite3.OperationalError):
            self.deliver(event_id="evt_1")
        reader.execute("ROLLBACK")
        self.assertEqual(self.notes(), [])
        self.assertEqual(self.recorded(), [])
        self.assertEqual(self.deliver(event_id="evt_1"), (200, "processed"))

    def test_failure_of_any_statement_leaves_the_event_for_a_retry(self):
        # Each statement of process_once fails once, in each connection
        # mode. Nothing of the event stays, no transaction of the store
        # stays open, and the retry is processed.
        def work(event):
            self.connection.execute("INSERT INTO app VALUES ('done')")

        statements = ("BEGIN", "SAVEPOINT", "INSERT INTO webhook_events",
                      "RELEASE", "COMMIT")
        for mode in MODES:
            always_open = mode.get("autocommit") is False
            for statement in statements:
                if always_open and statement == "BEGIN":
                    continue  # the store sends no BEGIN in this mode
                with self.subTest(mode=mode, statement=statement):
                    self.connect(mode, factory=FailingConnection)
                    self.connection.fail_on = statement
                    with self.assertRaises(
                            (sqlite3.OperationalError, RuntimeError)):
                        self.deliver(process=work)
                    self.assertIsNone(self.connection.fail_on)
                    self.assertEqual(
                        self.connection.in_transaction, always_open)
                    self.drop_pending()
                    self.assertEqual(self.recorded(), [])
                    self.assertEqual(self.notes(), [])
                    self.assertEqual(
                        self.deliver(process=work), (200, "processed"))
                    self.assertEqual(
                        self.deliver(process=work), (200, "duplicate"))
                    self.drop_pending()
                    self.assertEqual(self.recorded(), ["evt_1"])
                    self.assertEqual(self.notes(), ["done"])

    def test_work_that_commits_and_fails_while_the_database_is_locked(self):
        # The one case where the event stays recorded though its work
        # failed: the work committed on the store's connection, and the
        # delete of the record then finds the database locked.
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        for number, mode in enumerate(MODES):
            with self.subTest(mode=mode):
                path = os.path.join(folder.name, "events%d.db" % number)
                self.connect(mode, path, timeout=0.2)
                always_open = mode.get("autocommit") is False
                writer = sqlite3.connect(path, isolation_level=None)
                self.addCleanup(writer.close)

                def commit_then_fail(event):
                    self.connection.execute(
                        "INSERT INTO app VALUES ('half')")
                    self.end("COMMIT")
                    writer.execute("BEGIN IMMEDIATE")
                    raise RuntimeError("downstream is down")

                with self.assertRaises(sqlite3.OperationalError) as lock:
                    self.deliver(process=commit_then_fail)
                self.assertIn("locked", str(lock.exception))
                self.assertIsInstance(
                    lock.exception.__context__, RuntimeError)
                self.assertEqual(
                    self.connection.in_transaction, always_open)
                writer.execute("ROLLBACK")
                self.assertEqual(self.recorded(), ["evt_1"])
                self.assertEqual(self.notes(), ["half"])
                self.assertEqual(self.deliver(), (200, "duplicate"))

    def test_error_that_is_not_operational_leaves_no_transaction(self):
        # sqlite3 raises DatabaseError itself for a damaged file, for one.
        # The store's own cleanup must not depend on the class of the error.
        def fail(event):
            raise RuntimeError("downstream is down")

        cases = (("RELEASE", "evt_2", None, sqlite3.DatabaseError),
                 ("ROLLBACK TO", "evt_1", None, sqlite3.DatabaseError),
                 ("ROLLBACK TO", "evt_2", fail, sqlite3.DatabaseError),
                 ("RELEASE", "evt_2", None, KeyboardInterrupt))
        for mode in MODES:
            always_open = mode.get("autocommit") is False
            for statement, event_id, process, error in cases:
                with self.subTest(mode=mode, statement=statement,
                                  event_id=event_id, error=error):
                    self.connect(mode, factory=FailingConnection)
                    self.deliver(event_id="evt_1")
                    self.connection.error = error
                    self.connection.fail_on = statement
                    with self.assertRaises(error) as caught:
                        self.deliver(event_id=event_id, process=process)
                    self.assertIn("injected", str(caught.exception))
                    self.assertEqual(
                        self.connection.in_transaction, always_open)
                    self.drop_pending()
                    self.assertEqual(self.recorded(), ["evt_1"])
                    self.assertEqual(
                        self.deliver(event_id="evt_1"), (200, "duplicate"))
                    self.assertEqual(
                        self.deliver(event_id="evt_2"), (200, "processed"))

    def test_refused_insert_that_is_no_duplicate_is_an_error(self):
        # Only the unique key means "already recorded". Another refusal
        # answered as a duplicate would drop an event that is not recorded.
        for mode in MODES:
            always_open = mode.get("autocommit") is False
            with self.subTest(mode=mode):
                self.connect(mode)
                ran = []
                with self.assertRaises(sqlite3.IntegrityError) as caught:
                    self.store.process_once(
                        "evt_1", None, lambda: ran.append("work"))
                self.assertIn("NOT NULL", str(caught.exception))
                self.assertEqual(ran, [])
                self.assertEqual(self.connection.in_transaction, always_open)
                # A rule that the adapter added to the table.
                self.connection.execute(
                    "CREATE TRIGGER no_test_events BEFORE INSERT ON"
                    " webhook_events WHEN NEW.event_id LIKE 'test_%' BEGIN"
                    " SELECT RAISE(ABORT, 'test events are refused'); END")
                if always_open:
                    self.connection.commit()
                with self.assertRaises(sqlite3.IntegrityError) as caught:
                    self.deliver(event_id="test_1")
                self.assertIn("test events", str(caught.exception))
                self.assertEqual(self.connection.in_transaction, always_open)
                self.drop_pending()
                self.assertEqual(self.seen, [])
                self.assertEqual(self.recorded(), [])
                self.assertEqual(self.deliver(), (200, "processed"))
                self.assertEqual(self.deliver(), (200, "duplicate"))

    def test_store_is_made_without_an_open_transaction_of_the_caller(self):
        def tables(connection):
            rows = connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
                " ORDER BY name")
            return [row[0] for row in rows]

        for mode in MODES:
            always_open = mode.get("autocommit") is False
            with self.subTest(mode=mode):
                self.connection = sqlite3.connect(":memory:", **mode)
                self.addCleanup(self.connection.close)
                self.connection.execute("CREATE TABLE app (note TEXT)")
                if always_open:
                    self.connection.commit()
                if not self.connection.in_transaction:
                    self.connection.execute("BEGIN")
                self.connection.execute("INSERT INTO app VALUES ('pending')")
                if always_open:
                    # The store cannot tell, and commits with its table.
                    webhook_handler.EventStore(self.connection)
                    self.drop_pending()
                    self.assertEqual(self.notes(), ["pending"])
                    self.assertEqual(
                        tables(self.connection), ["app", "webhook_events"])
                    continue
                with self.assertRaises(RuntimeError) as caught:
                    webhook_handler.EventStore(self.connection)
                self.assertIn("open transaction", str(caught.exception))
                self.assertTrue(self.connection.in_transaction)
                self.assertEqual(self.notes(), ["pending"])
                self.connection.execute("ROLLBACK")
                self.assertEqual(self.notes(), [])
                self.assertEqual(tables(self.connection), ["app"])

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
        for mode in MODES:
            always_open = mode.get("autocommit") is False
            for body in bodies:
                with self.subTest(mode=mode, body=body[:20]):
                    self.connect(mode)
                    self.assertEqual(
                        self.deliver(body=body), (400, "bad payload"))
                    self.assertEqual(self.seen, [])
                    self.assertEqual(
                        self.connection.in_transaction, always_open)
                    self.drop_pending()
                    self.assertEqual(self.recorded(), [])
                    self.assertEqual(self.deliver(), (200, "processed"))

    def test_work_that_undoes_the_record_is_left_for_a_retry(self):
        # `work` names the store's savepoint: the insert is gone although
        # nothing was committed or rolled back as a whole.
        def undo_record(event):
            self.connection.execute("INSERT INTO app VALUES ('done')")
            self.connection.execute("ROLLBACK TO webhook_event")

        for mode in MODES:
            always_open = mode.get("autocommit") is False
            with self.subTest(mode=mode):
                self.connect(mode)
                with self.assertRaises(RuntimeError) as caught:
                    self.deliver(process=undo_record)
                self.assertIn("left for a retry", str(caught.exception))
                self.assertEqual(self.connection.in_transaction, always_open)
                self.drop_pending()
                self.assertEqual(self.recorded(), [])
                self.assertEqual(self.notes(), [])
                self.assertEqual(self.deliver(), (200, "processed"))
                self.assertEqual(self.deliver(), (200, "duplicate"))

    def test_clean_up_that_fails_after_work_committed_keeps_the_record(self):
        # The open case of the README, for another statement than the
        # delete: `work` committed the record, and the store's next
        # statement fails with an error that does not say "no savepoint".
        def commit_then_return(event):
            self.end("COMMIT")

        def commit_then_fail(event):
            self.end("COMMIT")
            raise ValueError("downstream is down")

        cases = ((commit_then_return, "RELEASE"),
                 (commit_then_fail, "ROLLBACK TO"))
        for mode in MODES:
            always_open = mode.get("autocommit") is False
            for process, statement in cases:
                with self.subTest(mode=mode, statement=statement):
                    self.connect(mode, factory=FailingConnection)
                    self.connection.error = sqlite3.DatabaseError
                    self.connection.fail_on = statement
                    with self.assertRaises(sqlite3.DatabaseError) as caught:
                        self.deliver(process=process)
                    self.assertIn("injected", str(caught.exception))
                    self.assertEqual(
                        self.connection.in_transaction, always_open)
                    self.drop_pending()
                    self.assertEqual(self.recorded(), ["evt_1"])
                    self.assertEqual(self.deliver(), (200, "duplicate"))

    def test_store_that_cannot_make_its_table_leaves_no_transaction(self):
        # Another connection writes (the CREATE TABLE is refused) or reads
        # (only the commit of an autocommit=False connection is refused).
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        holds = (("writes", ("BEGIN IMMEDIATE",)),
                 ("reads", ("BEGIN", "SELECT count(*) FROM app")))
        number = 0
        for mode in MODES:
            always_open = mode.get("autocommit") is False
            for name, statements in holds:
                if name == "reads" and not always_open:
                    continue  # a reader stops no CREATE TABLE of the others
                with self.subTest(mode=mode, other=name):
                    number += 1
                    path = os.path.join(folder.name, "made%d.db" % number)
                    other = sqlite3.connect(path, isolation_level=None)
                    self.addCleanup(other.close)
                    other.execute("CREATE TABLE app (note TEXT)")
                    self.connection = sqlite3.connect(
                        path, timeout=0.2, **mode)
                    self.addCleanup(self.connection.close)
                    pending = []
                    if name == "reads":
                        self.connection.execute(
                            "INSERT INTO app VALUES ('pending')")
                        pending = ["pending"]
                    for statement in statements:
                        other.execute(statement)
                    with self.assertRaises(sqlite3.OperationalError) as lock:
                        webhook_handler.EventStore(self.connection)
                    self.assertIn("locked", str(lock.exception))
                    self.assertEqual(
                        self.connection.in_transaction, always_open)
                    other.execute("ROLLBACK")
                    # What was pending is still pending, and still there.
                    self.assertEqual(self.notes(), pending)
                    self.store = webhook_handler.EventStore(self.connection)
                    self.seen = []
                    self.assertEqual(self.deliver(), (200, "processed"))
                    self.assertEqual(self.deliver(), (200, "duplicate"))
                    self.drop_pending()
                    self.assertEqual(self.notes(), pending)
                    self.assertEqual(self.recorded(), ["evt_1"])


if __name__ == "__main__":
    unittest.main()
