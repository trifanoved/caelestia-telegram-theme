#!/usr/bin/env python3
"""Generate and apply a Caelestia-synchronised Telegram Desktop theme."""

from __future__ import annotations

import argparse
import fcntl
import json
import logging
import os
from pathlib import Path
import signal
import shutil
import subprocess
import sys
import tempfile
import time
import zipfile
import io
import hashlib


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

# Telegram Desktop rejects theme backgrounds larger than 25 Mi pixels.
# Keep a small margin to avoid version/platform edge cases.
MAX_WALLPAPER_PIXELS = 24 * 1024 * 1024


def find_telegram_binary() -> str:
    """Find a common Telegram Desktop executable, with the original path as fallback."""
    for command in ("Telegram", "telegram-desktop", "telegram-desktop-bin", "telegram"):
        candidate = shutil.which(command)
        if candidate:
            return candidate
    return "/usr/bin/Telegram"


# Retains the user's existing colour design while sourcing every value from
# Caelestia's Material 3 scheme. Fallbacks are only used if a role is absent.
COLOR_MAP = {
    "windowBg": ("surfaceContainerLow", "surfaceContainer"),
    "windowFg": ("onSurface", "text"),
    "windowBgOver": ("surfaceContainerHigh", "surfaceVariant"),
    "windowBgActive": ("primary", "surfaceTint"),
    "windowFgActive": ("onPrimary", "onSurface"),
    "windowActiveTextFg": ("primary", "surfaceTint"),
    "windowSubTextFg": ("onSurface", "text"),
    "topBarBg": ("surfaceContainer", "surface"),
    "titleBg": ("surfaceContainer", "surface"),
    "titleBgActive": ("surfaceContainer", "surface"),
    "dialogsBg": ("surfaceContainer", "surface"),
    "dialogsBgOver": ("surfaceContainerHigh", "surfaceVariant"),
    "dialogsBgActive": ("primaryContainer", "surfaceContainerHigh"),
    "dialogsNameFg": ("onSurface", "text"),
    "dialogsNameFgOver": ("onSurface", "text"),
    "dialogsNameFgActive": ("onPrimaryContainer", "onSurface"),
    "dialogsTextFg": ("onSurfaceVariant", "subtext1"),
    "dialogsTextFgActive": ("onPrimaryContainer", "onSurface"),
    "dialogsTextFgOver": ("onSurface", "text"),
    "dialogsTextFgService": ("primary", "surfaceTint"),
    "dialogsTextFgServiceOver": ("primary", "surfaceTint"),
    "dialogsTextFgServiceActive": ("onPrimaryContainer", "onSurface"),
    "dialogsDateFg": ("onSurfaceVariant", "subtext1"),
    "dialogsDateFgActive": ("onPrimaryContainer", "onSurface"),
    "filterInputInactiveBg": ("surfaceContainerHigh", "surfaceVariant"),
    "filterInputActiveBg": ("surfaceContainerHighest", "surfaceContainerHigh"),
    "filterInputBorderFg": ("outline", "outlineVariant"),
    "sideBarBg": ("surfaceContainer", "surfaceContainerLow"),
    "sideBarBgActive": ("primaryContainer", "surfaceContainerHigh"),
    "sideBarTextFg": ("onSurface", "text"),
    "sideBarTextFgActive": ("onPrimaryContainer", "onSurface"),
    "sideBarIconFg": ("onSurfaceVariant", "subtext1"),
    "sideBarIconFgActive": ("onPrimaryContainer", "onSurface"),

    # Telegram emoji picker surfaces
    "emojiPanBg": ("surfaceContainer", "surfaceContainerLow"),
    "emojiPanCategories": ("surfaceContainerHigh", "surfaceContainer"),
    
    "sideBarBadgeBg": ("primary", "surfaceTint"),
    "sideBarBadgeBgMuted": ("primary", "surfaceTint"),
    "sideBarBadgeFg": ("onPrimary", "onSurface"),

    "historyPeer1NameFg": ("primary", "surfaceTint"),
    "historyPeer2NameFg": ("secondary", "primary"),
    "historyPeer3NameFg": ("tertiary", "secondary"),
    "historyPeer4NameFg": ("primary", "surfaceTint"),
    "historyPeer5NameFg": ("secondary", "primary"),
    "historyPeer6NameFg": ("tertiary", "secondary"),
    "historyPeer7NameFg": ("primary", "surfaceTint"),
    "historyPeer8NameFg": ("secondary", "primary"),
    "historyTextInFg": ("onSurface", "text"),
    "historyTextOutFg": ("onPrimaryContainer", "onSurface"),
    "msgInBg": ("surfaceContainerLow", "surfaceContainer"),
    "msgOutBg": ("primaryContainer", "surfaceContainerHigh"),
    "msgServiceFg": ("onSurfaceVariant", "subtext1"),
    "msgServiceBg": ("surfaceContainer", "surface"),
    "msgOutDateFg": ("onPrimaryContainer", "onSurface"),
    "historyComposeAreaBg": ("surfaceContainer", "surface"),
    "historyComposeAreaFg": ("onSurface", "text"),
    "historyComposeIconFg": ("onSurfaceVariant", "subtext1"),
    "historyComposeIconFgOver": ("primary", "surfaceTint"),
    "activeButtonBg": ("primary", "surfaceTint"),
    "activeButtonFg": ("onPrimary", "onSurface"),
    "lightButtonBg": ("surfaceContainerHigh", "surfaceVariant"),
    "lightButtonFg": ("onSurface", "text"),
    "inputBorderFg": ("outline", "outlineVariant"),
        # Window interactions
    "windowBgRipple": ("primaryContainer", "surfaceContainerHighest"),

    # Dialogs: hover and unread counters
    "dialogsDateFgOver": ("onSurface", "text"),

    "dialogsUnreadBg": ("primary", "surfaceTint"),
    "dialogsUnreadBgMuted": ("primary", "surfaceTint"),
    "dialogsUnreadFg": ("onPrimary", "onSurface"),

    "dialogsUnreadBgOver": ("primaryDim", "primary"),
    "dialogsUnreadBgMutedOver": ("primaryDim", "primary"),
    "dialogsUnreadFgOver": ("onPrimary", "onSurface"),

    "dialogsUnreadBgActive": ("onPrimaryContainer", "onSurface"),
    "dialogsUnreadBgMutedActive": ("onPrimaryContainer", "onSurface"),
    "dialogsUnreadFgActive": ("primaryContainer", "surfaceContainerHigh"),

    "notificationBg": ("surfaceContainerHigh", "surface"),
    "notificationsBoxMonitorFg": ("onSurface", "text"),
    "notificationsBoxScreenBg": ("surfaceContainer", "surface"),
    "notificationSampleTextFg": ("onSurface", "text"),
    "notificationSampleNameFg": ("primary", "surfaceTint"),
    "notificationSampleUserpicFg": ("primary", "surfaceTint"),
    "notificationSampleCloseFg": ("onSurfaceVariant", "subtext1"),

    # Buttons
    "activeButtonBgOver": ("primaryDim", "primary"),
    "activeButtonBgRipple": ("primaryContainer", "primaryDim"),
    "lightButtonBgOver": ("surfaceContainerHighest", "surfaceContainerHigh"),
    "lightButtonBgRipple": ("secondaryContainer", "surfaceContainerHighest"),

    # Menus
    "menuBg": ("surfaceContainer", "surface"),
    "menuBgOver": ("surfaceContainerHigh", "surfaceVariant"),
    "menuBgRipple": ("primaryContainer", "surfaceContainerHighest"),
    "menuIconFg": ("onSurfaceVariant", "subtext1"),
    "menuIconFgOver": ("primary", "surfaceTint"),

    # Inputs
    "placeholderFg": ("onSurfaceVariant", "subtext1"),
    "placeholderFgActive": ("primary", "surfaceTint"),

    # Message selection
    "msgInBgSelected": ("secondaryContainer", "surfaceContainerHighest"),
    "msgOutBgSelected": ("primaryDim", "primary"),
    "msgSelectOverlay": ("primaryContainer", "secondaryContainer"),

    # System messages and unread separator
    "historyUnreadBarBg": ("primaryContainer", "surfaceContainerHighest"),
    "historyUnreadBarBorder": ("surface", "background"),
    "historyUnreadBarFg": ("onPrimaryContainer", "onSurface"),

    # History scrollbars
    "historyScrollBarBg": ("primaryDim", "primary"),
    "historyScrollBarBgOver": ("primary", "surfaceTint"),
    "historyScrollBg": ("surfaceContainerHighest", "surfaceVariant"),
    "historyScrollBgOver": ("outline", "outlineVariant"),

        # Sent message checkmarks
    "dialogsSentIconFg": ("primary", "surfaceTint"),
    "dialogsSentIconFgOver": ("primary", "surfaceTint"),
    "dialogsSentIconFgActive": ("onPrimaryContainer", "onPrimary"),

    "historyOutIconFg": ("primary", "surfaceTint"),
    "historyOutIconFgSelected": ("onPrimary", "onSurface"),

    "historySendingOutIconFg": ("onPrimaryContainer", "onSurface"),
    "historySendingInIconFg": ("onSurfaceVariant", "subtext1"),

        # Reply previews inside message bubbles
    "msgInServiceFg": ("secondary", "primary"),
    "msgInServiceFgSelected": ("onSecondaryContainer", "onSurface"),

    "msgOutServiceFg": ("onPrimaryContainer", "onSurface"),
    "msgOutServiceFgSelected": ("onPrimary", "onSurface"),

    "msgInReplyBarColor": ("secondary", "primary"),
    "msgInReplyBarSelColor": ("onSecondaryContainer", "primary"),

    "msgOutReplyBarColor": ("primary", "surfaceTint"),
    "msgOutReplyBarSelColor": ("onPrimary", "onSurface"),

    "msgImgReplyBarColor": ("primary", "surfaceTint"),

        # Reply preview above the compose field
    "historyReplyBg": ("surfaceContainerHigh", "surfaceContainer"),
    "historyReplyIconFg": ("primary", "surfaceTint"),
    "historyReplyCancelFg": ("onSurfaceVariant", "subtext1"),
    "historyReplyCancelFgOver": ("primary", "surfaceTint"),
    # File cards and download indicators
    "msgFile1Bg": ("primary", "surfaceTint"),
    "msgFile1BgDark": ("primaryDim", "primary"),
    "msgFile1BgOver": ("primaryDim", "primary"),
    "msgFile1BgSelected": ("primary", "surfaceTint"),
    "msgFile2Bg": ("success", "secondary"),
    "msgFile2BgDark": ("successContainer", "surfaceContainerHigh"),
    "msgFile2BgOver": ("success", "secondary"),
    "msgFile2BgSelected": ("success", "secondary"),
    "msgFile3Bg": ("error", "primary"),
    "msgFile3BgDark": ("errorDim", "error"),
    "msgFile3BgOver": ("errorDim", "error"),
    "msgFile3BgSelected": ("error", "primary"),
    "msgFile4Bg": ("tertiary", "secondary"),
    "msgFile4BgDark": ("tertiaryDim", "tertiary"),
    "msgFile4BgOver": ("tertiaryDim", "tertiary"),
    "msgFile4BgSelected": ("tertiary", "secondary"),
    "msgFileInBg": ("surfaceContainerHigh", "surfaceVariant"),
    "msgFileInBgOver": ("surfaceContainerHighest", "surfaceContainerHigh"),
    "msgFileInBgSelected": ("primaryContainer", "surfaceContainerHigh"),
    "msgFileOutBg": ("surfaceContainerHigh", "surfaceVariant"),
    "msgFileOutBgSelected": ("primaryContainer", "surfaceContainerHigh"),
    "msgFileThumbLinkInFg": ("primary", "surfaceTint"),
    "msgFileThumbLinkInFgSelected": ("onSecondaryContainer", "onSurface"),
    "msgFileThumbLinkOutFg": ("onPrimaryContainer", "onSurface"),
    "msgFileThumbLinkOutFgSelected": ("onPrimary", "onSurface"),
    "msgDateImgBg": ("surfaceContainerHighest", "surfaceContainerHigh"),
    "msgDateImgBgOver": ("surfaceContainerHigh", "surfaceVariant"),
    "msgDateImgBgSelected": ("primaryContainer", "surfaceContainerHigh"),

    # Telegram's actual theme keys for file icons and selection checks
    "historyFileInIconFg": ("onSurface", "text"),
    "historyFileInIconFgSelected": ("onSecondaryContainer", "onSurface"),
    "historyFileOutIconFg": ("onPrimaryContainer", "onSurface"),
    "historyFileOutIconFgSelected": ("onPrimary", "onSurface"),
    "mediaviewFileRedCornerFg": ("error", "primary"),
    "mediaviewFileYellowCornerFg": ("tertiary", "secondary"),
    "mediaviewFileGreenCornerFg": ("success", "primary"),
    "mediaviewFileBlueCornerFg": ("primary", "surfaceTint"),
    "overviewCheckBorder": ("outlineVariant", "outline"),
    "overviewCheckBgActive": ("primary", "surfaceTint"),
    "overviewCheckFgActive": ("onPrimary", "onSurface"),
    "boxTextFgGood": ("primary", "surfaceTint"),
    "settingsIconBg1": ("primaryContainer", "surfaceContainerHigh"),
    "settingsIconBg2": ("secondaryContainer", "surfaceContainerHigh"),
    "settingsIconBg3": ("surfaceContainerHigh", "surfaceContainer"),
    "settingsIconBg4": ("errorContainer", "surfaceContainerHigh"),
    "settingsIconBg5": ("primaryContainer", "surfaceContainerHigh"),
    "settingsIconBg6": ("secondaryContainer", "surfaceContainerHigh"),
    "settingsIconBg8": ("surfaceContainerHighest", "surfaceContainerHigh"),
    "settingsIconBgArchive": ("surfaceContainerHigh", "surfaceContainer"),


    # Selection indicators in shared media and file lists
    "overviewCheckBg": ("surfaceContainerHigh", "surfaceContainer"),
    "overviewPhotoSelectOverlay": ("primaryContainer", "surfaceContainerHigh"),

    # Popup menus and separators
    "menuFgDisabled": ("onSurfaceVariant", "subtext1"),
    "menuSeparatorFg": ("outlineVariant", "surfaceContainerHighest"),
    "menuSubmenuArrowFg": ("onSurfaceVariant", "subtext1"),

    # Settings dialogs, rows, and controls
    "boxBg": ("surfaceContainer", "surface"),
    "boxTextFg": ("onSurface", "text"),
    "boxTitleFg": ("onSurface", "text"),
    "boxTitleAdditionalFg": ("onSurfaceVariant", "subtext1"),
    "contactsBg": ("surfaceContainer", "surface"),
    "contactsBgOver": ("surfaceContainerHigh", "surfaceVariant"),
    "contactsNameFg": ("onSurface", "text"),
    "contactsStatusFg": ("onSurfaceVariant", "subtext1"),
    "contactsStatusFgOver": ("onSurface", "text"),
    "contactsStatusFgOnline": ("primary", "surfaceTint"),
    "membersAboutLimitFg": ("onSurfaceVariant", "subtext1"),
    "checkboxFg": ("outline", "outlineVariant"),
    "sliderBgInactive": ("surfaceContainerHighest", "surfaceVariant"),
    "sliderBgActive": ("primary", "surfaceTint"),
    "tooltipBg": ("surfaceContainerHighest", "surfaceContainerHigh"),
    "tooltipFg": ("onSurface", "text"),
    "tooltipBorderFg": ("outlineVariant", "surfaceContainerHighest"),
    "mainMenuBg": ("surfaceContainer", "surface"),


    # Window text states and hover contrast
    "windowFgOver": ("onSurface", "text"),
    "windowSubTextFgOver": ("onSurface", "text"),
    "windowBoldFg": ("onSurface", "text"),
    "windowBoldFgOver": ("onSurface", "text"),

    # Button foreground states
    "activeButtonFgOver": ("onPrimary", "onSurface"),
    "activeButtonSecondaryFg": ("onPrimary", "onSurface"),
    "activeButtonSecondaryFgOver": ("onPrimary", "onSurface"),
    "lightButtonFgOver": ("onSurface", "text"),

    # Settings boxes and controls
    "boxTextFgError": ("error", "primary"),
    "boxSearchBg": ("surfaceContainerHigh", "surfaceContainer"),
    "boxTitleCloseFg": ("onSurfaceVariant", "subtext1"),
    "boxTitleCloseFgOver": ("primary", "surfaceTint"),
    "boxDividerBg": ("surfaceContainerHigh", "surfaceContainer"),
    "boxDividerFg": ("outlineVariant", "outline"),

    # Dialog list icons, labels, and their hover / active states
    "dialogsChatIconFg": ("onSurface", "text"),
    "dialogsMenuIconFg": ("onSurfaceVariant", "subtext1"),
    "dialogsMenuIconFgOver": ("primary", "surfaceTint"),
    "dialogsDraftFg": ("error", "primary"),
    "dialogsVerifiedIconBg": ("primary", "surfaceTint"),
    "dialogsVerifiedIconFg": ("onPrimary", "onSurface"),
    "dialogsSendingIconFg": ("onSurfaceVariant", "subtext1"),
    "dialogsArchiveFg": ("onSurfaceVariant", "subtext1"),
    "dialogsOnlineBadgeFg": ("primary", "surfaceTint"),
    "dialogsScamFg": ("error", "primary"),
    "dialogsChatIconFgOver": ("onSurface", "text"),
    "dialogsDraftFgOver": ("error", "primary"),
    "dialogsVerifiedIconBgOver": ("primary", "surfaceTint"),
    "dialogsVerifiedIconFgOver": ("onPrimary", "onSurface"),
    "dialogsSendingIconFgOver": ("onSurface", "text"),
    "dialogsArchiveFgOver": ("onSurface", "text"),
    "dialogsScamFgOver": ("error", "primary"),
    "dialogsChatIconFgActive": ("onPrimaryContainer", "onSurface"),
    "dialogsDraftFgActive": ("onPrimaryContainer", "onSurface"),
    "dialogsVerifiedIconBgActive": ("onPrimaryContainer", "primaryContainer"),
    "dialogsVerifiedIconFgActive": ("primaryContainer", "onPrimaryContainer"),
    "dialogsSendingIconFgActive": ("onPrimaryContainer", "onSurface"),
    "dialogsOnlineBadgeFgActive": ("onPrimaryContainer", "onSurface"),
    "dialogsScamFgActive": ("onPrimaryContainer", "onSurface"),
    "dialogsRippleBg": ("primaryContainer", "surfaceContainerHigh"),
    "dialogsRippleBgActive": ("primary", "surfaceTint"),
    "dialogsMentionIconFg": ("primary", "surfaceTint"),
    "dialogsReactionIconFg": ("error", "primary"),
    "dialogsPollIconFg": ("tertiary", "secondary"),

    # Emoji picker section header
    "emojiPanHeaderFg": ("onSurfaceVariant", "subtext1"),
    "emojiPanHeaderBg": ("surfaceContainerHigh", "surfaceContainer"),

    # Selected text, links, and filenames inside message bubbles
    "historyTextInFgSelected": ("onSecondaryContainer", "onSurface"),
    "historyTextOutFgSelected": ("onPrimary", "onPrimaryContainer"),
    "historyLinkInFg": ("primary", "surfaceTint"),
    "historyLinkInFgSelected": ("onSecondaryContainer", "onSurface"),
    "historyLinkOutFg": ("primary", "surfaceTint"),
    "historyLinkOutFgSelected": ("onPrimary", "onPrimaryContainer"),
    "historyFileNameInFg": ("onSurface", "text"),
    "historyFileNameInFgSelected": ("onSecondaryContainer", "onSurface"),
    "historyFileNameOutFg": ("onPrimaryContainer", "onSurface"),
    "historyFileNameOutFgSelected": ("onPrimary", "onPrimaryContainer"),
    "historyPeer1NameFgSelected": ("primary", "surfaceTint"),
    "historyPeer2NameFgSelected": ("secondary", "primary"),
    "historyPeer3NameFgSelected": ("tertiary", "secondary"),
    "historyPeer4NameFgSelected": ("primary", "surfaceTint"),
    "historyPeer5NameFgSelected": ("secondary", "primary"),
    "historyPeer6NameFgSelected": ("tertiary", "secondary"),
    "historyPeer7NameFgSelected": ("primary", "surfaceTint"),
    "historyPeer8NameFgSelected": ("secondary", "primary"),

    # Userpic and call accents
    "historyPeerUserpicFg": ("onPrimary", "onSurface"),
    "historyPeer1UserpicBg": ("primary", "surfaceTint"),
    "historyPeer2UserpicBg": ("success", "secondary"),
    "historyPeer3UserpicBg": ("tertiary", "secondary"),
    "historyPeer4UserpicBg": ("error", "primary"),
    "historyPeer5UserpicBg": ("secondary", "primary"),
    "historyPeer6UserpicBg": ("primaryDim", "primary"),
    "historyPeer7UserpicBg": ("success", "secondary"),
    "historyPeer8UserpicBg": ("tertiaryDim", "tertiary"),
    "historyPeer1UserpicBg2": ("primaryDim", "primary"),
    "historyPeer2UserpicBg2": ("secondary", "primary"),
    "historyPeer3UserpicBg2": ("tertiaryDim", "tertiary"),
    "historyPeer4UserpicBg2": ("tertiary", "primary"),
    "historyPeer5UserpicBg2": ("secondaryDim", "secondary"),
    "historyPeer6UserpicBg2": ("primary", "primaryDim"),
    "historyPeer7UserpicBg2": ("primary", "primaryDim"),
    "historyPeer8UserpicBg2": ("tertiary", "tertiaryDim"),
    "historyPeerSavedMessagesBg": ("primary", "surfaceTint"),
    "historyPeerSavedMessagesBg2": ("primaryDim", "primary"),
    "historyPeerArchiveUserpicBg": ("primary", "surfaceTint"),
    "historyIconFgInverted": ("onPrimary", "onSurface"),
    "historySendingInvertedIconFg": ("onPrimary", "onSurface"),
    "historyCallArrowInFg": ("primary", "surfaceTint"),
    "historyCallArrowInFgSelected": ("onSecondaryContainer", "onSurface"),
    "historyCallArrowMissedInFg": ("error", "primary"),
    "historyCallArrowMissedInFgSelected": ("onSecondaryContainer", "onSurface"),
    "historyCallArrowOutFg": ("primary", "surfaceTint"),
    "historyCallArrowOutFgSelected": ("onPrimary", "onPrimaryContainer"),

    # History navigation and composer
    "historyForwardChooseBg": ("surfaceContainerHigh", "surfaceContainer"),
    "historyForwardChooseFg": ("onSurface", "text"),
    "historyToDownBg": ("surfaceContainer", "surface"),
    "historyToDownBgOver": ("surfaceContainerHigh", "surfaceVariant"),
    "historyToDownBgRipple": ("primaryContainer", "surfaceContainerHighest"),
    "historyToDownFg": ("onSurfaceVariant", "subtext1"),
    "historyToDownFgOver": ("primary", "surfaceTint"),
    "historyComposeAreaFgService": ("onSurfaceVariant", "subtext1"),
    "historySendIconFg": ("primary", "surfaceTint"),
    "historySendIconFgOver": ("primary", "surfaceTint"),
    "historyPinnedBg": ("surfaceContainerHigh", "surfaceContainer"),
    "historyComposeButtonBg": ("surfaceContainerHigh", "surfaceContainer"),
    "historyComposeButtonBgOver": ("surfaceContainerHighest", "surfaceContainerHigh"),
    "historyComposeButtonBgRipple": ("primaryContainer", "surfaceContainerHighest"),

    # Message metadata, selected dates, service panels, and code text
    "msgStickerOverlay": ("primaryContainer", "surfaceContainerHigh"),
    "msgInDateFg": ("onSurfaceVariant", "subtext1"),
    "msgInDateFgSelected": ("onSecondaryContainer", "onSurface"),
    "msgOutDateFgSelected": ("onPrimary", "onPrimaryContainer"),
    "msgServiceBgSelected": ("surfaceContainerHigh", "surfaceContainer"),
    "msgDateImgFg": ("onSurface", "text"),
    "msgInMonoFg": ("primary", "surfaceTint"),
    "msgInMonoFgSelected": ("onSecondaryContainer", "onSurface"),
    "msgOutMonoFg": ("onPrimaryContainer", "onSurface"),
    "msgOutMonoFgSelected": ("onPrimary", "onPrimaryContainer"),

    # Download progress and thumbnail controls
    "historyFileInRadialFg": ("onSurfaceVariant", "subtext1"),
    "historyFileInRadialFgSelected": ("onSecondaryContainer", "onSurface"),
    "historyFileOutRadialFg": ("onPrimaryContainer", "onSurface"),
    "historyFileOutRadialFgSelected": ("onPrimary", "onSurface"),
    "historyFileThumbIconFg": ("onSurface", "text"),
    "historyFileThumbIconFgSelected": ("onPrimaryContainer", "onSurface"),
    "historyFileThumbRadialFg": ("onSurfaceVariant", "subtext1"),
    "historyFileThumbRadialFgSelected": ("onPrimaryContainer", "onSurface"),
    "historyVideoMessageProgressFg": ("primary", "surfaceTint"),

    # Voice message waveforms
    "msgWaveformInActive": ("primary", "surfaceTint"),
    "msgWaveformInActiveSelected": ("onSecondaryContainer", "onSurface"),
    "msgWaveformInInactive": ("outlineVariant", "onSurfaceVariant"),
    "msgWaveformInInactiveSelected": ("onSecondaryContainer", "onSurface"),
    "msgWaveformOutActive": ("primary", "surfaceTint"),
    "msgWaveformOutActiveSelected": ("onPrimary", "onPrimaryContainer"),
    "msgWaveformOutInactive": ("onPrimaryContainer", "onSurface"),
    "msgWaveformOutInactiveSelected": ("onPrimary", "onPrimaryContainer"),

    # Side bar and settings icon foregrounds
    "sideBarBgRipple": ("primaryContainer", "surfaceContainerHigh"),
    "sideBarBadgeBgActive": ("primary", "surfaceTint"),
    "sideBarBadgeBgMutedActive": ("primary", "surfaceTint"),
    "settingsIconFg": ("onSurface", "text"),

    # Verified profile badge
    "profileVerifiedCheckBg": ("primary", "surfaceTint"),
    "profileVerifiedCheckFg": ("onPrimary", "onSurface"),

    # Audio player and media status text
    "mediaInFg": ("onSurfaceVariant", "subtext1"),
    "mediaInFgSelected": ("onSecondaryContainer", "onSurface"),
    "mediaOutFg": ("onPrimaryContainer", "onSurface"),
    "mediaOutFgSelected": ("onPrimary", "onSurface"),
    "mediaPlayerBg": ("surfaceContainer", "surface"),
    "mediaPlayerActiveFg": ("primary", "surfaceTint"),
    "mediaPlayerInactiveFg": ("outlineVariant", "onSurfaceVariant"),
    "mediaPlayerDisabledFg": ("onSurfaceVariant", "subtext1"),

    # Bot keyboard controls
    "msgBotKbIconFg": ("onSurfaceVariant", "subtext1"),

    # Media Viewer surfaces and controls
    "mediaviewFileBg": ("surfaceContainerHigh", "surfaceContainer"),
    "mediaviewFileNameFg": ("onSurface", "text"),
    "mediaviewFileSizeFg": ("onSurfaceVariant", "subtext1"),
    "mediaviewFileExtFg": ("onPrimary", "onSurface"),
    "mediaviewMenuBg": ("surfaceContainer", "surface"),
    "mediaviewMenuBgOver": ("surfaceContainerHigh", "surfaceVariant"),
    "mediaviewMenuBgRipple": ("primaryContainer", "surfaceContainerHighest"),
    "mediaviewMenuFg": ("onSurface", "text"),
    "mediaviewBg": ("surfaceDim", "surface"),
    "mediaviewVideoBg": ("surfaceDim", "surface"),
    "mediaviewControlBg": ("surfaceContainerHigh", "surfaceContainer"),
    "mediaviewControlFg": ("onSurface", "text"),
    "mediaviewCaptionBg": ("surfaceContainer", "surface"),
    "mediaviewCaptionFg": ("onSurface", "text"),
    "mediaviewTextLinkFg": ("primary", "surfaceTint"),
    "mediaviewSaveMsgBg": ("primary", "surfaceTint"),
    "mediaviewSaveMsgFg": ("onPrimary", "onSurface"),
    "mediaviewPlaybackActive": ("primary", "surfaceTint"),
    "mediaviewPlaybackInactive": ("surfaceContainerHighest", "surfaceContainerHigh"),
    "mediaviewPlaybackActiveOver": ("primaryDim", "primary"),
    "mediaviewPlaybackInactiveOver": ("surfaceContainerHigh", "surfaceVariant"),
    "mediaviewPlaybackProgressFg": ("primary", "surfaceTint"),
    "mediaviewPlaybackIconFg": ("onSurface", "text"),
    "mediaviewPlaybackIconFgOver": ("onSurface", "text"),
    "mediaviewPlaybackIconRipple": ("primaryContainer", "surfaceContainerHigh"),
    "mediaviewPipControlsFg": ("onSurface", "text"),
    "mediaviewPipControlsFgOver": ("onSurface", "text"),
    "mediaviewPipPlaybackActive": ("primary", "surfaceTint"),
    "mediaviewPipPlaybackInactive": ("surfaceContainerHighest", "surfaceContainerHigh"),
    "mediaviewTransparentBg": ("surfaceContainerHigh", "surfaceContainer"),
    "mediaviewTransparentFg": ("onSurfaceVariant", "subtext1"),

}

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


