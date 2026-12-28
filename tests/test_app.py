from __future__ import annotations

import fcntl
import hashlib
import importlib.util
import io
import json
import re
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import zipfile
from pathlib import Path
from unittest import mock

SRC_DIR = Path(__file__).resolve().parents[1] / "src"
sys.path.insert(0, str(SRC_DIR))

import color_map  # noqa: E402
import config  # noqa: E402
import state  # noqa: E402
import wallpaper  # noqa: E402

APP_PATH = SRC_DIR / "app.py"
COLOR_MAP_PATH = SRC_DIR / "color_map.py"
SPEC = importlib.util.spec_from_file_location("caelestia_telegram_theme_app", APP_PATH)
assert SPEC is not None and SPEC.loader is not None
app = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(app)


def jpeg_bytes() -> bytes:
    """Real, decodable JPEG bytes for archive fixtures.

    The pre-replacement archive validator and the ``status`` diagnostics
    decode the bundled wallpaper, so fixtures simulating a successful
    wallpaper step must contain an actual image rather than placeholder
    bytes.
    """
    from PIL import Image

    buf = io.BytesIO()
    Image.new("RGB", (4, 4), (10, 20, 30)).save(buf, "JPEG")
    return buf.getvalue()


def corrupt_deflate_stream(path: Path) -> None:
    """Damage the DEFLATE stream of the first member of the ZIP at ``path``.

    The ZIP structure (local header, sizes, central directory) stays
    intact, but the first byte of the compressed stream becomes 0xFF
    (BFINAL=1, BTYPE=0b11 — a reserved block type), so decompression
    fails deterministically with ``zlib.error: invalid block type`` —
    a different failure path than a CRC mismatch, which ``testzip()``
    reports as a bad member name.
    """
    import struct

    data = bytearray(Path(path).read_bytes())
    sig = data.find(b"PK\x03\x04")
    assert sig >= 0, "no local file header found"
    name_len, extra_len = struct.unpack("<HH", data[sig + 26 : sig + 30])
    data[sig + 30 + name_len + extra_len] = 0xFF
    Path(path).write_bytes(bytes(data))


def complete_scheme() -> dict:
    roles = {
        role
        for role_pair in color_map.COLOR_MAP.values()
        for role in role_pair
    }
    return {
        "name": "test",
        "flavour": "default",
        "mode": "dark",
        "variant": "tonalspot",
        "colours": {role: "#123456" for role in roles},
    }


class ColorMapTests(unittest.TestCase):
    def test_color_map_has_no_duplicate_keys(self) -> None:
        # Python dicts discard duplicate literals at import time, so inspect
        # the source as well as the loaded mapping.
        source = COLOR_MAP_PATH.read_text(encoding="utf-8")
        start = source.index("COLOR_MAP = {")
        end = source.index("\n}", start)
        block = source[start:end]
        import re

        keys = re.findall(r'^\s*"([^"]+)"\s*:', block, flags=re.MULTILINE)
        self.assertEqual(len(keys), len(set(keys)))
        self.assertEqual(len(color_map.COLOR_MAP), len(keys))

    def test_make_colors_emits_every_mapped_key(self) -> None:
        generated = app.make_colors(complete_scheme())
        color_lines = [
            line for line in generated.splitlines()
            if line and not line.startswith("//")
        ]
        self.assertEqual(len(color_lines), len(color_map.COLOR_MAP))
        self.assertIn("boxTextFgGood: #123456;", generated)

    def test_make_colors_rejects_missing_fallback_roles(self) -> None:
        scheme = complete_scheme()
        scheme["colours"].pop("surfaceContainerLow")
        scheme["colours"].pop("surfaceContainer")
        with self.assertRaisesRegex(ValueError, "windowBg"):
            app.make_colors(scheme)

    def test_make_colors_rejects_invalid_hex(self) -> None:
        scheme = complete_scheme()
        scheme["colours"]["surfaceContainerLow"] = "not-a-colour"
        with self.assertRaisesRegex(ValueError, "Invalid HEX"):
            app.make_colors(scheme)

    def test_normalize_color_drops_alpha_channel(self) -> None:
        # Telegram theme files only support opaque #rrggbb values; an
        # 8-digit RGBA hex from the scheme must not leak alpha into output.
        self.assertEqual(color_map.normalize_color("#AABBCCDD", "primary"), "#aabbcc")
        self.assertEqual(color_map.normalize_color("aabbccdd", "primary"), "#aabbcc")

    def test_normalize_color_rejects_malformed_values(self) -> None:
        for bad in (None, 42, "#abc", "#12345", "#1234567", "#gggggg"):
            with self.subTest(value=bad):
                with self.assertRaises(ValueError):
                    color_map.normalize_color(bad, "primary")

    def test_peer_name_colors_use_eight_distinct_accents(self) -> None:
        expected = ("blue", "mauve", "green", "peach", "red", "sky", "teal", "lavender")
        for index, accent in enumerate(expected, start=1):
            with self.subTest(peer=index):
                self.assertEqual(
                    color_map.COLOR_MAP[f"historyPeer{index}NameFg"],
                    (accent, "primary"),
                )
                self.assertEqual(
                    color_map.COLOR_MAP[f"historyPeer{index}NameFgSelected"],
                    (accent, "primary"),
                )

    def test_peer_names_get_distinct_colors_when_accents_differ(self) -> None:
        scheme = complete_scheme()
        scheme["colours"].update(
            {
                "blue": "#8aadf4",
                "mauve": "#c6a0f6",
                "green": "#a6da95",
                "peach": "#f5a97f",
                "red": "#ed8796",
                "sky": "#91d7e3",
                "teal": "#8bd5ca",
                "lavender": "#b4befe",
            }
        )
        generated = app.make_colors(scheme)
        name_colors = {
            line.split(":")[0]: line.split(": ")[1]
            for line in generated.splitlines()
            if line.startswith("historyPeer")
            and line.endswith(";")
            and "NameFg:" in line
            and "Selected" not in line
        }
        self.assertEqual(len(name_colors), 8)
        self.assertEqual(len(set(name_colors.values())), 8)

    def test_peer_names_fall_back_to_primary_without_accents(self) -> None:
        scheme = complete_scheme()
        for accent in (
            "blue", "mauve", "green", "peach", "red", "sky", "teal", "lavender",
        ):
            scheme["colours"].pop(accent, None)
        generated = app.make_colors(scheme)
        self.assertIn("historyPeer1NameFg: #123456;", generated)
        self.assertIn("historyPeer8NameFgSelected: #123456;", generated)

    def test_userpic_placeholder_keys_are_present(self) -> None:
        # historyPeer*UserpicBg/Bg2 paint the initials placeholder avatars
        # (EmptyUserpic), not photo avatars; they must always be emitted.
        for index in range(1, 9):
            for suffix in ("UserpicBg", "UserpicBg2"):
                with self.subTest(key=f"historyPeer{index}{suffix}"):
                    self.assertIn(
                        f"historyPeer{index}{suffix}", color_map.COLOR_MAP
                    )
        self.assertIn("historyPeerUserpicFg", color_map.COLOR_MAP)

    def test_generated_theme_contains_userpic_placeholder_keys(self) -> None:
        generated = app.make_colors(complete_scheme())
        for index in range(1, 9):
            for suffix in ("UserpicBg", "UserpicBg2"):
                with self.subTest(key=f"historyPeer{index}{suffix}"):
                    pattern = re.compile(
                        rf"^historyPeer{index}{suffix}: #[0-9a-f]{{6}};$",
                        re.MULTILINE,
                    )
                    self.assertIsNotNone(pattern.search(generated))

    def test_msg_select_overlay_keeps_alpha_channel(self) -> None:
        # Telegram parses 8-digit hex as RRGGBBAA (last two digits are the
        # alpha channel). The selection overlay must stay semi-transparent
        # so the selected image remains visible underneath.
        scheme = complete_scheme()
        scheme["colours"]["primaryContainer"] = "#285965"
        generated = app.make_colors(scheme)
        line = next(
            line for line in generated.splitlines()
            if line.startswith("msgSelectOverlay:")
        )
        value = line.split(": ")[1].rstrip(";")
        self.assertRegex(value, r"^#[0-9a-f]{8}$")
        # RGB comes from the Caelestia role, alpha is the fixed overlay value.
        self.assertEqual(value[:7], "#285965")
        self.assertEqual(value[-2:], "4c")
        # Alpha must not be fully opaque (0xff = 255).
        self.assertNotEqual(value[-2:], "ff")

    def test_msg_select_overlay_fallback_keeps_alpha(self) -> None:
        scheme = complete_scheme()
        scheme["colours"].pop("primaryContainer")
        scheme["colours"]["secondaryContainer"] = "#abcdef"
        generated = app.make_colors(scheme)
        self.assertIn("msgSelectOverlay: #abcdef4c;", generated)

    def test_sticker_and_overview_overlays_keep_alpha_channel(self) -> None:
        # Selected stickers (msgStickerOverlay) and the shared-files row
        # fill (overviewPhotoSelectOverlay) are translucent overlays in
        # stock Telegram (#358cd47f and #40ace333): painted opaque they
        # would hide the sticker/row underneath, exactly like the photo
        # selection overlay did.  Each keeps its Caelestia RGB and only
        # appends the stock alpha channel.
        scheme = complete_scheme()
        scheme["colours"]["primaryContainer"] = "#285965"
        generated = app.make_colors(scheme)
        values = {
            line.split(":")[0]: line.split(": ")[1].rstrip(";")
            for line in generated.splitlines()
            if line and not line.startswith("//")
        }
        self.assertRegex(values["msgStickerOverlay"], r"^#[0-9a-f]{8}$")
        self.assertEqual(values["msgStickerOverlay"][:7], "#285965")
        self.assertEqual(values["msgStickerOverlay"][-2:], "7f")
        self.assertRegex(values["overviewPhotoSelectOverlay"], r"^#[0-9a-f]{8}$")
        self.assertEqual(values["overviewPhotoSelectOverlay"][-2:], "33")

    def test_only_overlay_keys_get_alpha(self) -> None:
        # Only the three translucent-overlay keys may carry an alpha
        # channel; every other theme colour must stay opaque 6-digit hex.
        expected_alphas = {
            "msgSelectOverlay": "4c",
            "msgStickerOverlay": "7f",
            "overviewPhotoSelectOverlay": "33",
        }
        generated = app.make_colors(complete_scheme())
        seen_overlays = set()
        for line in generated.splitlines():
            if not line or line.startswith("//"):
                continue
            key, value = line.split(": ")
            if key in expected_alphas:
                seen_overlays.add(key)
                self.assertRegex(value, r"^#[0-9a-f]{8};$")
                self.assertEqual(value[-3:-1], expected_alphas[key])
            else:
                self.assertRegex(value, r"^#[0-9a-f]{6};$")
        self.assertEqual(seen_overlays, set(expected_alphas))


