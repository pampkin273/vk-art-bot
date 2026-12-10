import os
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

with patch.dict(os.environ, {"VK_TOKEN": "local-test-token"}):
    import bot

from chat_guard import CommandLimiter


class TestChatCommands(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.clock = [100.0]
        self.settings = {"clan_chat_id": None, "required_ore": "железо"}
        self.wishes = {}
        self.saved = Mock()
        self.open_orders = AsyncMock()
        self.forward_result = AsyncMock()
        patcher = patch.multiple(
            bot, bot=SimpleNamespace(polling=SimpleNamespace(group_id=123)),
            chat_command_limiter=CommandLimiter(limit=2, clock=lambda: self.clock[0]),
            clan_settings=self.settings, wishes=self.wishes, clan_members={},
            get_officer_ids=Mock(return_value={900}), save_clan_settings=self.saved,
            save_wishes=Mock(), send_initial_status_call=AsyncMock(),
            send_open_orders=self.open_orders, forward_artist_result=self.forward_result,
        )
        patcher.start()
        self.addCleanup(patcher.stop)

    def message(self, text, user=42, peer=2000000015, forwards=()):
        return SimpleNamespace(
            text=text, from_id=user, peer_id=peer, date=None, reply_message=None,
            fwd_messages=list(forwards), answer=AsyncMock(), user_is_admin=AsyncMock(return_value=False),
        )

    async def test_other_bot_command_cannot_bind_chat(self):
        message = self.message("[club456|Другой бот] /кланчат", user=900)
        await bot.handle_clan_chat(message)
        self.assertIsNone(self.settings["clan_chat_id"])
        message.answer.assert_not_awaited()
        self.saved.assert_not_called()

    async def test_own_mention_allows_explicit_officer_chat_binding(self):
        message = self.message("[club123|Наш бот] /кланчат", user=900)
        await bot.handle_clan_chat(message)
        self.assertEqual(self.settings["clan_chat_id"], message.peer_id)
        self.saved.assert_called()

    async def test_ordinary_message_does_not_implicitly_bind_chat(self):
        await bot.handle_clan_chat(self.message("Всем привет!"))
        self.assertIsNone(self.settings["clan_chat_id"])
        self.saved.assert_not_called()

    async def test_non_officer_cannot_bind_chat(self):
        message = self.message("/кланчат")
        await bot.handle_clan_chat(message)
        self.assertIsNone(self.settings["clan_chat_id"])
        self.saved.assert_not_called()

    async def test_own_mention_preserves_wish_text(self):
        message = self.message("@club123 +хочу Меч Героя")
        await bot.handle_clan_chat(message)
        self.assertEqual(self.wishes[str(message.peer_id)][0]["wish"], "Меч Героя")

    async def test_command_prefix_does_not_trigger_another_command(self):
        message = self.message("+хочух Меч Героя")
        await bot.handle_clan_chat(message)
        self.assertFalse(self.wishes)
        message.answer.assert_not_awaited()

    async def test_flood_emits_one_notice_and_then_recovers(self):
        message = self.message("/команды")
        for _ in range(5):
            await bot.handle_clan_chat(message)
        self.assertEqual(message.answer.await_count, 3)
        self.assertIn("Слишком много", message.answer.await_args.args[0])
        self.clock[0] += 10
        await bot.handle_clan_chat(message)
        self.assertEqual(message.answer.await_count, 4)

    async def test_forwarded_game_log_is_not_blocked_after_command_limit(self):
        self.settings["clan_chat_id"] = 2000000015
        message = self.message("/команды")
        await bot.handle_clan_chat(message)
        await bot.handle_clan_chat(message)
        forwarded = SimpleNamespace(text="Лог ToR", from_id=-bot.TOR_BOT_GROUP_ID, date=None, fwd_messages=[])
        with patch.object(bot, "parse_zakrep_ore", return_value=None) as parser:
            await bot.handle_clan_chat(self.message("Вот лог", forwards=(forwarded,)))
        self.assertTrue(any(call.args[0] == "Лог ToR" for call in parser.call_args_list))

    async def test_only_officer_can_change_resource_from_pin(self):
        text = "#закреп\nТорий: добытчика ставим всегда"
        await bot.handle_clan_chat(self.message(text))
        self.assertEqual(self.settings["required_ore"], "железо")
        self.saved.assert_not_called()
        await bot.handle_clan_chat(self.message(text, user=900))
        self.assertEqual(self.settings["required_ore"], "торий")

    async def test_forwarded_pin_does_not_bypass_officer_permission(self):
        pin = SimpleNamespace(text="#закреп\nТорий: добытчика ставим всегда", from_id=900,
                              date=None, fwd_messages=[])
        await bot.handle_clan_chat(self.message("Вот закреп", forwards=(pin,)))
        self.assertEqual(self.settings["required_ore"], "железо")
        self.saved.assert_not_called()

    async def test_artist_command_for_other_bot_is_ignored(self):
        message = self.message("@club456 /удалить все", peer=bot.ARTIST_CHAT_ID, user=900)
        await bot.order_handler(message)
        message.user_is_admin.assert_not_awaited()
        self.forward_result.assert_not_awaited()

    async def test_artist_result_is_not_blocked_by_command_limit(self):
        command = self.message("@club123 /заказы", peer=bot.ARTIST_CHAT_ID)
        await bot.order_handler(command)
        await bot.order_handler(command)
        result = self.message("Готово", peer=bot.ARTIST_CHAT_ID)
        await bot.order_handler(result)
        self.forward_result.assert_awaited_once_with(result)

    async def test_conversation_starting_with_command_word_does_not_use_limit(self):
        conversation = self.message("Команды сегодня работают хорошо")
        for _ in range(6):
            await bot.handle_clan_chat(conversation)
        self.assertFalse(bot.chat_command_limiter.buckets)
        command = self.message("/команды")
        await bot.handle_clan_chat(command)
        self.assertIn("Список команд", command.answer.await_args.args[0])

    async def test_artist_result_caption_starting_with_orders_bypasses_limit(self):
        command = self.message("/заказы", peer=bot.ARTIST_CHAT_ID)
        await bot.order_handler(command)
        await bot.order_handler(command)
        result = self.message("Заказы готовы", peer=bot.ARTIST_CHAT_ID)
        await bot.order_handler(result)
        self.forward_result.assert_awaited_once_with(result)


if __name__ == "__main__":
    unittest.main()
