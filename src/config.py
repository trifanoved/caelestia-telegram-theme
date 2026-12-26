#!/usr/bin/env python3
"""Paths, configuration loading and logging for the Caelestia Telegram theme."""

from __future__ import annotations

import json
import logging
import os
from pathlib import Path
import shutil


HOME = Path.home()
DATA_DIR = Path(os.environ.get("XDG_DATA_HOME", HOME / ".local/share"))
STATE_DIR = Path(os.environ.get("XDG_STATE_HOME", HOME / ".local/state"))
CONFIG_DIR = Path(os.environ.get("XDG_CONFIG_HOME", HOME / ".config"))
APP_DIR = DATA_DIR / "caelestia-telegram-theme"
APP_STATE = STATE_DIR / "caelestia-telegram-theme"
CONFIG_FILE = CONFIG_DIR / "caelestia-telegram-theme/config.json"
SCHEME_FILE = STATE_DIR / "caelestia/scheme.json"
DEFAULT_OUTPUT = DATA_DIR / "caelestia-telegram-theme/current.tdesktop-theme"
LOG_FILE = APP_STATE / "manager.log"
LOCK_FILE = APP_STATE / "trigger.lock"


def find_telegram_binary() -> str:
    """Find a common Telegram Desktop executable, with the original path as fallback."""
    for command in ("Telegram", "telegram-desktop", "telegram-desktop-bin", "telegram"):
        candidate = shutil.which(command)
        if candidate:
            return candidate
    return "/usr/bin/Telegram"


def load_config() -> dict:
    defaults = {
        "scheme_file": str(SCHEME_FILE),
        "output_file": str(DEFAULT_OUTPUT),
        "telegram_binary": find_telegram_binary(),
        "restart_timeout_seconds": 20,
        "background": {
            "enabled": True,
            "blur_radius": 12.0,
            "brightness": 0.72,
        },
    }

    try:
        user = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))

        if not isinstance(user, dict):
            raise ValueError("config root must be a JSON object")

        user_background = user.pop("background", {})
        if not isinstance(user_background, dict):
            raise ValueError("'background' must be a JSON object")

        defaults.update(user)
        defaults["background"].update(user_background)

    except FileNotFoundError:
        pass

    return defaults


def setup_logging() -> None:
    APP_STATE.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(
        filename=LOG_FILE,
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
    )
