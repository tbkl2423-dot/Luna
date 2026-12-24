/// Explore (`FEmusic_explore`), Library (`FEmusic_library_landing`), Sidebar Playlists
/// (`FEmusic_liked_playlists`), Playlist Detail, `playlist/create`, and bidirectional
/// YouTube Music Likes (`VLLM`) sync state.
///
/// Ownership: `lib/state/`. Foundation-only reactivity (`ChangeNotifier`).
library;

import 'dart:async';

import 'package:flutter/foundation.dart';
import 'package:ytmusic_client/core/config/settings_store.dart';
import 'package:ytmusic_client/core/innertube/browse_adapter.dart';
import 'package:ytmusic_client/state/apple_state.dart';
import 'package:ytmusic_client/state/commands.dart';
import 'package:ytmusic_client/state/models/models.dart';

final class LibraryState extends ChangeNotifier {
  LibraryState({
    required this._browseAdapter,
    this._onTrackDisliked,
    this._resolveArtistProfile,
    SettingsStore? settingsStore,
    Future<CommandResult> Function(
      List<Track> tracks, {
      required bool enqueueOnly,
      String? sourceLabel,
    })?
    playOrEnqueueTracks,
  }) {
    _settingsStore = settingsStore;
    _playOrEnqueueTracks = playOrEnqueueTracks;
  }

  static const String _pinnedSidebarKey = 'pinnedSidebarPlaylists';
  static const String _legacyPinOwnerKey = 'pinnedSidebarPlaylistsLegacyOwner';

  String? _sidebarAccountId;

  String get _accountPinsKey => _sidebarAccountId == null
      ? _pinnedSidebarKey
      : '$_pinnedSidebarKey.$_sidebarAccountId';

  final BrowseAdapter _browseAdapter;
  Future<void> Function(Track track)? _onTrackDisliked;
  final Future<ArtistProfileCacheEntry?> Function(String artistName)?
  _resolveArtistProfile;
  late final SettingsStore? _settingsStore;
  late final Future<CommandResult> Function(
    List<Track> tracks, {
    required bool enqueueOnly,
    String? sourceLabel,
  })?
  _playOrEnqueueTracks;
  bool _disposed = false;
  int _accountGeneration = 0;
  HomeFeed? _listeningHistory;

  HomeFeed? get listeningHistory => _listeningHistory;

  Future<void> refreshListeningHistory() async {
    final generation = _accountGeneration;
    try {
      final history = await _browseAdapter.fetchListeningHistory();
      if (_disposed || generation != _accountGeneration) return;
      _listeningHistory = history;
      _notify();
    } catch (_) {
      // History is optional when the account or endpoint is unavailable.
    }
  }

  // Explore feed
  HomeFeed? _exploreFeed;
  bool _exploreLoading = false;
  bool _exploreLoadingMore = false;
  AppFailure? _exploreError;

  // Library landing feed
  HomeFeed? _libraryFeed;
  bool _libraryLoading = false;
  AppFailure? _libraryError;

  // Sidebar / saved playlists + user-pinned sidebar playlists
  List<LibraryPlaylist> _playlists = const [];
  int _playlistRevision = 0;
  final _playlistDescriptions = <String, String>{};
  String? playlistDescription(String id) => _playlistDescriptions[id];
  final _playlistPrivacies = <String, String>{};
  String? playlistPrivacy(String id) => _playlistPrivacies[id];
  final _writingPlaylists = <String>{};
  bool writingPlaylist(String id) => _writingPlaylists.contains(id);
  bool _playlistsLoading = false;
  AppFailure? _playlistsError;
  final List<PinnedSidebarPlaylist> _pinnedSidebarPlaylists = [];
  String? _loadingPlayPlaylistId;
  int _pinEventCount = 0;
  ({LibraryPlaylist playlist, bool pinned})? _lastPinEvent;

  // Active opened playlist detail
  LibraryPlaylist? _activePlaylist;
  List<Track> _activePlaylistTracks = const [];
  bool _activePlaylistLoading = false;
  AppFailure? _activePlaylistError;

  // Bidirectional YouTube Music likes (`VLLM`) + session dislikes
  final Set<String> _likedVideoIds = <String>{};
  final Set<String> _dislikedVideoIds = <String>{};
  List<Track> _likedTracksCache = const [];
  bool _hydratingLikes = false;
  String? _lastRatingError;
  int _dislikeEventCount = 0;
  Track? _lastDislikedTrack;

  // Active opened artist page (`ArtistDetailScreen`)
  ArtistPage? _activeArtist;
  bool _activeArtistLoading = false;
  AppFailure? _activeArtistError;
  String? _activeArtistRequestedName;
  int _artistOpenRequestCount = 0;
  int _artistGeneration = 0;
  String? _lastArtistSearchFallbackQuery;
  final Map<String, ArtistProfileCacheEntry> _artistLookupCache = {};

  bool _creatingPlaylist = false;
  CommandResult? _lastResult;

  void attachDislikeHandler(Future<void> Function(Track track) handler) {
    _onTrackDisliked = handler;
  }

  Set<String> get likedVideoIds => Set<String>.unmodifiable(_likedVideoIds);
  Set<String> get dislikedVideoIds =>
      Set<String>.unmodifiable(_dislikedVideoIds);
  bool get hydratingLikes => _hydratingLikes;
  String? get lastRatingError => _lastRatingError;
  int get dislikeEventCount => _dislikeEventCount;
  Track? get lastDislikedTrack => _lastDislikedTrack;

  bool isLiked(String videoId) => _likedVideoIds.contains(videoId);
  bool isDisliked(String videoId) => _dislikedVideoIds.contains(videoId);

  /// Luna: con la cuenta de Apple, las favoritas y las playlists son las de ella.
  ({
    bool Function(Track t) gusta,
    Future<String?> Function(Track t, bool si, void Function() avisa) favorita,
    Future<String?> Function(Track t, LibraryPlaylist lista) agrega,
  })?
  guardaAjena;

  TrackRating ratingOf(Track t) => switch (guardaAjena) {
    null => ratingFor(t.videoId),
    final g => g.gusta(t) ? TrackRating.liked : TrackRating.none,
  };

