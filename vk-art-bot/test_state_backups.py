import asyncio
import json
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import AsyncMock, patch

from state_backups import backup_worker, create_backup


class TestStateBackups(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def test_snapshot_restores_json_and_excludes_secrets_and_market_database(self):
        state = {"42": {"nickname": "Игрок"}}
        (self.root / "clan_members.json").write_text(json.dumps(state), encoding="utf-8")
        (self.root / ".env").write_text("SECRET=private", encoding="utf-8")
        (self.root / "market.sqlite3").write_bytes(b"not part of chat snapshots")
        snapshot = create_backup(self.root)
        with zipfile.ZipFile(snapshot) as archive:
            self.assertEqual(archive.namelist(), ["clan_members.json"])
            self.assertEqual(json.loads(archive.read("clan_members.json")), state)

    def test_retention_removes_only_snapshots_created_by_this_module(self):
        (self.root / "wishes.json").write_text("{}", encoding="utf-8")
        directory = self.root / "backups"
        directory.mkdir()
        manual = directory / "manual.zip"
        manual.write_bytes(b"keep this file")
        snapshots = [create_backup(self.root, keep=2) for _ in range(3)]
        self.assertFalse(snapshots[0].exists())
        self.assertTrue(all(path.exists() for path in snapshots[1:]))
        self.assertTrue(manual.exists())

    def test_damaged_state_does_not_replace_last_healthy_backup(self):
        source = self.root / "orders.json"
        source.write_text('{"order": {"status": "waiting"}}', encoding="utf-8")
        healthy = create_backup(self.root, keep=1)
        source.write_text("{broken", encoding="utf-8")
        with self.assertRaises(json.JSONDecodeError):
            create_backup(self.root, keep=1)
        self.assertEqual(list((self.root / "backups").iterdir()), [healthy])

    def test_incomplete_archive_is_not_published(self):
        (self.root / "wishes.json").write_text("{}", encoding="utf-8")
        with patch("state_backups.os.replace", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                create_backup(self.root)
        self.assertFalse(list((self.root / "backups").iterdir()))

    def test_no_empty_backups_before_state_exists(self):
        self.assertIsNone(create_backup(self.root))
        self.assertFalse((self.root / "backups").exists())


class TestBackupWorker(unittest.IsolatedAsyncioTestCase):
    async def test_failure_is_reported_without_data_and_cancellation_is_preserved(self):
        thread = AsyncMock(side_effect=[ValueError("private-data"), None])
        sleep = AsyncMock(side_effect=[None, asyncio.CancelledError()])
        with patch("state_backups.asyncio.to_thread", thread), patch("state_backups.asyncio.sleep", sleep), \
                patch("builtins.print") as output:
            with self.assertRaises(asyncio.CancelledError):
                await backup_worker("unused")
        self.assertEqual(thread.await_count, 2)
        self.assertNotIn("private-data", str(output.call_args_list))


if __name__ == "__main__":
    unittest.main()
