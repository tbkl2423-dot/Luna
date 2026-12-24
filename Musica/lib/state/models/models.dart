/// State-layer value models, re-exported domain models, and snapshots exposed to UI (`CONTRACTS.md`).
///
/// Ownership: `lib/state/models/`.
/// UI layers import domain models ONLY via `package:ytmusic_client/state/models/models.dart`,
/// never directly from `lib/core/`.
library;

import 'package:flutter/foundation.dart';
import 'package:ytmusic_client/core/innertube/models/models.dart';
import 'package:ytmusic_client/core/playback/equalizer.dart';
import 'package:ytmusic_client/state/commands.dart';

export 'package:ytmusic_client/core/analytics/analytics_models.dart'
    show
        AccountListeningBreakdown,
        AnalyticsSource,
        AnalyticsSummary,
        AnalyticsTimeframe,
        DailyListeningBucket,
        ListeningSessionRecord,
        PeriodBucket,
        PeriodMonth,
        PlayEventOutcome,
        SourceBreakdown,
        TopArtist,
        TopTrack;
export 'package:ytmusic_client/core/discord/discord_rpc_models.dart'
    show DiscordRpcSettings;
export 'package:ytmusic_client/core/downloads/download_models.dart'
    show DownloadItem, DownloadReconcileResult, DownloadStatus;
export 'package:ytmusic_client/core/feedback/feedback_config.dart'
    show
        kFeedbackCooldown,
        kFeedbackGitHubIssuesUrl,
        kFeedbackMaxContactLength,
        kFeedbackMaxMessageLength,
        kFeedbackMinMessageLength;
export 'package:ytmusic_client/core/feedback/feedback_models.dart'
    show FeedbackErrorCode, FeedbackException, FeedbackPayload, FeedbackType;
export 'package:ytmusic_client/core/feedback/feedback_service.dart'
    show FeedbackService;
export 'package:ytmusic_client/core/hotkeys/global_hotkey_models.dart'
    show
        GlobalHotkeyAction,
        HotkeyBinding,
        HotkeyBindingsConfig,
        kDefaultGlobalHotkeyBindings,
        kHotkeyModAlt,
        kHotkeyModControl,
        kHotkeyModShift,
        kHotkeyModWin;
export 'package:ytmusic_client/core/innertube/saved_account.dart'
    show SavedAccount;
export 'package:ytmusic_client/core/innertube/auth.dart'
    show
        AuthStateKind,
        AuthStatus,
        GoogleSignInException,
        GoogleSignInLauncher,
        GoogleSignInResult;
export 'package:ytmusic_client/core/innertube/models/models.dart'
    show
        AccountProfile,
        AlbumRef,
        ArtistPage,
        ArtistProfileCacheEntry,
        ArtistRef,
        AudioFormat,
        FeedAlbum,
        FeedArtist,
        FeedItem,
        FeedPlaylist,
        FeedRow,
        FeedTrack,
        HomeFeed,
        LibraryPlaylist,
        LoudnessInfo,
        PinnedSidebarPlaylist,
        PlaybackTrackingInfo,
        QueueItem,
        QueueOrigin,
        RadioMoodChip,
        RadioPage,
        SearchFilter,
        SearchResults,
        SearchShelf,
        SearchSpellCorrection,
        SearchSuggestionItem,
        SearchSuggestionRun,
        SearchSuggestionsResult,
        StreamInfo,
        StreamOrigin,
        Thumbnail,
        Track,
        TrackRating;
export 'package:ytmusic_client/core/innertube/playback_reporter.dart'
    show ReportingBeaconRecord, ReportingStatus;
export 'package:ytmusic_client/core/links/link_parser.dart'
    show ParsedLink, ParsedLinkKind;
export 'package:ytmusic_client/core/links/link_resolver.dart'
    show ResolvedLinkTarget;
export 'package:ytmusic_client/core/lyrics/lyrics_models.dart'
    show LyricLine, LyricsDocument, LyricsSnapshot, LyricsSource;