  /// A las que se puede agregar una cancion.
  List<LibraryPlaylist> get paraGuardar => guardaAjena == null
      ? _playlists.where((p) => p.canManage).toList()
      : [
          for (final l in _cuentaAjena?.listas ?? const <LibraryPlaylist>[])
            if (!AppleMusica.sonFavoritas(l)) l,
        ];

  TrackRating ratingFor(String videoId) {
    if (_likedVideoIds.contains(videoId)) return TrackRating.liked;
    if (_dislikedVideoIds.contains(videoId)) return TrackRating.disliked;
    return TrackRating.none;
  }

  HomeFeed? get exploreFeed => _exploreFeed;
  bool get exploreLoading => _exploreLoading;
  bool get exploreLoadingMore => _exploreLoadingMore;
  AppFailure? get exploreError => _exploreError;

  HomeFeed? get libraryFeed => _libraryFeed;
  bool get libraryLoading => _libraryLoading;
  AppFailure? get libraryError => _libraryError;

  List<LibraryPlaylist> get playlists => _playlists;
  bool get playlistsLoading => _playlistsLoading;
  AppFailure? get playlistsError => _playlistsError;
  List<PinnedSidebarPlaylist> get pinnedSidebarPlaylists =>
      List<PinnedSidebarPlaylist>.unmodifiable(_pinnedSidebarPlaylists);
  String? get loadingPlayPlaylistId => _loadingPlayPlaylistId;
  int get pinEventCount => _pinEventCount;
  ({LibraryPlaylist playlist, bool pinned})? get lastPinEvent => _lastPinEvent;

  static String _canonicalPlaylistKey(String id) {
    final trimmed = id.trim();
    if (trimmed == 'VLLM' || trimmed == 'LM') return 'LM';
    return trimmed.startsWith('VL') ? trimmed.substring(2) : trimmed;
  }

  bool isPinnedToSidebar(String browseIdOrPlaylistId) {
    final key = _canonicalPlaylistKey(browseIdOrPlaylistId);
    return _pinnedSidebarPlaylists.any(
      (p) => _canonicalPlaylistKey(p.browseId) == key,
    );
  }

  bool isUserPinnedToSidebar(String browseIdOrPlaylistId) =>
      isPinnedToSidebar(browseIdOrPlaylistId);

  /// Sidebar ordering:
  /// 1. Explicitly user-pinned playlists at the top (marked `isPinned: true`).
  /// 2. Remaining unpinned playlists underneath (marked `isPinned: false`),
  ///    deduplicated by canonical `playlistId`.
  List<LibraryPlaylist> get orderedSidebarPlaylists {
    final out = <LibraryPlaylist>[];
    final seen = <String>{};

    // 1. User-pinned playlists at the top
    for (final pinned in _pinnedSidebarPlaylists) {
      final key = _canonicalPlaylistKey(pinned.browseId);
      if (key.isEmpty || !seen.add(key)) continue;
      // Prefer richer live metadata if this playlist is also in `_playlists`.
      LibraryPlaylist? live;
      for (final pl in _playlists) {
        if (_canonicalPlaylistKey(pl.browseId) == key) {
          live = pl;
          break;
        }
      }
      if (live != null) {
        out.add(live.copyWith(isPinned: true));
      } else {
        out.add(pinned.toLibraryPlaylist());
      }
    }

    // 2. Remaining unpinned playlists underneath (including Liked Music when unpinned)
    for (final pl in _playlists) {
      final key = _canonicalPlaylistKey(pl.browseId);
      if (seen.add(key)) {
        out.add(pl.copyWith(isPinned: false));
      }
    }

    return List<LibraryPlaylist>.unmodifiable(out);
  }

  /// Restores user-pinned sidebar playlists from `SqliteSettingsStore` (no schema bump).
  Future<void> restorePinnedSidebarPlaylists({
    String? accountId,
    bool migrateLegacy = false,
  }) async {
    final generation = _accountGeneration;
    _sidebarAccountId = accountId;
    final key = _accountPinsKey;
    final store = _settingsStore;
    if (store == null || _disposed) return;
    try {
      final stored = await store.readAll();
      if (_disposed || generation != _accountGeneration) return;
      final owner = stored[_legacyPinOwnerKey];
      final migrating = migrateLegacy && accountId != null && owner == null;
      final raw = key == _pinnedSidebarKey && owner != null
          ? stored['$_pinnedSidebarKey.anonymous']
          : stored[key] ?? (migrating ? stored[_pinnedSidebarKey] : null);
      _pinnedSidebarPlaylists.clear();
      if (raw is List) {
        final seen = <String>{};
        for (final entry in raw) {
          if (entry is! Map) continue;
          final parsed = PinnedSidebarPlaylist.fromJson(
            Map<String, dynamic>.from(entry),
          );
          final key = _canonicalPlaylistKey(parsed.browseId);
          if (key.isNotEmpty && seen.add(key)) {
            _pinnedSidebarPlaylists.add(parsed);
          }
        }
      }
      _notify();
      if (migrating) {
        await store.writeAll({
          _legacyPinOwnerKey: accountId,
          if (raw is List) key: raw,
        });
      }
    } catch (_) {
      // Best-effort restore; never blocks startup.
    }
  }

  /// Toggles whether [playlist] is pinned to the left sidebar.
  /// Returns `true` if now pinned, `false` if unpinned.
  Future<bool> togglePinSidebarPlaylist(
    LibraryPlaylist playlist, {
    bool emitToastEvent = true,
  }) async {
    final key = _canonicalPlaylistKey(playlist.browseId);
    if (key.isEmpty) return false;

    final existingIdx = _pinnedSidebarPlaylists.indexWhere(
      (p) => _canonicalPlaylistKey(p.browseId) == key,
    );
    final bool nowPinned;
    if (existingIdx >= 0) {
      _pinnedSidebarPlaylists.removeAt(existingIdx);
      nowPinned = false;
    } else {
      String? thumbUrl;
      if (playlist.thumbnails.isNotEmpty) {
        final sorted = List<Thumbnail>.of(playlist.thumbnails)
          ..sort((a, b) => b.width.compareTo(a.width));
        thumbUrl = sorted.first.url;
      }
      _pinnedSidebarPlaylists.add(
        PinnedSidebarPlaylist(
          browseId: playlist.browseId,
          title: playlist.title,
          subtitle: playlist.subtitle,
          thumbnailUrl: thumbUrl,
          pinnedAtMs: DateTime.now().millisecondsSinceEpoch,
        ),
      );
      nowPinned = true;
    }

    if (emitToastEvent) {
      _lastPinEvent = (playlist: playlist, pinned: nowPinned);
      _pinEventCount++;
    }
    _notify();
    await _persistPinnedSidebarPlaylists();
    return nowPinned;
  }

