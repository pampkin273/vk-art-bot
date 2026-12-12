import asyncio
import json
import os
import sqlite3
import time
import unittest
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from uuid import uuid4

from aiohttp.test_utils import TestClient, TestServer

from art_orders import due_art_orders
from market_api import create_app
from test_market_api import APP_ID, SECRET, launch_headers

with patch.dict(os.environ, {"VK_TOKEN": "test-token"}):
    import bot


CUSTOMER = 42
ARTIST = 77


def form(**extra):
    return {
        "requestId": str(uuid4()), "race": "Орк/Гоблин", "gender": "Мужской", "style": "Аниме",
        "mood": "Мрачное/Дарк", "description": "Тестовый персонаж стоит среди снежных гор в серебряных доспехах.",
        **extra,
    }


class TestDirectArtOrders(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.data = Path(directory.name)
        self.database = self.data / "market.sqlite3"
        self.orders_path = self.data / "orders.json"
        self.profiles = {str(CUSTOMER): {"guild": "Нейтралы"}}
        self.profiles_path = self.data / "customer_profiles.json"
        self.save_profiles()
        self.orders = {}
        self.messages = SimpleNamespace(send=AsyncMock(), edit=AsyncMock(), send_message_event_answer=AsyncMock())
        mock_bot = SimpleNamespace(api=SimpleNamespace(messages=self.messages))
        patcher = patch.multiple(
            bot, bot=mock_bot, order_records=self.orders, ORDER_STORE=str(self.orders_path),
            customer_profiles=self.profiles, result_deliveries_in_progress=set(),
            get_user_name=AsyncMock(return_value=("Тест", "Пользователь")),
        )
        patcher.start()
        self.addCleanup(patcher.stop)
        self.client = TestClient(TestServer(create_app(self.database, SECRET, APP_ID, orders_dir=self.data)))
        await self.client.start_server()
        self.addAsyncCleanup(self.client.close)

    def save_profiles(self):
        self.profiles_path.write_text(json.dumps(self.profiles, ensure_ascii=False), encoding="utf-8")

    async def list_orders(self, user_id=CUSTOMER):
        response = await self.client.get("/api/orders", headers=launch_headers(user_id))
        self.assertEqual(response.status, 200)
        return await response.json()

    async def submit(self, order, user_id=CUSTOMER):
        return await self.client.post("/api/orders", json=order, headers=launch_headers(user_id))

    def event(self, order_id, action):
        return SimpleNamespace(
            group_id=123,
            object=SimpleNamespace(payload={"action": action, "order_id": order_id},
                                   peer_id=bot.ARTIST_CHAT_ID, user_id=ARTIST, event_id="test",
                                   conversation_message_id=19),
        )

    async def test_signed_form_uses_same_order_in_app_and_bot_until_art_is_delivered(self):
        payload = form(customer_id=999, price=0, payment_type="free",
                       referenceLinks=["https://vk.com/photo-1_7"])
        responses = await asyncio.gather(self.submit(payload), self.submit(payload))
        self.assertEqual([response.status for response in responses], [202, 202])
        [first, second] = [await response.json() for response in responses]
        self.assertEqual(first, second)
        order_id = first["orderId"]
        self.assertEqual((await self.list_orders())["items"][0]["status"], "queued")
        self.assertEqual((await self.list_orders(999))["items"], [])
        self.assertEqual((await self.submit({**payload, "style": "Реализм"})).status, 409)

        [job] = due_art_orders(self.database)
        await bot.dispatch_art_order(self.database, job)
        self.assertEqual((await self.list_orders())["items"][0]["status"], "waiting")
        self.assertIn(order_id[:8], bot.customer_orders_text(CUSTOMER))
        self.assertIn("https://vk.ru/photo-1_7", self.messages.send.await_args.kwargs["message"])
        self.assertEqual(self.orders[order_id]["customer_id"], CUSTOMER)
        self.assertEqual(self.orders[order_id]["price"], 500)

        await bot.handle_message_event(self.event(order_id, "accept_order"))
        self.assertEqual((await self.list_orders())["items"][0]["status"], "in_progress")
        await bot.handle_message_event(self.event(order_id, "complete_order"))
        self.assertEqual((await self.list_orders())["items"][0]["status"], "awaiting_result")
        self.assertIn("Ожидает фото", bot.customer_orders_text(CUSTOMER))

        message = SimpleNamespace(
            peer_id=bot.ARTIST_CHAT_ID, from_id=ARTIST, text="", fwd_messages=[], attachments=[],
            reply_message=SimpleNamespace(text=self.orders[order_id]["artist_message"]),
            get_photo_attachments=lambda: [SimpleNamespace(owner_id=ARTIST, id=100)],
            get_doc_attachments=lambda: [], answer=AsyncMock(),
        )
        await bot.forward_artist_result(message)
        self.assertEqual(self.messages.send.await_args.kwargs["peer_id"], CUSTOMER)
        self.assertEqual(self.messages.send.await_args.kwargs["attachment"], "photo77_100")
        self.assertEqual((await self.list_orders())["items"][0]["status"], "delivered")

    async def test_retries_after_restart_keep_vk_card_and_deduplication_key(self):
        response = await self.submit(form())
        order_id = (await response.json())["orderId"]
        self.messages.send.side_effect = TimeoutError("test")
        [job] = due_art_orders(self.database)
        await bot.dispatch_art_order(self.database, job)
        first_request = self.messages.send.await_args.kwargs.copy()
        self.assertEqual((await self.list_orders())["items"][0]["status"], "queued")
        with closing(sqlite3.connect(self.database)) as db, db:
            db.execute("UPDATE art_submissions SET next_attempt = 0")
        self.messages.send.side_effect = None
        with patch.object(bot, "order_records", bot.load_order_records()):
            [job] = due_art_orders(self.database)
            await bot.dispatch_art_order(self.database, job)
        self.assertEqual(self.messages.send.await_args.kwargs, first_request)
        self.assertEqual(bot.load_order_records()[order_id]["status"], "waiting")
        self.assertEqual((await self.list_orders())["items"][0]["status"], "waiting")

    async def test_missing_profile_invalid_form_and_blocked_guild_do_not_enqueue(self):
        self.assertEqual((await self.client.post("/api/orders", json=form())).status, 401)
        self.assertEqual((await self.submit(form(), 1234)).status, 403)
        self.assertEqual((await self.submit(form(description="короткий текст"))).status, 400)
        self.assertEqual((await self.submit(form(referenceLinks=["https://example.test/photo1_2"]))).status, 400)
        self.profiles[str(CUSTOMER)] = {"guild": "Carpe Diem"}
        self.save_profiles()
        self.assertEqual((await self.submit(form())).status, 403)
        self.assertEqual(due_art_orders(self.database), [])
        self.messages.send.assert_not_awaited()

    async def test_acceptance_during_vk_response_does_not_restore_waiting_status(self):
        response = await self.submit(form())
        order_id = (await response.json())["orderId"]

        async def send(**params):
            if params["peer_id"] == bot.ARTIST_CHAT_ID:
                await bot.handle_message_event(self.event(order_id, "accept_order"))

        self.messages.send.side_effect = send
        [job] = due_art_orders(self.database)
        await bot.dispatch_art_order(self.database, job)
        self.assertEqual(self.orders[order_id]["artist_id"], ARTIST)
        self.assertEqual(bot.load_order_records()[order_id]["status"], "in_progress")
        self.assertEqual((await self.list_orders())["items"][0]["status"], "in_progress")

    async def test_old_orders_are_listed_and_vk_keyboard_opens_app(self):
        self.orders_path.write_text(json.dumps({
            "acbd1234aa": {"customer_id": CUSTOMER, "status": "completed", "result_sent": False},
            "acbd1234bb": {"customer_id": 88, "status": "waiting", "created_at": int(time.time())},
        }), encoding="utf-8")
        [legacy] = (await self.list_orders())["items"]
        self.assertEqual(legacy["orderId"], "acbd1234aa")
        self.assertEqual(legacy["status"], "awaiting_result")
        buttons = json.loads(bot.main_keyboard())["buttons"]
        [open_app, my_orders] = [row[0]["action"] for row in buttons]
        self.assertEqual(open_app["type"], "open_link")
        self.assertEqual(open_app["link"], bot.MINI_APP_URL)
        self.assertIn("Мои заказы", my_orders["label"])
