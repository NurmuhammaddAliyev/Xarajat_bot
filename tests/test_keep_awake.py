"""Bot o'zini uyg'oq tutishi: /health ga muntazam so'rov, xatodan keyin ham davom etadi."""

import helpers  # noqa: F401  (test sozlamalari)

import asyncio
import unittest
from unittest.mock import patch

import httpx

import webserver


class KeepAwakeTests(unittest.TestCase):
    def run_with(self, replies):
        seen = []

        def handler(request):
            seen.append(str(request.url))
            reply = replies[min(len(seen), len(replies)) - 1]
            if isinstance(reply, Exception):
                raise reply
            return httpx.Response(reply, text="ok")

        real = httpx.AsyncClient

        async def go():
            with patch.object(
                webserver.httpx, "AsyncClient", lambda **kw: real(transport=httpx.MockTransport(handler), **kw)
            ):
                task = asyncio.create_task(webserver.keep_awake("https://xarajat.example.com", every=0.01))
                await asyncio.sleep(0.2)
                self.assertFalse(task.done(), "uyg'oq tutish to'xtab qoldi")
                task.cancel()
                with self.assertRaises(asyncio.CancelledError):
                    await task

        asyncio.run(go())
        return seen

    def test_pings_public_health_address(self):
        seen = self.run_with([200])
        self.assertGreaterEqual(len(seen), 3)
        self.assertEqual(set(seen), {"https://xarajat.example.com/health"})

    def test_continues_after_errors(self):
        with self.assertLogs("xarajat_bot.web", "WARNING"):
            seen = self.run_with([httpx.ConnectError("tarmoq yo'q"), 503, 200])
        self.assertGreaterEqual(len(seen), 3)

    def test_interval_is_shorter_than_render_sleep(self):
        self.assertLessEqual(webserver.KEEP_AWAKE_SECONDS, 7 * 60)


if __name__ == "__main__":
    unittest.main()
