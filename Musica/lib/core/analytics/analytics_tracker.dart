/// Millisecond-accurate active-listening tracker (`ARCHITECTURE.md` §6, `SCHEMA.sql`).
///
/// Ownership: `lib/core/analytics/`. Driven exclusively by state-layer playback events;
/// accumulates wall-clock active milliseconds only while `playing == true && buffering == false`.
/// Never inflates `listened_ms` from pauses, buffering stalls, or forward/backward seeks.
library;

import 'dart:async';

import 'package:ytmusic_client/core/analytics/analytics_models.dart';
import 'package:ytmusic_client/core/innertube/models/models.dart';
import 'package:ytmusic_client/core/storage/listening_session_dao.dart';
import 'package:ytmusic_client/core/storage/track_dao.dart';
import 'package:ytmusic_client/core/util/util.dart';

final class _ActiveSession {
  _ActiveSession({
    required this.id,
    required this.track,
    required this.source,
    required this.offline,
    required this.loudnessDb,
    required this.startedAtMs,
    required this.trackDurationMs,
    required this.deviceId,
    required this.appVersion,
    required this.lastKnownPositionMs,
    this.accountId,
  });

  final String id;
  final Track track;
  final AnalyticsSource source;
  final bool offline;
  final double? loudnessDb;
  final int startedAtMs;
  int trackDurationMs;
  final String deviceId;
  final String appVersion;
  String? accountId;

  int accumulatedActiveMs = 0;
  int? currentSegmentWallStartMs;
  int currentSegmentPosStartMs = 0;
  int lastKnownPositionMs;
  int lastPersistedActiveMs = 0;
  int accountAttributedMs = 0;
  bool openRowInserted = false;
  final List<PlaySegmentRecord> pendingSegments = [];

  int currentActiveMs(int nowMs) {
    final openStart = currentSegmentWallStartMs;
    if (openStart == null) {
      return accumulatedActiveMs;
    }
    final delta = nowMs - openStart;
    return accumulatedActiveMs + (delta > 0 ? delta : 0);
  }
}

final class AnalyticsTracker {
  AnalyticsTracker({
    required this._sessionDao,
    required this._trackDao,
    required this._deviceId,
    this.appVersion = '1.0.0',
    DateTime Function()? now,
    this.minSessionThresholdMs = 2000,
    this.completionRatioThreshold = 0.80,
    this.skipMaxActiveMs = 30000,
    this.checkpointIntervalMs = 15000,
    this.activeAccountId,
    this.onAccountListeningRecorded,
    this.onSessionCommitted,
  }) : _now = now ?? DateTime.now;

  final ListeningSessionDao _sessionDao;
  final TrackDao _trackDao;
  final String _deviceId;
  final String appVersion;
  final DateTime Function() _now;
  final int minSessionThresholdMs;
  final double completionRatioThreshold;
  final int skipMaxActiveMs;
  final int checkpointIntervalMs;
  final String? Function()? activeAccountId;
  final void Function(String accountId, int deltaMs)?
  onAccountListeningRecorded;
  final void Function()? onSessionCommitted;

  _ActiveSession? _active;
  Future<void> _writeChain = Future<void>.value();
  bool _disposed = false;

  bool get hasActiveSession => _active != null;
  String? get activeVideoId => _active?.track.videoId;

  int get currentActiveMs {
    final session = _active;
    if (session == null) return 0;
    return session.currentActiveMs(_now().toUtc().millisecondsSinceEpoch);
  }

  /// Waits for all queued SQLite writes to finish. Useful in deterministic tests and shutdown.
  Future<void> get idle => _writeChain;

  /// Drops any in-flight active session without committing further writes and
  /// awaits completion of pending SQLite writes before a history wipe.
  Future<void> discardActiveSession() async {
    _active = null;
    await _writeChain;
  }

  Future<void> onTrackStart(
    Track track, {
    required QueueOrigin origin,
    bool offline = false,
    double? loudnessDb,
    Duration startPosition = Duration.zero,
    bool isPlaying = true,
    bool isBuffering = false,
    bool explicitPreviousSkip = false,
  }) {
    if (_disposed) return Future<void>.value();
    final nowUtc = _now().toUtc();
    final nowMs = nowUtc.millisecondsSinceEpoch;

    // Close previous active episode (if any) synchronously at this timestamp.
    if (_active != null) {
      _enqueueFinalizeLocked(
        nowMs: nowMs,
        endReason: SegmentEndReason.trackSwitch,
        explicitSkip: explicitPreviousSkip,
        naturalEnd: false,
      );
    }

    final startPosMs = startPosition.inMilliseconds < 0
        ? 0
        : startPosition.inMilliseconds;
    final session = _ActiveSession(
      id: generateUuidV7Hex32(now: nowUtc),
      track: track,
      source: AnalyticsSource.fromQueueOrigin(origin),
      offline: offline,
      loudnessDb: loudnessDb,
      startedAtMs: nowMs,
      trackDurationMs: track.duration.inMilliseconds < 0
          ? 0
          : track.duration.inMilliseconds,
      deviceId: _deviceId,
      appVersion: appVersion,
      lastKnownPositionMs: startPosMs,
      accountId: activeAccountId?.call(),
    );

    if (isPlaying && !isBuffering) {
      session.currentSegmentWallStartMs = nowMs;
      session.currentSegmentPosStartMs = startPosMs;
    }
    _active = session;

    return _enqueueWrite(() async {
      await _trackDao.upsertTrack(
        track,
        loudnessDb: loudnessDb,
        now: DateTime.fromMillisecondsSinceEpoch(nowMs, isUtc: true),
      );
    });
  }

