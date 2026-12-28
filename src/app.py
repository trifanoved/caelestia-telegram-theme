#!/usr/bin/env python3
"""Generate and apply a Caelestia-synchronised Telegram Desktop theme."""

from __future__ import annotations

import argparse
import fcntl
import hashlib
import io
import json
import logging
import os
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import zipfile
import zlib
from pathlib import Path

from color_map import make_colors
from config import (
    APP_STATE,
    CONFIG_FILE,
    GENERATE_LOCK_FILE,
    LOCK_FILE,
    LOG_FILE,
    load_config,
    setup_logging,
)
from state import save_scheme_md5, scheme_md5, stored_scheme_md5
from wallpaper import (
    get_wallpaper,
    process_wallpaper,
)

# Telegram theme archive size limit: 5 MiB.
MAX_ARCHIVE_SIZE = 5 * 1024 * 1024


def _image_payload_is_valid(data: bytes) -> bool | None:
    """Check that ``data`` forms a decodable image.

    Returns ``True``/``False`` when Pillow is available, or ``None`` when it
    is not (the check is then skipped rather than guessed).  Pillow reports
    unidentified, corrupt or truncated images through ``OSError`` subclasses
    (``UnidentifiedImageError``, ``"Truncated File Read"``), so catching
    ``OSError`` here is a targeted decoder check, not blanket suppression.
    """
    try:
        from PIL import Image
    except ImportError:
        return None
    try:
        with Image.open(io.BytesIO(data)) as image:
            image.verify()
    except OSError:
        return False
    return True


def _validate_theme_archive(
    archive_path: Path, wallpaper_name: str | None
) -> None:
    """Validate a freshly written theme archive before it replaces a working one.

    Checks the 5 MiB Telegram size limit, ZIP integrity, the presence of
    ``colors.tdesktop-theme``, whether the wallpaper file is present exactly
    as required by the background settings (``wallpaper_name`` is ``None``
    when the wallpaper is disabled) and that the bundled wallpaper is a
    decodable image.  Raises ``RuntimeError`` on the first problem; callers
    are responsible for removing the temporary file, which leaves the
    previous archive untouched.
    """
    archive_size = archive_path.stat().st_size
    if archive_size > MAX_ARCHIVE_SIZE:
        raise RuntimeError(
            f"Generated theme is too large: {archive_size / (1024 * 1024):.2f} MiB "
            f"(limit: {MAX_ARCHIVE_SIZE / (1024 * 1024):.2f} MiB)"
        )

    with zipfile.ZipFile(archive_path, "r") as archive:
        try:
            bad = archive.testzip()
        except NotImplementedError as exc:
            # zipfile raises this for members whose compression method it
            # cannot decode; such an archive must never replace a working one.
            raise RuntimeError(
                "Generated archive uses an unsupported compression method"
            ) from exc
        except zlib.error as exc:
            # A damaged DEFLATE stream fails during decompression with
            # zlib.error (not BadZipFile); same controlled rejection so a
            # broken candidate can never replace the working archive.
            raise RuntimeError(
                "Generated archive has damaged compressed data"
            ) from exc
        if bad:
            raise RuntimeError(f"Generated archive failed validation: {bad}")

        names = set(archive.namelist())

        if "colors.tdesktop-theme" not in names:
            raise RuntimeError(
                "Generated archive is missing colors.tdesktop-theme"
            )

        if wallpaper_name is not None and wallpaper_name not in names:
            raise RuntimeError("Generated archive is missing its wallpaper")

        if wallpaper_name is None and "background.jpg" in names:
            raise RuntimeError("Wallpaper should not be present when disabled")

        if wallpaper_name is not None:
            # testzip() already read every member, so this read is safe.
            if _image_payload_is_valid(archive.read(wallpaper_name)) is False:
                raise RuntimeError(
                    f"Generated wallpaper {wallpaper_name} is not a valid image"
                )


def generate(mode: str = "full") -> Path:
    """Generate the theme archive, serialised against other generations.

    Holds the generation lock for the whole run so two generations can never
    write the same archive concurrently.  Snapshots the external-event
    revision before building and, once the archive is in place, re-checks it:
    any Caelestia event that arrived during this run queues exactly one
    catch-up generation (through the standard debounce protocol) so the last
    state always reaches the archive — including when this run failed.
    """
    GENERATE_LOCK_FILE.parent.mkdir(parents=True, exist_ok=True)
    with GENERATE_LOCK_FILE.open("a+", encoding="utf-8") as gen_lock:
        fcntl.flock(gen_lock.fileno(), fcntl.LOCK_EX)
        rev_start = _current_revision()
        generation_ok = False
        try:
            result = _generate_once(mode)
            generation_ok = True
            return result
        finally:
            # Still under the generation lock: no event can slip between the
            # revision check and the lock release unnoticed (see
            # _catch_up_after_generation).
            _catch_up_after_generation(rev_start, generation_ok)


def _current_revision() -> int:
    """Read the external-event revision counter (``0`` when unset)."""
    with LOCK_FILE.open("a+", encoding="utf-8") as lock:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
        state = _read_debounce_state(lock)
        rev = state.get("rev")
        if not isinstance(rev, int) or isinstance(rev, bool):
            return 0
        return rev


