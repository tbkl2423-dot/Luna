# CONTRACTS — domain models and the `lib/state/` surface

Status: planning artifact. This file is the interface agreement between `lib/state/` and
`lib/ui/` (and `lib/ui_debug/`). Signature shapes are binding; names are binding. Implementation
files may add private members but must not change the public surface without editing this file.

Dart conventions used below:
- `@immutable` value objects, `const` constructors where possible, `==`/`hashCode` by value.
- Streams are broadcast; state objects never emit on the main isolate’s UI thread from blocking I/O
  (they emit snapshots, computed off-thread where the work is heavy, e.g. palette extraction).
- Every command returns `Future<CommandResult>`; commands never throw into UI.

---

## 1. Command result

```dart
sealed class CommandResult {
  const CommandResult();
  bool get ok => this is CommandSuccess;
}

final class CommandSuccess<T> extends CommandResult {
  final T? value;
  const CommandSuccess([this.value]);
}

final class CommandFailure extends CommandResult {
  final AppFailure failure;
  const CommandFailure(this.failure);
}

sealed class AppFailure {
  const AppFailure();
  String get userMessage;     // short, human, shown in debug UI as-is
}
final class NetworkFailure     extends AppFailure { final Duration? retryAfter; ... }
final class AuthRequired       extends AppFailure { ... }
final class TrackUnavailable   extends AppFailure { final String videoId; ... }
final class NotFound           extends AppFailure { ... }
final class StorageFailure     extends AppFailure { ... }
final class EngineFailure      extends AppFailure { ... }
final class InvalidState       extends AppFailure { final String details; ... }
final class SyncUnavailable    extends AppFailure { ... }
final class Unsupported        extends AppFailure { ... }
```

`CommandFailure` is the *only* way errors reach UI; debug UI prints `failure.runtimeType` and
`userMessage`, which doubles as a test oracle.

---

## 2. Core domain models (re-exported through state, declared in `core/innertube/models/`)

These are plain data. State passes them through; UI renders them. All are immutable.

```dart
@immutable
class ArtistRef { final String? id; final String name; }

@immutable
class AlbumRef { final String? id; final String name; final int? year; }

@immutable
class Thumbnail { final String url; final int width; final int height; }

@immutable
class Track {
  final String videoId;
  final String title;
  final List<ArtistRef> artists;
  final AlbumRef? album;
  final Duration duration;
  final List<Thumbnail> thumbnails;
  final bool explicit;
  final String? videoType;             // e.g. 'MUSIC_VIDEO_TYPE_ATV'
  final int? itagHint;                 // preferred audio format from earlier resolution
}

@immutable
class AudioFormat {
  final int itag;
  final String mime;                   // 'audio/webm; codecs="opus"' etc.
  final String codec;
  final int bitrate;
  final int sampleRate;
  final int channels;
  final String url;                    // resolved at open time; may expire
  final int? contentLength;
  final double? loudnessDb;            // per-format, when the API provides it
}

@immutable
class LoudnessInfo {
  final double? trackLoudnessDb;       // playerConfig.audioConfig.loudnessDb
  final bool perFormatAvailable;
}

@immutable
class PlaybackTrackingInfo {
  final String cpn;
  final String? videostatsPlaybackUrl;
  final String? videostatsWatchtimeUrl;
  final String? videostatsDelayplayUrl;
  final String? atrUrl;
  final String? ptrackingUrl;
}

@immutable
class StreamInfo {
  final String videoId;
  final List<AudioFormat> audioFormats; // already audio-only, sorted by preference
  final LoudnessInfo loudness;
  final StreamOrigin origin;            // stream | cache | download
  final DateTime resolvedAt;
  final DateTime? expiresAt;            // null = unknown
  final PlaybackTrackingInfo? playbackTracking;
  final String? resolvedByClient;       // winning InnerTube client name (e.g. WEB_REMIX, ANDROID)
  final Map<String, String> httpHeaders; // exact headers verified for opening the stream
  final List<String> resolutionLogs;    // per-client/probe diagnostic trail
}

enum StreamOrigin { stream, cache, download }

@immutable
class RadioPage {
  final List<Track> tracks;
  final String? continuation;
  final String? lyricsBrowseId;
}

enum AuthStateKind { anonymous, authenticated }

@immutable
class AuthStatus {
  final AuthStateKind kind;
  final int cookieCount;
  final bool hasSapisid;
  final bool has1pSapisid;
  final bool has3pSapisid;
}

enum LyricsSource { lrclib, innertube, cache, none }

@immutable
class LyricLine {
  final int timestampMs;
  final String text;
  Duration get start;
}

@immutable
class LyricsDocument {
  final String videoId;
  final LyricsSource source;
  final LyricsSource? originProvider;
  final bool synced;
  final bool instrumental;
  final List<LyricLine> lines;
  final String? rawLrc;
  final String? plainLyrics;
  final int? fetchedAtMs;
  bool get isCacheHit;
  bool get hasLyrics;
}

@immutable
class LyricsSnapshot {
  final String? videoId;
  final String? trackTitle;
  final String? artistLabel;
  final LyricsDocument? document;
  final bool loading;
  final int activeLineIndex;
  final Duration offset;
  final String? errorMessage;
}

@immutable
class FeedRow { final String title; final List<FeedItem> items; }

sealed class FeedItem { const FeedItem(); }
final class FeedTrack  extends FeedItem { final Track track; }
final class FeedAlbum  extends FeedItem { final String browseId; final AlbumRef album; }
final class FeedArtist extends FeedItem { final String browseId; final String name; }
final class FeedPlaylist extends FeedItem { final String browseId; final String title; }

@immutable
class HomeFeed { final List<FeedRow> rows; final String? continuation; }

@immutable
class QueueItem { final Track track; final QueueOrigin origin; }
enum QueueOrigin { radio, home, search, link, download, resume, unknown }
```