export 'package:ytmusic_client/core/palette/palette_extractor.dart'
    show buildPaletteFromSeedArgb, wcagContrastRatio;
export 'package:ytmusic_client/core/palette/palette_models.dart'
    show TrackPalette;
export 'package:ytmusic_client/core/palette/static_theme_presets.dart'
    show
        StaticThemeColor,
        ThemeColorMode,
        buildStaticThemePalette,
        kDefaultStaticThemeColorId,
        kStaticThemeColors,
        staticThemeColorById;
export 'package:ytmusic_client/core/playback/audio_engine.dart'
    show AudioDevice;
export 'package:ytmusic_client/core/playback/equalizer.dart'
    show
        EqualizerPreset,
        EqualizerPresets,
        EqualizerSettings,
        kEqMaxGainDb,
        kEqMinGainDb,
        kEqualizerBandFrequenciesHz,
        kEqualizerBandLabels;
export 'package:ytmusic_client/core/scrobble/scrobble_config.dart'
    show kDefaultListenBrainzBaseUrl;
export 'package:ytmusic_client/core/scrobble/scrobble_models.dart'
    show ScrobbleProfileStatus, ScrobbleProvider;
export 'package:ytmusic_client/core/sync/sync_models.dart'
    show
        SettingsSyncAction,
        SyncConfig,
        SyncHealthResult,
        SyncPhase,
        SyncRunResult,
        SyncStatus;

enum UiMode {
  debug,
  real;

  static UiMode fromDefine(String raw) {
    return switch (raw.trim().toLowerCase()) {
      'debug' => UiMode.debug,
      _ => UiMode.real,
    };
  }
}

enum PlayerBarLayout {
  youtubeMusic,
  centered;

  String get storageValue => switch (this) {
    PlayerBarLayout.youtubeMusic => 'youtubeMusic',
    PlayerBarLayout.centered => 'centered',
  };

  static PlayerBarLayout fromStorage(Object? raw) {
    if (raw == true) return PlayerBarLayout.centered;
    final normalized = raw?.toString().trim().toLowerCase() ?? '';
    return normalized == 'centered'
        ? PlayerBarLayout.centered
        : PlayerBarLayout.youtubeMusic;
  }
}

enum SidebarPlaylistLayout {
  youtubeMusic,
  artwork;

  String get storageValue => switch (this) {
    SidebarPlaylistLayout.youtubeMusic => 'youtubeMusic',
    SidebarPlaylistLayout.artwork => 'artwork',
  };

  static SidebarPlaylistLayout fromStorage(Object? raw) {
    if (raw == true) return SidebarPlaylistLayout.artwork;
    final normalized = raw?.toString().trim().toLowerCase() ?? '';
    return normalized == 'artwork'
        ? SidebarPlaylistLayout.artwork
        : SidebarPlaylistLayout.youtubeMusic;
  }
}

@immutable
final class AppBootstrapInfo {
  const AppBootstrapInfo({
    required this.uiMode,
    required this.watchtimeBuildFlagEnabled,
    required this.initialized,
  });

  final UiMode uiMode;
  final bool watchtimeBuildFlagEnabled;
  final bool initialized;
}

@immutable
final class HomeSnapshot {
  const HomeSnapshot({
    this.loading = false,
    this.loadingMore = false,
    this.feed,
    this.error,
  });

  static const HomeSnapshot initial = HomeSnapshot();

  final bool loading;
  final bool loadingMore;
  final HomeFeed? feed;
  final AppFailure? error;

  HomeSnapshot copyWith({
    bool? loading,
    bool? loadingMore,
    HomeFeed? feed,
    AppFailure? error,
    bool clearError = false,
  }) {
    return HomeSnapshot(
      loading: loading ?? this.loading,
      loadingMore: loadingMore ?? this.loadingMore,
      feed: feed ?? this.feed,
      error: clearError ? null : (error ?? this.error),
    );
  }
}

enum QueueRepeatMode { off, all, one }

