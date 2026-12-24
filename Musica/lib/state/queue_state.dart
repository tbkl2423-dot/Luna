/// Infinite radio queue state, manual vs. autoplay separation, mood chips,
/// related feed loading, navigation, and automatic refill (`CONTRACTS.md` §6.2).
///
/// Ownership: `lib/state/`. Foundation-only reactivity (`ChangeNotifier`).
library;

import 'dart:async';
import 'dart:math';

import 'package:flutter/foundation.dart';
import 'package:ytmusic_client/core/innertube/browse_adapter.dart';
import 'package:ytmusic_client/core/innertube/radio_adapter.dart';
import 'package:ytmusic_client/state/commands.dart';
import 'package:ytmusic_client/state/models/models.dart';

final class QueueState extends ChangeNotifier {
  QueueState({
    required this._radioAdapter,
    this._browseAdapter,
    this.autoExtendThreshold = 5,
    this._onAutoplayChanged,
    this._isTrackDisliked,
  });

  final RadioAdapter _radioAdapter;
  final BrowseAdapter? _browseAdapter;

  /// Triggers background radio continuation when fewer than this many items remain ahead.
  final int autoExtendThreshold;

  /// Luna: con la cuenta de Apple puesta, lo que sigue sale de ella y no de la radio de YouTube.
  Future<RadioPage> Function(Track semilla)? radioAjena;
  Future<RadioPage> Function()? masAjena;
  Future<HomeFeed> Function(Track de)? relacionadoAjeno;
  static const _relacionado = 'apple:relacionado';

  Future<RadioPage> _radio(Track semilla) async {
    final ajena = radioAjena;
    if (ajena == null) return _radioAdapter.startRadio(semilla.videoId);
    final p = await ajena(semilla);
    return RadioPage(
      tracks: p.tracks,
      continuation: p.continuation,
      relatedBrowseId: _relacionado,
    );
  }

  Future<RadioPage> _masRadio(String donde) {
    if (!donde.startsWith('apple:')) {
      return _radioAdapter.fetchContinuation(donde);
    }
    return masAjena?.call() ?? Future.value(const RadioPage(tracks: []));
  }

  /// Luna: la misma cancion, ya con su audio y su portada, en el lugar que tenia.
  Future<void> cambia(String viejo, Track nuevo) async {
    List<QueueItem> con(List<QueueItem> l) => List.unmodifiable([
      for (final i in l)
        i.track.videoId == viejo ? i.copyWith(track: nuevo) : i,
    ]);
    if (_snapshot.items.every((i) => i.track.videoId != viejo)) return;
    _primaryItems = con(_primaryItems);
    _autoplayItems = con(_autoplayItems);
    _unshuffledPrimary = switch (_unshuffledPrimary) {
      null => null,
      final l => con(l),
    };
    _unshuffledAutoplay = switch (_unshuffledAutoplay) {
      null => null,
      final l => con(l),
    };
    _snapshot = _snapshot.copyWith(items: _effectiveItems());
    await _onQueueMutated?.call();
    notifyListeners();
  }

  /// Luna: se eligio otra cuenta: lo que suena sigue, y lo que venia solo se cambia por lo de esa cuenta.
  Future<void> otraCuenta() async {
    final suena = _snapshot.currentItem?.track;
    if (suena == null || !_snapshot.autoplayEnabled) return;
    await setAutoplayEnabled(false, restoring: true);
    _autoplayItems = const [];
    _unshuffledAutoplay = null;
    _continuation = null;
    _snapshot = _snapshot.copyWith(
      moodChips: const [],
      clearRelatedFeed: true,
      clearRelatedBrowseId: true,
    );
    await setAutoplayEnabled(true, restoring: true);
    await _populateAutoplayFromSeed(suena);
  }

  bool Function(String videoId)? _isTrackDisliked;
  Future<void> Function()? _onQueueEmptyAfterDislike;

  Future<CommandResult> Function(
    QueueItem item, {
    bool explicitSkip,
    Duration? startPosition,
  })?
  _onPlayQueueItem;
  Future<void> Function()? _onQueueMutated;
  Duration Function()? _getCurrentPosition;
  Future<CommandResult> Function()? _onSeekToStart;

  /// User-selected / explicitly queued tracks (always playable even when autoplay is OFF).
  List<QueueItem> _primaryItems = const [];

  /// Similar/radio recommendations appended after `_primaryItems` ONLY when autoplay is ON.
  List<QueueItem> _autoplayItems = const [];

  List<QueueItem>? _unshuffledPrimary;
  List<QueueItem>? _unshuffledAutoplay;

  QueueSnapshot _snapshot = QueueSnapshot.empty;
  String? _continuation;
  CommandResult? _lastResult;

  QueueSnapshot get snapshot => _snapshot;
  QueueRepeatMode get repeatMode => _snapshot.repeatMode;
  bool get shuffleEnabled => _snapshot.shuffleEnabled;
  bool get autoplayEnabled => _snapshot.autoplayEnabled;
  String get phaseLabel =>
      'Phase 2 (Infinite radio auto-extend & gapless queue coordination)';
  CommandResult? get lastResult => _lastResult;

  void attachPlaybackCallbacks({
    required Future<CommandResult> Function(
      QueueItem item, {
      bool explicitSkip,
      Duration? startPosition,
    })
    onPlayQueueItem,
    required Future<void> Function() onQueueMutated,
    Duration Function()? getCurrentPosition,
    Future<CommandResult> Function()? onSeekToStart,
    bool Function(String videoId)? isTrackDisliked,
    Future<void> Function()? onQueueEmptyAfterDislike,
  }) {
    _onPlayQueueItem = onPlayQueueItem;
    _onQueueMutated = onQueueMutated;
    _getCurrentPosition = getCurrentPosition;
    _onSeekToStart = onSeekToStart;
    if (isTrackDisliked != null) _isTrackDisliked = isTrackDisliked;
    if (onQueueEmptyAfterDislike != null) {
      _onQueueEmptyAfterDislike = onQueueEmptyAfterDislike;
    }
  }

  bool _isDisliked(String videoId) => _isTrackDisliked?.call(videoId) ?? false;

