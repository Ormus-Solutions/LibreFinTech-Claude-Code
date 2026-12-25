# Webhook handler template

A webhook receiver in Python 3, standard library only. Copy `webhook_handler.py` into your service and adapt it.

## What it is for

A payment provider sends the same event more than once, and anyone can post to a public URL. The handler in this folder shows the three guards a money-moving webhook needs:

1. **Signature check.** It computes HMAC-SHA256 over the timestamp, a dot and the raw request body, and compares it with the signature that was sent, using `hmac.compare_digest` (a constant-time compare).
2. **Replay window.** A delivery whose signed timestamp is more than 300 seconds from now is refused (`TOLERANCE_SECONDS`).
3. **Process once.** The event id is inserted into a table whose primary key is that id, in the same database transaction as your work. A second delivery of the id hits the unique key and is answered as a duplicate. Only the unique key counts: an insert that is refused by another rule (a constraint you added to the table) raises `sqlite3.IntegrityError`, so an event that is not recorded is not answered as a duplicate. When your work raises, the transaction is rolled back, so the provider's retry is processed.

   The store owns that transaction from end to end, and the test covers each line here:

   - `EventStore(path)` opens its own `sqlite3` connection to the database file, in one mode: `isolation_level=None`, with `BEGIN IMMEDIATE`, then `COMMIT` or `ROLLBACK`, sent by the store. It takes a path, not a connection (a connection raises `TypeError`), so there is no other connection mode and no open transaction of yours for it to meet.
   - Your work is called as `process(event, connection)` with the store's connection, inside the transaction. Rows you write through it are committed together with the event id, or rolled back together with it. Use the connection only inside your work: a transaction left open on it at another time is rolled back by the store's next call.
   - While your work runs, the connection refuses what would break that, with `sqlite3.DatabaseError` (`not authorized`): `COMMIT`, `ROLLBACK` and `BEGIN` (so also `connection.commit()`, `connection.rollback()`, `with connection:` and `connection.executescript()`), a write to `webhook_events` or a change of it (`INSERT`, `UPDATE`, `DELETE`, `DROP`, `ALTER`, `CREATE INDEX`, `CREATE TRIGGER`), and a second call of the same store. When your work lets that error propagate, the retry is processed. When it catches the error and returns, the event and the work are committed whole.
   - A statement of your work can roll the transaction back by itself (`INSERT OR ROLLBACK`, `RAISE(ROLLBACK)` in a trigger). Nothing of the event is recorded then, and the connection refuses every later statement of your work in the same way, so none is committed outside the transaction. When your work catches all of that and returns, the store raises `RuntimeError`. The retry is processed.
   - Savepoints in your work are yours, under any name: the store uses none. A work that fails inside its own savepoint is rolled back whole.
   - Do not close the connection in your work: `sqlite3.ProgrammingError` propagates, nothing of the event is recorded, and that store is finished; make a new one.
   - The refusal is SQLite's authorizer, which the store sets on its connection for the time your work runs. After your work the store also checks that its transaction is still open and the event id still recorded; when not, it rolls back what is open and raises `RuntimeError`. One case is outside what the template covers: a work that replaces the authorizer (`connection.set_authorizer`) and then commits. What it committed stays committed, the event id included, so the retry is answered as a duplicate.

`handle(...)` returns a status and a reason: `(200, "processed")`, `(200, "duplicate")`, or `400` with `bad signature`, `stale timestamp`, `bad timestamp`, `bad payload` or `missing signature headers`. `bad payload` is a signed body that is not JSON, that nests deeper than Python's JSON parser goes, or that has no `id` that is a non-empty text the database can store (a lone surrogate such as `"\ud800"` is refused). An error from your work or from the store is not turned into an answer: it propagates out of `handle()`.

## Run the test

From this folder:

```bash
python3 -m unittest -v
```

It runs 38 tests, each against a database file in a temporary folder. No network, no account, nothing to install.

## Adapt it

- `sign()` uses one scheme: `HMAC-SHA256(secret, "<timestamp>." + raw_body)` as lowercase hex. Providers differ in header names, encoding and the signed string. Read your provider's documentation and change `sign()` and the header parsing to match it, or use the provider's own library for the check.
- Pass the raw body bytes. A body that a framework parsed and serialized again will not verify.
- `EventStore` runs on SQLite here. In your service, put the unique key on the event id in your own database, and keep the insert and your work in one transaction.
- Replace `process` with your own function. It receives the parsed event and the store's connection.
- Make one `EventStore` per thread or process: `sqlite3` refuses a connection in another thread than the one that made it (`sqlite3.ProgrammingError`). Two stores on one file share the unique key, so an event is processed by one of them.

## What it does not cover

- An HTTP server. `handle()` is a function; wire it to the route of your framework.
- A queue. The template runs your work inside the request. If the work is slow, record the event, answer 200, and process it from a queue.
- Secret rotation, more than one active secret, or a provider's own signature format.
- Event ordering. Events can arrive out of order; the handler does not sort them.
- Deleting old rows from the event table.
- Waiting for a lock. When another connection holds the database, the store raises `sqlite3.OperationalError` (`database is locked`) once its `timeout` has passed (`EventStore(path, timeout=5.0)`, in seconds): at `BEGIN IMMEDIATE` when the other connection is writing, at `COMMIT` when it is reading (in SQLite's default journal mode). In both cases the store rolls its transaction back first, so nothing of the event stays recorded and the provider's retry is processed. A second store that gets the same event while the first is at work on it raises that error too; it answers `duplicate` once the first has committed. When the `ROLLBACK` itself raises, its error propagates, and the next call of the store rolls the transaction back before it begins. `EventStore(path)` raises the same error when it cannot make its table.

`__init__.py` is empty. It is there so that `python3 -m unittest discover -s templates -p 'test_*.py'` from the repository root finds this folder's test.
