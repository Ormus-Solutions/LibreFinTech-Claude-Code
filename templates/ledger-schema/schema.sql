-- Double-entry ledger schema. Dialect: SQLite.
--
-- Amounts are integers in the currency's minor unit (cents for USD), never
-- floats. Every entry carries its own currency. Entries are append-only.
-- A transaction can be posted only when, for each currency, its debits
-- equal its credits. After that, the transaction and its entries are fixed:
-- a correction is a new transaction that reverses the old one.
--
-- How to write a transaction, inside one database transaction:
--   1. INSERT INTO transactions (reference, description) ...   (posted = 0)
--   2. INSERT INTO entries ...                                 (two or more)
--   3. UPDATE transactions SET posted = 1 WHERE id = ...
-- When step 3 is refused, roll back.
--
-- Each connection must run: PRAGMA foreign_keys = ON;
-- SQLite does not enforce foreign keys without it.
--
-- INSERT OR REPLACE and UPDATE OR REPLACE remove the row they collide with
-- and, unless PRAGMA recursive_triggers is ON, fire no delete trigger for
-- it. The insert guards and the fixed keys below close that path, so the
-- rules hold with that pragma on or off. Give a row a new id (or leave the
-- id out); an insert that names an existing id, account code or transaction
-- reference is refused.
--
-- Ids are positive. In a BEFORE INSERT trigger SQLite gives NEW.id as -1
-- when the insert leaves the id out (its documentation calls the value
-- undefined), so with a row of id -1 the insert guards would refuse every
-- insert that leaves the id out.

CREATE TABLE accounts (
    id        INTEGER PRIMARY KEY CHECK (id > 0),
    code      TEXT NOT NULL UNIQUE,
    name      TEXT NOT NULL,
    currency  TEXT NOT NULL CHECK (length(currency) = 3)
);

CREATE TABLE transactions (
    id           INTEGER PRIMARY KEY CHECK (id > 0),
    -- The caller's idempotency key: a retry of the same business event
    -- hits the unique key instead of posting twice.
    reference    TEXT NOT NULL UNIQUE,
    description  TEXT NOT NULL,
    posted       INTEGER NOT NULL DEFAULT 0 CHECK (posted IN (0, 1)),
    created_at   TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);

CREATE TABLE entries (
    id              INTEGER PRIMARY KEY CHECK (id > 0),
    transaction_id  INTEGER NOT NULL REFERENCES transactions (id),
    account_id      INTEGER NOT NULL REFERENCES accounts (id),
    direction       TEXT NOT NULL CHECK (direction IN ('debit', 'credit')),
    amount_minor    INTEGER NOT NULL
                    CHECK (typeof(amount_minor) = 'integer' AND amount_minor > 0),
    currency        TEXT NOT NULL CHECK (length(currency) = 3)
);

CREATE INDEX entries_transaction_id ON entries (transaction_id);
CREATE INDEX entries_account_id ON entries (account_id);

-- An account is not replaced, and its id and its code are fixed. Its
-- currency is fixed once it has entries: they were checked against it when
-- they were inserted.
CREATE TRIGGER accounts_insert_guard
BEFORE INSERT ON accounts
BEGIN
    SELECT RAISE(ABORT, 'account id or code already exists')
    WHERE EXISTS (
        SELECT 1 FROM accounts
        WHERE id = NEW.id OR code = NEW.code
    );
END;

CREATE TRIGGER accounts_update_guard
BEFORE UPDATE ON accounts
BEGIN
    SELECT RAISE(ABORT, 'account id is fixed')
    WHERE NEW.id <> OLD.id;
    SELECT RAISE(ABORT, 'account code is fixed')
    WHERE NEW.code <> OLD.code;
    SELECT RAISE(ABORT, 'account with entries keeps its currency')
    WHERE NEW.currency <> OLD.currency
      AND EXISTS (SELECT 1 FROM entries WHERE account_id = OLD.id);