---

## 3. Playback & queue snapshots

```dart
enum PlaybackPhase { idle, resolving, buffering, playing, paused, stopped, error }

@immutable
class PlaybackSnapshot {
  final PlaybackPhase phase;
  final Track? track;
  final Duration position;
  final Duration duration;
  final Duration bufferedPosition;
  final double volume;                 // 0..1
  final double appliedVolumeTrimDb;    // loudness trim actually applied
  final bool loudnessNormalizationEnabled;
  final String? audioDeviceId;
  final String activeAudioFilter;      // exact mpv `af` string currently applied
  final int engineInstanceId;          // increments on recreate; constant across gapless tracks
  final String? resolvedByClient;      // winning player ClientIdentity for active stream
  final List<String> diagnosticLogs;   // last 25 stream-probe and libmpv log lines
  final AppFailure? lastFailure;       // set when phase == error
  final bool isOffline;                // resolved from cache/download
  final EqualizerSettings equalizer;   // mirrored for convenience
}

@immutable
class ReportingBeaconRecord {
  final DateTime timestamp;
  final String kind;                   // 'playback' | 'watchtime'
  final String sanitizedUrl;
  final bool succeeded;
  final int? statusCode;
  final String? error;
}

@immutable
class ReportingStatus {
  final bool enabled;
  final int emittedCount;
  final int droppedCount;
  final int errorCount;
  final List<ReportingBeaconRecord> recentBeacons;
}

@immutable
class AudioDevice {
  final String id;
  final String description;
  final bool isDefault;
}

@immutable
class HomeSnapshot {
  final bool loading;
  final HomeFeed? feed;
  final AppFailure? error;
}

  // Removed duplicate placeholder LyricsSnapshot; see §2 for LyricsSnapshot.

@immutable
class QueueSnapshot {
  final List<QueueItem> items;         // visible window; engine may hold more
  final int currentIndex;              // -1 when nothing
  final bool autoExtending;            // radio refill in flight
  final Track? seedTrack;              // active radio seed when started via startRadio
  final bool hasMore;                  // true when a radio continuation token is available
  final String? lyricsBrowseId;        // MPLY... browseId captured from watch-next tabs
}
```

