/// English UI catalog. Provider titles are displayed in their original language.
library;

part 'app_strings_es.dart';

final class AppStrings {
  String get accountTip => 'Add your YouTube Music account here.';
  String get settingsTip =>
      'Turn on Performance Mode here to reduce resource use.';
  String get lyricsPreview => 'Lyrics preview';
  String get aboutArtist => 'About the artist';
  String get following => 'Following';
  String get yourLibrary => 'Your library';
  String get customOrder => 'Custom order';
  String get recentOrder => 'Recently played';
  String get alphabetical => 'Alphabetical';
  String get creatorOrder => 'Creator';
  String streamError(String? detail) {
    if (RegExp(
      r'auth_required|login_required|sign in|unauthorized|authenticat',
      caseSensitive: false,
    ).hasMatch(detail ?? '')) {
      return 'YouTube Music could not verify your session. Reconnect your account and retry.';
    }
    return 'Audio unavailable. Check your connection and retry.';
  }

  String get writeFailure =>
      'Change not confirmed. Check your account and edit permissions.';
  String get writeSuccess => 'Playlist updated';
  const AppStrings._();
  static const en = AppStrings._();
  static const AppStrings es = _Espanol();

  /// Luna: español en el escritorio.
  static bool espanol = false;
  factory AppStrings.ofCode(String code) => espanol ? es : en;
  String get code => 'en';
  String get brandName => 'Sona';

  // Navigation (YT Music sidebar + Downloads/Analytics/Settings)
  String get navHome => 'Home';
  String get navExplore => 'Explore';
  String get navLibrary => 'Library';
  String get navDownloads => 'Downloads';
  String get navAnalytics => 'Statistics';
  String get navSettings => 'Settings';

  String get toggleSidebarTooltip => 'Toggle sidebar';
  String get newPlaylist => 'New playlist';
  String get autoPlaylistSubtitle => 'Auto playlist';
  String get likedMusicTitle => 'Liked Music';
  String get playlistTitleHint => 'Playlist title';
  String get playlistDescHint => 'Description (optional)';
  String get privacyLabel => 'Privacy';
  String get privacyPrivate => 'Private';
  String get privacyUnlisted => 'Unlisted';
  String get privacyPublic => 'Public';
  String get createAction => 'Create';
  String get playlistCreated => 'Playlist created.';
  String get playlistAuthRequired =>
      'Sign in with your Google account to view your YouTube Music library and create playlists.';
  String get sidebarPlaylistsSignInHint => 'Sign in to load your playlists';
  String get exploreSubtitle => 'New releases, charts, and discovery shelves.';
  String get librarySubtitle =>
      'Your saved playlists, liked tracks, and library.';
  String get playAll => 'Play All';
  String get shufflePlay => 'Shuffle';
  String get playlistEmpty => 'No tracks in this playlist yet.';

  // Track & Card Hover / Overflow Actions
  String get actionLike => 'Like';
  String get actionUnlike => 'Remove like';
  String get actionDislike => 'Dislike';
  String get actionUndislike => 'Remove dislike';
  String get actionMore => 'More actions';
  String get actionStartMix => 'Start mix';
  String get actionPlayNext => 'Play next';
  String get actionAddToQueue => 'Add to queue';
  String get actionDownload => 'Download';
  String get actionSaveToPlaylist => 'Save to playlist';
  String get actionRemoveFromQueue => 'Remove from queue';
  String get actionGoToArtist => 'Go to artist';
  String get actionPinListenAgain => 'Pin to "Listen again"';
  String get actionUnpinListenAgain => 'Unpin from "Listen again"';
  String get actionDismissQueue => 'Dismiss queue';
  String get actionCopyLink => 'Copy link';
  String get actionPlayNow => 'Play now';
  String get toastAddedNext => 'Playing next.';
  String get toastAddedQueue => 'Added to queue.';
  String get toastRemovedFromQueue => 'Removed from queue.';
  String get toastPinnedListenAgain => 'Pinned to "Listen again".';
  String get toastUnpinnedListenAgain => 'Removed from pinned.';
  String get toastQueueDismissed => 'Queue dismissed.';
  String get toastArtistUnavailable =>
      'Artist page is unavailable for this track.';
  String get toastLinkCopied => 'Link copied to clipboard.';
  String toastAddedToPlaylist(String name) => 'Saved to "$name".';
  String get noEditablePlaylists => 'No user playlists available.';

  // Repeat & Shuffle Tooltips
  String get tooltipRepeatOff => 'Repeat off';
  String get tooltipRepeatAll => 'Repeat all';
  String get tooltipRepeatOne => 'Repeat one';
  String get tooltipShuffle => 'Shuffle';

