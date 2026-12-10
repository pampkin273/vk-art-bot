"""Build the four files needed for a manual Amvera update, without working data."""

import argparse
import shutil
import tarfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "vk-art-bot"
RUNTIME_FILES = (
    "bot.py", "bot_runtime.py", "chat_guard.py", "state_backups.py", "tor_profiles.py",
    "run_services.py", "market_api.py", "requirements.txt", "miniapp/index.html",
    "miniapp/app.js", "miniapp/market-client.js", "miniapp/style.css",
    "miniapp/admin_config.json", "miniapp/assets/dhatelle_emblem.jpg",
)
LAUNCHER = '''import os
import sys
import tarfile
from pathlib import Path

os.environ.setdefault("DATA_DIR", "/data")
os.environ.setdefault("PYTHONUNBUFFERED", "1")
root = Path(__file__).resolve().parent
with tarfile.open(root / "project.tar.gz", "r:gz") as archive:
    archive.extractall(root / "app", filter="data")
os.execv(sys.executable, [sys.executable, "-u", str(root / "app/vk-art-bot/run_services.py")])
'''


def build(output):
    output = Path(output).resolve()
    output.mkdir(parents=True, exist_ok=True)
    for name in RUNTIME_FILES:
        source = SOURCE / name
        if not source.is_file() or not source.resolve().is_relative_to(SOURCE.resolve()):
            raise ValueError(f"Invalid runtime source: {name}")
    with tarfile.open(output / "project.tar.gz", "w:gz") as archive:
        for name in RUNTIME_FILES:
            archive.add(SOURCE / name, arcname="vk-art-bot/" + name, recursive=False)
    shutil.copyfile(SOURCE / "requirements.txt", output / "requirements.txt")
    config = (ROOT / "amvera.yml").read_text(encoding="utf-8")
    (output / "amvera.yml").write_text(config.replace("vk-art-bot/requirements.txt", "requirements.txt"), encoding="utf-8")
    (output / "launch.py").write_text(LAUNCHER, encoding="utf-8")
    return output


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "amvera-upload")
    print(build(parser.parse_args().output))