  void updateTrackDuration(Duration duration) {
    final session = _active;
    if (session == null || duration <= Duration.zero) return;
    session.trackDurationMs = duration.inMilliseconds;
  }

  Future<void> onPlaybackStateChanged({
    required bool playing,
    required bool buffering,
    Duration? position,
  }) {
    final session = _active;
    if (_disposed || session == null) return Future<void>.value();

    final nowMs = _now().toUtc().millisecondsSinceEpoch;
    if (position != null) {
      session.lastKnownPositionMs = position.inMilliseconds < 0
          ? 0
          : position.inMilliseconds;
    }

    final shouldBeActive = playing && !buffering;
    final currentlyActive = session.currentSegmentWallStartMs != null;

    if (shouldBeActive && !currentlyActive) {
      session.currentSegmentWallStartMs = nowMs;
      session.currentSegmentPosStartMs = session.lastKnownPositionMs;
      return Future<void>.value();
    }

    if (!shouldBeActive && currentlyActive) {
      _closeOpenSegment(
        session,
        nowMs: nowMs,
        endReason: SegmentEndReason.pause,
        endPosMs: session.lastKnownPositionMs,
      );
      return _maybeEnqueueCheckpoint(session, nowMs);
    }

    return Future<void>.value();
  }

  Future<void> onPositionUpdate(Duration position) {
    final session = _active;
    if (_disposed || session == null) return Future<void>.value();

    final nowMs = _now().toUtc().millisecondsSinceEpoch;
    final posMs = position.inMilliseconds < 0 ? 0 : position.inMilliseconds;
    session.lastKnownPositionMs = posMs;

    // Only track checkpoint cadence; never add (pos - lastPos) into activeMs!
    return _maybeEnqueueCheckpoint(session, nowMs);
  }

  Future<void> onSeek(Duration from, Duration to) {
    final session = _active;
    if (_disposed || session == null) return Future<void>.value();

    final nowMs = _now().toUtc().millisecondsSinceEpoch;
    final fromMs = from.inMilliseconds < 0 ? 0 : from.inMilliseconds;
    final toMs = to.inMilliseconds < 0 ? 0 : to.inMilliseconds;

    if (session.currentSegmentWallStartMs != null) {
      _closeOpenSegment(
        session,
        nowMs: nowMs,
        endReason: SegmentEndReason.seek,
        endPosMs: fromMs,
      );
      session.currentSegmentWallStartMs = nowMs;
      session.currentSegmentPosStartMs = toMs;
    }
    session.lastKnownPositionMs = toMs;
    return _maybeEnqueueCheckpoint(session, nowMs);
  }

  Future<void> onGaplessTransition(
    Track nextTrack, {
    required QueueOrigin origin,
    bool offline = false,
    double? loudnessDb,
  }) {
    if (_disposed) return Future<void>.value();
    final nowUtc = _now().toUtc();
    final nowMs = nowUtc.millisecondsSinceEpoch;

    if (_active != null) {
      _enqueueFinalizeLocked(
        nowMs: nowMs,
        endReason: SegmentEndReason.trackEnd,
        explicitSkip: false,
        naturalEnd: true,
      );
    }

    final session = _ActiveSession(
      id: generateUuidV7Hex32(now: nowUtc),
      track: nextTrack,
      source: AnalyticsSource.fromQueueOrigin(origin),
      offline: offline,
      loudnessDb: loudnessDb,
      startedAtMs: nowMs,
      trackDurationMs: nextTrack.duration.inMilliseconds < 0
          ? 0
          : nextTrack.duration.inMilliseconds,
      deviceId: _deviceId,
      appVersion: appVersion,
      lastKnownPositionMs: 0,
      accountId: activeAccountId?.call(),
    );
    session.currentSegmentWallStartMs = nowMs;
    session.currentSegmentPosStartMs = 0;
    _active = session;

    return _enqueueWrite(() async {
      await _trackDao.upsertTrack(
        nextTrack,
        loudnessDb: loudnessDb,
        now: DateTime.fromMillisecondsSinceEpoch(nowMs, isUtc: true),
      );
    });
  }

