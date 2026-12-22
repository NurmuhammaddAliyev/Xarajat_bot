"""Testlar uchun umumiy narsalar: sozlamalar, soxta Telegram API, baza tanlash.

Bu modul har bir test faylida BIRINCHI import qilinadi: config yuklanishidan oldin
muhit o'zgaruvchilarini o'rnatadi (haqiqiy .env va bazaga tegmaslik uchun).
"""

import asyncio
import html
import json
import os
import re
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

# PostgreSQL testlari uchun alohida, BO'SH test bazasi (jadvallar o'chirib qayta yaratiladi!).
# Masalan: set TEST_DATABASE_URL=postgresql://postgres@localhost:5432/xarajat_test
TEST_PG_URL = os.environ.get("TEST_DATABASE_URL", "").strip()

_TMP = tempfile.TemporaryDirectory()
os.environ.update(
    BOT_TOKEN="123456:TEST-TOKEN",
    ALLOWED_USER_ID="111",
    DATABASE_URL="",
    DB_PATH=str(Path(_TMP.name) / "test.db"),
    TIMEZONE="Asia/Tashkent",
    REMINDER_TIME="21:00",
    WEBHOOK_URL="",
    RENDER_EXTERNAL_URL="",
    RENDER="",
)
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from telegram import Update  # noqa: E402
from telegram.request import BaseRequest  # noqa: E402

import config  # noqa: E402
import db  # noqa: E402

OWNER = 111
STRANGER = 222
SECOND = 333  # ro'yxatga qo'shiladigan ikkinchi foydalanuvchi
BOT_USER = {"id": 999, "is_bot": True, "first_name": "Xarajat", "username": "xarajat_test_bot"}
FIXED_NOW = datetime(2026, 12, 21, 12, 30)  # dushanba


class FakeTelegram(BaseRequest):
    """Bot API o'rniga: so'rovlarni yozib oladi va soxta javob qaytaradi."""

    def __init__(self):
        self.calls = []
        self._next_id = 5000
        self.on_get_updates = None
        self.on_set_webhook = None

    @property
    def read_timeout(self):
        return None

    async def initialize(self):
        pass

    async def shutdown(self):
        pass

    async def do_request(self, url, method, request_data=None, **_):
        endpoint = url.rsplit("/", 1)[-1]
        params = dict(request_data.parameters) if request_data else {}
        files = request_data.multipart_data if request_data and request_data.contains_files else {}
        self.calls.append((endpoint, params, files))
        result = await self._result(endpoint, params)
        return 200, json.dumps({"ok": True, "result": result}).encode()

    async def _result(self, endpoint, params):
        if endpoint == "getMe":
            return BOT_USER
        if endpoint == "getUpdates":
            if self.on_get_updates:
                return self.on_get_updates()
            await asyncio.sleep(0.05)
            return []
        if endpoint == "setWebhook" and self.on_set_webhook:
            self.on_set_webhook(asyncio.get_running_loop())
        if endpoint in ("sendMessage", "editMessageText", "editMessageReplyMarkup", "sendDocument"):
            return self.message(params)
        return True

    def message(self, params):
        """Bot yuborgan xabarni Telegram qaytaradigan ko'rinishga keltiradi."""
        self._next_id += 1
        text = html.unescape(re.sub(r"<[^>]+>", "", params.get("text", "")))
        msg = {
            "message_id": params.get("message_id", self._next_id),
            "date": int(time.time()),
            "chat": {"id": params.get("chat_id", OWNER), "type": "private"},
            "from": BOT_USER,
            "text": text,
        }
        if "reply_markup" in params:
            msg["reply_markup"] = params["reply_markup"]
        if "document" in params or params.get("caption"):
            msg.pop("text")
            msg["document"] = {"file_id": "f", "file_unique_id": "u"}
        return msg

    def sent(self, endpoint):
        return [c for c in self.calls if c[0] == endpoint]

    def last(self, endpoint):
        found = self.sent(endpoint)
        return found[-1] if found else None

    def clear(self):
        self.calls.clear()


class Updates:
    """Foydalanuvchidan keladigan soxta yangilanishlar."""

    def __init__(self, bot):
        self.bot = bot
        self.update_id = 0
        self.message_id = 0

    @staticmethod
    def user(uid):
        return {"id": uid, "is_bot": False, "first_name": "Foydalanuvchi" if uid == OWNER else "Begona"}

    def raw_text(self, uid, text, edited=False):
        self.update_id += 1
        self.message_id += 1
        msg = {
            "message_id": self.message_id,
            "date": int(time.time()),
            "chat": {"id": uid, "type": "private"},
            "from": self.user(uid),
            "text": text,
        }
        if text.startswith("/"):
            msg["entities"] = [{"type": "bot_command", "offset": 0, "length": len(text.split()[0])}]
        if edited:
            msg["edit_date"] = int(time.time())
        return {"update_id": self.update_id, ("edited_message" if edited else "message"): msg}

    def text(self, uid, text, edited=False):
        return Update.de_json(self.raw_text(uid, text, edited), self.bot)

    def photo(self, uid):
        self.update_id += 1
        self.message_id += 1
        msg = {
            "message_id": self.message_id,
            "date": int(time.time()),
            "chat": {"id": uid, "type": "private"},
            "from": self.user(uid),
            "photo": [{"file_id": "p", "file_unique_id": "pu", "width": 10, "height": 10}],
        }
        return Update.de_json({"update_id": self.update_id, "message": msg}, self.bot)

    def callback(self, uid, data, bot_message):
        self.update_id += 1
        payload = {
            "update_id": self.update_id,
            "callback_query": {
                "id": f"cb{self.update_id}",
                "from": self.user(uid),
                "chat_instance": "ci",
                "data": data,
                "message": bot_message,
            },
        }
        return Update.de_json(payload, self.bot)


def buttons(markup_dict):
    return [b for row in (markup_dict or {}).get("inline_keyboard", []) for b in row]


def reset_db():
    if db.using_postgres():
        with db._connect() as conn:
            conn.execute("DROP TABLE IF EXISTS entries")
            conn.execute("DROP TABLE IF EXISTS settings")
    else:
        path = Path(config.DB_PATH)
        if path.exists():
            path.unlink()
    db.init_db()


def count_rows(user_id=OWNER):
    return len(db.last_entries(user_id, 1000))


class UseDatabase:
    """Testni tanlangan bazada ishlatadi: '' — SQLite, aks holda PostgreSQL manzili."""

    database_url = ""

    def use_database(self):
        db.close()
        patcher = patch.object(config, "DATABASE_URL", self.database_url)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(db.close)
        reset_db()


def postgres_variant(cls):
    """Test sinfining PostgreSQL varianti (TEST_DATABASE_URL bo'lmasa o'tkazib yuboriladi)."""
    import unittest

    variant = type(
        cls.__name__ + "Postgres", (cls,), {"database_url": TEST_PG_URL, "__module__": cls.__module__}
    )
    return unittest.skipUnless(TEST_PG_URL, "TEST_DATABASE_URL berilmagan — PostgreSQL testlari o'tkazildi")(variant)