  // Sidebar footer & top bar
  String get offlineReadyTitle => 'Offline Ready';
  String offlineSongsSuffix(int count) => '• $count songs';
  String offlineReadyCount(int count) =>
      '$offlineReadyTitle ${offlineSongsSuffix(count)}';
  String syncStatusLine(bool authenticated, String phase, int pending) {
    if (!authenticated) {
      return 'Local device • Sync not configured';
    }
    final label = switch (phase) {
      'ok' => 'Synced',
      'syncing' => 'Syncing…',
      'error' => 'Sync error',
      _ => 'Ready',
    };
    return '$label • $pending pending';
  }

  String get searchBarHint =>
      'Search songs, artists or paste a YouTube link...';
  String get searchBarHintCompact => 'Search or paste link...';
  String get accountConnected => 'Account linked';
  String get accountAnonymous => 'Anonymous';
  String get navBack => 'Back';
  String get navForward => 'Forward';
  String get refresh => 'Refresh';
  String get loading => 'Loading...';
  String get retry => 'Retry';
  String get clear => 'Clear';
  String get cancel => 'Cancel';
  String get close => 'Close';

  // Time-aware greetings
  String greetingForHour(int hour, {String? displayName}) {
    final String base;
    {
      if (hour < 5) {
        base = 'Late night listening';
      } else if (hour < 12) {
        base = 'Good morning';
      } else if (hour < 18) {
        base = 'Good afternoon';
      } else {
        base = 'Good evening';
      }
    }
    final cleanName = displayName?.trim() ?? '';
    if (cleanName.isEmpty) return base;
    final firstName = cleanName
        .split(RegExp(r'\s+'))
        .firstWhere((part) => part.isNotEmpty, orElse: () => '');
    if (firstName.isEmpty) return base;
    return '$base, $firstName';
  }

  // Home Screen
  String get quickAccess => 'Quick Access';
  String get loadMore => 'Load More';
  String get loadingMore => 'Loading more...';
  String get signInWithCookies => 'Sign in with Cookies';
  String get signInWithGoogle => 'Sign in with Google';
  String get googleSignInWindowTitle => 'Sona — Sign in with Google';
  String get waitingForGoogleSignIn => 'Waiting for Google sign-in…';
  String get googleSignInFailed => 'Google sign-in failed.';
  String get googleSignInUnavailable =>
      'Google sign-in window is unavailable on this platform.';
  String get signInWithCookiesFallback => 'Sign in with cookies';
  String get accountSignedIn => 'Signed in with Google.';
  String get homeLoadErrorTitle => 'Could not load Home feed';
  String get homeEmptyTitle => 'Your discovery feed is empty';
  String homeEmptyMessage(bool signedIn) {
    return signedIn
        ? 'Refresh to pull fresh recommendations or paste any YouTube link above.'
        : 'Sign in with your Google account for personalized shelves, or paste any link above to start playing.';
  }

  String filterNoMatches(String query) => 'No tracks matching "$query".';

  String get itemAlbum => 'Album';
  String get itemArtist => 'Artist';
  String get itemPlaylist => 'Playlist';
  String get itemTrack => 'Song';
  String get itemVideo => 'Video';
  String get scrollLeftTooltip => 'Scroll left';
  String get scrollRightTooltip => 'Scroll right';

  // Queue Drawer
  String get queueDrawerTitle => 'Play Queue';
  String get nowPlayingSection => 'NOW PLAYING';
  String get upNextSection => 'UP NEXT';
  String get queueEmpty => 'Queue is empty.';
  String get queueEmptyHint =>
      'Start any track from Home or paste a YouTube link above.';
  String get loadMoreRadio => 'Load More Radio';
  String get removeFromQueue => 'Remove from queue';
  String get badgeOffline => 'Offline';
  String get badgeStream => 'Stream';

  // Bottom Player Bar & Mini Player
  String get nothingPlaying => 'Nothing playing';
  String get playerIdleHint => 'Pick a track or press Space to play';
  String get tooltipPrevious => 'Previous (Ctrl+Left)';
  String get tooltipNext => 'Next (Ctrl+Right)';
  String get tooltipPlayPause => 'Play / Pause (Space)';
  String get tooltipLyrics => 'Live Lyrics';
  String get tooltipQueue => 'Toggle Queue';
  String get tooltipMute => 'Mute / Unmute (M)';
  String get tooltipExpand => 'Fullscreen (Esc to close)';
  String get tooltipDownload => 'Download offline';
  String get tooltipDownloaded => 'Downloaded';

