/// Unified playback scrobble coordinator (`lib/core/scrobble/`).
///
/// Tracks cumulative active wall-clock listening time (immune to seeks, pauses,
/// and buffering), sends "Now Playing" on track start, enforces the standard
/// `>= 30s` and `>= min(50%, 4m)` scrobble threshold once per play session,
/// persists failed submissions in profile-isolated SQLite [ScrobbleDao], and
/// flushes offline queues chronologically with retry backoff.
///
/// Ownership: `lib/core/scrobble/`. Pure Dart; never imports Flutter UI libraries.
library;

import 'dart:async';

import 'package:ytmusic_client/core/innertube/models/models.dart';
import 'package:ytmusic_client/core/scrobble/scrobble_config.dart';
import 'package:ytmusic_client/core/scrobble/scrobble_models.dart';
import 'package:ytmusic_client/core/storage/scrobble_dao.dart';

typedef ScrobbleDeliveryFn = Future<void> Function(
  String profileId,
  ScrobbleProvider provider,
  ScrobbleTrack track,
);

typedef ScrobbleNowPlayingFn = Future<void> Function(
  String profileId,
  ScrobbleTrack track,
);

typedef ScrobbleEnabledProvidersFn = List<ScrobbleProvider> Function(
  String profileId,
);

final class _ActiveScrobbleSession {
  _ActiveScrobbleSession({
    required this.profileId,
    required this.track,
    required this.startedAtSeconds,
    required this.durationMs,
  });

  final String profileId;
  final Track track;
  final int startedAtSeconds;
  int durationMs;

  int accumulatedActiveMs = 0;
  int? openSegmentWallStartMs;
  bool scrobbled = false;

  int currentActiveMs(int nowMs) {
    final start = openSegmentWallStartMs;
    if (start == null) return accumulatedActiveMs;
    final delta = nowMs - start;
    return accumulatedActiveMs + (delta > 0 ? delta : 0);
  }
}

final class ScrobbleCoordinator {
  ScrobbleCoordinator({
    required this.activeProfileId,
    required this.enabledProvidersForProfile,
    required this.sendNowPlaying,
    required this.submitScrobble,
    this.onQueueChanged,
    ScrobbleDao? dao,
    DateTime Function()? now,
    this.maxRetryAttempts = kScrobbleMaxRetryAttempts,
  }) : _now = now ?? DateTime.now {
    _dao = dao;
  }

  final String Function() activeProfileId;
  final ScrobbleEnabledProvidersFn enabledProvidersForProfile;
  final ScrobbleNowPlayingFn sendNowPlaying;
  final ScrobbleDeliveryFn submitScrobble;
  final void Function()? onQueueChanged;
  final DateTime Function() _now;
  final int maxRetryAttempts;

  ScrobbleDao? _dao;
  _ActiveScrobbleSession? _active;
  Future<void> _workChain = Future<void>.value();
  bool _flushing = false;
  bool _disposed = false;

  void attachDao(ScrobbleDao dao) {
    _dao = dao;
  }

  /// Waits for all queued asynchronous delivery/SQLite work to settle.
  Future<void> get idle => _workChain;

  bool get hasActiveSession => _active != null;
  bool get activeSessionScrobbled => _active?.scrobbled ?? false;

  int get currentActiveMs {
    final s = _active;
    if (s == null) return 0;
    return s.currentActiveMs(_now().toUtc().millisecondsSinceEpoch);
  }

  void onTrackStart(
    Track track, {
    bool isPlaying = true,
    bool isBuffering = false,
  }) {
    if (_disposed) return;
    final nowUtc = _now().toUtc();
    final nowMs = nowUtc.millisecondsSinceEpoch;
    _finalizeActiveIfEligible(nowMs);

    final profileId = activeProfileId().trim();
    if (profileId.isEmpty) {
      _active = null;
      return;
    }

    final session = _ActiveScrobbleSession(
      profileId: profileId,
      track: track,
      startedAtSeconds: nowMs ~/ 1000,
      durationMs: track.duration.inMilliseconds < 0
          ? 0
          : track.duration.inMilliseconds,
    );
    if (isPlaying && !isBuffering) {
      session.openSegmentWallStartMs = nowMs;
    }
    _active = session;

    final scrobbleTrack = ScrobbleTrack.fromTrack(
      track,
      startedAtSeconds: session.startedAtSeconds,
    );
    if (enabledProvidersForProfile(profileId).isNotEmpty &&
        scrobbleTrack.title.isNotEmpty) {
      _enqueueWork(() async {
        try {
          await sendNowPlaying(profileId, scrobbleTrack);
        } catch (_) {
          // Now Playing is best-effort and never queued offline.
        }
      });
      unawaited(flushPending(profileId: profileId));
    }
  }

