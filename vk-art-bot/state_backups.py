"""Bounded, atomic snapshots of the bot's JSON state on its persistent disk."""

import asyncio
import json
import os
import re
import tempfile
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4


STATE_FILES = (
    "orders.json", "wishes.json", "customer_profiles.json", "clan_members.json",
    "clan_settings.json", "store_subscriptions.json",
)
BACKUP_NAME = re.compile(r"chat-state-[0-9]{8}T[0-9]{12}Z-[0-9a-f]{8}\.zip\Z")


def create_backup(data_dir, keep=7):
    if keep < 1:
        raise ValueError("At least one backup must be retained")
    root = Path(data_dir).resolve()
    files = []
    for name in STATE_FILES:
        source = root / name
        if source.is_symlink():
            raise ValueError("State files must not be symbolic links")
        if not source.exists():
            continue
        payload = source.read_bytes()
        json.loads(payload)  # A damaged source must never rotate out healthy snapshots.
        files.append((name, payload))
    if not files:
        return None
    directory = root / "backups"
    if directory.resolve().parent != root:
        raise ValueError("Backup directory must stay inside DATA_DIR")
    directory.mkdir(exist_ok=True)
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    destination = directory / f"chat-state-{timestamp}-{uuid4().hex[:8]}.zip"
    descriptor, temporary = tempfile.mkstemp(prefix=".chat-state-", suffix=".tmp", dir=directory)
    os.close(descriptor)
    try:
        with zipfile.ZipFile(temporary, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            for name, payload in files:
                archive.writestr(name, payload)
        os.replace(temporary, destination)
    finally:
        Path(temporary).unlink(missing_ok=True)
    backups = sorted(
        path for path in directory.iterdir()
        if BACKUP_NAME.fullmatch(path.name) and path.is_file() and not path.is_symlink()
    )
    for old in backups[:-keep]:
        old.unlink()
    return destination


async def backup_worker(data_dir, interval=21600):
    if interval <= 0:
        raise ValueError("Positive backup interval is required")
    while True:
        try:
            await asyncio.to_thread(create_backup, data_dir)
        except (OSError, ValueError) as error:
            print(f"[WARNING] Резервная копия данных бота не создана: {type(error).__name__}", flush=True)
        await asyncio.sleep(interval)