@immutable
final class QueueSnapshot {
  const QueueSnapshot({
    this.items = const [],
    this.currentIndex = -1,
    this.primaryCount = 0,
    this.autoplayEnabled = true,
    this.autoExtending = false,
    this.seedTrack,
    this.hasMore = false,
    this.lyricsBrowseId,
    this.relatedBrowseId,
    this.relatedFeed,
    this.relatedLoading = false,
    this.moodChips = const [],
    this.activeChipPlaylistId,
    this.loadingChip = false,
    this.sourceLabel,
    this.repeatMode = QueueRepeatMode.off,
    this.shuffleEnabled = false,
  });

  static const QueueSnapshot empty = QueueSnapshot();

  final List<QueueItem> items;
  final int currentIndex;
  final int primaryCount;
  final bool autoplayEnabled;
  final bool autoExtending;
  final Track? seedTrack;
  final bool hasMore;
  final String? lyricsBrowseId;
  final String? relatedBrowseId;
  final HomeFeed? relatedFeed;
  final bool relatedLoading;
  final List<RadioMoodChip> moodChips;
  final String? activeChipPlaylistId;
  final bool loadingChip;
  final String? sourceLabel;
  final QueueRepeatMode repeatMode;
  final bool shuffleEnabled;

  List<QueueItem> get primaryItems {
    final split = primaryCount.clamp(0, items.length);
    return items.sublist(0, split);
  }

  List<QueueItem> get autoplayItems {
    if (!autoplayEnabled) return const [];
    final split = primaryCount.clamp(0, items.length);
    if (split >= items.length) return const [];
    return items.sublist(split);
  }

  QueueItem? get currentItem =>
      (currentIndex >= 0 && currentIndex < items.length)
      ? items[currentIndex]
      : null;

  QueueItem? get nextItem =>
      (currentIndex >= 0 && currentIndex + 1 < items.length)
      ? items[currentIndex + 1]
      : null;

  QueueSnapshot copyWith({
    List<QueueItem>? items,
    int? currentIndex,
    int? primaryCount,
    bool? autoplayEnabled,
    bool? autoExtending,
    Track? seedTrack,
    bool clearSeed = false,
    bool? hasMore,
    String? lyricsBrowseId,
    bool clearLyricsBrowseId = false,
    String? relatedBrowseId,
    bool clearRelatedBrowseId = false,
    HomeFeed? relatedFeed,
    bool clearRelatedFeed = false,
    bool? relatedLoading,
    List<RadioMoodChip>? moodChips,
    String? activeChipPlaylistId,
    bool clearActiveChip = false,
    bool? loadingChip,
    String? sourceLabel,
    bool clearSourceLabel = false,
    QueueRepeatMode? repeatMode,
    bool? shuffleEnabled,
  }) {
    return QueueSnapshot(
      items: items ?? this.items,
      currentIndex: currentIndex ?? this.currentIndex,
      primaryCount: primaryCount ?? this.primaryCount,
      autoplayEnabled: autoplayEnabled ?? this.autoplayEnabled,
      autoExtending: autoExtending ?? this.autoExtending,
      seedTrack: clearSeed ? null : (seedTrack ?? this.seedTrack),
      hasMore: hasMore ?? this.hasMore,
      lyricsBrowseId: clearLyricsBrowseId
          ? null
          : (lyricsBrowseId ?? this.lyricsBrowseId),
      relatedBrowseId: clearRelatedBrowseId
          ? null
          : (relatedBrowseId ?? this.relatedBrowseId),
      relatedFeed: clearRelatedFeed ? null : (relatedFeed ?? this.relatedFeed),
      relatedLoading: relatedLoading ?? this.relatedLoading,
      moodChips: moodChips ?? this.moodChips,
      activeChipPlaylistId: clearActiveChip
          ? null
          : (activeChipPlaylistId ?? this.activeChipPlaylistId),
      loadingChip: loadingChip ?? this.loadingChip,
      sourceLabel: clearSourceLabel ? null : (sourceLabel ?? this.sourceLabel),
      repeatMode: repeatMode ?? this.repeatMode,
      shuffleEnabled: shuffleEnabled ?? this.shuffleEnabled,
    );
  }
}

