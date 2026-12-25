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

    def connect(self, mode):
        self.connection = sqlite3.connect(":memory:", **mode)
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

    def test_payload_without_an_id_is_refused(self):
        status, reason = self.deliver(body=b'{"type": "payment.settled"}')
        self.assertEqual((status, reason), (400, "bad payload"))
        status, reason = self.deliver(body=b"not json")
        self.assertEqual((status, reason), (400, "bad payload"))


if __name__ == "__main__":
    unittest.main()
