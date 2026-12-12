import asyncio
import os
import time
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

with patch.dict(os.environ, {"VK_TOKEN": "test-token"}):
    import bot


ORDER_ID = "d0cafe120a3c47d086cd1111cafebabe"
ARTIST_ID = 42
CUSTOMER_ID = 43
CARD_ID = 17


class TestArtDelivery(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        temp_dir = TemporaryDirectory()
        self.addCleanup(temp_dir.cleanup)
        self.order_store = Path(temp_dir.name) / "orders.json"
        self.orders = {
            ORDER_ID: {
                "status": "in_progress",
                "artist_id": ARTIST_ID,
                "customer_id": CUSTOMER_ID,
                "artist_message": f"Номер заказа: {ORDER_ID[:8]}",
                "artist_message_cmid": CARD_ID,
                "result_sent": False,
            }
        }
        self.messages = SimpleNamespace(
            send=AsyncMock(),
            edit=AsyncMock(),
            send_message_event_answer=AsyncMock(),
        )
        vk_bot = SimpleNamespace(api=SimpleNamespace(messages=self.messages))
        fields = {
            "ORDER_STORE": str(self.order_store),
            "order_records": self.orders,
            "result_deliveries_in_progress": set(),
            "bot": vk_bot,
            "get_user_name": AsyncMock(return_value=("Иван", "Художник")),
        }
        patcher = patch.multiple(bot, **fields)
        patcher.start()
        self.addCleanup(patcher.stop)

    def photo_reply(self, card_text=None):
        if card_text is None:
            card_text = self.orders[ORDER_ID]["artist_message"]
        return SimpleNamespace(
            peer_id=bot.ARTIST_CHAT_ID,
            from_id=ARTIST_ID,
            reply_message=SimpleNamespace(text=card_text),
            fwd_messages=[],
            text="",
            attachments=[],
            get_photo_attachments=lambda: [SimpleNamespace(owner_id=ARTIST_ID, id=456)],
            get_doc_attachments=lambda: [],
            answer=AsyncMock(),
        )

    async def test_complete_button_then_photo_reply_delivers_once(self):
        event = SimpleNamespace(
            group_id=100,
            object=SimpleNamespace(
                payload={"action": "complete_order", "order_id": ORDER_ID},
                peer_id=bot.ARTIST_CHAT_ID,
                user_id=ARTIST_ID,
                event_id="event",
                conversation_message_id=CARD_ID,
            ),
        )
        await bot.handle_message_event(event)
        saved_order = bot.load_order_records()[ORDER_ID]
        self.assertEqual(saved_order["status"], "completed")
        self.assertFalse(saved_order["result_sent"])
        self.messages.send.reset_mock()

        reply = self.photo_reply(self.messages.edit.await_args.kwargs["message"])
        await bot.forward_artist_result(reply)
        await bot.forward_artist_result(reply)

        self.messages.send.assert_awaited_once()
        self.assertEqual(self.messages.send.await_args.kwargs["peer_id"], CUSTOMER_ID)
        self.assertEqual(self.messages.send.await_args.kwargs["attachment"], "photo42_456")
        self.assertIn("уже отправлен", reply.answer.await_args.args[0])
        saved_order = bot.load_order_records()[ORDER_ID]
        self.assertEqual(saved_order["status"], "completed")
        self.assertTrue(saved_order["result_sent"])

    async def test_sticker_with_order_card_does_not_trigger_delivery_or_reply(self):
        order = self.orders[ORDER_ID]
        order["status"] = "completed"
        card = {
            "id": 100, "conversation_message_id": CARD_ID, "date": int(time.time()),
            "from_id": -100, "peer_id": bot.ARTIST_CHAT_ID, "text": order["artist_message"],
            "fwd_messages": [], "attachments": [],
        }
        for forwarded in (False, True):
            for sent in (False, True):
                with self.subTest(forwarded=forwarded, result_sent=sent):
                    order["result_sent"] = sent
                    raw = {
                        "id": 101, "conversation_message_id": CARD_ID + 1, "date": card["date"],
                        "from_id": ARTIST_ID, "peer_id": bot.ARTIST_CHAT_ID, "text": "",
                        "version": 10000000, "out": 0,
                        "attachments": [{"type": "sticker", "sticker": {
                            "inner_type": "base_sticker_new", "sticker_id": 1,
                        }}],
                        "fwd_messages": [card] if forwarded else [],
                    }
                    if not forwarded:
                        raw["reply_message"] = card
                    event = {"type": "message_new", "group_id": 100, "object": {"message": raw}}
                    message = await bot.ProfileMessageView.get_message(event, SimpleNamespace(), False)
                    with patch.object(bot.Message, "answer", new_callable=AsyncMock) as answer:
                        await bot.order_handler(message)
                    answer.assert_not_awaited()
                    self.messages.send.assert_not_awaited()
                    self.messages.edit.assert_not_awaited()
                    self.assertFalse(self.order_store.exists())
                    self.assertEqual(order["result_sent"], sent)

    async def test_legacy_completed_order_retries_with_same_random_id_after_reload(self):
        order = self.orders[ORDER_ID]
        order["status"] = "completed"
        del order["result_sent"]
        reply = self.photo_reply()
        self.messages.send.side_effect = TimeoutError("VK response lost")
        await bot.forward_artist_result(reply)

        persisted_id = self.messages.send.await_args.kwargs["random_id"]
        reloaded_orders = bot.load_order_records()
        self.assertEqual(reloaded_orders[ORDER_ID]["result_random_id"], persisted_id)
        self.assertFalse(reloaded_orders[ORDER_ID].get("result_sent", False))

        self.messages.send.side_effect = None
        with patch.object(bot, "order_records", reloaded_orders):
            await bot.forward_artist_result(reply)

        self.assertEqual(self.messages.send.await_count, 2)
        self.assertEqual(self.messages.send.await_args.kwargs["random_id"], persisted_id)
        self.assertTrue(bot.load_order_records()[ORDER_ID]["result_sent"])

    async def test_overlapping_photo_replies_only_send_once(self):
        send_started = asyncio.Event()
        allow_send_to_finish = asyncio.Event()

        async def send(**kwargs):
            send_started.set()
            await allow_send_to_finish.wait()

        self.messages.send.side_effect = send
        first_reply = asyncio.create_task(bot.forward_artist_result(self.photo_reply()))
        try:
            await asyncio.wait_for(send_started.wait(), timeout=1)
            await asyncio.wait_for(bot.forward_artist_result(self.photo_reply()), timeout=1)
        finally:
            allow_send_to_finish.set()
            await first_reply

        self.messages.send.assert_awaited_once()
        self.assertTrue(bot.load_order_records()[ORDER_ID]["result_sent"])

    async def test_retry_after_timeout_preserves_original_photo_and_text(self):
        reply = self.photo_reply()
        reply.text = "Готовый арт"
        self.messages.send.side_effect = TimeoutError("VK response lost")
        await bot.forward_artist_result(reply)
        original_request = self.messages.send.await_args.kwargs.copy()

        changed_reply = self.photo_reply()
        changed_reply.text = "Другое сообщение"
        changed_reply.get_photo_attachments = lambda: [SimpleNamespace(owner_id=ARTIST_ID, id=999)]
        self.messages.send.side_effect = None
        with patch.object(bot, "order_records", bot.load_order_records()):
            await bot.forward_artist_result(changed_reply)

        self.assertEqual(self.messages.send.await_args.kwargs, original_request)
        self.assertTrue(bot.load_order_records()[ORDER_ID]["result_sent"])

    async def test_wrong_artist_cannot_send_completed_order(self):
        self.orders[ORDER_ID]["status"] = "completed"
        reply = self.photo_reply()
        reply.from_id = ARTIST_ID + 1
        await bot.forward_artist_result(reply)
        self.messages.send.assert_not_awaited()
        self.assertFalse(self.orders[ORDER_ID]["result_sent"])

    async def test_unrecorded_delivery_is_safe_to_retry(self):
        reply = self.photo_reply()
        with patch.object(bot, "save_order_records", return_value=False):
            await bot.forward_artist_result(reply)

        self.messages.send.assert_not_awaited()
        self.assertNotIn("result_random_id", self.orders[ORDER_ID])

        await bot.forward_artist_result(reply)
        self.messages.send.assert_awaited_once()
        self.assertTrue(bot.load_order_records()[ORDER_ID]["result_sent"])


if __name__ == "__main__":
    unittest.main()
