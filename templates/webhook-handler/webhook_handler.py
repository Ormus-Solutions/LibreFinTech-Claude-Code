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


# The values a statement of `work` may carry. sqlite3 binds exactly these
# types itself; any other value is first handed to an adapter, which is
# Python code that would run in the middle of the statement.
_PLAIN = (type(None), int, float, str, bytes)


def _plain(parameters):
    parameters = tuple(parameters)
    for value in parameters:
        if type(value) not in _PLAIN:
            raise TypeError(
                "a parameter must be None, int, float, str or bytes, not %s"
                % type(value).__name__)
    return parameters


class Transaction:
    """What `work` is given: two ways to run one SQL statement each.

    Every statement runs in the store's transaction, to its end, before the
    method returns. The connection itself is not handed out, so `work` has
    no `commit()`, `rollback()`, `close()`, `executescript()`, cursor or
    `set_authorizer()` to call. Parameters are positional (`?`), each one
    None, int, float, str or bytes; another type raises TypeError before
    the statement runs.

    After `work` has returned or raised, both methods raise RuntimeError.
    """

    def __init__(self, connection):
        self._connection = connection

    def execute(self, sql, parameters=()):
        """Run one statement. Returns its rows as a list of tuples."""
        parameters = _plain(parameters)
        return self._open().execute(sql, parameters).fetchall()

    def executemany(self, sql, rows):
        """Run one statement once for each row of parameters.

        `rows` is read to its end before the statement starts, so a
        generator cannot run other statements between two rows.
        """
        rows = [_plain(row) for row in rows]
        self._open().executemany(sql, rows)

    def _open(self):
        if self._connection is None:
            raise RuntimeError("the transaction of this event has ended")
        return self._connection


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
        self._connection = sqlite3.connect(
            path, timeout=timeout, isolation_level=None, cached_statements=0)
        try:
            self._connection.execute(
                "CREATE TABLE IF NOT EXISTS main.webhook_events ("
                " event_id TEXT PRIMARY KEY,"
                " received_at INTEGER NOT NULL)"
            )
        except BaseException:
            self._connection.close()
            raise

    def close(self):
        self._connection.close()

    def process_once(self, event_id, received_at, work):
        """Record `event_id` and run `work(transaction)` in one transaction.

        Returns True when the event is new: the record and what `work` wrote
        through `transaction` (a Transaction) are committed together.
        Returns False when the id is already recorded; `work` is not called.

        In these cases the transaction is rolled back, nothing of the
        event is recorded, and the error propagates, so the sender's retry
        is processed instead of being dropped as a duplicate:

        - `work` raises.
        - BEGIN IMMEDIATE or COMMIT raises (the database is locked by
          another connection, for one).
        - The insert is refused for another reason than the unique key (a
          constraint you added, a `received_at` of None). That is an error,
          not a duplicate.

        `work` writes through the two methods of `transaction` and nothing
        else. While it runs, SQLite's authorizer on the connection refuses
        these statements with sqlite3.DatabaseError ("not authorized"):

        - COMMIT, END, ROLLBACK and BEGIN: the transaction is the store's.
        - PRAGMA and ATTACH: the connection's settings and its one
          database file are the store's.
        - INSERT, UPDATE, DELETE, DROP, ALTER, CREATE INDEX and CREATE
          TRIGGER on `webhook_events`, also from a trigger on another
          table, and CREATE TABLE or CREATE VIEW of that name, temporary
          ones included.
        - A second call of this store.

        The store's own statements name `main.webhook_events`, so a
        temporary table that got the name another way (ALTER TABLE ...
        RENAME TO) is not read or written by the store. Savepoints of
        `work` are its own business: the store has none, so no name can
        collide.

        A statement of `work` can roll the transaction back by itself
        (INSERT OR ROLLBACK, RAISE(ROLLBACK) in a trigger). Nothing of the
        event is recorded then, and every later statement of `work` is
        refused the same way, so that none is committed outside the
        transaction. When `work` returns all the same, RuntimeError is
        raised.

        After `work` returns, the store checks that the transaction is
        still open and the record still there; when not, it rolls back
        what is open and raises RuntimeError. The check of the record is
        there for a `work` that reaches the connection behind the two
        methods; see the README for what it cannot undo then.

        `work` must not close the store either: sqlite3.ProgrammingError
        propagates, nothing of the event is recorded, and this store cannot
        be used again.

        When a ROLLBACK itself raises, its error propagates, and the next
        call rolls the transaction back before it begins.
        """
        connection = self._connection
        if connection.in_transaction:
            connection.execute("ROLLBACK")
        connection.execute("BEGIN IMMEDIATE")
        try:
            try:
                connection.execute(
                    "INSERT INTO main.webhook_events (event_id, received_at)"
                    " VALUES (?, ?)",
                    (event_id, received_at),
                )
            except sqlite3.IntegrityError:
                if not self._recorded(event_id):
                    raise  # another constraint: not recorded, no duplicate
                new = False
            else:
                transaction = Transaction(connection)
                connection.set_authorizer(self._authorize)
                try:
                    work(transaction)
                finally:
                    transaction._connection = None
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
        self._connection.execute("ROLLBACK")

    def _recorded(self, event_id):
        return self._connection.execute(
            "SELECT 1 FROM main.webhook_events WHERE event_id = ?",
            (event_id,)).fetchone() is not None

    _REFUSED = (
        sqlite3.SQLITE_TRANSACTION, sqlite3.SQLITE_PRAGMA,
        sqlite3.SQLITE_ATTACH)
    # Where SQLite's authorizer names the table of a statement.
    _TABLE_FIRST = (
        sqlite3.SQLITE_INSERT, sqlite3.SQLITE_UPDATE, sqlite3.SQLITE_DELETE,
        sqlite3.SQLITE_DROP_TABLE,
        sqlite3.SQLITE_CREATE_TABLE, sqlite3.SQLITE_CREATE_TEMP_TABLE,
        sqlite3.SQLITE_CREATE_VIEW, sqlite3.SQLITE_CREATE_TEMP_VIEW)
    _TABLE_SECOND = (
        sqlite3.SQLITE_ALTER_TABLE, sqlite3.SQLITE_CREATE_INDEX,
        sqlite3.SQLITE_CREATE_TRIGGER, sqlite3.SQLITE_CREATE_TEMP_TRIGGER)

    def _authorize(self, action, arg1, arg2, database, source):
        # Called by SQLite for each statement it compiles while `work` runs:
        # the transaction, the connection and the table are the store's.
        if action in self._REFUSED:
            return sqlite3.SQLITE_DENY
        table = None
        if action in self._TABLE_FIRST:
            table = arg1
        elif action in self._TABLE_SECOND:
            table = arg2
        # lower(): a new table or view comes with its name as `work` wrote it.
        if table is not None and table.lower() == "webhook_events":
            return sqlite3.SQLITE_DENY
        if not self._connection.in_transaction:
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
    process    callable(event dict, transaction), your work for a new event;
               write through `transaction` (a Transaction), so that your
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
            event_id, now, lambda transaction: process(event, transaction)):
        return 200, "processed"
    return 200, "duplicate"