  Future<void> _persistPinnedSidebarPlaylists() async {
    final store = _settingsStore;
    if (store == null) return;
    final key = _accountPinsKey;
    final pins = _pinnedSidebarPlaylists.map((p) => p.toJson()).toList();
    try {
      final existing = await store.readAll();
      final storageKey =
          key == _pinnedSidebarKey && existing[_legacyPinOwnerKey] != null
          ? '$_pinnedSidebarKey.anonymous'
          : key;
      await store.writeAll({storageKey: pins});
    } catch (_) {
      // Non-fatal persistence failure.
    }
  }

  /// Fetches (or reuses cached) tracks for [playlist] and immediately starts playing
  /// from track 1 (or enqueues when [enqueueOnly] is true) without navigating away.
  Future<CommandResult> playPlaylistDirect(
    LibraryPlaylist playlist, {
    bool enqueueOnly = false,
  }) async {
    final handler = _playOrEnqueueTracks;
    if (handler == null || _disposed) {
      return const CommandSuccess<void>();
    }
    final generation = _accountGeneration;
    final key = _canonicalPlaylistKey(playlist.browseId);
    _loadingPlayPlaylistId = key;
    _notify();

    try {
      List<Track> tracks;
      if (_deOtras[playlist.browseId] case final suyas?) {
        tracks = suyas;
      } else if (playlist.isLikedMusic && _likedTracksCache.isNotEmpty) {
        tracks = _likedTracksCache;
      } else if (_activePlaylist != null &&
          _canonicalPlaylistKey(_activePlaylist!.browseId) == key &&
          _activePlaylistTracks.isNotEmpty) {
        tracks = _activePlaylistTracks;
      } else {
        final page = await _pagina(playlist.browseId);
        if (_disposed || generation != _accountGeneration) {
          return const CommandSuccess<void>();
        }
        tracks = page.tracks;
        if (tracks.isNotEmpty) {
          mergeTrackRatings(tracks);
        }
      }

      if (_disposed) return const CommandSuccess<void>();
      if (tracks.isEmpty) {
        const res = CommandFailure(
          NotFound('This playlist has no playable tracks.'),
        );
        _lastResult = res;
        return res;
      }

      final res = await handler(
        tracks,
        enqueueOnly: enqueueOnly,
        sourceLabel: playlist.title,
      );
      if (generation == _accountGeneration) _lastResult = res;
      return res;
    } catch (e) {
      final failure = mapInnerTubeException(e);
      final res = CommandFailure(failure);
      if (generation == _accountGeneration) _lastResult = res;
      return res;
    } finally {
      if (generation == _accountGeneration && _loadingPlayPlaylistId == key) {
        _loadingPlayPlaylistId = null;
      }
      _notify();
    }
  }

  // Luna: la cuenta de musica (Apple, Spotify...) que lee la Biblioteca en lugar de la de YouTube; null = la de YouTube.
  Map<String, List<Track>> _deOtras = const {};

  /// Con Apple puesta: Explorar, los albumes y los artistas salen de su catalogo.
  Future<HomeFeed> Function()? explorarAjeno;
  Future<List<Track>> Function(String id)? albumAjeno;
  Future<ArtistPage?> Function(String? id, String nombre)? artistaAjeno;
  Future<Track?> Function(Track t)? alista;

  Future<RadioPage> _pagina(String id) async =>
      id.startsWith('apple:') && albumAjeno != null
      ? RadioPage(tracks: await albumAjeno!(id))
      : _browseAdapter.fetchPlaylist(id);
  ({String cuenta, String aviso, List<LibraryPlaylist> listas})? _cuentaAjena;
  ({String cuenta, String aviso, List<LibraryPlaylist> listas})?
  get cuentaAjena => _cuentaAjena;

  void ponerCuentaAjena(
    ({String cuenta, String aviso, List<LibraryPlaylist> listas})? cuenta,
    Map<String, List<Track>> canciones,
  ) {
    if (_disposed) return;
    _cuentaAjena = cuenta;
    _deOtras = canciones;
    final abierta = _activePlaylist;
    final suyas = abierta == null ? null : canciones[abierta.browseId];
    if (suyas != null) {
      _activePlaylistTracks = suyas;
      _activePlaylist = cuenta?.listas.firstWhere(
        (l) => l.browseId == abierta!.browseId,
        orElse: () => abierta!,
      );
    }
    _notify();
  }

  LibraryPlaylist? get activePlaylist => _activePlaylist;
  List<Track> get activePlaylistTracks => _activePlaylistTracks;
  bool get activePlaylistLoading => _activePlaylistLoading;
  AppFailure? get activePlaylistError => _activePlaylistError;

  ArtistPage? get activeArtist => _activeArtist;
  bool get activeArtistLoading => _activeArtistLoading;
  AppFailure? get activeArtistError => _activeArtistError;
  String? get activeArtistRequestedName => _activeArtistRequestedName;
  int get artistOpenRequestCount => _artistOpenRequestCount;
  String? get lastArtistSearchFallbackQuery => _lastArtistSearchFallbackQuery;

  ArtistProfileCacheEntry? cachedArtistProfile(String artistName) {
    final key = BrowseAdapter.extractPrimaryArtistName(artistName)
        .toLowerCase();
    return key.isEmpty ? null : _artistLookupCache[key];
  }

  bool get creatingPlaylist => _creatingPlaylist;
  CommandResult? get lastResult => _lastResult;

