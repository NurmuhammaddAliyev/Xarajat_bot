"""Webhook rejimi uchun veb-server (Render'da ishlaydi).

Ikki manzil bor:
  POST /telegram — Telegram yangilanishlari (maxfiy belgi bilan tekshiriladi)
  GET  /health   — "ok" qaytaradi. Render tekshiruvi va keep_awake() uchun.

Bepul Render bot 15 daqiqa tashqaridan so'rov kelmasa uxlaydi va uni Telegram xabari ham uyg'otolmaydi.
Shuning uchun bot har 5 daqiqada o'zining ochiq manzilidagi /health ga so'rov yuboradi (keep_awake).
"""

import asyncio
import hmac
import json
import logging
import signal

import httpx
import tornado.httpserver
import tornado.web
from telegram import Update
from telegram.ext import Application

log = logging.getLogger("xarajat_bot.web")

WEBHOOK_PATH = "/telegram"
HEALTH_PATH = "/health"
SECRET_HEADER = "X-Telegram-Bot-Api-Secret-Token"
KEEP_AWAKE_SECONDS = 5 * 60  # Render 15 daqiqada uxlatadi: bitta-ikkita so'rov o'tmay qolsa ham yetadi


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


async def keep_awake(base_url: str, every: float = KEEP_AWAKE_SECONDS) -> None:
    """Botning ochiq manziliga muntazam so'rov yuboradi, shunda bepul Render uni uxlatmaydi."""
    async with httpx.AsyncClient(timeout=30) as client:
        while True:
            await asyncio.sleep(every)
            try:
                response = await client.get(base_url + HEALTH_PATH)
                response.raise_for_status()
            except httpx.HTTPError as error:  # keyingi urinishda qayta so'raladi
                log.warning("Uyg'oq tutish so'rovi o'tmadi: %s", type(error).__name__)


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
            awake = asyncio.create_task(keep_awake(base_url))
            try:
                await stop.wait()
            finally:
                awake.cancel()
                server.stop()
                await app.stop()
    finally:
        if app.post_shutdown:
            await app.post_shutdown(app)