  /// Algorithmic dislike handler: removes ALL occurrences of [videoId] from the queue
  /// and auto-skips to the next track if [videoId] is currently playing.
  Future<void> handleTrackDisliked(String videoId) async {
    final wasPlaying = _snapshot.currentItem?.track.videoId == videoId;
    var curIdx = _snapshot.currentIndex;

    final removedBeforeCurPrimary = _primaryItems
        .take(curIdx.clamp(0, _primaryItems.length))
        .where((i) => i.track.videoId == videoId)
        .length;
    final removedBeforeCurAuto = curIdx > _primaryItems.length
        ? _autoplayItems
              .take(
                (curIdx - _primaryItems.length).clamp(0, _autoplayItems.length),
              )
              .where((i) => i.track.videoId == videoId)
              .length
        : 0;

    final nextPrimary = _primaryItems
        .where((i) => i.track.videoId != videoId)
        .toList(growable: false);
    final nextAuto = _autoplayItems
        .where((i) => i.track.videoId != videoId)
        .toList(growable: false);

    final primaryChanged = nextPrimary.length != _primaryItems.length;
    final autoChanged = nextAuto.length != _autoplayItems.length;
    if (!primaryChanged && !autoChanged && !wasPlaying) {
      return;
    }

    _primaryItems = List<QueueItem>.unmodifiable(nextPrimary);
    _autoplayItems = List<QueueItem>.unmodifiable(nextAuto);

    final effective = _effectiveItems();
    if (effective.isEmpty) {
      _snapshot = _snapshot.copyWith(
        items: const [],
        currentIndex: -1,
        primaryCount: 0,
        clearRelatedFeed: wasPlaying,
        clearRelatedBrowseId: wasPlaying,
      );
      await _onQueueMutated?.call();
      notifyListeners();
      if (wasPlaying) {
        await _onQueueEmptyAfterDislike?.call();
      }
      return;
    }

    final adjustedIdx = curIdx - removedBeforeCurPrimary - removedBeforeCurAuto;

    if (wasPlaying) {
      // Advance directly to the next track (which shifted into adjustedIdx) or wrap if repeat-all.
      int nextTarget;
      if (adjustedIdx >= 0 && adjustedIdx < effective.length) {
        nextTarget = adjustedIdx;
      } else if (_snapshot.repeatMode == QueueRepeatMode.all) {
        nextTarget = 0;
      } else {
        _snapshot = _snapshot.copyWith(
          items: effective,
          currentIndex: effective.length - 1,
          primaryCount: _primaryItems.length,
        );
        await _onQueueMutated?.call();
        notifyListeners();
        await _onQueueEmptyAfterDislike?.call();
        return;
      }

      _snapshot = _snapshot.copyWith(
        items: effective,
        currentIndex: nextTarget,
        primaryCount: _primaryItems.length,
        clearRelatedFeed: true,
        clearRelatedBrowseId: true,
      );
      await _onQueueMutated?.call();
      notifyListeners();
      if (_onPlayQueueItem != null) {
        await _onPlayQueueItem!(effective[nextTarget], explicitSkip: true);
      }
      _maybeAutoExtend();
      return;
    }

    _snapshot = _snapshot.copyWith(
      items: effective,
      currentIndex: adjustedIdx.clamp(0, effective.length - 1),
      primaryCount: _primaryItems.length,
    );
    await _onQueueMutated?.call();
    notifyListeners();
  }

  List<QueueItem> _effectiveItems({bool? autoplay}) {
    final enabled = autoplay ?? _snapshot.autoplayEnabled;
    if (!enabled || _autoplayItems.isEmpty) {
      return List<QueueItem>.unmodifiable(_primaryItems);
    }
    return List<QueueItem>.unmodifiable([..._primaryItems, ..._autoplayItems]);
  }

  /// Replaces the queue with an explicit track list (e.g. resolved playlist or link)
  /// and optionally starts playback from index 0 at [startPosition].
  Future<CommandResult> loadTracks(
    List<Track> tracks, {
    QueueOrigin origin = QueueOrigin.link,
    String? continuation,
    bool autoPlay = true,
    Duration? startPosition,
    String? sourceLabel,
  }) async {
    _primaryItems = _tracksToQueueItems(tracks, origin, isAutoplay: false);
    _autoplayItems = const [];
    _continuation = continuation;
    _unshuffledPrimary = null;
    _unshuffledAutoplay = null;

    final effective = _effectiveItems();
    _snapshot = QueueSnapshot(
      items: effective,
      currentIndex: effective.isEmpty ? -1 : 0,
      primaryCount: _primaryItems.length,
      autoplayEnabled: _snapshot.autoplayEnabled,
      autoExtending: false,
      seedTrack: tracks.isNotEmpty ? tracks.first : null,
      hasMore: continuation != null && continuation.isNotEmpty,
      lyricsBrowseId: null,
      relatedBrowseId: null,
      relatedFeed: null,
      relatedLoading: false,
      moodChips: const [],
      activeChipPlaylistId: null,
      loadingChip: false,
      sourceLabel:
          sourceLabel ?? (tracks.isNotEmpty ? tracks.first.title : null),
      repeatMode: _snapshot.repeatMode,
      shuffleEnabled: false,
    );
    await _onQueueMutated?.call();

    CommandResult result = CommandSuccess<int>(effective.length);
    if (autoPlay && effective.isNotEmpty && _onPlayQueueItem != null) {
      final playRes = await _onPlayQueueItem!(
        effective.first,
        explicitSkip: false,
        startPosition: startPosition,
      );
      if (!playRes.ok) {
        result = playRes;
      }
    }
    _lastResult = result;
    notifyListeners();
    _maybeAutoExtend();
    return result;
  }