  /// Hydrates liked video IDs from the signed-in user's YouTube Music `VLLM` playlist.
  ///
  /// Best-effort: never throws or blocks playback/boot.
  Future<CommandResult> hydrateLikedTracks({int maxPages = 5}) async {
    if (_disposed || _hydratingLikes) {
      return CommandSuccess<int>(_likedVideoIds.length);
    }
    _hydratingLikes = true;
    _notify();
    final generation = _accountGeneration;
    try {
      final tracks = await _browseAdapter.fetchLikedMusicTracks(
        maxPages: maxPages,
      );
      if (_disposed || generation != _accountGeneration) {
        return CommandSuccess<int>(tracks.length);
      }

      _likedTracksCache = tracks;
      if (tracks.isNotEmpty) {
        _likedVideoIds
          ..clear()
          ..addAll(tracks.map((t) => t.videoId));
        _dislikedVideoIds.removeAll(_likedVideoIds);
        if (_activePlaylist?.isLikedMusic == true &&
            _activePlaylistTracks.isEmpty) {
          _activePlaylistTracks = tracks;
        }
      }
      _hydratingLikes = false;
      final res = CommandSuccess<int>(_likedVideoIds.length);
      _lastResult = res;
      _notify();
      return res;
    } catch (e) {
      if (_disposed || generation != _accountGeneration) {
        return CommandFailure(mapInnerTubeException(e));
      }
      _hydratingLikes = false;
      final res = CommandFailure(mapInnerTubeException(e));
      _lastResult = res;
      _notify();
      return res;
    }
  }

  /// Merges per-track `likeStatus` hints returned by `/next` or browse endpoints
  /// so older liked tracks beyond the initial `VLLM` hydration pages display accurately.
  void mergeTrackRatings(Iterable<Track> tracks) {
    if (_disposed) return;
    var changed = false;
    for (final track in tracks) {
      final status = track.likeStatus;
      if (status == TrackRating.liked) {
        if (_likedVideoIds.add(track.videoId)) changed = true;
        if (_dislikedVideoIds.remove(track.videoId)) changed = true;
      } else if (status == TrackRating.disliked) {
        if (_dislikedVideoIds.add(track.videoId)) changed = true;
        if (_likedVideoIds.remove(track.videoId)) changed = true;
      }
    }
    if (changed) {
      _notify();
    }
  }

  void _mergeFeedRatings(HomeFeed feed) {
    final tracks = <Track>[];
    for (final row in feed.rows) {
      for (final item in row.items) {
        if (item is FeedTrack) {
          tracks.add(item.track);
        }
      }
    }
    if (tracks.isNotEmpty) {
      mergeTrackRatings(tracks);
    }
  }

  Future<CommandResult> refreshExplore() async {
    if (_disposed) return const CommandSuccess<void>();
    _exploreLoading = true;
    _exploreError = null;
    final generation = _accountGeneration;
    _notify();
    try {
      final feed =
          await (explorarAjeno?.call() ?? _browseAdapter.fetchExplore());
      if (_disposed || generation != _accountGeneration) {
        return const CommandSuccess<void>();
      }
      _exploreFeed = feed;
      _mergeFeedRatings(feed);
      _exploreLoading = false;
      final res = CommandSuccess<HomeFeed>(feed);
      _lastResult = res;
      _notify();
      return res;
    } catch (e) {
      if (_disposed || generation != _accountGeneration) {
        return CommandFailure(mapInnerTubeException(e));
      }
      final failure = mapInnerTubeException(e);
      _exploreLoading = false;
      _exploreError = failure;
      final res = CommandFailure(failure);
      _lastResult = res;
      _notify();
      return res;
    }
  }

  Future<CommandResult> loadMoreExplore() async {
    final token = _exploreFeed?.continuation;
    if (token == null || token.isEmpty || _exploreLoadingMore || _disposed) {
      return const CommandSuccess<void>();
    }
    _exploreLoadingMore = true;
    final generation = _accountGeneration;
    _notify();
    try {
      final page = await _browseAdapter.fetchContinuation(token);
      if (_disposed || generation != _accountGeneration) {
        return const CommandSuccess<void>();
      }
      _mergeFeedRatings(page);
      final merged = HomeFeed(
        rows: List.unmodifiable([...?_exploreFeed?.rows, ...page.rows]),
        continuation: page.continuation,
      );
      _exploreFeed = merged;
      _exploreLoadingMore = false;
      final res = CommandSuccess<HomeFeed>(merged);
      _lastResult = res;
      _notify();
      return res;
    } catch (e) {
      if (_disposed || generation != _accountGeneration) {
        return CommandFailure(mapInnerTubeException(e));
      }
      final failure = mapInnerTubeException(e);
      _exploreLoadingMore = false;
      final res = CommandFailure(failure);
      _lastResult = res;
      _notify();
      return res;
    }
  }

  Future<CommandResult> refreshLibrary({bool hydrateLikes = true}) async {
    if (_disposed) return const CommandSuccess<void>();
    _libraryLoading = true;
    _libraryError = null;
    _notify();
    final generation = _accountGeneration;
    try {
      final results = await Future.wait([
        _browseAdapter.fetchLibraryLanding(),
        refreshPlaylists(),
      ]);
      if (_disposed || generation != _accountGeneration) {
        return const CommandSuccess<void>();
      }
      _libraryFeed = results[0] as HomeFeed;
      _mergeFeedRatings(_libraryFeed!);
      _libraryLoading = false;
      final res = CommandSuccess<HomeFeed>(_libraryFeed!);
      _lastResult = res;
      _notify();
      if (hydrateLikes) unawaited(hydrateLikedTracks());
      return res;
    } catch (e) {
      if (_disposed || generation != _accountGeneration) {
        return CommandFailure(mapInnerTubeException(e));
      }
      final failure = mapInnerTubeException(e);
      _libraryLoading = false;
      _libraryError = failure;
      final res = CommandFailure(failure);
      _lastResult = res;
      _notify();
      return res;
    }
  }

  Future<CommandResult> refreshPlaylists() async {
    if (_disposed) return const CommandSuccess<void>();
    _playlistsLoading = true;
    _playlistsError = null;
    _notify();
    final generation = _accountGeneration;
    try {
      final revision = _playlistRevision;
      final list = await _browseAdapter.fetchLibraryPlaylists();
      if (_disposed || generation != _accountGeneration) {
        return const CommandSuccess<void>();
      }
      if (revision == _playlistRevision) _playlists = list;
      _playlistsLoading = false;
      final res = CommandSuccess<List<LibraryPlaylist>>(list);
      _lastResult = res;
      _notify();
      return res;
    } catch (e) {
      if (_disposed || generation != _accountGeneration) {
        return CommandFailure(mapInnerTubeException(e));
      }
      final failure = mapInnerTubeException(e);
      _playlistsLoading = false;
      _playlistsError = failure;
      final res = CommandFailure(failure);
      _lastResult = res;
      _notify();
      return res;
    }
  }

