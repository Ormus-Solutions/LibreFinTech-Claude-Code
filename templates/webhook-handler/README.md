# Webhook handler template

A webhook receiver in Python 3, standard library only. Copy `webhook_handler.py` into your service and adapt it.

## What it is for

A payment provider sends the same event more than once, and anyone can post to a public URL. The handler in this folder shows the three guards a money-moving webhook needs:

1. **Signature check.** It computes HMAC-SHA256 over the timestamp, a dot and the raw request body, and compares it with the signature that was sent, using `hmac.compare_digest` (a constant-time compare).
2. **Replay window.** A delivery whose signed timestamp is more than 300 seconds from now is refused (`TOLERANCE_SECONDS`).
3. **Process once.** The event id is inserted into a table whose primary key is that id, in the same database transaction as your work. A second delivery of the id hits the unique key and is answered as a duplicate. Only the unique key counts: an insert that is refused by another rule (a constraint you added to the table) raises `sqlite3.IntegrityError`, so an event that is not recorded is not answered as a duplicate. When your work raises, the insert is rolled back, so the provider's retry is processed. `EventStore` opens and closes that transaction itself (`BEGIN`, then `COMMIT` or `ROLLBACK`), so this also holds on a `sqlite3` connection in autocommit mode.

   Two rules come with that transaction, and the test covers both:

   - Give `EventStore` a connection with no open transaction of your own. When one is open, `EventStore(connection)` and `handle()` raise `RuntimeError` before they write anything, and your pending work stays as it was. A connection made with `autocommit=False` (Python 3.12 and later) always has a transaction open, so the store cannot tell: there `EventStore(connection)` commits what was pending together with its table, a duplicate undoes only its own insert, a new event commits what was pending, and a commit that fails rolls back what was pending.
   - Your work must not commit or roll back on that connection (`with connection:` commits). When it does, the store deletes the event id again, so the retry is processed: an error from your work propagates, and work that returned gets a `RuntimeError`. What your work committed itself stays committed, so the retry runs it again. One case is left open: when the store's clean-up fails there as well (the delete, when the database is locked at that moment), its error propagates and the event id stays recorded, so the retry is answered as a duplicate. Your work must not name the store's savepoint, `webhook_event`, either: when it rolls back to it, the store rolls the whole transaction back, your work included, and raises `RuntimeError`, so the retry is processed.

`handle(...)` returns a status and a reason: `(200, "processed")`, `(200, "duplicate")`, or `400` with `bad signature`, `stale timestamp`, `bad timestamp`, `bad payload` or `missing signature headers`. `bad payload` is a signed body that is not JSON, that nests deeper than Python's JSON parser goes, or that has no `id` that is a non-empty text the database can store (a lone surrogate such as `"\ud800"` is refused). An error from your work or from the store is not turned into an answer: it propagates out of `handle()`.

## Run the test

From this folder:

```bash
python3 -m unittest -v
```

It runs 34 tests: 29 against an in-memory SQLite database and five against database files in a temporary folder. No network, no account, nothing to install.

## Adapt it

- `sign()` uses one scheme: `HMAC-SHA256(secret, "<timestamp>." + raw_body)` as lowercase hex. Providers differ in header names, encoding and the signed string. Read your provider's documentation and change `sign()` and the header parsing to match it, or use the provider's own library for the check.
- Pass the raw body bytes. A body that a framework parsed and serialized again will not verify.
- `EventStore` runs on SQLite here. In your service, put the unique key on the event id in your own database, and keep the insert and your work in one transaction.
- Replace `process` with your own function. It receives the parsed event.

## What it does not cover

- An HTTP server. `handle()` is a function; wire it to the route of your framework.
- A queue. The template runs your work inside the request. If the work is slow, record the event, answer 200, and process it from a queue.
- Secret rotation, more than one active secret, or a provider's own signature format.
- Event ordering. Events can arrive out of order; the handler does not sort them.
- Deleting old rows from the event table.
- Waiting for a lock. When another connection holds the database, the store raises `sqlite3.OperationalError` (`database is locked`) once the connection's timeout has passed: at the insert when the other connection is writing, at the commit when it is reading (in SQLite's default journal mode). In both cases the store rolls its transaction back first, so nothing of the event stays recorded, no transaction of the store stays open on your connection, and the provider's retry is processed. On an `autocommit=False` connection that rollback takes your pending work with it when the commit failed. When the `ROLLBACK` itself raises, its error propagates and the transaction stays open. `EventStore(connection)` raises the same error when it cannot make its table, and opens no transaction; on an `autocommit=False` connection a commit that fails there leaves your pending work pending.

`__init__.py` is empty. It is there so that `python3 -m unittest discover -s templates -p 'test_*.py'` from the repository root finds this folder's test.
