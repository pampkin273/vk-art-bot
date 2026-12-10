"""Command and order scenarios with isolated storage and a fake VK API."""

import os
import time
import unittest
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

with patch.dict(os.environ, {"VK_TOKEN": "test-token"}):
    import bot

from chat_guard import CommandLimiter
from test_tor_profiles import status


class TestIntegratedCommands(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.data = Path(temp.name)
        self.settings = {"clan_chat_id": 2000000004, "required_ore": "железо", "officers": [900]}
        self.members, self.profiles, self.wishes, self.orders = {}, {}, {}, {}
        self.messages = SimpleNamespace(send=AsyncMock(return_value=17), edit=AsyncMock(), send_message_event_answer=AsyncMock())
        self.users = SimpleNamespace(get=AsyncMock(return_value=[SimpleNamespace(id=900, first_name="Офицер", online=1)]))
        self.messages.get_conversation_members = AsyncMock(return_value=SimpleNamespace(
            count=1, items=[SimpleNamespace(member_id=42)],
        ))
        patcher = patch.multiple(
            bot, bot=SimpleNamespace(polling=SimpleNamespace(group_id=123), api=SimpleNamespace(messages=self.messages, users=self.users)),
            clan_settings=self.settings, clan_members=self.members, customer_profiles=self.profiles,
            wishes=self.wishes, order_records=self.orders, chat_command_limiter=CommandLimiter(),
            get_user_name=AsyncMock(return_value=("Имя", "Фамилия")), result_deliveries_in_progress=set(),
            CLAN_SETTINGS_STORE=str(self.data / "settings.json"), CLAN_MEMBERS_STORE=str(self.data / "members.json"),
            PROFILE_STORE=str(self.data / "profiles.json"), WISH_STORE=str(self.data / "wishes.json"),
            ORDER_STORE=str(self.data / "orders.json"), SUBSCRIPTIONS_STORE=str(self.data / "subs.json"),
        )
        patcher.start()
        self.addCleanup(patcher.stop)

    def message(self, text="", user=42, peer=2000000004, forwards=(), admin=False):
        return SimpleNamespace(text=text, from_id=user, peer_id=peer, date=int(time.time()),
                               fwd_messages=list(forwards), reply_message=None, answer=AsyncMock(),
                               user_is_admin=AsyncMock(return_value=admin), attachments=[],
                               get_photo_attachments=lambda: [], get_doc_attachments=lambda: [])

    def forward(self, text, age=0, date=None):
        return SimpleNamespace(text=text, from_id=-bot.TOR_BOT_GROUP_ID,
                               date=date or int(time.time()) - age, fwd_messages=[])

    def event(self, action, order_id, user=77):
        return SimpleNamespace(group_id=123, object=SimpleNamespace(
            payload={"action": action, "order_id": order_id}, peer_id=bot.ARTIST_CHAT_ID,
            user_id=user, event_id="test", conversation_message_id=17,
        ))

    async def test_wish_add_duplicate_list_and_self_remove_are_persisted(self):
        for text in ("+хочу Меч Героя", "+хочу Второй меч"):
            await bot.order_handler(self.message(text))
        self.assertEqual(len(self.wishes["2000000004"]), 1)
        listed = self.message("/попрошайки")
        await bot.order_handler(listed)
        self.assertIn("Меч Героя", listed.answer.await_args.args[0])
        await bot.order_handler(self.message("-нехочу"))
        self.assertFalse(self.wishes)
        self.assertEqual(bot.load_wishes(), {})

    async def test_wishes_are_isolated_and_foreign_removal_requires_admin(self):
        await bot.order_handler(self.message("+хочу Меч Героя"))
        await bot.order_handler(self.message("+хочу Щит", user=43, peer=2000000005))
        await bot.order_handler(self.message("-попрошайка 1", user=44))
        self.assertEqual(len(self.wishes["2000000004"]), 1)
        await bot.order_handler(self.message("-попрошайка 1", user=44, admin=True))
        self.assertNotIn("2000000004", self.wishes)
        self.assertEqual(self.wishes["2000000005"][0]["wish"], "Щит")

    async def test_officer_add_remove_and_founder_protection(self):
        await bot.order_handler(self.message("/офицер +123456", user=42))
        self.assertNotIn(123456, bot.get_officer_ids())
        await bot.order_handler(self.message("/офицер +123456", user=900))
        self.assertIn(123456, bot.get_officer_ids())
        await bot.order_handler(self.message("/офицер -123456", user=900))
        self.assertNotIn(123456, bot.get_officer_ids())
        founder = next(iter(bot.VOS_USER_IDS))
        await bot.order_handler(self.message(f"/офицер -{founder}", user=900))
        self.assertIn(founder, bot.get_officer_ids())
        self.assertNotIn(123456, bot.load_clan_settings()["officers"])

    async def test_officer_list_and_profile_request(self):
        listed = self.message("/офицеры")
        await bot.order_handler(listed)
        self.assertIn("@id900", listed.answer.await_args.args[0])
        await bot.order_handler(self.message("/запроспрофилей", user=42))
        self.messages.send.assert_not_awaited()
        await bot.order_handler(self.message("/запроспрофилей", user=900))
        self.messages.send.assert_awaited_once()
        self.assertTrue(self.settings["status_request_sent"])

    async def test_resource_pin_and_readback(self):
        await bot.order_handler(self.message("#закреп\nTORий: добытчика ставим всегда", user=900))
        message = self.message("/ресурсы")
        await bot.order_handler(message)
        self.assertIn("Торий", message.answer.await_args.args[0])
        self.assertEqual(bot.load_clan_settings()["required_ore"], "торий")

    async def test_promotion_updates_member_and_old_event_is_ignored(self):
        self.members["42"] = {"nickname": "Северный ветер", "rank": "Рядовой"}
        for text, age in (("✅ Игрок [id42|Северный ветер] повышен до ранга «Лейтенант»", 0),
                          ("✅ Игрок [id42|Северный ветер] понижен до ранга «Рядовой»", 601)):
            await bot.order_handler(self.message(forwards=[self.forward(text, age=age)]))
        self.assertEqual(self.members["42"]["rank"], "Лейтенант")

    async def test_boss_log_and_call_preserve_links_and_custom_text(self):
        log = self.forward("Гильдия\n• [id42|Северный ветер] — не бил\n• [id43|Южный ветер] — бил")
        await bot.order_handler(self.message(forwards=[log], user=42))
        self.assertNotIn("unhit_boss_players", self.settings)
        await bot.order_handler(self.message(forwards=[log], user=900))
        self.assertEqual(self.settings["unhit_boss_players"], [{"user_id": 42, "nickname": "Северный ветер"}])
        called = self.message("/созыв Пора Бить Босса", user=900)
        await bot.order_handler(called)
        self.assertIn("@id42 (Северный ветер)", called.answer.await_args.args[0])
        self.assertIn("Пора Бить Босса", called.answer.await_args.args[0])
        self.assertNotIn("@id43", called.answer.await_args.args[0])

    async def test_stale_boss_log_and_ordinary_member_call_are_rejected(self):
        log = self.forward("Гильдия\n• [id42|Северный ветер] — не бил", age=601)
        message = self.message(forwards=[log], user=900)
        await bot.order_handler(message)
        self.assertNotIn("unhit_boss_players", self.settings)
        self.assertIn("старше 10 минут", message.answer.await_args.args[0])
        called = self.message("/созыв")
        await bot.order_handler(called)
        self.assertIn("офицерскому", called.answer.await_args.args[0])

    async def test_resource_alerts_only_for_required_resource_and_low_rank(self):
        log = self.forward("Вы нашли место добычи «Железо»")
        message = self.message(forwards=[log])
        await bot.order_handler(message)
        self.assertIn("@id42", message.answer.await_args.args[0])
        self.assertIn("@id900", message.answer.await_args.args[0])
        self.members["42"] = {"nickname": "Северный ветер", "rank": "Лейтенант"}
        message.answer.reset_mock()
        await bot.order_handler(message)
        message.answer.assert_not_awaited()
        other = self.message(forwards=[self.forward("Вы нашли место добычи «Сера»")])
        await bot.order_handler(other)
        other.answer.assert_not_awaited()

    async def test_artist_deletion_permissions_and_bounded_ranges(self):
        self.orders.update({"first": {"status": "waiting"}, "second": {"status": "in_progress"}})
        for selection in ("1-999999999999", "0", "2-1", "1 1"):
            await bot.order_handler(self.message("/удалить " + selection, peer=bot.ARTIST_CHAT_ID, admin=True))
            self.assertEqual(len(self.orders), 2)
        await bot.order_handler(self.message("/удалить все", peer=bot.ARTIST_CHAT_ID))
        self.assertEqual(len(self.orders), 2)
        await bot.order_handler(self.message("/удалить 1-2", peer=bot.ARTIST_CHAT_ID, admin=True))
        self.assertFalse(self.orders)
        self.assertEqual(bot.load_order_records(), {})

    async def test_profile_order_accept_complete_photo_delivers_once(self):
        self.users.get.return_value = [SimpleNamespace(id=42)]
        await bot.order_handler(self.message(peer=42, forwards=[self.forward(status())]))
        order_text = ("🎨 ЗАКАЗ НА АРТ ИЗ ПРИЛОЖЕНИЯ\nРаса: Орк\nПол: Мужской\nСтиль: Аниме\n"
                      "Настроение: Боевой\nОписание персонажа:\nПерсонаж в доспехах на фоне снежных гор.")
        await bot.order_handler(self.message(order_text, peer=42))
        self.assertEqual(len(self.orders), 1)
        order_id = next(iter(self.orders))
        await bot.handle_message_event(self.event("accept_order", order_id))
        await bot.handle_message_event(self.event("complete_order", order_id, user=78))
        self.assertEqual(self.orders[order_id]["status"], "in_progress")
        await bot.handle_message_event(self.event("complete_order", order_id))
        self.assertFalse(self.orders[order_id]["result_sent"])
        self.messages.send.reset_mock()
        result = self.message(peer=bot.ARTIST_CHAT_ID, user=77)
        result.reply_message = SimpleNamespace(text=self.orders[order_id]["artist_message"])
        result.get_photo_attachments = lambda: [SimpleNamespace(owner_id=77, id=456)]
        await bot.order_handler(result)
        await bot.order_handler(result)
        self.messages.send.assert_awaited_once()
        self.assertEqual(self.messages.send.await_args.kwargs["peer_id"], 42)
        self.assertEqual(self.messages.send.await_args.kwargs["attachment"], "photo77_456")
        self.assertTrue(bot.load_order_records()[order_id]["result_sent"])

    async def test_payment_accepts_sdk_datetime_and_rejects_replay(self):
        log = self.forward("Вы успешно передали 27000 ядер игроку [id208825850|Получатель].", date=datetime.now(timezone.utc))
        message = self.message(peer=42, forwards=[log])
        await bot.order_handler(message)
        self.assertIn("успешно активирована", message.answer.await_args.args[0])
        self.assertTrue(self.settings["store_subscriptions"]["42"]["expires_at"] > time.time())
        await bot.order_handler(message)
        self.assertIn("уже был активирован", message.answer.await_args.args[0])


if __name__ == "__main__":
    unittest.main()
