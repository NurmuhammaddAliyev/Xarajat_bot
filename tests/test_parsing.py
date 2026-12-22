"""Matnni tushunish, kategoriyalar, sanalar va limit ogohlantirishi (bazasiz testlar)."""

import helpers  # noqa: F401  (sozlamalarni birinchi o'rnatadi)

import unittest

import utils
from datetime import date, datetime

from categories import OTHER, categorize
from reports import limit_alert
from utils import (
    INCOME,
    compare_periods,
    parse_amount,
    parse_entry,
    parse_line,
    parse_month_arg,
    week_range,
)


class ParseExpenseTests(unittest.TestCase):
    def test_valid(self):
        cases = {
            "non 8000": ("Non", 8000),
            "benzin 150000": ("Benzin", 150000),
            "benzin 150 000": ("Benzin", 150000),
            "benzin 150.000": ("Benzin", 150000),
            "benzin 150,000 so'm": ("Benzin", 150000),
            "Ai-92 benzin 150 000": ("Ai-92 benzin", 150000),
            "benzin 92 150000": ("Benzin 92", 150000),
            "obed 45 ming": ("Obed", 45000),
            "taksi 25k": ("Taksi", 25000),
            "ijara 2.5 mln": ("Ijara", 2500000),
            "ijara 1,2 mln": ("Ijara", 1200000),
            "8000 non": ("Non", 8000),
            "150 000 benzin": ("Benzin", 150000),
            "  sut:   12000  ": ("Sut", 12000),
            "dori - 35000": ("Dori", 35000),
            "кофе 20000": ("Кофе", 20000),
            "o'g'il uchun kiyim 350000": ("O'g'il uchun kiyim", 350000),
            "8000 kofe": ("Kofe", 8000),
        }
        for text, (name, amount) in cases.items():
            with self.subTest(text=text):
                parsed = parse_line(text)
                self.assertIsNotNone(parsed, text)
                self.assertEqual((parsed.name, parsed.amount), (name, amount))

    def test_invalid(self):
        for text in ["", "salom", "8000", "non", "non 0", "123 456", "/bugun", "non -",
                     "5 mln", "45 ming", "8000 so'm", "3 mln so'm", "mln 5"]:
            with self.subTest(text=text):
                self.assertIsNone(parse_line(text))


class ParseIncomeTests(unittest.TestCase):
    def test_income(self):
        cases = {
            "+5 000 000 oylik": ("Oylik", 5_000_000),
            "+ oylik 5000000": ("Oylik", 5_000_000),
            "+5 mln": ("Kirim", 5_000_000),
            "+300 000": ("Kirim", 300_000),
            "+ijara puli 2 mln": ("Ijara puli", 2_000_000),
        }
        for text, (name, amount) in cases.items():
            with self.subTest(text=text):
                parsed = parse_entry(text)
                self.assertIsNotNone(parsed, text)
                self.assertEqual((parsed.name, parsed.amount, parsed.kind), (name, amount, INCOME))

    def test_expense_via_parse_entry(self):
        for text in ("non 8000", "-8000 non", "− non 8000"):
            with self.subTest(text=text):
                parsed = parse_entry(text)
                self.assertEqual((parsed.name, parsed.amount, parsed.kind), ("Non", 8000, "expense"))

    def test_invalid(self):
        for text in ("+", "+salom", "+0", "+oylik"):
            with self.subTest(text=text):
                self.assertIsNone(parse_entry(text))

    def test_parse_amount(self):
        self.assertEqual(parse_amount("3 000 000"), 3_000_000)
        self.assertEqual(parse_amount("3 mln"), 3_000_000)
        self.assertEqual(parse_amount("500k"), 500_000)
        self.assertEqual(parse_amount("2,5 mln so'm"), 2_500_000)
        for bad in ("", "abc", "0", "3 000 000 non"):
            with self.subTest(bad=bad):
                self.assertIsNone(parse_amount(bad))


