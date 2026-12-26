#!/usr/bin/env python3
"""Locate and process the current Caelestia wallpaper for Telegram.

Telegram rejects theme backgrounds above 25 Mi pixels and 5 MiB per
archive, so wallpapers are downscaled, optionally blurred/darkened and
compressed to JPEG below 4 MiB.
"""

from __future__ import annotations

import io
import logging
import os
from pathlib import Path
import subprocess

from config import STATE_DIR


# Telegram Desktop rejects theme backgrounds larger than 25 Mi pixels.
# Keep a small margin to avoid version/platform edge cases.
MAX_WALLPAPER_PIXELS = 24 * 1024 * 1024

# Source image formats Pillow can decode; the output is always JPEG.
SUPPORTED_WALLPAPER_SUFFIXES = {
    ".jpg", ".jpeg", ".png", ".webp", ".avif", ".bmp", ".tif", ".tiff",
}


def get_wallpaper() -> Path:
    # Query Caelestia first: systemd's imported environment can retain an older
    # WALLPAPER_PATH between events. The CLI reports the current wallpaper.
    candidates = []
    try:
        result = subprocess.run(
            ["caelestia", "shell", "wallpaper", "get"],
            check=True, capture_output=True, text=True, timeout=10,
        )
        candidates.extend(Path(line.strip()).expanduser()
                          for line in result.stdout.splitlines() if line.strip())
    except (FileNotFoundError, subprocess.SubprocessError):
        pass

    env_path = os.environ.get("WALLPAPER_PATH", "").strip()
    if env_path:
        candidates.append(Path(env_path).expanduser())

    # Legacy state-file fallback, if present in this Caelestia build.
    for state_file in (
        STATE_DIR / "caelestia/wallpaper/path.txt",
        STATE_DIR / "caelestia/wallpaper_path.txt",
    ):
        try:
            value = state_file.read_text(encoding="utf-8").strip()
            if value:
                candidates.append(Path(value).expanduser())
        except OSError:
            continue

    for path in candidates:
        try:
            resolved = path.resolve(strict=True)
            if resolved.is_file():
                return resolved
        except OSError:
            continue
    raise FileNotFoundError(
        "Could not resolve the current Caelestia wallpaper. "
        "Check `caelestia shell wallpaper get` and WALLPAPER_PATH."
    )



def process_wallpaper(
    wallpaper: Path | None,
    settings: dict,
) -> tuple[str, bytes | None]:
    """
    Process and compress the current wallpaper for Telegram.

    Always exports JPEG to keep the theme archive small. If processing is
    disabled, no wallpaper is added and no source image is required.
    """
    enabled = settings.get("enabled", False)

    if not isinstance(enabled, bool):
        raise ValueError("background.enabled must be a boolean")

    if not enabled:
        return "background.jpg", None

    if wallpaper is None:
        raise ValueError("A wallpaper path is required when background processing is enabled")

    if wallpaper.suffix.lower() not in SUPPORTED_WALLPAPER_SUFFIXES:
        raise ValueError(
            "Telegram theme wallpaper must be one of: "
            + ", ".join(sorted(SUPPORTED_WALLPAPER_SUFFIXES))
            + f"; got {wallpaper.name}"
        )

    try:
        from PIL import Image, ImageEnhance, ImageFilter, ImageOps
    except ImportError as exc:
        raise RuntimeError(
            "Wallpaper processing requires Pillow. "
            "Install it with: sudo pacman -S python-pillow"
        ) from exc

    try:
        blur_radius = float(settings.get("blur_radius", 12.0))
        brightness = float(settings.get("brightness", 0.72))
    except (TypeError, ValueError) as exc:
        raise ValueError("Invalid background processing settings") from exc

    if not 0 <= blur_radius <= 100:
        raise ValueError("background.blur_radius must be between 0 and 100")

    if not 0 <= brightness <= 2:
        raise ValueError("background.brightness must be between 0 and 2")

    with Image.open(wallpaper) as source:
        image = ImageOps.exif_transpose(source).convert("RGB")

    # Telegram validates pixel area independently of the compressed file size.
    # A small JPEG can still be rejected when its dimensions are too large.
    pixel_count = image.width * image.height
    if pixel_count > MAX_WALLPAPER_PIXELS:
        scale = (MAX_WALLPAPER_PIXELS / pixel_count) ** 0.5
        width = max(1, int(image.width * scale))
        height = max(1, int(image.height * scale))
        while width * height > MAX_WALLPAPER_PIXELS:
            if width >= height:
                width -= 1
            else:
                height -= 1

        original_width, original_height = image.size
        image = image.resize(
            (width, height),
            Image.Resampling.LANCZOS,
        )
        # The blur radius is specified for the wallpaper as displayed; scale
        # it by the same factor so the blur keeps its intended strength
        # after downsampling.
        blur_radius *= min(width / original_width, height / original_height)
        logging.info(
            "Wallpaper resized for Telegram pixel limit: %dx%d -> %dx%d",
            original_width,
            original_height,
            width,
            height,
        )

    if blur_radius > 0:
        image = image.filter(ImageFilter.GaussianBlur(radius=blur_radius))

    if brightness != 1.0:
        image = ImageEnhance.Brightness(image).enhance(brightness)

    # Keep the wallpaper below 4 MiB to leave room for colors and ZIP metadata.
    target_size = 4 * 1024 * 1024
    minimum_dimension = 480
    qualities = range(90, 20, -5)
    candidate = image
    smallest_size = 0

    while True:
        for quality in qualities:
            buffer = io.BytesIO()
            candidate.save(
                buffer,
                format="JPEG",
                quality=quality,
                optimize=True,
                progressive=True,
            )
            image_data = buffer.getvalue()
            smallest_size = len(image_data)

            if smallest_size <= target_size:
                logging.info(
                    "Processed wallpaper: %dx%d, quality=%d, "
                    "size=%.2f MiB, blur=%.1f, brightness=%.2f",
                    candidate.width,
                    candidate.height,
                    quality,
                    smallest_size / (1024 * 1024),
                    blur_radius,
                    brightness,
                )
                return "background.jpg", image_data

        longest_side = max(candidate.size)
        if longest_side <= minimum_dimension:
            break

        scale = 0.85
        new_width = max(1, round(candidate.width * scale))
        new_height = max(1, round(candidate.height * scale))

        if max(new_width, new_height) < minimum_dimension:
            ratio = minimum_dimension / longest_side
            new_width = max(1, round(candidate.width * ratio))
            new_height = max(1, round(candidate.height * ratio))

        candidate = candidate.resize(
            (new_width, new_height),
            Image.Resampling.LANCZOS,
        )

    raise RuntimeError(
        "Unable to compress wallpaper below 4 MiB, even at the minimum "
        f"resolution ({candidate.width}x{candidate.height}) and quality 25. "
        f"Smallest result: {smallest_size / (1024 * 1024):.2f} MiB."
    )


