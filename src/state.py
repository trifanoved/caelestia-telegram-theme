#!/usr/bin/env python3
"""Persist the checksum of the Caelestia scheme used for the last generation."""

from __future__ import annotations

import hashlib
from pathlib import Path

from config import APP_STATE, load_config


def scheme_md5() -> str | None:
    """Return the configured Caelestia scheme checksum, or None if missing."""
    scheme_path = Path(load_config()["scheme_file"]).expanduser()
    try:
        return hashlib.md5(scheme_path.read_bytes()).hexdigest()
    except FileNotFoundError:
        return None


def stored_scheme_md5() -> str | None:
    """Read the last known scheme MD5 from app_state, or None."""
    try:
        return (APP_STATE / "scheme.md5").read_text(encoding="utf-8").strip()
    except FileNotFoundError:
        return None


def save_scheme_md5(md5: str) -> None:
    """Persist the scheme.json MD5 after a full generate."""
    APP_STATE.mkdir(parents=True, exist_ok=True)
    (APP_STATE / "scheme.md5").write_text(md5, encoding="utf-8")