  // Fullscreen Now Playing & Lyrics
  String get liveLyricsTitle => 'Live Lyrics';
  String get syncLabel => 'Sync';
  String get lyricsTab => 'Lyrics';
  String get playerTab => 'Player';
  String get lyricsStartTrackHint => 'Play a track to view live synced lyrics.';
  String get lyricsNotFound => 'No lyrics found for this track.';
  String get lyricsInstrumental => 'Instrumental track';
  String get lyricsBackToCurrentLine => 'Back to current line';

  // Downloads Screen
  String get cancelDownload => 'Cancel';
  String downloadProgress(int count, int total) => '$count / $total downloaded';
  String downloadSkipped(int count) => '$count already saved';
  String downloadFailedCount(int count) => '$count failed';
  String get downloadAll => 'Download All';
  String get downloadPageError => 'Could not load the entire list. Try again.';
  String get downloadQueued => 'Added to downloads.';
  String get downloadsSubtitle =>
      'Everything you can listen to offline lives here.';
  String get playAllOffline => 'Play All Offline';
  String get clearAllDownloads => 'Clear All';
  String get clearAllConfirmTitle => 'Clear all offline downloads?';
  String get clearAllConfirmBody =>
      'All downloaded audio files and local records will be removed from disk.';
  String get downloadsTotalSize => 'Total size';
  String get quickDownloadTitle => 'Quick Download';
  String get quickDownloadSubtitle =>
      'Download directly by Video ID or YouTube link';
  String get videoIdInputHint => 'Video ID or YouTube link (e.g. RAut3N1uZul)';
  String get downloadAction => 'Download';
  String get activeDownloads => 'Active Downloads';
  String get pauseAll => 'Pause All';
  String get resumeAll => 'Resume All';
  String get downloadingLabel => 'Downloading…';
  String get pausedLabel => 'Paused';
  String get failedLabel => 'Failed';
  String failedWithReason(String reason) => 'Failed — $reason';
  String get offlineLibrary => 'Offline Library';
  String get colSong => 'Song';
  String get colQuality => 'Quality';
  String get colSize => 'Size';
  String get colAction => 'Action';
  String get playOffline => 'Play Offline';
  String get pause => 'Pause';
  String get resume => 'Resume';
  String get delete => 'Delete';
  String get downloadsEmptyTitle => 'No offline tracks yet';
  String get downloadsEmptyBody =>
      'Download any track from Home shelves or the bottom player bar.';
  String trackCountLabel(int count) => count == 1 ? '1 track' : '$count tracks';

  // Analytics Screen
  String get analyticsTitle => 'Listening Statistics';
  String get analyticsSubtitle =>
      'Your habits, favorites, and listening rhythm.';
  String get range7d => '7 Days';
  String get range30d => '30 Days';
  String get rangeAll => 'All Time';
  String get kpiTotalTime => 'Total Time';
  String get kpiSessions => 'Sessions';
  String get kpiStreak => 'Streak';
  String get kpiCompletion => 'Completion Rate';
  String streakValue(int days) => days == 1 ? '1 day' : '$days days';
  String completionPercent(int pct) => '$pct%';
  String kpiUniqueTracks(int n) =>
      n == 1 ? '1 unique track' : '$n unique tracks';
  String kpiUniqueArtists(int n) => n == 1 ? '1 artist' : '$n artists';
  String get kpiConsecutiveDays => 'consecutive days';
  String kpiSkippedOffline(int skips, int offline) =>
      '$offline offline · $skips skipped';
  String get dailyListeningChart => 'Daily Listening';
  String get listeningByAccountTitle => 'Listening by account';
  String listeningByAccountSubtitle(int count) =>
      count == 1 ? '1 saved account' : '$count saved accounts';
  String get accountActiveBadge => 'Active';
  String get unknownOrRemovedAccounts => 'Unknown or removed accounts';
  String get sortByTime => 'Time';
  String get sortByPlays => 'Plays';
  String peakLabel(String formatted) => 'Peak $formatted';

  String formatAccountListeningDuration(Duration duration) {
    final totalSeconds = duration.inSeconds < 0 ? 0 : duration.inSeconds;
    final hours = totalSeconds ~/ 3600;
    final minutes = (totalSeconds % 3600) ~/ 60;

    if (hours > 0) return '${hours}h ${minutes}m';
    if (minutes > 0) return '${minutes}m';
    if (totalSeconds > 0) return '${totalSeconds}s';
    return '0m';
  }

