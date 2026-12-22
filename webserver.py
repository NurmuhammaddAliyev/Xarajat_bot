"""Webhook rejimi uchun veb-server (Render'da ishlaydi).

Ikki manzil bor:
  POST /telegram — Telegram yangilanishlari (maxfiy belgi bilan tekshiriladi)
  GET  /health   — "ok" qaytaradi. Render tekshiruvi va cron-job.org dagi kechki uyg'otish uchun:
                   bepul Render bot 15 daqiqa jim tursa uxlaydi, 20:55 dagi so'rov uni uyg'otadi
                   va 21:00 dagi eslatma yuboriladi.
"""

import asyncio
import hmac
import json
import logging
import signal

import tornado.httpserver
import tornado.web
from telegram import Update
from telegram.ext import Application

log = logging.getLogger("xarajat_bot.web")

WEBHOOK_PATH = "/telegram"
HEALTH_PATH = "/health"
SECRET_HEADER = "X-Telegram-Bot-Api-Secret-Token"


class HealthHandler(tornado.web.RequestHandler):
    def get(self) -> None:
        self.set_header("Content-Type", "text/plain; charset=utf-8")
        self.set_header("Cache-Control", "no-store")
        self.write("ok")

    def head(self) -> None:
        self.set_header("Content-Type", "text/plain; charset=utf-8")


class TelegramHandler(tornado.web.RequestHandler):
    def initialize(self, bot_app: Application, secret: str) -> None:
        self.bot_app = bot_app
        self.secret = secret

    async def post(self) -> None:
        token = self.request.headers.get(SECRET_HEADER, "")
        if not hmac.compare_digest(token.encode(), self.secret.encode()):
            self.set_status(403)
            return
        try:
            update = Update.de_json(json.loads(self.request.body), self.bot_app.bot)
        except Exception:  # buzilgan so'rov
            log.warning("Webhook: noto'g'ri so'rov tanasi")
            self.set_status(400)
            return
        await self.bot_app.update_queue.put(update)


def make_web_app(bot_app: Application, secret: str) -> tornado.web.Application:
    return tornado.web.Application(
        [
            (HEALTH_PATH, HealthHandler),
            (WEBHOOK_PATH, TelegramHandler, {"bot_app": bot_app, "secret": secret}),
        ]
    )


async def serve_webhook(
    app: Application,
    *,
    listen: str,
    port: int,
    base_url: str,
    secret: str,
    allowed_updates: list[str],
    stop: asyncio.Event | None = None,
) -> None:
    """Botni webhook rejimida ishlatadi; SIGTERM/SIGINT (yoki stop) kelguncha kutadi."""
    stop = stop or asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, stop.set)  # Render to'xtatishda SIGTERM yuboradi
        except (NotImplementedError, RuntimeError):  # Windows'da yo'q — Ctrl+C baribir ishlaydi
            pass

    server = tornado.httpserver.HTTPServer(make_web_app(app, secret))
    try:
        async with app:  # initialize() ... shutdown()
            if app.post_init:
                await app.post_init(app)
            await app.start()
            server.listen(port, address=listen)
            # Webhook to'xtashda o'chirilmaydi: Telegram xabarlari uxlab yotgan botni uyg'otadi.
            await app.bot.set_webhook(
                url=base_url + WEBHOOK_PATH, secret_token=secret, allowed_updates=allowed_updates
            )
            log.info("Webhook tayyor: %s%s (port %s)", base_url, WEBHOOK_PATH, port)
            try:
                await stop.wait()
            finally:
                server.stop()
                await app.stop()
    finally:
        if app.post_shutdown:
            await app.post_shutdown(app)
