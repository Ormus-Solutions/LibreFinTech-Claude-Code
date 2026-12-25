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

    Make the store on a connection with no open transaction of your own, as
    for `process_once`: when one is open, RuntimeError is raised and nothing
    is written. On a connection made with autocommit=False one is always
    open, so there the table is created and committed together with what
    was pending.

    When the table cannot be made (the database is locked, for one), the
    error propagates and the store opens no transaction. On a connection
    made with autocommit=False a commit that fails leaves what was pending
    as it was, still pending.
    """

    def __init__(self, connection):
        self.connection = connection
        self._refuse_open_transaction("EventStore creates its table")
        self.connection.execute(
            "CREATE TABLE IF NOT EXISTS webhook_events ("
            " event_id TEXT PRIMARY KEY,"
            " received_at INTEGER NOT NULL)"
        )
        if self._always_open():
            self.connection.commit()

    def process_once(self, event_id, received_at, work):
        """Record `event_id` and run `work` in one database transaction.

        Returns False when the id is already recorded. When `work` raises, the
        record is rolled back and the error propagates, so the sender's retry
        is processed instead of being dropped as a duplicate. The same holds
        when a statement of the store raises (the insert or the commit on a
        locked database, for one): the transaction is rolled back before
        the error propagates. An insert that is refused for another reason
        than the unique key (a constraint you added, a `received_at` of
        None) is such an error, not a duplicate. When the ROLLBACK itself
        raises, its error propagates and the transaction stays open.

        The transaction is opened and closed here with BEGIN, COMMIT and
        ROLLBACK, so the rollback also happens on a connection in autocommit
        mode, where `with connection:` opens no transaction.

        Call it on a connection with no open transaction of your own: when
        one is open, RuntimeError is raised before anything is written. A
        connection made with autocommit=False (Python 3.12 and later) always
        has one open, so there the store joins it and ends it with commit()
        or rollback(): a duplicate undoes only its own insert, a new event
        commits what was pending, and a commit that fails rolls back what
        was pending.

        `work` must not commit or roll back on this connection. When it does,
        the record is deleted, so the event is left for a retry: an error
        from `work` propagates, and a `work` that returned gets RuntimeError.
        What `work` committed itself stays committed. When the store's
        clean-up fails there as well (the delete on a locked database, for
        one), its error propagates and the record stays, so the retry is
        answered as a duplicate.

        `work` must not name the store's savepoint, `webhook_event`, either.
        When it rolls back to it, the record is gone at the end: the whole
        transaction is rolled back, `work` included, and RuntimeError is
        raised, so the event is left for a retry.
        """
        connection = self.connection
        self._refuse_open_transaction("process_once opens and closes its own")
        opened = not connection.in_transaction
        if opened:
            connection.execute("BEGIN")
        try:
            # The savepoint undoes this insert alone, and it is gone as soon
            # as `work` commits or rolls back, which is how that is noticed.
            connection.execute("SAVEPOINT webhook_event")
            connection.execute(
                "INSERT INTO webhook_events (event_id, received_at)"
                " VALUES (?, ?)",
                (event_id, received_at),
            )
        except sqlite3.IntegrityError:
            self._undo(opened)
            if self._recorded(event_id):
                return False
            raise  # another constraint: nothing is recorded, so no duplicate
        except BaseException:
            # A locked database, for one: leave no transaction behind.
            self._undo(opened)
            raise
        try:
            work()
        except BaseException:
            if not self._undo(opened):
                self._forget(event_id)
            raise
        try:
            try:
                connection.execute("RELEASE webhook_event")
            except sqlite3.OperationalError:
                self._forget(event_id)
                raise RuntimeError(
                    "work must not commit or roll back on the store's"
                    " connection; the event is left for a retry") from None
            if not self._recorded(event_id):
                # `work` rolled back to the store's savepoint by its name.
                raise RuntimeError(
                    "work must not roll back the store's savepoint;"
                    " the event is left for a retry")
            self._end("COMMIT")
        except BaseException:
            # A locked database again: a reader on another connection lets
            # the insert through and stops the commit.
            if connection.in_transaction:
                self._end("ROLLBACK")
            raise
        return True

    def _refuse_open_transaction(self, why):
        if self.connection.in_transaction and not self._always_open():
            raise RuntimeError(
                "the connection has an open transaction; " + why)

    def _recorded(self, event_id):
        return self.connection.execute(
            "SELECT 1 FROM webhook_events WHERE event_id = ?",
            (event_id,)).fetchone() is not None

    def _always_open(self):
        # True for sqlite3.connect(..., autocommit=False), where commit()
        # and rollback() end one transaction and open the next.
        return getattr(self.connection, "autocommit", None) is False

    def _end(self, statement):
        if not self._always_open():
            self.connection.execute(statement)
        elif statement == "COMMIT":
            self.connection.commit()
        else:
            self.connection.rollback()

    def _undo(self, opened):
        """Roll the insert back, and the transaction when it was opened here.

        False when the savepoint is gone. Any other error ends the whole
        transaction, the caller's pending work included, and propagates.
        """
        try:
            self.connection.execute("ROLLBACK TO webhook_event")
            self.connection.execute("RELEASE webhook_event")
            undone = True
        except sqlite3.OperationalError:
            undone = False
        except BaseException:
            if self.connection.in_transaction:
                self._end("ROLLBACK")
            raise
        if opened and self.connection.in_transaction:
            self._end("ROLLBACK")
        return undone

    def _forget(self, event_id):
        """Delete a record that `work` committed, in a transaction of its own."""
        try:
            if self.connection.in_transaction:
                self._end("ROLLBACK")
            if not self.connection.in_transaction:
                self.connection.execute("BEGIN")
            self.connection.execute(
                "DELETE FROM webhook_events WHERE event_id = ?", (event_id,))
            self._end("COMMIT")
        except BaseException:
            # The record stays, but no transaction does.
            if self.connection.in_transaction:
                self._end("ROLLBACK")
            raise


def handle(secret, store, timestamp, signature, body, process,
           now=None, tolerance=TOLERANCE_SECONDS):
    """Handle one delivery. Returns (http_status, reason).

    secret     bytes, the shared signing secret
    store      an EventStore
    timestamp  str, the value of the provider's timestamp header
    signature  str, the value of the provider's signature header (hex)
    body       bytes, the raw request body
    process    callable(event dict), your work for a new event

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
    if store.process_once(event_id, now, lambda: process(event)):
        return 200, "processed"
    return 200, "duplicate"