  String get minutesAxisLabel => 'minutes';
  String get dailyListeningEmpty =>
      'No daily listening recorded in this range.';
  String get topTracks => 'Top Tracks';
  String get topArtists => 'Top Artists';
  String get recentSessions => 'Recent Sessions';
  String get recentSessionsPreviousPage => 'Previous page';
  String get recentSessionsNextPage => 'Next page';
  String get clearAllDataTitle => 'Clear all data';
  String get clearAllDataSubtitle =>
      'Permanently delete all listening history and statistics from this device.';
  String get clearAllDataButton => 'Clear all data';
  String get clearAllDataDialogTitle => 'Are you sure?';
  String get clearAllDataDialogMessage =>
      'Are you sure you want to delete all listening history and statistics? This action cannot be undone.';
  String get clearAllDataConfirm => 'Delete all';
  String get clearAllDataSuccessToast =>
      'All listening history and statistics deleted.';
  String get noTracksPlayed => 'No tracks played yet.';
  String get noArtistsRecorded => 'No artists recorded yet.';
  String get noSessionsYet => 'No sessions recorded in this timeframe.';
  String playsCount(int count) => count == 1 ? '1 play' : '$count plays';
  String minutesUnit(int mins) => '$mins min';

  String formatDurationLocalized(Duration duration) {
    final totalSeconds = duration.inSeconds < 0 ? 0 : duration.inSeconds;
    final hours = totalSeconds ~/ 3600;
    final minutes = (totalSeconds % 3600) ~/ 60;
    final seconds = totalSeconds % 60;

    if (hours > 0) return '${hours}h ${minutes}m';
    if (minutes > 0) return '${minutes}m';
    return '${seconds}s';
  }

  String formatDurationDetailed(Duration duration) {
    final totalSeconds = duration.inSeconds < 0 ? 0 : duration.inSeconds;
    final hours = totalSeconds ~/ 3600;
    final minutes = (totalSeconds % 3600) ~/ 60;
    final seconds = totalSeconds % 60;

    if (hours > 0) return '${hours}h ${minutes}m';
    if (minutes > 0 && seconds > 0) return '${minutes}m ${seconds}s';
    if (minutes > 0) return '${minutes}m';
    return '${seconds}s';
  }

  String trackListeningStats(
    Duration duration,
    int plays, {
    bool playsFirst = false,
  }) {
    final timeLabel = formatDurationLocalized(duration);
    final playLabel = playsCount(plays);
    return playsFirst ? '$playLabel · $timeLabel' : '$timeLabel · $playLabel';
  }

  String outcomeLabel(String outcome) {
    return switch (outcome.trim().toLowerCase()) {
      'open' => 'In progress',
      'completed' => 'Completed',
      'skipped' => 'Skipped',
      'replaced' => 'Replaced',
      'interrupted' => 'Interrupted',
      'error' => 'Error',
      _ => outcome.toUpperCase(),
    };
  }

  // Settings Screen
  String get settingsSubtitle => 'Audio, language, and cross-device sync.';
  String get eqSectionTitle => '10-Band Equalizer';
  String get eqSectionSubtitle => '31 Hz – 16 kHz · ±12 dB';
  String get enabledLabel => 'Enabled';
  String get eqPresetCustom => 'Custom';
  String get eqResetFlat => 'Reset';

  String eqPresetLabel(String englishName) => englishName;

  String get generalSectionTitle => 'General';
  String get languageTitle => 'Language';
  String get languageLabel => 'Display language';
  String get loudnessTitle => 'Loudness Normalization';
  String loudnessSubtitle(double trimDb) {
    final sign = trimDb >= 0 ? '+' : '';
    return 'Balances volume across tracks ($sign${trimDb.toStringAsFixed(1)} dB)';
  }

  String get ytAccountTitle => 'YouTube Music Account';
  String get youtubeListeningHistory => 'YouTube Music listening history';

  String get switchAccount => 'Switch account';
  String get addAccount => 'Add account';
  String get activeAccount => 'Active';
  String get removeAccount => 'Sign out of account';
  String get switchingAccount => 'Switching account…';
  String get accountChangeFailed => 'Could not update the account.';
  String savedAccountName(int number) => 'YouTube Music account $number';

  String get importCookies => 'Import Cookies';
  String get signOut => 'Sign Out';
  String get cookieDialogTitle => 'Import YouTube Music Cookies';
  String get cookieDialogHint =>
      'Paste the Cookie header from music.youtube.com (must include SAPISID or __Secure-3PAPISID). Stored exclusively in OS secure storage.';
  String get saveCookies => 'Save Cookies';
  String get cookiesSaved => 'Cookies saved securely.';
  String get cookiesFailed => 'Cookie import failed.';
  String recreateEngineLabel(int instanceId) =>
      'Restart Engine (mpv #$instanceId)';
  String get copyDiagnosticsLabel => 'Copy diagnostic logs';
  String get diagnosticsCopiedToast =>
      'Diagnostic logs copied (no cookies, tokens, or account data included).';

