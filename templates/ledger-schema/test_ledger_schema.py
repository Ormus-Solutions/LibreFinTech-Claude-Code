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

    def test_amount_must_be_a_positive_integer(self):
        for amount in (0, -5, 10.5, "abc"):
            with self.subTest(amount=amount):
                with self.assertRaises(sqlite3.IntegrityError):
                    self.draft("bad-%r" % (amount,), [
                        (1, "debit", amount, "USD")])
                self.db.rollback()

    def test_entry_currency_must_match_its_account(self):
        with self.assertRaises(sqlite3.IntegrityError) as caught:
            self.draft("cur-1", [(1, "debit", 100, "EUR")])
        self.assertIn("entry currency differs", str(caught.exception))

    def test_same_reference_cannot_post_twice(self):
        self.posted_deposit()
        with self.assertRaises(sqlite3.IntegrityError):
            self.draft("dep-1", [])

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
