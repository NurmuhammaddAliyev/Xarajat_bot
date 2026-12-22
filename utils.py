"""Matnni tahlil qilish, summani formatlash va sana oraliqlari."""

import re
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

MONTHS = [
    "yanvar", "fevral", "mart", "aprel", "may", "iyun",
    "iyul", "avgust", "sentabr", "oktabr", "noyabr", "dekabr",
]

MAX_AMOUNT = 10**12  # bundan katta summa xato deb hisoblanadi
MAX_NAME_LEN = 100

# "8000", "150 000", "150.000", "150,000", "1.5" (faqat ko'paytiruvchi bilan ma'noli)
_NUMBER = r"(?P<int>\d{1,3}(?:[ .,'’]\d{3})+|\d+)(?:[.,](?P<frac>\d{1,2}))?"
# "45k", "45 ming", "1.5 mln" ...; ortidan harf kelmasligi kerak ("8000 kofe" -> k emas)
_MULT = r"(?:\s*(?P<mult>k|к|ming|минг|мин|тыс|mln|млн|million|миллион|mlrd|млрд)(?!\w))?"
# ixtiyoriy "so'm" so'zi
_SOM = r"(?:\s*(?:so['’‘ʻ`]?m|sum|сўм|сум)(?!\w))?"
_SEP = r"\s*[:=\-–—]?\s*"

# "non 8000" — avval nom, keyin summa (nom raqam bilan tugamasligi kerak)
_NAME_FIRST = re.compile(rf"^(?P<name>.*?\D){_SEP}{_NUMBER}{_MULT}{_SOM}\s*$", re.IGNORECASE)
# "8000 non" — avval summa, keyin nom
_AMOUNT_FIRST = re.compile(rf"^{_NUMBER}{_MULT}{_SOM}{_SEP}(?P<name>\D.*?)\s*$", re.IGNORECASE)

_MULTIPLIERS = {
    "k": 1_000, "к": 1_000, "ming": 1_000, "минг": 1_000, "мин": 1_000, "тыс": 1_000,
    "mln": 1_000_000, "млн": 1_000_000, "million": 1_000_000, "миллион": 1_000_000,
    "mlrd": 1_000_000_000, "млрд": 1_000_000_000,
}


EXPENSE = "expense"
INCOME = "income"


@dataclass(frozen=True)
class ParsedExpense:
    name: str
    amount: int
    kind: str = EXPENSE


_AMOUNT_ONLY = re.compile(rf"^{_NUMBER}{_MULT}{_SOM}$", re.IGNORECASE)


def parse_amount(text: str) -> int | None:
    """'3 000 000', '3 mln', '500k' -> butun son. Tushunilmasa None."""
    match = _AMOUNT_ONLY.match(text.strip())
    if not match:
        return None
    amount = _to_amount(match.group("int"), match.group("frac"), match.group("mult"))
    return amount if 0 < amount < MAX_AMOUNT else None


def parse_entry(line: str) -> ParsedExpense | None:
    """Bir qatorni tushunadi.

    'non 8000'          -> xarajat
    '+5 000 000 oylik'  -> kirim ('+' bilan boshlansa)
    '+5 000 000'        -> kirim, nomi 'Kirim'
    """
    line = line.strip().rstrip(".!,;").rstrip()
    if line.startswith("+"):
        rest = line[1:].strip()
        amount = parse_amount(rest)  # faqat summa: "+5 mln"
        if amount:
            return ParsedExpense("Kirim", amount, INCOME)
        parsed = parse_line(rest)
        return ParsedExpense(parsed.name, parsed.amount, INCOME) if parsed else None
    if line[:1] in ("-", "−", "–"):  # "-8000 non" ham xarajat
        line = line[1:].strip()
    return parse_line(line)


# "1.500 mln" — bir yarim million (minglik ajratgich emas, o'nli kasr)
_DECIMAL_MLN = re.compile(r"\d{1,3}[.,]\d{3}")

# Bir qatordagi bir nechta yozuvni ajratadi: "non 8000, sut 12000", "non 8000 va sut 12000"
_ENTRY_SPLIT = re.compile(r"\s*[,;]\s+|\s*[,;](?=[^\W\d_])|\s+(?:va|ва)\s+", re.IGNORECASE)
_MIN_SPLIT_AMOUNT = 100  # "un 1, shakar 2 kg 50000" dagi "un 1" alohida xarajat emas