  String get audioOutputTitle => 'Audio Output Device';
  String get audioOutputEmpty => 'Waiting for audio devices...';

  String get syncSectionTitle => 'PocketBase Cross-Device Sync';
  String get syncSectionSubtitle =>
      'Listening history and settings stay synced across devices.';
  String get syncConnected => 'Connected';
  String get syncLocalOnly => 'Local';
  String get serverUrlLabel => 'Server URL';
  String get saveUrl => 'Save';
  String get saveUrlOk => 'Server URL saved.';
  String get testConnection => 'Test';
  String get testConnectionOk => 'Connection OK.';
  String get emailLabel => 'Email';
  String get passwordLabel => 'Password';
  String get signIn => 'Sign In';
  String get signInOk => 'Signed in.';
  String get autoSyncTitle => 'Auto-Sync';
  String get syncNow => 'Sync Now';
  String get syncNowOk => 'Sync complete.';
  String get syncing => 'Syncing…';
  String get thisDeviceLabel => 'This device';
  String pendingEventsLabel(int count) => 'Pending events: $count';
  String get watchtimeGateTitle => 'Watchtime Reporting (Dev Gate)';
  String get debugModeHint =>
      'Launch with --dart-define=UI=debug for the diagnostic workbench.';

  // Link resolution feedback
  String linkResolving(String kind) {
    final localizedKind = kind;
    return 'Resolving link ($localizedKind)...';
  }

  String linkPlaying(String id) => 'Playing: $id';

  String get unknownArtist => 'Unknown artist';

  String localizeArtist(String? raw, {String fallback = ''}) {
    final trimmed = (raw ?? '').trim();
    if (trimmed.isEmpty) return fallback;

    return trimmed;
  }

  String localizeShelfTitle(String rawTitle) => rawTitle.trim();

  String localizeItemTitle(String rawTitle) => rawTitle.trim();

  // Player Page (UP NEXT / LYRICS / RELATED) & Autoplay
  String get playerTabUpNext => 'UP NEXT';
  String get playerTabLyrics => 'LYRICS';
  String get playerTabRelated => 'RELATED';
  String get playingFromLabel => 'Playing from:';
  String get queueTrackAdded => 'Added';
  String get saveQueueButton => 'Save';
  String get autoplayTitle => 'Autoplay';
  String get autoplaySubtitle => 'Add similar songs to the end of the queue.';
  String get autoplayOnBanner => 'Autoplay is on';
  String get autoplayOffHint =>
      'Autoplay is off — only queued tracks will play.';
  String get toastAddedQueueAutoplayOff =>
      'Added to queue • Autoplay turned off';
  String get relatedLoading => 'Loading related...';
  String get relatedEmpty => 'No related content found for this track.';
  String get chipAllFallback => 'All';
  String get playlistLabel => 'Playlist';
  String get albumLabel => 'Album';
  String get artistLabel => 'Artist';

  // Profile Settings (active account + custom override)
  String get profileSectionTitle => 'Profile';
  String profileSectionSubtitle(String service) =>
      'Use your $service name and photo or set a custom profile.';
  String get profileSourceCustom => 'Custom Profile';
  String profileSource(String service) => '$service Account';
  String get profileDisplayNameLabel => 'Display name';
  String profileDisplayNameHint(String service) =>
      'Leave blank to use your $service name';
  String get profileAvatarUrlLabel => 'Photo file path or URL';
  String get profileAvatarUrlHint =>
      'Pick a local image or paste an https://... URL';
  String get profileChoosePhoto => 'Choose Photo';
  String get profileSave => 'Save Profile';
  String profileReset(String service) => 'Reset to $service Profile';
  String get profileSavedToast => 'Profile settings saved.';
  String profileResetToast(String service) =>
      'Your $service profile is now in use.';
  String get profilePhotoUpdatedToast => 'Profile photo updated.';
  String get profilePickerUnavailable =>
      'Native file picker is unavailable on this platform; paste an image URL instead.';

  // YouTube Watch-History Reporting
  String get reportYtHistoryTitle => 'Report to YouTube watch history';
  String get reportYtHistorySubtitle =>
      'Reports played tracks to your YouTube Music history so Home and mix recommendations adapt as you listen.';