  static Track _mergeSeedWithRadioTrack(Track seed, Track fromRadio) {
    final seedTitle = seed.title.trim();
    final seedIsStub =
        seedTitle.isEmpty ||
        seedTitle == seed.videoId ||
        seedTitle == 'Video ${seed.videoId}';
    final radioTitle = fromRadio.title.trim();
    final radioIsStub =
        radioTitle.isEmpty ||
        radioTitle == fromRadio.videoId ||
        radioTitle == 'Video ${fromRadio.videoId}';

    final title = !radioIsStub
        ? fromRadio.title
        : (!seedIsStub ? seed.title : fromRadio.title);
    final artists = fromRadio.artists.isNotEmpty
        ? fromRadio.artists
        : seed.artists;
    final album = fromRadio.album ?? seed.album;
    final duration = fromRadio.duration > Duration.zero
        ? fromRadio.duration
        : seed.duration;

    int maxWidth(List<Thumbnail> list) {
      var best = 0;
      for (final t in list) {
        if (t.width > best) best = t.width;
      }
      return best;
    }

    final thumbnails = fromRadio.thumbnails.isEmpty
        ? seed.thumbnails
        : (seed.thumbnails.isEmpty ||
                  maxWidth(fromRadio.thumbnails) >= maxWidth(seed.thumbnails)
              ? fromRadio.thumbnails
              : seed.thumbnails);
    final videoType = fromRadio.videoType ?? seed.videoType;
    final pairedVideoId = fromRadio.pairedVideoId ?? seed.pairedVideoId;
    final isVideo =
        fromRadio.isVideo ||
        seed.isVideo ||
        videoType == 'MUSIC_VIDEO_TYPE_OMV' ||
        videoType == 'MUSIC_VIDEO_TYPE_UGC';

    return Track(
      videoId: seed.videoId,
      setVideoId: fromRadio.setVideoId ?? seed.setVideoId,
      title: title,
      artists: artists,
      album: album,
      duration: duration,
      thumbnails: thumbnails,
      explicit: fromRadio.explicit || seed.explicit,
      videoType: videoType,
      itagHint: fromRadio.itagHint ?? seed.itagHint,
      likeStatus: fromRadio.likeStatus ?? seed.likeStatus,
      pairedVideoId: pairedVideoId,
      isVideo: isVideo,
      subtitle: fromRadio.subtitle ?? seed.subtitle,
    );
  }

  Future<CommandResult> startRadio(
    Track seed, {
    bool autoPlay = true,
    Duration? startPosition,
    QueueOrigin origin = QueueOrigin.radio,
    RadioPage? prefetchedPage,
  }) async {
    _snapshot = _snapshot.copyWith(autoExtending: true, seedTrack: seed);
    notifyListeners();

    try {
      final page = prefetchedPage ?? await _radio(seed);
      final allTracks = page.tracks;

      if (allTracks.isEmpty) {
        _primaryItems = [
          QueueItem(track: seed, origin: origin, isAutoplay: false),
        ];
        _autoplayItems = const [];
      } else if (allTracks.first.videoId == seed.videoId) {
        // Index 0 (the requested seed track) is primary; subsequent radio items are autoplay.
        final mergedPrimary = _mergeSeedWithRadioTrack(seed, allTracks.first);
        _primaryItems = [
          QueueItem(track: mergedPrimary, origin: origin, isAutoplay: false),
        ];
        _autoplayItems = _tracksToQueueItems(
          allTracks
              .skip(1)
              .where((t) => !_isDisliked(t.videoId))
              .toList(growable: false),
          QueueOrigin.radio,
          isAutoplay: true,
        );
      } else {
        // Radio substituted a different track at index 0; keep the exact requested
        // seed track at index 0 and queue the radio items cleanly behind it.
        Track? matchingInPage;
        for (final t in allTracks) {
          if (t.videoId == seed.videoId) {
            matchingInPage = t;
            break;
          }
        }
        final primaryTrack = matchingInPage != null
            ? _mergeSeedWithRadioTrack(seed, matchingInPage)
            : seed;
        _primaryItems = [
          QueueItem(track: primaryTrack, origin: origin, isAutoplay: false),
        ];
        _autoplayItems = _tracksToQueueItems(
          allTracks
              .where(
                (t) => t.videoId != seed.videoId && !_isDisliked(t.videoId),
              )
              .toList(growable: false),
          QueueOrigin.radio,
          isAutoplay: true,
        );
      }

      _continuation = page.continuation;
      _unshuffledPrimary = null;
      _unshuffledAutoplay = null;

      final selectedChip = _findSelectedChip(page.chips);
      final effective = _effectiveItems();
      final activeSeed = effective.isNotEmpty ? effective.first.track : seed;
      _snapshot = QueueSnapshot(
        items: effective,
        currentIndex: effective.isEmpty ? -1 : 0,
        primaryCount: _primaryItems.length,
        autoplayEnabled: _snapshot.autoplayEnabled,
        autoExtending: false,
        seedTrack: activeSeed,
        hasMore: _continuation != null,
        lyricsBrowseId: page.lyricsBrowseId,
        relatedBrowseId: page.relatedBrowseId,
        relatedFeed: null,
        relatedLoading: false,
        moodChips: page.chips,
        activeChipPlaylistId: selectedChip?.playlistId,
        loadingChip: false,
        sourceLabel: activeSeed.title,
        repeatMode: _snapshot.repeatMode,
        shuffleEnabled: false,
      );
      await _onQueueMutated?.call();

      CommandResult result = CommandSuccess<int>(effective.length);
      if (autoPlay && effective.isNotEmpty && _onPlayQueueItem != null) {
        final playRes = await _onPlayQueueItem!(
          effective.first,
          explicitSkip: false,
          startPosition: startPosition,
        );
        if (!playRes.ok) {
          result = playRes;
        }
      }
      _lastResult = result;
      notifyListeners();
      _maybeAutoExtend();
      return result;
    } catch (e) {
      final failure = mapInnerTubeException(e);
      _snapshot = _snapshot.copyWith(autoExtending: false);
      final result = CommandFailure(failure);
      _lastResult = result;
      notifyListeners();
      return result;
    }
  }

  /// Toggles Autoplay (`Autoplay`).
  ///
  /// When disabled, only `_primaryItems` (the active track and user-queued tracks)
  /// remain in the queue and will play. When enabled, radio recommendations are shown
  /// (and fetched from InnerTube `/next` if not already loaded).
  final Future<void> Function(bool)? _onAutoplayChanged;
  Future<CommandResult> setAutoplayEnabled(
    bool enabled, {
    bool restoring = false,
  }) async {
    if (_snapshot.autoplayEnabled == enabled) {
      return CommandSuccess<bool>(enabled);
    }

    var nextIndex = _snapshot.currentIndex;
    if (!enabled) {
      // If currently playing an autoplay item, promote it into primary so playback continues cleanly.
      if (nextIndex >= _primaryItems.length &&
          nextIndex < _snapshot.items.length) {
        final playing = _snapshot.items[nextIndex].copyWith(isAutoplay: false);
        _primaryItems = List<QueueItem>.unmodifiable([
          ..._primaryItems,
          playing,
        ]);
        _autoplayItems = List<QueueItem>.unmodifiable(
          _autoplayItems.where((i) => i.track.videoId != playing.track.videoId),
        );
        nextIndex = _primaryItems.length - 1;
      }

      final effective = _effectiveItems(autoplay: false);
      _snapshot = _snapshot.copyWith(
        items: effective,
        currentIndex: effective.isEmpty
            ? -1
            : nextIndex.clamp(0, effective.length - 1),
        primaryCount: _primaryItems.length,
        autoplayEnabled: false,
      );
      if (!restoring) {
        await _onAutoplayChanged?.call(enabled);
      }
      await _onQueueMutated?.call();
      final res = const CommandSuccess<bool>(false);
      _lastResult = res;
      notifyListeners();
      return res;
    }

    // Enabling autoplay: expose existing autoplay items immediately, or fetch fresh radio.
    final effective = _effectiveItems(autoplay: true);
    _snapshot = _snapshot.copyWith(
      items: effective,
      currentIndex: effective.isEmpty
          ? -1
          : nextIndex.clamp(0, effective.length - 1),
      primaryCount: _primaryItems.length,
      autoplayEnabled: true,
    );
    if (!restoring) {
      await _onAutoplayChanged?.call(enabled);
    }
    await _onQueueMutated?.call();
    notifyListeners();

    if (restoring) return const CommandSuccess<bool>(true);
    if (_autoplayItems.isEmpty) {
      final seed =
          _snapshot.currentItem?.track ??
          _snapshot.seedTrack ??
          (_primaryItems.isNotEmpty ? _primaryItems.last.track : null);
      if (seed != null) {
        await _populateAutoplayFromSeed(seed);
      }
    } else {
      _maybeAutoExtend();
    }

    const res = CommandSuccess<bool>(true);
    _lastResult = res;
    notifyListeners();
    return res;
  }