  void clearUserLibrary() {
    if (_disposed) return;
    _accountGeneration++;
    _subscriptions.clear();
    _subscriptionPending.clear();
    _writingPlaylists.clear();
    _playlistDescriptions.clear();
    _playlistPrivacies.clear();
    _artistGeneration++;
    _listeningHistory = null;
    _exploreFeed = null;
    _exploreLoading = false;
    _exploreLoadingMore = false;
    _exploreError = null;
    _pinnedSidebarPlaylists.clear();
    _lastPinEvent = null;
    _loadingPlayPlaylistId = null;
    _playlists = const [];
    _playlistsLoading = false;
    _libraryLoading = false;
    _hydratingLikes = false;
    _creatingPlaylist = false;
    _activeArtist = null;
    _activeArtistLoading = false;
    _activeArtistError = null;
    _activeArtistRequestedName = null;
    _lastArtistSearchFallbackQuery = null;
    _lastDislikedTrack = null;
    _lastResult = null;
    _libraryFeed = null;
    _playlistsError = null;
    _libraryError = null;
    _likedVideoIds.clear();
    _dislikedVideoIds.clear();
    _likedTracksCache = const [];
    _lastRatingError = null;
    _activePlaylist = null;
    _activePlaylistTracks = const [];
    _activePlaylistLoading = false;
    _activePlaylistError = null;
    _notify();
  }

  Future<CommandResult> openPlaylist(LibraryPlaylist playlist) async {
    if (_disposed) return const CommandSuccess<void>();
    _activePlaylist = playlist;
    if (_deOtras[playlist.browseId] case final suyas?) {
      _activePlaylistTracks = suyas;
      _activePlaylistLoading = false;
      _activePlaylistError = null;
      _notify();
      return CommandSuccess<int>(suyas.length);
    }
    _activePlaylistTracks =
        playlist.isLikedMusic && _likedTracksCache.isNotEmpty
        ? _likedTracksCache
        : const [];
    _activePlaylistLoading = true;
    _activePlaylistError = null;
    _notify();
    final generation = _accountGeneration;
    try {
      final revision = _playlistRevision;
      final page = await _pagina(playlist.browseId);
      if (_disposed ||
          generation != _accountGeneration ||
          _activePlaylist?.playlistId != playlist.playlistId) {
        return const CommandSuccess<void>();
      }
      if (revision == _playlistRevision && page.playlistDescription != null) {
        _playlistDescriptions[playlist.playlistId] = page.playlistDescription!;
      }
      if (revision == _playlistRevision && page.playlistPrivacy != null) {
        _playlistPrivacies[playlist.playlistId] = page.playlistPrivacy!;
      }
      if (page.isEditablePlaylist != null &&
          _activePlaylist?.playlistId == playlist.playlistId) {
        final effectiveEditable =
            !playlist.isAutoGenerated && page.isEditablePlaylist!;
        _activePlaylist = _activePlaylist!.copyWith(
          isEditable: effectiveEditable,
        );
        _playlists = List.unmodifiable([
          for (final p in _playlists)
            p.playlistId == playlist.playlistId
                ? p.copyWith(isEditable: effectiveEditable)
                : p,
        ]);
      }
      _activePlaylistTracks = page.tracks;
      if (playlist.isLikedMusic) {
        _likedTracksCache = page.tracks;
        _likedVideoIds.addAll(page.tracks.map((t) => t.videoId));
        _dislikedVideoIds.removeAll(_likedVideoIds);
      } else {
        mergeTrackRatings(page.tracks);
      }
      _activePlaylistLoading = false;
      final res = CommandSuccess<int>(page.tracks.length);
      _lastResult = res;
      _notify();
      return res;
    } catch (e) {
      if (_disposed ||
          generation != _accountGeneration ||
          _activePlaylist?.playlistId != playlist.playlistId) {
        return CommandFailure(mapInnerTubeException(e));
      }
      final failure = mapInnerTubeException(e);
      _activePlaylistLoading = false;
      _activePlaylistError = failure;
      final res = CommandFailure(failure);
      _lastResult = res;
      _notify();
      return res;
    }
  }

  int _albumOpenRequestCount = 0;
  int get albumOpenRequestCount => _albumOpenRequestCount;
  int get accountGeneration => _accountGeneration;

  Future<CommandResult> openAlbum(AlbumRef album) {
    _albumOpenRequestCount++;
    return openPlaylist(
      LibraryPlaylist(browseId: album.id!, title: album.name),
    );
  }

  Future<bool> deletePlaylist(LibraryPlaylist pl) async {
    final id = pl.playlistId;
    if (_disposed || !pl.canManage || !_writingPlaylists.add(id)) return false;
    final generation = _accountGeneration;
    _notify();
    try {
      if (!await _browseAdapter.deletePlaylist(id) ||
          _disposed ||
          generation != _accountGeneration) {
        return false;
      }
      _playlistRevision++;
      _playlists = List.unmodifiable(
        _playlists.where((p) => p.playlistId != id),
      );
      if (_activePlaylist?.playlistId == id) {
        _activePlaylist = null;
        _activePlaylistTracks = const [];
        _activePlaylistLoading = false;
        _activePlaylistError = null;
      }
      _playlistDescriptions.remove(id);
      _playlistPrivacies.remove(id);
      _pinnedSidebarPlaylists.removeWhere((p) => p.playlistId == id);
      await _persistPinnedSidebarPlaylists();
      return true;
    } catch (_) {
      return false;
    } finally {
      if (!_disposed && generation == _accountGeneration) {
        _writingPlaylists.remove(id);
        _notify();
      }
    }
  }

