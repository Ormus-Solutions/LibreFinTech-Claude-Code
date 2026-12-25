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

    The store opens its own connection to `path` and is the only one that
    begins, commits or rolls back on it. The connection is in one mode,
    `isolation_level=None`: sqlite3 opens no transaction by itself, and the
    store sends BEGIN IMMEDIATE, COMMIT and ROLLBACK. There is no connection
    of the caller to join, so no other mode and no open transaction of the
    caller can reach the store. `timeout` is sqlite3's: the seconds to wait
    for a lock that another connection holds.

    When the table cannot be made (the database is locked, for one), the
    error propagates.
    """

    def __init__(self, path, timeout=5.0):
        # cached_statements=0: every statement is compiled when it is run,
        # so the authorizer below sees each statement of `work`.
        self.connection = sqlite3.connect(
            path, timeout=timeout, isolation_level=None, cached_statements=0)
        try:
            self.connection.execute(
                "CREATE TABLE IF NOT EXISTS webhook_events ("
                " event_id TEXT PRIMARY KEY,"
                " received_at INTEGER NOT NULL)"
            )
        except BaseException:
            self.connection.close()
            raise

    def close(self):
        self.connection.close()

    def process_once(self, event_id, received_at, work):
        """Record `event_id` and run `work(connection)` in one transaction.

        Returns True when the event is new: the record and what `work` wrote
        through `connection` are committed together. Returns False when the
        id is already recorded; `work` is not called.

        In these cases the transaction is rolled back, nothing of the
        event is recorded, and the error propagates, so the sender's retry
        is processed instead of being dropped as a duplicate:

        - `work` raises.
        - BEGIN IMMEDIATE or COMMIT raises (the database is locked by
          another connection, for one).
        - The insert is refused for another reason than the unique key (a
          constraint you added, a `received_at` of None). That is an error,
          not a duplicate.

        `work` must write through the connection it is given, and must not
        end the transaction or touch the store's table. While `work` runs,
        the connection refuses these with sqlite3.DatabaseError ("not
        authorized"): COMMIT, ROLLBACK and BEGIN, which covers
        `connection.commit()`, `connection.rollback()`, `with connection:`
        and `connection.executescript()`; INSERT, UPDATE, DELETE, DROP,
        ALTER, CREATE INDEX and CREATE TRIGGER on `webhook_events`; and a
        second call of this store. Savepoints of `work` are its own
        business: the store has none, so no name can collide.

        A statement of `work` can roll the transaction back by itself
        (INSERT OR ROLLBACK, RAISE(ROLLBACK) in a trigger). Nothing of the
        event is recorded then, and the connection refuses every later
        statement of `work` the same way, so that none is committed
        outside the transaction. When `work` returns all the same,
        RuntimeError is raised.

        The refusal is the connection's authorizer. After `work` returns,
        the store checks that the transaction is still open and the record
        still there; when not, it rolls back what is open and raises
        RuntimeError. That check is what is left when `work` replaces the
        authorizer; see the README for what it cannot undo.

        `work` must not close the connection either: sqlite3.ProgrammingError
        propagates, nothing of the event is recorded, and this store cannot
        be used again.

        When a ROLLBACK itself raises, its error propagates, and the next
        call rolls the transaction back before it begins. It does the same
        with a transaction that was left open on the connection outside
        `work`.
        """
        connection = self.connection
        if connection.in_transaction:
            connection.execute("ROLLBACK")
        connection.execute("BEGIN IMMEDIATE")
        try:
            try:
                connection.execute(
                    "INSERT INTO webhook_events (event_id, received_at)"
                    " VALUES (?, ?)",
                    (event_id, received_at),
                )
            except sqlite3.IntegrityError:
                if not self._recorded(event_id):
                    raise  # another constraint: not recorded, no duplicate
                new = False
            else:
                connection.set_authorizer(self._authorize)
                try:
                    work(connection)
                finally:
                    connection.set_authorizer(None)
                if not connection.in_transaction:
                    raise RuntimeError(
                        "work ended the store's transaction")
                if not self._recorded(event_id):
                    raise RuntimeError(
                        "work removed the store's record of the event;"
                        " the event is left for a retry")
                new = True
            connection.execute("COMMIT" if new else "ROLLBACK")
        except BaseException:
            if connection.in_transaction:
                self._rollback()
            raise
        return new

    def _rollback(self):
        self.connection.execute("ROLLBACK")

    def _recorded(self, event_id):
        return self.connection.execute(
            "SELECT 1 FROM webhook_events WHERE event_id = ?",
            (event_id,)).fetchone() is not None

    # Where SQLite's authorizer names the table of a statement.
    _TABLE_FIRST = (
        sqlite3.SQLITE_INSERT, sqlite3.SQLITE_UPDATE, sqlite3.SQLITE_DELETE,
        sqlite3.SQLITE_DROP_TABLE)
    _TABLE_SECOND = (
        sqlite3.SQLITE_ALTER_TABLE, sqlite3.SQLITE_CREATE_INDEX,
        sqlite3.SQLITE_CREATE_TRIGGER, sqlite3.SQLITE_CREATE_TEMP_TRIGGER)

    def _authorize(self, action, arg1, arg2, database, source):
        # Called by SQLite for each statement it compiles while `work` runs:
        # the transaction and the table are the store's.
        if action == sqlite3.SQLITE_TRANSACTION:
            return sqlite3.SQLITE_DENY
        if action in self._TABLE_FIRST and arg1 == "webhook_events":
            return sqlite3.SQLITE_DENY
        if action in self._TABLE_SECOND and arg2 == "webhook_events":
            return sqlite3.SQLITE_DENY
        if not self.connection.in_transaction:
            # A statement of `work` rolled the transaction back by itself
            # (INSERT OR ROLLBACK, for one). Another one would be committed
            # at once, outside any transaction.
            return sqlite3.SQLITE_DENY
        return sqlite3.SQLITE_OK


def handle(secret, store, timestamp, signature, body, process,
           now=None, tolerance=TOLERANCE_SECONDS):
    """Handle one delivery. Returns (http_status, reason).

    secret     bytes, the shared signing secret
    store      an EventStore
    timestamp  str, the value of the provider's timestamp header
    signature  str, the value of the provider's signature header (hex)
    body       bytes, the raw request body
    process    callable(event dict, connection), your work for a new event;
               write through `connection`, the store's own, so that your
               rows commit or roll back together with the event id

    An error from `process` or from the store is not turned into an answer:
    it propagates, as `EventStore.process_once` describes.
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
    except (ValueError, KeyError, TypeError, RecursionError):
        # RecursionError: nested deeper than the parser goes.
        return 400, "bad payload"
    if not isinstance(event_id, str) or not event_id:
        return 400, "bad payload"
    try:
        event_id.encode("utf-8")
    except UnicodeEncodeError:
        # A lone surrogate ("\ud800"): the database cannot store it as text.
        return 400, "bad payload"
    if store.process_once(
            event_id, now, lambda connection: process(event, connection)):
        return 200, "processed"
    return 200, "duplicate"