  // Phase 7.4: Dislike feedback, Song | Video toggle, and Resonance GPU backdrop
  String get toastDislikedUpdated => 'Disliked · Recommendations updated';
  String get mediaModeSong => 'Song';
  String get mediaModeVideo => 'Video';
  String get mediaVideoUnavailable =>
      'No video stream available for this track';
  String get videoLoadFailed => 'Video unavailable';
  String get heatwaveTitle => 'Live GPU backdrop effects';
  String get playerBarLayoutTitle => 'Player bar layout';
  String get playerBarLayoutSubtitle =>
      'Choose how playback controls and track info are arranged.';
  String get sidebarPlaylistLayoutTitle => 'Sidebar playlist layout';
  String get sidebarPlaylistLayoutSubtitle =>
      'Choose whether sidebar playlists display square covers or compact text.';
  String get layoutYouTubeMusic => 'YouTube Music layout';
  String get layoutCenteredPlayer => 'Centered layout';
  String get layoutArtworkSidebar => 'Cover art layout';
  String get heatwaveSubtitle =>
      'Enables Shore on Home and smooth Resonance waves in Now Playing.';

  // Phase 7.6 Search & Motion strings
  String get searchFilterAll => 'All';
  String get searchFilterSongs => 'Songs';
  String get searchFilterVideos => 'Videos';
  String get searchFilterAlbums => 'Albums';
  String get searchFilterArtists => 'Artists';
  String get searchFilterPlaylists => 'Playlists';
  String get searchTopResult => 'Top result';
  String get searchShowingResultsFor => 'Showing results for:';
  String get searchInsteadFor => 'Search instead for:';
  String get searchDidYouMean => 'Did you mean:';
  String get searchRecentTitle => 'Recent searches';
  String searchResultsTitle(String query) => 'Results for “$query”';
  String searchEmptyMessage(String query) =>
      'No YouTube Music results found for “$query”.';
  String get searchStartHint =>
      'Type a song, artist, album, or video above and press Enter.';
  String get actionUndo => 'Undo';
  String get playAction => 'Play';
  String get actionSwipeRemove => 'Remove';
  String toastQueueRemoved(String title) => 'Removed “$title” from queue';
  String get toastSyncCompleted => 'Sync completed';

  // Phase 8.1 Performance / Reduced Motion
  String get appearancePerformanceTitle => 'Appearance and performance';
  String get performanceModeTitle => 'Performance mode';
  String get performanceModeSubtitle =>
      'Disables live background shaders and animations for minimal GPU usage while gaming.';
  String get pauseUnfocusedAnimationsTitle => 'Pause animations when unfocused';
  String get pauseUnfocusedAnimationsSubtitle =>
      'Reduces GPU usage when the window loses focus. Turn off to keep animations live on a second monitor.';

  // Phase 8.2 Artist Page, Search Suggestions & Show All
  String get showAllAction => 'Show all';
  String get loadMoreResults => 'Load more results';
  String get artistTopSongs => 'Top Songs';
  String get artistShuffle => 'Shuffle';
  String get artistRadio => 'Radio';
  String get artistAbout => 'About';

  String get updatesTitle => 'About and updates';
  String updateCurrentVersion(String version) => 'Current version: v$version';
  String get openSourceLicenses => 'Open-source licenses';
  String get licenseLegalese =>
      'Copyright (C) 2026 Sona Contributors · GNU GPL v3.0 only · Provided without warranty.';
  String get updateCheck => 'Check for updates';
  String get updateChecking => 'Checking for updates…';
  String get updateUpToDate => 'Sona is up to date';
  String updateAvailable(String version) => 'New version available: v$version';
  String updateAvailablePatch(String version, String sizeLabel) =>
      'New version available: v$version · ~$sizeLabel fast patch';
  String get updateAction => 'Update';
  String get updateNow => 'Update now';
  String get updateWhatsNew => 'What’s new';
  String get updateSkipVersion => 'Skip this version';
  String get updateDismiss => 'Dismiss update banner';
  String updateDownloading(int percent) => 'Downloading… $percent%';
  String updateDownloadingPatch(int percent, String sizeLabel) =>
      'Downloading fast patch… $percent% (~$sizeLabel)';
  String get updateInstalling => 'Starting installation…';
  String get updateApplyingPatch => 'Applying fast update…';
  String get updatePatchFailedNotice =>
      'Fast update could not be applied and Sona rolled back safely. Retry with the full installer.';
  String get updateRetryFullInstaller => 'Use full installer';
  String updateCompletedToast(String version) => 'Updated Sona to v$version';
  String formatApproxDownloadSize(int bytes) {
    final mb = bytes / (1024 * 1024);
    if (mb < 1.0) return '<1 MB';
    if (mb < 10.0) return '${mb.toStringAsFixed(1)} MB';
    return '${mb.round()} MB';
  }