def normalize_color(value: object, role: str) -> str:
    if not isinstance(value, str):
        raise ValueError(f"Missing or invalid Caelestia colour: {role}")
    value = value.strip().lstrip("#")
    if len(value) not in (6, 8) or any(c not in "0123456789abcdefABCDEF" for c in value):
        raise ValueError(f"Invalid HEX colour for {role}: {value!r}")
    return "#" + value.lower()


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

    if wallpaper.suffix.lower() not in {".jpg", ".jpeg", ".png"}:
        raise ValueError(
            f"Telegram theme wallpaper must be JPG, JPEG or PNG; got {wallpaper.name}"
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


def make_colors(scheme: dict) -> str:
    colours = scheme.get("colours")
    if not isinstance(colours, dict):
        raise ValueError("scheme.json does not contain a 'colours' object")

    lines = [
        "// Generated by Caelestia Telegram Theme. Do not edit this generated file.",
        f"// Scheme: {scheme.get('name', 'unknown')} / "
        f"{scheme.get('flavour', 'unknown')} / "
        f"{scheme.get('mode', 'unknown')} / "
        f"{scheme.get('variant', 'unknown')}",
        "",
    ]
    for telegram_key, roles in COLOR_MAP.items():
        value = None
        for role in roles:
            if role in colours:
                value = normalize_color(colours[role], role)
                break
        if value is None:
            raise ValueError(
                f"Scheme is missing all fallback roles for {telegram_key}: {roles}"
            )
        lines.append(f"{telegram_key}: {value};")
    return "\n".join(lines) + "\n"


def generate(mode: str = "full") -> Path:
    """Generate the Caelestia Telegram theme archive.

    Args:
        mode: ``"full"`` regenerates colors + wallpaper;
              ``"bg-only"`` re-uses existing colors and only refreshes the
              wallpaper inside the current archive.
    """
    config = load_config()
    scheme_path = Path(config["scheme_file"]).expanduser()
    output_path = Path(config["output_file"]).expanduser()

    if mode == "bg-only":
        return rebuild_background()


    scheme_data = scheme_path.read_bytes()
    scheme = json.loads(scheme_data)
    if not isinstance(scheme, dict):
        raise ValueError("scheme.json root must be a JSON object")

    background_settings = config.get("background", {})
    wallpaper = get_wallpaper() if background_settings.get("enabled", False) else None
    archive_wallpaper, processed_wallpaper = process_wallpaper(
        wallpaper,
        background_settings,
    )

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
        with zipfile.ZipFile(temp_path, "r") as archive:
            bad = archive.testzip()
            if bad:
                raise RuntimeError(f"Generated archive failed validation: {bad}")

            names = set(archive.namelist())

            if "colors.tdesktop-theme" not in names:
                raise RuntimeError("Generated archive is missing colors.tdesktop-theme")

            if processed_wallpaper is not None and archive_wallpaper not in names:
                raise RuntimeError("Generated archive is missing its wallpaper")

            if processed_wallpaper is None and archive_wallpaper in names:
                raise RuntimeError("Wallpaper should not be present when disabled")

        # Telegram theme archive size limit: 5 MiB.
        max_archive_size = 5 * 1024 * 1024
        archive_size = temp_path.stat().st_size

        if archive_size > max_archive_size:
            raise RuntimeError(
                f"Generated theme is too large: {archive_size / (1024 * 1024):.2f} MiB "
                f"(limit: {max_archive_size / (1024 * 1024):.2f} MiB)"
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
    _save_scheme_md5(hashlib.md5(scheme_data).hexdigest())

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
    wallpaper = get_wallpaper() if background_settings.get("enabled", False) else None
    archive_filename, processed_data = process_wallpaper(
        wallpaper, background_settings
    )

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
        with zipfile.ZipFile(temp_path, "r") as archive:
            bad = archive.testzip()
            if bad:
                raise RuntimeError(f"Rebuilt archive failed validation: {bad}")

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
    binary = Path(config["telegram_binary"]).expanduser()
    timeout = int(config.get("restart_timeout_seconds", 20))

    pids = telegram_pids()

    if not pids:
        logging.info("Telegram is not running; generated theme only, no launch.")
        print("Telegram is not running; theme generated, application not launched.")
        return False

    if not binary.exists():
        raise FileNotFoundError(f"Telegram executable not found: {binary}")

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
            str(binary),
        ],
        check=True,
        capture_output=True,
        text=True,
    )

    logging.info("Telegram relaunched using %s", binary)

    # Wait for its new window and restore the previous workspace.
    restored = restore_telegram_workspace(previous_workspace, timeout)

    if restored:
        print("Telegram restarted and returned to its previous workspace.")
    else:
        print("Telegram restarted, but workspace restoration failed. Check manager.log.")

    return True