  void updateTrackDuration(Duration duration) {
    final session = _active;
    if (_disposed || session == null || duration <= Duration.zero) return;
    session.durationMs = duration.inMilliseconds;
    _checkThreshold(session, _now().toUtc().millisecondsSinceEpoch);
  }

  void onPlaybackStateChanged({
    required bool playing,
    required bool buffering,
  }) {
    final session = _active;
    if (_disposed || session == null) return;
    final nowMs = _now().toUtc().millisecondsSinceEpoch;
    final shouldBeActive = playing && !buffering;
    final isActive = session.openSegmentWallStartMs != null;

    if (shouldBeActive && !isActive) {
      session.openSegmentWallStartMs = nowMs;
    } else if (!shouldBeActive && isActive) {
      _closeSegment(session, nowMs);
      _checkThreshold(session, nowMs);
    }
  }

  void onPositionUpdate() {
    final session = _active;
    if (_disposed || session == null) return;
    _checkThreshold(session, _now().toUtc().millisecondsSinceEpoch);
  }

  /// Seeks close and reopen the wall-clock listening segment without adding
  /// seek delta into cumulative listen time (seek-abuse immune).
  void onSeek() {
    final session = _active;
    if (_disposed || session == null) return;
    final nowMs = _now().toUtc().millisecondsSinceEpoch;
    if (session.openSegmentWallStartMs != null) {
      _closeSegment(session, nowMs);
      session.openSegmentWallStartMs = nowMs;
    }
    _checkThreshold(session, nowMs);
  }

  void onGaplessTransition(Track nextTrack) {
    if (_disposed) return;
    onTrackStart(nextTrack, isPlaying: true, isBuffering: false);
  }

  void onTrackCompleted() {
    if (_disposed) return;
    _finalizeActiveIfEligible(_now().toUtc().millisecondsSinceEpoch);
    _active = null;
  }

  void onStop() {
    if (_disposed) return;
    _finalizeActiveIfEligible(_now().toUtc().millisecondsSinceEpoch);
    _active = null;
  }

  void onProfileChanged() {
    if (_disposed) return;
    _finalizeActiveIfEligible(_now().toUtc().millisecondsSinceEpoch);
    _active = null;
  }

  void _closeSegment(_ActiveScrobbleSession session, int nowMs) {
    final start = session.openSegmentWallStartMs;
    if (start == null) return;
    session.openSegmentWallStartMs = null;
    final delta = nowMs - start;
    if (delta > 0) {
      session.accumulatedActiveMs += delta;
    }
  }

  void _finalizeActiveIfEligible(int nowMs) {
    final session = _active;
    if (session == null) return;
    _closeSegment(session, nowMs);
    _checkThreshold(session, nowMs);
  }

  void _checkThreshold(_ActiveScrobbleSession session, int nowMs) {
    if (session.scrobbled) return;
    final thresholdMs = computeScrobbleThresholdMs(session.durationMs);
    if (thresholdMs == null) return;
    final activeMs = session.currentActiveMs(nowMs);
    if (activeMs < thresholdMs) return;

    session.scrobbled = true;
    final profileId = session.profileId;
    final providers = enabledProvidersForProfile(profileId);
    if (providers.isEmpty) return;

    final scrobbleTrack = ScrobbleTrack.fromTrack(
      session.track,
      startedAtSeconds: session.startedAtSeconds,
      durationOverride: Duration(milliseconds: session.durationMs),
    );
    if (!scrobbleTrack.isValid) return;

    _enqueueWork(() async {
      var anySucceeded = false;
      for (final provider in providers) {
        try {
          await submitScrobble(profileId, provider, scrobbleTrack);
          anySucceeded = true;
        } on ScrobbleApiException catch (e) {
          if (!e.permanent) {
            await _enqueueOffline(
              profileId: profileId,
              provider: provider,
              track: scrobbleTrack,
              error: e.message,
            );
          }
        } catch (e) {
          await _enqueueOffline(
            profileId: profileId,
            provider: provider,
            track: scrobbleTrack,
            error: e.toString(),
          );
        }
      }
      if (anySucceeded) {
        await _flushPendingInternal(profileId: profileId, ignoreBackoff: false);
      }
    });
  }

