import unittest

from chat_guard import CommandLimiter, addressed_text, command_token


class TestChatGuard(unittest.TestCase):
    def test_only_own_community_address_is_removed(self):
        for text in ("[club123|Наш бот] /команды", "@club123, /команды", "CLUB123: /команды"):
            with self.subTest(text=text):
                self.assertEqual(addressed_text(text, 123), "/команды")
        for text in ("[club456|Другой бот] /команды", "@club456 /команды"):
            self.assertIsNone(addressed_text(text, 123))
        self.assertEqual(addressed_text("+хочу [id456|Меч героя]", 123), "+хочу [id456|Меч героя]")
        self.assertEqual(addressed_text("@club1234suffix /команды", 123), "@club1234suffix /команды")

    def test_command_boundary_and_emoji(self):
        self.assertEqual(command_token("📋 Попрошайки"), "попрошайки")
        self.assertEqual(command_token("/Созыв СРОЧНО"), "/созыв")
        self.assertNotEqual(command_token("/созывать"), "/созыв")
        self.assertNotEqual(command_token("+хочух"), "+хочу")
        self.assertEqual(command_token("#закреп:\nТорий"), "#закреп")

    def test_limits_are_per_user_and_chat_and_recover(self):
        now = [100.0]
        guard = CommandLimiter(limit=2, period=10, clock=lambda: now[0])
        self.assertEqual(guard.check(1, 42), (True, False))
        self.assertEqual(guard.check(1, 42), (True, False))
        self.assertEqual(guard.check(1, 42), (False, True))
        self.assertEqual(guard.check(1, 42), (False, False))
        self.assertEqual(guard.check(2, 42), (True, False))
        self.assertEqual(guard.check(1, 43), (True, False))
        now[0] += 10
        self.assertEqual(guard.check(1, 42), (True, False))

    def test_game_messages_do_not_consume_limits(self):
        guard = CommandLimiter(limit=1)
        for _ in range(20):
            self.assertEqual(guard.check(1, -227820718), (True, False))
        self.assertFalse(guard.buckets)

    def test_inactive_users_are_expired_and_memory_is_bounded(self):
        now = [100.0]
        guard = CommandLimiter(max_keys=3, period=10, clock=lambda: now[0])
        for user in range(1, 20):
            guard.check(1, user)
        self.assertEqual(len(guard.buckets), 3)
        now[0] += 10
        guard.check(1, 100)
        self.assertEqual(list(guard.buckets), [(1, 100)])


if __name__ == "__main__":
    unittest.main()