def _catch_up_after_generation(rev_start: int, generation_ok: bool) -> None:
    """Queue one catch-up generation if newer events arrived during this run.

    Runs while the caller still holds the generation lock.  Every external
    event bumps the ``rev`` counter under the debounce lock, so comparing it
    against the snapshot taken before the build is an exact test for "new
    state appeared while we were working":

    * no new events — nothing to do (and a successful run refreshes the
      retry budget);
    * new events and this run succeeded — queue exactly one catch-up; the
      debounce protocol collapses it with any further events;
    * new events and this run failed — queue one bounded retry instead of
      dropping the pending state; once the retry budget is exhausted, give
      up with a clear error so the next Caelestia event starts fresh.

    The catch-up itself is scheduled outside the generation lock, reusing
    ``_trigger_debounce_event`` so it gets the same single-worker, bounded
    retry behaviour as a normal event.  Because the catch-up bumps ``rev``
    again, a quiet follow-up generation sees no further changes and stops:
    there is no infinite generation loop.
    """
    LOCK_FILE.parent.mkdir(parents=True, exist_ok=True)
    with LOCK_FILE.open("a+", encoding="utf-8") as lock:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
        state = _read_debounce_state(lock)
        rev = state.get("rev")
        if not isinstance(rev, int) or isinstance(rev, bool):
            rev = 0
        if rev <= rev_start:
            if generation_ok and state.get("retries") is not None:
                # A clean generation restores the full retry budget.
                state["retries"] = None
                _write_debounce_state(lock, state)
            return

        if not generation_ok:
            retries = state.get("retries")
            if not isinstance(retries, int) or isinstance(retries, bool):
                retries = 0
            if retries >= DEBOUNCE_GENERATION_MAX_RETRIES:
                logging.error(
                    "Theme generation failed with newer events pending %d "
                    "time(s); giving up the catch-up until the next Caelestia "
                    "event. Check manager.log.",
                    DEBOUNCE_GENERATION_MAX_RETRIES,
                )
                # Clear the pending deadline as well: an orphaned deadline
                # with no worker behind it would never be consumed, and the
                # next Caelestia event must start from a clean state.
                _write_debounce_state(
                    lock, {"deadline": None, "worker": None, "retries": 0}
                )
                return
            state["retries"] = retries + 1
        else:
            state["retries"] = None
        _write_debounce_state(lock, state)

    _trigger_debounce_event()


def _generate_once(mode: str = "full") -> Path:
    """Generate the Caelestia Telegram theme archive (one run, no locking).

    Args:
        mode: ``"full"`` regenerates colors + wallpaper;
              ``"bg-only"`` re-uses existing colors and only refreshes the
              wallpaper inside the current archive (falls back to a full
              generation when the archive does not exist yet).
    """
    config = load_config()
    scheme_path = Path(config["scheme_file"]).expanduser()
    output_path = Path(config["output_file"]).expanduser()

    if mode == "bg-only":
        if output_path.exists():
            return rebuild_background()
        # The archive does not exist yet (first run after a fresh install or
        # after the theme file was deleted): fall back to a full generation
        # instead of failing.
        logging.warning(
            "Theme archive %s does not exist yet; generating a full theme instead",
            output_path,
        )

    scheme_data = scheme_path.read_bytes()
    scheme = json.loads(scheme_data)
    if not isinstance(scheme, dict):
        raise ValueError("scheme.json root must be a JSON object")

    background_settings = config.get("background", {})
    wallpaper: Path | None = None
    try:
        wallpaper = (
            get_wallpaper()
            if background_settings.get("enabled", False)
            else None
        )
        archive_wallpaper, processed_wallpaper = process_wallpaper(
            wallpaper,
            background_settings,
        )
    except Exception:
        # Locating or processing the wallpaper can fail (Caelestia CLI
        # broken, corrupt files, missing decoders, resource limits, ...).
        # Degrade gracefully to a colors-only theme instead of blocking
        # the whole generation.
        logging.exception(
            "Wallpaper step failed; generating a colors-only theme"
        )
        archive_wallpaper, processed_wallpaper = None, None

    colors_text = make_colors(scheme)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(
        prefix=output_path.name + ".", suffix=".tmp", dir=output_path.parent
    )
    os.close(fd)
    temp_path = Path(temp_name)
    try:

        with zipfile.ZipFile(
            temp_path,
            "w",
            compression=zipfile.ZIP_DEFLATED,
        ) as archive:
            archive.writestr("colors.tdesktop-theme", colors_text)

            if processed_wallpaper is not None:
                archive.writestr(archive_wallpaper, processed_wallpaper)

        # Validate archive before replacing the previously working theme.
        _validate_theme_archive(
            temp_path,
            archive_wallpaper if processed_wallpaper is not None else None,
        )
        os.replace(temp_path, output_path)

    finally:
        try:
            temp_path.unlink()
        except FileNotFoundError:
            pass

    logging.info(
        "Generated %s from scheme=%s flavour=%s mode=%s variant=%s wallpaper=%s",
        output_path, scheme.get("name"), scheme.get("flavour"),
        scheme.get("mode"), scheme.get("variant"), wallpaper or "disabled",
    )
    print(output_path)

    # Persist the checksum of the exact scheme data used for this generation.
    # If scheme.json changes while generation is running, the next trigger
    # will detect the newer contents and perform another full rebuild.
    save_scheme_md5(hashlib.md5(scheme_data).hexdigest())

    return output_path


