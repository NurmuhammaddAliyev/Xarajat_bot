"""Bot sozlamalari. Hammasi .env faylidan (yoki muhit o'zgaruvchilaridan) o'qiladi."""

import hashlib
import os
from datetime import time
from pathlib import Path
from zoneinfo import ZoneInfo

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent

# Muhitda allaqachon bor o'zgaruvchilar (masalan Render'da) .env dan ustun turadi.
load_dotenv(BASE_DIR / ".env")


def _read_user_ids(raw: str | None) -> tuple[int, ...]:
    """Vergul bilan ajratilgan ID'lar: "111" yoki "111, 222". Takrorlangani bir marta olinadi."""
    parts = [part.strip() for part in (raw or "").split(",")]
    try:
        return tuple(dict.fromkeys(int(part) for part in parts if part))
    except ValueError:
        raise SystemExit(
            f"ALLOWED_USER_ID faqat raqam bo'lishi kerak (bir nechta bo'lsa, vergul bilan: 111,222), hozir: {raw!r}"
        )


def _read_database_url(raw: str | None) -> str:
    """Neon'dan nusxalashdagi odatiy xatolarni kechiradi: "psql '...'" va qo'shtirnoqlar."""
    url = (raw or "").strip()
    if url.lower().startswith("psql "):
        url = url[5:].strip()
    url = url.strip("'\"").strip()
    if url and not url.startswith(("postgresql://", "postgres://")):
        # Manzilning o'zini chiqarmaymiz — unda parol bor.
        raise SystemExit("DATABASE_URL 'postgresql://' bilan boshlanishi kerak. Neon'dan manzilni qayta nusxalang.")
    return url


def _read_db_path(raw: str | None) -> Path:
    path = Path((raw or "").strip() or "xarajatlar.db")
    return path if path.is_absolute() else BASE_DIR / path


# Telegram bot tokeni (@BotFather beradi).
BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()

# Bot faqat shu Telegram ID egalariga javob beradi (bir nechta bo'lsa, vergul bilan: 111,222).
# Har kimning yozuvlari, limiti va eslatma sozlamasi alohida saqlanadi.
# Bo'sh qolsa, bot "sozlash rejimi"da ishlaydi: yozgan odamga uning ID raqamini aytadi, xolos.
ALLOWED_USER_IDS = _read_user_ids(os.getenv("ALLOWED_USER_ID"))

# PostgreSQL (Neon) ulanish manzili: postgresql://user:parol@host/baza?sslmode=require
# Bo'sh bo'lsa, SQLite fayli (DB_PATH) ishlatiladi — faqat kompyuterda sinab ko'rish uchun.
DATABASE_URL = _read_database_url(os.getenv("DATABASE_URL"))

# SQLite fayli (DATABASE_URL bo'lmaganda). Nisbiy yo'l loyiha papkasiga nisbatan olinadi.
DB_PATH = _read_db_path(os.getenv("DB_PATH"))

# Render o'zi RENDER=true qo'yadi. U yerda SQLite fayli har qayta ishga tushganda o'chib ketadi.
ON_RENDER = bool(os.getenv("RENDER", "").strip())

# Sanalar shu vaqt mintaqasida hisoblanadi.
TIMEZONE = ZoneInfo(os.getenv("TIMEZONE", "").strip() or "Asia/Tashkent")


def _read_time(raw: str | None) -> time:
    raw = (raw or "").strip() or "21:00"
    try:
        hours, minutes = (int(part) for part in raw.split(":"))
        return time(hours, minutes, tzinfo=TIMEZONE)
    except ValueError:
        raise SystemExit(f"REMINDER_TIME SS:DD ko'rinishida bo'lishi kerak (masalan 21:00), hozir: {raw!r}")


# Kechki eslatma vaqti (TIMEZONE bo'yicha): shu kuni hech narsa yozilmagan bo'lsa, bot eslatadi.
REMINDER_TIME = _read_time(os.getenv("REMINDER_TIME"))

# Webhook (Render uchun). WEBHOOK_URL bo'lmasa, Render o'zi beradigan RENDER_EXTERNAL_URL olinadi.
# Ikkalasi ham bo'sh bo'lsa, bot polling rejimida ishlaydi (kompyuterda shunday).
WEBHOOK_URL = (os.getenv("WEBHOOK_URL") or os.getenv("RENDER_EXTERNAL_URL") or "").strip().rstrip("/")
PORT = int(os.getenv("PORT", "").strip() or "8080")
# Telegram har bir webhook so'roviga shu maxfiy belgini qo'shadi; begona so'rovlar rad etiladi.
WEBHOOK_SECRET = (
    os.getenv("WEBHOOK_SECRET", "").strip()
    or hashlib.sha256(("xarajat-bot:" + BOT_TOKEN).encode()).hexdigest()[:40]
)
