/// Lyrics waterfall state and synced active-line highlight tracking (`CONTRACTS.md` §6.4).
///
/// Ownership: `lib/state/`. Foundation-only reactivity (`ChangeNotifier`).
library;

import 'dart:async';

import 'package:flutter/foundation.dart';
import 'package:ytmusic_client/core/lyrics/lrc_parser.dart';
import 'package:ytmusic_client/core/lyrics/lyrics_service.dart';
import 'package:ytmusic_client/state/commands.dart';
import 'package:ytmusic_client/state/models/models.dart';
import 'package:ytmusic_client/state/playback_state.dart';
import 'package:ytmusic_client/state/queue_state.dart';

final class LyricsState extends ChangeNotifier {
  LyricsService? _service;
  PlaybackState? _playback;
  QueueState? _queue;
  bool _disposed = false;

  LyricsSnapshot _snapshot = LyricsSnapshot.initial;
  String? _lastObservedVideoId;
  int _fetchGeneration = 0;
  CommandResult? _lastResult;
  Duration _lastReportedPos = Duration.zero;
  DateTime _lastReportedAt = DateTime.now();

  LyricsSnapshot get snapshot => _snapshot;
  String get phaseLabel =>
      'Phase 6 (LRCLIB + InnerTube lyrics waterfall & SQLite cache)';
  CommandResult? get lastResult => _lastResult;

  void attach({
    required LyricsService service,
    required PlaybackState playback,
    required QueueState queue,
  }) {
    _playback?.removeListener(_onPlaybackChanged);
    _service = service;
    _playback = playback;
    _queue = queue;
    _playback?.addListener(_onPlaybackChanged);
  }

  void _onPlaybackChanged() {
    if (_disposed) return;
    final pb = _playback;
    if (pb == null) return;

    final pbSnap = pb.snapshot;
    if (pbSnap.position != _lastReportedPos) {
      _lastReportedPos = pbSnap.position;
      _lastReportedAt = DateTime.now();
    }

    final track = pbSnap.track;
    if (track == null) {
      if (_lastObservedVideoId != null) {
        _lastObservedVideoId = null;
        _snapshot = LyricsSnapshot.initial;
        _notify();
      }
      return;
    }

    if (track.videoId != _lastObservedVideoId) {
      _lastObservedVideoId = track.videoId;
      _lastReportedPos = pbSnap.position;
      _lastReportedAt = DateTime.now();
      unawaited(loadFor(track));
      return;
    }

    _updateActiveLineForPosition(pbSnap.position);
  }

  /// Computes the real-time interpolated audio position using elapsed wall-clock time
  /// since the last reported playback tick (clamped to track duration when known).
  Duration interpolatedPosition([DateTime? now]) {
    final pbSnap = _playback?.snapshot;
    if (pbSnap == null) return _lastReportedPos;
    if (pbSnap.phase != PlaybackPhase.playing) return pbSnap.position;
    final refNow = now ?? DateTime.now();
    final elapsed = refNow.difference(_lastReportedAt);
    if (elapsed <= Duration.zero) return _lastReportedPos;
    var expected = _lastReportedPos + elapsed;
    if (pbSnap.duration > Duration.zero && expected > pbSnap.duration) {
      expected = pbSnap.duration;
    }
    return expected;
  }

  /// Advances active lyric line using the interpolated audio clock (+120ms visual lead).
  /// Intended to be polled at ~100ms while a synced lyrics view is visibly mounted.
  void refreshActiveLineInterpolated([DateTime? now]) {
    if (_disposed) return;
    _updateActiveLineForPosition(interpolatedPosition(now));
  }

  void _updateActiveLineForPosition(Duration position) {
    final doc = _snapshot.document;
    if (doc == null || !doc.synced || doc.lines.isEmpty) {
      return;
    }
    final adjustedMs = (position + _snapshot.offset).inMilliseconds;
    final nextIndex = LrcParser.activeLineIndexAt(
      doc.lines,
      adjustedMs,
      leadMs: LrcParser.defaultVisualLeadMs,
    );
    if (nextIndex != _snapshot.activeLineIndex) {
      _snapshot = _snapshot.copyWith(activeLineIndex: nextIndex);
      _notify();
    }
  }

