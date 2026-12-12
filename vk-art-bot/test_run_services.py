import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

import run_services


class TestHostedServices(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.data = Path(self.directory.name)
        environment = {
            "DATA_DIR": str(self.data), "VK_APP_ID": "54848001",
            "VK_TOKEN": "", "VK_APP_SECRET": "", "MARKET_DB": str(self.data / "market.sqlite3"),
        }
        self.environment = patch.dict(os.environ, environment)
        self.environment.start()
        self.addCleanup(self.environment.stop)

    async def client(self):
        app, enabled, missing = run_services.configured_app()
        client = TestClient(TestServer(app))
        await client.start_server()
        self.addAsyncCleanup(client.close)
        return client, enabled, missing

    async def test_first_start_serves_miniapp_and_reports_missing_secrets(self):
        client, bot_enabled, missing = await self.client()
        self.assertFalse(bot_enabled)
        self.assertEqual(missing, ["VK_TOKEN", "VK_APP_SECRET"])
        self.assertEqual((await (await client.get("/health")).json())["status"], "setup")
        self.assertEqual((await (await client.get("/api/market")).json())["items"], [])
        self.assertEqual((await client.post("/api/market", json={})).status, 503)
        self.assertEqual((await client.get("/api/orders")).status, 401)
        self.assertEqual((await client.post("/api/orders", json={})).status, 503)
        page = await (await client.get("/")).text()
        self.assertIn('src="market-client.js"', page)
        self.assertEqual((await client.get("/market-client.js")).status, 200)
        self.assertEqual((await client.post("/api/admin/storefronts", json={})).status, 503)
        old_admin_config = await client.get("/admin_config.json")
        self.assertEqual(await old_admin_config.json(), {})
        storefronts = await (await client.get("/store_subscriptions.json")).json()
        self.assertEqual(len(storefronts), 1)
        self.assertIsNone(storefronts[0]["expiresAt"])

    async def test_bot_state_and_subscriptions_survive_a_fresh_process(self):
        script = """
import json
import bot
bot.order_records["persistent-test"] = {"status": "waiting"}
assert bot.save_order_records()
bot.clan_settings["store_subscriptions"] = {
    "42": {"user_id": 42, "nickname": "Test", "expires_at": 4000000000}
}
bot.save_clan_settings()
"""
        environment = dict(os.environ, VK_TOKEN="local-test-token")
        root = Path(run_services.__file__).parent
        subprocess.run([sys.executable, "-c", script], cwd=root, env=environment, check=True)
        subprocess.run(
            [sys.executable, "-c", 'import bot; assert "persistent-test" in bot.order_records'],
            cwd=root, env=environment, check=True,
        )
        self.assertTrue((self.data / "orders.json").exists())
        client, _, _ = await self.client()
        snapshot = await (await client.get("/store_subscriptions.json")).json()
        self.assertIn({"userId": 42, "expiresAt": 4000000000000}, snapshot)
        (self.data / "store_subscriptions.json").write_text("[]", encoding="utf-8")
        restarted, _, _ = await self.client()
        self.assertEqual(await (await restarted.get("/store_subscriptions.json")).json(), snapshot)

    async def test_bot_failure_stops_the_combined_service(self):
        root = self.data / "code"
        root.mkdir()
        (root / "bot.py").write_text("raise SystemExit(7)", encoding="utf-8")
        app = web.Application()
        with patch.object(run_services, "ROOT", root), patch.object(
            run_services, "configured_app", return_value=(app, True, [])
        ), patch.dict(os.environ, {"MARKET_HOST": "127.0.0.1", "MARKET_PORT": "0"}):
            with self.assertRaisesRegex(RuntimeError, "7"):
                await run_services.run()

    async def test_relative_data_dir_is_shared_with_child_in_another_directory(self):
        launcher = self.data / "launcher"
        child = self.data / "child"
        launcher.mkdir()
        child.mkdir()
        previous = Path.cwd()
        root = Path(run_services.__file__).parent.resolve()
        try:
            os.chdir(launcher)
            with patch.dict(os.environ, {"DATA_DIR": "state", "MARKET_DB": ""}):
                # Unset the database override so it follows the configured data directory.
                del os.environ["MARKET_DB"]
                client, _, _ = await self.client()
                script = """
import sys
sys.path.insert(0, sys.argv[1])
import bot
bot.order_records["relative"] = {"status": "waiting"}
assert bot.save_order_records()
"""
                subprocess.run(
                    [sys.executable, "-c", script, str(root)], cwd=child,
                    env=dict(os.environ, VK_TOKEN="local-test-token"), check=True,
                )
                self.assertTrue((launcher / "state" / "market.sqlite3").exists())
                orders = json.loads((launcher / "state" / "orders.json").read_text(encoding="utf-8"))
                self.assertEqual(orders["relative"]["status"], "waiting")
                self.assertFalse((child / "state").exists())
        finally:
            os.chdir(previous)


if __name__ == "__main__":
    unittest.main()