class CategoryTests(unittest.TestCase):
    def test_categories(self):
        cases = {
            "Non": "Oziq-ovqat",
            "go’sht": "Oziq-ovqat",          # boshqacha apostrof
            "Гўшт": "Oziq-ovqat",            # kirill
            "нон": "Oziq-ovqat",
            "suv": "Oziq-ovqat",
            "Korzinka": "Oziq-ovqat",
            "kartoshkalar": "Oziq-ovqat",
            "Benzin": "Transport",
            "Ai-92 benzin": "Transport",
            "benzinga": "Transport",
            "бензин": "Transport",
            "taksi": "Transport",
            "suv puli": "Kommunal, ijara, aloqa",  # ikki so'zli kalit "suv" dan ustun
            "svet": "Kommunal, ijara, aloqa",
            "Gaz": "Kommunal, ijara, aloqa",
            "gaz quyish": "Transport",
            "obed": "Kafe va tushlik",
            "choyxona": "Kafe va tushlik",
            "choy": "Oziq-ovqat",
            "dori": "Sog'liq",
            "dorilar": "Sog'liq",
            "tish pastasi": "Uy-ro'zg'or",
            "kir yuvish mashinasi": "Uy-ro'zg'or",
            "kiyim": "Kiyim",
            "daftar": "Ta'lim va bolalar",
            "to'yga sovg'a": "To'y va sovg'alar",
        }
        for name, expected in cases.items():
            with self.subTest(name=name):
                self.assertEqual(categorize(name).name, expected)

    def test_unknown_is_other(self):
        for name in ("xyz", "Qarz qaytardim", "Avans"):
            with self.subTest(name=name):
                self.assertEqual(categorize(name), OTHER)


class PeriodTests(unittest.TestCase):
    def test_month_arg(self):
        today = date(2026, 12, 21)
        self.assertEqual(parse_month_arg([], today), (2026, 12))
        self.assertEqual(parse_month_arg(["11"], today), (2026, 11))
        self.assertEqual(parse_month_arg(["noyabr"], today), (2026, 11))
        self.assertEqual(parse_month_arg(["2025-03"], today), (2025, 3))
        self.assertEqual(parse_month_arg(["03.2025"], today), (2025, 3))
        self.assertEqual(parse_month_arg(["iyun"], date(2026, 3, 1)), (2025, 6))  # hali kelmagan oy -> o'tgan yil
        self.assertEqual(parse_month_arg(["sentyabr"], today), (2026, 9))
        for bad in (["13"], ["iyu"], ["abc"], ["0"]):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                parse_month_arg(bad, today)

    def test_week_starts_monday(self):
        start, end = week_range(date(2026, 12, 24))  # payshanba
        self.assertEqual(start, datetime(2026, 12, 21))
        self.assertEqual(end, datetime(2026, 12, 28))

    def test_compare_current_month_uses_same_days(self):
        p = compare_periods(2026, 12, date(2026, 12, 21))
        self.assertTrue(p.partial)
        self.assertEqual(p.cur, (datetime(2026, 12, 1), datetime(2026, 12, 22)))
        self.assertEqual(p.prev, (datetime(2026, 11, 1), datetime(2026, 11, 22)))
        self.assertEqual((p.cur_label, p.prev_label), ("Dekabr 1–21", "Noyabr 1–21"))

    def test_compare_clamps_short_previous_month(self):
        p = compare_periods(2027, 3, date(2027, 3, 31))
        self.assertEqual(p.prev, (datetime(2027, 2, 1), datetime(2027, 3, 1)))
        self.assertEqual(p.prev_label, "Fevral 1–28")

    def test_compare_past_month_is_full(self):
        p = compare_periods(2026, 1, date(2026, 12, 21))
        self.assertFalse(p.partial)
        self.assertEqual(p.cur, (datetime(2026, 1, 1), datetime(2026, 2, 1)))
        self.assertEqual(p.prev, (datetime(2025, 12, 1), datetime(2026, 1, 1)))
        self.assertEqual((p.cur_label, p.prev_label), ("Yanvar 2026", "Dekabr 2025"))


class UserIdsTests(unittest.TestCase):
    def test_reads_one_or_many(self):
        from config import _read_user_ids

        for raw, expected in [
            (None, ()),
            ("  ", ()),
            ("111", (111,)),
            (" 111 ", (111,)),
            ("111,222", (111, 222)),
            (" 111 , 222, ", (111, 222)),
            ("111,222,111", (111, 222)),
        ]:
            with self.subTest(raw=raw):
                self.assertEqual(_read_user_ids(raw), expected)

    def test_rejects_non_numbers(self):
        from config import _read_user_ids

        for raw in ("abc", "111,abc", "111 222", "111;222"):
            with self.subTest(raw=raw), self.assertRaises(SystemExit):
                _read_user_ids(raw)