---

## 4. Analytics snapshot (read side)

```dart
@immutable
enum AnalyticsTimeframe { last7Days, last30Days, allTime, custom }

enum AnalyticsSource { home, radio, link, search, resume, download, unknown }

enum PlayEventOutcome { open, completed, skipped, error, replaced, interrupted }

@immutable
class AnalyticsSummary {
  final DateTime from;                 // inclusive
  final DateTime to;                   // exclusive
  final AnalyticsTimeframe timeframe;
  final Duration activeListening;
  final int plays;
  final int completedCount;
  final int skips;
  final double completionRate;         // 0.0..1.0
  final int uniqueTracksCount;
  final int uniqueArtistsCount;
  final int currentStreakDays;
  final int offlinePlays;
  final Map<AnalyticsSource, int> playsBySource;
  final List<TopTrack> topTracks;      // ≤ N, computed by core
  final List<TopArtist> topArtists;
  final List<SourceBreakdown> sources; // active_ms per source, for range
  final List<DailyListeningBucket> dailyBuckets;
  final List<ListeningSessionRecord> recentSessions;
}

@immutable
class PeriodBucket {
  final String key;                    // '2026-03' | '2026' | 'all'
  final DateTime from;
  final DateTime to;
  final Duration activeListening;
  final int plays;
  final int skips;
}

@immutable
class SourceBreakdown {
  final AnalyticsSource source;
  final Duration activeListening;
  final int plays;
}

@immutable
class PeriodMonth {
  final int year;
  final int month;                     // 1..12
}

@immutable
class TopTrack { final String videoId; final String title; final String artistLabel;
                 final Duration activeListening; final int plays; }

@immutable
class TopArtist { final String artistName; final Duration activeListening;
                  final int plays; final int uniqueTracks; }

@immutable
class DailyListeningBucket { final String dayKey; final DateTime dayStartUtc;
                             final Duration activeListening; final int sessions; }

@immutable
class ListeningSessionRecord {
  final String id;
  final String videoId;
  final String title;
  final String? artistLabel;
  final int startedAtMs;
  final int? endedAtMs;
  final int activeMs;
  final int trackDurationMs;
  final AnalyticsSource source;
  final bool offline;
  final PlayEventOutcome outcome;
  final String deviceId;
  final String appVersion;
  final int createdAtMs;
  final int updatedAtMs;
}
```

---

## 5. Palette, downloads, links, EQ, sync status

```dart
@immutable
class TrackPalette {
  final int dominantArgb;
  final int vibrantArgb;
  final int mutedArgb;
  final int darkSurfaceArgb;
  final int lightAccentArgb;
  final int onDarkSurfaceArgb;         // guaranteed WCAG AA >= 4.5:1 against darkSurfaceArgb
  final double onDarkContrastRatio;
  final String? sourceUrl;
  final bool fromCache;
  final bool isFallback;
}

enum DownloadStatus { queued, downloading, paused, completed, failed, canceled, deleted }

@immutable
class DownloadItem {
  final String videoId;
  final String deviceId;
  final String title;
  final String artistLabel;
  final int durationMs;
  final DownloadStatus status;
  final String? filePath;
  final int? itag;
  final String? mimeType;
  final String? codec;
  final int? bitrate;
  final int? sampleRate;
  final int? channels;
  final int? totalBytes;
  final int downloadedBytes;
  final String? sha256;
  final double? loudnessDb;
  final String? errorMessage;
  final int createdAtMs;
  final int updatedAtMs;
  final int? completedAtMs;
  final bool deleted;
  double get progress;                 // 0..1
}

enum ParsedLinkKind { track, playlist, channel, browse, unsupported }

@immutable
class ParsedLink {
  final ParsedLinkKind kind;
  final String rawInput;
  final String? normalizedUrl;
  final String? videoId;
  final String? playlistId;
  final String? browseId;
  final Duration? startPosition;
  final String? errorReason;
  bool get isSupported;
}

@immutable
class EqualizerSettings {
  final bool enabled;
  final List<double> bandGainsDb;      // fixed length, freqs documented in equalizer.dart
  final String? presetName;            // null = custom
}

enum SyncPhase { unconfigured, idle, syncing, ok, error, disabled }
enum SettingsSyncAction { unchanged, pushed, pulled, skipped }

@immutable
class SyncRunResult {
  final bool ok;
  final int pushedPlayEvents;
  final int pulledPlayEvents;
  final SettingsSyncAction settingsAction;
  final String? errorMessage;
  final bool skipped;
  final bool authExpired;
  final DateTime completedAtUtc;
}

@immutable
class SyncStatus {
  final SyncPhase phase;               // unconfigured|idle|syncing|ok|error|disabled
  final DateTime? lastSuccess;
  final String? lastError;
  final int pendingPushRows;           // unsynced play_events count
  final SyncRunResult? lastRunResult;
}
```