END;

-- A transaction starts not posted, and never replaces another one.
CREATE TRIGGER transactions_insert_guard
BEFORE INSERT ON transactions
BEGIN
    SELECT RAISE(ABORT, 'a transaction is inserted with posted = 0')
    WHERE NEW.posted <> 0;
    SELECT RAISE(ABORT, 'transaction id or reference already exists')
    WHERE EXISTS (
        SELECT 1 FROM transactions
        WHERE id = NEW.id OR reference = NEW.reference
    );
END;

-- An entry joins only a transaction that is not posted yet, and only an
-- account of the same currency. It never replaces another entry.
CREATE TRIGGER entries_insert_guard
BEFORE INSERT ON entries
BEGIN
    SELECT RAISE(ABORT, 'entries are append-only')
    WHERE EXISTS (SELECT 1 FROM entries WHERE id = NEW.id);
    SELECT RAISE(ABORT, 'transaction is already posted')
    WHERE (SELECT posted FROM transactions WHERE id = NEW.transaction_id) = 1;
    SELECT RAISE(ABORT, 'entry currency differs from account currency')
    WHERE (SELECT currency FROM accounts WHERE id = NEW.account_id)
          <> NEW.currency;
END;

-- Append-only: an entry is never changed or removed.
CREATE TRIGGER entries_no_update
BEFORE UPDATE ON entries
BEGIN
    SELECT RAISE(ABORT, 'entries are append-only');
END;

CREATE TRIGGER entries_no_delete
BEFORE DELETE ON entries
BEGIN
    SELECT RAISE(ABORT, 'entries are append-only');
END;

-- The double-entry check, run when a transaction is posted.
CREATE TRIGGER transactions_post_balanced
BEFORE UPDATE OF posted ON transactions
WHEN OLD.posted = 0 AND NEW.posted = 1
BEGIN
    SELECT RAISE(ABORT, 'transaction has no entries')
    WHERE NOT EXISTS (
        SELECT 1 FROM entries WHERE transaction_id = NEW.id
    );
    SELECT RAISE(ABORT, 'debits do not equal credits')
    WHERE EXISTS (
        SELECT 1
        FROM entries
        WHERE transaction_id = NEW.id
        GROUP BY currency
        HAVING SUM(CASE direction
                       WHEN 'debit' THEN amount_minor
                       ELSE -amount_minor
                   END) <> 0
    );
END;

-- The id and the reference of a transaction are fixed, posted or not.
CREATE TRIGGER transactions_keys_fixed
BEFORE UPDATE ON transactions
WHEN NEW.id <> OLD.id OR NEW.reference <> OLD.reference
BEGIN
    SELECT RAISE(ABORT, 'transaction id and reference are fixed');
END;

-- A posted transaction is fixed.
CREATE TRIGGER transactions_no_update_posted
BEFORE UPDATE ON transactions
WHEN OLD.posted = 1
BEGIN
    SELECT RAISE(ABORT, 'posted transactions are immutable');
END;

CREATE TRIGGER transactions_no_delete_posted
BEFORE DELETE ON transactions
WHEN OLD.posted = 1
BEGIN
    SELECT RAISE(ABORT, 'posted transactions are immutable');
END;

-- Balance per account, from posted transactions only. Positive means the
-- debits are larger.
CREATE VIEW account_balances AS
SELECT a.id        AS account_id,
       a.code      AS code,
       a.currency  AS currency,
       COALESCE(SUM(CASE
                        WHEN t.posted = 1 AND e.direction = 'debit'
                            THEN e.amount_minor
                        WHEN t.posted = 1 AND e.direction = 'credit'
                            THEN -e.amount_minor
                        ELSE 0
                    END), 0) AS balance_minor
FROM accounts a
LEFT JOIN entries e ON e.account_id = a.id
LEFT JOIN transactions t ON t.id = e.transaction_id
GROUP BY a.id;
