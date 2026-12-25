# Ledger schema template

A double-entry ledger schema in one file, [`schema.sql`](schema.sql), with a test that loads it and tries to break it.

## What it is for

A starting point for a ledger where the database, not the application, holds the rules:

- **Integer minor units.** `amount_minor` is an integer (cents for USD). A value that is not a whole number (`10.5`, `'abc'`) is refused by a `CHECK`, and so is zero or a negative amount. SQLite converts a whole number given as text or as a float (`'100'`, `10.0`) to an integer before the check, and stores the integer. The direction is not in the sign: the direction of an entry is its `direction` column, `debit` or `credit`.
- **A currency on every entry.** An entry's currency must be the currency of its account, and an account that has entries keeps its currency.
- **Debits equal credits.** A transaction starts with `posted = 0`; an insert with `posted = 1` is refused. Setting `posted = 1` is refused unless the transaction has entries and, for each currency, its debits equal its credits.
- **Append-only.** An `UPDATE` or `DELETE` on `entries` is always refused. A posted transaction cannot be changed, deleted or set back to not posted, and takes no new entries. The id and the reference of a transaction are fixed, and so are the id and the code of an account. An insert that names an existing id (or an existing transaction reference or account code) is refused, so `INSERT OR REPLACE` and `UPDATE OR REPLACE` cannot swap a row out; this holds with `PRAGMA recursive_triggers` on or off. Ids are positive: an insert with an id of zero or less is refused. A correction is a new transaction that reverses the old one.
- **One post per business event.** `transactions.reference` is unique, so a retry with the same reference does not post twice.
- **Balances.** The view `account_balances` sums the entries of posted transactions per account.

Write a transaction inside one database transaction: insert the row in `transactions`, insert its entries, then set `posted = 1`. When the last step is refused, roll back.

## Dialect

The file is written for SQLite and tested on SQLite only, through the `sqlite3` module of the Python standard library (SQLite 3.53.4 with Python 3.14.7 on the machine that ran the test). The rules are triggers that use SQLite's `RAISE(ABORT, ...)`, and the integer check uses SQLite's `typeof()`. For another database, treat the file as a description of the rules and write them again in that database's own terms, with this test as the list of cases to pass.

Each connection must run `PRAGMA foreign_keys = ON;`. SQLite does not enforce foreign keys without it, and the schema relies on them to refuse the removal of an account or a transaction that has entries.

## Run the test

From this folder:

```bash
python3 -m unittest -v
```

It runs 28 tests against an in-memory database: a balanced transaction posts, an unbalanced one is refused, an update, a delete or a replace of a posted entry is refused, and the other rules above. No network, no account, nothing to install.

## What it does not cover

- A chart of accounts, account types, or normal balances per account type.
- Currency conversion. A transaction with two currencies must balance in each one; an exchange needs its own accounts and rate handling.
- Accounting periods, period close, and reporting.
- Access control. The triggers stop a change through SQL; a person who can alter the schema can drop them. Limit who holds that right in your database. A connection can also switch off the `CHECK` rules (`PRAGMA ignore_check_constraints = ON`) and the foreign keys (`PRAGMA foreign_keys = OFF`) for itself; the triggers have no pragma, but a connection can switch them off for itself through SQLite's C API (`SQLITE_DBCONFIG_ENABLE_TRIGGER`; `Connection.setconfig` in Python 3.12 and later). So the rules hold for the connections that leave these switches alone.
- Totals past the 64-bit integer limit (9223372036854775807 minor units). SQLite's `SUM` then raises `integer overflow`: such a transaction is not posted, and once the posted entries of one account pass the limit, neither the balance of that account nor the whole view can be read. Cap the amounts in your application.
- Performance at scale: partitioning, balance snapshots, archiving.

`__init__.py` is empty. It is there so that `python3 -m unittest discover -s templates -p 'test_*.py'` from the repository root finds this folder's test.
