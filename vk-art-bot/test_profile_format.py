import copy
import json
import os
import time
import unittest
from types import SimpleNamespace
from unittest.mock import patch

with patch.dict(os.environ, {"VK_TOKEN": "test-token"}):
    import bot
from tor_profiles import parse_profile
from test_tor_profiles import status


def rich_card(user=42):
    name = "Северный ветер"
    text = status(nick=name)
    offset = len(text[:text.index(name)].encode("utf-16-le")) // 2
    return text, {"version": "1", "items": [{"type": "url", "offset": offset, "length": len(name), "url": f"https://vk.ru/id{user}"}]}


class TestProfileFormat(unittest.TestCase):
    def test_unlinked_effect_suffix_after_clickable_nickname(self):
        text, data = rich_card(43)
        text = text.replace("Северный ветер", "Северный ветер • Хаотичный монстр (~5.67%)", 1)
        profile = parse_profile(text, data)
        self.assertEqual(profile["user_id"], 43)
        self.assertEqual(profile["nickname"], "Северный ветер")

    def test_multiple_players_and_string_json(self):
        for uid in (42, 43, 208825850):
            text, data = rich_card(uid)
            for value in (data, json.dumps(data)):
                self.assertEqual(parse_profile(text, value)["user_id"], uid)

    def test_only_nickname_link_is_trusted(self):
        text, data = rich_card()
        variants = []
        for url in ("https://vk.ru.evil.test/id42", "https://evil.test/id42", "https://vk.ru/id42/other", "https://vk.ru@evil.test/id42"):
            modified = copy.deepcopy(data)
            modified["items"][0]["url"] = url
            variants.append(modified)
        for offset in (0, data["items"][0]["offset"] - 1, 9999):
            modified = copy.deepcopy(data)
            modified["items"][0]["offset"] = offset
            variants.append(modified)
        for value in variants + ["{", [], {"items": None}]:
            self.assertIsNone(parse_profile(text, value)["user_id"])

    def test_conflicting_links_are_rejected(self):
        text, data = rich_card()
        other = dict(data["items"][0], url="https://vk.ru/id43")
        data["items"].append(other)
        self.assertIsNone(parse_profile(text, data)["user_id"])


class TestRawProfileEvent(unittest.IsolatedAsyncioTestCase):
    async def test_sdk_view_preserves_root_and_forwarded_format(self):
        text, data = rich_card()
        raw = {"id": 100, "version": 10000000, "out": 0, "conversation_message_id": 1,
               "date": int(time.time()), "from_id": -bot.TOR_BOT_GROUP_ID,
               "peer_id": 2000000004, "text": text, "format_data": data, "fwd_messages": []}
        for forwarded in (False, True):
            message_raw = raw if not forwarded else dict(raw, from_id=42, peer_id=42, text="", fwd_messages=[raw])
            event = {"type": "message_new", "group_id": 123, "object": {"message": message_raw}}
            message = await bot.ProfileMessageView.get_message(event, SimpleNamespace(), False)
            source = message.fwd_messages[0] if forwarded else message
            self.assertEqual(parse_profile(source.text, source.format_data)["user_id"], 42)
            if forwarded:
                self.assertIs(bot.get_customer_tor_profile(message, 42), source)
                self.assertIsNone(bot.get_customer_tor_profile(message, 43))
