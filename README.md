# Caelestia Telegram Theme

![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)
![Platform: Arch Linux](https://img.shields.io/badge/platform-Arch%20Linux-1793D1?logo=archlinux&logoColor=white)
![Python 3](https://img.shields.io/badge/python-3-3776AB?logo=python&logoColor=white)

Automatically builds a Telegram Desktop `.tdesktop-theme` archive from the
current Caelestia Material 3 palette and current wallpaper, and keeps
Telegram in sync as the palette or wallpaper changes.


## Preview
![Screenshot 1: example with my wallpapers](images/screen1.png)
![Screenshot 2: example with my wallpapers](images/screen2.png)
![Screenshot 3: example with my wallpapers](images/screen3.png)

## Features

- Maps Caelestia's Material 3 roles to Telegram Desktop colour keys
  (dialogs, sidebar, messages, menu, notifications, scrollbars, …).
- Derives Telegram's eight accent colours from the scheme, so member names
  inside messages, quote/reply accents and the coloured reply palette
  follow the palette (see [Peer accent colours](#peer-accent-colours)).
- Keeps the selection overlays semi-transparent (Telegram reads 8-digit
  `RRGGBBAA` colours), so selected photos and stickers stay recognisable
  under the highlight.
- Bundles the current wallpaper into the theme archive (enabled by
  default), optionally blurred and darkened for readability.
- Validates the archive before atomically replacing the previous one.
- Supports Telegram's automatic theme reload when the generated archive is
  atomically replaced; no Telegram restart is needed for palette or wallpaper
  changes.
- Keeps an explicit `update` command for cases where a full Telegram restart
  is desired, restoring its window to the previous Hyprland workspace.
- Hooks into Caelestia's `wallpaper.postHook` and `theme.postHook` via a
  user systemd oneshot service, with debouncing to collapse bursts of events.
- Provides an interactive `configure` command for wallpaper processing,
  plus non-interactive flags (`--wallpaper`, `--blur`, `--brightness`,
  `--no-rebuild`) for scripting.

## Requirements

- CachyOS / Arch Linux with the Caelestia CLI available as `caelestia`
- Python 3.10 or newer
- systemd user session
- Telegram Desktop (needed to view the theme; it is not required by the installer
  or by theme generation itself). Hot reload was manually verified with version
  `7.4.4-1.1`; this is a tested reference version, not a declared minimum.
- **`python-pillow`** — required by the default configuration
  (`background.enabled=true`). The installer offers to install it via
  `pacman`. If you disable wallpaper processing later, Pillow is not needed.
- Current wallpaper must be JPG, JPEG, PNG, WebP, AVIF, BMP or TIFF

No other Python third-party packages are required.

## Install

From the extracted project directory:

```bash
chmod +x install.sh uninstall.sh
./install.sh
```

The installer:

- checks for Python 3.10+, `systemctl` and `caelestia`; it does not require
  Telegram's executable to be at a fixed path — native, Snap and Flatpak
  installs are all detected;
- checks for Pillow and, if missing, offers to install `python-pillow` via
  `pacman` (needed because wallpaper processing is on by default);
- copies the generator (all modules from `src/`) to
  `~/.local/share/caelestia-telegram-theme/`;
- installs a launcher in `~/.local/bin/`;
- installs a user systemd oneshot service;
- merges hooks into `~/.config/caelestia/cli.json` without replacing
  unrelated settings;
- does **not** create `~/.config/caelestia-telegram-theme/config.json` —
  defaults live in `src/config.py`, and the file only appears when you run
  `caelestia-telegram-theme configure`;
- does not edit `hypr-user.lua`.

If you declined the Pillow installation, `generate` will fail under the
default configuration; either install `python-pillow` later or disable
wallpaper processing with `caelestia-telegram-theme configure`.

## First-time Telegram setup

Generate the theme:

```bash
~/.local/bin/caelestia-telegram-theme generate
```

The output is:

```text
~/.local/share/caelestia-telegram-theme/current.tdesktop-theme
```

In Telegram Desktop, import this file once via **Settings → Chat Settings →
Choose from file**. The generated file is a ZIP archive with the required
`.tdesktop-theme` extension and contains `colors.tdesktop-theme` plus, by
default, the current wallpaper as `background.jpg`.

The existing imported plain-text theme is not automatically converted in
Telegram's settings. Select the new archive once. Future generations replace
the same archive path atomically.

## Wallpaper processing

`background.enabled` is `true` by default: the current Caelestia wallpaper
is bundled into the archive as `background.jpg` and updated whenever the
palette or wallpaper changes.

When enabled:

1. the current wallpaper is auto-oriented from EXIF;
2. `GaussianBlur(background.blur_radius)` is applied (`0`–`100`);
3. `Brightness(background.brightness)` is applied (`0`–`2`, `1.0` =
   unchanged);
4. if necessary, the image is first resized to stay below Telegram Desktop's
   25 Mi-pixel background limit (the generator uses a 24 Mi-pixel safety
   margin);
5. the result is encoded as JPEG and bundled as `background.jpg`,
   iteratively downscaled and re-encoded until it fits under 4 MiB
   (the complete theme archive must stay below 5 MiB).

Set `blur_radius=0` and `brightness=1` to bundle the **current wallpaper
unmodified** — Telegram then shows exactly what Caelestia shows.

If you set `background.enabled=false`, the archive contains only
`colors.tdesktop-theme`, and Telegram keeps whichever background you have
selected in **Settings → Chat Settings** (its built-in default if none).

Wallpaper processing needs Pillow. The supported source formats are JPG,
JPEG, PNG, WebP, AVIF, BMP and TIFF; the output is always converted to JPEG
(`background.jpg`). WebP, AVIF and TIFF depend on optional codecs in the
installed Pillow build — if your build lacks a codec for a format,
wallpapers in that format cannot be processed (the unit tests skip those
formats explicitly rather than silently widening coverage). GIF and other
animated formats are not supported. Interactive helper:

```bash
caelestia-telegram-theme configure
```

The command asks for `enabled`, and when enabled also for `blur_radius` and
`brightness`, and warns if Pillow is missing.

For scripts, the same settings can be applied non-interactively; passing any
of these flags — or `--no-rebuild` on its own — skips the prompts:

```bash
caelestia-telegram-theme configure --no-wallpaper --no-rebuild
caelestia-telegram-theme configure --wallpaper --blur 8 --brightness 0.8
```

## Automatic updates

The installer adds the same hook to both `wallpaper.postHook` and
`theme.postHook` in `~/.config/caelestia/cli.json`. Caelestia runs the hook,
which imports the graphical session environment into the user systemd
manager and starts `caelestia-telegram-theme.service`.

The service:

1. reads `~/.local/state/caelestia/scheme.json`;
2. gets the wallpaper from `caelestia shell wallpaper get`, falling back to
   `WALLPAPER_PATH` or legacy state files;
3. **auto-detects** whether colours changed by comparing the current scheme.json
   MD5 checksum against a stored value (`~/.local/state/caelestia-telegram-theme/scheme.md5`):
   - if the checksum **differs**, runs a **full** rebuild (colours + wallpaper);
   - if the checksum is **unchanged**, runs a **bg-only** update (wallpaper only),
     which skips colour generation and completes faster;
4. processes the wallpaper if `background.enabled=true`;
5. builds and validates the archive;
6. atomically replaces the generated `.tdesktop-theme` archive.

Telegram Desktop automatically reloads the imported theme when that file is
replaced, so palette and wallpaper changes apply without restarting Telegram.
If Telegram is not running, the theme is still generated and will be available
when Telegram is opened.

Validation happens before the replacement: a generated archive that is over
Telegram's 5 MiB limit, a corrupted ZIP, missing `colors.tdesktop-theme`, or
carrying a wallpaper that is not a decodable image is rejected and its
temporary file removed — an invalid candidate never replaces a working
archive.

Rapid successive events (for example, a wallpaper crossfade or a burst of
palette changes) are **debounced**: each event pushes the generation
deadline forward in a small state file, but at most one worker is pending
at a time, and when it fires it always reads the latest deadline — so a
burst collapses into a single theme rebuild with the latest state. The
debounce window is 3 seconds and is coordinated through a short-lived
`systemd-run` timer unit (`--on-active=3` with an explicit
`AccuracySec=100ms`, so the fire time does not drift into systemd's
default one-minute accuracy window). The unit is named
`caelestia-telegram-debounce-<pid>-<timestamp-ms>` and is reaped by
`--collect` once finished, so no polling processes are left behind.

If scheduling or starting the worker fails, the failure is logged and the
event is not lost: the trigger re-arms a replacement worker through an
ownership-checked, bounded retry (2 retries, 2 s apart) and then gives up
with a clear diagnostic instead of orphaning the pending deadline. A newer
deadline recorded by a later event is never overwritten by the worker.

Generations are serialised against each other by a lock file
(`generate.lock`, held for the whole build), so the archive is never
written twice in parallel. Every external event also bumps a revision
counter in the debounce state; a running generation re-checks that counter
when it finishes and, if newer events arrived during the build, queues
exactly one catch-up generation through the same debounce protocol —
whether the build succeeded or failed. A worker never starts a second
generation while one is in flight; the running generation picks the
pending state up at the end, so an event that arrived mid-build is not
silently dropped. This is a bounded guarantee, not an absolute one:
repeated scheduling or start failures are retried within the same budget —
up to two retries after the initial attempt (three attempts maximum) — and,
once exhausted, are reported with a clear error log and
the pending deadline is cleared — the archive then keeps the last
successfully built state until the next Caelestia event starts a fresh
attempt. Quiet follow-up generations stop the chain (no generation loops).

> **Note:** The systemd unit passes `${CAELESTIA_MODE:-full}` to the generator.
> `trigger()` sets this environment variable dynamically based on the MD5 check,
> so manual intervention is rarely needed. You can override it manually with
> `systemctl --user set-environment CAELESTIA_MODE=bg-only` before triggering.

## Commands

```bash
caelestia-telegram-theme generate   # Build/replace theme; Telegram hot-reloads it
caelestia-telegram-theme generate --mode bg-only  # Only refresh wallpaper (keep existing colors)
caelestia-telegram-theme update     # Build theme and explicitly restart Telegram if running
caelestia-telegram-theme trigger    # Trigger the user systemd service
caelestia-telegram-theme status     # Output path, Telegram process, actual archive wallpaper
                                    #   state, scheme & checksum state
caelestia-telegram-theme configure  # Interactively edit config.json (or use flags:
                                    #   --wallpaper / --no-wallpaper, --blur, --brightness,
                                    #   --no-rebuild)
```

### Generation modes

`generate` accepts `--mode full|bg-only`:

- **`full`** (default) — regenerates the color palette from Caelestia's scheme *and* processes the wallpaper. Use this when colours or the background have changed.
- **`bg-only`** — skips colour generation entirely; only re-processes and bundles the current wallpaper into the existing archive. Significantly faster because it avoids Material 3 palette computation.

Example: after changing `background.blur_radius` or `brightness` in config but keeping the same Caelestia palette, run `generate --mode bg-only`.

If `~/.local/bin` is not in `PATH`, use the full path.

Logs:

```text
~/.local/state/caelestia-telegram-theme/manager.log
```

Service status:

```bash
systemctl --user status caelestia-telegram-theme.service
journalctl --user -u caelestia-telegram-theme.service -e
```

Pending debounce timers (transient units, reaped after they fire):

```bash
systemctl --user list-units 'caelestia-telegram-debounce-*' --all
```

### `status` diagnostics

The `Wallpaper:` line in `status` describes what the archive **actually**
contains, not what the configuration wants. Depending on the real archive
it reports, among other things: the wallpaper bundled with its active
blur/brightness; a wallpaper enabled in config but missing from the
archive (the last generation may have failed — check the log); a wallpaper
disabled and absent (Telegram keeps its own background); a stale wallpaper
(disabled but still present — regenerate); an archive that is not
generated yet, corrupted (invalid ZIP, damaged member, damaged compressed
data or unsupported compression method) or invalid (missing
`colors.tdesktop-theme`). When a
wallpaper is bundled, its image is additionally checked for
decodability: a damaged or unrecognisable image is reported as such, and
without Pillow the check is explicitly reported as not verified rather
than assumed to pass.

`status` only ever reads the archive — it never repairs it and never
raises a traceback on a broken file. If a wallpaper generation failed,
check the log and regenerate:

```bash
tail -n 50 ~/.local/state/caelestia-telegram-theme/manager.log
caelestia-telegram-theme generate
```

## Configuration

Optional file, created by `caelestia-telegram-theme configure` when you
change any default (the installer itself does not create it):

```text
~/.config/caelestia-telegram-theme/config.json
```

Example (equals the built-in defaults):

```json
{
  "scheme_file": "~/.local/state/caelestia/scheme.json",
  "output_file": "~/.local/share/caelestia-telegram-theme/current.tdesktop-theme",
  "telegram_binary": "/usr/bin/Telegram",
  "restart_timeout_seconds": 20,
  "background": {
    "enabled": true,
    "blur_radius": 12.0,
    "brightness": 0.72
  }
}
```

- `background.enabled` — bundle the wallpaper into the theme archive.
  `true` (default) means the current wallpaper is included; `false` means
  Telegram keeps its own background.
- `background.blur_radius` — Gaussian blur radius in pixels (`0`–`100`).
  `0` + `brightness=1` bundles the wallpaper unmodified.
- `background.brightness` — brightness multiplier (`0`–`2`, `1.0` =
  unchanged).
- `restart_timeout_seconds` — how long to wait for Telegram to exit before
  aborting (no `SIGKILL`).

Missing keys fall back to internal defaults (defined in `src/config.py`).
Missing Caelestia colour roles use explicit fallback roles; if no fallback
is available, generation fails without replacing the previous working
archive.

## Uninstall

```bash
./uninstall.sh
```

The uninstaller removes the service, launcher and only its own CLI hook
suffix, preserving unrelated CLI configuration. It intentionally preserves:

- the generated theme file (Telegram may still refer to it);
- `~/.config/caelestia-telegram-theme/config.json` (if you created one);
- logs under `~/.local/state/caelestia-telegram-theme/`.

## Peer accent colours

Telegram assigns each peer one of eight accent colours. This theme maps
them onto the scheme's accent roles:

- `historyPeer1–8NameFg` and `historyPeer1–8NameFgSelected` (peer name
  colour, including the selected-message variant) use the eight distinct
  accent roles `blue`, `mauve`, `green`, `peach`, `red`, `sky`, `teal`,
  `lavender`. These keys paint the member's name inside messages, the
  quote/reply block accents and the link colours of the coloured reply
  palette; chat-list names use a different key and are not affected. If a
  scheme lacks an accent role, the colour falls back to `primary`.
- `historyPeer1–8UserpicBg`/`UserpicBg2` are **not** photo-avatar
  backgrounds: in Telegram Desktop they paint the two-stop gradient behind
  the initials placeholder avatar shown when a peer has no photo
  (`EmptyUserpic`); a real photo avatar is never recoloured. They are
  mapped to scheme roles — the `primary`/`secondary`/`tertiary` families
  plus `success`/`error` and dim variants — so placeholder avatars follow
  the scheme, and `historyPeerUserpicFg` (the initials colour) to
  `onPrimary`.

## Notes

- This integration uses Caelestia CLI's documented `wallpaper.postHook` and
  `theme.postHook`; no Lua changes are required.
- `hypr-user.lua` is left untouched.
- The optional `update` command restarts Telegram. The app searches common
  executable names (`Telegram`, `telegram-desktop`,
  `telegram-desktop-bin`, `telegram`) automatically, and also detects Snap
  (`/snap/bin/telegram-desktop`) and Flatpak (`org.telegram.desktop`,
  launched via `flatpak run`) installs. For a custom install, set
  `telegram_binary` in config. The normal `generate` and hook-driven
  hot-reload workflow does not need the Telegram executable path.
- Theme import is a one-time operation for the generated archive path. Later
  atomic replacements of that same file are picked up by Telegram automatically.
- Wallpaper processing is on by default; install `python-pillow` or disable
  it with `configure` if you prefer not to use it.

## Tests

Run the standard-library test suite from the project root:

```bash
python3 -m unittest discover -s tests -v
```

The suite contains 99 tests covering colour generation and validation,
peer accent colours, the semi-transparent selection overlays (photos,
stickers, shared-files rows), configured
scheme checksums, Telegram executable discovery (including Snap and
Flatpak), archive generation, disabled wallpaper handling, oversized image
compression, trigger debouncing and event/generation race conditions
(scheduling-failure re-arms, mid-generation events, bounded catch-up
retries, concurrent generations, the full missed-worker catch-up
sequence), archive-corruption rejection (CRC damage, damaged DEFLATE
streams, unsupported compression, invalid wallpaper images), `status`
archive diagnostics including the wallpaper image decode check, an
end-to-end generation with
a real oversized wallpaper, and `configure` flags. CI runs the suite on
Python 3.10 and 3.12 and gates merges with `ruff check` (see `ruff.toml`).
Pillow is installed by the CI workflow for the image-processing tests.

## License

MIT — see [LICENSE](LICENSE). Copyright (c) 2026 trifanovede.
