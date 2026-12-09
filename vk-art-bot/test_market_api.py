import asyncio
import base64
import hashlib
import hmac
import tempfile
import time
import unittest
from pathlib import Path
from urllib.parse import urlencode
from uuid import uuid4

from aiohttp.test_utils import TestServer

from market_api import create_app


SECRET = "test-application-secret"
APP_ID = "54848001"


def launch_headers(user_id, **overrides):
    params = {
        "vk_app_id": APP_ID, "vk_user_id": str(user_id),
        "vk_ts": str(int(time.time())), "vk_access_token_settings": "",
    }
    params.update(overrides)
    digest = hmac.new(SECRET.encode(), urlencode(sorted(params.items())).encode(), hashlib.sha256).digest()
    params["sign"] = base64.urlsafe_b64encode(digest).decode().rstrip("=")
    return {"Authorization": "VK " + urlencode(params)}


def publication(title="Катана", request_id=None):
    return {
        "requestId": request_id or str(uuid4()), "seller": "Игрок",
        "sellerId": 999,  # The server must derive ownership from signed VK launch data.
        "lots": [{"title": title, "category": "weapon", "priceCores": "500", "priceRnd": ""}],
    }


class TestSharedMarket(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.database = str(Path(self.directory.name) / "market.sqlite3")
        self.server = TestServer(create_app(
            self.database, SECRET, APP_ID, allowed_origins={"https://miniapp.example"}, admin_ids={100}
        ))
        await self.server.start_server()
        self.addAsyncCleanup(self.server.close)
        self.seller = await self.new_client()
        self.buyer = await self.new_client()

    async def new_client(self):
        # Independent sessions sharing only the backend URL.
        from aiohttp import ClientSession
        client = ClientSession()
        self.addAsyncCleanup(client.close)
        return client

    def url(self, suffix=""):
        return self.server.make_url("/api/market" + suffix)

    async def test_two_clients_share_publication_and_owner_deletion(self):
        response = await self.seller.post(self.url(), headers=launch_headers(101), json=publication())
        self.assertEqual(response.status, 200)
        created = await response.json()
        listed = await (await self.buyer.get(self.url())).json()
        self.assertEqual(listed, created)
        item = listed["items"][0]
        self.assertEqual(item["sellerId"], 101)
        self.assertEqual(item["sellerContact"], "@id101")

        response = await self.buyer.delete(self.url(f"/{item['id']}"), headers=launch_headers(102))
        self.assertEqual(response.status, 403)
        response = await self.seller.delete(self.url(f"/{item['id']}"), headers=launch_headers(101))
        self.assertEqual(response.status, 200)
        listed = await (await self.buyer.get(self.url())).json()
        self.assertEqual(listed["items"], [])
        self.assertGreater(listed["revision"], created["revision"])

    async def test_restart_and_retried_publication_do_not_duplicate_or_resurrect_lots(self):
        payload = publication()
        await self.seller.post(self.url(), headers=launch_headers(101), json=payload)
        await self.server.close()
        self.server = TestServer(create_app(self.database, SECRET, APP_ID))
        await self.server.start_server()
        self.addAsyncCleanup(self.server.close)
        listed = await (await self.buyer.get(self.url())).json()
        self.assertEqual(len(listed["items"]), 1)
        response = await self.seller.post(self.url(), headers=launch_headers(101), json=payload)
        self.assertEqual(await response.json(), listed)
        await self.seller.delete(self.url(f"/{listed['items'][0]['id']}"), headers=launch_headers(101))
        response = await self.seller.post(self.url(), headers=launch_headers(101), json=payload)
        self.assertEqual((await response.json())["items"], [])

    async def test_concurrent_writers_keep_every_batch(self):
        responses = await asyncio.gather(*[
            self.seller.post(self.url(), headers=launch_headers(user), json=publication(f"Предмет {user}"))
            for user in range(101, 111)
        ])
        self.assertTrue(all(response.status == 200 for response in responses))
        snapshot = await (await self.buyer.get(self.url())).json()
        self.assertEqual(len(snapshot["items"]), 10)
        self.assertEqual(len({item["id"] for item in snapshot["items"]}), 10)
        self.assertEqual(snapshot["revision"], 10)

    async def test_auth_rejects_tampering_expired_wrong_app_and_guest(self):
        headers = launch_headers(101)
        tampered = {"Authorization": headers["Authorization"].replace("vk_user_id=101", "vk_user_id=102")}
        duplicate = {"Authorization": headers["Authorization"] + "&vk_user_id=101"}
        attempts = [
            {}, tampered, duplicate, launch_headers(0),
            launch_headers(101, vk_ts=str(int(time.time()) - 86401)),
            launch_headers(101, vk_ts=str(int(time.time()) + 120)),
            launch_headers(101, vk_app_id="another-app"),
        ]
        for attempt in attempts:
            with self.subTest(headers=attempt):
                response = await self.seller.post(self.url(), headers=attempt, json=publication())
                self.assertEqual(response.status, 401)
        snapshot = await (await self.buyer.get(self.url())).json()
        self.assertEqual(snapshot["items"], [])

    async def test_invalid_batch_is_atomic_and_request_id_cannot_change_payload(self):
        payload = publication()
        payload["lots"].append({"title": "", "category": "weapon"})
        response = await self.seller.post(self.url(), headers=launch_headers(101), json=payload)
        self.assertEqual(response.status, 400)
        self.assertEqual((await (await self.buyer.get(self.url())).json())["items"], [])
        payload["lots"].pop()
        await self.seller.post(self.url(), headers=launch_headers(101), json=payload)
        payload["lots"][0]["title"] = "Изменённый предмет"
        response = await self.seller.post(self.url(), headers=launch_headers(101), json=payload)
        self.assertEqual(response.status, 409)
        payload["lots"][0]["category"] = []
        payload["requestId"] = str(uuid4())
        response = await self.seller.post(self.url(), headers=launch_headers(101), json=payload)
        self.assertEqual(response.status, 400)

    async def test_clear_requires_server_admin_and_cors_allows_configured_frontend(self):
        await self.seller.post(self.url(), headers=launch_headers(101), json=publication())
        response = await self.buyer.delete(self.url(), headers=launch_headers(102))
        self.assertEqual(response.status, 403)
        response = await self.buyer.options(self.url(), headers={"Origin": "https://miniapp.example"})
        self.assertEqual(response.status, 204)
        self.assertEqual(response.headers["Access-Control-Allow-Origin"], "https://miniapp.example")
        public_origin = str(self.server.make_url("/")).replace("http://", "https://").rstrip("/")
        response = await self.buyer.get(self.url(), headers={"Origin": public_origin})
        self.assertEqual(response.status, 200)
        response = await self.buyer.get(self.url(), headers={"Origin": "https://unknown.example"})
        self.assertEqual(response.status, 403)
        response = await self.buyer.delete(self.url(), headers=launch_headers(100))
        self.assertEqual(response.status, 200)
        self.assertEqual((await response.json())["items"], [])


if __name__ == "__main__":
    unittest.main()