---

## 6. State objects and their public surface

Root object created once in `main.dart`:

```dart
final class AppState {
  final PlaybackState playback;
  final QueueState queue;
  final HomeState home;
  final LyricsState lyrics;
  final PaletteState palette;
  final AnalyticsState analytics;
  final DownloadsState downloads;
  final LinksState links;
  final SettingsState settings;        // EQ, loudness, cache size
  final SyncState sync;
  Future<void> init();                 // open DB, restore settings, init engine
  Future<void> dispose();
}
```

Each child state extends `ChangeNotifier` (foundation only) and exposes `snapshot` getters plus
commands. The UI pattern is identical everywhere:
`AnimatedBuilder(animation: state, builder: ...)` reading `state.snapshot`.

### 6.1 PlaybackState

```dart
abstract class PlaybackState extends ChangeNotifier {
  PlaybackSnapshot get snapshot;
  StreamInfo? get lastResolvedStream;  // populated by stream resolution (Phase 1+ debug & engine)
  ReportingStatus get reportingStatus; // PlaybackReporter counters and recent sanitized beacons
  List<AudioDevice> get currentAudioDevices;

  Future<CommandResult> resolveStreamPreview(Track track);
  Future<CommandResult> resolveStreamByVideoId(String videoId);
  Future<CommandResult> play(Track track, {required QueueOrigin origin});
  Future<CommandResult> playByVideoId(String videoId);
  Future<CommandResult> pause();
  Future<CommandResult> resume();
  Future<CommandResult> togglePlayPause();
  Future<CommandResult> stop();
  Future<CommandResult> seek(Duration position);
  Future<CommandResult> setVolume(double volume01);
  Future<CommandResult> setLoudnessNormalization(bool enabled);
  Future<CommandResult> setAudioDevice(String? deviceId);
  Future<CommandResult> recreateEngine();
  Stream<List<AudioDevice>> audioDevices();  // async device list
}
```

Guarantees: `play` records the analytics episode start exactly once; `pause`/`resume` never
stack timers; a failed `play` leaves `phase == error` and writes a failed episode.
The playback session owns the engine instance and is not rebuilt by UI — UI listeners are
irrelevant to playback continuity.

### 6.2 QueueState (radio/autoplay + next/previous)

```dart
abstract class QueueState extends ChangeNotifier {
  QueueSnapshot get snapshot;

  Future<CommandResult> startRadio(Track seed);   // RDAMVM<videoId>, params wAEB
  Future<CommandResult> loadMoreRadio();          // fetch next continuation page when available
  Future<CommandResult> next();
  Future<CommandResult> previous();
  Future<CommandResult> jumpTo(int index);
  Future<CommandResult> removeAt(int index);
  Future<void> clear();
  // Fires internally: when remainingItemsAhead < refillThreshold, the state
  // asks core QueueSource for more via the radio continuation; autoExtending
  // mirrors the in-flight request. UI never triggers refills.
}
```