class DatabaseUrlTests(unittest.TestCase):
    URL = "postgresql://u:secret@ep-x-pooler.eu-central-1.aws.neon.tech/neondb?sslmode=require&channel_binding=require"

    def test_cleans_common_paste_mistakes(self):
        from config import _read_database_url

        for raw in (self.URL, f"  {self.URL}  ", f"'{self.URL}'", f'"{self.URL}"', f"psql '{self.URL}'"):
            with self.subTest(raw=raw):
                self.assertEqual(_read_database_url(raw), self.URL)
        self.assertEqual(_read_database_url(""), "")
        self.assertEqual(_read_database_url(None), "")

    def test_rejects_garbage_without_leaking_it(self):
        from config import _read_database_url

        with self.assertRaises(SystemExit) as ctx:
            _read_database_url("ep-x.neon.tech secret-password")
        self.assertNotIn("secret-password", str(ctx.exception))


class LimitAlertTests(unittest.TestCase):
    L = 1_000_000

    def test_no_limit(self):
        self.assertIsNone(limit_alert(0, 5_000_000, None))

    def test_below_80(self):
        self.assertIsNone(limit_alert(100_000, 790_000, self.L))

    def test_crossing_80(self):
        text = limit_alert(790_000, 800_000, self.L)
        self.assertIn("80% iga yetdingiz", text)
        self.assertIn("qoldi 200 000", text)

    def test_after_80_short_status(self):
        text = limit_alert(800_000, 850_000, self.L)
        self.assertNotIn("Diqqat", text)
        self.assertIn("85%", text)

    def test_crossing_100(self):
        for before in (500_000, 900_000, 1_000_000):
            with self.subTest(before=before):
                text = limit_alert(before, 1_200_000, self.L)
                self.assertIn("limitdan oshdingiz", text)
                self.assertIn("200 000 so'm oshib ketdi", text)

    def test_exactly_100_is_not_over(self):
        self.assertIn("qoldi 0", limit_alert(900_000, 1_000_000, self.L))

    def test_already_over(self):
        text = limit_alert(1_100_000, 1_200_000, self.L)
        self.assertNotIn("Diqqat", text)
        self.assertIn("oshib ketdi", text)


class SeveralInOneLineTests(unittest.TestCase):
    def check(self, line, *expected):
        self.assertEqual([(p.name, p.amount) for p in utils.parse_entries(line)], list(expected), line)

    def test_split(self):
        two = (("Non", 8000), ("Sut", 12000))
        for line in ("non 8000, sut 12000", "non 8000 va sut 12000", "non 8 000,sut 12 ming", "нон 8000 ва sut 12000"):
            self.assertEqual([p.amount for p in utils.parse_entries(line)], [8000, 12000], line)
        self.check("non 8000; sut 12000.", *two)
        self.check("+5 mln oylik, +1 mln bonus", ("Oylik", 5_000_000), ("Bonus", 1_000_000))

    def test_not_split(self):
        self.check("non va sut 20000", ("Non va sut", 20000))
        self.check("olma, anor 45 000", ("Olma, anor", 45000))
        self.check("un 1, shakar 2 kg 50000", ("Un 1, shakar 2 kg", 50000))
        self.check("benzin 150,000", ("Benzin", 150000))
        self.check("kiyim 1,5 mln", ("Kiyim", 1_500_000))
        self.check("salom", )

    def test_million_with_three_decimals(self):
        self.check("mashina 1.500 mln", ("Mashina", 1_500_000))
        self.check("uy 1 500 mln", ("Uy", 1_500_000_000))

    def test_amount_left_in_name(self):
        for name in ("Non 8000 sut", "Non 8 ming", "Non 8 000 sut"):
            self.assertTrue(utils.has_amount_in_name(name), name)
        for name in ("Benzin 92", "2 kg go'sht", "Olma 3 ta", "Non", "Kola 1.5 l"):
            self.assertFalse(utils.has_amount_in_name(name), name)


if __name__ == "__main__":
    unittest.main()
