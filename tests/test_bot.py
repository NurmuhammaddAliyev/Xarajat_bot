"""Bot oqimlari: haqiqiy handlerlar, soxta Telegram API orqali.

Ishga tushirish (loyiha papkasidan):
    .venv\\Scripts\\python -m unittest discover -s tests -v
"""

from helpers import (
    FIXED_NOW,
    OWNER,
    SECOND,
    STRANGER,
    FakeTelegram,
    UseDatabase,
    Updates,
    buttons,
    count_rows,
    postgres_variant,
)

import unittest
from datetime import date, datetime, time
from io import BytesIO
from unittest.mock import patch
from zoneinfo import ZoneInfo

from openpyxl import load_workbook
from telegram.error import Forbidden
from telegram.ext import CallbackContext

import config
import db
import main


class BotFlowTests(UseDatabase, unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.use_database()
        self.tg = FakeTelegram()
        self.app = main.build_application(config.BOT_TOKEN, request=self.tg)
        await self.app.initialize()
        self.u = Updates(self.app.bot)
        self.now = FIXED_NOW
        patcher = patch.object(main, "now_local", side_effect=lambda: self.now)
        patcher.start()
        self.addCleanup(patcher.stop)

    async def asyncTearDown(self):
        await self.app.shutdown()

    async def send(self, update):
        self.tg.clear()
        await self.app.process_update(update)

    async def say(self, text, uid=OWNER):
        await self.send(self.u.text(uid, text))
        return self.reply_text()

    def reply_text(self):
        call = self.tg.last("sendMessage")
        self.assertIsNotNone(call, "bot javob bermadi")
        return call[1]["text"]

    # --- kirish nazorati ---

    async def test_stranger_is_ignored(self):
        await self.send(self.u.text(STRANGER, "non 8000"))
        await self.send(self.u.text(STRANGER, "/bugun"))
        self.assertEqual(self.tg.sent("sendMessage"), [])
        self.assertEqual(count_rows(STRANGER), 0)
        self.assertEqual(count_rows(OWNER), 0)

    async def test_setup_mode_tells_id_and_saves_nothing(self):
        with patch.object(config, "ALLOWED_USER_IDS", ()):
            text = await self.say("non 8000", uid=STRANGER)
        self.assertIn("ALLOWED_USER_ID=222", text)
        self.assertEqual(count_rows(STRANGER), 0)

    # --- bir nechta foydalanuvchi ---

    def allow_two(self):
        patcher = patch.object(config, "ALLOWED_USER_IDS", (OWNER, SECOND))
        patcher.start()
        self.addCleanup(patcher.stop)

    async def test_two_users_are_separate(self):
        self.allow_two()
        await self.say("non 8000")
        await self.say("/limit 1 000 000")
        await self.say("taksi 25000", uid=SECOND)
        self.assertEqual([e.name for e in db.last_entries(OWNER, 10)], ["Non"])
        self.assertEqual([e.name for e in db.last_entries(SECOND, 10)], ["Taksi"])
        self.assertNotIn("Taksi", await self.say("/oxirgi"))
        self.assertIsNone(db.get_monthly_limit(SECOND))

        entry_id = db.last_entries(OWNER, 1)[0].id  # birovning yozuvini o'chirib bo'lmaydi
        bot_msg = self.tg.message({"chat_id": SECOND, "text": "x"})
        await self.send(self.u.callback(SECOND, f"y:{entry_id}:c", bot_msg))
        self.assertEqual(count_rows(OWNER), 1)

        await self.send(self.u.text(STRANGER, "non 8000"))
        self.assertEqual(self.tg.sent("sendMessage"), [])

    async def test_reminder_checks_each_user(self):
        self.allow_two()
        self.now = datetime(2026, 12, 21, 21, 0)
        self.assertEqual([c[1]["chat_id"] for c in await self._run_reminder()], [OWNER, SECOND])
        db.add_expense(OWNER, "Non", 8000, datetime(2026, 12, 21, 9, 0))
        self.assertEqual([c[1]["chat_id"] for c in await self._run_reminder()], [SECOND])
        db.set_reminder(SECOND, False)
        self.assertEqual(await self._run_reminder(), [])

    async def test_reminder_failure_does_not_stop_others(self):
        self.allow_two()
        real = self.tg._result

        async def blocked_by_owner(endpoint, params):
            if endpoint == "sendMessage" and params["chat_id"] == OWNER:
                raise Forbidden("bot was blocked by the user")
            return await real(endpoint, params)

        with patch.object(self.tg, "_result", blocked_by_owner), self.assertLogs("xarajat_bot", "ERROR"):
            sent = await self._run_reminder()
        self.assertEqual([c[1]["chat_id"] for c in sent], [OWNER, SECOND])

    # --- yozish ---

    async def test_record_and_confirm(self):
        text = await self.say("non 8000")
        rows = db.last_entries(OWNER, 10)
        self.assertEqual([(e.name, e.amount, e.at, e.kind) for e in rows], [("Non", 8000, FIXED_NOW, "expense")])
        self.assertIn("Yozildi", text)
        self.assertIn("<b>8 000</b> so'm  (🛒 Oziq-ovqat)", text)
        self.assertIn("bugungi xarajat: <b>8 000</b>", text)
        self.assertNotIn("Limit", text)  # limit qo'yilmagan
        markup = self.tg.last("sendMessage")[1]["reply_markup"]
        self.assertEqual([b["callback_data"] for b in buttons(markup)], [f"d:{rows[0].id}:c"])

    async def test_multiline_with_bad_line(self):
        text = await self.say("benzin 150 000\nsalom\nobed 45 ming")
        self.assertEqual(count_rows(), 2)
        self.assertIn("Jami: <b>195 000</b>", text)
        self.assertIn("(⛽ Transport)", text)
        self.assertIn("(🍽 Kafe va tushlik)", text)
        self.assertIn("tushunmadim", text)
        self.assertIn("salom", text)
        self.assertEqual(len(buttons(self.tg.last("sendMessage")[1]["reply_markup"])), 2)

    async def test_two_expenses_in_one_line(self):
        text = await self.say("non 8000, sut 12000")
        self.assertEqual(count_rows(), 2)
        self.assertIn("20 000", text)
        self.assertNotIn("⚠️", text)
        text = await self.say("choy 5000 qand 7000")  # ajratib bo'lmaydi: ogohlantiradi
        self.assertEqual(count_rows(), 3)
        self.assertIn("Faqat oxirgi summa", text)

    async def test_not_understood(self):
        self.assertIn("Tushunmadim", await self.say("salom"))
        self.assertEqual(count_rows(), 0)

    async def test_edited_message_is_not_saved_again(self):
        await self.say("non 8000")
        await self.send(self.u.text(OWNER, "non 9000", edited=True))
        self.assertEqual(count_rows(), 1)

    # --- kirim ---

    async def test_income(self):
        db.add_expense(OWNER, "Ijara", 2_000_000, datetime(2026, 12, 5, 9))
        text = await self.say("+5 000 000 oylik")
        entry = db.last_entries(OWNER, 1)[0]
        self.assertEqual((entry.name, entry.amount, entry.kind), ("Oylik", 5_000_000, "income"))
        self.assertIn("Kirim: Oylik — <b>5 000 000</b>", text)
        self.assertIn("Dekabr 2026: kirim 5 000 000, xarajat 2 000 000", text)
        self.assertIn("Qoldi: <b>3 000 000</b>", text)
        self.assertIn("bugungi xarajat: <b>0</b>", text)  # kirim xarajatga qo'shilmaydi
        btn = buttons(self.tg.last("sendMessage")[1]["reply_markup"])[0]
        self.assertIn("+Oylik", btn["text"])

        text = await self.say("/oy")
        self.assertIn("💸 Xarajat: <b>2 000 000</b>", text)
        self.assertIn("💰 Kirim: <b>5 000 000</b>", text)
        self.assertIn("Qoldi: <b>3 000 000</b>", text)
        self.assertIn("• Oylik — 5 000 000", text)

        await self.say("+ 4 mln qo'shimcha")
        db.add_expense(OWNER, "Mashina", 9_000_000, datetime(2026, 12, 6, 9))
        self.assertIn("Qoldi: <b>−2 000 000</b>", await self.say("/oy"))

    # --- hisobotlar ---

    def _seed(self):
        db.add_expense(OWNER, "Non", 8000, datetime(2026, 12, 21, 8, 0))
        db.add_expense(OWNER, "non", 7000, datetime(2026, 12, 21, 19, 0))  # boshqacha harf — bitta guruh
        db.add_expense(OWNER, "Benzin", 150000, datetime(2026, 12, 21, 10, 0))
        db.add_expense(OWNER, "Go'sht", 90000, datetime(2026, 12, 20, 18, 0))  # yakshanba: o'tgan hafta
        db.add_expense(OWNER, "Ijara", 2000000, datetime(2026, 12, 1, 9, 0))
        db.add_expense(OWNER, "Eski", 5000, datetime(2026, 11, 30, 23, 59))  # o'tgan oy
        db.add_expense(STRANGER, "Begona", 1, datetime(2026, 12, 21, 9, 0))

    async def test_day_and_week_reports(self):
        self._seed()
        text = await self.say("/bugun")
        self.assertIn("21.12.2026", text)
        self.assertIn("Xarajat: <b>165 000</b> so'm  (3 ta yozuv)", text)
        self.assertIn("⛽ Transport — <b>150 000</b>", text)
        self.assertIn("🛒 Oziq-ovqat — <b>15 000</b>", text)
        self.assertIn("• Non — 15 000 (2 marta)", text)
        self.assertLess(text.index("Transport"), text.index("Oziq-ovqat"))  # kattasi birinchi

        text = await self.say("/hafta")
        self.assertIn("Xarajat: <b>165 000</b>", text)
        self.assertNotIn("Go'sht", text)

    async def test_month_report_with_comparison_and_limit(self):
        self._seed()
        db.add_expense(OWNER, "Non", 1_000_000, datetime(2026, 11, 10, 9))       # noyabr 1–21 ichida
        db.add_expense(OWNER, "Mebel", 9_000_000, datetime(2026, 11, 25, 9))     # noyabr 21 dan keyin
        db.set_monthly_limit(OWNER, 3_000_000)

        text = await self.say("/oy")
        self.assertIn("Dekabr 2026", text)
        self.assertIn("Xarajat: <b>2 255 000</b> so'm  (5 ta yozuv)", text)
        self.assertIn("Limit: 2 255 000 / 3 000 000 (75%), qoldi 745 000", text)
        # Dekabr 1–21 (2 255 000) vs Noyabr 1–21 (1 000 000): 25-noyabrdagi mebel hisobga olinmaydi
        self.assertIn("📈 Noyabr 1–21 bilan solishtirganda: 1 255 000 so'm ko'p (+126%)", text)
        self.assertNotIn("Eski", text)
        self.assertNotIn("Begona", text)
        self.assertNotIn("Qoldi:", text)  # kirim yo'q — qoldiq ko'rsatilmaydi

        text = await self.say("/oy 11")
        self.assertIn("Xarajat: <b>10 005 000</b>", text)
        self.assertIn("📦 Boshqa", text)
        self.assertIn("Oktabr 2026: xarajat yozilmagan", text)

    async def test_month_arg_errors_and_empty(self):
        self.assertIn("Oyni tushunmadim", await self.say("/oy 13"))
        self.assertIn("hech narsa yozilmagan", await self.say("/oy 2020-01"))

    async def test_compare_command(self):
        self._seed()
        db.add_expense(OWNER, "Taksi", 50_000, datetime(2026, 11, 3, 9))
        db.add_expense(OWNER, "Non", 30_000, datetime(2026, 11, 4, 9))
        text = await self.say("/solishtir")
        self.assertIn("<b>Dekabr 1–21</b>: 2 255 000 so'm", text)
        self.assertIn("<b>Noyabr 1–21</b>: 80 000 so'm", text)
        self.assertIn("Farqi: <b>2 175 000 so'm ko'p", text)
        self.assertIn("Oy hali tugamagan", text)
        self.assertIn("⛽ Transport: 150 000 / 50 000  (+100 000)", text)
        self.assertIn("🛒 Oziq-ovqat: 105 000 / 30 000  (+75 000)", text)

        text = await self.say("/solishtir 11")
        self.assertIn("<b>Noyabr 2026</b>: 85 000 so'm", text)
        self.assertIn("<b>Oktabr 2026</b>: 0 so'm", text)
        self.assertNotIn("Farqi", text)
        self.assertNotIn("tugamagan", text)

    # --- limit ---

    async def test_limit_flow(self):
        self.assertIn("qo'yilmagan", await self.say("/limit"))
        self.assertIn("Summani tushunmadim", await self.say("/limit abc"))

        db.add_expense(OWNER, "Ijara", 700_000, datetime(2026, 12, 2, 9))
        text = await self.say("/limit 1 000 000")
        self.assertIn("Oylik limit: <b>1 000 000</b>", text)
        self.assertIn("Dekabr 2026: 700 000 / 1 000 000 (70%), qoldi 300 000 so'm", text)
        self.assertEqual(db.get_monthly_limit(OWNER), 1_000_000)

        self.assertNotIn("Limit", await self.say("non 50 000"))  # 75% — hali jim
        text = await self.say("go'sht 100 000")  # 85% — chegaradan o'tdi
        self.assertIn("Oylik limitning 80% iga yetdingiz", text)
        self.assertIn("qoldi 150 000", text)
        text = await self.say("sut 10 000")  # 86% — qisqa holat
        self.assertNotIn("Diqqat", text)
        self.assertIn("Limit: 860 000 / 1 000 000 (86%)", text)
        text = await self.say("benzin 200 000")  # 106%
        self.assertIn("Oylik limitdan oshdingiz", text)
        self.assertIn("60 000 so'm oshib ketdi", text)
        self.assertNotIn("Limit", await self.say("+1 000 000 oylik"))  # kirim limitga ta'sir qilmaydi

        self.assertIn("1 060 000 / 1 000 000", await self.say("/limit"))
        self.assertIn("o'chirildi", await self.say("/limit 0"))
        self.assertIsNone(db.get_monthly_limit(OWNER))
        self.assertNotIn("Limit", await self.say("non 5000"))

    async def test_limit_counts_only_current_month(self):
        db.add_expense(OWNER, "Eski", 5_000_000, datetime(2026, 11, 30, 9))
        await self.say("/limit 1 mln")
        self.assertNotIn("Limit", await self.say("non 8000"))

    # --- Excel ---

    async def test_excel(self):
        db.add_expense(OWNER, "Non", 8000, datetime(2026, 12, 2, 8, 15))
        db.add_expense(OWNER, "Benzin", 150000, datetime(2026, 12, 3, 10, 0))
        db.add_expense(OWNER, "non", 7000, datetime(2026, 12, 21, 19, 0))
        db.add_expense(OWNER, "Eski", 5000, datetime(2026, 11, 30, 23, 59))
        db.add_income(OWNER, "Oylik", 5_000_000, datetime(2026, 12, 5, 9, 0))
        db.set_monthly_limit(OWNER, 1_000_000)

        await self.send(self.u.text(OWNER, "/excel"))
        call = self.tg.last("sendDocument")
        self.assertIsNotNone(call, "Excel yuborilmadi")
        self.assertIn("xarajat 165 000 so'm, 3 ta yozuv", call[1]["caption"])
        filename, content, _mime = call[2]["document"]
        self.assertEqual(filename, "xarajatlar_2026-12.xlsx")
        wb = load_workbook(BytesIO(content if isinstance(content, bytes) else content.read()))
        self.assertEqual(wb.sheetnames, ["Xarajatlar", "Jamlanma", "Kirimlar"])

        rows = list(wb["Xarajatlar"].iter_rows(min_row=4, values_only=True))
        self.assertEqual(rows[0][0], 1)
        self.assertEqual(rows[0][1].date(), date(2026, 12, 2))
        self.assertEqual(rows[0][2:], ("08:15", "Non", "Oziq-ovqat", 8000))
        self.assertEqual([r[3] for r in rows[:3]], ["Non", "Benzin", "non"])
        self.assertEqual((rows[-1][3], rows[-1][5]), ("JAMI", 165000))

        summary = {r[0]: r[1] for r in wb["Jamlanma"].iter_rows(min_row=3, values_only=True) if r[0]}
        self.assertEqual(summary["Xarajat"], 165000)
        self.assertEqual(summary["Kirim"], 5_000_000)
        self.assertEqual(summary["Qoldi"], 4_835_000)
        self.assertEqual(summary["Oylik limit"], 1_000_000)
        self.assertEqual(summary["Limitdan qoldi"], 835_000)
        self.assertEqual(summary["Transport"], 150000)
        self.assertEqual(summary["Oziq-ovqat"], 15000)

        incomes = list(wb["Kirimlar"].iter_rows(min_row=4, values_only=True))
        self.assertEqual(incomes[0][2:], ("Oylik", 5_000_000))

        await self.send(self.u.text(OWNER, "/excel noyabr"))
        call = self.tg.last("sendDocument")
        self.assertEqual(call[2]["document"][0], "xarajatlar_2026-11.xlsx")
        wb = load_workbook(BytesIO(call[2]["document"][1]))
        self.assertEqual(wb.sheetnames, ["Xarajatlar", "Jamlanma"])  # kirim yo'q — varaq ham yo'q

        await self.send(self.u.text(OWNER, "/excel 2020-01"))
        self.assertIsNone(self.tg.last("sendDocument"))
        self.assertIn("hech narsa yozilmagan", self.reply_text())

    # --- o'chirish ---

    async def test_delete_via_confirmation_button(self):
        await self.say("non 8000")
        entry_id = db.last_entries(OWNER, 1)[0].id
        bot_msg = self.tg.message(self.tg.last("sendMessage")[1])

        await self.send(self.u.callback(OWNER, f"d:{entry_id}:c", bot_msg))  # so'rash
        markup = self.tg.last("editMessageReplyMarkup")[1]["reply_markup"]
        self.assertEqual([b["callback_data"] for b in buttons(markup)], [f"y:{entry_id}:c", f"n:{entry_id}:c"])
        self.assertEqual(count_rows(), 1)

        bot_msg["reply_markup"] = markup
        await self.send(self.u.callback(OWNER, f"n:{entry_id}:c", bot_msg))  # yo'q
        markup = self.tg.last("editMessageReplyMarkup")[1]["reply_markup"]
        self.assertEqual([b["callback_data"] for b in buttons(markup)], [f"d:{entry_id}:c"])
        self.assertEqual(count_rows(), 1)

        bot_msg["reply_markup"] = {"inline_keyboard": [[
            {"text": "ha", "callback_data": f"y:{entry_id}:c"},
            {"text": "yo'q", "callback_data": f"n:{entry_id}:c"},
        ]]}
        await self.send(self.u.callback(OWNER, f"y:{entry_id}:c", bot_msg))  # ha
        self.assertEqual(count_rows(), 0)
        edited = self.tg.last("editMessageText")[1]
        self.assertIn("O'chirildi (xarajat): Non — 8 000", edited["text"])
        self.assertNotIn("reply_markup", edited)

        await self.send(self.u.callback(OWNER, f"y:{entry_id}:c", bot_msg))  # yana bosildi
        self.assertIn("allaqachon", self.tg.last("answerCallbackQuery")[1]["text"])

    async def test_oxirgi_list_and_stranger_cannot_delete(self):
        for i in range(11):
            db.add_expense(OWNER, f"narsa{i}", 1000 + i, datetime(2026, 12, 21, 9, i))
        db.add_income(OWNER, "Oylik", 5_000_000, datetime(2026, 12, 21, 9, 30))
        await self.send(self.u.text(OWNER, "/oxirgi"))
        call = self.tg.last("sendMessage")
        btns = buttons(call[1]["reply_markup"])
        self.assertEqual(len(btns), 10)
        self.assertIn("+Oylik", btns[0]["text"])  # eng yangisi birinchi, kirim ham ko'rinadi
        target = int(btns[0]["callback_data"].split(":")[1])

        bot_msg = self.tg.message(call[1])
        await self.send(self.u.callback(STRANGER, f"y:{target}:l", bot_msg))
        self.assertIsNotNone(db.get_entry(OWNER, target))
        self.assertEqual(self.tg.calls, [])

        await self.send(self.u.callback(OWNER, f"y:{target}:l", bot_msg))
        self.assertIsNone(db.get_entry(OWNER, target))
        self.assertIn("O'chirildi (kirim): Oylik", self.tg.last("editMessageText")[1]["text"])
        self.assertEqual(len(buttons(self.tg.last("editMessageText")[1]["reply_markup"])), 9)

    # --- kechki eslatma ---

    async def _run_reminder(self):
        self.tg.clear()
        await main.evening_reminder(CallbackContext(self.app))
        return self.tg.sent("sendMessage")

    async def test_reminder_sent_only_when_nothing_written(self):
        self.now = datetime(2026, 12, 21, 21, 0)
        db.add_expense(OWNER, "Kechagi", 1000, datetime(2026, 12, 20, 20, 0))
        sent = await self._run_reminder()
        self.assertEqual(len(sent), 1)
        self.assertEqual(sent[0][1]["chat_id"], OWNER)
        self.assertIn("Bugun hali hech narsa yozilmadi", sent[0][1]["text"])

        db.add_income(OWNER, "Oylik", 100, datetime(2026, 12, 21, 9, 0))  # kirim ham "yozilgan" hisoblanadi
        self.assertEqual(await self._run_reminder(), [])

    async def test_reminder_toggle(self):
        text = await self.say("/eslatma")
        self.assertIn("yoqilgan", text)
        self.assertIn("21:00", text)
        bot_msg = self.tg.message(self.tg.last("sendMessage")[1])
        self.assertEqual(buttons(bot_msg["reply_markup"])[0]["callback_data"], "rem:off")

        await self.send(self.u.callback(OWNER, "rem:off", bot_msg))
        self.assertFalse(db.reminder_enabled(OWNER))
        edited = self.tg.last("editMessageText")[1]
        self.assertIn("o'chirilgan", edited["text"])
        self.assertEqual(buttons(edited["reply_markup"])[0]["callback_data"], "rem:on")
        self.assertEqual(await self._run_reminder(), [])  # o'chirilgan — yuborilmaydi

        await self.send(self.u.callback(OWNER, "rem:on", bot_msg))
        self.assertTrue(db.reminder_enabled(OWNER))
        self.assertEqual(len(await self._run_reminder()), 1)

        await self.send(self.u.callback(STRANGER, "rem:off", bot_msg))  # begona o'zgartira olmaydi
        self.assertTrue(db.reminder_enabled(OWNER))

    async def test_reminder_is_scheduled_daily_at_21_tashkent(self):
        jobs = self.app.job_queue.get_jobs_by_name("evening_reminder")
        self.assertEqual(len(jobs), 1)
        await self.app.job_queue.start()
        try:
            next_run = jobs[0].next_t.astimezone(ZoneInfo("Asia/Tashkent"))
        finally:
            await self.app.job_queue.stop()
        self.assertEqual(next_run.timetz().replace(tzinfo=None), time(21, 0))

    # --- boshqalar ---

    async def test_misc_messages(self):
        text = await self.say("/start")
        self.assertIn("Assalomu alaykum, Foydalanuvchi", text)
        for cmd in ("/limit", "/solishtir", "/eslatma", "+5 000 000 oylik"):
            self.assertIn(cmd, text)
        self.assertIn("/excel", await self.say("/yordam"))
        self.assertIn("Bunday buyruq yo'q", await self.say("/nimadir"))
        await self.send(self.u.photo(OWNER))
        self.assertIn("Tushunmadim", self.reply_text())
        self.assertIn("Hali hech narsa yozilmagan", await self.say("/oxirgi"))

    async def test_menu_commands_registered(self):
        names = {c.command for c in main.COMMANDS}
        self.assertEqual(
            names, {"bugun", "hafta", "oy", "solishtir", "limit", "excel", "oxirgi", "eslatma", "yordam"}
        )
        for name in names:  # menyudagi har bir buyruq javob beradi
            with self.subTest(name=name):
                self.assertNotIn("Bunday buyruq yo'q", await self.say(f"/{name}"))


BotFlowTestsPostgres = postgres_variant(BotFlowTests)


if __name__ == "__main__":
    unittest.main()
