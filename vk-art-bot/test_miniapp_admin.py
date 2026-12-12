import asyncio
import json
import sqlite3
import tempfile
import time
import unittest
from contextlib import closing
from pathlib import Path
from uuid import uuid4

from aiohttp.test_utils import TestClient, TestServer

from market_api import create_app
from test_market_api import APP_ID, SECRET, launch_headers, publication


OWNER, ADMIN, PLAYER = 10, 20, 30


class TestServerAdmin(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.data = Path(directory.name)
        self.database = self.data / "market.sqlite3"
        self.legacy = self.data / "clan_settings.json"

    async def new_client(self):
        app = create_app(self.database, SECRET, APP_ID, admin_ids={ADMIN}, owner_id=OWNER,
                         legacy_clan_settings=self.legacy)
        client = TestClient(TestServer(app))
        await client.start_server()
        self.addAsyncCleanup(client.close)
        return client

    async def write(self, client, operation, user, **data):
        return await client.post("/api/admin/" + operation, headers=launch_headers(user), json=data)

    async def storefronts(self, client):
        response = await client.get("/api/storefronts")
        self.assertEqual(response.status, 200)
        return await response.json()

    async def test_roles_checked_on_every_request_including_existing_market_deletes(self):
        client = await self.new_client()
        self.assertEqual((await client.get("/api/admin")).status, 401)
        self.assertEqual((await client.get("/api/admin", headers=launch_headers(PLAYER))).status, 403)
        forged = launch_headers(PLAYER)
        forged["Authorization"] = forged["Authorization"].replace("vk_user_id=30", "vk_user_id=10")
        self.assertEqual((await client.get("/api/admin", headers=forged)).status, 401)
        self.assertEqual((await self.write(client, "roles", ADMIN, userId=PLAYER, enabled=True)).status, 403)
        self.assertEqual((await self.write(client, "roles", OWNER, userId=OWNER, enabled=False)).status, 403)
        self.assertEqual((await self.write(client, "roles", OWNER, userId=PLAYER, enabled=True)).status, 200)
        signed_player = launch_headers(PLAYER)
        viewer = await client.get("/api/viewer", headers=signed_player)
        self.assertEqual(await viewer.json(), {"role": "admin", "userId": PLAYER})
        self.assertEqual((await client.post("/api/market", headers=launch_headers(51), json=publication())).status, 200)
        self.assertEqual((await self.write(client, "roles", OWNER, userId=PLAYER, enabled=False)).status, 200)
        self.assertEqual((await client.delete("/api/market", headers=signed_player)).status, 403)
        self.assertEqual((await client.post("/api/admin/storefronts", headers=signed_player, json={
            "action": "grant", "userId": 51, "requestId": str(uuid4()), "role": "owner",
        })).status, 403)

    async def test_grant_replay_and_revoke_shared_across_clients_and_restart(self):
        first = await self.new_client()
        second = await self.new_client()
        self.assertEqual((await self.write(first, "tariff", ADMIN, coresPrice=30000, rndPrice=1000, rentDays=7)).status, 403)
        self.assertEqual((await self.write(first, "tariff", OWNER, coresPrice=30000, rndPrice=1000, rentDays=7)).status, 200)
        request_id = str(uuid4())
        start = int(time.time())
        results = await asyncio.gather(*(self.write(
            first, "storefronts", ADMIN, userId=PLAYER, action="grant", requestId=request_id, rentDays=365,
        ) for _ in range(2)))
        self.assertEqual([res.status for res in results], [200, 200])
        state = await self.storefronts(second)
        [owner, active] = state["subscriptions"]
        self.assertEqual(owner, {"userId": OWNER, "expiresAt": None})
        self.assertEqual(set(active), {"userId", "expiresAt"})
        self.assertEqual(active["userId"], PLAYER)
        self.assertLessEqual(start + 7 * 86400, active["expiresAt"] / 1000)
        self.assertLessEqual(active["expiresAt"] / 1000, int(time.time()) + 7 * 86400)
        self.assertEqual((await self.write(first, "storefronts", ADMIN, userId=51, action="grant", requestId=request_id)).status, 409)
        self.assertEqual((await self.write(first, "storefronts", ADMIN, userId=PLAYER,
                                           action="revoke", requestId=str(uuid4()))).status, 200)
        restarted = await self.new_client()
        self.assertEqual((await self.write(restarted, "storefronts", ADMIN, userId=PLAYER,
                                           action="grant", requestId=request_id)).status, 200)
        self.assertEqual((await self.storefronts(second))["subscriptions"], [owner])
        with closing(sqlite3.connect(self.database)) as db:
            actions = db.execute("SELECT actor_id, target_id, action FROM storefront_actions ORDER BY rowid").fetchall()
        self.assertEqual(actions, [(ADMIN, PLAYER, "grant"), (ADMIN, PLAYER, "revoke")])

    async def test_failed_audit_rolls_back_grant_and_allows_retry(self):
        client = await self.new_client()
        with closing(sqlite3.connect(self.database)) as db:
            db.execute("""CREATE TRIGGER fail_log BEFORE INSERT ON storefront_actions
                          BEGIN SELECT RAISE(ABORT, 'test persistence failure'); END""")
        grant = {"userId": PLAYER, "action": "grant", "requestId": str(uuid4())}
        with self.assertLogs(level="ERROR"):
            self.assertEqual((await self.write(client, "storefronts", ADMIN, **grant)).status, 503)
        self.assertEqual(len((await self.storefronts(client))["subscriptions"]), 1)
        with closing(sqlite3.connect(self.database)) as db:
            db.execute("DROP TRIGGER fail_log")
        self.assertEqual((await self.write(client, "storefronts", ADMIN, **grant)).status, 200)
        self.assertEqual(len((await self.storefronts(client))["subscriptions"]), 2)

    async def test_lost_revoke_confirmation_cannot_remove_a_new_grant(self):
        client = await self.new_client()
        grant = {"userId": PLAYER, "action": "grant", "requestId": str(uuid4())}
        revoke = {"userId": PLAYER, "action": "revoke", "requestId": str(uuid4())}
        self.assertEqual((await self.write(client, "storefronts", ADMIN, **grant)).status, 200)
        self.assertEqual((await self.write(client, "storefronts", ADMIN, **revoke)).status, 200)
        regrant = {**grant, "requestId": str(uuid4())}
        self.assertEqual((await self.write(client, "storefronts", ADMIN, **regrant)).status, 200)
        expected = await self.storefronts(client)
        self.assertEqual((await self.write(client, "storefronts", ADMIN, **revoke)).status, 200)
        self.assertEqual(await self.storefronts(client), expected)

    async def test_invalid_identity_and_inputs_do_not_change_storefront_state(self):
        client = await self.new_client()
        baseline = await self.storefronts(client)
        for invalid_id in (0, -1, 2**64):
            with self.subTest(user_id=invalid_id):
                viewer = await client.get("/api/viewer", headers=launch_headers(invalid_id))
                self.assertEqual(viewer.status, 401)
        for invalid_id in (True, "30", 0, 2**53):
            with self.subTest(target=invalid_id):
                response = await self.write(client, "storefronts", ADMIN, userId=invalid_id,
                                            action="grant", requestId=str(uuid4()))
                self.assertEqual(response.status, 400)
        for days in (0, 366, True):
            with self.subTest(rent_days=days):
                response = await self.write(client, "tariff", OWNER, coresPrice=30000, rndPrice=1000, rentDays=days)
                self.assertEqual(response.status, 400)
        self.assertEqual(await self.storefronts(client), baseline)

    async def test_migration_seeds_confirmed_subscriptions_once_and_does_not_restore_revoked_roles(self):
        expiry = int(time.time()) + 86400
        self.legacy.write_text(json.dumps({
            "store_subscriptions": {
                str(PLAYER): {"expires_at": expiry, "amount": 27000, "currency": "cores"},
                "42": {"expires_at": 1}
            },
            "rent_days": 14
        }), encoding="utf-8")
        client = await self.new_client()
        state = await self.storefronts(client)
        self.assertIn({"userId": PLAYER, "expiresAt": expiry * 1000}, state["subscriptions"])
        self.assertNotIn(42, [sub["userId"] for sub in state["subscriptions"]])
        self.assertEqual(state["tariff"]["rentDays"], 14)
        self.assertEqual((await self.write(client, "storefronts", ADMIN, userId=PLAYER,
                                           action="revoke", requestId=str(uuid4()))).status, 200)
        self.assertEqual((await self.write(client, "roles", OWNER, userId=ADMIN, enabled=False)).status, 200)
        after = await self.new_client()
        self.assertEqual(len((await self.storefronts(after))["subscriptions"]), 1)
        self.assertEqual((await after.get("/api/admin", headers=launch_headers(ADMIN))).status, 403)

    async def test_oracle_moderation_is_public_only_after_authorized_approval(self):
        client = await self.new_client()
        props = {"author": "Игрок", "text": "Новое знамение для всех"}
        self.assertEqual((await client.post("/api/oracle", headers=launch_headers(PLAYER), json=props)).status, 201)
        admin_panel = await (await client.get("/api/admin", headers=launch_headers(ADMIN))).json()
        [proposal] = admin_panel["proposals"]
        self.assertEqual((await self.write(client, "oracle", PLAYER, action="accepted", proposalId=proposal["id"])).status, 403)
        self.assertEqual(await (await client.get("/api/oracle")).json(), {"phrases": []})
        self.assertEqual((await self.write(client, "oracle", ADMIN, action="accepted", proposalId=proposal["id"])).status, 200)
        restarted = await self.new_client()
        self.assertEqual(await (await restarted.get("/api/oracle")).json(), {"phrases": [props["text"]]})
