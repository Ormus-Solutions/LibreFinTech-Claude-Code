import os
import sqlite3
import unittest

SCHEMA = os.path.join(os.path.dirname(os.path.abspath(__file__)), "schema.sql")


class LedgerSchemaTest(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.db.execute("PRAGMA foreign_keys = ON")
        with open(SCHEMA, encoding="utf-8") as handle:
            self.db.executescript(handle.read())
        self.db.executemany(
            "INSERT INTO accounts (id, code, name, currency)"
            " VALUES (?, ?, ?, ?)",
            [(1, "1000", "Cash", "USD"),
             (2, "2000", "Customer balances", "USD"),
             (3, "1010", "Cash EUR", "EUR"),
             (4, "2010", "Customer balances EUR", "EUR")])
        self.db.commit()

    def draft(self, reference, entries):
        """Insert a transaction and its entries, not posted. Returns its id."""
        cursor = self.db.execute(
            "INSERT INTO transactions (reference, description)"
            " VALUES (?, ?)", (reference, "test"))
        for account_id, direction, amount_minor, currency in entries:
            self.db.execute(
                "INSERT INTO entries (transaction_id, account_id, direction,"
                " amount_minor, currency) VALUES (?, ?, ?, ?, ?)",
                (cursor.lastrowid, account_id, direction, amount_minor,
                 currency))
        return cursor.lastrowid

    def post(self, transaction_id):
        self.db.execute(
            "UPDATE transactions SET posted = 1 WHERE id = ?",
            (transaction_id,))

    def posted_deposit(self):
        transaction_id = self.draft("dep-1", [
            (1, "debit", 1500, "USD"), (2, "credit", 1500, "USD")])
        self.post(transaction_id)
        self.db.commit()
        return transaction_id

    def balance(self, account_id):
        return self.db.execute(
            "SELECT balance_minor FROM account_balances WHERE account_id = ?",
            (account_id,)).fetchone()[0]

    def refused(self, message, sql, parameters=()):
        with self.assertRaises(sqlite3.IntegrityError) as caught:
            self.db.execute(sql, parameters)
        self.assertIn(message, str(caught.exception))

    def test_balanced_transaction_posts(self):
        transaction_id = self.posted_deposit()
        posted = self.db.execute(
            "SELECT posted FROM transactions WHERE id = ?",
            (transaction_id,)).fetchone()[0]
        self.assertEqual(posted, 1)
        self.assertEqual(self.balance(1), 1500)
        self.assertEqual(self.balance(2), -1500)

    def test_unbalanced_transaction_is_refused(self):
        transaction_id = self.draft("dep-2", [
            (1, "debit", 1500, "USD"), (2, "credit", 1499, "USD")])
        self.refused("debits do not equal credits",
                     "UPDATE transactions SET posted = 1 WHERE id = ?",
                     (transaction_id,))
        self.db.rollback()
        self.assertEqual(self.balance(1), 0)

    def test_balance_is_checked_per_currency(self):
        # 1500 debit in USD against 1500 credit in EUR sums to zero as bare
        # numbers, and is still not a balanced transaction.
        transaction_id = self.draft("fx-1", [
            (1, "debit", 1500, "USD"), (4, "credit", 1500, "EUR")])
        self.refused("debits do not equal credits",
                     "UPDATE transactions SET posted = 1 WHERE id = ?",
                     (transaction_id,))

    def test_transaction_without_entries_is_refused(self):
        transaction_id = self.draft("empty-1", [])
        self.refused("transaction has no entries",
                     "UPDATE transactions SET posted = 1 WHERE id = ?",
                     (transaction_id,))

    def test_update_of_a_posted_entry_is_refused(self):
        self.posted_deposit()
        self.refused("entries are append-only",
                     "UPDATE entries SET amount_minor = 1 WHERE account_id = 1")
        self.assertEqual(self.balance(1), 1500)

    def test_delete_of_a_posted_entry_is_refused(self):
        self.posted_deposit()
        self.refused("entries are append-only",
                     "DELETE FROM entries WHERE account_id = 1")
        self.assertEqual(self.balance(1), 1500)

    def test_entry_added_to_a_posted_transaction_is_refused(self):
        transaction_id = self.posted_deposit()
        self.refused(
            "transaction is already posted",
            "INSERT INTO entries (transaction_id, account_id, direction,"
            " amount_minor, currency) VALUES (?, 1, 'debit', 1, 'USD')",
            (transaction_id,))

    def test_posted_transaction_cannot_change_or_go(self):
        transaction_id = self.posted_deposit()
        self.refused("posted transactions are immutable",
                     "UPDATE transactions SET posted = 0 WHERE id = ?",
                     (transaction_id,))
        self.refused("posted transactions are immutable",
                     "UPDATE transactions SET description = 'x' WHERE id = ?",
                     (transaction_id,))
        self.refused("posted transactions are immutable",
                     "DELETE FROM transactions WHERE id = ?",
                     (transaction_id,))

    def test_replace_of_a_posted_entry_is_refused(self):
        # REPLACE removes the old row without the delete trigger unless
        # recursive_triggers is ON. The rule must hold with it off.
        self.assertEqual(
            self.db.execute("PRAGMA recursive_triggers").fetchone()[0], 0)
        self.posted_deposit()
        other = self.draft("dep-2", [])
        entry_id = self.db.execute(
            "SELECT id FROM entries WHERE account_id = 1").fetchone()[0]
        self.refused(
            "entries are append-only",
            "INSERT OR REPLACE INTO entries (id, transaction_id, account_id,"
            " direction, amount_minor, currency)"
            " VALUES (?, ?, 1, 'debit', 1, 'USD')", (entry_id, other))
        self.assertEqual(self.balance(1), 1500)

    def test_replace_of_a_posted_transaction_is_refused(self):
        self.assertEqual(
            self.db.execute("PRAGMA recursive_triggers").fetchone()[0], 0)
        transaction_id = self.posted_deposit()
        other = self.draft("dep-2", [])
        self.refused(
            "transaction id or reference already exists",
            "INSERT OR REPLACE INTO transactions (id, reference, description)"
            " VALUES (?, 'dep-1', 'changed')", (transaction_id,))
        self.refused(
            "transaction id or reference already exists",
            "INSERT OR REPLACE INTO transactions (reference, description)"
            " VALUES ('dep-1', 'changed')")
        self.refused(
            "transaction id and reference are fixed",
            "UPDATE OR REPLACE transactions SET id = ? WHERE id = ?",
            (transaction_id, other))
        self.refused(
            "transaction id and reference are fixed",
            "UPDATE OR REPLACE transactions SET reference = 'dep-1'"
            " WHERE id = ?", (other,))
        row = self.db.execute(
            "SELECT description, posted FROM transactions WHERE id = ?",
            (transaction_id,)).fetchone()
        self.assertEqual(row, ("test", 1))
        self.assertEqual(self.balance(1), 1500)

    def test_replace_through_an_existing_id_is_refused(self):
        # The same rule with recursive_triggers off and on, for a row that
        # is named by its id alone and for one named by its unique key.
        transaction_id = self.posted_deposit()
        other = self.draft("dep-2", [])
        entry_id = self.db.execute(
            "SELECT id FROM entries WHERE account_id = 1").fetchone()[0]
        for recursive in ("OFF", "ON"):
            with self.subTest(recursive_triggers=recursive):
                self.db.execute("PRAGMA recursive_triggers = " + recursive)
                self.assertEqual(
                    self.db.execute("PRAGMA recursive_triggers").fetchone()[0],
                    1 if recursive == "ON" else 0)
                self.refused(
                    "transaction id or reference already exists",
                    "INSERT OR REPLACE INTO transactions"
                    " (id, reference, description)"
                    " VALUES (?, 'dep-3', 'changed')", (transaction_id,))
                self.refused(
                    "transaction id or reference already exists",
                    "INSERT OR REPLACE INTO transactions"
                    " (reference, description) VALUES ('dep-1', 'changed')")
                self.refused(
                    "account id or code already exists",
                    "INSERT OR REPLACE INTO accounts (id, code, name, currency)"
                    " VALUES (1, '9999', 'Other', 'GBP')")
                self.refused(
                    "account id or code already exists",
                    "INSERT OR REPLACE INTO accounts (code, name, currency)"
                    " VALUES ('1000', 'Other', 'GBP')")
                self.refused(
                    "entries are append-only",
                    "INSERT OR REPLACE INTO entries (id, transaction_id,"
                    " account_id, direction, amount_minor, currency)"
                    " VALUES (?, ?, 1, 'debit', 1, 'USD')", (entry_id, other))
                self.assertEqual(
                    self.db.execute(
                        "SELECT id, reference, description, posted"
                        " FROM transactions ORDER BY id").fetchall(),
                    [(transaction_id, "dep-1", "test", 1),
                     (other, "dep-2", "test", 0)])
                self.assertEqual(
                    self.db.execute(
                        "SELECT code, currency FROM accounts WHERE id = 1"
                    ).fetchone(), ("1000", "USD"))
                self.assertEqual(self.balance(1), 1500)

    def test_entry_of_a_draft_cannot_change_or_go(self):
        self.draft("dep-1", [(1, "debit", 1500, "USD")])
        self.refused("entries are append-only",
                     "UPDATE entries SET amount_minor = 1 WHERE account_id = 1")
        self.refused("entries are append-only",
                     "DELETE FROM entries WHERE account_id = 1")

    def test_direction_is_debit_or_credit(self):
        transaction_id = self.draft("dep-1", [])
        for direction in ("refund", "DEBIT", ""):
            with self.subTest(direction=direction):
                self.refused(
                    "CHECK constraint failed",
                    "INSERT INTO entries (transaction_id, account_id,"
                    " direction, amount_minor, currency)"
                    " VALUES (?, 1, ?, 100, 'USD')",
                    (transaction_id, direction))

    def test_posted_is_0_or_1(self):
        transaction_id = self.draft("dep-1", [
            (1, "debit", 1500, "USD"), (2, "credit", 1500, "USD")])
        self.refused("CHECK constraint failed",
                     "UPDATE transactions SET posted = 2 WHERE id = ?",
                     (transaction_id,))

    def test_balance_counts_posted_transactions_only(self):
        transaction_id = self.draft("dep-1", [
            (1, "debit", 1500, "USD"), (2, "credit", 1500, "USD")])
        self.assertEqual(self.balance(1), 0)
        self.assertEqual(self.balance(2), 0)
        self.post(transaction_id)
        self.assertEqual(self.balance(1), 1500)
        self.assertEqual(self.balance(2), -1500)

    def test_foreign_keys_keep_what_entries_point_to(self):
        transaction_id = self.draft("dep-1", [(1, "debit", 1500, "USD")])
        self.refused("FOREIGN KEY constraint failed",
                     "DELETE FROM accounts WHERE id = 1")
        self.refused("FOREIGN KEY constraint failed",
                     "DELETE FROM transactions WHERE id = ?",
                     (transaction_id,))
        self.refused(
            "FOREIGN KEY constraint failed",
            "INSERT INTO entries (transaction_id, account_id, direction,"
            " amount_minor, currency) VALUES (?, 99, 'debit', 1, 'USD')",
            (transaction_id,))
        self.refused(
            "FOREIGN KEY constraint failed",
            "INSERT INTO entries (transaction_id, account_id, direction,"
            " amount_minor, currency) VALUES (99, 1, 'debit', 1, 'USD')")

    def test_transaction_cannot_be_inserted_posted(self):
        self.refused(
            "a transaction is inserted with posted = 0",
            "INSERT INTO transactions (reference, description, posted)"
            " VALUES ('pre-1', 'test', 1)")

    def test_account_with_entries_keeps_its_currency(self):
        self.posted_deposit()
        self.refused("account with entries keeps its currency",
                     "UPDATE accounts SET currency = 'EUR' WHERE id = 1")
        self.refused(
            "account id or code already exists",
            "INSERT OR REPLACE INTO accounts (id, code, name, currency)"
            " VALUES (1, '1000', 'Cash', 'EUR')")
        self.refused("account id is fixed",
                     "UPDATE OR REPLACE accounts SET id = 1 WHERE id = 3")
        currency = self.db.execute(
            "SELECT currency FROM account_balances WHERE account_id = 1"
        ).fetchone()[0]
        self.assertEqual(currency, "USD")
        # An account that has no entries yet can still be corrected.
        self.db.execute("UPDATE accounts SET currency = 'GBP' WHERE id = 3")

    def test_account_is_not_replaced_through_its_code(self):
        # `code` is unique, so OR REPLACE would remove the account that
        # holds it. With foreign keys off nothing else stops that.
        self.posted_deposit()
        for foreign_keys in ("ON", "OFF"):
            with self.subTest(foreign_keys=foreign_keys):
                # The pragma does nothing inside an open transaction.
                self.db.rollback()
                self.db.execute("PRAGMA foreign_keys = " + foreign_keys)
                self.assertEqual(
                    self.db.execute("PRAGMA foreign_keys").fetchone()[0],
                    1 if foreign_keys == "ON" else 0)
                self.refused(
                    "account id or code already exists",
                    "INSERT OR REPLACE INTO accounts (code, name, currency)"
                    " VALUES ('1010', 'Other', 'GBP')")
                self.refused(
                    "account id or code already exists",
                    "INSERT OR REPLACE INTO accounts (code, name, currency)"
                    " VALUES ('1000', 'Other', 'GBP')")
                self.refused(
                    "account code is fixed",
                    "UPDATE OR REPLACE accounts SET code = '1000'"
                    " WHERE id = 3")
                self.refused("account code is fixed",
                             "UPDATE accounts SET code = '1011' WHERE id = 3")
                rows = self.db.execute(
                    "SELECT id, code, currency FROM accounts ORDER BY id"
                ).fetchall()
                self.assertEqual(rows, [
                    (1, "1000", "USD"), (2, "2000", "USD"),
                    (3, "1010", "EUR"), (4, "2010", "EUR")])
                self.assertEqual(self.balance(1), 1500)
        # The name is a label and can still be corrected.
        self.db.execute("UPDATE accounts SET name = 'Till' WHERE id = 1")

    def test_amount_must_be_a_positive_integer(self):
        for amount in (0, -5, 10.5, "abc"):
            with self.subTest(amount=amount):
                with self.assertRaises(sqlite3.IntegrityError):
                    self.draft("bad-%r" % (amount,), [
                        (1, "debit", amount, "USD")])
                self.db.rollback()

    def test_whole_number_text_or_float_is_stored_as_an_integer(self):
        # The INTEGER column converts '100' and 10.0 before the CHECK runs.
        self.draft("conv-1", [(1, "debit", "100", "USD"),
                              (2, "credit", 10.0, "USD")])
        stored = self.db.execute(
            "SELECT amount_minor, typeof(amount_minor) FROM entries"
            " ORDER BY id").fetchall()
        self.assertEqual(stored, [(100, "integer"), (10, "integer")])

    def test_entry_currency_must_match_its_account(self):
        with self.assertRaises(sqlite3.IntegrityError) as caught:
            self.draft("cur-1", [(1, "debit", 100, "EUR")])
        self.assertIn("entry currency differs", str(caught.exception))

    def test_same_reference_cannot_post_twice(self):
        self.posted_deposit()
        with self.assertRaises(sqlite3.IntegrityError):
            self.draft("dep-1", [])

    def test_ids_are_positive(self):
        # With a row of id -1 the insert guards refused every insert that
        # leaves the id out: SQLite gives NEW.id as -1 there.
        inserts = (
            "INSERT INTO accounts (id, code, name, currency)"
            " VALUES (?, 'neg', 'Negative', 'USD')",
            "INSERT INTO transactions (id, reference, description)"
            " VALUES (?, 'neg', 'test')",
            "INSERT INTO entries (id, transaction_id, account_id, direction,"
            " amount_minor, currency) VALUES (?, 1, 1, 'debit', 100, 'USD')")
        self.draft("ids-1", [])
        for sql in inserts:
            for row_id in (-1, 0):
                with self.subTest(sql=sql[:24], row_id=row_id):
                    self.refused("CHECK constraint failed: id > 0",
                                 sql, (row_id,))
        self.db.execute("INSERT INTO accounts (code, name, currency)"
                        " VALUES ('3000', 'Fees', 'USD')")
        self.posted_deposit()

    def test_total_past_the_64_bit_limit_is_an_error(self):
        # Written down in the README under what the template does not
        # cover: SQLite's SUM raises instead of giving a wrong total.
        largest = 2 ** 63 - 1
        twice = self.draft("big-0", [
            (1, "debit", largest, "USD"), (1, "debit", largest, "USD"),
            (2, "credit", largest, "USD"), (2, "credit", largest, "USD")])
        with self.assertRaises(sqlite3.OperationalError) as caught:
            self.post(twice)
        self.assertIn("integer overflow", str(caught.exception))
        self.db.rollback()
        for reference in ("big-1", "big-2"):
            self.post(self.draft(reference, [
                (1, "debit", largest, "USD"), (2, "credit", largest, "USD")]))
        for read in (lambda: self.balance(1), lambda: self.db.execute(
                "SELECT * FROM account_balances").fetchall()):
            with self.assertRaises(sqlite3.OperationalError) as caught:
                read()
            self.assertIn("integer overflow", str(caught.exception))
        self.assertEqual(self.balance(3), 0)

    def test_connection_can_switch_two_kinds_of_rule_off(self):
        # Also written down there: the CHECK rules and the foreign keys
        # hold only while no connection switches them off. No pragma
        # switches the triggers off; the test below shows what does.
        transaction_id = self.posted_deposit()
        self.db.execute("PRAGMA ignore_check_constraints = ON")
        self.draft("off-1", [(1, "debit", 10.5, "USD")])
        self.db.rollback()
        self.db.execute("PRAGMA foreign_keys = OFF")
        self.db.execute("DELETE FROM accounts WHERE id = 1")
        self.db.rollback()
        self.refused("append-only", "DELETE FROM entries")
        self.refused("immutable", "DELETE FROM transactions WHERE id = ?",
                     (transaction_id,))

    @unittest.skipUnless(hasattr(sqlite3.Connection, "setconfig"),
                         "Connection.setconfig needs Python 3.12")
    def test_connection_can_switch_the_triggers_off(self):
        # Through SQLite's C API, not through SQL: after it, this
        # connection changes and removes posted rows.
        transaction_id = self.posted_deposit()
        self.db.setconfig(sqlite3.SQLITE_DBCONFIG_ENABLE_TRIGGER, False)
        self.db.execute("UPDATE entries SET amount_minor = 1")
        self.db.execute(
            "UPDATE transactions SET description = 'x' WHERE id = ?",
            (transaction_id,))
        self.db.execute("DELETE FROM entries")
        self.assertEqual(
            self.db.execute("SELECT count(*) FROM entries").fetchone()[0], 0)
        self.db.rollback()
        self.db.setconfig(sqlite3.SQLITE_DBCONFIG_ENABLE_TRIGGER, True)
        self.refused("append-only", "DELETE FROM entries")
        self.assertEqual(self.balance(1), 1500)

    def test_correction_is_a_reversing_transaction(self):
        self.posted_deposit()
        reversal = self.draft("dep-1-reversal", [
            (2, "debit", 1500, "USD"), (1, "credit", 1500, "USD")])
        self.post(reversal)
        self.db.commit()
        self.assertEqual(self.balance(1), 0)
        self.assertEqual(self.balance(2), 0)


if __name__ == "__main__":
    unittest.main()
