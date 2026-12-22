"""Baza bilan ishlash: xarajat va kirimlarni saqlash, o'qish, o'chirish; sozlamalar.

DATABASE_URL berilgan bo'lsa — PostgreSQL (Neon; kompyuterda ham, Render'da ham).
Berilmagan bo'lsa — SQLite fayli (kompyuterda tez sinab ko'rish uchun).
"""

import sqlite3
from contextlib import closing, contextmanager
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import config

EXPENSE = "expense"
INCOME = "income"

_SQLITE_TS = "%Y-%m-%d %H:%M:%S"

_SCHEMA_PG = [
    """
    CREATE TABLE IF NOT EXISTS entries (
        id          BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
        user_id     BIGINT      NOT NULL,
        kind        TEXT        NOT NULL CHECK (kind IN ('expense', 'income')),
        name        TEXT        NOT NULL,
        amount      BIGINT      NOT NULL CHECK (amount > 0),   -- so'mda, butun son
        occurred_at TIMESTAMP   NOT NULL,                      -- mahalliy (Toshkent) vaqti
        created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_entries_user_time ON entries (user_id, occurred_at)",
    """
    CREATE TABLE IF NOT EXISTS settings (
        user_id BIGINT NOT NULL,
        setting TEXT   NOT NULL,
        value   TEXT   NOT NULL,
        PRIMARY KEY (user_id, setting)
    )
    """,
]

_SCHEMA_SQLITE = [
    """
    CREATE TABLE IF NOT EXISTS entries (
        id          INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id     INTEGER NOT NULL,
        kind        TEXT    NOT NULL CHECK (kind IN ('expense', 'income')),
        name        TEXT    NOT NULL,
        amount      INTEGER NOT NULL CHECK (amount > 0),
        occurred_at TEXT    NOT NULL,                  -- 'YYYY-MM-DD HH:MM:SS', mahalliy vaqt
        created_at  TEXT    NOT NULL DEFAULT (datetime('now'))
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_entries_user_time ON entries (user_id, occurred_at)",
    """
    CREATE TABLE IF NOT EXISTS settings (
        user_id INTEGER NOT NULL,
        setting TEXT    NOT NULL,
        value   TEXT    NOT NULL,
        PRIMARY KEY (user_id, setting)
    )
    """,
]

_COLUMNS = "id, name, amount, occurred_at, kind"


@dataclass(frozen=True)
class Entry:
    id: int
    name: str
    amount: int
    at: datetime          # qachon yozilgan (mahalliy vaqt)
    kind: str = EXPENSE   # 'expense' yoki 'income'

    @property
    def is_income(self) -> bool:
        return self.kind == INCOME


# --- Ulanish ---------------------------------------------------------------------

_pool = None  # PostgreSQL ulanishlar hovuzi (birinchi so'rovda ochiladi)


def using_postgres() -> bool:
    return bool(config.DATABASE_URL)


def _pg_pool():
    global _pool
    if _pool is None:
        from psycopg_pool import ConnectionPool

        _pool = ConnectionPool(
            config.DATABASE_URL,
            # Bo'sh turgan ulanishlar 2 daqiqada yopiladi: Neon bazasi ishlatilmaganda "uxlay" oladi
            # va bepul hisoblash soatlari behuda sarflanmaydi.
            min_size=0,
            max_size=4,
            max_idle=120,
            timeout=30,  # uxlab yotgan Neon uyg'onishiga vaqt
            # Uzoq turgan ulanishni server uzib qo'ygan bo'lishi mumkin — ishlatishdan oldin tekshiriladi.
            check=ConnectionPool.check_connection,
            # Neon'ning pooled manzili (PgBouncer) bilan muammosiz ishlash uchun saqlangan so'rovlar o'chiriladi.
            kwargs={"prepare_threshold": None},
            open=True,
            name="xarajat",
        )
    return _pool


@contextmanager
def _connect():
    """Ulanish beradi; blok xatosiz tugasa commit, xato bo'lsa rollback."""
    if using_postgres():
        with _pg_pool().connection() as conn:
            yield conn
    else:
        path = Path(config.DB_PATH)
        path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(path)) as conn, conn:
            yield conn


def _sql(query: str) -> str:
    """So'rovlar '?' bilan yozilgan; PostgreSQL '%s' ni kutadi."""
    return query.replace("?", "%s") if using_postgres() else query


def _ts(value: datetime):
    return value if using_postgres() else value.strftime(_SQLITE_TS)


def _row_to_entry(row) -> Entry:
    at = row[3] if isinstance(row[3], datetime) else datetime.strptime(row[3], _SQLITE_TS)
    return Entry(id=int(row[0]), name=row[1], amount=int(row[2]), at=at, kind=row[4])


def init_db() -> None:
    with _connect() as conn:
        for statement in (_SCHEMA_PG if using_postgres() else _SCHEMA_SQLITE):
            conn.execute(statement)


def close() -> None:
    """Bot to'xtaganda PostgreSQL ulanishlarini yopadi."""
    global _pool
    if _pool is not None:
        _pool.close()
        _pool = None


# --- Yozuvlar ---------------------------------------------------------------------