  Future<CommandResult> toggleAutoplay() =>
      setAutoplayEnabled(!_snapshot.autoplayEnabled);

  /// Applies a YouTube Music Up-Next radio mood chip (e.g., `All`, `Deep cuts`,
  /// `Popular`, `Familiar songs`, `Discover`), replacing only autoplay items.
  Future<CommandResult> selectMoodChip(RadioMoodChip chip) async {
    if (_snapshot.loadingChip) {
      return const CommandFailure(
        InvalidState('A mood chip request is already in flight.'),
      );
    }

    final updatedChips = List<RadioMoodChip>.unmodifiable(
      _snapshot.moodChips.map(
        (c) => c.copyWith(
          isSelected:
              c.playlistId == chip.playlistId && c.params == chip.params,
        ),
      ),
    );
    _snapshot = _snapshot.copyWith(
      moodChips: updatedChips,
      activeChipPlaylistId: chip.playlistId,
      loadingChip: true,
    );
    notifyListeners();

    try {
      final currentId = _snapshot.currentItem?.track.videoId;
      final page = await _radioAdapter.fetchMoodChip(
        chip,
        currentVideoId: currentId,
      );

      final primaryIds = _primaryItems.map((i) => i.track.videoId).toSet();
      if (currentId != null) {
        primaryIds.add(currentId);
      }

      final filtered = page.tracks
          .where(
            (t) => !primaryIds.contains(t.videoId) && !_isDisliked(t.videoId),
          )
          .toList(growable: false);
      _autoplayItems = _tracksToQueueItems(
        filtered,
        QueueOrigin.radio,
        isAutoplay: true,
      );
      _continuation = page.continuation;

      // If currently playing an autoplay item, keep it safe in primary.
      var curIdx = _snapshot.currentIndex;
      if (curIdx >= _primaryItems.length && curIdx < _snapshot.items.length) {
        final playing = _snapshot.items[curIdx].copyWith(isAutoplay: false);
        _primaryItems = List<QueueItem>.unmodifiable([
          ..._primaryItems,
          playing,
        ]);
        curIdx = _primaryItems.length - 1;
      }

      final effective = _effectiveItems();
      _snapshot = _snapshot.copyWith(
        items: effective,
        currentIndex: effective.isEmpty
            ? -1
            : curIdx.clamp(0, effective.length - 1),
        primaryCount: _primaryItems.length,
        hasMore: _continuation != null,
        loadingChip: false,
        moodChips: page.chips.isNotEmpty ? page.chips : updatedChips,
        relatedBrowseId: page.relatedBrowseId ?? _snapshot.relatedBrowseId,
      );
      await _onQueueMutated?.call();
      final res = CommandSuccess<int>(_autoplayItems.length);
      _lastResult = res;
      notifyListeners();
      return res;
    } catch (e) {
      final failure = mapInnerTubeException(e);
      _snapshot = _snapshot.copyWith(loadingChip: false);
      final res = CommandFailure(failure);
      _lastResult = res;
      notifyListeners();
      return res;
    }
  }

  /// Loads the YouTube Music `RELATED` (Related) shelves for the currently playing track.
  Future<CommandResult> loadRelated({bool forceRefresh = false}) async {
    if (_snapshot.relatedLoading) {
      return const CommandSuccess<void>();
    }
    if (!forceRefresh && _snapshot.relatedFeed != null) {
      return CommandSuccess<HomeFeed>(_snapshot.relatedFeed);
    }

    final browse = _browseAdapter;
    if (browse == null) {
      return const CommandFailure(
        InvalidState('Browse adapter unavailable for related feed.'),
      );
    }

    _snapshot = _snapshot.copyWith(relatedLoading: true);
    notifyListeners();

    try {
      var browseId = _snapshot.relatedBrowseId;
      if (browseId == null || browseId.isEmpty) {
        final currentTrack =
            _snapshot.currentItem?.track ?? _snapshot.seedTrack;
        if (currentTrack != null) {
          final page = await _radio(currentTrack);
          browseId = page.relatedBrowseId;
          if (_snapshot.moodChips.isEmpty && page.chips.isNotEmpty) {
            final selected = _findSelectedChip(page.chips);
            _snapshot = _snapshot.copyWith(
              moodChips: page.chips,
              activeChipPlaylistId: selected?.playlistId,
              relatedBrowseId: browseId,
            );
          } else if (browseId != null) {
            _snapshot = _snapshot.copyWith(relatedBrowseId: browseId);
          }
        }
      }

      if (browseId == null || browseId.isEmpty) {
        _snapshot = _snapshot.copyWith(
          relatedLoading: false,
          relatedFeed: const HomeFeed(rows: []),
        );
        notifyListeners();
        return const CommandSuccess<HomeFeed>(HomeFeed(rows: []));
      }

      final suena = _snapshot.currentItem?.track;
      final rawFeed = browseId != _relacionado
          ? await browse.fetchRelated(browseId)
          : suena == null || relacionadoAjeno == null
          ? const HomeFeed(rows: [])
          : await relacionadoAjeno!(suena);
      final filteredRows = <FeedRow>[];
      for (final row in rawFeed.rows) {
        final kept = row.items
            .where(
              (item) => item is! FeedTrack || !_isDisliked(item.track.videoId),
            )
            .toList(growable: false);
        if (kept.isNotEmpty) {
          filteredRows.add(FeedRow(title: row.title, items: kept));
        }
      }
      final feed = HomeFeed(
        rows: List<FeedRow>.unmodifiable(filteredRows),
        continuation: rawFeed.continuation,
      );
      _snapshot = _snapshot.copyWith(
        relatedLoading: false,
        relatedBrowseId: browseId,
        relatedFeed: feed,
      );
      final res = CommandSuccess<HomeFeed>(feed);
      _lastResult = res;
      notifyListeners();
      return res;
    } catch (e) {
      final failure = mapInnerTubeException(e);
      _snapshot = _snapshot.copyWith(relatedLoading: false);
      final res = CommandFailure(failure);
      _lastResult = res;
      notifyListeners();
      return res;
    }
  }

