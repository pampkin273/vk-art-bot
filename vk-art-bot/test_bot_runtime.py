import asyncio
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock

from bot_runtime import failure_details, run_bot


class TestBotRuntime(unittest.IsolatedAsyncioTestCase):
    def bot(self, polling):
        return SimpleNamespace(
            polling=SimpleNamespace(get_server=AsyncMock(), group_id=241412610),
            api=SimpleNamespace(http_client=SimpleNamespace(close=AsyncMock())),
            run_polling=polling,
        )

    async def test_polling_error_is_preserved_and_background_jobs_cancelled(self):
        started = asyncio.Event()
        stopped = asyncio.Event()

        async def worker():
            started.set()
            try:
                await asyncio.Event().wait()
            finally:
                stopped.set()

        error = ValueError("original polling error")

        async def polling():
            await started.wait()
            raise error

        bot = self.bot(polling)
        with self.assertRaises(ValueError) as caught:
            await run_bot(bot, workers=(worker,))
        self.assertIs(caught.exception, error)
        self.assertTrue(stopped.is_set())
        bot.api.http_client.close.assert_awaited_once()

    async def test_preflight_failure_sends_no_startup_messages(self):
        bot = self.bot(AsyncMock())
        bot.polling.get_server.side_effect = PermissionError("denied")
        startup, worker = AsyncMock(), AsyncMock()
        with self.assertRaises(PermissionError):
            await run_bot(bot, on_ready=(startup,), workers=(worker,))
        startup.assert_not_called()
        worker.assert_not_called()
        bot.run_polling.assert_not_called()
        bot.api.http_client.close.assert_awaited_once()

    async def test_completed_startup_worker_does_not_stop_polling(self):
        done = asyncio.Event()

        async def worker():
            done.set()

        async def polling():
            await done.wait()
            await asyncio.Event().wait()

        bot = self.bot(polling)
        task = asyncio.create_task(run_bot(bot, workers=(worker,)))
        await done.wait()
        await asyncio.sleep(0)
        self.assertFalse(task.done())
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task
        bot.api.http_client.close.assert_awaited_once()

    async def test_unexpected_polling_return_fails_instead_of_running_dead_bot(self):
        bot = self.bot(AsyncMock())
        with self.assertRaisesRegex(RuntimeError, "Long Poll stopped"):
            await run_bot(bot)
        bot.api.http_client.close.assert_awaited_once()

    def test_error_metadata_does_not_disclose_credentials(self):
        error = PermissionError("secret-token in URL")
        error.code = 15
        error.request_params = {"method": "groups.getLongPollServer", "access_token": "secret-token"}
        error.kwargs = {"error_subcode": 1133, "token": "secret-token"}
        self.assertEqual(failure_details(error),
                         "PermissionError, VK code=15, method=groups.getLongPollServer, subcode=1133")
        error.request_params["method"] = "https://example.test/secret-token"
        self.assertNotIn("secret-token", failure_details(error))


if __name__ == "__main__":
    unittest.main()