def rebuild_background() -> Path:
    """Regenerate only the wallpaper inside the existing theme archive,
    keeping color definitions untouched.

    Uses the current Caelestia wallpaper and background settings from config
    (blur_radius, brightness).  The output ZIP is replaced atomically."""
    config = load_config()
    output_path = Path(config["output_file"]).expanduser()

    if not output_path.exists():
        raise FileNotFoundError(
            f"Theme archive not found: {output_path}. "
            "Run `generate` or `update` first."
        )

    background_settings = config.get("background", {})
    try:
        wallpaper = (
            get_wallpaper()
            if background_settings.get("enabled", False)
            else None
        )
        archive_filename, processed_data = process_wallpaper(
            wallpaper, background_settings
        )
    except Exception:
        # Wallpaper lookup or processing failed (Caelestia CLI error,
        # corrupt file, missing decoders, ...). Keep the existing archive
        # untouched so the previous background stays in place; the next
        # event retries.
        logging.exception(
            "Wallpaper step failed; keeping the existing background in %s",
            output_path,
        )
        return output_path

    # Build a new ZIP with the updated wallpaper.
    fd, temp_name = tempfile.mkstemp(
        prefix=output_path.name + ".", suffix=".tmp", dir=output_path.parent
    )
    os.close(fd)
    temp_path = Path(temp_name)
    try:
        with zipfile.ZipFile(output_path, "r") as zin:
            with zipfile.ZipFile(
                temp_path, "w", compression=zipfile.ZIP_DEFLATED
            ) as zout:
                # Copy everything except the old wallpaper.
                for item in zin.infolist():
                    if item.filename != archive_filename:
                        zout.writestr(item, zin.read(item.filename))

                # Write the new wallpaper (if processing is enabled).
                if processed_data is not None:
                    zout.writestr(archive_filename, processed_data)
                elif archive_filename in {
                    info.filename for info in zin.infolist()
                }:
                    # Wallpaper was previously present but is now disabled —
                    # simply don't copy it into the new archive.
                    pass

        # Validate before replacing.
        _validate_theme_archive(
            temp_path,
            archive_filename if processed_data is not None else None,
        )

        os.replace(temp_path, output_path)

    finally:
        try:
            temp_path.unlink()
        except FileNotFoundError:
            pass

    logging.info("Rebuilt background in %s", output_path)
    print(output_path)
    return output_path


def telegram_pids() -> list[int]:
    pids = []
    proc = Path("/proc")
    for entry in proc.iterdir():
        if not entry.name.isdigit():
            continue
        try:
            comm = (entry / "comm").read_text(encoding="utf-8").strip().lower()
            if comm in {"telegram", "telegram-desktop", "telegram-desktop-bin"}:
                pids.append(int(entry.name))
                continue
            raw = (entry / "cmdline").read_bytes().split(b"\0")
            first = raw[0].decode(errors="ignore") if raw and raw[0] else ""
            if Path(first).name.lower() in {"telegram", "telegram-desktop"}:
                pids.append(int(entry.name))
        except (OSError, ProcessLookupError):
            continue
    return sorted(set(pids))

def get_telegram_workspace(pids: list[int]) -> dict | None:
    """Find the Hyprland workspace occupied by Telegram."""
    try:
        result = subprocess.run(
            ["hyprctl", "-j", "clients"],
            check=True,
            capture_output=True,
            text=True,
            timeout=5,
        )
        clients = json.loads(result.stdout)

        for client in clients:
            if client.get("pid") not in pids:
                continue

            window_class = (
                client.get("class", "") + " " +
                client.get("initialClass", "")
            ).lower()

            if "telegram" not in window_class:
                continue

            workspace = client.get("workspace", {})
            name = workspace.get("name")

            if name:
                logging.info(
                    "Telegram workspace detected: %s (window=%s)",
                    name,
                    client.get("address"),
                )
                return {
                    "name": name,
                    "address": client.get("address"),
                }

    except (OSError, subprocess.SubprocessError, json.JSONDecodeError) as exc:
        logging.exception("Failed to detect Telegram workspace: %s", exc)

    logging.warning("Could not detect Telegram workspace.")
    return None


def restore_telegram_workspace(workspace: dict | None, timeout: int) -> bool:
    """Wait for the new Telegram window and move it to its previous workspace."""
    if not workspace:
        logging.warning("Workspace restoration skipped: no saved workspace.")
        return False

    deadline = time.monotonic() + timeout

    while time.monotonic() < deadline:
        try:
            result = subprocess.run(
                ["hyprctl", "-j", "clients"],
                check=True,
                capture_output=True,
                text=True,
                timeout=5,
            )
            clients = json.loads(result.stdout)

            pids = telegram_pids()

            for client in clients:
                if client.get("pid") not in pids:
                    continue

                window_class = (
                    client.get("class", "") + " " +
                    client.get("initialClass", "")
                ).lower()

                if "telegram" not in window_class:
                    continue

                address = client.get("address")
                if not address:
                    continue

                lua_command = (
                    "hl.dsp.window.move({ "
                    f"workspace = {json.dumps(workspace['name'])}, "
                    f"window = {json.dumps(f'address:{address}')}, "
                    "follow = false "
                    "})"
                )

                result = subprocess.run(
                    ["hyprctl", "dispatch", lua_command],
                    capture_output=True,
                    text=True,
                    timeout=5,
                )

                if result.returncode != 0:
                    logging.error(
                        "Failed to restore Telegram workspace: %s",
                        result.stderr.strip() or result.stdout.strip(),
                    )
                    return False

                logging.info(
                    "Telegram window %s moved to workspace %s.",
                    address,
                    workspace["name"],
                )
                return True

        except (
            OSError,
            subprocess.SubprocessError,
            json.JSONDecodeError,
        ) as exc:
            logging.warning("Workspace restoration attempt failed: %s", exc)

        time.sleep(0.25)

    logging.error(
        "Telegram window did not appear on time; workspace %s was not restored.",
        workspace["name"],
    )
    return False


