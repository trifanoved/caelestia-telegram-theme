#!/usr/bin/env python3
"""Paths, configuration loading and logging for the Caelestia Telegram theme."""

from __future__ import annotations

import json
import logging
import os
import shutil
from pathlib import Path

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
# Held (exclusively) for the whole duration of a theme generation, so that
# two generations can never write the same archive at the same time.
GENERATE_LOCK_FILE = APP_STATE / "generate.lock"


# Standard install locations for sandboxed Telegram Desktop packages.
SNAP_BINARY_PATHS = ("/snap/bin/telegram-desktop",)
FLATPAK_APP_IDS = ("org.telegram.desktop",)


def find_telegram_binary() -> str:
    """Find a Telegram Desktop launch command.

    Native installs are found through PATH; Snap and Flatpak installs are
    detected through their standard locations. The result is a command
    string: a plain executable path, or "<flatpak> run <app-id>" for
    Flatpak installs, which cannot be launched by path alone.
    """
    for command in ("Telegram", "telegram-desktop", "telegram-desktop-bin", "telegram"):
        candidate = shutil.which(command)
        if candidate:
            return candidate

    for path in SNAP_BINARY_PATHS:
        if Path(path).exists():
            return path

    flatpak = shutil.which("flatpak")
    if flatpak:
        for root in (Path("/var/lib/flatpak/app"), DATA_DIR / "flatpak" / "app"):
            for app_id in FLATPAK_APP_IDS:
                if (root / app_id).exists():
                    return f"{flatpak} run {app_id}"

    return "/usr/bin/Telegram"


def _validated_number(
    value: object, name: str, minimum: float, maximum: float
) -> float:
    """Validate a JSON number against a range, rejecting booleans."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{name} must be a number, got {value!r}")
    number = float(value)
    if not minimum <= number <= maximum:
        raise ValueError(
            f"{name} must be between {minimum:g} and {maximum:g}, got {number:g}"
        )
    return number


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

        # Validate the merged config so a typo in config.json fails loudly
        # here instead of causing confusing errors deep inside a rebuild.
        for key in ("scheme_file", "output_file", "telegram_binary"):
            value = defaults[key]
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"{key!r} must be a non-empty string, got {value!r}")

        defaults["restart_timeout_seconds"] = _validated_number(
            defaults["restart_timeout_seconds"], "restart_timeout_seconds", 1, 3600
        )

        background = defaults["background"]
        if not isinstance(background.get("enabled"), bool):
            raise ValueError(
                f"'background.enabled' must be a boolean, "
                f"got {background.get('enabled')!r}"
            )
        background["blur_radius"] = _validated_number(
            background.get("blur_radius"), "background.blur_radius", 0, 100
        )
        background["brightness"] = _validated_number(
            background.get("brightness"), "background.brightness", 0, 2
        )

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