  Future<bool> updatePlaylist(
    LibraryPlaylist pl,
    String name,
    String? description, {
    String? privacyStatus,
  }) async {
    if (_disposed ||
        !pl.canManage ||
        name.trim().isEmpty ||
        !_writingPlaylists.add(pl.playlistId)) {
      return false;
    }
    _notify();
    final generation = _accountGeneration;
    try {
      if (!await _browseAdapter.updatePlaylist(
            pl.playlistId,
            name,
            description,
            privacyStatus: privacyStatus,
          ) ||
          _disposed ||
          generation != _accountGeneration) {
        return false;
      }
      LibraryPlaylist updated(LibraryPlaylist item) =>
          item.playlistId == pl.playlistId
          ? item.copyWith(
              title: name.trim(),
              subtitle: description?.trim() ?? item.subtitle,
            )
          : item;
      _playlistRevision++;
      if (description != null) {
        _playlistDescriptions[pl.playlistId] = description.trim();
      }
      if (privacyStatus != null) {
        final normalized = switch (privacyStatus.trim().toUpperCase()) {
          'PUBLIC' => 'PUBLIC',
          'UNLISTED' => 'UNLISTED',
          'PRIVATE' => 'PRIVATE',
          _ => null,
        };
        if (normalized != null) {
          _playlistPrivacies[pl.playlistId] = normalized;
        }
      }
      _playlists = List.unmodifiable(_playlists.map(updated));
      if (_activePlaylist != null) _activePlaylist = updated(_activePlaylist!);
      final index = _pinnedSidebarPlaylists.indexWhere(
        (p) => p.playlistId == pl.playlistId,
      );
      if (index >= 0) {
        final pin = _pinnedSidebarPlaylists[index];
        _pinnedSidebarPlaylists[index] = PinnedSidebarPlaylist(
          browseId: pin.browseId,
          title: name.trim(),
          subtitle: description?.trim() ?? pin.subtitle,
          thumbnailUrl: pin.thumbnailUrl,
          pinnedAtMs: pin.pinnedAtMs,
        );
        await _persistPinnedSidebarPlaylists();
      }
      return true;
    } catch (_) {
      return false;
    } finally {
      if (!_disposed && generation == _accountGeneration) {
        _writingPlaylists.remove(pl.playlistId);
        _notify();
      }
    }
  }

  Future<CommandResult> createPlaylist({
    required String title,
    String description = '',
    String privacyStatus = 'PRIVATE',
  }) async {
    if (_disposed) return const CommandSuccess<void>();
    if (_creatingPlaylist || title.trim().isEmpty) {
      return const CommandFailure(InvalidState('Invalid or pending playlist'));
    }
    _creatingPlaylist = true;
    _notify();
    final generation = _accountGeneration;
    try {
      final rawId = await _browseAdapter.createPlaylist(
        title: title,
        description: description,
        privacyStatus: privacyStatus,
      );
      final playlistId = _canonicalPlaylistKey(rawId);
      if (playlistId.isEmpty) {
        throw const FormatException('Missing playlist ID');
      }
      if (_disposed || generation != _accountGeneration) {
        return CommandSuccess<String>(playlistId);
      }
      _creatingPlaylist = false;
      final created = LibraryPlaylist(
        browseId: 'VL$playlistId',
        title: title.trim(),
        subtitle: description.trim(),
        isEditable: true,
      );
      _playlistDescriptions[playlistId] = description.trim();
      _playlistPrivacies[playlistId] = switch (privacyStatus
          .trim()
          .toUpperCase()) {
        'PUBLIC' => 'PUBLIC',
        'UNLISTED' => 'UNLISTED',
        _ => 'PRIVATE',
      };
      // The returned ID is authoritative; library reads may lag behind.
      _playlistRevision++;
      _playlists = List.unmodifiable([
        ..._playlists.where((p) => isPinnedToSidebar(p.browseId)),
        created,
        ..._playlists.where(
          (p) =>
              !isPinnedToSidebar(p.browseId) && p.browseId != created.browseId,
        ),
      ]);
      final res = CommandSuccess<String>(playlistId);
      _lastResult = res;
      _notify();
      return res;
    } on FormatException catch (e) {
      if (_disposed || generation != _accountGeneration) {
        return CommandFailure(InvalidState(e.message));
      }
      _creatingPlaylist = false;
      final res = CommandFailure(InvalidState(e.message));
      _lastResult = res;
      _notify();
      return res;
    } catch (e) {
      if (_disposed || generation != _accountGeneration) {
        return CommandFailure(mapInnerTubeException(e));
      }
      final failure = mapInnerTubeException(e);
      _creatingPlaylist = false;
      final res = CommandFailure(failure);
      _lastResult = res;
      _notify();
      return res;
    }
  }

  /// Toggles liked state for [track] optimistically and syncs with YouTube Music
  /// (`like/like` or `like/removelike`), rolling back cleanly on failure.
  Future<CommandResult> toggleLike(Track track) {
    final next = ratingOf(track) == TrackRating.liked
        ? TrackRating.none
        : TrackRating.liked;
    return setTrackRating(track, next);
  }

  /// Toggles disliked state for [track] optimistically and syncs with YouTube Music
  /// (`like/dislike` or `like/removelike`), rolling back cleanly on failure.
  Future<CommandResult> toggleDislike(Track track) {
    final next = isDisliked(track.videoId)
        ? TrackRating.none
        : TrackRating.disliked;
    return setTrackRating(track, next);
  }

  final _ratingPending = <(int, String)>{};
  int _ratingErrors = 0;
  int get ratingErrors => _ratingErrors;