  Future<void> onTrackCompleted() {
    if (_disposed || _active == null) return Future<void>.value();
    final nowMs = _now().toUtc().millisecondsSinceEpoch;
    return _enqueueFinalizeLocked(
      nowMs: nowMs,
      endReason: SegmentEndReason.trackEnd,
      explicitSkip: false,
      naturalEnd: true,
    );
  }

  Future<void> onStop({bool isError = false, bool explicitSkip = false}) {
    if (_disposed || _active == null) return Future<void>.value();
    final nowMs = _now().toUtc().millisecondsSinceEpoch;
    return _enqueueFinalizeLocked(
      nowMs: nowMs,
      endReason: isError
          ? SegmentEndReason.error
          : SegmentEndReason.trackSwitch,
      explicitSkip: explicitSkip,
      naturalEnd: false,
      isError: isError,
    );
  }

  Future<void> flush({bool isShutdown = false}) async {
    if (_active != null) {
      final nowMs = _now().toUtc().millisecondsSinceEpoch;
      await _enqueueFinalizeLocked(
        nowMs: nowMs,
        endReason: isShutdown
            ? SegmentEndReason.shutdown
            : SegmentEndReason.pause,
        explicitSkip: false,
        naturalEnd: false,
        isShutdown: isShutdown,
      );
    } else {
      await _writeChain;
    }
  }

  Future<void> dispose() async {
    if (_disposed) return;
    await flush(isShutdown: true);
    _disposed = true;
  }

  void _closeOpenSegment(
    _ActiveSession session, {
    required int nowMs,
    required SegmentEndReason endReason,
    required int endPosMs,
  }) {
    final startWall = session.currentSegmentWallStartMs;
    if (startWall == null) {
      return;
    }
    session.currentSegmentWallStartMs = null;
    final rawDelta = nowMs - startWall;
    final activeDelta = rawDelta > 0 ? rawDelta : 0;
    session.accumulatedActiveMs += activeDelta;
    if (activeDelta > 0) {
      session.pendingSegments.add(
        PlaySegmentRecord(
          id: generateUuidV7Hex32(
            now: DateTime.fromMillisecondsSinceEpoch(nowMs, isUtc: true),
          ),
          eventId: session.id,
          wallStartMs: startWall,
          wallEndMs: nowMs >= startWall ? nowMs : startWall,
          positionStartMs: session.currentSegmentPosStartMs,
          positionEndMs: endPosMs,
          activeMs: activeDelta,
          endReason: endReason,
        ),
      );
    }
  }

  /// Attributes any accrued active listening on the current session to the
  /// previous account before switching subsequent listening to [nextAccountId].
  void onAccountChanged(String? nextAccountId) {
    final session = _active;
    if (_disposed || session == null) return;
    if (session.accountId == nextAccountId) return;
    final nowMs = _now().toUtc().millisecondsSinceEpoch;
    final liveTotalMs = session.currentActiveMs(nowMs);
    _attributeAccountDelta(session, liveTotalMs);
    session.accountId = nextAccountId;
  }

  void _attributeAccountDelta(_ActiveSession session, int liveTotalMs) {
    final deltaMs = liveTotalMs - session.accountAttributedMs;
    if (deltaMs <= 0) return;
    session.accountAttributedMs = liveTotalMs;
    final accountId = session.accountId?.trim();
    if (accountId != null && accountId.isNotEmpty) {
      onAccountListeningRecorded?.call(accountId, deltaMs);
    }
  }

  Future<void> _maybeEnqueueCheckpoint(_ActiveSession session, int nowMs) {
    final liveTotalMs = session.currentActiveMs(nowMs);
    if (liveTotalMs < minSessionThresholdMs) {
      return Future<void>.value();
    }
    if (liveTotalMs - session.lastPersistedActiveMs < checkpointIntervalMs &&
        session.openRowInserted) {
      return Future<void>.value();
    }

    session.lastPersistedActiveMs = liveTotalMs;
    _attributeAccountDelta(session, liveTotalMs);
    final segmentsSnapshot = List<PlaySegmentRecord>.from(
      session.pendingSegments,
    );
    session.pendingSegments.clear();
    final isFirstInsert = !session.openRowInserted;
    session.openRowInserted = true;
    final durationSnapshot = session.trackDurationMs;

    return _enqueueWrite(() async {
      if (isFirstInsert) {
        await _sessionDao.insertOpenEvent(
          ListeningSessionRecord(
            id: session.id,
            accountId: session.accountId,
            provider: 'youtubeMusic',
            videoId: session.track.videoId,
            title: session.track.title,
            artistLabel: session.track.artistLabel,
            startedAtMs: session.startedAtMs,
            endedAtMs: null,
            activeMs: liveTotalMs,
            trackDurationMs: durationSnapshot,
            source: session.source,
            offline: session.offline,
            outcome: PlayEventOutcome.open,
            deviceId: session.deviceId,
            appVersion: session.appVersion,
            createdAtMs: session.startedAtMs,
            updatedAtMs: nowMs,
          ),
        );
      }
      await _sessionDao.checkpointEvent(
        eventId: session.id,
        activeMs: liveTotalMs,
        updatedAtMs: nowMs,
        trackDurationMs: durationSnapshot > 0 ? durationSnapshot : null,
        newSegments: segmentsSnapshot,
      );
    });
  }