def restart_telegram() -> bool:
    config = load_config()
    # telegram_binary may be a plain path or a full command such as
    # "flatpak run org.telegram.desktop" for sandboxed installs.
    launch_command = shlex.split(config["telegram_binary"])
    if not launch_command:
        raise ValueError(f"telegram_binary is empty: {config['telegram_binary']!r}")
    timeout = int(config.get("restart_timeout_seconds", 20))

    pids = telegram_pids()

    if not pids:
        logging.info("Telegram is not running; generated theme only, no launch.")
        print("Telegram is not running; theme generated, application not launched.")
        return False

    executable = Path(launch_command[0]).expanduser()
    if not executable.exists() and not shutil.which(launch_command[0]):
        raise FileNotFoundError(
            f"Telegram executable not found: {launch_command[0]}"
        )

    if not (os.environ.get("WAYLAND_DISPLAY") or os.environ.get("DISPLAY")):
        raise RuntimeError(
            "No WAYLAND_DISPLAY or DISPLAY in the user service environment. "
            "Import the graphical session environment and retry."
        )

    # Remember Telegram's current workspace before stopping it.
    previous_workspace = get_telegram_workspace(pids)

    logging.info("Stopping Telegram processes: %s", pids)

    for pid in pids:
        try:
            os.kill(pid, signal.SIGTERM)
        except ProcessLookupError:
            pass

    deadline = time.monotonic() + timeout

    while time.monotonic() < deadline:
        if not telegram_pids():
            break
        time.sleep(0.25)
    else:
        raise TimeoutError(
            f"Telegram did not exit within {timeout}s; refusing to SIGKILL it."
        )

    # Launch Telegram in an independent systemd user service.
    subprocess.run(
        [
            "systemd-run",
            "--user",
            "--no-block",
            "--collect",
            "--unit=caelestia-telegram-desktop",
            *launch_command,
        ],
        check=True,
        capture_output=True,
        text=True,
    )

    logging.info("Telegram relaunched using %s", " ".join(launch_command))

    # Wait for its new window and restore the previous workspace.
    restored = restore_telegram_workspace(previous_workspace, timeout)

    if restored:
        print("Telegram restarted and returned to its previous workspace.")
    else:
        print("Telegram restarted, but workspace restoration failed. Check manager.log.")

    return True


DEBOUNCE_SECONDS = 3.0

# A scheduled worker is considered lost (e.g. its transient unit failed to
# start) once this long has passed since its expected fire time; the next
# event then plans a fresh worker instead of waiting forever.
DEBOUNCE_WORKER_GRACE_SECONDS = 15.0

# Bounded retries after a failed theme service start: the worker re-arms
# itself a couple of times, then gives up with a clear diagnostic instead
# of looping forever against an unavailable service.
DEBOUNCE_GENERATION_MAX_RETRIES = 2
DEBOUNCE_GENERATION_RETRY_SECONDS = 2.0

# systemd's default timer accuracy window is one minute, which would smear
# the debounce fire time. Ask for 100 ms resolution explicitly.
DEBOUNCE_TIMER_ACCURACY = "AccuracySec=100ms"


def _read_debounce_state(lock) -> dict:
    """Read the debounce state while the caller holds the flock."""
    lock.seek(0)
    text = lock.read().strip()
    if not text:
        return {}
    try:
        state = json.loads(text)
    except json.JSONDecodeError:
        # Leftover state from an older version (a bare timestamp): ignore it.
        return {}
    return state if isinstance(state, dict) else {}


def _write_debounce_state(lock, state: dict) -> None:
    """Merge ``state`` into the persisted debounce state (caller holds flock).

    The merge is deliberate: callers pass only the keys they change, and
    keys they do not mention (notably the ``rev`` revision counter that
    generations rely on to detect events arriving mid-build) must survive
    untouched.
    """
    lock.seek(0)
    text = lock.read().strip()
    merged: dict = {}
    if text:
        try:
            existing = json.loads(text)
            if isinstance(existing, dict):
                merged = existing
        except json.JSONDecodeError:
            # Leftover state from an older version: replace it wholesale.
            pass
    merged.update(state)
    lock.seek(0)
    lock.truncate()
    lock.write(json.dumps(merged))
    lock.flush()


def _schedule_debounce_worker(delay: float) -> bool:
    """Start a transient user service that runs the trigger worker after delay.

    The unit name is unique per scheduling and ``--collect`` reaps it once
    it has finished, so re-scheduling never collides with a finished unit.
    The timer accuracy is pinned to 100 ms so the fire time does not drift
    into systemd's default one-minute accuracy window.

    Returns True only when systemd-run confirmed the scheduling; callers
    must not leave a "worker exists" marker behind on failure.
    """
    unit = f"caelestia-telegram-debounce-{os.getpid()}-{int(time.time() * 1000)}"
    command = [
        "systemd-run", "--user", "--quiet", "--collect",
        f"--unit={unit}",
        f"--on-active={delay:.2f}",
        f"--timer-property={DEBOUNCE_TIMER_ACCURACY}",
        "--", sys.executable, str(Path(__file__).resolve()),
        "trigger", "--debounce-worker",
    ]
    try:
        result = subprocess.run(
            command,
            check=False,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            text=True,
        )
    except OSError:
        logging.warning(
            "Could not schedule the debounced trigger worker; "
            "systemd-run failed to start.",
            exc_info=True,
        )
        return False
    if result.returncode != 0:
        logging.warning(
            "systemd-run failed to schedule the debounced trigger worker "
            "(exit code %s): %s",
            result.returncode,
            (result.stderr or "").strip(),
        )
        return False
    return True


