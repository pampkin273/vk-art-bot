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
from tor_profiles import parse_profile, fresh_profile


def status(nick="[id42|Северный ветер]", guild="Dha’t’elle", rank="Капитан", heading="📄 Статус"):
    return (f"{heading}\n🔹 {nick}\n🔹 Орк | ⚜️ Берсерк\n"
            f"🔹 Уровень: 24 | ⭐ Опыт: 13.02кк/83.89кк\n"
            f"🏰 {guild} | Ур 10 | {rank}\n\nХарактеристики:\n❤ ХП: 100/100")


def rich_card(user=42, effect=""):
    name = "Северный ветер"
    text = status(nick=name + effect)
    offset = len(text[:text.index(name)].encode("utf-16-le")) // 2
    return text, {"version": "1", "items": [
        {"type": "url", "offset": offset, "length": len(name), "url": f"https://vk.ru/id{user}"}
    ]}


class TestToRParser(unittest.TestCase):
    def test_current_and_legacy_headings_and_vk_links(self):
        for heading in ("📄 Статус", "📜 Статус", "Статус", "👤 Профиль ToR"):
            for nick in ("[id42|Северный ветер]", "[https://vk.ru/id42|Северный ветер]", "@id42 (Северный ветер)"):
                with self.subTest(heading=heading, nick=nick):
                    card = parse_profile(status(nick=nick, heading=heading))
                    self.assertEqual(card, {"nickname": "Северный ветер", "user_id": 42, "guild": "Dha’t’elle", "rank": "Капитан"})

    def test_plain_nick_is_not_guessed_from_an_unrelated_link(self):
        card = parse_profile(status(nick="Северный ветер") + "\nГарант: [id900|Офицер]\nVK ID: 42")
        self.assertEqual(card["nickname"], "Северный ветер")
        self.assertIsNone(card["user_id"])

    def test_unaffiliated_status_and_non_profile_messages(self):
        card = parse_profile("📄 Статус\n🔹 Северный ветер\n🔹 Уровень: 24\n❤ ХП: 100/100")
        self.assertEqual(card["guild"], "Без гильдии")
        for text in ("[id42|Игрок] передал ядра", "📄 Статус", "📄 Статус\nне карточка"):
            self.assertIsNone(parse_profile(text))

    def test_timestamps_are_required_recent_and_not_in_the_future(self):
        now = 1000000
        for date in (now, now - 86400, datetime.fromtimestamp(now, timezone.utc)):
            self.assertTrue(fresh_profile(SimpleNamespace(date=date), now))
        for date in (None, "today", now - 86401, now + 301):
            self.assertFalse(fresh_profile(SimpleNamespace(date=date), now))

    def test_free_tariff_requires_exact_guild_name(self):
        for guild in ("Dha’t’elle", "Dha't'elle", "7-я рота", "Седьмая рота"):
            self.assertEqual(bot.get_customer_tariff(guild)["type"], "free")
        for guild in ("Anti Dha’t’elle", "Не 7-я рота"):
            self.assertEqual(bot.get_customer_tariff(guild)["type"], "standard")