def add_entry(user_id: int, kind: str, name: str, amount: int, at: datetime) -> int:
    with _connect() as conn:
        row = conn.execute(
            _sql(
                "INSERT INTO entries (user_id, kind, name, amount, occurred_at) "
                "VALUES (?, ?, ?, ?, ?) RETURNING id"
            ),
            (user_id, kind, name, amount, _ts(at)),
        ).fetchone()
    return int(row[0])


def add_expense(user_id: int, name: str, amount: int, at: datetime) -> int:
    return add_entry(user_id, EXPENSE, name, amount, at)


def add_income(user_id: int, name: str, amount: int, at: datetime) -> int:
    return add_entry(user_id, INCOME, name, amount, at)


def get_entries(user_id: int, start: datetime, end: datetime, kind: str | None = None) -> list[Entry]:
    """[start, end) oralig'idagi yozuvlar, vaqt bo'yicha. kind=None — hammasi."""
    query = f"SELECT {_COLUMNS} FROM entries WHERE user_id = ? AND occurred_at >= ? AND occurred_at < ?"
    params: list = [user_id, _ts(start), _ts(end)]
    if kind:
        query += " AND kind = ?"
        params.append(kind)
    with _connect() as conn:
        rows = conn.execute(_sql(query + " ORDER BY occurred_at, id"), params).fetchall()
    return [_row_to_entry(r) for r in rows]


def get_expenses(user_id: int, start: datetime, end: datetime) -> list[Entry]:
    return get_entries(user_id, start, end, EXPENSE)


def get_incomes(user_id: int, start: datetime, end: datetime) -> list[Entry]:
    return get_entries(user_id, start, end, INCOME)


def total_between(user_id: int, start: datetime, end: datetime, kind: str = EXPENSE) -> int:
    with _connect() as conn:
        (total,) = conn.execute(
            _sql(
                "SELECT COALESCE(SUM(amount), 0) FROM entries "
                "WHERE user_id = ? AND kind = ? AND occurred_at >= ? AND occurred_at < ?"
            ),
            (user_id, kind, _ts(start), _ts(end)),
        ).fetchone()
    return int(total)  # PostgreSQL SUM() Decimal qaytaradi


def count_between(user_id: int, start: datetime, end: datetime) -> int:
    """Davrdagi barcha yozuvlar soni (xarajat ham, kirim ham)."""
    with _connect() as conn:
        (count,) = conn.execute(
            _sql("SELECT COUNT(*) FROM entries WHERE user_id = ? AND occurred_at >= ? AND occurred_at < ?"),
            (user_id, _ts(start), _ts(end)),
        ).fetchone()
    return int(count)


def get_entry(user_id: int, entry_id: int) -> Entry | None:
    with _connect() as conn:
        row = conn.execute(
            _sql(f"SELECT {_COLUMNS} FROM entries WHERE user_id = ? AND id = ?"),
            (user_id, entry_id),
        ).fetchone()
    return _row_to_entry(row) if row else None


def last_entries(user_id: int, limit: int = 10) -> list[Entry]:
    """Eng oxirgi yozuvlar (xarajat va kirim), eng yangisi birinchi."""
    with _connect() as conn:
        rows = conn.execute(
            _sql(f"SELECT {_COLUMNS} FROM entries WHERE user_id = ? ORDER BY occurred_at DESC, id DESC LIMIT ?"),
            (user_id, limit),
        ).fetchall()
    return [_row_to_entry(r) for r in rows]


def delete_entry(user_id: int, entry_id: int) -> Entry | None:
    """Yozuvni o'chiradi va o'chirilgan yozuvni qaytaradi (topilmasa None)."""
    with _connect() as conn:
        row = conn.execute(
            _sql(f"DELETE FROM entries WHERE user_id = ? AND id = ? RETURNING {_COLUMNS}"),
            (user_id, entry_id),
        ).fetchone()
    return _row_to_entry(row) if row else None


# --- Sozlamalar (limit, eslatma) ----------------------------------------------------

def get_setting(user_id: int, setting: str) -> str | None:
    with _connect() as conn:
        row = conn.execute(
            _sql("SELECT value FROM settings WHERE user_id = ? AND setting = ?"), (user_id, setting)
        ).fetchone()
    return row[0] if row else None


def set_setting(user_id: int, setting: str, value: str) -> None:
    with _connect() as conn:
        conn.execute(
            _sql(
                "INSERT INTO settings (user_id, setting, value) VALUES (?, ?, ?) "
                "ON CONFLICT (user_id, setting) DO UPDATE SET value = excluded.value"
            ),
            (user_id, setting, value),
        )


def delete_setting(user_id: int, setting: str) -> None:
    with _connect() as conn:
        conn.execute(_sql("DELETE FROM settings WHERE user_id = ? AND setting = ?"), (user_id, setting))


def get_monthly_limit(user_id: int) -> int | None:
    value = get_setting(user_id, "monthly_limit")
    return int(value) if value else None


def set_monthly_limit(user_id: int, amount: int | None) -> None:
    if amount:
        set_setting(user_id, "monthly_limit", str(amount))
    else:
        delete_setting(user_id, "monthly_limit")


def reminder_enabled(user_id: int) -> bool:
    return get_setting(user_id, "reminder") != "off"  # odatda yoqilgan


def set_reminder(user_id: int, enabled: bool) -> None:
    set_setting(user_id, "reminder", "on" if enabled else "off")