def _trigger_debounce_event() -> None:
    """Record a Caelestia event and keep at most one worker pending.

    Every event pushes the debounce deadline forward and bumps the ``rev``
    revision counter (the generations use it to detect events that arrived
    while they were running). The already scheduled worker re-reads the
    deadline when it fires, so a burst of events collapses into a single
    final rebuild without spawning extra timers and without losing the
    last event's state.
    """
    now = time.time()
    deadline = now + DEBOUNCE_SECONDS
    with LOCK_FILE.open("a+", encoding="utf-8") as lock:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
        state = _read_debounce_state(lock)
        rev = state.get("rev")
        if not isinstance(rev, int) or isinstance(rev, bool):
            rev = 0
        worker_at = state.get("worker")
        worker_pending = (
            isinstance(worker_at, (int, float))
            and not isinstance(worker_at, bool)
            and worker_at + DEBOUNCE_WORKER_GRACE_SECONDS > now
        )
        if not worker_pending:
            # No live worker (or the previous one is lost): plan one for
            # the end of the debounce window.
            worker_at = deadline
        _write_debounce_state(
            lock,
            {"deadline": deadline, "worker": worker_at, "rev": rev + 1},
        )

    if worker_pending:
        return

    # Schedule outside the lock: the worker re-reads the state file when
    # it fires. If scheduling fails, re-arm with a bounded retry: a newer
    # event may have extended the deadline while this scheduling attempt
    # was in flight, and simply dropping the marker would orphan it.
    if not _schedule_debounce_worker(DEBOUNCE_SECONDS):
        _rearm_worker_after_failure(worker_at)


def _rearm_worker_after_failure(worker_marker) -> bool:
    """Re-arm a worker after a failed ``systemd-run`` scheduling attempt.

    A scheduling failure must not orphan the pending deadline: while this
    attempt was in flight, a newer event may have extended the deadline in
    the state file (relying on this worker marker to be scheduled). So the
    handler re-reads the state and, when the marker still belongs to the
    failed attempt, schedules a replacement worker for whatever deadline is
    pending now — instead of just dropping the marker.

    The retry chain shares the ``retries`` budget with generation-start
    failures and is bounded by ``DEBOUNCE_GENERATION_MAX_RETRIES``: once
    exhausted the pending deadline is cleared with a clear error log, so no
    unhandled deadline remains and the next Caelestia event starts fresh.
    If the marker no longer matches, a newer attempt or event owns the
    state and is left untouched.

    Returns True when a replacement worker was scheduled successfully.
    """
    while True:
        with LOCK_FILE.open("a+", encoding="utf-8") as lock:
            fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
            state = _read_debounce_state(lock)
            if state.get("worker") != worker_marker:
                # A newer attempt or event owns the state now: leave its
                # marker and deadline alone.
                logging.info(
                    "Skipping the worker re-arm: the debounce state now "
                    "belongs to a newer event or attempt."
                )
                return False
            deadline = state.get("deadline")
            if not isinstance(deadline, (int, float)) or isinstance(deadline, bool):
                # Nothing pending anywhere: just drop this stale marker.
                state["worker"] = None
                _write_debounce_state(lock, state)
                return False
            retries = state.get("retries")
            if not isinstance(retries, int) or isinstance(retries, bool):
                retries = 0
            if retries >= DEBOUNCE_GENERATION_MAX_RETRIES:
                logging.error(
                    "Worker scheduling failed %d time(s); giving up until "
                    "the next Caelestia event (pending deadline dropped). "
                    "Check manager.log and systemd-run.",
                    DEBOUNCE_GENERATION_MAX_RETRIES,
                )
                _write_debounce_state(
                    lock, {"deadline": None, "worker": None, "retries": 0}
                )
                return False
            retries += 1
            retry_at = time.time() + DEBOUNCE_GENERATION_RETRY_SECONDS
            _write_debounce_state(
                lock,
                {"deadline": deadline, "worker": retry_at, "retries": retries},
            )

        worker_marker = retry_at
        if _schedule_debounce_worker(DEBOUNCE_GENERATION_RETRY_SECONDS):
            return True
        # The replacement scheduling failed too: loop and re-arm again,
        # still bounded by the retry budget.


def _run_debounce_worker() -> None:
    """Fire-time half of the debounce: rebuild once the window has passed.

    If newer events pushed the deadline forward, the worker re-schedules
    itself instead of rebuilding too early. The flock is always released
    before any systemd call, so scheduling a replacement worker can never
    deadlock against the lock it holds itself.
    """
    reschedule_after: float | None = None
    with LOCK_FILE.open("a+", encoding="utf-8") as lock:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
        now = time.time()
        state = _read_debounce_state(lock)
        deadline = state.get("deadline")
        if not isinstance(deadline, (int, float)) or isinstance(deadline, bool):
            # No pending deadline: nothing was planned (or another worker
            # already consumed it).
            return
        if now < deadline:
            # The window was extended after this worker was scheduled;
            # re-check closer to the new deadline.
            reschedule_after = deadline - now
            _write_debounce_state(
                lock,
                {
                    "deadline": deadline,
                    "worker": deadline,
                    "retries": state.get("retries"),
                },
            )
        else:
            # Window passed; consume the deadline so the next event plans
            # a fresh worker. Keep the retry counter: it bounds repeated
            # start failures and is reset once a start succeeds.
            _write_debounce_state(
                lock,
                {
                    "deadline": None,
                    "worker": None,
                    "retries": state.get("retries"),
                },
            )

    if reschedule_after is not None:
        if not _schedule_debounce_worker(reschedule_after):
            # Rescheduling failed: re-arm with the same bounded,
            # ownership-checked protocol — a newer event may have extended
            # the deadline while this attempt was in flight, and simply
            # dropping the marker would orphan it.
            _rearm_worker_after_failure(deadline)
        return

    try:
        _start_theme_generation()
    except (OSError, subprocess.SubprocessError):
        logging.exception(
            "Theme generation could not be started after the debounce "
            "window passed; scheduling a bounded retry."
        )
        _retry_generation_after_failure(deadline)
        return

    # Generation started cleanly: reset the retry budget so future
    # failures get the full retry allowance again.
    with LOCK_FILE.open("a+", encoding="utf-8") as lock:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
        state = _read_debounce_state(lock)
        if state.get("deadline") is None and state.get("retries") is not None:
            state["retries"] = None
            _write_debounce_state(lock, state)


