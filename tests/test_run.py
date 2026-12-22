"""main() ni haqiqiy ishga tushirish: polling va webhook rejimlari, Render himoyasi."""

from helpers import OWNER, FakeTelegram, UseDatabase, Updates, postgres_variant

import asyncio
import socket
import threading
import time
import unittest
from unittest.mock import patch

import httpx

import config
import db
import main


class RunModesTests(UseDatabase, unittest.TestCase):
    def setUp(self):
        self.use_database()
        # Oldingi async testlar yopib ketgan loop o'rniga yangisi (haqiqiy ishga tushirishdagidek).
        asyncio.set_event_loop(asyncio.new_event_loop())

    def test_polling(self):
        tg = FakeTelegram()
        u = Updates(None)
        state = {"n": 0}
        holder = {}

        def on_get_updates():
            state["n"] += 1
            if state["n"] == 1:
                return [u.raw_text(OWNER, "choy 5000"), u.raw_text(OWNER, "+100 000 sovg'a")]
            if state["n"] == 2:  # yangilanishlar qayta ishlangach — to'xtatamiz (bir marta)
                holder["app"].stop_running()
            return []

        tg.on_get_updates = on_get_updates
        app = main.build_application(config.BOT_TOKEN, request=tg)
        holder["app"] = app
        with patch.object(main, "build_application", return_value=app), patch.object(config, "WEBHOOK_URL", ""):
            main.main()

        got = [(e.name, e.amount, e.kind) for e in db.last_entries(OWNER, 10)]
        self.assertCountEqual(got, [("Choy", 5000, "expense"), ("Sovg'a", 100_000, "income")])
        self.assertTrue(tg.sent("setMyCommands"), "buyruqlar menyusi o'rnatilmadi")
        self.assertEqual(tg.sent("getUpdates")[0][1].get("allowed_updates"), main.ALLOWED_UPDATES)

    def test_webhook_server(self):
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]

        tg = FakeTelegram()
        u = Updates(None)
        results = {}
        stop = asyncio.Event()
        secret = config.WEBHOOK_SECRET
        base = f"http://127.0.0.1:{port}"

        def client(loop):
            hook = f"{base}/telegram"
            ok_headers = {"X-Telegram-Bot-Api-Secret-Token": secret}
            try:
                time.sleep(0.3)
                health = httpx.get(f"{base}/health")
                results["health"] = (health.status_code, health.text)
                results["health_head"] = httpx.head(f"{base}/health").status_code
                results["root"] = httpx.get(base + "/").status_code
                results["hook_get"] = httpx.get(hook).status_code
                results["no_secret"] = httpx.post(hook, json=u.raw_text(OWNER, "suv 1000")).status_code
                results["wrong_secret"] = httpx.post(
                    hook, json=u.raw_text(OWNER, "suv 2000"), headers={"X-Telegram-Bot-Api-Secret-Token": "xato"}
                ).status_code
                results["bad_json"] = httpx.post(hook, content=b"{buzuq", headers=ok_headers).status_code
                results["ok"] = httpx.post(hook, json=u.raw_text(OWNER, "suv 3000"), headers=ok_headers).status_code
                time.sleep(0.5)
            finally:
                loop.call_soon_threadsafe(stop.set)

        tg.on_set_webhook = lambda loop: threading.Thread(target=client, args=(loop,), daemon=True).start()
        app = main.build_application(config.BOT_TOKEN, request=tg)
        asyncio.run(
            main.serve_webhook(
                app,
                listen="127.0.0.1",
                port=port,
                base_url="https://xarajat.example.com",
                secret=secret,
                allowed_updates=main.ALLOWED_UPDATES,
                stop=stop,
            )
        )

        self.assertEqual(results["health"], (200, "ok"))
        self.assertEqual(results["health_head"], 200)
        self.assertEqual(results["root"], 404)
        self.assertEqual(results["hook_get"], 405)
        self.assertEqual(results["no_secret"], 403)
        self.assertEqual(results["wrong_secret"], 403)
        self.assertEqual(results["bad_json"], 400)
        self.assertEqual(results["ok"], 200)
        self.assertEqual([(e.name, e.amount) for e in db.last_entries(OWNER, 10)], [("Suv", 3000)])
        self.assertTrue(tg.sent("sendMessage"), "bot yangilanishga javob bermadi")
        self.assertTrue(tg.sent("setMyCommands"), "post_init ishlamadi")
        set_webhook = tg.last("setWebhook")[1]
        self.assertEqual(set_webhook["url"], "https://xarajat.example.com/telegram")
        self.assertEqual(set_webhook["secret_token"], secret)
        self.assertEqual(set_webhook["allowed_updates"], main.ALLOWED_UPDATES)
        self.assertFalse(tg.sent("deleteWebhook"), "to'xtashda webhook o'chirilmasligi kerak")

    def test_main_uses_webhook_on_render(self):
        calls = {}

        async def fake_serve(app, **kwargs):
            calls.update(kwargs)

        with patch.object(config, "WEBHOOK_URL", "https://xarajat-bot.onrender.com"), \
                patch.object(config, "PORT", 10000), \
                patch.object(main, "serve_webhook", fake_serve), \
                patch.object(main, "build_application", return_value=object()):
            main.main()
        self.assertEqual(calls["listen"], "0.0.0.0")
        self.assertEqual(calls["port"], 10000)
        self.assertEqual(calls["base_url"], "https://xarajat-bot.onrender.com")
        self.assertEqual(calls["secret"], config.WEBHOOK_SECRET)


RunModesTestsPostgres = postgres_variant(RunModesTests)


class RenderGuardTests(unittest.TestCase):
    def test_refuses_sqlite_on_render(self):
        with patch.object(config, "ON_RENDER", True), patch.object(config, "DATABASE_URL", ""), \
                patch.object(main, "build_application") as build:
            with self.assertRaises(SystemExit) as ctx:
                main.main()
        self.assertIn("DATABASE_URL", str(ctx.exception))
        build.assert_not_called()


if __name__ == "__main__":
    unittest.main()
