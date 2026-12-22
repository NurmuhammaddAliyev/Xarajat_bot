"""Xarajat bot: kundalik xarajat va kirimlarni yozib boradigan shaxsiy Telegram bot.

Ishga tushirish:  python main.py
  - WEBHOOK_URL / RENDER_EXTERNAL_URL bo'lmasa -> polling (kompyuterda shunday)
  - bo'lsa -> webhook (Render'da), /health manzili bilan (webserver.py)
"""

import asyncio
import logging
from datetime import datetime

from telegram import (
    BotCommand,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
    Update,
)
from telegram.constants import ParseMode
from telegram.error import BadRequest
from telegram.ext import (
    Application,
    ApplicationHandlerStop,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    TypeHandler,
    filters,
)

import config
import db
from categories import categorize
from excel import build_month_excel
from reports import (
    balance_line,
    compare_report,
    comparison_line,
    esc,
    limit_alert,
    limit_status,
    limit_usage,
    period_report,
)
from utils import (
    compare_periods,
    day_range,
    fmt_date,
    fmt_money,
    has_amount_in_name,
    month_range,
    month_title,
    parse_amount,
    parse_entries,
    parse_month_arg,
    week_range,
)
from webserver import serve_webhook

logging.basicConfig(format="%(asctime)s %(levelname)s %(name)s: %(message)s", level=logging.INFO)
logging.getLogger("httpx").setLevel(logging.WARNING)  # har bir so'rovni logga yozmasin
logging.getLogger("apscheduler").setLevel(logging.WARNING)
log = logging.getLogger("xarajat_bot")

ALLOWED_UPDATES = ["message", "callback_query"]
LAST_LIMIT = 10

COMMANDS = [
    BotCommand("bugun", "Bugungi xarajatlar"),
    BotCommand("hafta", "Shu haftadagi xarajatlar"),
    BotCommand("oy", "Shu oy: xarajat, kirim, qoldiq"),
    BotCommand("solishtir", "Bu oy va o'tgan oyni solishtirish"),
    BotCommand("limit", "Oylik limit"),
    BotCommand("excel", "Oylik ro'yxat Excel faylda"),
    BotCommand("oxirgi", "Oxirgi yozuvlar (xatosini o'chirish)"),
    BotCommand("eslatma", "Kechki eslatmani yoqish/o'chirish"),
    BotCommand("yordam", "Qanday foydalanish"),
]


def help_text() -> str:
    return (
        "<b>Xarajat</b> — shunchaki yozing:\n"
        "  <code>non 8000</code>\n"
        "  <code>benzin 150 000</code>\n"
        "  <code>obed 45 ming</code>\n"
        "<b>Kirim</b> — boshiga + qo'ying:\n"
        "  <code>+5 000 000 oylik</code>\n"
        "Bir xabarda bir nechta qatorda yozsangiz ham bo'ladi.\n\n"
        "<b>Buyruqlar:</b>\n"
        "/bugun — bugungi xarajatlar\n"
        "/hafta — shu hafta (dushanbadan beri)\n"
        "/oy — shu oy: xarajat, kirim, qoldiq  (<code>/oy 11</code> — noyabr)\n"
        "/solishtir — bu oy o'tgan oydan qancha ko'p yoki kam\n"
        "/limit — oylik limit  (<code>/limit 3 000 000</code>)\n"
        "/excel — shu oy ro'yxati Excel faylda  (<code>/excel 11</code> — noyabr)\n"
        "/oxirgi — oxirgi 10 ta yozuv, xatosini o'chirish uchun\n"
        f"/eslatma — har kuni {config.REMINDER_TIME:%H:%M} da, hech narsa yozilmagan bo'lsa, bot eslatadi\n\n"
        "Xarajatlar o'zi kategoriyalarga ajraladi (oziq-ovqat, transport…).\n"
        "Har bir yozuv ostida «❌ O'chirish» tugmasi bor — xato yozilsa, shuni bosing."
    )


NOT_UNDERSTOOD = (
    "Tushunmadim 🤔\n"
    "Nomini va summasini yozing, masalan: <code>non 8000</code> yoki <code>benzin 150 000</code>\n"
    "Kirim bo'lsa: <code>+5 000 000 oylik</code>"
)