def _retry_generation_after_failure(deadline: float) -> None:
    """Re-arm the debounce worker a bounded number of times after a failed start.

    The worker consumed its deadline before starting the generation, so a
    failed ``systemctl start`` would otherwise lose the last event. This
    re-arms a short retry while keeping the original deadline, but only
    when no newer event has replaced the state in the meantime: a newer
    event plans (or extends) its own worker and must never be overwritten.
    Once the retry budget is exhausted the state is cleared so the next
    Caelestia event can plan a fresh worker.
    """
    with LOCK_FILE.open("a+", encoding="utf-8") as lock:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
        state = _read_debounce_state(lock)
        if state.get("deadline") is not None:
            # A newer event arrived during the failure handling and owns
            # the state now: leave its (newer) deadline and worker alone.
            logging.info(
                "Skipping the generation retry: a newer event already "
                "replaced the debounce state."
            )
            return
        retries = state.get("retries")
        if not isinstance(retries, int) or isinstance(retries, bool):
            retries = 0
        if retries >= DEBOUNCE_GENERATION_MAX_RETRIES:
            logging.error(
                "Theme generation start failed %d time(s); giving up until "
                "the next Caelestia event. Check manager.log and the state "
                "of caelestia-telegram-theme.service.",
                DEBOUNCE_GENERATION_MAX_RETRIES,
            )
            _write_debounce_state(
                lock, {"deadline": None, "worker": None, "retries": 0}
            )
            return
        retries += 1
        retry_at = time.time() + DEBOUNCE_GENERATION_RETRY_SECONDS
        _write_debounce_state(
            lock, {"deadline": deadline, "worker": retry_at, "retries": retries}
        )

    if not _schedule_debounce_worker(DEBOUNCE_GENERATION_RETRY_SECONDS):
        # The retry could not be scheduled either: hand over to the same
        # bounded, ownership-checked re-arm protocol.
        _rearm_worker_after_failure(retry_at)