def _scheme_md5() -> str | None:
    """Return the configured Caelestia scheme checksum, or None if missing."""
    scheme_path = Path(load_config()["scheme_file"]).expanduser()
    try:
        return hashlib.md5(scheme_path.read_bytes()).hexdigest()
    except FileNotFoundError:
        return None


def _stored_scheme_md5() -> str | None:
    """Read the last known scheme MD5 from app_state, or None."""
    try:
        return (APP_STATE / "scheme.md5").read_text(encoding="utf-8").strip()
    except FileNotFoundError:
        return None


def _save_scheme_md5(md5: str) -> None:
    """Persist the scheme.json MD5 after a full generate."""
    APP_STATE.mkdir(parents=True, exist_ok=True)
    (APP_STATE / "scheme.md5").write_text(md5, encoding="utf-8")


def trigger() -> None:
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
    with LOCK_FILE.open("a+", encoding="utf-8") as lock:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
        now = time.time()
        lock.seek(0)
        previous_text = lock.read().strip()
        try:
            previous = float(previous_text) if previous_text else 0.0
        except ValueError:
            previous = 0.0
        if now - previous < 3.0:
            logging.info("Duplicate Caelestia hook suppressed (debounce).")
            return
        lock.seek(0)
        lock.truncate()
        lock.write(str(now))
        lock.flush()

    # Auto-detect whether colors changed by comparing scheme.json MD5
    # against the last stored snapshot.
    current_md5 = _scheme_md5()
    stored_md5 = _stored_scheme_md5()

    if current_md5 is None:
        mode = "full"
    elif current_md5 != stored_md5:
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


def configure() -> None:
    """Interactively configure wallpaper inclusion and processing."""
    config = load_config()
    background = config["background"]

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
    args = parser.parse_args()
    setup_logging()
    try:
        if args.action == "generate":
            generate(mode=args.mode)
        elif args.action == "update":
            generate(mode=args.mode)
            restart_telegram()
        elif args.action == "trigger":
            trigger()
        elif args.action == "status":
            cfg = load_config()
            bg = cfg.get("background", {})
            if bg.get("enabled"):
                wallpaper_mode = (
                    f"bundled (blur={bg.get('blur_radius')}, "
                    f"brightness={bg.get('brightness')})"
                )
            else:
                wallpaper_mode = "not bundled (Telegram keeps its own)"
            print(f"Output: {cfg['output_file']}")
            print(f"Telegram running: {'yes' if telegram_pids() else 'no'}")
            print(f"Log: {LOG_FILE}")
            print(f"Wallpaper: {wallpaper_mode}")
        elif args.action == "configure":
            configure()
        return 0
    except Exception as exc:
        logging.exception("Action %s failed: %s", args.action, exc)
        print(f"Error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())