  Future<void> _enqueueFinalizeLocked({
    required int nowMs,
    required SegmentEndReason endReason,
    required bool explicitSkip,
    required bool naturalEnd,
    bool isError = false,
    bool isShutdown = false,
  }) {
    final session = _active!;
    _active = null;

    if (session.currentSegmentWallStartMs != null) {
      _closeOpenSegment(
        session,
        nowMs: nowMs,
        endReason: endReason,
        endPosMs: session.lastKnownPositionMs,
      );
    }

    final totalActiveMs = session.accumulatedActiveMs;
    final segmentsToFlush = List<PlaySegmentRecord>.from(
      session.pendingSegments,
    );
    session.pendingSegments.clear();
    final wasInsertedOpen = session.openRowInserted;

    if (totalActiveMs < minSessionThresholdMs) {
      if (!wasInsertedOpen) {
        return Future<void>.value();
      }
      return _enqueueWrite(() async {
        await _sessionDao.deleteEvent(session.id);
      });
    }

    _attributeAccountDelta(session, totalActiveMs);

    final durationMs = session.trackDurationMs;
    final outcome = _classifyOutcome(
      totalActiveMs: totalActiveMs,
      trackDurationMs: durationMs,
      naturalEnd: naturalEnd,
      explicitSkip: explicitSkip,
      isError: isError,
      isShutdown: isShutdown,
    );

    final record = ListeningSessionRecord(
      id: session.id,
      accountId: session.accountId,
      provider: 'youtubeMusic',
      videoId: session.track.videoId,
      title: session.track.title,
      artistLabel: session.track.artistLabel,
      startedAtMs: session.startedAtMs,
      endedAtMs: nowMs >= session.startedAtMs ? nowMs : session.startedAtMs,
      activeMs: totalActiveMs,
      trackDurationMs: durationMs,
      source: session.source,
      offline: session.offline,
      outcome: outcome,
      deviceId: session.deviceId,
      appVersion: session.appVersion,
      createdAtMs: session.startedAtMs,
      updatedAtMs: nowMs,
    );

    return _enqueueWrite(() async {
      await _trackDao.upsertTrack(
        session.track,
        loudnessDb: session.loudnessDb,
        now: DateTime.fromMillisecondsSinceEpoch(nowMs, isUtc: true),
      );
      if (wasInsertedOpen) {
        await _sessionDao.finalizeEvent(
          eventId: record.id,
          endedAtMs: record.endedAtMs!,
          activeMs: record.activeMs,
          outcome: record.outcome,
          updatedAtMs: record.updatedAtMs,
          trackDurationMs: durationMs > 0 ? durationMs : null,
          finalSegments: segmentsToFlush,
        );
      } else {
        await _sessionDao.insertCompletedSession(
          record,
          segments: segmentsToFlush,
        );
      }
      onSessionCommitted?.call();
    });
  }

  PlayEventOutcome _classifyOutcome({
    required int totalActiveMs,
    required int trackDurationMs,
    required bool naturalEnd,
    required bool explicitSkip,
    required bool isError,
    required bool isShutdown,
  }) {
    final completedByRatio =
        trackDurationMs > 0 &&
        totalActiveMs >= (trackDurationMs * completionRatioThreshold).round();
    if (naturalEnd || completedByRatio) {
      return PlayEventOutcome.completed;
    }
    if (isError) {
      return PlayEventOutcome.error;
    }
    if (isShutdown) {
      return PlayEventOutcome.interrupted;
    }
    final isShortForSkip =
        totalActiveMs < skipMaxActiveMs ||
        (trackDurationMs > 0 &&
            totalActiveMs < (trackDurationMs * 0.50).round());
    if (explicitSkip && isShortForSkip) {
      return PlayEventOutcome.skipped;
    }
    return PlayEventOutcome.replaced;
  }

  Future<void> _enqueueWrite(Future<void> Function() action) {
    final next = _writeChain.then((_) => action());
    // Keep the chain alive even if a write fails so future sessions still persist.
    _writeChain = next.catchError((_) {});
    return next;
  }
}
