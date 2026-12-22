"""Hisobot matnlari (Telegram HTML): kategoriyalar, kirim/qoldiq, limit, solishtirish."""

import html
from dataclasses import dataclass

from categories import Category, categorize
from utils import ComparePeriods, GroupTotal, fmt_money, group_by_name

MAX_ITEMS_PER_CATEGORY = 6
LIMIT_WARN_PERCENT = 80


def esc(text: str) -> str:
    return html.escape(text, quote=False)


def _percent(part: int, whole: int) -> int:
    return round(part * 100 / whole) if whole else 0


# --- Kategoriyalar ------------------------------------------------------------------

@dataclass(frozen=True)
class CategoryTotal:
    category: Category
    total: int
    items: list[GroupTotal]


def by_category(expenses) -> list[CategoryTotal]:
    buckets: dict[Category, list] = {}
    for e in expenses:
        buckets.setdefault(categorize(e.name), []).append(e)
    result = [
        CategoryTotal(cat, sum(e.amount for e in items), group_by_name(items))
        for cat, items in buckets.items()
    ]
    result.sort(key=lambda c: (-c.total, c.category.name))
    return result


def breakdown_lines(expenses) -> list[str]:
    lines = []
    for ct in by_category(expenses):
        lines.append(f"{ct.category.title} — <b>{fmt_money(ct.total)}</b>")
        for g in ct.items[:MAX_ITEMS_PER_CATEGORY]:
            times = f" ({g.count} marta)" if g.count > 1 else ""
            lines.append(f"      • {esc(g.name)} — {fmt_money(g.total)}{times}")
        rest = ct.items[MAX_ITEMS_PER_CATEGORY:]
        if rest:
            lines.append(f"      • …yana {len(rest)} xil — {fmt_money(sum(g.total for g in rest))}")
    return lines


# --- Limit ------------------------------------------------------------------------

def limit_usage(spent: int, limit: int) -> str:
    """'2 338 000 / 3 000 000 (78%), qoldi 662 000 so'm'"""
    head = f"{fmt_money(spent)} / {fmt_money(limit)} ({_percent(spent, limit)}%)"
    if spent <= limit:
        return f"{head}, qoldi {fmt_money(limit - spent)} so'm"
    return f"{head}, {fmt_money(spent - limit)} so'm oshib ketdi"


def limit_status(spent: int, limit: int) -> str:
    return f"{'🎯' if spent <= limit else '🚨'} Limit: {limit_usage(spent, limit)}"


def limit_alert(before: int, after: int, limit: int | None) -> str | None:
    """Yangi xarajatdan keyin ogohlantirish: 80% yoki 100% chegarasidan o'tilganda — alohida,
    80% dan oshgandan keyin esa har safar qisqa holat qatori."""
    if not limit:
        return None
    if before <= limit < after:
        return f"🚨 <b>Diqqat! Oylik limitdan oshdingiz.</b>\n{limit_status(after, limit)}"
    warn = limit * LIMIT_WARN_PERCENT / 100
    if before < warn <= after:
        return f"⚠️ <b>Diqqat! Oylik limitning {LIMIT_WARN_PERCENT}% iga yetdingiz.</b>\n{limit_status(after, limit)}"
    if after >= warn:
        return limit_status(after, limit)
    return None


# --- Solishtirish -----------------------------------------------------------------

def change_text(cur: int, prev: int) -> str:
    diff = cur - prev
    if diff == 0:
        return "teng"
    word = "ko'p" if diff > 0 else "kam"
    pct = f" ({'+' if diff > 0 else '−'}{_percent(abs(diff), prev)}%)" if prev else ""
    return f"{fmt_money(abs(diff))} so'm {word}{pct}"


def comparison_line(cur: int, prev: int, prev_label: str) -> str:
    if prev == 0:
        return f"↔️ {prev_label}: xarajat yozilmagan, solishtirib bo'lmaydi"
    icon = "📈" if cur > prev else ("📉" if cur < prev else "↔️")
    return f"{icon} {prev_label} bilan solishtirganda: {change_text(cur, prev)}"


def compare_report(periods: ComparePeriods, cur_expenses, prev_expenses) -> str:
    cur_total = sum(e.amount for e in cur_expenses)
    prev_total = sum(e.amount for e in prev_expenses)
    lines = [
        "📊 <b>Oylarni solishtirish</b>",
        f"<b>{periods.cur_label}</b>: {fmt_money(cur_total)} so'm",
        f"<b>{periods.prev_label}</b>: {fmt_money(prev_total)} so'm",
    ]
    if prev_total:
        lines.append(f"Farqi: <b>{change_text(cur_total, prev_total)}</b>")
    if periods.partial:
        lines.append("<i>Oy hali tugamagan, shuning uchun o'tgan oyning xuddi shu kunlari olindi.</i>")
    if not cur_expenses and not prev_expenses:
        lines += ["", "Ikkala davrda ham xarajat yozilmagan."]
        return "\n".join(lines)

    cur_by = {c.category: c.total for c in by_category(cur_expenses)}
    prev_by = {c.category: c.total for c in by_category(prev_expenses)}
    cats = sorted(set(cur_by) | set(prev_by), key=lambda c: (-cur_by.get(c, 0), -prev_by.get(c, 0), c.name))
    lines += ["", "<b>Kategoriyalar bo'yicha</b> (bu oy / o'tgan oy):"]
    for cat in cats:
        c, p = cur_by.get(cat, 0), prev_by.get(cat, 0)
        diff = c - p
        sign = "+" if diff > 0 else ("−" if diff < 0 else "±")
        lines.append(f"{cat.title}: {fmt_money(c)} / {fmt_money(p)}  ({sign}{fmt_money(abs(diff))})")
    return "\n".join(lines)


# --- Davr hisoboti ----------------------------------------------------------------

def period_report(title: str, expenses, incomes, extra_lines=()) -> str:
    """/bugun, /hafta, /oy uchun umumiy hisobot."""
    if not expenses and not incomes:
        return "\n".join([title, "", "Bu davrda hech narsa yozilmagan.", *extra_lines])

    total = sum(e.amount for e in expenses)
    lines = [title, f"💸 Xarajat: <b>{fmt_money(total)}</b> so'm  ({len(expenses)} ta yozuv)"]
    if incomes:
        lines.append(f"💰 Kirim: <b>{fmt_money(sum(i.amount for i in incomes))}</b> so'm")
    lines += extra_lines
    if expenses:
        lines.append("")
        lines += breakdown_lines(expenses)
    if incomes:
        lines += ["", "💰 <b>Kirimlar</b>"]
        lines += [f"      • {esc(g.name)} — {fmt_money(g.total)}" for g in group_by_name(incomes)]
    return "\n".join(lines)


def balance_line(income: int, expense: int) -> str:
    left = income - expense
    if left >= 0:
        return f"🧮 Qoldi: <b>{fmt_money(left)}</b> so'm"
    return f"🧮 Qoldi: <b>−{fmt_money(-left)}</b> so'm (xarajat kirimdan ko'p)"
