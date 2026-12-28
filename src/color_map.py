#!/usr/bin/env python3
"""Map Caelestia Material 3 scheme roles onto Telegram Desktop theme colours."""

from __future__ import annotations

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

    # Peer/member name colours: eight distinct accent roles. Telegram
    # assigns each group member a colour index; these roles paint the
    # member's name inside messages, quote/reply block accents, and the
    # link colour of the coloured reply palette (computeColorIndexValues
    # / FromNameFg in tdesktop's ui/chat/chat_style.cpp). Chat list
    # names use dialogsNameFg, not these. Falls back to primary when a
    # scheme lacks an accent role.
    "historyPeer1NameFg": ("blue", "primary"),
    "historyPeer2NameFg": ("mauve", "primary"),
    "historyPeer3NameFg": ("green", "primary"),
    "historyPeer4NameFg": ("peach", "primary"),
    "historyPeer5NameFg": ("red", "primary"),
    "historyPeer6NameFg": ("sky", "primary"),
    "historyPeer7NameFg": ("teal", "primary"),
    "historyPeer8NameFg": ("lavender", "primary"),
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

    # Selected-state text, links, and filenames inside message bubbles,
    # plus the selected variants of the peer name colours above (the
    # official palette documents NameFgSelected as "group member name in
    # a selected message").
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
    "historyPeer1NameFgSelected": ("blue", "primary"),
    "historyPeer2NameFgSelected": ("mauve", "primary"),
    "historyPeer3NameFgSelected": ("green", "primary"),
    "historyPeer4NameFgSelected": ("peach", "primary"),
    "historyPeer5NameFgSelected": ("red", "primary"),
    "historyPeer6NameFgSelected": ("sky", "primary"),
    "historyPeer7NameFgSelected": ("teal", "primary"),
    "historyPeer8NameFgSelected": ("lavender", "primary"),

    # Userpic placeholders and call accents. historyPeer*UserpicBg/Bg2
    # are the two-stop gradients behind the initials placeholder shown
    # for peers without a photo; the initials themselves are painted on
    # top with historyPeerUserpicFg (official palette: "default userpic
    # initials"). A real photo avatar is never recoloured.
    # historyPeerArchiveUserpicBg tints the archive folder icon;
    # historyPeerSavedMessagesBg/Bg2 paint the Saved Messages icon button
    # (official palette: "saved messages userpic background") — a
    # decorative gradient, never a user photo. The historyCallArrow*
    # keys tint the call arrows inside message bubbles.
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


# Targeted transparency overrides. Telegram's theme parser accepts 8-digit
# hex as RRGGBBAA (the last two digits are the alpha channel, NOT AARRGGBB).
# These keys are painted as translucent overlays *over* selected content,
# so with an opaque colour the image underneath disappears.  Stock Telegram
# defaults use their own alpha per key (msgSelectOverlay #358cd44c,
# msgStickerOverlay #358cd47f, overviewPhotoSelectOverlay #40ace333), so we
# keep the Caelestia RGB from the role mapping and only append the stock
# alpha channel.  Every other colour stays opaque 6-digit hex.
OVERLAY_ALPHAS = {
    # Media parts of selected messages (photos, videos, …).
    "msgSelectOverlay": "4c",
    # Selected sticker messages.
    "msgStickerOverlay": "7f",
    # Selected rows in the shared photos/videos/links panel.
    "overviewPhotoSelectOverlay": "33",
}


def normalize_color(value: object, role: str) -> str:
    """Normalise a Caelestia colour to the opaque 6-digit HEX form Telegram expects."""
    if not isinstance(value, str):
        raise ValueError(f"Missing or invalid Caelestia colour: {role}")
    value = value.strip().lstrip("#")
    if len(value) == 8 and all(c in "0123456789abcdefABCDEF" for c in value):
        # Telegram theme files only support opaque RGB colours. Drop the
        # alpha channel instead of emitting an invalid #rrggbbaa value.
        value = value[:6]
    if len(value) != 6 or any(c not in "0123456789abcdefABCDEF" for c in value):
        raise ValueError(f"Invalid HEX colour for {role}: {value!r}")
    return "#" + value.lower()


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
        alpha = OVERLAY_ALPHAS.get(telegram_key)
        if alpha is not None:
            # Append the fixed alpha channel: RRGGBBAA order for Telegram.
            value += alpha
        lines.append(f"{telegram_key}: {value};")
    return "\n".join(lines) + "\n"