  Future<CommandResult> setTrackRating(Track track, TrackRating rating) async {
    if (guardaAjena case final g? when rating != TrackRating.disliked) {
      if (_disposed) return const CommandSuccess<void>();
      final generation = _accountGeneration;
      final mal = await g.favorita(track, rating == TrackRating.liked, _notify);
      if (mal == null) return CommandSuccess<TrackRating>(rating);
      final res = CommandFailure(InvalidState(mal));
      if (!_disposed && generation == _accountGeneration) {
        _lastRatingError = mal;
        _ratingErrors++;
        _lastResult = res;
        _notify();
      }
      return res;
    }
    if (track.videoId.startsWith('apple:')) {
      final lista = await alista?.call(track);
      if (lista == null) {
        return const CommandFailure(NotFound('Sona no encontró esa canción.'));
      }
      track = lista;
    }
    final generation = _accountGeneration;
    if (_disposed) return const CommandSuccess<void>();
    final videoId = track.videoId;
    final key = (generation, videoId);
    if (!_ratingPending.add(key)) {
      return CommandFailure(
        mapInnerTubeException(StateError('Rating pending')),
      );
    }
    final alreadyDisliked = isDisliked(videoId);
    _lastRatingError = null;
    try {
      await _browseAdapter.setTrackRating(videoId, rating);
    } catch (e) {
      final failure = mapInnerTubeException(e);
      final res = CommandFailure(failure);
      if (!_disposed && generation == _accountGeneration) {
        _lastRatingError = failure.userMessage;
        _ratingErrors++;
        _lastResult = res;
        _notify();
      }
      return res;
    } finally {
      _ratingPending.remove(key);
    }
    if (_disposed || generation != _accountGeneration) {
      return const CommandSuccess<void>();
    }
    switch (rating) {
      case TrackRating.liked:
        _likedVideoIds.add(videoId);
        _dislikedVideoIds.remove(videoId);
        _likedTracksCache = List<Track>.unmodifiable([
          track,
          ..._likedTracksCache.where((t) => t.videoId != videoId),
        ]);
        if (_activePlaylist?.isLikedMusic == true) {
          _activePlaylistTracks = List<Track>.unmodifiable([
            track,
            ..._activePlaylistTracks.where((t) => t.videoId != videoId),
          ]);
        }
      case TrackRating.disliked:
        final wasDisliked = _dislikedVideoIds.contains(videoId);
        _dislikedVideoIds.add(videoId);
        _likedVideoIds.remove(videoId);
        _likedTracksCache = List<Track>.unmodifiable(
          _likedTracksCache.where((t) => t.videoId != videoId),
        );
        if (_activePlaylist?.isLikedMusic == true) {
          _activePlaylistTracks = List<Track>.unmodifiable(
            _activePlaylistTracks.where((t) => t.videoId != videoId),
          );
        }
        if (!wasDisliked) {
          _dislikeEventCount++;
          _lastDislikedTrack = track;
        }
      case TrackRating.none:
        _likedVideoIds.remove(videoId);
        _dislikedVideoIds.remove(videoId);
        _likedTracksCache = List<Track>.unmodifiable(
          _likedTracksCache.where((t) => t.videoId != videoId),
        );
        if (_activePlaylist?.isLikedMusic == true) {
          _activePlaylistTracks = List<Track>.unmodifiable(
            _activePlaylistTracks.where((t) => t.videoId != videoId),
          );
        }
    }
    if (rating == TrackRating.disliked && !alreadyDisliked) {
      final handler = _onTrackDisliked;
      if (handler != null) {
        await handler(track);
      }
    }

    final res = CommandSuccess<TrackRating>(rating);
    _lastResult = res;
    _notify();
    return res;
  }

  Future<bool> reorderActivePlaylistTrack(int oldIndex, int newIndex) async {
    final pl = _activePlaylist;
    if (_disposed || pl == null || !pl.canManage) return false;
    final current = _activePlaylistTracks;
    if (oldIndex < 0 ||
        oldIndex >= current.length ||
        newIndex < 0 ||
        newIndex >= current.length ||
        oldIndex == newIndex) {
      return false;
    }
    final moved = current[oldIndex];
    final movedSetId = moved.setVideoId?.trim();
    if (movedSetId == null || movedSetId.isEmpty) return false;

    final reordered = List<Track>.of(current);
    reordered.removeAt(oldIndex);
    reordered.insert(newIndex, moved);

    String? predecessorSetId;
    if (newIndex > 0) {
      predecessorSetId = reordered[newIndex - 1].setVideoId?.trim();
      if (predecessorSetId == null || predecessorSetId.isEmpty) {
        return false;
      }
    }

    final gen = _accountGeneration;
    final snapshot = current;
    _activePlaylistTracks = List<Track>.unmodifiable(reordered);
    _notify();
    try {
      final ok = await _browseAdapter.moveTrackInPlaylist(
        playlistId: pl.playlistId,
        setVideoId: movedSetId,
        movedSetVideoIdPredecessor: predecessorSetId,
      );
      if (_disposed || gen != _accountGeneration) return false;
      if (!ok) {
        if (_activePlaylist?.playlistId == pl.playlistId) {
          _activePlaylistTracks = snapshot;
          _notify();
        }
        return false;
      }
      return true;
    } catch (_) {
      if (!_disposed &&
          gen == _accountGeneration &&
          _activePlaylist?.playlistId == pl.playlistId) {
        _activePlaylistTracks = snapshot;
        _notify();
      }
      return false;
    }
  }

  Future<bool> removePlaylistTrack(LibraryPlaylist pl, Track track) async {
    if (pl.isLikedMusic) {
      return await setTrackRating(track, TrackRating.none) is CommandSuccess;
    }
    if (!pl.canManage) return false;
    final gen = _accountGeneration;
    try {
      if (!await _browseAdapter.removeTrackFromPlaylist(pl.playlistId, track) ||
          _disposed ||
          gen != _accountGeneration) {
        return false;
      }
      if (_activePlaylist?.playlistId == pl.playlistId) {
        _activePlaylistTracks = _activePlaylistTracks
            .where((e) => e.setVideoId != track.setVideoId)
            .toList();
        _notify();
      }
      return true;
    } catch (_) {
      return false;
    }
  }

  Future<ArtistPage?> previewArtist(Track track) async {
    final gen = _accountGeneration;
    try {
      final artist = track.artists.firstOrNull;
      final id =
          artist?.id ??
          (await _resolveArtistProfile?.call(
            BrowseAdapter.extractPrimaryArtistName(track.artistLabel),
          ))?.browseId;
      if (id == null || id.isEmpty || gen != _accountGeneration || _disposed) {
        return null;
      }
      return await _browseAdapter.fetchArtistPage(id);
    } catch (_) {
      return null;
    }
  }

