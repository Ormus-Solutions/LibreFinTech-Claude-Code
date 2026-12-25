"""Webhook handler template: signature check, replay window, process once.

Python 3 standard library only. Copy it, then replace `process` with your own
work and the header names with the ones your provider sends.

The signed message is the timestamp, a dot, and the raw request body:

    HMAC-SHA256(secret, b"<timestamp>." + raw_body)  ->  lowercase hex

Verify against the raw bytes you received. A body that was parsed and
serialized again is a different byte string and will not verify.
"""

import hashlib
import hmac
import json
import sqlite3
import time

TOLERANCE_SECONDS = 300


def sign(secret, timestamp, body):
    """Return the hex signature for `body` (bytes) at `timestamp` (str)."""
    message = timestamp.encode("ascii") + b"." + body
    return hmac.new(secret, message, hashlib.sha256).hexdigest()


class EventStore:
    """Processed event ids, kept in a table whose primary key is the event id.

    The unique key is the guard. Two deliveries of one event can arrive at the
    same moment; a "select, then insert" check lets both through, a unique key
    lets one insert win.
    """

    def __init__(self, connection):
        self.connection = connection
        with self.connection:
            self.connection.execute(
                "CREATE TABLE IF NOT EXISTS webhook_events ("
                " event_id TEXT PRIMARY KEY,"
                " received_at INTEGER NOT NULL)"
            )

    def process_once(self, event_id, received_at, work):
        """Record `event_id` and run `work` in one database transaction.

        Returns False when the id is already recorded. When `work` raises, the
        record is rolled back and the error propagates, so the sender's retry
        is processed instead of being dropped as a duplicate.

        The transaction is opened and closed here with BEGIN, COMMIT and
        ROLLBACK, so the rollback also happens on a connection in autocommit
        mode, where `with connection:` opens no transaction.
        """
        if not self.connection.in_transaction:
            self.connection.execute("BEGIN")
        try:
            try:
                self.connection.execute(
                    "INSERT INTO webhook_events (event_id, received_at)"
                    " VALUES (?, ?)",
                    (event_id, received_at),
                )
            except sqlite3.IntegrityError:
                self._end("ROLLBACK")
                return False
            work()
        except BaseException:
            self._end("ROLLBACK")
            raise
        self._end("COMMIT")
        return True

    def _end(self, statement):
        if self.connection.in_transaction:
            self.connection.execute(statement)


def handle(secret, store, timestamp, signature, body, process,
           now=None, tolerance=TOLERANCE_SECONDS):
    """Handle one delivery. Returns (http_status, reason).

    secret     bytes, the shared signing secret
    store      an EventStore
    timestamp  str, the value of the provider's timestamp header
    signature  str, the value of the provider's signature header (hex)
    body       bytes, the raw request body
    process    callable(event dict), your work for a new event
    """
    if not timestamp or not signature:
        return 400, "missing signature headers"
    try:
        expected = sign(secret, timestamp, body)
        sent_at = int(timestamp)
    except ValueError:
        return 400, "bad timestamp"
    try:
        sent = signature.encode("utf-8")
    except UnicodeEncodeError:
        return 400, "bad signature"
    # Constant-time compare: `==` returns at the first differing byte, which
    # leaks how much of a guessed signature was right.
    if not hmac.compare_digest(expected.encode("ascii"), sent):
        return 400, "bad signature"
    # The timestamp is covered by the signature, so it is trusted only after
    # the compare. A captured delivery cannot be replayed after the window.
    now = int(time.time()) if now is None else now
    if abs(now - sent_at) > tolerance:
        return 400, "stale timestamp"
    try:
        event = json.loads(body)
        event_id = event["id"]
    except (ValueError, KeyError, TypeError):
        return 400, "bad payload"
    if not isinstance(event_id, str) or not event_id:
        return 400, "bad payload"
    if store.process_once(event_id, now, lambda: process(event)):
        return 200, "processed"
    return 200, "duplicate"