class TestToRProfiles(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.data = Path(self.temp.name)
        self.members, self.profiles = {}, {}
        self.settings = {"clan_chat_id": 2000000004, "required_ore": "железо"}
        self.api_messages = SimpleNamespace(send=AsyncMock(), edit=AsyncMock(), send_message_event_answer=AsyncMock())
        self.api_messages.get_conversation_members = AsyncMock(return_value=SimpleNamespace(
            items=[SimpleNamespace(member_id=42), SimpleNamespace(member_id=43)], count=2,
        ))
        self.api_users = SimpleNamespace(get=AsyncMock(
            side_effect=lambda *, user_ids: [SimpleNamespace(id=uid, deactivated=None) for uid in user_ids],
        ))
        self.patch = patch.multiple(
            bot, clan_members=self.members, customer_profiles=self.profiles, clan_settings=self.settings,
            CLAN_MEMBERS_STORE=str(self.data / "members.json"), PROFILE_STORE=str(self.data / "profiles.json"),
            ORDER_STORE=str(self.data / "orders.json"), order_records={},
            chat_command_limiter=CommandLimiter(),
            bot=SimpleNamespace(polling=SimpleNamespace(group_id=123),
                                api=SimpleNamespace(messages=self.api_messages, users=self.api_users)),
            get_user_name=AsyncMock(return_value=("Имя", "Художник")),
        )
        self.patch.start()
        self.addCleanup(self.patch.stop)

    def source(self, text=None, user=None, age=0, **extra):
        return SimpleNamespace(text=text or status(), from_id=user or -bot.TOR_BOT_GROUP_ID,
                               date=int(time.time()) - age, fwd_messages=[], reply_message=None, **extra)

    def message(self, text="", user=42, peer=2000000004, forwards=(), reply=None):
        return SimpleNamespace(text=text, from_id=user, peer_id=peer, date=int(time.time()),
                               fwd_messages=list(forwards), reply_message=reply, answer=AsyncMock())

    async def test_direct_tor_status_saves_actual_player_and_rank_to_disk(self):
        message = self.message(status(), user=-bot.TOR_BOT_GROUP_ID)
        await bot.order_handler(message)
        self.assertEqual(self.members["42"]["rank"], "Капитан")
        self.assertEqual(self.profiles["42"]["payment_type"], "free")
        self.assertEqual(bot.load_clan_members(), self.members)
        self.assertEqual(bot.load_customer_profiles(), self.profiles)
        self.assertEqual(len(self.members), 1)
        message.answer.assert_awaited_once()
        await bot.order_handler(message)
        self.assertEqual(message.answer.await_count, 1)

    async def test_second_player_status_and_updated_rank_remain_separate(self):
        for nick, rank in (("[id42|Северный ветер]", "Капитан"), ("[id43|Южный ветер]", "Рядовой"), ("[id42|Новое имя]", "Майор")):
            await bot.order_handler(self.message(status(nick=nick, rank=rank), user=-bot.TOR_BOT_GROUP_ID))
        self.assertEqual(len(self.members), 2)
        self.assertEqual(self.members["42"]["nickname"], "Новое имя")
        self.assertEqual(self.members["42"]["rank"], "Майор")
        composition = self.message("/состав")
        await bot.order_handler(composition)
        self.assertIn("2 чел.", composition.answer.await_args.args[0])
        self.assertIn("Южный ветер", composition.answer.await_args.args[0])

    async def test_officer_forward_records_owner_instead_of_forwarder_or_outer_reply(self):
        message = self.message(forwards=[self.source()], user=900,
                               reply=SimpleNamespace(from_id=999, text="статус"))
        await bot.order_handler(message)
        self.assertEqual(set(self.members), {"42"})

    async def test_clan_forward_from_member_cannot_add_an_absent_owner(self):
        text, formatting = rich_card(99, " • Потрошитель (~4.5%)")
        message = self.message(forwards=[self.source(text, format_data=formatting)])
        await bot.order_handler(message)
        self.assertFalse(self.members)
        self.assertFalse(self.profiles)
        self.assertIn("не состоит", message.answer.await_args.args[0])
        self.api_messages.get_conversation_members.assert_awaited_once_with(
            peer_id=message.peer_id, offset=0, count=100,
        )

    async def test_clan_membership_uses_later_pages_and_excludes_pending_requests(self):
        self.api_messages.get_conversation_members.side_effect = [
            SimpleNamespace(items=[SimpleNamespace(member_id=42, is_message_request=True)], count=2),
            SimpleNamespace(items=[SimpleNamespace(member_id=43)], count=2),
        ]
        message = self.message(status(), user=-bot.TOR_BOT_GROUP_ID)
        await bot.order_handler(message)
        self.assertFalse(self.members)
        self.assertIn("не состоит", message.answer.await_args.args[0])
        self.assertEqual(self.api_messages.get_conversation_members.await_args.kwargs["offset"], 1)

    async def test_unavailable_clan_membership_does_not_update_saved_profiles(self):
        await bot.order_handler(self.message(status(), user=-bot.TOR_BOT_GROUP_ID))
        self.api_messages.get_conversation_members.side_effect = PermissionError()
        message = self.message(status(rank="Майор"), user=-bot.TOR_BOT_GROUP_ID)
        await bot.order_handler(message)
        self.assertEqual(self.members["42"]["rank"], "Капитан")
        self.assertEqual(bot.load_clan_members()["42"]["rank"], "Капитан")
        self.assertIn("Не удалось проверить участников", message.answer.await_args.args[0])

    async def test_clan_promotion_cannot_add_an_absent_player(self):
        promotion = self.source("✅ Игрок [id99|Новичок] повышен до ранга «Лейтенант»")
        message = self.message(forwards=[promotion])
        await bot.order_handler(message)
        self.assertFalse(self.members)
        self.assertIn("не состоит", message.answer.await_args.args[0])

    async def test_private_real_forward_registers_current_status(self):
        message = self.message(peer=42, forwards=[self.source()])
        await bot.order_handler(message)
        self.assertEqual(self.profiles["42"]["nickname"], "Северный ветер")
        self.assertIn("Гильдия определена: Dha’t’elle", message.answer.await_args.args[0])
        self.assertEqual(bot.load_customer_profiles(), self.profiles)
        self.assertFalse(self.members)
        self.api_messages.get_conversation_members.assert_not_awaited()

    async def test_missing_or_deactivated_vk_account_is_not_saved(self):
        self.api_users.get.side_effect = [[], [SimpleNamespace(id=42, deactivated="banned")]]
        for peer, sender, forwards, text in (
            (42, 42, [self.source()], ""),
            (2000000004, -bot.TOR_BOT_GROUP_ID, [], status()),
        ):
            message = self.message(text, user=sender, peer=peer, forwards=forwards)
            await bot.order_handler(message)
            self.assertIn("действующий аккаунт", message.answer.await_args.args[0])
        self.assertFalse(self.members)
        self.assertFalse(self.profiles)
        self.api_messages.get_conversation_members.assert_not_awaited()

    async def test_real_sdk_long_poll_event_preserves_clickable_player_nickname(self):
        from vkbottle.tools.mini_types.bot.message import message_min
        event = {
            "type": "message_new", "group_id": 123,
            "object": {"message": {
                "id": 100, "conversation_message_id": 1, "date": int(time.time()),
                "from_id": 42, "peer_id": 42, "text": "", "out": 0, "version": 10000000,
                "fwd_messages": [{"conversation_message_id": 2, "date": int(time.time()),
                                  "from_id": -bot.TOR_BOT_GROUP_ID, "text": status()}],
            }},
        }
        message = message_min(event, ctx_api=SimpleNamespace(), replace_mention=False)
        with patch.object(bot.Message, "answer", new=AsyncMock()):
            await bot.order_handler(message)
        self.assertEqual(self.profiles["42"]["nickname"], "Северный ветер")

    async def test_cropped_long_poll_event_retains_verified_link_in_raw_vk_response(self):
        text, formatting = rich_card(effect=" • Потрошитель потрошителя (~4.5%)")
        card = {"conversation_message_id": 2, "date": int(time.time()),
                "from_id": -bot.TOR_BOT_GROUP_ID, "text": text, "format_data": formatting}
        for private in (True, False):
            root = {
                "id": 100, "version": 10000000, "conversation_message_id": 1, "date": card["date"],
                "from_id": 42 if private else card["from_id"],
                "peer_id": 42 if private else self.settings["clan_chat_id"],
                "text": "", "out": 0, "is_cropped": True, "fwd_messages": [],
            }
            full = dict(root, is_cropped=False)
            if private:
                full["fwd_messages"] = [card]
            else:
                full.update(text=text, format_data=formatting)
            api = SimpleNamespace(request=AsyncMock(return_value={"response": {"items": [full]}}))
            event = {"type": "message_new", "group_id": 123, "object": {"message": root}}
            message = await bot.ProfileMessageView.get_message(event, api, False)
            with patch.object(bot.Message, "answer", new=AsyncMock()):
                await bot.order_handler(message)
            api.request.assert_awaited_once_with("messages.getByConversationMessageId", {
                "peer_id": root["peer_id"], "conversation_message_ids": [1],
            })
            self.assertEqual(self.profiles["42"]["nickname"], "Северный ветер")
            if private:
                self.assertFalse(self.members)
            else:
                self.assertEqual(self.members["42"]["nickname"], "Северный ветер")

    async def test_full_response_missing_format_keeps_link_only_for_unchanged_card(self):
        text, formatting = rich_card()
        card = {"conversation_message_id": 2, "date": int(time.time()),
                "from_id": -bot.TOR_BOT_GROUP_ID, "text": text, "format_data": formatting}
        root = {"id": 100, "version": 10000000, "conversation_message_id": 1, "date": card["date"],
                "from_id": 42, "peer_id": 42, "text": "", "out": 0,
                "is_cropped": True, "fwd_messages": [card]}
        event = {"type": "message_new", "group_id": 123, "object": {"message": root}}
        for changed in (True, False):
            raw_forward = {k: v for k, v in card.items() if k != "format_data"}
            if changed:
                raw_forward["text"] += "\n🔹 Изменённый статус"
            full = dict(root, is_cropped=False, fwd_messages=[raw_forward])
            api = SimpleNamespace(request=AsyncMock(return_value={"response": {"items": [full]}}))
            message = await bot.ProfileMessageView.get_message(event, api, False)
            with patch.object(bot.Message, "answer", new=AsyncMock()):
                await bot.order_handler(message)
            self.assertEqual("42" in self.profiles, not changed)

    async def test_private_forward_without_nick_link_is_rejected_even_with_reply_and_peer(self):
        source = self.source(status(nick="Северный ветер"), peer_id=42)
        source.reply_message = SimpleNamespace(from_id=42, text="статус")
        message = self.message(peer=42, forwards=[source])
        await bot.order_handler(message)
        self.assertFalse(self.profiles)
        self.assertIn("не удалось прочитать ссылку", message.answer.await_args.args[0])

    async def test_stale_wrong_owner_and_spoofed_cards_are_not_registered(self):
        cases = [
            self.message(peer=42, forwards=[self.source(age=86401)]),
            self.message(peer=42, forwards=[self.source(status(nick="[id43|Другой]"))]),
            self.message(peer=42, forwards=[self.source(user=900)]),
            self.message(status(), peer=42),
            self.message(peer=42, forwards=[self.source(status(nick="Северный ветер"))]),
        ]
        for message in cases:
            with self.subTest(message=message.text):
                await bot.order_handler(message)
                self.assertFalse(self.profiles)
        self.assertIn("24 часов", cases[0].answer.await_args.args[0])
        self.assertIn("принадлежит вам", cases[1].answer.await_args.args[0])

    async def test_old_status_in_outer_reply_does_not_overwrite_current_rank(self):
        await bot.order_handler(self.message(status(rank="Майор"), user=-bot.TOR_BOT_GROUP_ID))
        await bot.order_handler(self.message("согласен", reply=self.source(status(rank="Рядовой"))))
        self.assertEqual(self.members["42"]["rank"], "Майор")

    async def test_foreign_guild_cannot_get_clan_membership_or_free_tariff(self):
        for guild, tariff in (("Carpe Diem", "enemy"), ("Нейтральная гильдия", "standard"), ("Zакат", "ally")):
            await bot.order_handler(self.message(status(guild=guild), user=-bot.TOR_BOT_GROUP_ID))
            self.assertFalse(self.members)
            self.assertEqual(self.profiles["42"]["payment_type"], tariff)

    async def test_guild_change_removes_former_member_and_refreshes_tariff(self):
        await bot.order_handler(self.message(status(), user=-bot.TOR_BOT_GROUP_ID))
        await bot.order_handler(self.message(peer=42, forwards=[self.source(status(guild="Carpe Diem"))]))
        self.assertFalse(self.members)
        self.assertEqual(self.profiles["42"]["payment_type"], "enemy")
        self.assertFalse(bot.load_clan_members())

    async def test_status_in_unbound_chat_or_without_source_id_is_not_guessed(self):
        await bot.order_handler(self.message(status(), peer=2000000099, user=-bot.TOR_BOT_GROUP_ID))
        await bot.order_handler(self.message(status(nick="Северный ветер"), user=-bot.TOR_BOT_GROUP_ID))
        self.assertFalse(self.members)

    async def test_rank_command_reports_saved_rank_or_requests_profile(self):
        await bot.order_handler(self.message(status(), user=-bot.TOR_BOT_GROUP_ID))
        for user, expected in ((42, "Капитан"), (43, "пока нет")):
            message = self.message("/ранг", user=user)
            await bot.order_handler(message)
            self.assertIn(expected, message.answer.await_args.args[0])


if __name__ == "__main__":
    unittest.main()