  final _subscriptions = <String, bool>{};
  final _subscriptionPending = <String>{};
  String _channel(ArtistPage page) => page.channelId ?? page.browseId;
  bool? subscriptionStatus(ArtistPage page) =>
      _subscriptions[_channel(page)] ??
      page.subscribed ??
      (_channel(page).startsWith('UC') ? false : null);
  bool subscriptionPending(ArtistPage page) =>
      _subscriptionPending.contains(_channel(page));
  Future<bool> followArtist(ArtistPage page, bool enabled) async {
    final gen = _accountGeneration;
    final id = _channel(page);
    if (_disposed || !_subscriptionPending.add(id)) return false;
    notifyListeners();
    try {
      final confirmed = await _browseAdapter.subscribe(page, enabled);
      if (!confirmed || _disposed || gen != _accountGeneration) return false;
      _subscriptions[id] = enabled;
      return true;
    } catch (_) {
      return false;
    } finally {
      if (!_disposed && gen == _accountGeneration) {
        _subscriptionPending.remove(id);
        notifyListeners();
      }
    }
  }

  Future<CommandResult> addTrackToPlaylist({
    required LibraryPlaylist playlist,
    required String videoId,
    Track? track,
  }) async {
    if (_disposed) return const CommandSuccess<void>();
    if (guardaAjena case final g? when track != null) {
      final mal = await g.agrega(track, playlist);
      return mal == null
          ? CommandSuccess<String>(playlist.title)
          : CommandFailure(InvalidState(mal));
    }
    final generation = _accountGeneration;
    try {
      await _browseAdapter.addTrackToPlaylist(
        playlistId: playlist.playlistId,
        videoId: videoId,
      );
      if (_disposed || generation != _accountGeneration) {
        return const CommandSuccess<void>();
      }
      if (_activePlaylist?.playlistId == playlist.playlistId) {
        try {
          final page = await _pagina(playlist.browseId);
          if (_disposed || generation != _accountGeneration) {
            return const CommandSuccess<void>();
          }
          if (_activePlaylist?.playlistId == playlist.playlistId) {
            _activePlaylistTracks = page.tracks;
          }
        } catch (_) {
          /* The accepted write is independent of refreshing the view. */
        }
      }
      final res = CommandSuccess<String>(playlist.title);
      _lastResult = res;
      _notify();
      return res;
    } catch (e) {
      if (_disposed || generation != _accountGeneration) {
        return const CommandSuccess<void>();
      }
      final failure = mapInnerTubeException(e);
      final res = CommandFailure(failure);
      _lastResult = res;
      _notify();
      return res;
    }
  }

  /// Opens a dedicated YouTube Music Artist Page (`UC...` / `MPLA...`).
  ///
  /// If [browseId] is missing, resolves the primary artist name cleanly via search,
  /// caches `{browseId, avatarUrl}`, and loads the full artist page. Signals `AppShell`
  /// via [artistOpenRequestCount] to collapse any open Now Playing curtain and navigate.
  /// Returns `null` when no channel `browseId` could be resolved (setting
  /// [lastArtistSearchFallbackQuery] so the shell can fall back to `SearchScreen`).
  Future<ArtistPage?> openArtist({
    String? browseId,
    required String artistName,
  }) async {
    if (_disposed) return null;
    final primaryName = BrowseAdapter.extractPrimaryArtistName(artistName);
    final cacheKey = primaryName.toLowerCase();
    final gen = ++_artistGeneration;

    _activeArtistRequestedName = primaryName.isNotEmpty
        ? primaryName
        : artistName.trim();
    _activeArtistLoading = true;
    _activeArtistError = null;
    _lastArtistSearchFallbackQuery = null;
    _artistOpenRequestCount++;
    _notify();

    try {
      final ajeno = artistaAjeno;
      if (ajeno != null) {
        final pagina = await ajeno(browseId, primaryName);
        if (_disposed || gen != _artistGeneration) return null;
        if (pagina != null) {
          _activeArtist = pagina;
          _activeArtistLoading = false;
          _lastResult = CommandSuccess<ArtistPage>(pagina);
          _notify();
          return pagina;
        }
        if (browseId != null && browseId.startsWith('apple:')) browseId = null;
      }
      var targetId = browseId?.trim();
      if (targetId == null || targetId.isEmpty) {
        final cached = cacheKey.isEmpty ? null : _artistLookupCache[cacheKey];
        if (cached?.browseId != null && cached!.browseId!.isNotEmpty) {
          targetId = cached.browseId;
        } else if (_resolveArtistProfile != null && primaryName.isNotEmpty) {
          final resolved = await _resolveArtistProfile(primaryName);
          if (_disposed || gen != _artistGeneration) return null;
          if (resolved != null &&
              resolved.browseId != null &&
              resolved.browseId!.isNotEmpty) {
            targetId = resolved.browseId;
            if (cacheKey.isNotEmpty) {
              _artistLookupCache[cacheKey] = resolved;
            }
          }
        }
      }

      if (targetId == null || targetId.isEmpty) {
        if (_disposed || gen != _artistGeneration) return null;
        _activeArtistLoading = false;
        _lastArtistSearchFallbackQuery = primaryName.isNotEmpty
            ? primaryName
            : artistName.trim();
        _notify();
        return null;
      }

      final page = await _browseAdapter.fetchArtistPage(targetId);
      if (_disposed || gen != _artistGeneration) return null;

      _activeArtist = page;
      _activeArtistLoading = false;
      _activeArtistError = null;

      if (page.topSongs.isNotEmpty) {
        mergeTrackRatings(page.topSongs);
      }
      if (cacheKey.isNotEmpty) {
        String? avatarUrl;
        if (page.thumbnails.isNotEmpty) {
          final sorted = List<Thumbnail>.of(page.thumbnails)
            ..sort((a, b) => b.width.compareTo(a.width));
          final raw = sorted.first.url.trim();
          avatarUrl = raw.startsWith('//') ? 'https:$raw' : raw;
        }
        _artistLookupCache[cacheKey] = ArtistProfileCacheEntry(
          artistName: page.name,
          browseId: page.browseId,
          avatarUrl: avatarUrl ?? _artistLookupCache[cacheKey]?.avatarUrl,
        );
      }

      _lastResult = CommandSuccess<ArtistPage>(page);
      _notify();
      return page;
    } catch (e) {
      if (_disposed || gen != _artistGeneration) return null;
      final failure = mapInnerTubeException(e);
      _activeArtistLoading = false;
      _activeArtistError = failure;
      _lastResult = CommandFailure(failure);
      _notify();
      return null;
    }
  }

  void _notify() {
    if (!_disposed) {
      notifyListeners();
    }
  }

  @override
  void dispose() {
    _disposed = true;
    super.dispose();
  }
}
