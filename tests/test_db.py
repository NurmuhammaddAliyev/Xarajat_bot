"""Baza qatlami: SQLite va (TEST_DATABASE_URL berilsa) PostgreSQL."""

from helpers import OWNER, STRANGER, UseDatabase, count_rows, postgres_variant

import unittest
from datetime import datetime

import db


class DatabaseTests(UseDatabase, unittest.TestCase):
    def setUp(self):
        self.use_database()

    def test_roundtrip_types(self):
        when = datetime(2026, 12, 21, 23, 59, 59)
        big = 5_000_000_000  # 32 bitdan katta
        eid = db.add_expense(OWNER, "Кофе o'g'il uchun ‘test’", big, when)
        self.assertIsInstance(eid, int)
        e = db.get_entry(OWNER, eid)
        self.assertEqual((e.name, e.amount, e.at, e.kind), ("Кофе o'g'il uchun ‘test’", big, when, "expense"))
        self.assertIsInstance(e.amount, int)

        total = db.total_between(OWNER, datetime(2026, 12, 21), datetime(2026, 12, 22))
        self.assertEqual(total, big)
        self.assertIs(type(total), int)  # Decimal emas
        self.assertEqual(db.total_between(OWNER, datetime(2026, 12, 22), datetime(2026, 12, 23)), 0)

    def test_income_is_separate_from_expense(self):
        day = (datetime(2026, 12, 21), datetime(2026, 12, 22))
        db.add_expense(OWNER, "Non", 8000, datetime(2026, 12, 21, 9))
        iid = db.add_income(OWNER, "Oylik", 5_000_000, datetime(2026, 12, 21, 10))
        self.assertEqual(db.total_between(OWNER, *day), 8000)
        self.assertEqual(db.total_between(OWNER, *day, kind=db.INCOME), 5_000_000)
        self.assertEqual([e.name for e in db.get_expenses(OWNER, *day)], ["Non"])
        self.assertEqual([e.name for e in db.get_incomes(OWNER, *day)], ["Oylik"])
        self.assertEqual(len(db.get_entries(OWNER, *day)), 2)
        self.assertEqual(db.count_between(OWNER, *day), 2)
        self.assertTrue(db.get_entry(OWNER, iid).is_income)

    def test_range_is_half_open_and_per_user(self):
        db.add_expense(OWNER, "a", 1, datetime(2026, 12, 21, 0, 0, 0))
        db.add_expense(OWNER, "b", 2, datetime(2026, 12, 21, 23, 59, 59))
        db.add_expense(OWNER, "c", 4, datetime(2026, 12, 22, 0, 0, 0))
        db.add_expense(STRANGER, "d", 8, datetime(2026, 12, 21, 12, 0, 0))
        got = db.get_expenses(OWNER, datetime(2026, 12, 21), datetime(2026, 12, 22))
        self.assertEqual([e.name for e in got], ["a", "b"])
        self.assertEqual(db.count_between(STRANGER, datetime(2026, 12, 21), datetime(2026, 12, 22)), 1)

    def test_delete_only_own(self):
        eid = db.add_expense(OWNER, "x", 100, datetime(2026, 12, 21, 9, 0))
        self.assertIsNone(db.delete_entry(STRANGER, eid))
        self.assertIsNotNone(db.get_entry(OWNER, eid))
        deleted = db.delete_entry(OWNER, eid)
        self.assertEqual((deleted.id, deleted.name, deleted.amount), (eid, "x", 100))
        self.assertIsNone(db.delete_entry(OWNER, eid))

    def test_last_entries_newest_first(self):
        db.add_expense(OWNER, "old", 1, datetime(2026, 12, 1))
        db.add_income(OWNER, "new", 2, datetime(2026, 12, 2))
        self.assertEqual([e.name for e in db.last_entries(OWNER, 10)], ["new", "old"])

    def test_bad_values_rejected(self):
        for kind, amount in (("expense", 0), ("expense", -5), ("other", 5)):
            with self.subTest(kind=kind, amount=amount), self.assertRaises(Exception):
                db.add_entry(OWNER, kind, "x", amount, datetime(2026, 12, 1))
        self.assertEqual(count_rows(), 0)

    def test_settings(self):
        self.assertIsNone(db.get_monthly_limit(OWNER))
        db.set_monthly_limit(OWNER, 3_000_000)
        db.set_monthly_limit(OWNER, 4_000_000)  # yangilash (upsert)
        self.assertEqual(db.get_monthly_limit(OWNER), 4_000_000)
        self.assertIsNone(db.get_monthly_limit(STRANGER))
        db.set_monthly_limit(OWNER, None)
        self.assertIsNone(db.get_monthly_limit(OWNER))

        self.assertTrue(db.reminder_enabled(OWNER))  # odatda yoqilgan
        db.set_reminder(OWNER, False)
        self.assertFalse(db.reminder_enabled(OWNER))
        db.set_reminder(OWNER, True)
        self.assertTrue(db.reminder_enabled(OWNER))

    def test_postgres_connection_settings(self):
        if not db.using_postgres():
            self.skipTest("faqat PostgreSQL uchun")
        with db._connect() as conn:
            self.assertIsNone(conn.prepare_threshold)  # Neon pooler (PgBouncer) uchun
        pool = db._pg_pool()
        self.assertEqual((pool.min_size, pool.max_idle), (0, 120))  # bo'sh ulanishlar yopiladi

    def test_init_is_idempotent(self):
        db.add_expense(OWNER, "x", 100, datetime(2026, 12, 21, 9, 0))
        db.set_monthly_limit(OWNER, 1000)
        db.init_db()  # qayta ishga tushganda ma'lumot o'chmasligi kerak
        self.assertEqual(count_rows(), 1)
        self.assertEqual(db.get_monthly_limit(OWNER), 1000)


DatabaseTestsPostgres = postgres_variant(DatabaseTests)


if __name__ == "__main__":
    unittest.main()