enum PlaybackPhase {
  idle,
  resolving,
  buffering,
  playing,
  paused,
  stopped,
  error,
}

@immutable
final class PlaybackSnapshot {
  const PlaybackSnapshot({
    this.phase = PlaybackPhase.idle,
    this.track,
    this.position = Duration.zero,
    this.duration = Duration.zero,
    this.bufferedPosition = Duration.zero,
    this.volume = 1.0,
    this.appliedVolumeTrimDb = 0.0,
    this.loudnessNormalizationEnabled = true,
    this.audioDeviceId = 'auto',
    this.activeAudioFilter = '',
    this.engineInstanceId = 0,
    this.resolvedByClient,
    this.diagnosticLogs = const [],
    this.lastFailure,
    this.isOffline = false,
    this.equalizer = EqualizerSettings.flat,
    this.videoStreamUrl,
    this.videoHttpHeaders = const {},
  });

  static const PlaybackSnapshot initial = PlaybackSnapshot();

  final PlaybackPhase phase;
  final Track? track;
  final Duration position;
  final Duration duration;
  final Duration bufferedPosition;
  final double volume;
  final double appliedVolumeTrimDb;
  final bool loudnessNormalizationEnabled;
  final String? audioDeviceId;
  final String activeAudioFilter;
  final int engineInstanceId;
  final String? resolvedByClient;
  final List<String> diagnosticLogs;
  final AppFailure? lastFailure;
  final bool isOffline;
  final EqualizerSettings equalizer;
  final String? videoStreamUrl;
  final Map<String, String> videoHttpHeaders;

  bool get hasVideo => videoStreamUrl != null && videoStreamUrl!.isNotEmpty;

  String get originLabel =>
      isOffline ? 'offline' : (track != null ? 'stream' : 'none');

  PlaybackSnapshot copyWith({
    PlaybackPhase? phase,
    Track? track,
    bool clearTrack = false,
    Duration? position,
    Duration? duration,
    Duration? bufferedPosition,
    double? volume,
    double? appliedVolumeTrimDb,
    bool? loudnessNormalizationEnabled,
    String? audioDeviceId,
    String? activeAudioFilter,
    int? engineInstanceId,
    String? resolvedByClient,
    bool clearResolvedByClient = false,
    List<String>? diagnosticLogs,
    AppFailure? lastFailure,
    bool clearFailure = false,
    bool? isOffline,
    EqualizerSettings? equalizer,
    String? videoStreamUrl,
    bool clearVideoStream = false,
    Map<String, String>? videoHttpHeaders,
  }) {
    return PlaybackSnapshot(
      phase: phase ?? this.phase,
      track: clearTrack ? null : (track ?? this.track),
      position: position ?? this.position,
      duration: duration ?? this.duration,
      bufferedPosition: bufferedPosition ?? this.bufferedPosition,
      volume: volume ?? this.volume,
      appliedVolumeTrimDb: appliedVolumeTrimDb ?? this.appliedVolumeTrimDb,
      loudnessNormalizationEnabled:
          loudnessNormalizationEnabled ?? this.loudnessNormalizationEnabled,
      audioDeviceId: audioDeviceId ?? this.audioDeviceId,
      activeAudioFilter: activeAudioFilter ?? this.activeAudioFilter,
      engineInstanceId: engineInstanceId ?? this.engineInstanceId,
      resolvedByClient: clearResolvedByClient
          ? null
          : (resolvedByClient ?? this.resolvedByClient),
      diagnosticLogs: diagnosticLogs ?? this.diagnosticLogs,
      lastFailure: clearFailure ? null : (lastFailure ?? this.lastFailure),
      isOffline: isOffline ?? this.isOffline,
      equalizer: equalizer ?? this.equalizer,
      videoStreamUrl: clearVideoStream
          ? null
          : (videoStreamUrl ?? this.videoStreamUrl),
      videoHttpHeaders: clearVideoStream
          ? const {}
          : (videoHttpHeaders ?? this.videoHttpHeaders),
    );
  }
}