  /// Fetches mood chips, related browse ID, and autoplay tracks for the active track
  /// if they haven't been loaded yet (e.g., when playback started via `loadTracks`).
  Future<void> ensureRadioContextLoaded() async {
    if (_snapshot.autoExtending || _snapshot.loadingChip) return;
    if (!_snapshot.autoplayEnabled) return;
    if (_snapshot.moodChips.isNotEmpty && _autoplayItems.isNotEmpty) return;
    final seed =
        _snapshot.currentItem?.track ??
        _snapshot.seedTrack ??
        (_primaryItems.isNotEmpty ? _primaryItems.last.track : null);
    if (seed == null) return;
    await _populateAutoplayFromSeed(seed);
  }

  Future<void> _populateAutoplayFromSeed(Track seed) async {
    _snapshot = _snapshot.copyWith(autoExtending: true);
    notifyListeners();
    try {
      final page = await _radio(seed);
      final primaryIds = _primaryItems.map((i) => i.track.videoId).toSet();
      final filtered = page.tracks
          .where(
            (t) => !primaryIds.contains(t.videoId) && !_isDisliked(t.videoId),
          )
          .toList(growable: false);
      _autoplayItems = _tracksToQueueItems(
        filtered,
        QueueOrigin.radio,
        isAutoplay: true,
      );
      _continuation = page.continuation;
      final selectedChip = _findSelectedChip(page.chips);
      final effective = _effectiveItems();
      _snapshot = _snapshot.copyWith(
        items: effective,
        primaryCount: _primaryItems.length,
        autoExtending: false,
        hasMore: _continuation != null,
        moodChips: page.chips.isNotEmpty ? page.chips : _snapshot.moodChips,
        activeChipPlaylistId:
            selectedChip?.playlistId ?? _snapshot.activeChipPlaylistId,
        relatedBrowseId: page.relatedBrowseId ?? _snapshot.relatedBrowseId,
        lyricsBrowseId: page.lyricsBrowseId ?? _snapshot.lyricsBrowseId,
      );
      await _onQueueMutated?.call();
      notifyListeners();
    } catch (_) {
      _snapshot = _snapshot.copyWith(autoExtending: false);
      notifyListeners();
    }
  }

  Future<CommandResult> loadMoreRadio() async {
    if (!_snapshot.autoplayEnabled) {
      const result = CommandFailure(
        InvalidState('Autoplay is disabled; not extending radio.'),
      );
      _lastResult = result;
      notifyListeners();
      return result;
    }
    final token = _continuation;
    if (token == null || token.isEmpty) {
      const result = CommandFailure(
        InvalidState('No radio continuation token available.'),
      );
      _lastResult = result;
      notifyListeners();
      return result;
    }
    if (_snapshot.autoExtending) {
      const result = CommandFailure(
        InvalidState('Radio continuation request already in flight.'),
      );
      _lastResult = result;
      notifyListeners();
      return result;
    }

    _snapshot = _snapshot.copyWith(autoExtending: true);
    notifyListeners();

    try {
      final page = await _masRadio(token);
      final nextItems = _tracksToQueueItems(
        page.tracks
            .where((t) => !_isDisliked(t.videoId))
            .toList(growable: false),
        QueueOrigin.radio,
        isAutoplay: true,
      );
      _autoplayItems = List<QueueItem>.unmodifiable([
        ..._autoplayItems,
        ...nextItems,
      ]);
      _continuation = page.continuation;
      final effective = _effectiveItems();
      _snapshot = _snapshot.copyWith(
        items: effective,
        primaryCount: _primaryItems.length,
        autoExtending: false,
        hasMore: _continuation != null,
      );
      final result = CommandSuccess<int>(nextItems.length);
      _lastResult = result;
      notifyListeners();
      return result;
    } catch (e) {
      final failure = mapInnerTubeException(e);
      _snapshot = _snapshot.copyWith(autoExtending: false);
      final result = CommandFailure(failure);
      _lastResult = result;
      notifyListeners();
      return result;
    }
  }

  Future<CommandResult> next() async {
    if (_snapshot.items.isEmpty) {
      const result = CommandFailure(InvalidState('Queue is empty.'));
      _lastResult = result;
      notifyListeners();
      return result;
    }
    final target = _snapshot.currentIndex + 1;
    if (target >= _snapshot.items.length) {
      if (_snapshot.repeatMode == QueueRepeatMode.all) {
        return jumpTo(0, explicitSkip: true);
      }
      const result = CommandFailure(InvalidState('Already at end of queue.'));
      _lastResult = result;
      notifyListeners();
      return result;
    }
    return jumpTo(target, explicitSkip: true);
  }

  Future<CommandResult> previous() async {
    final currentPos = _getCurrentPosition?.call() ?? Duration.zero;
    if (_snapshot.items.isEmpty) {
      if (_onSeekToStart != null) {
        final seekRes = await _onSeekToStart!();
        _lastResult = seekRes;
        notifyListeners();
        return seekRes;
      }
      const result = CommandFailure(InvalidState('Queue is empty.'));
      _lastResult = result;
      notifyListeners();
      return result;
    }

    // Standard media player rule: if > 3s into the track (or at start of queue
    // without repeat-all), rewind the current track back to 0:00.
    if (currentPos > const Duration(seconds: 3) && _onSeekToStart != null) {
      final seekRes = await _onSeekToStart!();
      _lastResult = seekRes;
      notifyListeners();
      return seekRes;
    }

    final target = _snapshot.currentIndex - 1;
    if (target < 0) {
      if (_snapshot.repeatMode == QueueRepeatMode.all &&
          _snapshot.items.length > 1) {
        return jumpTo(_snapshot.items.length - 1, explicitSkip: true);
      }
      if (_onSeekToStart != null) {
        final seekRes = await _onSeekToStart!();
        _lastResult = seekRes;
        notifyListeners();
        return seekRes;
      }
      const result = CommandFailure(InvalidState('Already at start of queue.'));
      _lastResult = result;
      notifyListeners();
      return result;
    }
    return jumpTo(target, explicitSkip: true);
  }