class SchemeChecksumTests(unittest.TestCase):
    def test_checksum_uses_configured_scheme_file(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            scheme_path = Path(directory) / "scheme.json"
            contents = b'{"colours":{"primary":"#123456"}}'
            scheme_path.write_bytes(contents)
            with mock.patch.object(
                state, "load_config", return_value={"scheme_file": str(scheme_path)}
            ):
                self.assertEqual(
                    state.scheme_md5(),
                    hashlib.md5(contents).hexdigest(),
                )

    def test_checksum_returns_none_when_scheme_is_missing(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            scheme_path = Path(directory) / "missing.json"
            with mock.patch.object(
                state, "load_config", return_value={"scheme_file": str(scheme_path)}
            ):
                self.assertIsNone(state.scheme_md5())


class StatusLinesTests(unittest.TestCase):
    def _config(self, directory: Path, *, enabled: bool = True) -> dict:
        return {
            "scheme_file": str(directory / "scheme.json"),
            "output_file": str(directory / "current.tdesktop-theme"),
            "telegram_binary": "telegram-desktop",
            "background": {
                "enabled": enabled,
                "blur_radius": 6.7,
                "brightness": 0.67,
            },
        }

    def _lines(self, cfg: dict, *, pids=None, current="abc123", stored="abc123") -> list[str]:
        with (
            mock.patch.object(app, "load_config", return_value=cfg),
            mock.patch.object(app, "telegram_pids", return_value=pids),
            mock.patch.object(app, "scheme_md5", return_value=current),
            mock.patch.object(app, "stored_scheme_md5", return_value=stored),
        ):
            return app.status_lines()

    def _write_archive(
        self,
        path: Path,
        *,
        colors: bool = True,
        background: bool = False,
        corrupt_background: bool = False,
    ) -> None:
        with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            if colors:
                archive.writestr("colors.tdesktop-theme", "layerColors {}")
            if background:
                # status verifies that the bundled wallpaper decodes, so
                # the healthy fixture must carry a real JPEG.
                payload = (
                    b"\xff\xd8fake-jpeg-bytes" if corrupt_background
                    else jpeg_bytes()
                )
                archive.writestr("background.jpg", payload)

    def test_status_reports_scheme_and_uptodate_checksum(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            scheme = {
                "name": "dynamic",
                "flavour": "default",
                "mode": "dark",
                "variant": "tonalspot",
            }
            (root / "scheme.json").write_text(json.dumps(scheme), encoding="utf-8")
            lines = self._lines(self._config(root), pids=[4242])
            joined = "\n".join(lines)
            self.assertIn("Telegram running: yes (4242)", joined)
            self.assertIn("Telegram binary: telegram-desktop", joined)
            # No archive exists yet: the wallpaper line must not claim
            # "bundled" based on config alone.
            self.assertIn(
                "Wallpaper: enabled in config (blur=6.7, brightness=0.67); "
                "archive not generated yet",
                joined,
            )
            self.assertIn("Scheme: dynamic (default, dark, tonalspot)", joined)
            self.assertIn("Scheme checksum: up to date", joined)
            self.assertIn("not generated yet", joined)
            self.assertTrue(any(line.startswith("Output: ") for line in lines))

    def test_status_reports_bundled_when_archive_really_has_wallpaper(self) -> None:
        # A structurally valid archive whose wallpaper is a real,
        # decodable JPEG: the healthy "bundled" report (no caveats).
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            archive_path = root / "current.tdesktop-theme"
            self._write_archive(archive_path, background=True)
            lines = self._lines(self._config(root))
            joined = "\n".join(lines)
            self.assertIn(
                "Wallpaper: bundled (blur=6.7, brightness=0.67)", joined
            )
            # The healthy case must not carry any of the caveat wording.
            self.assertNotIn("damaged", joined)
            self.assertNotIn("not verified", joined)

    def test_status_reports_damaged_wallpaper_image(self) -> None:
        # A valid ZIP whose background.jpg is not a decodable image must
        # not be reported as a healthy bundled wallpaper.
        payload = jpeg_bytes()
        for name, bad_bytes in (
            ("unrecognised", b"\xff\xd8fake-jpeg-bytes"),
            ("truncated", payload[: len(payload) // 2]),
        ):
            with self.subTest(image=name):
                with tempfile.TemporaryDirectory() as directory:
                    root = Path(directory)
                    archive_path = root / "current.tdesktop-theme"
                    with zipfile.ZipFile(
                        archive_path, "w", compression=zipfile.ZIP_DEFLATED
                    ) as archive:
                        archive.writestr(
                            "colors.tdesktop-theme", "layerColors {}"
                        )
                        archive.writestr("background.jpg", bad_bytes)
                    lines = self._lines(self._config(root))
                    joined = "\n".join(lines)
                    self.assertIn(
                        "bundled (blur=6.7, brightness=0.67) but the "
                        "wallpaper image is damaged or not recognised",
                        joined,
                    )
                    self.assertIn("regenerate the theme", joined)

    def test_status_does_not_claim_valid_image_without_pillow(self) -> None:
        # Without Pillow the decode check cannot run: status must say so
        # explicitly instead of claiming the image is fine.  Masking the
        # PIL module makes the real ``from PIL import Image`` path raise
        # ImportError, exercising the genuine "check skipped" branch.
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            archive_path = root / "current.tdesktop-theme"
            self._write_archive(archive_path, background=True)
            with mock.patch.dict(sys.modules, {"PIL": None}):
                lines = self._lines(self._config(root))
        joined = "\n".join(lines)
        self.assertIn(
            "bundled (blur=6.7, brightness=0.67); image decoding not "
            "verified (Pillow is not installed)",
            joined,
        )

    def test_status_reports_missing_wallpaper_in_enabled_archive(self) -> None:
        # Config says the wallpaper should be bundled, but the archive
        # only carries colors (e.g. the last generation degraded).
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self._write_archive(root / "current.tdesktop-theme", background=False)
            lines = self._lines(self._config(root))
            joined = "\n".join(lines)
            self.assertIn("Wallpaper: enabled in config", joined)
            self.assertIn("missing from the archive", joined)
            self.assertNotIn("bundled (", joined)

    def test_status_reports_stale_wallpaper_in_disabled_archive(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self._write_archive(root / "current.tdesktop-theme", background=True)
            lines = self._lines(self._config(root, enabled=False))
            joined = "\n".join(lines)
            self.assertIn("disabled in config", joined)
            self.assertIn("stale", joined)

    def test_status_reports_corrupted_archive_without_traceback(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            archive_path = root / "current.tdesktop-theme"
            archive_path.write_bytes(b"PK\x03\x04garbage-not-a-real-zip")
            lines = self._lines(self._config(root))
            self.assertIn("corrupted", "\n".join(lines))

    def test_status_reports_deflate_corruption_without_traceback(self) -> None:
        # A structurally valid ZIP whose DEFLATE stream is damaged:
        # testzip() raises zlib.error while decompressing (neither a
        # BadZipFile nor an OSError), so status must report the damage
        # as a plain diagnostic line and never raise.
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            archive_path = root / "current.tdesktop-theme"
            self._write_archive(archive_path, background=True)
            corrupt_deflate_stream(archive_path)
            lines = self._lines(self._config(root))
        joined = "\n".join(lines)
        self.assertIn("corrupted (damaged compressed data)", joined)
        self.assertIn("regenerate the theme", joined)

    def test_status_reports_archive_missing_colors_file(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            archive_path = root / "current.tdesktop-theme"
            # A valid ZIP without the mandatory colors file.
            with zipfile.ZipFile(archive_path, "w") as archive:
                archive.writestr("notes.txt", "wrong content")
            lines = self._lines(self._config(root, enabled=False))
            self.assertIn("invalid (missing colors.tdesktop-theme)", "\n".join(lines))

    def test_status_does_not_modify_the_archive(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            archive_path = root / "current.tdesktop-theme"
            self._write_archive(archive_path, background=True)
            before = (archive_path.stat().st_mtime_ns, archive_path.read_bytes())
            self._lines(self._config(root))
            after = (archive_path.stat().st_mtime_ns, archive_path.read_bytes())
            self.assertEqual(before, after)

    def test_status_flags_changed_checksum(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "scheme.json").write_text(
                json.dumps({"name": "n", "flavour": "f", "mode": "m", "variant": "v"}),
                encoding="utf-8",
            )
            lines = self._lines(self._config(root), current="abc123", stored="999999")
            self.assertIn("Scheme checksum: changed since the last generation", "\n".join(lines))

    def test_status_handles_missing_scheme_and_disabled_wallpaper(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            lines = self._lines(
                self._config(root, enabled=False), pids=None, current=None, stored=None
            )
            joined = "\n".join(lines)
            self.assertIn("Scheme: scheme file not found", joined)
            self.assertIn("Scheme checksum: scheme file not found", joined)
            self.assertIn("Wallpaper: not bundled", joined)
            self.assertIn("Telegram running: no", joined)

    def test_status_reports_stored_checksum_missing(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "scheme.json").write_text("{}", encoding="utf-8")
            lines = self._lines(self._config(root), stored=None)
            self.assertIn(
                "Scheme checksum: not stored yet (theme never generated)",
                "\n".join(lines),
            )


class ConfigureFlagTests(unittest.TestCase):
    def _base_config(self, *, enabled: bool = True) -> dict:
        return {
            "scheme_file": "/tmp/scheme.json",
            "output_file": "/tmp/out.tdesktop-theme",
            "telegram_binary": "telegram-desktop",
            "restart_timeout_seconds": 30.0,
            "background": {
                "enabled": enabled,
                "blur_radius": 6.7,
                "brightness": 0.67,
            },
        }

    def _run_configure(self, root: Path, config: dict, **kwargs) -> tuple[dict, mock.Mock]:
        config_file = root / "config.json"
        with (
            mock.patch.object(app, "load_config", return_value=config),
            mock.patch.object(app, "CONFIG_FILE", config_file),
            mock.patch.object(app, "trigger") as trigger,
            mock.patch("builtins.input", side_effect=AssertionError("interactive prompt")),
        ):
            app.configure(**kwargs)
        return json.loads(config_file.read_text(encoding="utf-8")), trigger

    def test_wallpaper_flag_disables_wallpaper_and_skips_rebuild(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            saved, trigger = self._run_configure(
                root, self._base_config(), wallpaper=False, rebuild=False
            )
            self.assertFalse(saved["background"]["enabled"])
            self.assertEqual(saved["background"]["blur_radius"], 6.7)
            trigger.assert_not_called()

    def test_blur_and_brightness_flags_are_saved(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            saved, _ = self._run_configure(
                root, self._base_config(), blur=12.5, brightness=0.4, rebuild=False
            )
            self.assertTrue(saved["background"]["enabled"])
            self.assertEqual(saved["background"]["blur_radius"], 12.5)
            self.assertEqual(saved["background"]["brightness"], 0.4)

    def test_processing_flags_ignored_when_wallpaper_disabled(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            saved, _ = self._run_configure(
                root,
                self._base_config(),
                wallpaper=False,
                blur=50,
                brightness=1.5,
                rebuild=False,
            )
            self.assertFalse(saved["background"]["enabled"])
            self.assertEqual(saved["background"]["blur_radius"], 6.7)
            self.assertEqual(saved["background"]["brightness"], 0.67)

    def test_out_of_range_values_are_rejected(self) -> None:
        cases = [{"blur": 200}, {"blur": -1}, {"brightness": 3}, {"brightness": -0.5}]
        for kwargs in cases:
            with self.subTest(kwargs=kwargs):
                with self.assertRaises(ValueError):
                    app.configure(**kwargs)

    def test_flags_request_rebuild_by_default(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            _, trigger = self._run_configure(root, self._base_config(), wallpaper=False)
            trigger.assert_called_once()

    def test_no_rebuild_without_flags_is_non_interactive(self) -> None:
        # --no-rebuild on its own must not prompt: _run_configure patches
        # builtins.input to raise, so any prompt would fail this test.
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            saved, trigger = self._run_configure(
                root, self._base_config(), rebuild=False
            )
            self.assertTrue(saved["background"]["enabled"])
            self.assertEqual(saved["background"]["blur_radius"], 6.7)
            trigger.assert_not_called()

class ConfigValidationTests(unittest.TestCase):
    def _load(self, directory: Path, payload: dict) -> dict:
        path = directory / "config.json"
        path.write_text(__import__("json").dumps(payload), encoding="utf-8")
        with mock.patch.object(config, "CONFIG_FILE", path):
            return config.load_config()

    def test_valid_config_is_accepted_and_numbers_normalised(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            cfg = self._load(
                Path(directory),
                {
                    "scheme_file": "/tmp/scheme.json",
                    "output_file": "/tmp/out.tdesktop-theme",
                    "telegram_binary": "/usr/bin/Telegram",
                    "restart_timeout_seconds": 30,
                    "background": {"enabled": False, "blur_radius": 0, "brightness": 1},
                },
            )
            self.assertEqual(cfg["restart_timeout_seconds"], 30.0)
            self.assertEqual(cfg["background"]["blur_radius"], 0.0)
            self.assertEqual(cfg["background"]["brightness"], 1.0)
            self.assertFalse(cfg["background"]["enabled"])

    def test_invalid_types_are_rejected(self) -> None:
        cases = [
            {"scheme_file": 42},
            {"output_file": ""},
            {"telegram_binary": None},
            {"restart_timeout_seconds": "30"},
            {"restart_timeout_seconds": True},
            {"background": {"enabled": "yes"}},
            {"background": {"blur_radius": "12"}},
            {"background": {"brightness": None}},
        ]
        for payload in cases:
            with self.subTest(payload=payload):
                with tempfile.TemporaryDirectory() as directory:
                    with self.assertRaises(ValueError):
                        self._load(Path(directory), payload)

    def test_out_of_range_values_are_rejected(self) -> None:
        cases = [
            {"restart_timeout_seconds": 0},
            {"background": {"blur_radius": 200}},
            {"background": {"brightness": 3}},
            {"background": {"brightness": -0.5}},
        ]
        for payload in cases:
            with self.subTest(payload=payload):
                with tempfile.TemporaryDirectory() as directory:
                    with self.assertRaises(ValueError):
                        self._load(Path(directory), payload)

    def test_missing_config_file_falls_back_to_defaults(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            missing = Path(directory) / "absent.json"
            with mock.patch.object(config, "CONFIG_FILE", missing):
                cfg = config.load_config()
            self.assertTrue(cfg["background"]["enabled"])
            self.assertEqual(cfg["background"]["blur_radius"], 12.0)


class ArchiveGenerationTests(unittest.TestCase):
    def test_generate_writes_archive_and_saves_exact_scheme_checksum(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            scheme_path = root / "scheme.json"
            scheme_bytes = __import__("json").dumps(
                complete_scheme()
            ).encode("utf-8")
            scheme_path.write_bytes(scheme_bytes)
            output_path = root / "current.tdesktop-theme"
            config = {
                "scheme_file": str(scheme_path),
                "output_file": str(output_path),
                "background": {"enabled": False},
            }
            saved_checksums: list[str] = []

            with (
                mock.patch.object(app, "load_config", return_value=config),
                mock.patch.object(app, "get_wallpaper") as get_wallpaper,
                mock.patch.object(
                    app, "save_scheme_md5", side_effect=saved_checksums.append
                ),
                mock.patch.object(app, "LOCK_FILE", root / "lock"),
                mock.patch.object(
                    app, "GENERATE_LOCK_FILE", root / "generate.lock"
                ),
            ):
                result = app.generate()

            get_wallpaper.assert_not_called()
            self.assertEqual(result, output_path)
            self.assertTrue(output_path.is_file())
            self.assertEqual(
                saved_checksums,
                [hashlib.md5(scheme_bytes).hexdigest()],
            )
            with zipfile.ZipFile(output_path) as archive:
                self.assertEqual(archive.namelist(), ["colors.tdesktop-theme"])
                self.assertIsNone(archive.testzip())

    def test_bg_only_generate_falls_back_to_full_when_archive_is_missing(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            scheme_path = root / "scheme.json"
            scheme_path.write_bytes(
                __import__("json").dumps(complete_scheme()).encode("utf-8")
            )
            output_path = root / "current.tdesktop-theme"
            config = {
                "scheme_file": str(scheme_path),
                "output_file": str(output_path),
                "background": {"enabled": False},
            }

            with (
                mock.patch.object(app, "load_config", return_value=config),
                mock.patch.object(app, "get_wallpaper") as get_wallpaper,
                mock.patch.object(app, "save_scheme_md5"),
                mock.patch.object(app, "LOCK_FILE", root / "lock"),
                mock.patch.object(
                    app, "GENERATE_LOCK_FILE", root / "generate.lock"
                ),
            ):
                result = app.generate(mode="bg-only")

            # No exception: the missing archive triggers a full generation.
            self.assertEqual(result, output_path)
            self.assertTrue(output_path.is_file())
            get_wallpaper.assert_not_called()
            with zipfile.ZipFile(output_path) as archive:
                self.assertEqual(archive.namelist(), ["colors.tdesktop-theme"])
                self.assertIsNone(archive.testzip())

    def test_generate_degrades_to_colors_when_wallpaper_processing_fails(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            scheme_path = root / "scheme.json"
            scheme_path.write_bytes(
                __import__("json").dumps(complete_scheme()).encode("utf-8")
            )
            output_path = root / "current.tdesktop-theme"
            config = {
                "scheme_file": str(scheme_path),
                "output_file": str(output_path),
                "background": {"enabled": True},
            }

            with (
                mock.patch.object(app, "load_config", return_value=config),
                mock.patch.object(
                    app, "get_wallpaper", return_value=root / "wallpaper.png"
                ),
                mock.patch.object(
                    app, "process_wallpaper",
                    side_effect=RuntimeError("corrupt wallpaper"),
                ),
                mock.patch.object(app, "save_scheme_md5"),
                mock.patch.object(app, "LOCK_FILE", root / "lock"),
                mock.patch.object(
                    app, "GENERATE_LOCK_FILE", root / "generate.lock"
                ),
            ):
                result = app.generate()

            # Colors must still be generated when the wallpaper step fails.
            self.assertEqual(result, output_path)
            with zipfile.ZipFile(output_path) as archive:
                self.assertEqual(archive.namelist(), ["colors.tdesktop-theme"])
                self.assertIsNone(archive.testzip())

    def test_generate_degrades_to_colors_when_wallpaper_lookup_fails(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            scheme_path = root / "scheme.json"
            scheme_path.write_bytes(json.dumps(complete_scheme()).encode("utf-8"))
            output_path = root / "current.tdesktop-theme"
            config = {
                "scheme_file": str(scheme_path),
                "output_file": str(output_path),
                "background": {"enabled": True},
            }

            with (
                mock.patch.object(app, "load_config", return_value=config),
                mock.patch.object(
                    app, "get_wallpaper",
                    side_effect=FileNotFoundError("no wallpaper found"),
                ),
                mock.patch.object(app, "save_scheme_md5"),
                mock.patch.object(app, "LOCK_FILE", root / "lock"),
                mock.patch.object(
                    app, "GENERATE_LOCK_FILE", root / "generate.lock"
                ),
            ):
                result = app.generate()

            # A failed wallpaper lookup must not block colors-only generation.
            self.assertEqual(result, output_path)
            with zipfile.ZipFile(output_path) as archive:
                self.assertEqual(archive.namelist(), ["colors.tdesktop-theme"])
                self.assertIsNone(archive.testzip())

    def test_background_rebuild_preserves_colors_and_replaces_wallpaper(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            output_path = root / "current.tdesktop-theme"
            original_colors = "windowBg: #123456;\n"
            with zipfile.ZipFile(output_path, "w") as archive:
                archive.writestr("colors.tdesktop-theme", original_colors)
                archive.writestr("background.jpg", b"old-wallpaper")

            config = {
                "output_file": str(output_path),
                "background": {"enabled": True},
            }
            with (
                mock.patch.object(app, "load_config", return_value=config),
                mock.patch.object(app, "get_wallpaper", return_value=root / "wallpaper.png"),
                mock.patch.object(
                    app, "process_wallpaper",
                    return_value=("background.jpg", jpeg_bytes()),
                ),
            ):
                app.rebuild_background()

            with zipfile.ZipFile(output_path) as archive:
                self.assertEqual(
                    archive.read("colors.tdesktop-theme").decode("utf-8"),
                    original_colors,
                )
                self.assertEqual(archive.read("background.jpg"), jpeg_bytes())
                self.assertIsNone(archive.testzip())

    def test_background_rebuild_failure_keeps_existing_archive(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            output_path = root / "current.tdesktop-theme"
            original_colors = "windowBg: #123456;\n"
            with zipfile.ZipFile(output_path, "w") as archive:
                archive.writestr("colors.tdesktop-theme", original_colors)
                archive.writestr("background.jpg", b"old-wallpaper")
            before = output_path.read_bytes()

            config = {
                "output_file": str(output_path),
                "background": {"enabled": True},
            }
            with (
                mock.patch.object(app, "load_config", return_value=config),
                mock.patch.object(
                    app, "get_wallpaper",
                    side_effect=FileNotFoundError("no wallpaper found"),
                ),
            ):
                result = app.rebuild_background()

            # The failed rebuild must leave the previous archive untouched.
            self.assertEqual(result, output_path)
            self.assertEqual(output_path.read_bytes(), before)
            with zipfile.ZipFile(output_path) as archive:
                self.assertEqual(
                    archive.read("colors.tdesktop-theme").decode("utf-8"),
                    original_colors,
                )
                self.assertEqual(archive.read("background.jpg"), b"old-wallpaper")

    def test_disabled_background_rebuild_does_not_resolve_wallpaper(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            output_path = Path(directory) / "current.tdesktop-theme"
            original_colors = "windowBg: #123456;\\n"
            with zipfile.ZipFile(output_path, "w") as archive:
                archive.writestr("colors.tdesktop-theme", original_colors)
                archive.writestr("background.jpg", b"old-wallpaper")

            config = {
                "output_file": str(output_path),
                "background": {"enabled": False},
            }
            with (
                mock.patch.object(app, "load_config", return_value=config),
                mock.patch.object(app, "get_wallpaper") as get_wallpaper,
            ):
                app.rebuild_background()

            get_wallpaper.assert_not_called()
            with zipfile.ZipFile(output_path) as archive:
                self.assertEqual(archive.namelist(), ["colors.tdesktop-theme"])
                self.assertEqual(
                    archive.read("colors.tdesktop-theme").decode("utf-8"),
                    original_colors,
                )
                self.assertIsNone(archive.testzip())

    def test_rebuild_oversized_archive_is_rejected_and_original_kept(self) -> None:
        # A rebuilt archive over the 5 MiB Telegram limit must be rejected
        # before replacement: the previous archive stays byte-identical and
        # the temporary file is cleaned up.
        import random

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            output_path = root / "current.tdesktop-theme"
            original_colors = "windowBg: #123456;\n"
            with zipfile.ZipFile(output_path, "w") as archive:
                archive.writestr("colors.tdesktop-theme", original_colors)
                archive.writestr("background.jpg", b"old-wallpaper")
            before = output_path.read_bytes()

            config = {
                "output_file": str(output_path),
                "background": {"enabled": True},
            }
            oversized = random.Random(0).randbytes(6 * 1024 * 1024)
            with (
                mock.patch.object(app, "load_config", return_value=config),
                mock.patch.object(
                    app, "get_wallpaper", return_value=root / "wallpaper.png"
                ),
                mock.patch.object(
                    app,
                    "process_wallpaper",
                    return_value=("background.jpg", oversized),
                ),
            ):
                with self.assertRaisesRegex(RuntimeError, "too large"):
                    app.rebuild_background()

            self.assertEqual(output_path.read_bytes(), before)
            self.assertEqual(
                [p.name for p in root.iterdir() if p.suffix == ".tmp"], []
            )

    def test_rebuild_invalid_wallpaper_keeps_previous_archive(self) -> None:
        # A rebuild whose wallpaper payload is not a decodable image must
        # be rejected before replacement: the last working archive stays
        # byte-identical (an invalid candidate never overwrites it).
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            output_path = root / "current.tdesktop-theme"
            original_colors = "windowBg: #123456;\n"
            with zipfile.ZipFile(output_path, "w") as archive:
                archive.writestr("colors.tdesktop-theme", original_colors)
                archive.writestr("background.jpg", jpeg_bytes())
            before = output_path.read_bytes()

            config = {
                "output_file": str(output_path),
                "background": {"enabled": True},
            }
            with (
                mock.patch.object(app, "load_config", return_value=config),
                mock.patch.object(
                    app, "get_wallpaper", return_value=root / "wallpaper.png"
                ),
                mock.patch.object(
                    app,
                    "process_wallpaper",
                    return_value=("background.jpg", b"definitely-not-jpeg"),
                ),
            ):
                with self.assertRaisesRegex(RuntimeError, "not a valid image"):
                    app.rebuild_background()

            self.assertEqual(output_path.read_bytes(), before)
            self.assertEqual(
                [p.name for p in root.iterdir() if p.suffix == ".tmp"], []
            )


class ArchiveValidationTests(unittest.TestCase):
    """Unit tests for the shared pre-replacement archive validation."""

    @staticmethod
    def _make_archive(
        path: Path,
        names: dict[str, bytes],
        size_pad: int = 0,
    ) -> None:
        with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as z:
            for name, data in names.items():
                z.writestr(name, data)
            if size_pad:
                # Incompressible padding to push the archive over the limit.
                import random

                z.writestr("padding.bin", random.Random(1).randbytes(size_pad))

    def test_valid_archive_passes(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "theme.tdesktop-theme"
            self._make_archive(
                path,
                {
                    "colors.tdesktop-theme": b"windowBg: #123456;\n",
                    "background.jpg": jpeg_bytes(),
                },
            )
            app._validate_theme_archive(path, "background.jpg")

    def test_missing_colors_entry_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "theme.tdesktop-theme"
            self._make_archive(path, {"background.jpg": b"x"})
            with self.assertRaisesRegex(RuntimeError, "missing colors"):
                app._validate_theme_archive(path, None)

    def test_missing_wallpaper_when_expected_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "theme.tdesktop-theme"
            self._make_archive(path, {"colors.tdesktop-theme": b"x"})
            with self.assertRaisesRegex(RuntimeError, "missing its wallpaper"):
                app._validate_theme_archive(path, "background.jpg")

    def test_wallpaper_present_when_disabled_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "theme.tdesktop-theme"
            self._make_archive(
                path,
                {
                    "colors.tdesktop-theme": b"x",
                    "background.jpg": b"stale",
                },
            )
            with self.assertRaisesRegex(RuntimeError, "should not be present"):
                app._validate_theme_archive(path, None)

    def test_oversized_archive_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "theme.tdesktop-theme"
            self._make_archive(
                path,
                {"colors.tdesktop-theme": b"x"},
                size_pad=6 * 1024 * 1024,
            )
            self.assertGreater(path.stat().st_size, app.MAX_ARCHIVE_SIZE)
            with self.assertRaisesRegex(RuntimeError, "too large"):
                app._validate_theme_archive(path, None)

    @staticmethod
    def _stored_archive(path: Path) -> None:
        """A small STORED archive (no compression) for byte-level surgery."""
        with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_STORED) as z:
            z.writestr("colors.tdesktop-theme", b"windowBg: #123456;\n")
            z.writestr("background.jpg", jpeg_bytes())

    def test_corrupt_member_crc_is_rejected(self) -> None:
        # A bit flip inside a STORED member corrupts its CRC: the archive
        # must never replace a working one, even though the ZIP structure
        # itself is still intact.
        import struct

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "theme.tdesktop-theme"
            self._stored_archive(path)
            data = bytearray(path.read_bytes())
            with zipfile.ZipFile(io.BytesIO(bytes(data))) as z:
                info = z.getinfo("background.jpg")
            base = info.header_offset
            name_len, extra_len = struct.unpack("<HH", data[base + 26:base + 30])
            data_start = base + 30 + name_len + extra_len
            data[data_start + 3] ^= 0xFF
            path.write_bytes(bytes(data))

            with self.assertRaisesRegex(RuntimeError, "failed validation"):
                app._validate_theme_archive(path, "background.jpg")

    def test_deflate_corruption_is_rejected_as_runtime_error(self) -> None:
        # A damaged DEFLATE stream makes testzip() raise zlib.error (not
        # BadZipFile) while decompressing; the validator must turn it into
        # the same controlled RuntimeError as its other rejections, so the
        # previous working archive is kept and no traceback leaks.
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "theme.tdesktop-theme"
            self._make_archive(
                path,
                {
                    "colors.tdesktop-theme": b"windowBg: #123456;\n" * 100,
                    "background.jpg": jpeg_bytes(),
                },
            )
            corrupt_deflate_stream(path)
            with self.assertRaisesRegex(
                RuntimeError, "damaged compressed data"
            ):
                app._validate_theme_archive(path, "background.jpg")

    def test_unsupported_compression_method_is_rejected(self) -> None:
        # zipfile raises NotImplementedError (not BadZipFile) when a member
        # uses a compression method it cannot decode; the validator must
        # turn that into a clean rejection instead of leaking a traceback.
        import struct

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "theme.tdesktop-theme"
            self._stored_archive(path)
            data = bytearray(path.read_bytes())
            with zipfile.ZipFile(io.BytesIO(bytes(data))) as z:
                offsets = [info.header_offset for info in z.infolist()]
            for base in offsets:
                data[base + 8:base + 10] = struct.pack("<H", 99)
            i = 0
            while True:
                i = data.find(b"PK\x01\x02", i)
                if i < 0:
                    break
                data[i + 10:i + 12] = struct.pack("<H", 99)
                i += 4
            path.write_bytes(bytes(data))

            with self.assertRaisesRegex(
                RuntimeError, "unsupported compression method"
            ):
                app._validate_theme_archive(path, "background.jpg")

    def test_invalid_wallpaper_image_is_rejected(self) -> None:
        # A well-formed ZIP whose background.jpg is not a decodable image
        # must be rejected: Telegram would ship a broken wallpaper.
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "theme.tdesktop-theme"
            self._make_archive(
                path,
                {
                    "colors.tdesktop-theme": b"windowBg: #123456;\n",
                    "background.jpg": b"not-an-image-at-all",
                },
            )
            with self.assertRaisesRegex(RuntimeError, "not a valid image"):
                app._validate_theme_archive(path, "background.jpg")

    def test_truncated_wallpaper_image_is_rejected(self) -> None:
        # A real JPEG cut in half still has a valid header but fails a
        # full decode; the validator must catch it.
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "theme.tdesktop-theme"
            payload = jpeg_bytes()
            self._make_archive(
                path,
                {
                    "colors.tdesktop-theme": b"windowBg: #123456;\n",
                    "background.jpg": payload[: len(payload) // 2],
                },
            )
            with self.assertRaisesRegex(RuntimeError, "not a valid image"):
                app._validate_theme_archive(path, "background.jpg")

    def test_colors_only_archive_passes_when_background_disabled(self) -> None:
        # The canonical background-disabled output: colors only, no
        # wallpaper member — this exact shape must validate cleanly.
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "theme.tdesktop-theme"
            self._make_archive(
                path, {"colors.tdesktop-theme": b"windowBg: #123456;\n"}
            )
            app._validate_theme_archive(path, None)

    def test_status_reports_unsupported_method_without_raising(self) -> None:
        # `status` is read-only diagnostics: an archive with an
        # unsupported compression method must produce a clear message,
        # never a traceback.
        import struct

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "theme.tdesktop-theme"
            self._stored_archive(path)
            data = bytearray(path.read_bytes())
            with zipfile.ZipFile(io.BytesIO(bytes(data))) as z:
                offsets = [info.header_offset for info in z.infolist()]
            for base in offsets:
                data[base + 8:base + 10] = struct.pack("<H", 99)
            i = 0
            while True:
                i = data.find(b"PK\x01\x02", i)
                if i < 0:
                    break
                data[i + 10:i + 12] = struct.pack("<H", 99)
                i += 4
            path.write_bytes(bytes(data))

            line = app._archive_wallpaper_status(
                path, {"enabled": True, "blur_radius": 6.7, "brightness": 0.7}
            )
        self.assertIn("unsupported compression method", line)


class WallpaperCompressionTests(unittest.TestCase):
    def test_disabled_processing_does_not_require_a_wallpaper_path(self) -> None:
        self.assertEqual(
            app.process_wallpaper(None, {"enabled": False}),
            ("background.jpg", None),
        )

    def test_oversized_pixel_area_is_reduced_for_telegram(self) -> None:
        try:
            from PIL import Image
        except ImportError:
            self.skipTest("Pillow is not installed")

        with tempfile.TemporaryDirectory() as directory:
            source_path = Path(directory) / "high-resolution.png"
            Image.new("RGB", (7042, 4699), (32, 48, 64)).save(source_path)

            filename, data = app.process_wallpaper(
                source_path,
                {"enabled": True, "blur_radius": 0, "brightness": 1},
            )

            self.assertEqual(filename, "background.jpg")
            self.assertIsNotNone(data)
            with Image.open(__import__("io").BytesIO(data)) as result:
                self.assertLessEqual(
                    result.width * result.height,
                    wallpaper.MAX_WALLPAPER_PIXELS,
                )
                self.assertLess(result.width, 7042)
                self.assertLess(result.height, 4699)
                self.assertAlmostEqual(
                    result.width / result.height,
                    7042 / 4699,
                    places=2,
                )

    def test_blur_radius_scales_with_downsampling(self) -> None:
        try:
            from PIL import Image, ImageFilter
        except ImportError:
            self.skipTest("Pillow is not installed")

        with tempfile.TemporaryDirectory() as directory:
            source_path = Path(directory) / "huge.png"
            Image.new("RGB", (7042, 4699), (32, 48, 64)).save(source_path)

            recorded: list[float] = []
            real_blur = ImageFilter.GaussianBlur

            def capture_blur(radius: float):
                recorded.append(radius)
                return real_blur(radius)

            with mock.patch.object(
                ImageFilter, "GaussianBlur", side_effect=capture_blur
            ):
                app.process_wallpaper(
                    source_path,
                    {"enabled": True, "blur_radius": 20, "brightness": 1},
                )

            self.assertEqual(len(recorded), 1)
            scale = (wallpaper.MAX_WALLPAPER_PIXELS / (7042 * 4699)) ** 0.5
            # The image was downscaled below Telegram's pixel limit, so the
            # blur radius must shrink by the same factor to keep its
            # intended strength instead of becoming relatively stronger.
            self.assertLess(recorded[0], 20)
            self.assertAlmostEqual(recorded[0], 20 * scale, delta=0.05)

    def test_supported_wallpaper_formats_decode_and_convert_to_jpeg(self) -> None:
        # Every suffix accepted by process_wallpaper must actually decode
        # with the installed Pillow and convert to JPEG. Optional codecs
        # (WEBP/AVIF/TIFF depend on the Pillow build) are skipped explicitly
        # per format instead of silently widening coverage.
        try:
            from PIL import Image
        except ImportError:
            self.skipTest("Pillow is not installed")

        import io

        candidates = (
            (".jpg", "JPEG"),
            (".jpeg", "JPEG"),
            (".png", "PNG"),
            (".webp", "WEBP"),
            (".bmp", "BMP"),
            (".tif", "TIFF"),
            (".tiff", "TIFF"),
            (".avif", "AVIF"),
        )
        self.assertEqual(
            {suffix for suffix, _ in candidates},
            set(wallpaper.SUPPORTED_WALLPAPER_SUFFIXES),
            "test does not cover every supported suffix",
        )

        with tempfile.TemporaryDirectory() as directory:
            for suffix, fmt in candidates:
                with self.subTest(fmt=fmt):
                    try:
                        Image.new("RGB", (8, 8), (1, 2, 3)).save(
                            io.BytesIO(), format=fmt
                        )
                    except Exception:
                        self.skipTest(f"this Pillow build cannot encode {fmt}")

                    source = Path(directory) / f"wallpaper{suffix}"
                    Image.new("RGB", (64, 64), (10, 20, 30)).save(
                        source, format=fmt
                    )
                    filename, data = app.process_wallpaper(
                        source,
                        {"enabled": True, "blur_radius": 0, "brightness": 1},
                    )
                    self.assertEqual(filename, "background.jpg")
                    self.assertIsNotNone(data)
                    with Image.open(io.BytesIO(data)) as result:
                        self.assertEqual(result.format, "JPEG")

    def test_unsupported_wallpaper_suffix_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "wallpaper.gif"
            source.write_bytes(b"not-an-image")
            with self.assertRaisesRegex(ValueError, "must be one of"):
                app.process_wallpaper(
                    source,
                    {"enabled": True, "blur_radius": 0, "brightness": 1},
                )

    def test_large_png_is_compressed_into_a_valid_jpeg(self) -> None:
        try:
            from PIL import Image
        except ImportError:
            self.skipTest("Pillow is not installed")

        with tempfile.TemporaryDirectory() as directory:
            source_path = Path(directory) / "large.png"
            # A high-detail image exercises the quality/resize fallback without
            # relying on an external fixture or a particular wallpaper.
            image = Image.effect_noise((3000, 2000), 100).convert("RGB")
            image.save(source_path, format="PNG")
            self.assertGreater(source_path.stat().st_size, 4 * 1024 * 1024)

            filename, data = app.process_wallpaper(
                source_path,
                {"enabled": True, "blur_radius": 0, "brightness": 1},
            )

            self.assertEqual(filename, "background.jpg")
            self.assertIsNotNone(data)
            self.assertLessEqual(len(data), 4 * 1024 * 1024)
            with Image.open(__import__("io").BytesIO(data)) as result:
                self.assertEqual(result.format, "JPEG")
                self.assertGreater(result.width, 0)
                self.assertGreater(result.height, 0)


class WallpaperIntegrationTests(unittest.TestCase):
    """End-to-end: real Pillow processes an oversized PNG through generate().

    Only the wallpaper *lookup* is mocked (the Caelestia CLI may not exist
    in CI); the processing, compression, archiving and validation are all
    real — no pre-compressed JPEG is fed into the pipeline.
    """

    def test_generate_bundles_large_wallpaper_into_valid_archive(self) -> None:
        from PIL import Image

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)

            # A detailed synthetic PNG above Telegram's pixel limit
            # (7042x4699 > 24 Mi px), built from a fine-grained tile so
            # the resampler and the JPEG compressor have real content.
            tile = Image.new("RGB", (256, 256))
            tile.putdata([
                ((x * 7 + y * 13) % 256,
                 (x * 3 + y * 29) % 256,
                 (x * 11 + y * 5) % 256)
                for y in range(256)
                for x in range(256)
            ])
            wallpaper_path = root / "wallpaper.png"
            tile.resize((7042, 4699), Image.Resampling.BILINEAR).save(
                wallpaper_path, format="PNG"
            )
            original = (
                wallpaper_path.stat().st_mtime_ns,
                wallpaper_path.stat().st_size,
            )

            scheme_path = root / "scheme.json"
            scheme_path.write_text(
                json.dumps(complete_scheme()), encoding="utf-8"
            )
            output_path = root / "current.tdesktop-theme"
            config = {
                "scheme_file": str(scheme_path),
                "output_file": str(output_path),
                "background": {
                    "enabled": True,
                    "blur_radius": 8.0,
                    "brightness": 0.9,
                },
            }

            with (
                mock.patch.object(app, "load_config", return_value=config),
                mock.patch.object(
                    app, "get_wallpaper", return_value=wallpaper_path
                ),
                mock.patch.object(app, "save_scheme_md5"),
                mock.patch.object(app, "LOCK_FILE", root / "lock"),
                mock.patch.object(
                    app, "GENERATE_LOCK_FILE", root / "generate.lock"
                ),
            ):
                result = app.generate()

            self.assertEqual(result, output_path)

            # The archive is a valid ZIP below Telegram's 5 MiB limit.
            self.assertLessEqual(
                output_path.stat().st_size, app.MAX_ARCHIVE_SIZE
            )
            with zipfile.ZipFile(output_path) as archive:
                self.assertIsNone(archive.testzip())
                names = archive.namelist()
                self.assertIn("colors.tdesktop-theme", names)
                self.assertIn("background.jpg", names)
                self.assertTrue(archive.read("colors.tdesktop-theme"))
                jpeg = archive.read("background.jpg")

            # The bundled background is a real, decodable JPEG within the
            # pixel and size limits.
            self.assertLessEqual(len(jpeg), 4 * 1024 * 1024)
            with Image.open(io.BytesIO(jpeg)) as image:
                image.load()  # force a full decode, not just the header
                self.assertEqual(image.format, "JPEG")
                self.assertLessEqual(
                    image.width * image.height,
                    wallpaper.MAX_WALLPAPER_PIXELS,
                )

            # The finished archive passes the same validation the app
            # applies before replacing a working theme.
            app._validate_theme_archive(output_path, "background.jpg")

            # The source wallpaper was not modified by the pipeline.
            self.assertEqual(
                original,
                (
                    wallpaper_path.stat().st_mtime_ns,
                    wallpaper_path.stat().st_size,
                ),
            )


class TriggerDebounceTests(unittest.TestCase):
    """Debounce: deadline marker + one self-rescheduling worker under flock.

    No real systemd and no real waiting here: subprocess.run is mocked and
    the debounce state is inspected directly from the lock file.
    """

    def _state(self, directory: Path) -> dict:
        text = (Path(directory) / "lock").read_text(encoding="utf-8").strip()
        return json.loads(text) if text else {}

    def _write_state(self, directory: Path, state: dict) -> None:
        (Path(directory) / "lock").write_text(
            json.dumps(state), encoding="utf-8"
        )

    @staticmethod
    def _ok_run() -> mock.MagicMock:
        """A subprocess.run mock that reports every command as successful."""
        run = mock.MagicMock()
        run.return_value = mock.Mock(returncode=0, stderr="")
        return run

    def _run_trigger(
        self, directory: Path, *, debounce_worker: bool = False,
        run=None,
    ) -> list:
        if run is None:
            run = self._ok_run()
        with (
            mock.patch.object(app, "LOCK_FILE", Path(directory) / "lock"),
            mock.patch.object(
                app, "GENERATE_LOCK_FILE", Path(directory) / "generate.lock"
            ),
            mock.patch.object(app, "APP_STATE", Path(directory) / "state"),
            mock.patch.object(app.subprocess, "run", run),
            mock.patch.object(app, "scheme_md5", return_value="abc123"),
            mock.patch.object(app, "stored_scheme_md5", return_value="abc123"),
        ):
            app.trigger(debounce_worker=debounce_worker)
        return [call.args[0] for call in run.call_args_list]

    @staticmethod
    def _timers(commands: list) -> list:
        return [cmd for cmd in commands if cmd and cmd[0] == "systemd-run"]

    @staticmethod
    def _service_starts(commands: list) -> list:
        return [
            cmd for cmd in commands
            if "caelestia-telegram-theme.service" in cmd
        ]

    def test_first_event_schedules_exactly_one_worker(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            commands = self._run_trigger(root)
            state = self._state(root)
        timers = self._timers(commands)
        self.assertEqual(len(timers), 1)
        self.assertTrue(
            any(arg.startswith("--on-active=") for arg in timers[0]),
            "worker must be scheduled with systemd-run --on-active",
        )
        self.assertIn("--debounce-worker", timers[0])
        # The service itself must not start before the window has passed.
        self.assertEqual(self._service_starts(commands), [])
        self.assertGreater(state["deadline"], time.time())
        self.assertEqual(state["worker"], state["deadline"])

    def test_burst_of_events_keeps_one_worker_and_last_deadline(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            deadlines = []
            run = self._ok_run()
            with (
                mock.patch.object(app, "LOCK_FILE", root / "lock"),
                mock.patch.object(
                    app, "GENERATE_LOCK_FILE", root / "generate.lock"
                ),
                mock.patch.object(app, "APP_STATE", root / "state"),
                mock.patch.object(app.subprocess, "run", run),
                mock.patch.object(app, "scheme_md5", return_value="abc123"),
                mock.patch.object(app, "stored_scheme_md5", return_value="abc123"),
            ):
                for _ in range(5):
                    app.trigger()
                    deadlines.append(self._state(root)["deadline"])
            commands = [call.args[0] for call in run.call_args_list]
            state = self._state(root)

        # A burst must never spawn more than one pending worker: all five
        # events share a single systemd-run invocation.
        self.assertEqual(len(self._timers(commands)), 1)
        # The last event moved the deadline forward: nothing was lost.
        self.assertEqual(deadlines, sorted(deadlines))
        self.assertGreater(deadlines[-1], deadlines[0])
        self.assertGreater(state["deadline"], time.time())

    def test_worker_starts_service_once_the_window_passed(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self._write_state(
                root, {"deadline": time.time() - 1.0, "worker": time.time() - 1.0}
            )
            commands = self._run_trigger(root, debounce_worker=True)
            state = self._state(root)
        self.assertEqual(len(self._service_starts(commands)), 1)
        # The window is over: no extra timer, the deadline is consumed.
        self.assertEqual(self._timers(commands), [])
        self.assertIsNone(state["deadline"])
        self.assertIsNone(state["worker"])

    def test_worker_reschedules_when_the_deadline_was_extended(self) -> None:
        deadline = time.time() + 2.0
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self._write_state(root, {"deadline": deadline, "worker": deadline})
            commands = self._run_trigger(root, debounce_worker=True)
            state = self._state(root)
        timers = self._timers(commands)
        self.assertEqual(len(timers), 1)
        self.assertIn("--debounce-worker", timers[0])
        self.assertEqual(self._service_starts(commands), [])
        # The extended deadline survives for the replacement worker.
        self.assertEqual(state["deadline"], deadline)

    def test_worker_without_pending_deadline_does_nothing(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            commands = self._run_trigger(root, debounce_worker=True)
        self.assertEqual(self._timers(commands), [])
        self.assertEqual(self._service_starts(commands), [])

    def test_legacy_timestamp_state_is_ignored(self) -> None:
        # Leftover state from an older version: a bare timestamp, not JSON.
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "lock").write_text(str(time.time()), encoding="utf-8")
            commands = self._run_trigger(root, debounce_worker=True)
        self.assertEqual(self._timers(commands), [])
        self.assertEqual(self._service_starts(commands), [])

    def test_concurrent_events_keep_lock_state_consistent(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)

            def worker() -> None:
                for _ in range(5):
                    app.trigger()

            # Patch once for all threads: concurrent patch/unpatch of the
            # same attribute would race against each other.
            run = self._ok_run()
            with (
                mock.patch.object(app, "LOCK_FILE", root / "lock"),
                mock.patch.object(
                    app, "GENERATE_LOCK_FILE", root / "generate.lock"
                ),
                mock.patch.object(app, "APP_STATE", root / "state"),
                mock.patch.object(app.subprocess, "run", run),
                mock.patch.object(app, "scheme_md5", return_value="abc123"),
                mock.patch.object(app, "stored_scheme_md5", return_value="abc123"),
            ):
                threads = [threading.Thread(target=worker) for _ in range(4)]
                for thread in threads:
                    thread.start()
                for thread in threads:
                    thread.join()

            # flock serialises the readers/writers: the final state must be
            # a single well-formed record, not interleaved garbage.
            state = self._state(root)
            commands = [call.args[0] for call in run.call_args_list]

        self.assertIsInstance(state.get("deadline"), float)
        self.assertGreater(state["deadline"], time.time())
        # 20 events across 4 threads must still collapse into one pending
        # worker: no runaway transient units.
        self.assertEqual(len(self._timers(commands)), 1)

    def test_timer_accuracy_is_pinned_explicitly(self) -> None:
        # systemd's default AccuracySec is one minute; the debounce fire
        # time must not drift into that window.
        with tempfile.TemporaryDirectory() as directory:
            commands = self._run_trigger(Path(directory))
        timers = self._timers(commands)
        self.assertEqual(len(timers), 1)
        self.assertIn(
            f"--timer-property={app.DEBOUNCE_TIMER_ACCURACY}", timers[0]
        )
        self.assertTrue(
            any(arg.startswith("--on-active=") for arg in timers[0]),
            "the debounce window itself must be passed via --on-active",
        )

    def test_initial_scheduling_failure_rearms_bounded_then_gives_up(
        self,
    ) -> None:
        # A failed systemd-run must not orphan the pending deadline: the
        # trigger re-arms a replacement worker, bounded by the retry
        # budget; once exhausted the state is cleared with a clear
        # diagnostic so the next event starts fresh.
        def fake_run(command, **kwargs):
            if command and command[0] == "systemd-run":
                return mock.Mock(returncode=1, stderr="Failed to add unit")
            return mock.Mock(returncode=0, stderr="")

        run = mock.MagicMock(side_effect=fake_run)
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            commands = self._run_trigger(root, run=run)
            state = self._state(root)
            # After the give-up the next event plans a fresh worker again.
            commands2 = self._run_trigger(root)
            state2 = self._state(root)
        # Initial attempt + one bounded retry + the final give-up attempt:
        # exactly DEBOUNCE_GENERATION_MAX_RETRIES + 1, never unbounded.
        self.assertEqual(
            len(self._timers(commands)),
            app.DEBOUNCE_GENERATION_MAX_RETRIES + 1,
        )
        # Exhausted budget leaves a clean state (no orphaned deadline).
        self.assertIsNone(state["deadline"])
        self.assertIsNone(state["worker"])
        self.assertEqual(state["retries"], 0)
        # ... and a later event is not blocked by the failure.
        self.assertEqual(len(self._timers(commands2)), 1)
        self.assertEqual(state2["worker"], state2["deadline"])
        self.assertGreater(state2["deadline"], time.time())

    def test_reschedule_failure_rearms_and_keeps_deadline(self) -> None:
        # The worker re-arming itself after an extended deadline must
        # handle a failed scheduling attempt: a transient failure gets a
        # bounded replacement worker, and the extended deadline survives
        # for it (it is not orphaned and not lost).
        deadline = time.time() + 2.0
        attempts = {"count": 0}

        def fake_run(command, **kwargs):
            if command and command[0] == "systemd-run":
                attempts["count"] += 1
                if attempts["count"] == 1:
                    # Only the first scheduling attempt fails.
                    return mock.Mock(returncode=1, stderr="Failed to add unit")
            return mock.Mock(returncode=0, stderr="")

        run = mock.MagicMock(side_effect=fake_run)
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self._write_state(root, {"deadline": deadline, "worker": deadline})
            commands = self._run_trigger(
                root, debounce_worker=True, run=run
            )
            state = self._state(root)
        # Failed attempt + one successful replacement: no timer storm.
        self.assertEqual(len(self._timers(commands)), 2)
        self.assertEqual(self._service_starts(commands), [])
        # The extended deadline survives for the replacement worker ...
        self.assertEqual(state["deadline"], deadline)
        # ... and a fresh worker marker points at the retry window.
        self.assertGreater(state["worker"], time.time())
        self.assertEqual(state["retries"], 1)

    def test_rearm_after_failure_does_not_clobber_a_newer_event(self) -> None:
        # While a failed scheduling attempt is being handled, a newer
        # event may replace the debounce state (new deadline + own
        # worker). The re-arm is ownership-checked: it must leave the
        # newer state untouched instead of overwriting it.
        newer = time.time() + 5.0
        lock_path = None

        def fake_run(command, **kwargs):
            if command and command[0] == "systemd-run":
                # Simulate a concurrent event landing right now: it wrote
                # its own deadline and planned its own worker.
                lock_path.write_text(
                    json.dumps({"deadline": newer, "worker": newer, "rev": 7}),
                    encoding="utf-8",
                )
                return mock.Mock(returncode=1, stderr="Failed to add unit")
            return mock.Mock(returncode=0, stderr="")

        run = mock.MagicMock(side_effect=fake_run)
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            lock_path = root / "lock"
            deadline = time.time() + 2.0
            self._write_state(
                root, {"deadline": deadline, "worker": deadline}
            )
            commands = self._run_trigger(
                root, debounce_worker=True, run=run
            )
            state = self._state(root)
        # Only the worker's own (failed) scheduling attempt happened: the
        # re-arm noticed the newer owner and scheduled nothing.
        self.assertEqual(len(self._timers(commands)), 1)
        self.assertEqual(state["deadline"], newer)
        self.assertEqual(state["worker"], newer)
        self.assertEqual(state["rev"], 7)

    def test_generation_start_failure_schedules_bounded_retry(self) -> None:
        # A failed systemctl start must not lose the event: the worker
        # re-arms itself with the original deadline and a retry counter.
        past = time.time() - 1.0

        def fake_run(command, **kwargs):
            if "caelestia-telegram-theme.service" in command:
                # Mimic subprocess.run(check=True) semantics.
                if kwargs.get("check"):
                    raise subprocess.CalledProcessError(
                        1, command, stderr="Failed to enqueue job"
                    )
                return mock.Mock(returncode=1, stderr="Failed to enqueue job")
            return mock.Mock(returncode=0, stderr="")

        run = mock.MagicMock(side_effect=fake_run)
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self._write_state(root, {"deadline": past, "worker": past})
            commands = self._run_trigger(
                root, debounce_worker=True, run=run
            )
            state = self._state(root)
        self.assertEqual(len(self._service_starts(commands)), 1)
        # Exactly one retry timer, not a storm of them.
        self.assertEqual(len(self._timers(commands)), 1)
        # The lost event is preserved for the retry.
        self.assertEqual(state["deadline"], past)
        self.assertEqual(state["retries"], 1)
        self.assertGreater(state["worker"], time.time())

    def test_generation_failure_gives_up_after_max_retries(self) -> None:
        # With the retry budget exhausted the worker stops re-arming and
        # leaves a clean state for the next Caelestia event.
        past = time.time() - 1.0

        def fake_run(command, **kwargs):
            if "caelestia-telegram-theme.service" in command:
                # Mimic subprocess.run(check=True) semantics.
                if kwargs.get("check"):
                    raise subprocess.CalledProcessError(
                        1, command, stderr="Failed to enqueue job"
                    )
                return mock.Mock(returncode=1, stderr="Failed to enqueue job")
            return mock.Mock(returncode=0, stderr="")

        run = mock.MagicMock(side_effect=fake_run)
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self._write_state(
                root,
                {
                    "deadline": past,
                    "worker": past,
                    "retries": app.DEBOUNCE_GENERATION_MAX_RETRIES,
                },
            )
            commands = self._run_trigger(
                root, debounce_worker=True, run=run
            )
            state = self._state(root)
        self.assertEqual(len(self._timers(commands)), 0)
        self.assertEqual(len(self._service_starts(commands)), 1)
        self.assertIsNone(state["deadline"])
        self.assertIsNone(state["worker"])
        self.assertEqual(state["retries"], 0)

    def test_retry_does_not_clobber_a_newer_event(self) -> None:
        # If a newer event replaced the debounce state while the failed
        # start was being handled, the retry must leave it untouched.
        past = time.time() - 1.0
        newer = time.time() + 5.0
        lock_path = None

        def fake_run(command, **kwargs):
            if "caelestia-telegram-theme.service" in command:
                # Simulate a concurrent event landing right now: it wrote
                # its own deadline and planned its own worker.
                lock_path.write_text(
                    json.dumps({"deadline": newer, "worker": newer}),
                    encoding="utf-8",
                )
                # Mimic subprocess.run(check=True) semantics.
                if kwargs.get("check"):
                    raise subprocess.CalledProcessError(
                        1, command, stderr="Failed to enqueue job"
                    )
                return mock.Mock(returncode=1, stderr="Failed to enqueue job")
            return mock.Mock(returncode=0, stderr="")

        run = mock.MagicMock(side_effect=fake_run)
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            lock_path = root / "lock"
            self._write_state(root, {"deadline": past, "worker": past})
            commands = self._run_trigger(
                root, debounce_worker=True, run=run
            )
            state = self._state(root)
        self.assertEqual(len(self._service_starts(commands)), 1)
        # No extra retry timer: the newer event owns the state now.
        self.assertEqual(len(self._timers(commands)), 0)
        self.assertEqual(state["deadline"], newer)
        self.assertEqual(state["worker"], newer)
        self.assertIsNone(state.get("retries"))

    def test_event_during_failed_scheduling_extends_rearmed_deadline(self) -> None:
        # Race: event A's scheduling attempt fails; while the re-arm is in
        # flight, event B lands and extends the deadline, relying on A's
        # worker marker (B correctly schedules no worker of its own). The
        # re-arm must keep B's deadline alive — the old "drop the marker"
        # behaviour would orphan it until the grace period expires.
        state_path = None

        def fake_run(command, **kwargs):
            if command and command[0] == "systemd-run":
                if not getattr(fake_run, "wrote_new_event", False):
                    # First attempt: simulate event B landing mid-flight,
                    # then fail this scheduling attempt.
                    fake_run.wrote_new_event = True
                    state = json.loads(state_path.read_text(encoding="utf-8"))
                    state_path.write_text(
                        json.dumps(
                            {
                                "deadline": state["deadline"] + 5.0,
                                "worker": state["worker"],
                                "rev": state["rev"] + 1,
                            }
                        ),
                        encoding="utf-8",
                    )
                    return mock.Mock(returncode=1, stderr="Failed to add unit")
            return mock.Mock(returncode=0, stderr="")

        run = mock.MagicMock(side_effect=fake_run)
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            state_path = root / "lock"
            commands = self._run_trigger(root, run=run)
            state = self._state(root)
        # Failed attempt for A + one replacement worker for B's deadline.
        self.assertEqual(len(self._timers(commands)), 2)
        # B's extended deadline survived and the replacement worker covers it.
        self.assertGreater(state["deadline"], time.time())
        self.assertIsInstance(state["worker"], float)
        self.assertGreater(state["worker"], time.time())
        self.assertEqual(state["rev"], 2)

    def test_successful_start_resets_retry_budget(self) -> None:
        # After a clean start the retry counter is cleared so a future
        # failure gets the full allowance again.
        past = time.time() - 1.0
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self._write_state(
                root, {"deadline": past, "worker": past, "retries": 1}
            )
            commands = self._run_trigger(root, debounce_worker=True)
            state = self._state(root)
        self.assertEqual(len(self._service_starts(commands)), 1)
        self.assertEqual(len(self._timers(commands)), 0)
        self.assertIsNone(state["deadline"])
        self.assertIsNone(state["worker"])
        self.assertIsNone(state["retries"])


class GenerationRaceTests(unittest.TestCase):
    """Events arriving *during* a generation must not be lost.

    The generation holds the generation lock for its whole run and
    snapshots the ``rev`` revision counter before building; anything that
    bumps ``rev`` while the build runs queues exactly one catch-up
    generation when the build finishes — success or failure.  All tests
    here are deterministic: the build itself is mocked, events are
    injected at chosen points, and ``systemd-run``/``systemctl`` never
    actually execute.
    """

    def _state(self, directory: Path) -> dict:
        text = (Path(directory) / "lock").read_text(encoding="utf-8").strip()
        return json.loads(text) if text else {}

    @staticmethod
    def _timers(commands: list) -> list:
        return [cmd for cmd in commands if cmd and cmd[0] == "systemd-run"]

    @staticmethod
    def _commands(run) -> list:
        return [call.args[0] for call in run.call_args_list]

    @classmethod
    def _starts(cls, run) -> list:
        return [
            cmd
            for cmd in cls._commands(run)
            if cmd[:3] == ["systemctl", "--user", "start"]
        ]

    def _expire_deadline(self, root: Path) -> None:
        """Simulate the debounce window elapsing, without sleeping."""
        with (root / "lock").open("a+", encoding="utf-8") as lock:
            fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
            # "a+" starts the pointer at EOF: rewind before reading.
            lock.seek(0)
            state = json.loads(lock.read().strip() or "{}")
            self.assertIsInstance(state.get("deadline"), float)
            state["deadline"] = time.time() - 1.0
            lock.seek(0)
            lock.truncate()
            lock.write(json.dumps(state))
            lock.flush()

    def _run_generate(
        self,
        directory: Path,
        *,
        generate_once,
        run=None,
    ):
        """Call app.generate() with every side effect isolated in ``directory``."""
        root = Path(directory)
        if run is None:
            run = mock.MagicMock()
            run.return_value = mock.Mock(returncode=0, stderr="")
        with (
            mock.patch.object(app, "LOCK_FILE", root / "lock"),
            mock.patch.object(
                app, "GENERATE_LOCK_FILE", root / "generate.lock"
            ),
            mock.patch.object(app, "APP_STATE", root / "state"),
            mock.patch.object(app, "_generate_once", side_effect=generate_once),
            mock.patch.object(app.subprocess, "run", run),
            mock.patch.object(app, "scheme_md5", return_value="abc123"),
            mock.patch.object(app, "stored_scheme_md5", return_value="abc123"),
        ):
            result = app.generate()
        commands = [call.args[0] for call in run.call_args_list]
        return result, commands

    def test_event_during_generation_queues_one_catch_up(self) -> None:
        # The core guarantee: an event that lands while a generation runs
        # is not swallowed by the in-flight transaction. The running
        # generation notices the bumped revision and queues a catch-up.
        def generate_once(mode):
            # An external Caelestia event lands mid-build.
            app._trigger_debounce_event()
            return Path("/tmp/unused")

        with tempfile.TemporaryDirectory() as directory:
            result, commands = self._run_generate(
                directory, generate_once=generate_once
            )
            state = self._state(Path(directory))

        # Exactly one worker is scheduled for the catch-up (the mid-build
        # event's own scheduling and the catch-up collapse into one).
        self.assertEqual(len(self._timers(commands)), 1)
        # The event bumped rev once, the catch-up bumped it again.
        self.assertEqual(state["rev"], 2)
        self.assertGreater(state["deadline"], time.time())

    def test_burst_during_generation_collapses_into_one_worker(self) -> None:
        # Five events during one build must not spawn five workers: the
        # debounce protocol collapses them, and the last state survives.
        def generate_once(mode):
            for _ in range(5):
                app._trigger_debounce_event()
            return Path("/tmp/unused")

        with tempfile.TemporaryDirectory() as directory:
            _, commands = self._run_generate(
                directory, generate_once=generate_once
            )
            state = self._state(Path(directory))

        self.assertEqual(len(self._timers(commands)), 1)
        # 5 event bumps + 1 catch-up bump.
        self.assertEqual(state["rev"], 6)
        self.assertGreater(state["deadline"], time.time())

    def test_quiet_generation_schedules_nothing(self) -> None:
        # No events during the build: no catch-up, no extra timers, and a
        # clean generation refreshes the retry budget.
        def generate_once(mode):
            return Path("/tmp/unused")

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "lock").write_text(
                json.dumps({"deadline": None, "worker": None, "retries": 1}),
                encoding="utf-8",
            )
            _, commands = self._run_generate(
                directory, generate_once=generate_once
            )
            state = self._state(root)

        self.assertEqual(self._timers(commands), [])
        self.assertIsNone(state["retries"])

    def test_failed_generation_with_new_event_retries_bounded(self) -> None:
        # A failed build with newer events pending queues one bounded
        # retry instead of dropping the state; once the budget is
        # exhausted the pending deadline is cleared with a clear log.
        def generate_once(mode):
            app._trigger_debounce_event()
            raise RuntimeError("archive write failed")

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            run = mock.MagicMock()
            run.return_value = mock.Mock(returncode=0, stderr="")
            timer_total = 0

            # Failure #1: retry budget goes 0 -> 1, a catch-up is queued.
            run.reset_mock()
            with self.assertRaises(RuntimeError):
                self._run_generate(
                    directory, generate_once=generate_once, run=run
                )
            timer_total += len(self._timers([c.args[0] for c in run.call_args_list]))
            state = self._state(root)
            self.assertEqual(state["retries"], 1)

            # Failure #2: budget goes 1 -> 2, another catch-up is queued.
            run.reset_mock()
            with self.assertRaises(RuntimeError):
                self._run_generate(
                    directory, generate_once=generate_once, run=run
                )
            timer_total += len(self._timers([c.args[0] for c in run.call_args_list]))
            state = self._state(root)
            self.assertEqual(state["retries"], 2)

            # Failure #3: the budget is exhausted — give up, clear the
            # pending deadline so nothing is orphaned, schedule nothing.
            run.reset_mock()
            with self.assertRaises(RuntimeError):
                self._run_generate(
                    directory, generate_once=generate_once, run=run
                )
            timer_total += len(self._timers([c.args[0] for c in run.call_args_list]))
            state = self._state(root)
            self.assertIsNone(state["deadline"])
            self.assertIsNone(state["worker"])
            self.assertEqual(state["retries"], 0)

        # Only failure #1 scheduled a catch-up worker: by the time
        # failures #2 and #3 happened, the first catch-up's worker marker
        # was still pending (within the grace window), so the debounce
        # protocol correctly collapsed the retries into that one worker.
        # The give-up run scheduled none.
        self.assertEqual(timer_total, 1)

    def test_concurrent_generations_never_write_in_parallel(self) -> None:
        # The generation lock serialises two concurrent generate() calls:
        # the second waits for the first to finish (and release), so the
        # archive is never written by two processes at once.
        timeline = []
        entered = threading.Event()
        release = threading.Event()

        def generate_once(mode):
            name = threading.current_thread().name
            timeline.append(("start", name))
            if name == "Generator-A":
                entered.set()
                self.assertTrue(release.wait(timeout=10))
            else:
                time.sleep(0.05)
            timeline.append(("end", name))
            return Path("/tmp/unused")

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            run = mock.MagicMock()
            run.return_value = mock.Mock(returncode=0, stderr="")

            def run_generate():
                app.generate()

            # Patch once for both threads: concurrent patch/unpatch of the
            # same attribute from two threads would race against each other.
            with (
                mock.patch.object(app, "LOCK_FILE", root / "lock"),
                mock.patch.object(
                    app, "GENERATE_LOCK_FILE", root / "generate.lock"
                ),
                mock.patch.object(app, "APP_STATE", root / "state"),
                mock.patch.object(
                    app, "_generate_once", side_effect=generate_once
                ),
                mock.patch.object(app.subprocess, "run", run),
                mock.patch.object(app, "scheme_md5", return_value="abc123"),
                mock.patch.object(
                    app, "stored_scheme_md5", return_value="abc123"
                ),
            ):
                thread_a = threading.Thread(
                    target=run_generate, name="Generator-A"
                )
                thread_a.start()
                # Wait until A is inside the build, then start B: B must
                # block on the generation lock until A has fully finished.
                self.assertTrue(entered.wait(timeout=10))
                thread_b = threading.Thread(
                    target=run_generate, name="Generator-B"
                )
                thread_b.start()
                time.sleep(0.1)
                release.set()
                thread_a.join(timeout=15)
                thread_b.join(timeout=15)

            self.assertFalse(thread_a.is_alive())
            self.assertFalse(thread_b.is_alive())

        # Strict serialisation: A completes entirely before B even starts.
        self.assertEqual(
            timeline,
            [
                ("start", "Generator-A"),
                ("end", "Generator-A"),
                ("start", "Generator-B"),
                ("end", "Generator-B"),
            ],
        )

    def test_missed_worker_start_is_caught_up_end_to_end(self) -> None:
        # The complete event-during-generation sequence, deterministically:
        #   1. generation A runs in its own thread and blocks inside the
        #      build while holding the generation lock;
        #   2. a real Caelestia event (B) lands while A is running;
        #   3. B's worker fires while A still holds the lock: it consumes
        #      the deadline but skips the start — no parallel generation;
        #   4. A finishes; the catch-up detects B's revision bump and plans
        #      exactly one new worker for the missed event;
        #   5. that worker fires with the lock free and starts the theme
        #      service exactly once;
        #   6. a final quiet generation schedules and starts nothing extra.
        entered = threading.Event()
        release = threading.Event()
        a_done = {"value": False}

        def generate_once(mode):
            if not a_done["value"]:
                a_done["value"] = True
                entered.set()
                self.assertTrue(release.wait(timeout=10))
            return Path("/tmp/unused")

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            run = mock.MagicMock()
            run.return_value = mock.Mock(returncode=0, stderr="")

            with (
                mock.patch.object(app, "LOCK_FILE", root / "lock"),
                mock.patch.object(
                    app, "GENERATE_LOCK_FILE", root / "generate.lock"
                ),
                mock.patch.object(app, "APP_STATE", root / "state"),
                mock.patch.object(
                    app, "_generate_once", side_effect=generate_once
                ),
                mock.patch.object(app.subprocess, "run", run),
                mock.patch.object(app, "scheme_md5", return_value="abc123"),
                mock.patch.object(
                    app, "stored_scheme_md5", return_value="abc123"
                ),
            ):
                # 1. Generation A runs in its own thread and blocks inside
                # the build while holding the generation lock.
                thread_a = threading.Thread(
                    target=app.generate, name="Generator-A"
                )
                thread_a.start()
                self.assertTrue(entered.wait(timeout=10))

                # 2. A real event B lands while A is still running: the
                # genuine debounce protocol records it and schedules one
                # worker (the scheduling is the mocked subprocess.run).
                app._trigger_debounce_event()
                state = self._state(root)
                self.assertEqual(state["rev"], 1)
                self.assertGreater(state["deadline"], time.time())
                self.assertEqual(len(self._timers(self._commands(run))), 1)

                # 3. B's worker fires while A holds the generation lock.
                # The window elapsed deterministically (deadline pushed
                # into the past, no sleep): the worker consumes the
                # deadline but must skip the start — A is still building,
                # so no parallel generation may be started.
                self._expire_deadline(root)
                app._run_debounce_worker()
                self.assertEqual(self._starts(run), [])
                self.assertEqual(len(self._timers(self._commands(run))), 1)
                state = self._state(root)
                self.assertIsNone(state["deadline"])
                self.assertIsNone(state["worker"])
                self.assertEqual(state["rev"], 1)

                # 4. A finishes: the catch-up sees the rev bump 0 -> 1 and
                # plans exactly one new worker for the missed event.
                release.set()
                thread_a.join(timeout=15)
                self.assertFalse(thread_a.is_alive())
                state = self._state(root)
                self.assertEqual(state["rev"], 2)
                self.assertGreater(state["deadline"], time.time())
                self.assertEqual(len(self._timers(self._commands(run))), 2)

                # 5. The new worker fires with the lock free: the theme
                # service is started exactly once.
                self._expire_deadline(root)
                app._run_debounce_worker()
                starts = self._starts(run)
                self.assertEqual(len(starts), 1)
                self.assertEqual(
                    starts[0],
                    [
                        "systemctl", "--user", "start", "--no-block",
                        "caelestia-telegram-theme.service",
                    ],
                )
                state = self._state(root)
                self.assertIsNone(state["deadline"])
                self.assertIsNone(state["worker"])

                # 6. A final quiet generation (no events anywhere) must not
                # schedule another worker or start the service again.
                app.generate()

            # Cumulative totals: exactly two workers were ever scheduled
            # (event B's own worker and the catch-up's), and exactly one
            # generation was ever started — the catch-up's.
            self.assertEqual(len(self._timers(self._commands(run))), 2)
            self.assertEqual(len(self._starts(run)), 1)
            state = self._state(root)
            self.assertEqual(state["rev"], 2)
            self.assertIsNone(state["deadline"])
            self.assertIsNone(state["worker"])


class TelegramBinaryDiscoveryTests(unittest.TestCase):
    def test_detects_common_binary_name(self) -> None:
        def which(command: str) -> str | None:
            return {
                "Telegram": None,
                "telegram-desktop": "/usr/bin/telegram-desktop",
            }.get(command)

        with mock.patch.object(config.shutil, "which", side_effect=which):
            self.assertEqual(
                config.find_telegram_binary(),
                "/usr/bin/telegram-desktop",
            )

    def test_uses_legacy_fallback_when_not_found(self) -> None:
        with (
            mock.patch.object(config.shutil, "which", return_value=None),
            mock.patch.object(
                Path, "exists", autospec=True, return_value=False
            ),
        ):
            self.assertEqual(config.find_telegram_binary(), "/usr/bin/Telegram")

    def test_detects_snap_installation(self) -> None:
        with (
            mock.patch.object(config.shutil, "which", return_value=None),
            mock.patch.object(
                Path,
                "exists",
                autospec=True,
                side_effect=lambda p: str(p) == "/snap/bin/telegram-desktop",
            ),
        ):
            self.assertEqual(
                config.find_telegram_binary(),
                "/snap/bin/telegram-desktop",
            )

    def test_detects_flatpak_installation(self) -> None:
        def which(command: str) -> str | None:
            return "/usr/bin/flatpak" if command == "flatpak" else None

        app_path = Path("/var/lib/flatpak/app/org.telegram.desktop")

        with (
            mock.patch.object(config.shutil, "which", side_effect=which),
            mock.patch.object(
                Path, "exists", autospec=True, side_effect=lambda p: p == app_path
            ),
        ):
            self.assertEqual(
                config.find_telegram_binary(),
                "/usr/bin/flatpak run org.telegram.desktop",
            )

    def test_flatpak_without_telegram_app_falls_back(self) -> None:
        def which(command: str) -> str | None:
            return "/usr/bin/flatpak" if command == "flatpak" else None

        with (
            mock.patch.object(config.shutil, "which", side_effect=which),
            mock.patch.object(
                Path, "exists", autospec=True, return_value=False
            ),
        ):
            self.assertEqual(config.find_telegram_binary(), "/usr/bin/Telegram")


class RestartCommandTests(unittest.TestCase):
    def test_restart_launches_the_full_configured_command(self) -> None:
        cfg = {
            "telegram_binary": "flatpak run org.telegram.desktop",
            "restart_timeout_seconds": 5,
        }
        with (
            mock.patch.object(app, "load_config", return_value=cfg),
            mock.patch.object(app, "telegram_pids", side_effect=[[4242], []]),
            mock.patch.object(app.os, "kill"),
            mock.patch.object(app, "get_telegram_workspace", return_value=None),
            mock.patch.object(app, "restore_telegram_workspace", return_value=False),
            mock.patch.dict(app.os.environ, {"WAYLAND_DISPLAY": "wayland-0"}),
            mock.patch.object(app.shutil, "which", return_value="/usr/bin/flatpak"),
            mock.patch.object(app.subprocess, "run") as run,
        ):
            self.assertTrue(app.restart_telegram())

        launches = [
            call for call in run.call_args_list
            if call.args and call.args[0] and call.args[0][0] == "systemd-run"
        ]
        self.assertEqual(len(launches), 1)
        self.assertEqual(
            launches[0].args[0][-3:],
            ["flatpak", "run", "org.telegram.desktop"],
        )

    def test_restart_rejects_an_empty_binary(self) -> None:
        with (
            mock.patch.object(app, "load_config", return_value={
                "telegram_binary": "   ",
            }),
            mock.patch.object(app, "telegram_pids", return_value=[4242]),
        ):
            with self.assertRaises(ValueError):
                app.restart_telegram()


INSTALLER_PATH = Path(__file__).resolve().parents[1] / "install.py"
INSTALLER_SPEC = importlib.util.spec_from_file_location("caelestia_theme_installer", INSTALLER_PATH)
assert INSTALLER_SPEC is not None and INSTALLER_SPEC.loader is not None
installer = importlib.util.module_from_spec(INSTALLER_SPEC)
INSTALLER_SPEC.loader.exec_module(installer)


class InstallerUnitTests(unittest.TestCase):
    def test_unit_passes_mode_expansion_to_shell(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            with (
                mock.patch.object(installer, "SYSTEMD", root / "systemd/user"),
                mock.patch.object(installer, "APP_DIR", root / "app"),
            ):
                installer.install_unit()

            unit = (root / "systemd/user/caelestia-telegram-theme.service").read_text(
                encoding="utf-8"
            )
            self.assertIn('${CAELESTIA_MODE:-full}', unit)
            self.assertIn("generate --mode", unit)
            self.assertNotIn("caelestia-telegram-theme update", unit)

    def test_install_app_copies_every_module(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source_dir = root / "src"
            source_dir.mkdir()
            for name in ("app.py", "color_map.py", "config.py", "state.py", "wallpaper.py"):
                (source_dir / name).write_text("# module\n", encoding="utf-8")
            app_dir = root / "app"

            with (
                mock.patch.object(installer, "PROJECT", root),
                mock.patch.object(installer, "APP_DIR", app_dir),
            ):
                installer.install_app()

            self.assertEqual(
                sorted(p.name for p in app_dir.iterdir()),
                ["app.py", "color_map.py", "config.py", "state.py", "wallpaper.py"],
            )
            self.assertEqual(
                (app_dir / "app.py").stat().st_mode & 0o777, 0o755
            )
            self.assertEqual(
                (app_dir / "config.py").stat().st_mode & 0o777, 0o644
            )


if __name__ == "__main__":
    unittest.main()
