"""Amvera entry point when deploying this repository through Git."""
import os
import sys
from pathlib import Path

os.environ.setdefault("DATA_DIR", "/data")
os.environ.setdefault("PYTHONUNBUFFERED", "1")
script = Path(__file__).resolve().parent / "vk-art-bot" / "run_services.py"
os.execv(sys.executable, [sys.executable, "-u", str(script)])