`QueueState.next/previous/jumpTo` are the only user-driven transitions. Natural track end
inside the engine advances the queue and emits a new snapshot; the analytics timer reacts to
`PlaybackState` phase changes, not to engine internals.

### 6.3 HomeState

```dart
abstract class HomeState extends ChangeNotifier {
  HomeSnapshot get snapshot;      // { loading, feed: HomeFeed?, error }
  Future<CommandResult> refresh();
  Future<CommandResult> loadMore();   // continuation
  Future<CommandResult> playFromItem(FeedItem item); // resolves to track / radio
}
```

### 6.4 LyricsState

```dart
abstract class LyricsState extends ChangeNotifier {
  LyricsSnapshot get snapshot;
  CommandResult? get lastResult;
  Future<CommandResult> fetchForCurrentTrack({bool forceRefresh = false});
  Future<CommandResult> loadFor(Track track, {bool forceRefresh = false});
  Future<CommandResult> seekToLine(int index);
  void setOffset(Duration offset);
}
```

### 6.5 PaletteState

```dart
abstract class PaletteState extends ChangeNotifier {
  TrackPalette get palette;
  bool get extracting;
  String? get currentVideoId;
  String? get currentThumbnailUrl;
  CommandResult? get lastResult;
  Future<CommandResult> updateFromTrack(Track track, {bool forceRefresh = false});
  Future<CommandResult> extractForUrl(String url, {bool forceRefresh = false});
  void resetDefault();
}
```

Called by the app shell on track change. UI never calls a color-quantizer.

### 6.6 AnalyticsState

```dart
abstract class AnalyticsState extends ChangeNotifier {
  AnalyticsSummary get current;      // last requested summary
  AnalyticsTimeframe get timeframe;
  bool get loading;
  String? get databasePath;
  int get schemaVersion;
  String? get deviceId;
  int get cachedTrackCount;

  Future<CommandResult> setTimeframe(AnalyticsTimeframe timeframe);
  Future<CommandResult> refresh();
  Future<CommandResult> loadSummary({required DateTime from, required DateTime to});
  Future<CommandResult> loadPeriod(PeriodMonth month);   // month/year/all helpers
  Future<CommandResult> loadAllTime();
  Future<CommandResult> loadYear(int year);
}
```

All aggregations happen in `core/` SQL. The state layer only forwards to core and stores the
result snapshot. UI has no SQL and no date math beyond formatting.

### 6.7 DownloadsState

```dart
abstract class DownloadsState extends ChangeNotifier {
  List<DownloadItem> get items;
  Map<String, DownloadItem> get byVideoId;
  int get completedCount;
  int get activeCount;
  int get totalStorageBytes;
  String? get downloadsDirectory;
  bool isDownloaded(String videoId);
  DownloadStatus? statusFor(String videoId);

  Future<CommandResult> refresh();
  Future<CommandResult> downloadTrack(Track track); // alias: enqueue
  Future<CommandResult> downloadByVideoId(String videoId);
  Future<CommandResult> pause(String videoId);
  Future<CommandResult> resume(String videoId);
  Future<CommandResult> cancel(String videoId);
  Future<CommandResult> retry(String videoId);
  Future<CommandResult> delete(String videoId);     // removes file + row (alias: remove)
  Future<CommandResult> clearAll();
}
```

### 6.8 LinksState

```dart
abstract class LinksState extends ChangeNotifier {
  ParsedLink? get lastParsed;
  ResolvedLinkTarget? get lastResolved;
  List<ParsedLink> get history;
  bool get resolving;
  CommandResult? get lastResult;

  ParsedLink parse(String input);
  Future<CommandResult> resolveAndPlay(String input);
  Future<CommandResult> resolveAndPlayRadio(String input);
  Future<CommandResult> resolveAndQueue(String input);
  Future<CommandResult> resolveAndDownload(String input);
  void clearHistory();
}
```

### 6.9 SettingsState + SyncState