  /// Returns the currently active queue track, if any.
  Track? peekCurrentTrack() => _snapshot.currentItem?.track;

  /// Returns the next track eligible for gapless preload (null when `QueueRepeatMode.one` is active).
  Track? peekNextTrackForPreload() {
    if (_snapshot.repeatMode == QueueRepeatMode.one) {
      return null;
    }
    if (_snapshot.nextItem != null) {
      final sigue = _snapshot.nextItem!.track;
      return sigue.videoId.startsWith('apple:') ? null : sigue;
    }
    if (_snapshot.repeatMode == QueueRepeatMode.all &&
        _snapshot.items.isNotEmpty) {
      return _snapshot.items.first.track;
    }
    return null;
  }

  /// Returns up to [maxCount] distinct upcoming tracks after `currentIndex` for
  /// eager prefetching (index 0) and background stream-URL warming (index 1+).
  List<Track> peekUpcomingTracksForWarm({int maxCount = 2}) {
    if (maxCount <= 0 ||
        _snapshot.repeatMode == QueueRepeatMode.one ||
        _snapshot.items.isEmpty ||
        _snapshot.currentIndex < 0) {
      return const [];
    }
    final items = _snapshot.items;
    final currentId = _snapshot.currentItem?.track.videoId;
    final seen = <String>{?currentId};
    final result = <Track>[];

    var idx = _snapshot.currentIndex + 1;
    var steps = 0;
    while (result.length < maxCount && steps < items.length) {
      if (idx >= items.length) {
        if (_snapshot.repeatMode == QueueRepeatMode.all) {
          idx = 0;
        } else {
          break;
        }
      }
      final track = items[idx].track;
      if (!track.videoId.startsWith('apple:') && seen.add(track.videoId)) {
        result.add(track);
      }
      idx++;
      steps++;
    }
    return List<Track>.unmodifiable(result);
  }

  /// Handles natural track end respecting `QueueRepeatMode` (`one` / `all` / `off`).
  Future<void> handleNaturalTrackComplete() async {
    if (_snapshot.repeatMode == QueueRepeatMode.one) {
      final current = _snapshot.currentItem;
      if (current != null && _onPlayQueueItem != null) {
        await _onPlayQueueItem!(current, explicitSkip: false);
      } else if (_onSeekToStart != null) {
        await _onSeekToStart!();
      }
      return;
    }
    if (_snapshot.nextItem != null) {
      await next();
      return;
    }
    if (_snapshot.repeatMode == QueueRepeatMode.all &&
        _snapshot.items.isNotEmpty) {
      await jumpTo(0, explicitSkip: false);
    }
  }

  Future<CommandResult> cycleRepeatMode() async {
    final nextMode = switch (_snapshot.repeatMode) {
      QueueRepeatMode.off => QueueRepeatMode.all,
      QueueRepeatMode.all => QueueRepeatMode.one,
      QueueRepeatMode.one => QueueRepeatMode.off,
    };
    _snapshot = _snapshot.copyWith(repeatMode: nextMode);
    await _onQueueMutated?.call();
    final res = CommandSuccess<QueueRepeatMode>(nextMode);
    _lastResult = res;
    notifyListeners();
    return res;
  }

  Future<CommandResult> toggleShuffle() async {
    final enable = !_snapshot.shuffleEnabled;
    if (_snapshot.items.length <= 2) {
      _snapshot = _snapshot.copyWith(shuffleEnabled: enable);
      final res = CommandSuccess<bool>(enable);
      _lastResult = res;
      notifyListeners();
      return res;
    }

    if (enable) {
      _unshuffledPrimary = List<QueueItem>.of(_primaryItems);
      _unshuffledAutoplay = List<QueueItem>.of(_autoplayItems);
      final cur = _snapshot.currentIndex.clamp(0, _snapshot.items.length - 1);

      if (cur < _primaryItems.length) {
        final primaryPrefix = _primaryItems.sublist(0, cur + 1);
        final primaryRest = _primaryItems.sublist(cur + 1)..shuffle(Random());
        _primaryItems = List<QueueItem>.unmodifiable([
          ...primaryPrefix,
          ...primaryRest,
        ]);
        if (_autoplayItems.length > 1) {
          final autoShuffled = List<QueueItem>.of(_autoplayItems)
            ..shuffle(Random());
          _autoplayItems = List<QueueItem>.unmodifiable(autoShuffled);
        }
      } else {
        final autoCur = cur - _primaryItems.length;
        final autoPrefix = _autoplayItems.sublist(0, autoCur + 1);
        final autoRest = _autoplayItems.sublist(autoCur + 1)..shuffle(Random());
        _autoplayItems = List<QueueItem>.unmodifiable([
          ...autoPrefix,
          ...autoRest,
        ]);
      }

      final effective = _effectiveItems();
      _snapshot = _snapshot.copyWith(
        items: effective,
        primaryCount: _primaryItems.length,
        shuffleEnabled: true,
      );
    } else {
      final currentItem = _snapshot.currentItem;
      _primaryItems = List<QueueItem>.unmodifiable(
        _unshuffledPrimary ?? _primaryItems,
      );
      _autoplayItems = List<QueueItem>.unmodifiable(
        _unshuffledAutoplay ?? _autoplayItems,
      );
      _unshuffledPrimary = null;
      _unshuffledAutoplay = null;
      final effective = _effectiveItems();
      var newIdx = _snapshot.currentIndex;
      if (currentItem != null) {
        final found = effective.indexWhere(
          (i) => i.track.videoId == currentItem.track.videoId,
        );
        if (found >= 0) {
          newIdx = found;
        }
      }
      _snapshot = _snapshot.copyWith(
        items: effective,
        currentIndex: effective.isEmpty
            ? -1
            : newIdx.clamp(0, effective.length - 1),
        primaryCount: _primaryItems.length,
        shuffleEnabled: false,
      );
    }

    await _onQueueMutated?.call();
    final res = CommandSuccess<bool>(enable);
    _lastResult = res;
    notifyListeners();
    return res;
  }