# Nom ichida qolib ketgan summa: "Non 8000 sut", "Non 8 ming"
_AMOUNT_IN_NAME = re.compile(rf"(?<![\w.,]){_NUMBER}{_MULT}(?!\w)", re.IGNORECASE)


def parse_entries(line: str) -> list[ParsedExpense]:
    """Bir qatordagi barcha yozuvlar. Vergul yoki "va" bilan ajratilgan bo'lsa, har biri alohida.

    Har bir bo'lagi o'zi tushunarli bo'lsagina ajratiladi, aks holda qator bitta yozuv deb olinadi.
    """
    parts = [part for part in _ENTRY_SPLIT.split(line.strip()) if part]
    signs = {part.startswith("+") for part in parts}
    if len(parts) > 1 and len(signs) == 1:
        parsed = [parse_entry(part) for part in parts]
        if all(p and p.amount >= _MIN_SPLIT_AMOUNT for p in parsed):
            return parsed
    single = parse_entry(line)
    return [single] if single else []


def has_amount_in_name(name: str) -> bool:
    """Nomda yana bitta summa qolganmi? (ehtimol ikkita xarajat bir qatorga yozilgan)"""
    return any(
        _to_amount(m.group("int"), m.group("frac"), m.group("mult")) >= 1000
        for m in _AMOUNT_IN_NAME.finditer(name)
    )


def _to_amount(int_part: str, frac: str | None, mult: str | None) -> int:
    if mult and _MULTIPLIERS[mult.lower()] >= 1_000_000 and not frac and _DECIMAL_MLN.fullmatch(int_part):
        int_part, frac = re.split(r"[.,]", int_part)
    value = float(re.sub(r"[ .,'’]", "", int_part) + ("." + frac if frac else ""))
    if mult:
        value *= _MULTIPLIERS[mult.lower()]
    return round(value)


def _clean_name(name: str) -> str:
    name = re.sub(r"\s+", " ", name).strip(" \t:=-–—,.;")
    return name[:1].upper() + name[1:] if name else name


# Faqat birlikdan iborat "nom" ("5 mln", "45 ming", "8000 so'm") — bu nom emas.
_UNIT_ONLY = re.compile(
    r"^(?:k|к|ming|минг|мин|тыс|mln|млн|million|миллион|mlrd|млрд)?\s*(?:so['’‘ʻ`]?m|sum|сўм|сум)?$",
    re.IGNORECASE,
)


def parse_line(line: str) -> ParsedExpense | None:
    """'non 8000' -> ParsedExpense('Non', 8000). Tushunilmasa None."""
    line = line.strip()
    if not line:
        return None
    match = _NAME_FIRST.match(line) or _AMOUNT_FIRST.match(line)
    if not match:
        return None
    name = _clean_name(match.group("name"))
    if not re.search(r"[^\W\d_]", name):  # nomda kamida bitta harf bo'lsin
        return None
    if _UNIT_ONLY.match(name):
        return None
    amount = _to_amount(match.group("int"), match.group("frac"), match.group("mult"))
    if amount <= 0 or amount >= MAX_AMOUNT:
        return None
    return ParsedExpense(name=name[:MAX_NAME_LEN], amount=amount)


def fmt_money(amount: int) -> str:
    """150000 -> '150 000'"""
    return f"{amount:,}".replace(",", " ")


def fmt_date(d: date) -> str:
    return d.strftime("%d.%m.%Y")


def month_title(year: int, month: int) -> str:
    return f"{MONTHS[month - 1].capitalize()} {year}"


# --- Sana oraliqlari: hammasi [boshi, oxiri) ko'rinishida, mahalliy vaqtda ---

def day_range(d: date) -> tuple[datetime, datetime]:
    start = datetime.combine(d, time.min)
    return start, start + timedelta(days=1)


def week_range(d: date) -> tuple[datetime, datetime]:
    """Dushanbadan boshlanadigan hafta."""
    start = datetime.combine(d - timedelta(days=d.weekday()), time.min)
    return start, start + timedelta(days=7)


def month_range(year: int, month: int) -> tuple[datetime, datetime]:
    start = datetime(year, month, 1)
    end = datetime(year + 1, 1, 1) if month == 12 else datetime(year, month + 1, 1)
    return start, end