  String get updateRepositoryMissing =>
      'The update repository has not been configured.';
  String get updateCheckFailed =>
      'Could not check for updates. Try again later.';
  String get updateDownloadFailed =>
      'Could not download the update. Try again.';
  String get updateInstallFailed => 'Could not start the installer. Try again.';
  String get updateWindowsOnly => 'In-app updates are available on Windows.';
  String get artistLoadErrorTitle => 'Could not load artist page';
  String get removeFromHistoryTooltip => 'Remove from search history';
  String get clearSearchHistory => 'Clear search history';
  String get deletePlaylist => 'Delete playlist';
  String confirmPlaylistDeletion(String title, String provider) =>
      'Delete “$title” from your $provider account?';
  String get playlistNeedsEdit =>
      'Playlist created. Open it to retry saving the details.';
  String get playlistDeleted => 'Playlist deleted.';
  String get editPlaylist => 'Edit playlist';
  String get chooseCover => 'Choose cover';
  String get playlistCoverLocalHint =>
      'Visible only in this Sona profile on this device. Drag & drop an image or GIF.';
  String get dropCoverHint => 'Drop image or GIF here';
  String get playlistLinkLabel => 'Playlist link';
  String get copyLinkAction => 'Copy';
  String get copiedAction => 'Copied';
  String get playlistLinkCopied => 'Playlist link copied.';
  String get unsupportedCoverFormat =>
      'Unsupported file. Drop a PNG, JPG, WebP, or GIF image.';
  String get hourlyListening => 'Listening by hour';
  String get allListeningAccounts => 'All accounts';
  String get listeningAccountFilter => 'Filter statistics by account';
  String get searchHistoryEmpty => 'No search history yet';
  String get actionPinToSidebar => 'Pin to sidebar';
  String get actionUnpinFromSidebar => 'Unpin from sidebar';
  String toastPinnedToSidebar(String title) => 'Pinned "$title" to sidebar';
  String toastUnpinnedFromSidebar(String title) =>
      'Unpinned "$title" from sidebar';
  String get undoAction => 'Undo';
  String get tooltipPlayPlaylist => 'Play playlist';

  String get providerYouTubeMusic => 'YouTube Music';
  String get removePlaylistItem => 'Remove from playlist';
  String get follow => 'Follow';
  String get unfollow => 'Unfollow';
  String get albumUnavailable => 'Album information is unavailable.';
  String get openAlbum => 'Open album';
  String localizeMoodChip(String rawLabel) => rawLabel.trim();

  // Theme color settings
  String get themeColorTitle => 'Theme color';
  String get themeColorSubtitle =>
      'Adapt accents to the playing album art or keep one fixed color.';
  String get themeModeDynamic => 'Dynamic (Album Art)';
  String get themeModeStatic => 'Static Color';

  // Feedback settings and modal
  String get feedbackTitle => 'Feedback';
  String get feedbackSubtitle =>
      'Share bug reports, ideas, or suggestions to help improve Sona.';
  String get feedbackButton => 'Feedback';
  String get feedbackDialogTitle => 'Send Feedback';
  String get feedbackCategoryLabel => 'Category';
  String get feedbackTypeBug => 'Bug Report';
  String get feedbackTypeFeature => 'Feature Request';
  String get feedbackTypeSuggestion => 'Suggestion';
  String get feedbackTypeOther => 'Other';
  String get feedbackMessageLabel => 'Message';
  String get feedbackMessageHint =>
      'Tell us what happened or what you would like to see...';
  String feedbackMessageMinHint(int min) => 'Minimum $min characters';
  String get feedbackContactLabel =>
      'Contact (optional — Discord, GitHub, or email)';
  String get feedbackContactHint => '@handle or name@example.com';
  String get feedbackPrivacyNotice =>
      'Only your message, app version, and OS version are sent. No account data, tokens, or listening history are included.';
  String get feedbackPreferGitHub => 'Prefer GitHub Issues?';
  String get feedbackSubmit => 'Send feedback';
  String get feedbackSending => 'Sending...';
  String get feedbackSentToast => 'Feedback sent. Thank you!';
  String get feedbackGitHubLinkCopiedToast =>
      'GitHub Issues link copied to clipboard.';
  String feedbackCooldownRemaining(int minutes) => minutes == 1
      ? 'You can send feedback again in 1 minute.'
      : 'You can send feedback again in $minutes minutes.';

  // First-launch and signed-out screen
  String get signInTitle => 'Sign In';
  String get continueWithGoogle => 'Continue with Google';

  // Phase 1: Smooth pause/resume fade
  String get smoothPauseFadeTitle => 'Smooth pause/resume fade';
  String get smoothPauseFadeSubtitle =>
      'Gently fades audio volume over 150 ms when pausing or resuming playback.';

