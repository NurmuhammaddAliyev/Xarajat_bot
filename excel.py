"""Oylik ro'yxatni Excel (.xlsx) faylga aylantirish."""

from io import BytesIO

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from categories import categorize
from reports import by_category
from utils import group_by_name, month_title

_MONEY = "#,##0"
_PCT = "0.0%"
_HEADER_FONT = Font(bold=True, color="FFFFFF")
_HEADER_FILL = PatternFill("solid", fgColor="2F5597")
_TOTAL_FONT = Font(bold=True)
_TOTAL_FILL = PatternFill("solid", fgColor="DDEBF7")
_THIN = Side(style="thin", color="BFBFBF")
_BORDER = Border(top=_THIN, bottom=_THIN, left=_THIN, right=_THIN)


def _title(ws, text: str) -> None:
    ws.append([text])
    ws.cell(row=ws.max_row, column=1).font = Font(bold=True, size=14)
    ws.append([])


def _header(ws, headers: list[str]) -> int:
    ws.append(headers)
    row = ws.max_row
    for col in range(1, len(headers) + 1):
        cell = ws.cell(row=row, column=col)
        cell.font = _HEADER_FONT
        cell.fill = _HEADER_FILL
        cell.alignment = Alignment(horizontal="center", vertical="center")
        cell.border = _BORDER
    return row


def _row(ws, values: list, formats: dict[int, str] | None = None, total: bool = False) -> None:
    ws.append(values)
    r = ws.max_row
    for col in range(1, len(values) + 1):
        cell = ws.cell(row=r, column=col)
        cell.border = _BORDER
        if total:
            cell.font = _TOTAL_FONT
            cell.fill = _TOTAL_FILL
    for col, fmt in (formats or {}).items():
        ws.cell(row=r, column=col).number_format = fmt


def _widths(ws, widths: list[int]) -> None:
    for col, width in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(col)].width = width


def build_month_excel(expenses, incomes, year: int, month: int, limit: int | None = None) -> BytesIO:
    """Varaqlar: 'Xarajatlar', 'Jamlanma', kirim bo'lsa 'Kirimlar'.
    Jami qiymatlar formula emas, tayyor son: telefondagi ko'ruvchilar ham to'g'ri ko'rsatadi."""
    wb = Workbook()
    title = month_title(year, month)
    total = sum(e.amount for e in expenses)
    income_total = sum(i.amount for i in incomes)

    # 1) Har bir xarajat
    ws = wb.active
    ws.title = "Xarajatlar"
    _title(ws, f"Xarajatlar — {title}")
    header_row = _header(ws, ["№", "Sana", "Vaqt", "Nomi", "Kategoriya", "Summa (so'm)"])
    for i, e in enumerate(expenses, start=1):
        _row(
            ws,
            [i, e.at.date(), e.at.strftime("%H:%M"), e.name, categorize(e.name).name, e.amount],
            {2: "DD.MM.YYYY", 6: _MONEY},
        )
    _row(ws, ["", "", "", "JAMI", "", total], {6: _MONEY}, total=True)
    _widths(ws, [6, 12, 8, 30, 20, 16])
    ws.freeze_panes = ws.cell(row=header_row + 1, column=1)

    # 2) Jamlanma
    ws2 = wb.create_sheet("Jamlanma")
    _title(ws2, f"Jamlanma — {title}")
    _row(ws2, ["Xarajat", total], {2: _MONEY})
    if incomes:
        _row(ws2, ["Kirim", income_total], {2: _MONEY})
        _row(ws2, ["Qoldi", income_total - total], {2: _MONEY}, total=True)
    if limit:
        _row(ws2, ["Oylik limit", limit], {2: _MONEY})
        _row(ws2, ["Limitdan qoldi", limit - total], {2: _MONEY})
    ws2.append([])

    _header(ws2, ["Kategoriya", "Summa (so'm)", "Ulushi"])
    for ct in by_category(expenses):
        _row(ws2, [ct.category.name, ct.total, ct.total / total if total else 0], {2: _MONEY, 3: _PCT})
    _row(ws2, ["JAMI", total, 1 if total else 0], {2: _MONEY, 3: _PCT}, total=True)
    ws2.append([])

    _header(ws2, ["Nomi", "Summa (so'm)", "Ulushi", "Necha marta", "Kategoriya"])
    for g in group_by_name(expenses):
        _row(
            ws2,
            [g.name, g.total, g.total / total if total else 0, g.count, categorize(g.name).name],
            {2: _MONEY, 3: _PCT},
        )
    _widths(ws2, [30, 16, 10, 13, 20])

    # 3) Kirimlar
    if incomes:
        ws3 = wb.create_sheet("Kirimlar")
        _title(ws3, f"Kirimlar — {title}")
        _header(ws3, ["№", "Sana", "Nomi", "Summa (so'm)"])
        for i, inc in enumerate(incomes, start=1):
            _row(ws3, [i, inc.at.date(), inc.name, inc.amount], {2: "DD.MM.YYYY", 4: _MONEY})
        _row(ws3, ["", "", "JAMI", income_total], {4: _MONEY}, total=True)
        _widths(ws3, [6, 12, 30, 16])

    buf = BytesIO()
    wb.save(buf)
    buf.seek(0)
    return buf