def prev_month(year: int, month: int) -> tuple[int, int]:
    return (year - 1, 12) if month == 1 else (year, month - 1)


@dataclass(frozen=True)
class ComparePeriods:
    """Solishtirish uchun ikki davr. partial=True — joriy oy hali tugamagan."""

    cur: tuple[datetime, datetime]
    prev: tuple[datetime, datetime]
    cur_label: str
    prev_label: str
    partial: bool


def compare_periods(year: int, month: int, today: date) -> ComparePeriods:
    """Joriy oy bo'lsa: 1-sanadan bugungacha va o'tgan oyning xuddi shu kunlari.
    O'tgan oy bo'lsa: ikkala oy to'liq."""
    py, pm = prev_month(year, month)
    cur_start, cur_end = month_range(year, month)
    prev_start, prev_end = month_range(py, pm)
    if (year, month) == (today.year, today.month):
        cur_end = datetime.combine(today, time.min) + timedelta(days=1)
        days = today.day
        prev_cut = min(prev_start + timedelta(days=days), prev_end)  # 31-dekabr vs 30-noyabr
        last_prev_day = (prev_cut - timedelta(days=1)).day
        return ComparePeriods(
            cur=(cur_start, cur_end),
            prev=(prev_start, prev_cut),
            cur_label=f"{MONTHS[month - 1].capitalize()} 1–{today.day}",
            prev_label=f"{MONTHS[pm - 1].capitalize()} 1–{last_prev_day}",
            partial=True,
        )
    return ComparePeriods(
        cur=(cur_start, cur_end),
        prev=(prev_start, prev_end),
        cur_label=month_title(year, month),
        prev_label=month_title(py, pm),
        partial=False,
    )


def parse_month_arg(args: list[str], today: date) -> tuple[int, int]:
    """Buyruqdagi oyni aniqlaydi.

    []            -> shu oy
    ['11']        -> noyabr (agar hali kelmagan bo'lsa — o'tgan yilgi noyabr)
    ['noyabr']    -> xuddi shunday
    ['2026-11'], ['11.2026'], ['11/2026'] -> aniq yil va oy
    Tushunilmasa ValueError.
    """
    text = " ".join(args).strip().lower()
    if not text:
        return today.year, today.month

    m = re.fullmatch(r"(\d{4})[-./](\d{1,2})", text)
    if m:
        year, month = int(m.group(1)), int(m.group(2))
    else:
        m = re.fullmatch(r"(\d{1,2})[-./](\d{4})", text)
        if m:
            month, year = int(m.group(1)), int(m.group(2))
        else:
            month = _month_from_word(text)
            year = today.year if month <= today.month else today.year - 1
    if not 1 <= month <= 12 or not 2000 <= year <= 2100:
        raise ValueError(text)
    return year, month


_MONTH_ALIASES = [
    ("yanvar",), ("fevral",), ("mart",), ("aprel",), ("may",), ("iyun",),
    ("iyul",), ("avgust",), ("sentabr", "sentyabr"), ("oktabr", "oktyabr"), ("noyabr",), ("dekabr",),
]


def _month_from_word(text: str) -> int:
    """'11' -> 11, 'noyabr' / 'noy' / 'sentyabr' -> oy raqami."""
    if text.isdigit():
        return int(text)
    if len(text) >= 3:
        found = {
            i
            for i, aliases in enumerate(_MONTH_ALIASES, start=1)
            for alias in aliases
            if alias.startswith(text) or text.startswith(alias)
        }
        if len(found) == 1:  # "iyu" — iyun ham, iyul ham: noaniq
            return found.pop()
    raise ValueError(text)


@dataclass(frozen=True)
class GroupTotal:
    name: str
    total: int
    count: int


def group_by_name(expenses) -> list[GroupTotal]:
    """Bir xil nomdagi xarajatlarni (katta-kichik harfga qaramay) jamlaydi, kattasidan boshlab."""
    groups: dict[str, list] = {}
    for e in expenses:
        key = e.name.casefold()
        if key not in groups:
            groups[key] = [e.name, 0, 0]
        groups[key][1] += e.amount
        groups[key][2] += 1
    result = [GroupTotal(name, total, count) for name, total, count in groups.values()]
    result.sort(key=lambda g: (-g.total, g.name.casefold()))
    return result