  // Phase 2: Discord Rich Presence
  String get discordRpcTitle => 'Discord Rich Presence';
  String get discordRpcSubtitle =>
      'Display what you are listening to on your Discord profile via local IPC.';
  String get discordRpcEnableTitle => 'Enable Discord Rich Presence';
  String get discordRpcEnableSubtitle =>
      'Shows live track title, artist, album art, and elapsed time while Discord is open.';
  String get discordRpcShowPausedTitle => 'Show while paused';
  String get discordRpcShowPausedSubtitle =>
      'Keep your current track visible with a Paused badge instead of clearing presence.';
  String get discordRpcListenButtonTitle =>
      'Show "Listen on YouTube Music" button';
  String get discordRpcListenButtonSubtitle =>
      'Attach a direct link button to the currently playing YouTube Music track.';
  String get discordRpcAppIdLabel =>
      'Discord Application ID (optional override)';
  String get discordRpcAppIdHint => 'e.g. 1234567890123456789';
  String get discordRpcAppIdSave => 'Save App ID';
  String get discordRpcAppIdSaved => 'Discord Application ID saved.';
  String get discordRpcUnconfiguredNote =>
      'No Discord Application ID is bundled in this build. Enter your own Application ID from the Discord Developer Portal to enable Rich Presence.';

  // Phase 3: ListenBrainz Scrobbling
  String get scrobblingTitle => 'Integrations & Scrobbling';
  String get scrobblingSubtitle =>
      'Scrobble played tracks to ListenBrainz per profile with offline retry queuing.';
  String get listenBrainzTitle => 'ListenBrainz';
  String get listenBrainzEnableTitle => 'Enable ListenBrainz scrobbling';
  String get listenBrainzEnableSubtitle =>
      'Submit playing_now and completed listens to ListenBrainz or a compatible server.';
  String get listenBrainzTokenLabel => 'ListenBrainz User Token';
  String get listenBrainzTokenHint => 'Paste your ListenBrainz user token';
  String get listenBrainzBaseUrlLabel => 'API Server URL (optional)';
  String get listenBrainzConnect => 'Verify & Connect';
  String get listenBrainzDisconnect => 'Disconnect';
  String listenBrainzConnectedToast(String user) =>
      'Connected ListenBrainz as $user.';
  String get listenBrainzDisconnectedToast => 'Disconnected ListenBrainz.';
  String scrobbleConnectedAs(String user) => 'Connected as $user';
  String get scrobbleNotConnected => 'Not connected';
  String scrobblePendingQueue(int count) => count == 1
      ? '1 offline scrobble queued'
      : '$count offline scrobbles queued';
  String get scrobbleFlushNow => 'Retry now';
  String scrobbleFlushedToast(int count) => count == 1
      ? 'Submitted 1 queued scrobble.'
      : 'Submitted $count queued scrobbles.';

  // Phase 4: Global Hotkeys
  String get globalHotkeysTitle => 'Global Hotkeys';
  String get globalHotkeysSubtitle =>
      'Control Sona while unfocused or inside fullscreen apps using native Windows hotkeys.';
  String get globalHotkeysEnableTitle => 'Enable global hotkeys';
  String get globalHotkeysEnableSubtitle =>
      'Registers the shortcuts below system-wide with Windows.';
  String get globalHotkeysReset => 'Reset to defaults';
  String get globalHotkeysResetToast => 'Global hotkeys reset to defaults.';
  String get globalHotkeysNotSet => 'Not set';
  String get globalHotkeysPressPrompt => 'Press shortcut (Esc to cancel)';
  String get globalHotkeysClearTooltip => 'Unbind shortcut';
  String get globalHotkeysNeedsModifier =>
      'Include Ctrl, Alt, Shift, or Win (or use a Function or Media key).';
  String get globalHotkeysUnsupportedKey =>
      'This key cannot be used as a Windows global hotkey.';
  String globalHotkeysDuplicateConflict(String others) =>
      'Duplicate shortcut: also assigned to $others.';
  String get globalHotkeysOsConflict =>
      'Could not register: already claimed by Windows or another app.';
  String globalHotkeysActionLabel(String storageKey) => switch (storageKey) {
    'playPause' => 'Play / Pause',
    'nextTrack' => 'Next track',
    'previousTrack' => 'Previous track',
    'volumeUp' => 'Volume up',
    'volumeDown' => 'Volume down',
    'muteToggle' => 'Mute / Unmute',
    'likeToggle' => 'Like / Unlike track',
    'toggleWindow' => 'Show / Hide Sona window',
    _ => storageKey,
  };
}