```dart
abstract class SettingsState extends ChangeNotifier {
  AuthStatus get authStatus;           // anonymous vs cookie-authenticated (non-secret)
  String? get googleDisplayName;       // fetched via InnerTube account/account_menu
  String? get googleAccountHandle;
  String? get googleAvatarUrl;
  String? get customDisplayName;       // persisted in SqliteSettingsStore
  String? get customAvatarPath;        // local file path or http(s) URL
  bool get loadingAccountProfile;
  bool get hasCustomProfile;
  String? get effectiveDisplayName;    // customDisplayName ?? googleDisplayName
  String? get effectiveAvatarSource;   // customAvatarPath ?? googleAvatarUrl
  EqualizerSettings get equalizer;
  int get cacheBudgetBytes;
  bool get loudnessNormalizationEnabled;
  bool get watchtimeReportingEnabled;  // default false; also gated by --dart-define=WATCHTIME=on until verified
  bool get reportYouTubeHistory;       // default true; drives PlaybackTracker (videostatsPlayback/Watchtime)
  bool get heatwaveEnabled;            // default true; interactive GPU Resonance shader backdrop
  String get localeCode;               // 'tr' (default) | 'en'
  Future<CommandResult> importCookieHeader(String rawCookieHeader); // WEB_REMIX SAPISID jar
  Future<CommandResult> clearAuth();                                // drops to anonymous & clears googleProfile
  Future<CommandResult> refreshAccountProfile();
  Future<CommandResult> setCustomProfile({String? displayName, String? avatarPath, bool updateDisplayName, bool updateAvatarPath});
  Future<CommandResult> resetCustomProfile();
  Future<CommandResult> setEqualizer(EqualizerSettings eq);   // applies + persists
  Future<CommandResult> setCacheBudget(int bytes);
  Future<CommandResult> setLoudnessNormalization(bool v);
  Future<CommandResult> setWatchtimeReporting(bool enabled);
  Future<CommandResult> setReportYouTubeHistory(bool enabled);
  Future<CommandResult> setResonanceEnabled(bool enabled);
  Future<CommandResult> setLocaleCode(String code);
}

// PlaybackState video stream getters:
// bool get hasVideo;
// String? get videoStreamUrl;
// Map<String, String> get videoHttpHeaders;

abstract class LibraryState extends ChangeNotifier {
  Set<String> get likedVideoIds;
  Set<String> get dislikedVideoIds;
  bool get hydratingLikes;
  String? get lastRatingError;
  List<LibraryPlaylist> get orderedSidebarPlaylists; // VLLM -> user-pinned -> rest (deduplicated)
  List<PinnedSidebarPlaylist> get pinnedSidebarPlaylists;
  String? get loadingPlayPlaylistId;
  int get pinEventCount;
  ({LibraryPlaylist playlist, bool pinned})? get lastPinEvent;
  bool isLiked(String videoId);
  bool isDisliked(String videoId);
  bool isPinnedToSidebar(String browseIdOrPlaylistId);
  bool isUserPinnedToSidebar(String browseIdOrPlaylistId);
  TrackRating ratingFor(String videoId);
  Future<void> restorePinnedSidebarPlaylists();
  Future<bool> togglePinSidebarPlaylist(LibraryPlaylist playlist, {bool emitToastEvent = true});
  Future<CommandResult> playPlaylistDirect(LibraryPlaylist playlist, {bool enqueueOnly = false});
  Future<CommandResult> hydrateLikedTracks({int maxPages = 5});
  void mergeTrackRatings(Iterable<Track> tracks);
  Future<CommandResult> toggleLike(Track track);
  Future<CommandResult> toggleDislike(Track track);
  Future<CommandResult> setTrackRating(Track track, TrackRating rating);
}

abstract class SyncState extends ChangeNotifier {
  SyncStatus get status;
  SyncPhase get phase;
  String? get serverUrl;
  String? get signedInEmail;
  String? get signedInUserId;
  bool get isAuthenticated;
  bool get autoSyncEnabled;
  String? get deviceId;
  int get pendingPlayEventsCount;
  DateTime? get lastSyncAt;
  SyncRunResult? get lastSyncResult;
  List<String> get recentLogs;
  CommandResult? get lastResult;

  Future<void> restore();
  Future<CommandResult> configure({required Uri baseUrl});
  Future<CommandResult> setServerUrl(String rawUrl);
  Future<CommandResult> testConnection();
  Future<CommandResult> signIn(String email, String password);
  Future<CommandResult> signOut();
  Future<CommandResult> setAutoSync(bool enabled);
  Future<CommandResult> syncNow();
  Future<void> refreshPendingCount();
}

### 6.11 SearchState & Queue Reordering (Phase 7.6)

```dart
enum SearchFilter { all, songs, videos, albums, artists, playlists }