  Future<CommandResult> removeByVideoId(String videoId) async {
    // Prefer removing an upcoming occurrence after currentIndex; fall back to any match.
    var idx = -1;
    for (var i = _snapshot.currentIndex + 1; i < _snapshot.items.length; i++) {
      if (_snapshot.items[i].track.videoId == videoId) {
        idx = i;
        break;
      }
    }
    if (idx < 0) {
      idx = _snapshot.items.indexWhere((i) => i.track.videoId == videoId);
    }
    if (idx < 0) {
      return const CommandFailure(InvalidState('Track not found in queue.'));
    }
    return removeAt(idx);
  }

  Future<CommandResult> jumpTo(int index, {bool explicitSkip = true}) async {
    if (index < 0 || index >= _snapshot.items.length) {
      final result = CommandFailure(
        InvalidState('Queue index $index out of range.'),
      );
      _lastResult = result;
      notifyListeners();
      return result;
    }
    final changedTrack =
        _snapshot.currentItem?.track.videoId !=
        _snapshot.items[index].track.videoId;
    _snapshot = _snapshot.copyWith(
      currentIndex: index,
      clearRelatedFeed: changedTrack,
      clearRelatedBrowseId: changedTrack,
    );
    final selected = _snapshot.items[index];
    notifyListeners();
    _maybeAutoExtend();

    if (_onPlayQueueItem != null) {
      final playRes = await _onPlayQueueItem!(
        selected,
        explicitSkip: explicitSkip,
      );
      _lastResult = playRes;
      notifyListeners();
      return playRes;
    }

    final result = CommandSuccess<QueueItem>(selected);
    _lastResult = result;
    notifyListeners();
    return result;
  }

  /// Advances `currentIndex` on a native engine gapless track transition without
  /// re-opening the track in `AudioEngine`.
  QueueItem? advanceIndexForGapless() {
    var target = _snapshot.currentIndex + 1;
    if (target >= _snapshot.items.length) {
      if (_snapshot.repeatMode == QueueRepeatMode.all &&
          _snapshot.items.isNotEmpty) {
        target = 0;
      } else {
        return null;
      }
    }
    if (target < 0 || target >= _snapshot.items.length) {
      return null;
    }
    _snapshot = _snapshot.copyWith(
      currentIndex: target,
      clearRelatedFeed: true,
      clearRelatedBrowseId: true,
    );
    final item = _snapshot.items[target];
    _lastResult = CommandSuccess<QueueItem>(item);
    notifyListeners();
    _maybeAutoExtend();
    return item;
  }

  Future<CommandResult> removeAt(int index) async {
    if (index < 0 || index >= _snapshot.items.length) {
      final result = CommandFailure(
        InvalidState('Queue index $index out of range.'),
      );
      _lastResult = result;
      notifyListeners();
      return result;
    }

    if (index < _primaryItems.length) {
      final updatedPrimary = List<QueueItem>.of(_primaryItems)..removeAt(index);
      _primaryItems = List<QueueItem>.unmodifiable(updatedPrimary);
    } else {
      final autoIdx = index - _primaryItems.length;
      if (autoIdx >= 0 && autoIdx < _autoplayItems.length) {
        final updatedAuto = List<QueueItem>.of(_autoplayItems)
          ..removeAt(autoIdx);
        _autoplayItems = List<QueueItem>.unmodifiable(updatedAuto);
      }
    }

    final effective = _effectiveItems();
    var nextIndex = _snapshot.currentIndex;
    if (effective.isEmpty) {
      nextIndex = -1;
    } else if (index < nextIndex) {
      nextIndex = nextIndex - 1;
    } else if (nextIndex >= effective.length) {
      nextIndex = effective.length - 1;
    }

    _snapshot = _snapshot.copyWith(
      items: effective,
      currentIndex: nextIndex,
      primaryCount: _primaryItems.length,
    );
    await _onQueueMutated?.call();
    const result = CommandSuccess<void>();
    _lastResult = result;
    notifyListeners();
    return result;
  }

  /// Inserts [item] at [index] (used by RemoveGesture undo), preserving `currentIndex`.
  Future<CommandResult> insertAt(int index, QueueItem item) async {
    final total = _snapshot.items.length;
    final clamped = index.clamp(0, total);
    if (clamped <= _primaryItems.length) {
      final updatedPrimary = List<QueueItem>.of(_primaryItems)
        ..insert(clamped, item.copyWith(isAutoplay: false));
      _primaryItems = List<QueueItem>.unmodifiable(updatedPrimary);
    } else {
      final autoIdx = (clamped - _primaryItems.length).clamp(
        0,
        _autoplayItems.length,
      );
      final updatedAuto = List<QueueItem>.of(_autoplayItems)
        ..insert(autoIdx, item.copyWith(isAutoplay: true));
      _autoplayItems = List<QueueItem>.unmodifiable(updatedAuto);
    }

    final effective = _effectiveItems();
    var nextIndex = _snapshot.currentIndex;
    if (nextIndex < 0 && effective.isNotEmpty) {
      nextIndex = 0;
    } else if (clamped <= nextIndex) {
      nextIndex = (nextIndex + 1).clamp(0, effective.length - 1);
    }

    _snapshot = _snapshot.copyWith(
      items: effective,
      currentIndex: nextIndex,
      primaryCount: _primaryItems.length,
    );
    await _onQueueMutated?.call();
    const result = CommandSuccess<void>();
    _lastResult = result;
    notifyListeners();
    return result;
  }