def _generation_lock_held() -> bool:
    """Check (non-blocking) whether a theme generation is currently running.

    Returns True when another process holds the generation lock.  The check
    is advisory: the authoritative serialisation is the flock held by
    ``generate()`` itself.
    """
    GENERATE_LOCK_FILE.parent.mkdir(parents=True, exist_ok=True)
    with GENERATE_LOCK_FILE.open("a+", encoding="utf-8") as gen_lock:
        try:
            fcntl.flock(gen_lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return True
        return False


def _start_theme_generation() -> None:
    """Start the theme service in the mode matching the current state.

    When a generation is already in progress the start request is skipped:
    systemd would merge it into the running transaction and the event
    would be silently lost.  The running generation re-checks the event
    revision when it finishes (``_catch_up_after_generation``) and queues
    exactly one catch-up if newer events arrived, so nothing is dropped.
    """
    if _generation_lock_held():
        logging.info(
            "A theme generation is already in progress; skipping this "
            "start request — the running generation will pick up any "
            "newer state when it finishes."
        )
        return

    # Auto-detect whether colors changed by comparing scheme.json MD5
    # against the last stored snapshot.
    current_md5 = scheme_md5()
    stored_md5 = stored_scheme_md5()

    if current_md5 is None or current_md5 != stored_md5:
        mode = "full"
    else:
        mode = "bg-only"

    logging.info("trigger mode=%s (scheme_md5=%s)", mode, current_md5)

    subprocess.run(
        ["systemctl", "--user", "set-environment", f"CAELESTIA_MODE={mode}"],
        check=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    subprocess.run(
        ["systemctl", "--user", "start", "--no-block",
         "caelestia-telegram-theme.service"],
        check=True,
    )


def trigger(debounce_worker: bool = False) -> None:
    # Import the compositor/session environment into the user systemd manager,
    # because services do not automatically inherit the hook's environment.
    names = (
        "WAYLAND_DISPLAY", "DISPLAY", "XAUTHORITY", "XDG_RUNTIME_DIR",
        "DBUS_SESSION_BUS_ADDRESS", "XDG_CURRENT_DESKTOP", "XDG_SESSION_TYPE",
        "WALLPAPER_PATH",
    )
    present = [name for name in names if os.environ.get(name)]
    if present:
        subprocess.run(
            ["systemctl", "--user", "import-environment", *present],
            check=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )

    APP_STATE.mkdir(parents=True, exist_ok=True)
    if debounce_worker:
        _run_debounce_worker()
    else:
        _trigger_debounce_event()


def _scheme_description(cfg: dict) -> str:
    """Describe the active Caelestia scheme for the status output."""
    scheme_path = Path(cfg["scheme_file"]).expanduser()
    try:
        scheme = json.loads(scheme_path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return "scheme file not found"
    except (OSError, json.JSONDecodeError) as exc:
        return f"scheme file unreadable: {exc}"
    name = scheme.get("name", "unknown")
    flavour = scheme.get("flavour", "?")
    mode = scheme.get("mode", "?")
    variant = scheme.get("variant", "?")
    return f"{name} ({flavour}, {mode}, {variant})"


def _scheme_checksum_state() -> str:
    """Compare the current scheme checksum against the last generation."""
    current = scheme_md5()
    if current is None:
        return "scheme file not found"
    stored = stored_scheme_md5()
    if stored is None:
        return "not stored yet (theme never generated)"
    if current == stored:
        return "up to date"
    return "changed since the last generation"


def _archive_wallpaper_status(output_path: Path, background: dict) -> str:
    """Describe the wallpaper the theme archive *actually* contains.

    The configuration only describes the desired behaviour; this helper
    inspects the real archive so a failed generation, a stale archive or
    a corrupted file is reported honestly instead of being masked by a
    "bundled"/"not bundled" claim derived from config alone.  When the
    wallpaper is bundled and enabled, the image is also checked for
    decodability (a damaged JPEG is reported as such); without Pillow the
    check is skipped and reported as "not verified" rather than assumed
    to pass.  The archive is only ever read, never modified, and read
    errors never raise.
    """
    enabled = bool(background.get("enabled"))
    settings = (
        f"enabled in config (blur={background.get('blur_radius')}, "
        f"brightness={background.get('brightness')})"
    )

    if not output_path.exists():
        if enabled:
            return f"{settings}; archive not generated yet"
        return "not bundled (Telegram keeps its own)"

    # Whether the bundled wallpaper image actually decodes: True/False when
    # Pillow is available, None when the check could not run (Pillow
    # missing), plus a flag for wallpaper members that cannot even be read.
    image_ok: bool | None = None
    image_read_failed = False
    try:
        with zipfile.ZipFile(output_path, "r") as archive:
            bad = archive.testzip()
            names = set(archive.namelist()) if bad is None else set()
            if bad is None and enabled and "background.jpg" in names:
                # testzip() verified the member's CRC above, so this read
                # can only fail on I/O errors; a broken read is reported as
                # a damaged wallpaper, never raised.
                try:
                    image_ok = _image_payload_is_valid(
                        archive.read("background.jpg")
                    )
                except (zipfile.BadZipFile, OSError):
                    image_read_failed = True
    except zipfile.BadZipFile:
        return "archive is corrupted (not a valid ZIP); regenerate the theme"
    except zlib.error:
        # The ZIP structure is intact but a DEFLATE stream is damaged:
        # decompression fails with zlib.error (neither BadZipFile nor
        # OSError), so report it as corrupted data instead of leaking a
        # traceback.
        return (
            "archive is corrupted (damaged compressed data); "
            "regenerate the theme"
        )
    except NotImplementedError:
        return (
            "archive uses an unsupported compression method; "
            "regenerate the theme"
        )
    except OSError:
        return "archive is not readable; regenerate the theme"

    if bad is not None:
        return (
            f"archive is corrupted (damaged member: {bad}); "
            "regenerate the theme"
        )
    if "colors.tdesktop-theme" not in names:
        return (
            "archive is invalid (missing colors.tdesktop-theme); "
            "regenerate the theme"
        )

    has_background = "background.jpg" in names
    if enabled and has_background:
        bundled = (
            f"bundled (blur={background.get('blur_radius')}, "
            f"brightness={background.get('brightness')}"
        )
        if image_read_failed:
            return (
                f"{bundled}) but the wallpaper member is unreadable; "
                "regenerate the theme"
            )
        if image_ok is False:
            return (
                f"{bundled}) but the wallpaper image is damaged or not "
                "recognised; regenerate the theme"
            )
        if image_ok is None:
            # Pillow is unavailable: say so instead of claiming the image
            # is fine (the archive structure itself was verified above).
            return (
                f"{bundled}); image decoding not verified "
                "(Pillow is not installed)"
            )
        return f"{bundled})"
    if enabled:
        return (
            f"{settings} but missing from the archive; the last generation "
            "may have failed — check the log"
        )
    if has_background:
        return (
            "disabled in config but still present in the archive "
            "(stale; regenerate the theme to apply)"
        )
    return "not bundled (Telegram keeps its own)"


def status_lines() -> list[str]:
    """Collect the lines printed by the ``status`` action."""
    cfg = load_config()
    background = cfg.get("background", {})
    wallpaper_mode = _archive_wallpaper_status(
        Path(cfg["output_file"]).expanduser(), background
    )

    output_path = Path(cfg["output_file"]).expanduser()
    try:
        built = time.strftime(
            "%Y-%m-%d %H:%M:%S", time.localtime(output_path.stat().st_mtime)
        )
        output = f"{output_path} (last built {built})"
    except FileNotFoundError:
        output = f"{output_path} (not generated yet)"

    pids = telegram_pids()
    running = "yes (" + ", ".join(str(pid) for pid in pids) + ")" if pids else "no"

    return [
        f"Output: {output}",
        f"Telegram running: {running}",
        f"Telegram binary: {cfg['telegram_binary']}",
        f"Wallpaper: {wallpaper_mode}",
        f"Scheme: {_scheme_description(cfg)}",
        f"Scheme checksum: {_scheme_checksum_state()}",
        f"Log: {LOG_FILE}",
    ]


def configure(
    wallpaper: bool | None = None,
    blur: float | None = None,
    brightness: float | None = None,
    rebuild: bool = True,
) -> None:
    """Configure wallpaper inclusion and processing.

    When any of the keyword arguments is given, or ``rebuild`` is False
    (``--no-rebuild``), the change is applied non-interactively and saved;
    otherwise the user is asked interactively. ``rebuild=False`` skips the
    theme-rebuild request.
    """
    if blur is not None and not 0 <= blur <= 100:
        raise ValueError(f"Blur radius must be between 0 and 100, got {blur:g}")
    if brightness is not None and not 0 <= brightness <= 2:
        raise ValueError(f"Brightness must be between 0 and 2, got {brightness:g}")

    config = load_config()
    background = config["background"]
    non_interactive = (
        wallpaper is not None or blur is not None or brightness is not None
        or not rebuild
    )

    def ask_bool(prompt: str, current: bool) -> bool:
        default = "Y/n" if current else "y/N"
        while True:
            answer = input(f"{prompt} [{default}]: ").strip().lower()
            if not answer:
                return current
            if answer in ("y", "yes"):
                return True
            if answer in ("n", "no"):
                return False
            print("Please enter y or n.")

    def ask_float(
        prompt: str,
        current: float,
        minimum: float,
        maximum: float,
    ) -> float:
        while True:
            answer = input(f"{prompt} [{current:g}]: ").strip()
            if not answer:
                return current
            try:
                value = float(answer)
            except ValueError:
                print("Please enter a valid number.")
                continue
            if minimum <= value <= maximum:
                return value
            print(f"Enter a value between {minimum:g} and {maximum:g}.")

    if non_interactive:
        if wallpaper is not None:
            background["enabled"] = wallpaper
        if background["enabled"]:
            if blur is not None:
                background["blur_radius"] = blur
            if brightness is not None:
                background["brightness"] = brightness
    else:
        print("\nCaelestia Telegram Theme — wallpaper settings")
        print("==============================================")
        print("Current settings:")
        print(f"  Include wallpaper: {'yes' if background['enabled'] else 'no'}")
        print(f"  Blur radius:       {background['blur_radius']:g}")
        print(f"  Brightness:        {background['brightness']:g}")
        print()
        print("If wallpaper inclusion is disabled, the theme contains colours only.")
        print("Blur 0 and brightness 1.0 preserve the wallpaper's appearance.")
        print()

        background["enabled"] = ask_bool(
            "Include the current Caelestia wallpaper in the theme?",
            background["enabled"],
        )

        if background["enabled"]:
            print("\nWallpaper processing (press Enter to keep the current value):")
            background["blur_radius"] = ask_float(
                "Blur radius in pixels (0 = no blur, range 0–100)",
                float(background["blur_radius"]),
                0,
                100,
            )
            background["brightness"] = ask_float(
                "Brightness multiplier (1 = unchanged, range 0–2)",
                float(background["brightness"]),
                0,
                2,
            )

    print("\nNew settings:")
    print(f"  Include wallpaper: {'yes' if background['enabled'] else 'no'}")
    if background["enabled"]:
        print(f"  Blur radius:       {background['blur_radius']:g}")
        print(f"  Brightness:        {background['brightness']:g}")

    CONFIG_FILE.parent.mkdir(parents=True, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(
        prefix=CONFIG_FILE.name + ".",
        suffix=".tmp",
        dir=CONFIG_FILE.parent,
    )
    temp_path = Path(temp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as file:
            json.dump(config, file, indent=4, ensure_ascii=False)
            file.write("\n")
        os.replace(temp_path, CONFIG_FILE)
    finally:
        temp_path.unlink(missing_ok=True)

    print(f"\nConfiguration saved: {CONFIG_FILE}")

    if not rebuild:
        print("\nRebuild skipped (--no-rebuild).")
        print("Apply the new settings later with: caelestia-telegram-theme trigger")
        return

    if background["enabled"]:
        try:
            import PIL  # noqa: F401
        except ImportError:
            print(
                "\nPillow is not installed. Settings were saved, but the theme "
                "cannot be rebuilt until Pillow is installed:"
            )
            print("  sudo pacman -S python-pillow")
            return

    print("\nRequesting theme rebuild...")
    try:
        trigger()
    except Exception as exc:
        print(f"Could not start the rebuild service: {exc}")
        print("You can retry with: caelestia-telegram-theme trigger")
        return

    print("Rebuild request sent to the user systemd service.")
    print("Check progress with:")
    print("  systemctl --user status caelestia-telegram-theme.service")
    print("  journalctl --user -u caelestia-telegram-theme.service -e")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "action",
        choices=("generate", "update", "trigger", "status", "configure"),
    )
    parser.add_argument(
        "--mode",
        choices=("full", "bg-only"),
        default="full",
        help="Generation mode: 'full' regenerates colors + wallpaper; "
             "'bg-only' only refreshes the wallpaper inside the current archive (default: full)",
    )
    parser.add_argument(
        "--wallpaper",
        dest="wallpaper",
        action="store_true",
        default=None,
        help="configure: include the wallpaper in the theme (non-interactive)",
    )
    parser.add_argument(
        "--no-wallpaper",
        dest="wallpaper",
        action="store_false",
        help="configure: exclude the wallpaper (non-interactive)",
    )
    parser.add_argument(
        "--blur",
        type=float,
        default=None,
        metavar="0-100",
        help="configure: blur radius in pixels (0 = no blur; non-interactive)",
    )
    parser.add_argument(
        "--brightness",
        type=float,
        default=None,
        metavar="0-2",
        help="configure: brightness multiplier (1 = unchanged; non-interactive)",
    )
    parser.add_argument(
        "--no-rebuild",
        action="store_true",
        help="configure: save the settings without requesting a rebuild",
    )
    parser.add_argument(
        "--debounce-worker",
        action="store_true",
        help=argparse.SUPPRESS,  # internal: fire-time half of the debounce
    )
    args = parser.parse_args()
    setup_logging()
    try:
        if args.action == "generate":
            generate(mode=args.mode)
        elif args.action == "update":
            generate(mode=args.mode)
            restart_telegram()
        elif args.action == "trigger":
            trigger(debounce_worker=args.debounce_worker)
        elif args.action == "status":
            for line in status_lines():
                print(line)
        elif args.action == "configure":
            configure(
                wallpaper=args.wallpaper,
                blur=args.blur,
                brightness=args.brightness,
                rebuild=not args.no_rebuild,
            )
        return 0
    except Exception as exc:
        logging.exception("Action %s failed: %s", args.action, exc)
        print(f"Error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