  Future<void> _enqueueOffline({
    required String profileId,
    required ScrobbleProvider provider,
    required ScrobbleTrack track,
    required String error,
  }) async {
    final dao = _dao;
    if (dao == null) return;
    await dao.enqueue(
      profileId: profileId,
      provider: provider,
      track: track,
      lastError: error,
      initialRetryDelayMs: _retryBackoffMs(1),
    );
    onQueueChanged?.call();
  }

  /// Flushes due offline scrobbles for [profileId] in chronological order.
  Future<int> flushPending({String? profileId, bool ignoreBackoff = false}) {
    if (_disposed) return Future<int>.value(0);
    final effectiveProfile = (profileId ?? activeProfileId()).trim();
    if (effectiveProfile.isEmpty) return Future<int>.value(0);
    final completer = Completer<int>();
    _enqueueWork(() async {
      final flushed = await _flushPendingInternal(
        profileId: effectiveProfile,
        ignoreBackoff: ignoreBackoff,
      );
      if (!completer.isCompleted) completer.complete(flushed);
    });
    return completer.future;
  }

  Future<int> _flushPendingInternal({
    required String profileId,
    required bool ignoreBackoff,
  }) async {
    final dao = _dao;
    if (dao == null || _flushing || _disposed) return 0;
    final enabled = enabledProvidersForProfile(profileId).toSet();
    if (enabled.isEmpty) return 0;

    _flushing = true;
    var flushedCount = 0;
    var changed = false;
    try {
      final nowMs = _now().toUtc().millisecondsSinceEpoch;
      final due = await dao.listDue(
        profileId: profileId,
        nowMs: nowMs,
        ignoreBackoff: ignoreBackoff,
      );
      for (final item in due) {
        if (_disposed) break;
        if (!enabled.contains(item.provider)) continue;
        try {
          await submitScrobble(profileId, item.provider, item.track);
          await dao.deleteById(item.id);
          flushedCount++;
          changed = true;
        } on ScrobbleApiException catch (e) {
          final nextAttempts = item.attempts + 1;
          if (e.permanent || nextAttempts >= maxRetryAttempts) {
            await dao.deleteById(item.id);
          } else {
            await dao.markRetryFailed(
              id: item.id,
              attempts: nextAttempts,
              nextRetryAtMs: nowMs + _retryBackoffMs(nextAttempts),
              error: e.message,
            );
          }
          changed = true;
        } catch (e) {
          final nextAttempts = item.attempts + 1;
          if (nextAttempts >= maxRetryAttempts) {
            await dao.deleteById(item.id);
          } else {
            await dao.markRetryFailed(
              id: item.id,
              attempts: nextAttempts,
              nextRetryAtMs: nowMs + _retryBackoffMs(nextAttempts),
              error: e.toString(),
            );
          }
          changed = true;
        }
      }
    } finally {
      _flushing = false;
      if (changed) {
        onQueueChanged?.call();
      }
    }
    return flushedCount;
  }

  static int _retryBackoffMs(int attempts) {
    final shift = (attempts - 1).clamp(0, 6);
    // 30s, 60s, 120s, 240s, 480s, 960s, 1920s (~32m max)
    return 30000 * (1 << shift);
  }

  void _enqueueWork(Future<void> Function() task) {
    final next = _workChain.then((_) => task());
    _workChain = next.catchError((_) {});
  }

  Future<void> dispose() async {
    if (_disposed) return;
    _finalizeActiveIfEligible(_now().toUtc().millisecondsSinceEpoch);
    _active = null;
    _disposed = true;
    await _workChain;
  }
}