abstract class SearchState implements Listenable {
  String get query;
  SearchFilter get activeFilter;
  bool get isLoading;
  AppFailure? get error;
  FeedItem? get topResult;
  List<SearchShelf> get shelves;
  List<String> get recentQueries;
  bool get hasResults;

  Future<CommandResult> search(String query, {SearchFilter? filter});
  Future<CommandResult> setFilter(SearchFilter filter);
  void clear();
  void removeRecentQuery(String query);
}

// QueueState additions:
// Future<CommandResult> reorder(int oldIndex, int newIndex);
// Future<CommandResult> insertAt(int index, QueueItem item);
//
// SettingsState additions (Phase 8.1):
// bool get reducedMotion;                  // default false, persisted in SqliteSettingsStore
// Future<CommandResult> setReducedMotion(bool enabled);
//
// Phase 8.2 additions:
// LibraryState: ArtistPage? activeArtist, openArtist({String? browseId, required String artistName})
// AnalyticsState: ArtistProfileCacheEntry? artistProfileFor(String artistName), hydrateTopArtistProfiles()
// SearchState: suggestions, loadSuggestions(String input), removeSearchHistoryItem(SearchSuggestionItem),
//              showAllForShelf(SearchShelf), loadMore()
```

---

## 7. Lifecycle & platform contracts (out of UI)

| Event | Owner | Required behavior |
|---|---|---|
| App start | `AppState.init` | DB open/migrate, settings restore, engine create (not play). Debug UI gets a ready snapshot. |
| App foreground/background | platform bridge → `PlaybackState` | On Android background: keep engine if policy allows; close analytics segment with `app_background_stop`; on Windows window close → `stop`/flush. |
| OS media button | Windows `smtc_windows` / Android `audio_service` → `PlaybackState` | Must call the exact same `pause`/`next` methods as UI, so analytics behaves identically. |
| Track ended | engine → `QueueState` | Natural end: episode closes `completed`, next item from engine queue; no double episode. |
| Link delivered | OS intent/protocol → `LinksState.handleIncomingUrl` | Never blocks; resolution is async, UI may show prompt state. |
| Device audio change | engine → `PlaybackState` | Recreate or reselect device, preserve volume/EQ, one analytics segment per interruption reason. |
| PocketBase reachable | `SyncService` timer → `SyncState` | Opportunistic push/pull; no UI blocking. |

Note for implementers: exact media-control plugin wiring differs per platform
(`smtc_windows` on Windows, `audio_service` with a foreground mediaPlayback service on Android),
but both must funnel into the same `PlaybackState` commands. This is the only permitted
platform fork inside `lib/state/`; it lives in a small `state/platform/media_controls/` adapter
and nowhere else.

---

## 8. Debug UI contract (`lib/ui_debug/`)

The debug app is a flat, unstyled `MaterialApp` with one screen per capability and a single
`Provider`-free constructor injection of `AppState`. Screens: `Playback`, `HomeFeed`, `Queue`,
`Lyrics`, `Palette`, `Analytics`, `Downloads`, `Links`, `Settings`, `Sync`. Every screen displays
raw snapshots and the last `CommandResult` string. It is the acceptance harness; Phase 7 swaps
the shell to `lib/ui/` without touching `lib/state/`.