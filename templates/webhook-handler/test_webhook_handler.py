import json
import os
import sqlite3
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import webhook_handler  # noqa: E402

SECRET = b"test_secret"
NOW = 1_700_000_000


class WebhookHandlerTest(unittest.TestCase):
    def setUp(self):
        self.connection = sqlite3.connect(":memory:")
        self.addCleanup(self.connection.close)
        self.store = webhook_handler.EventStore(self.connection)
        self.seen = []

    def deliver(self, event_id="evt_1", timestamp=None, signature=None,
                body=None, process=None):
        timestamp = str(NOW) if timestamp is None else timestamp
        if body is None:
            body = json.dumps({"id": event_id, "type": "payment.settled"})
            body = body.encode("utf-8")
        if signature is None:
            signature = webhook_handler.sign(SECRET, timestamp, body)
        return webhook_handler.handle(
            SECRET, self.store, timestamp, signature, body,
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

        modes = [{}, {"isolation_level": None}]
        if sys.version_info >= (3, 12):
            modes += [{"autocommit": True}, {"autocommit": False}]
        for mode in modes:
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

    def test_payload_without_an_id_is_refused(self):
        status, reason = self.deliver(body=b'{"type": "payment.settled"}')
        self.assertEqual((status, reason), (400, "bad payload"))
        status, reason = self.deliver(body=b"not json")
        self.assertEqual((status, reason), (400, "bad payload"))


if __name__ == "__main__":
    unittest.main()