REMINDER_TEXT = (
    "🌙 Bugun hali hech narsa yozilmadi.\n"
    "Bugungi xarajatlarni yozib qo'ying, masalan: <code>non 8000</code>\n\n"
    "Eslatmani o'chirish: /eslatma"
)


def now_local() -> datetime:
    """Hozirgi mahalliy vaqt (vaqt mintaqasi belgisiz, bazada shunday saqlanadi)."""
    return datetime.now(config.TIMEZONE).replace(tzinfo=None, microsecond=0)


async def reply(update: Update, text: str, **kwargs) -> Message:
    return await update.effective_message.reply_text(text, parse_mode=ParseMode.HTML, **kwargs)


# --- Kirish nazorati ------------------------------------------------------------

async def gate(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Har bir yangilanishdan oldin ishlaydi: begonalarga javob berilmaydi."""
    user = update.effective_user
    if not config.ALLOWED_USER_IDS:
        # Sozlash rejimi: hech narsa yozilmaydi, faqat yozgan odamga o'z ID raqami aytiladi.
        if user and update.effective_message:
            await reply(
                update,
                "⚙️ Bot hali sozlanmagan: .env faylida ALLOWED_USER_ID yo'q.\n"
                f"Sizning Telegram ID raqamingiz: <code>{user.id}</code>\n"
                f"Uni .env fayliga <code>ALLOWED_USER_ID={user.id}</code> deb yozib, botni qayta ishga tushiring.",
            )
        raise ApplicationHandlerStop
    if user is None or user.id not in config.ALLOWED_USER_IDS:
        log.info("Begona foydalanuvchi e'tiborsiz qoldirildi: id=%s", user.id if user else None)
        raise ApplicationHandlerStop


# --- Yozish -----------------------------------------------------------------------

def entry_label(entry: db.Entry) -> str:
    sign = "+" if entry.is_income else ""
    return f"{sign}{entry.name} — {fmt_money(entry.amount)}"


def delete_button(entry: db.Entry, source: str) -> InlineKeyboardButton:
    """source: 'c' — yozilgandagi tasdiq xabari, 'l' — /oxirgi ro'yxati."""
    if source == "l":
        label = f"❌ {entry.at:%d.%m} {entry_label(entry)}"
    else:
        label = f"❌ O'chirish: {entry_label(entry)}"
    return InlineKeyboardButton(label[:60], callback_data=f"d:{entry.id}:{source}")


async def on_text(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user_id = update.effective_user.id
    lines = [line for line in update.effective_message.text.splitlines() if line.strip()]
    now = now_local()
    month = month_range(now.year, now.month)
    month_spent_before = db.total_between(user_id, *month)

    saved: list[db.Entry] = []
    failed: list[str] = []
    for line in lines:
        entries = parse_entries(line)
        if not entries:
            failed.append(line.strip())
        for parsed in entries:
            entry_id = db.add_entry(user_id, parsed.kind, parsed.name, parsed.amount, now)
            saved.append(db.Entry(entry_id, parsed.name, parsed.amount, now, parsed.kind))

    if not saved:
        await reply(update, NOT_UNDERSTOOD)
        return

    expenses = [e for e in saved if not e.is_income]
    incomes = [e for e in saved if e.is_income]
    parts = ["✅ Yozildi:"]
    parts += [f"• {esc(e.name)} — <b>{fmt_money(e.amount)}</b> so'm  ({categorize(e.name).title})" for e in expenses]
    parts += [f"• 💰 Kirim: {esc(e.name)} — <b>{fmt_money(e.amount)}</b> so'm" for e in incomes]
    if len(expenses) > 1:
        parts.append(f"Jami: <b>{fmt_money(sum(e.amount for e in expenses))}</b> so'm")

    today_spent = db.total_between(user_id, *day_range(now.date()))
    parts.append(f"\n📅 {fmt_date(now.date())} {now:%H:%M} · bugungi xarajat: <b>{fmt_money(today_spent)}</b> so'm")

    month_spent = db.total_between(user_id, *month)
    if incomes:
        month_income = db.total_between(user_id, *month, kind=db.INCOME)
        parts.append(
            f"💰 {month_title(now.year, now.month)}: kirim {fmt_money(month_income)}, "
            f"xarajat {fmt_money(month_spent)}"
        )
        parts.append(balance_line(month_income, month_spent))
    if expenses:
        alert = limit_alert(month_spent_before, month_spent, db.get_monthly_limit(user_id))
        if alert:
            parts.append("\n" + alert)
    unsure = [e for e in saved if has_amount_in_name(e.name)]
    if unsure:
        parts.append(
            f"\n⚠️ Faqat oxirgi summa yozildi: {esc(entry_label(unsure[0]))}. "
            "Ikkita xarajat bo'lsa, buni o'chirib, har birini alohida qatorga yozing."
        )
    if failed:
        parts.append("\n⚠️ Bu qatorlarni tushunmadim, yozilmadi:")
        parts += [f"• {esc(line)}" for line in failed]

    keyboard = InlineKeyboardMarkup([[delete_button(e, "c")] for e in saved])
    await reply(update, "\n".join(parts), reply_markup=keyboard)


# --- Hisobotlar -----------------------------------------------------------------

async def _period(update: Update, title: str, start: datetime, end: datetime, extra=()) -> None:
    user_id = update.effective_user.id
    expenses = db.get_expenses(user_id, start, end)
    incomes = db.get_incomes(user_id, start, end)
    await reply(update, period_report(title, expenses, incomes, extra))


async def cmd_bugun(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    today = now_local().date()
    await _period(update, f"📅 <b>Bugun, {fmt_date(today)}</b>", *day_range(today))


async def cmd_hafta(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    today = now_local().date()
    start, end = week_range(today)
    await _period(update, f"📅 <b>Shu hafta: {start:%d.%m} – {today:%d.%m.%Y}</b>", start, end)


async def _month_from_args(update: Update, context: ContextTypes.DEFAULT_TYPE, command: str):
    try:
        return parse_month_arg(context.args or [], now_local().date())
    except ValueError:
        await reply(
            update,
            f"Oyni tushunmadim. Masalan: <code>/{command}</code>, <code>/{command} 11</code>, "
            f"<code>/{command} noyabr</code> yoki <code>/{command} 2026-11</code>",
        )
        return None


async def cmd_oy(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    ym = await _month_from_args(update, context, "oy")
    if ym is None:
        return
    year, month = ym
    user_id = update.effective_user.id
    start, end = month_range(year, month)
    expense_total = db.total_between(user_id, start, end)
    income_total = db.total_between(user_id, start, end, kind=db.INCOME)

    extra = []
    if income_total:
        extra.append(balance_line(income_total, expense_total))
    limit = db.get_monthly_limit(user_id)
    if limit:
        extra.append(limit_status(expense_total, limit))
    periods = compare_periods(year, month, now_local().date())
    if expense_total or db.total_between(user_id, *periods.prev):
        extra.append(
            comparison_line(
                db.total_between(user_id, *periods.cur), db.total_between(user_id, *periods.prev), periods.prev_label
            )
        )
    await _period(update, f"📅 <b>{month_title(year, month)}</b>", start, end, extra)


async def cmd_solishtir(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    ym = await _month_from_args(update, context, "solishtir")
    if ym is None:
        return
    user_id = update.effective_user.id
    periods = compare_periods(*ym, now_local().date())
    cur = db.get_expenses(user_id, *periods.cur)
    prev = db.get_expenses(user_id, *periods.prev)
    await reply(update, compare_report(periods, cur, prev))


async def cmd_excel(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    ym = await _month_from_args(update, context, "excel")
    if ym is None:
        return
    year, month = ym
    user_id = update.effective_user.id
    expenses = db.get_expenses(user_id, *month_range(year, month))
    incomes = db.get_incomes(user_id, *month_range(year, month))
    if not expenses and not incomes:
        await reply(update, f"{month_title(year, month)}: hech narsa yozilmagan.")
        return
    total = sum(e.amount for e in expenses)
    await update.effective_message.reply_document(
        document=build_month_excel(expenses, incomes, year, month, db.get_monthly_limit(user_id)),
        filename=f"xarajatlar_{year}-{month:02d}.xlsx",
        caption=f"📊 {month_title(year, month)}: xarajat {fmt_money(total)} so'm, {len(expenses)} ta yozuv",
    )


# --- Limit ------------------------------------------------------------------------

_LIMIT_OFF_WORDS = {"0", "o'chir", "ochir", "o'chirish", "yo'q", "yoq", "off", "bekor"}


async def cmd_limit(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user_id = update.effective_user.id
    arg = " ".join(context.args or []).strip()
    now = now_local()
    spent = db.total_between(user_id, *month_range(now.year, now.month))

    if not arg:
        limit = db.get_monthly_limit(user_id)
        if not limit:
            await reply(update, "Oylik limit qo'yilmagan.\nQo'yish uchun: <code>/limit 3 000 000</code>")
            return
        await reply(
            update,
            f"🎯 Oylik limit: <b>{fmt_money(limit)}</b> so'm\n"
            f"{month_title(now.year, now.month)}: {limit_usage(spent, limit)}\n\n"
            "O'zgartirish: <code>/limit 4 000 000</code> · O'chirish: <code>/limit 0</code>",
        )
        return

    if arg.lower().replace("’", "'") in _LIMIT_OFF_WORDS:
        db.set_monthly_limit(user_id, None)
        await reply(update, "Oylik limit o'chirildi.")
        return

    amount = parse_amount(arg)
    if amount is None:
        await reply(update, "Summani tushunmadim. Masalan: <code>/limit 3 000 000</code> yoki <code>/limit 3 mln</code>")
        return
    db.set_monthly_limit(user_id, amount)
    await reply(
        update,
        f"✅ Oylik limit: <b>{fmt_money(amount)}</b> so'm\n"
        f"{month_title(now.year, now.month)}: {limit_usage(spent, amount)}\n"
        "80% ga yetganda ogohlantiraman.",
    )


# --- Kechki eslatma ----------------------------------------------------------------

def reminder_markup(enabled: bool) -> InlineKeyboardMarkup:
    if enabled:
        return InlineKeyboardMarkup([[InlineKeyboardButton("🔕 O'chirish", callback_data="rem:off")]])
    return InlineKeyboardMarkup([[InlineKeyboardButton("🔔 Yoqish", callback_data="rem:on")]])


def reminder_status_text(enabled: bool) -> str:
    at = f"{config.REMINDER_TIME:%H:%M}"
    if enabled:
        return f"🔔 Kechki eslatma <b>yoqilgan</b>: har kuni soat {at} da, o'sha kuni hech narsa yozilmagan bo'lsa, eslataman."
    return f"🔕 Kechki eslatma <b>o'chirilgan</b>. Yoqsangiz, har kuni soat {at} da eslataman."


async def cmd_eslatma(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    enabled = db.reminder_enabled(update.effective_user.id)
    await reply(update, reminder_status_text(enabled), reply_markup=reminder_markup(enabled))


async def on_reminder_button(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    enabled = query.data == "rem:on"
    db.set_reminder(update.effective_user.id, enabled)
    await query.answer("Yoqildi" if enabled else "O'chirildi")
    try:
        await query.edit_message_text(
            reminder_status_text(enabled), parse_mode=ParseMode.HTML, reply_markup=reminder_markup(enabled)
        )
    except BadRequest as exc:
        log.debug("Eslatma xabarini yangilab bo'lmadi: %s", exc)


async def evening_reminder(context: ContextTypes.DEFAULT_TYPE) -> None:
    """Har kuni REMINDER_TIME da ishlaydi: bugun hech narsa yozmagan har bir odamga eslatadi."""
    today = day_range(now_local().date())
    for user_id in config.ALLOWED_USER_IDS:
        try:
            if not db.reminder_enabled(user_id) or db.count_between(user_id, *today) > 0:
                continue
            await context.bot.send_message(user_id, REMINDER_TEXT, parse_mode=ParseMode.HTML)
            log.info("Kechki eslatma yuborildi: id=%s", user_id)
        except Exception:  # masalan, odam botni bloklagan — qolganlarga baribir yuborilsin
            log.exception("Kechki eslatma yuborilmadi: id=%s", user_id)


# --- O'chirish ------------------------------------------------------------------

async def cmd_oxirgi(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    entries = db.last_entries(update.effective_user.id, LAST_LIMIT)
    if not entries:
        await reply(update, "Hali hech narsa yozilmagan.")
        return
    keyboard = InlineKeyboardMarkup([[delete_button(e, "l")] for e in entries])
    await reply(update, f"Oxirgi {len(entries)} ta yozuv. Xatosini o'chirish uchun ustiga bosing:", reply_markup=keyboard)


def _replace_rows(markup: InlineKeyboardMarkup | None, entry_id: int, new_row) -> InlineKeyboardMarkup | None:
    """Tugmalar ichidan shu yozuvga tegishli qatorni new_row bilan almashtiradi (None — olib tashlaydi)."""
    rows = []
    for row in (markup.inline_keyboard if markup else ()):
        ids = {str(b.callback_data).split(":")[1] for b in row if b.callback_data and ":" in str(b.callback_data)}
        if str(entry_id) in ids:
            if new_row:
                rows.append(new_row)
        else:
            rows.append(list(row))
    return InlineKeyboardMarkup(rows) if rows else None


async def _safe_edit_markup(query, markup) -> None:
    try:
        await query.edit_message_reply_markup(reply_markup=markup)
    except BadRequest as exc:  # masalan "message is not modified"
        log.debug("Tugmalarni yangilab bo'lmadi: %s", exc)


async def on_delete_button(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    action, raw_id, source = query.data.split(":")
    entry_id = int(raw_id)
    user_id = update.effective_user.id
    message = query.message
    if not isinstance(message, Message):  # xabar o'chirilgan yoki botga ko'rinmaydi
        await query.answer("Bu xabar eskirgan. /oxirgi orqali o'chiring.", show_alert=True)
        return

    if action == "d":  # so'rash: rostdan o'chirilsinmi?
        entry = db.get_entry(user_id, entry_id)
        if entry is None:
            await query.answer("Bu yozuv allaqachon o'chirilgan.")
            await _safe_edit_markup(query, _replace_rows(message.reply_markup, entry_id, None))
            return
        confirm_row = [
            InlineKeyboardButton("✅ Ha, o'chirilsin", callback_data=f"y:{entry_id}:{source}"),
            InlineKeyboardButton("↩️ Yo'q", callback_data=f"n:{entry_id}:{source}"),
        ]
        await query.answer(f"{entry_label(entry)} o'chirilsinmi?")
        await _safe_edit_markup(query, _replace_rows(message.reply_markup, entry_id, confirm_row))

    elif action == "n":  # bekor qilish: tugmani qaytarish
        entry = db.get_entry(user_id, entry_id)
        new_row = [delete_button(entry, source)] if entry else None
        await query.answer("Bekor qilindi.")
        await _safe_edit_markup(query, _replace_rows(message.reply_markup, entry_id, new_row))

    else:  # "y": o'chirish
        entry = db.delete_entry(user_id, entry_id)
        markup = _replace_rows(message.reply_markup, entry_id, None)
        if entry is None:
            await query.answer("Bu yozuv allaqachon o'chirilgan.")
            await _safe_edit_markup(query, markup)
            return
        await query.answer("O'chirildi.")
        kind = "kirim" if entry.is_income else "xarajat"
        note = (
            f"🗑 O'chirildi ({kind}): {esc(entry.name)} — {fmt_money(entry.amount)} so'm "
            f"({entry.at:%d.%m.%Y %H:%M})"
        )
        try:
            await query.edit_message_text(
                f"{message.text_html}\n\n{note}", parse_mode=ParseMode.HTML, reply_markup=markup
            )
        except BadRequest as exc:
            log.warning("Xabarni tahrirlab bo'lmadi: %s", exc)
            await message.reply_text(note, parse_mode=ParseMode.HTML)


# --- Boshqalar ------------------------------------------------------------------

async def cmd_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    name = esc(update.effective_user.first_name or "")
    await reply(update, f"Assalomu alaykum{', ' + name if name else ''}! 👋\n\n{help_text()}")


async def cmd_yordam(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await reply(update, help_text())


async def on_unknown_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await reply(update, "Bunday buyruq yo'q. Hammasini ko'rish uchun: /yordam")


async def on_other_message(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await reply(update, NOT_UNDERSTOOD)


async def on_error(update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
    log.error("Xatolik yuz berdi", exc_info=context.error)
    if isinstance(update, Update) and update.effective_message:
        try:
            await update.effective_message.reply_text("⚠️ Xatolik yuz berdi, qaytadan urinib ko'ring.")
        except Exception:  # xabar ham yuborilmasa, logda bor
            pass


async def post_init(app: Application) -> None:
    db.init_db()
    await app.bot.set_my_commands(COMMANDS)
    log.info("Baza: %s", "PostgreSQL (DATABASE_URL)" if db.using_postgres() else f"SQLite {config.DB_PATH}")


async def post_shutdown(app: Application) -> None:
    db.close()


def build_application(token: str, request=None) -> Application:
    builder = Application.builder().token(token).post_init(post_init).post_shutdown(post_shutdown)
    if request is not None:  # testlar uchun
        builder = builder.request(request).get_updates_request(request)
    app = builder.build()

    new_msg = filters.UpdateType.MESSAGE  # tahrirlangan xabarlar qayta yozilmasin
    app.add_handler(TypeHandler(Update, gate), group=-1)
    for names, callback in [
        ("start", cmd_start),
        (["yordam", "help"], cmd_yordam),
        ("bugun", cmd_bugun),
        ("hafta", cmd_hafta),
        ("oy", cmd_oy),
        ("solishtir", cmd_solishtir),
        ("limit", cmd_limit),
        ("excel", cmd_excel),
        ("oxirgi", cmd_oxirgi),
        ("eslatma", cmd_eslatma),
    ]:
        app.add_handler(CommandHandler(names, callback, filters=new_msg))
    app.add_handler(CallbackQueryHandler(on_delete_button, pattern=r"^[dyn]:\d+:[cl]$"))
    app.add_handler(CallbackQueryHandler(on_reminder_button, pattern=r"^rem:(on|off)$"))
    app.add_handler(MessageHandler(new_msg & filters.TEXT & ~filters.COMMAND, on_text))
    app.add_handler(MessageHandler(new_msg & filters.COMMAND, on_unknown_command))
    app.add_handler(MessageHandler(new_msg & ~filters.TEXT, on_other_message))
    app.add_error_handler(on_error)

    app.job_queue.run_daily(evening_reminder, time=config.REMINDER_TIME, name="evening_reminder")
    return app


def main() -> None:
    if not config.BOT_TOKEN:
        raise SystemExit(
            "BOT_TOKEN topilmadi. Loyiha papkasidagi .env fayliga BOT_TOKEN=... qatorini yozing "
            "(namuna: .env.example)."
        )
    if config.ON_RENDER and not config.DATABASE_URL:
        raise SystemExit(
            "Render'da DATABASE_URL yo'q. SQLite fayli bu yerda saqlanmaydi. "
            "PostgreSQL bazasini ulab, DATABASE_URL ni kiriting."
        )
    if not config.ALLOWED_USER_IDS:
        log.warning("ALLOWED_USER_ID yo'q, bot sozlash rejimida: faqat yozgan odamga uning ID raqamini aytadi.")

    app = build_application(config.BOT_TOKEN)
    if config.WEBHOOK_URL:
        log.info("Webhook rejimi: %s (port %s)", config.WEBHOOK_URL, config.PORT)
        asyncio.run(
            serve_webhook(
                app,
                listen="0.0.0.0",
                port=config.PORT,
                base_url=config.WEBHOOK_URL,
                secret=config.WEBHOOK_SECRET,
                allowed_updates=ALLOWED_UPDATES,
            )
        )
    else:
        log.info("Polling rejimi (to'xtatish: Ctrl+C)")
        app.run_polling(allowed_updates=ALLOWED_UPDATES)


if __name__ == "__main__":
    main()