  /// Reorders the queue item at [oldIndex] to [newIndex] (both `0..items.length - 1`),
  /// keeping `currentIndex` pinned to the currently playing track even when items move
  /// before, after, or across it.
  Future<CommandResult> reorder(int oldIndex, int newIndex) async {
    final len = _snapshot.items.length;
    if (oldIndex < 0 || oldIndex >= len || newIndex < 0 || newIndex >= len) {
      final result = CommandFailure(
        InvalidState(
          'Queue reorder indices ($oldIndex -> $newIndex) out of range.',
        ),
      );
      _lastResult = result;
      notifyListeners();
      return result;
    }
    if (oldIndex == newIndex) {
      const result = CommandSuccess<void>();
      _lastResult = result;
      return result;
    }

    final mutable = List<QueueItem>.of(_snapshot.items);
    final moved = mutable.removeAt(oldIndex);
    mutable.insert(newIndex, moved);

    // Keep currentIndex pointed at the exact same playing track.
    var nextCurrent = _snapshot.currentIndex;
    if (nextCurrent >= 0) {
      if (oldIndex == nextCurrent) {
        nextCurrent = newIndex;
      } else if (oldIndex < nextCurrent && newIndex >= nextCurrent) {
        nextCurrent -= 1;
      } else if (oldIndex > nextCurrent && newIndex <= nextCurrent) {
        nextCurrent += 1;
      }
    }

    // Re-split primary vs. autoplay regions cleanly.
    var primaryCount = _primaryItems.length;
    if (_snapshot.autoplayEnabled) {
      if (oldIndex < primaryCount && newIndex >= primaryCount) {
        primaryCount = (primaryCount - 1).clamp(0, mutable.length);
      } else if (oldIndex >= primaryCount && newIndex < primaryCount) {
        primaryCount = (primaryCount + 1).clamp(0, mutable.length);
      }
      _primaryItems = List<QueueItem>.unmodifiable(
        mutable.take(primaryCount).map((i) => i.copyWith(isAutoplay: false)),
      );
      _autoplayItems = List<QueueItem>.unmodifiable(
        mutable.skip(primaryCount).map((i) => i.copyWith(isAutoplay: true)),
      );
    } else {
      _primaryItems = List<QueueItem>.unmodifiable(
        mutable.map((i) => i.copyWith(isAutoplay: false)),
      );
    }

    final effective = _effectiveItems();
    _snapshot = _snapshot.copyWith(
      items: effective,
      currentIndex: effective.isEmpty
          ? -1
          : nextCurrent.clamp(0, effective.length - 1),
      primaryCount: _primaryItems.length,
    );
    await _onQueueMutated?.call();
    const result = CommandSuccess<void>();
    _lastResult = result;
    notifyListeners();
    return result;
  }

  Future<void> clear() async {
    _primaryItems = const [];
    _autoplayItems = const [];
    _unshuffledPrimary = null;
    _unshuffledAutoplay = null;
    _continuation = null;
    _snapshot = QueueSnapshot(autoplayEnabled: _snapshot.autoplayEnabled);
    await _onQueueMutated?.call();
    _lastResult = const CommandSuccess<void>();
    notifyListeners();
  }

  /// Inserts [track] immediately after the currently playing item (or starts it if queue is empty).
  Future<CommandResult> playNext(
    Track track, {
    QueueOrigin origin = QueueOrigin.home,
  }) async {
    final item = QueueItem(track: track, origin: origin, isAutoplay: false);
    if (_snapshot.items.isEmpty) {
      return loadTracks([track], origin: origin, autoPlay: true);
    }

    var curIdx = _snapshot.currentIndex;
    if (curIdx >= _primaryItems.length && curIdx < _snapshot.items.length) {
      final playing = _snapshot.items[curIdx].copyWith(isAutoplay: false);
      _primaryItems = List<QueueItem>.unmodifiable([..._primaryItems, playing]);
      _autoplayItems = List<QueueItem>.unmodifiable(
        _autoplayItems.where((i) => i.track.videoId != playing.track.videoId),
      );
      curIdx = _primaryItems.length - 1;
    }

    final insertAt = (curIdx + 1).clamp(0, _primaryItems.length);
    final updatedPrimary = List<QueueItem>.of(_primaryItems)
      ..insert(insertAt, item);
    _primaryItems = List<QueueItem>.unmodifiable(updatedPrimary);

    final effective = _effectiveItems();
    _snapshot = _snapshot.copyWith(
      items: effective,
      currentIndex: curIdx,
      primaryCount: _primaryItems.length,
    );
    await _onQueueMutated?.call();
    final res = CommandSuccess<QueueItem>(item);
    _lastResult = res;
    notifyListeners();
    return res;
  }

  /// Appends [track] to the user's explicit queue and **automatically disables Autoplay**
  /// so only the user's queued tracks will play.
  Future<CommandResult> addToQueue(
    Track track, {
    QueueOrigin origin = QueueOrigin.home,
  }) async {
    final item = QueueItem(track: track, origin: origin, isAutoplay: false);
    if (_snapshot.items.isEmpty) {
      _snapshot = _snapshot.copyWith(autoplayEnabled: false);
      return loadTracks([track], origin: origin, autoPlay: true);
    }

    // If currently playing an autoplay recommendation, promote it to primary so playback stays intact.
    var curIdx = _snapshot.currentIndex;
    if (curIdx >= _primaryItems.length && curIdx < _snapshot.items.length) {
      final playing = _snapshot.items[curIdx].copyWith(isAutoplay: false);
      _primaryItems = List<QueueItem>.unmodifiable([..._primaryItems, playing]);
      _autoplayItems = List<QueueItem>.unmodifiable(
        _autoplayItems.where((i) => i.track.videoId != playing.track.videoId),
      );
      curIdx = _primaryItems.length - 1;
    }

    _primaryItems = List<QueueItem>.unmodifiable([..._primaryItems, item]);
    final effective = _effectiveItems(autoplay: false);
    _snapshot = _snapshot.copyWith(
      items: effective,
      currentIndex: effective.isEmpty
          ? -1
          : curIdx.clamp(0, effective.length - 1),
      primaryCount: _primaryItems.length,
      autoplayEnabled: false,
    );
    await _onQueueMutated?.call();
    final res = CommandSuccess<QueueItem>(item);
    _lastResult = res;
    notifyListeners();
    return res;
  }

  void _maybeAutoExtend() {
    if (!_snapshot.autoplayEnabled ||
        !_snapshot.hasMore ||
        _snapshot.autoExtending) {
      return;
    }
    if (_snapshot.currentIndex < 0) {
      return;
    }
    final remainingAhead = _snapshot.items.length - 1 - _snapshot.currentIndex;
    if (remainingAhead < autoExtendThreshold) {
      unawaited(loadMoreRadio());
    }
  }

  RadioMoodChip? _findSelectedChip(List<RadioMoodChip> chips) {
    if (chips.isEmpty) return null;
    for (final chip in chips) {
      if (chip.isSelected) return chip;
    }
    return chips.first;
  }

  List<QueueItem> _tracksToQueueItems(
    List<Track> tracks,
    QueueOrigin origin, {
    required bool isAutoplay,
  }) {
    return List<QueueItem>.unmodifiable(
      tracks.map(
        (track) =>
            QueueItem(track: track, origin: origin, isAutoplay: isAutoplay),
      ),
    );
  }
}