  Future<CommandResult> fetchForCurrentTrack({
    bool forceRefresh = false,
  }) async {
    final track = _playback?.snapshot.track;
    if (track == null) {
      const result = CommandFailure(
        InvalidState('No active track to fetch lyrics for.'),
      );
      _lastResult = result;
      _notify();
      return result;
    }
    return loadFor(track, forceRefresh: forceRefresh);
  }

  Future<CommandResult> loadFor(
    Track track, {
    bool forceRefresh = false,
  }) async {
    final service = _service;
    if (service == null || _disposed) {
      const result = CommandFailure(
        InvalidState('LyricsService is not initialized.'),
      );
      _lastResult = result;
      _notify();
      return result;
    }

    final gen = ++_fetchGeneration;
    _lastObservedVideoId = track.videoId;
    _snapshot = LyricsSnapshot(
      videoId: track.videoId,
      trackTitle: track.title,
      artistLabel: track.artistLabel,
      document: _snapshot.videoId == track.videoId ? _snapshot.document : null,
      loading: true,
      activeLineIndex: -1,
      offset: _snapshot.videoId == track.videoId
          ? _snapshot.offset
          : Duration.zero,
    );
    _notify();

    try {
      final queueLyricsBrowseId =
          _queue?.snapshot.currentItem?.track.videoId == track.videoId
          ? _queue?.snapshot.lyricsBrowseId
          : null;
      final doc = await service.fetchForTrack(
        track,
        lyricsBrowseId: queueLyricsBrowseId,
        forceRefresh: forceRefresh,
      );
      if (_disposed || gen != _fetchGeneration) {
        return CommandSuccess<LyricsDocument>(doc);
      }

      final pos = _playback?.snapshot.position ?? Duration.zero;
      final activeIndex = doc.synced
          ? LrcParser.activeLineIndexAt(
              doc.lines,
              (pos + _snapshot.offset).inMilliseconds,
              leadMs: LrcParser.defaultVisualLeadMs,
            )
          : -1;

      _snapshot = _snapshot.copyWith(
        document: doc,
        loading: false,
        activeLineIndex: activeIndex,
        clearError: true,
      );
      final result = CommandSuccess<LyricsDocument>(doc);
      _lastResult = result;
      _notify();
      return result;
    } catch (e) {
      if (_disposed || gen != _fetchGeneration) {
        return CommandFailure(InvalidState('$e'));
      }
      final failure = InvalidState('Failed to load lyrics: $e');
      _snapshot = _snapshot.copyWith(
        loading: false,
        document: LyricsDocument.none(track.videoId),
        activeLineIndex: -1,
        errorMessage: failure.userMessage,
      );
      final result = CommandFailure(failure);
      _lastResult = result;
      _notify();
      return result;
    }
  }

  Future<CommandResult> seekToLine(int index) async {
    final doc = _snapshot.document;
    final pb = _playback;
    if (doc == null || !doc.synced || index < 0 || index >= doc.lines.length) {
      const result = CommandFailure(
        InvalidState('Synced lyric line index out of range.'),
      );
      _lastResult = result;
      _notify();
      return result;
    }
    if (pb == null) {
      const result = CommandFailure(
        InvalidState('PlaybackState is not attached.'),
      );
      _lastResult = result;
      _notify();
      return result;
    }

    final targetMs =
        (doc.lines[index].timestampMs - _snapshot.offset.inMilliseconds).clamp(
          0,
          1 << 30,
        );
    final res = await pb.seek(Duration(milliseconds: targetMs));
    _lastResult = res;
    _notify();
    return res;
  }

  void setOffset(Duration offset) {
    _snapshot = _snapshot.copyWith(offset: offset);
    final pos = _playback?.snapshot.position ?? Duration.zero;
    _updateActiveLineForPosition(pos);
    _lastResult = CommandSuccess<Duration>(offset);
    _notify();
  }

  void _notify() {
    if (!_disposed) {
      notifyListeners();
    }
  }

  @override
  void dispose() {
    _disposed = true;
    _playback?.removeListener(_onPlaybackChanged);
    super.dispose();
  }
}
