/// Muted secondary `media_kit` + `media_kit_video` viewport synchronized in lockstep
/// with the primary audio `PlaybackState` (zero audio DSP interruption).
///
/// Key Windows smoothness & synchronization invariants (empirically verified on `libmpv-2.dll`):
/// - Strictly read-only with respect to [PlaybackState] — NEVER mutates, pauses, seeks,
///   or rewinds primary audio under any circumstance.
/// - Uses `hwdec=no` + `vd-lavc-threads=0` with `VideoControllerConfiguration(
///   enableHardwareAcceleration: true, hwdec: 'no')`: avoids `d3d11va-copy` GPU->CPU
///   readback stalls while keeping fast ANGLE D3D11 shared-texture presentation.
/// - Uses balanced non-bursty HLS buffers (`cache-secs=12`, `32MiB`, `keep-open=yes`)
///   and intentionally omits `multiple_requests=1` & `reconnect_streamed=1` (which trigger
///   FFmpeg HLS byte-0 segment reconnect corruption and `buf=yes` stalls on `googlevideo`).
/// - Opens mid-song streams with native `start` offset (`liveAudioPos + 0.85s` when playing)
///   and `hr-seek=yes` in `play: false` mode, then executes a "Seek-Ahead & Release" lock
///   handshake so audio and video lock within ~30–50ms on the very first visible frame.
/// - Once locked, runs a live-interpolated 350ms proportional rate controller (`<= 0.12s`
///   deadband, `0.12s..1.40s` proportional `0.85x..1.20x` catch-up, `> 1.40s` with `4.5s`
///   cooldown re-enters the exact `hr-seek=yes` seek-ahead & release lock).
/// - Silent secondary video recovery (up to 2 retries with backoff) on transient video
///   stream error or premature EOF without affecting primary audio.
/// - `mk_video.Video(controller: ...)` is mounted inside a `Stack` IMMEDIATELY once
///   `VideoController` is created so Windows initializes the native texture without deadlock.
///
/// Ownership: `lib/ui/widgets/`. Strictly confined to UI layer; NEVER imported by `core/` or `state/`.
library;

import 'dart:async';

import 'package:material_ui/material_ui.dart';
import 'package:media_kit/media_kit.dart' as mk;
import 'package:ytmusic_client/ui/widgets/beat_indicator.dart';
import 'package:media_kit_video/media_kit_video.dart' as mk_video;
import 'package:ytmusic_client/state/models/models.dart';
import 'package:ytmusic_client/state/playback_state.dart';
import 'package:ytmusic_client/ui/theme/app_theme.dart';

/// Action chosen by [computeVideoSyncDecision] during post-lock playback.
enum VideoSyncActionKind { holdNormalRate, nudgeRate, seek }

final class VideoSyncDecision {
  const VideoSyncDecision({
    required this.kind,
    this.rate = 1.0,
    this.seekTarget,
  });

  final VideoSyncActionKind kind;
  final double rate;
  final Duration? seekTarget;
}

/// Action chosen by [computeVideoSyncLockDecision] during the initial or
/// resync "Seek-Ahead & Release" lock handshake.
enum VideoSyncLockAction {
  /// Video landed slightly ahead (`0.04s < drift <= 2.2s`): stay paused on the
  /// decoded frame and release playback once `liveAudioPos` catches up.
  waitAndRelease,

  /// Video is already within lock window (`-0.12s <= drift <= 0.04s`) or max
  /// pre-lock seek retries were exhausted: start playback immediately.
  playNow,

  /// Video landed behind (`drift < -0.12s`) or far ahead (`drift > 2.2s`):
  /// issue one exact paused `hr-seek=yes` seek ahead of audio and re-evaluate.
  seekAheadAndRetry,

  /// Primary audio is paused: optionally seek once to `liveAudioPos` and stay
  /// paused on that exact frame.
  holdPausedFrame,
}

final class VideoSyncLockDecision {
  const VideoSyncLockDecision({
    required this.action,
    this.waitDuration = Duration.zero,
    this.seekTarget,
  });

  final VideoSyncLockAction action;
  final Duration waitDuration;
  final Duration? seekTarget;
}

Duration _clampToTrackDuration(Duration target, Duration? trackDuration) {
  if (target < Duration.zero) return Duration.zero;
  if (trackDuration != null &&
      trackDuration > Duration.zero &&
      target > trackDuration) {
    return trackDuration;
  }
  return target;
}

/// Computes the real-time expected audio position by interpolating elapsed wall-clock
/// time since [PlaybackState] last reported a position tick.
Duration computeInterpolatedAudioPosition({
  required Duration lastReportedPosition,
  required DateTime lastReportedAt,
  required DateTime now,
  required bool isPlaying,
  Duration? trackDuration,
}) {
  if (!isPlaying) return lastReportedPosition;
  final elapsed = now.difference(lastReportedAt);
  if (elapsed <= Duration.zero) return lastReportedPosition;
  return _clampToTrackDuration(lastReportedPosition + elapsed, trackDuration);
}

/// Computes the initial `libmpv` `start` offset when opening a video stream mid-song.
///
/// Adds `+0.85s` lead when audio is actively playing so `libmpv` fetches directly
/// from the target HLS segment and decodes slightly ahead of audio, ready for
/// the precision wait-and-release handshake.
Duration computeVideoOpenStart({
  required Duration liveAudioPosition,
  required bool isPlaying,
  Duration? trackDuration,
}) {
  if (liveAudioPosition <= Duration.zero && !isPlaying) {
    return Duration.zero;
  }
  final raw =
      liveAudioPosition +
      (isPlaying ? const Duration(milliseconds: 850) : Duration.zero);
  if (trackDuration != null &&
      trackDuration > const Duration(milliseconds: 250)) {
    final maxStart = trackDuration - const Duration(milliseconds: 250);
    if (raw > maxStart) return maxStart;
  }
  return _clampToTrackDuration(raw, trackDuration);
}

/// Formats a [Duration] into an `mpv` `start` property value (`'0'` or `'+SS.SS'`).
String formatMpvStartProperty(Duration start) {
  if (start <= const Duration(milliseconds: 10)) {
    return '0';
  }
  final seconds = start.inMilliseconds / 1000.0;
  return '+${seconds.toStringAsFixed(2)}';
}

/// Pure state-machine decision for the "Seek-Ahead & Release" lock handshake.
///
/// - Case D (`!isPlaying`): stay paused; seek once to `liveAudioPosition` if `|drift| > 0.08s`.
/// - Case A (`0.04s < drift <= 2.2s`): pause-hold & release after `drift - 30ms`.
/// - Case B (`-0.12s <= drift <= 0.04s`): `playNow` immediately.
/// - Case C (`drift < -0.12s` or `drift > 2.2s`): exact `hr-seek=yes` to
///   `liveAudioPosition + 700ms`, capped at [maxPreLockSeekAttempts] (`2`).
VideoSyncLockDecision computeVideoSyncLockDecision({
  required Duration liveAudioPosition,
  required Duration videoPosition,
  required bool isPlaying,
  required int preLockSeekAttempts,
  int maxPreLockSeekAttempts = 2,
  Duration? trackDuration,
}) {
  final driftSec =
      (videoPosition.inMilliseconds - liveAudioPosition.inMilliseconds) /
      1000.0;

  if (!isPlaying) {
    if (driftSec.abs() > 0.08 && preLockSeekAttempts < 1) {
      return VideoSyncLockDecision(
        action: VideoSyncLockAction.holdPausedFrame,
        seekTarget: _clampToTrackDuration(liveAudioPosition, trackDuration),
      );
    }
    return const VideoSyncLockDecision(
      action: VideoSyncLockAction.holdPausedFrame,
    );
  }

  // Case A: video landed slightly ahead -> hold paused and release when audio arrives.
  if (driftSec > 0.04 && driftSec <= 2.20) {
    final waitMs = ((driftSec * 1000.0) - 30.0).round().clamp(0, 2200);
    return VideoSyncLockDecision(
      action: VideoSyncLockAction.waitAndRelease,
      waitDuration: Duration(milliseconds: waitMs),
    );
  }

  // Case B: already inside tight lock window -> start immediately.
  if (driftSec >= -0.12 && driftSec <= 0.04) {
    return const VideoSyncLockDecision(action: VideoSyncLockAction.playNow);
  }

  // Case C: landed behind (< -0.12s) or far ahead (> 2.2s) -> exact seek-ahead retry.
  if (preLockSeekAttempts < maxPreLockSeekAttempts) {
    final target = _clampToTrackDuration(
      liveAudioPosition + const Duration(milliseconds: 700),
      trackDuration,
    );
    return VideoSyncLockDecision(
      action: VideoSyncLockAction.seekAheadAndRetry,
      seekTarget: target,
    );
  }

  // Cap retries on slow connections so playback always releases cleanly.
  return const VideoSyncLockDecision(action: VideoSyncLockAction.playNow);
}

/// Pure proportional post-lock drift-correction controller for [SyncedVideoViewport].
///
/// - User scrub (`|audioPos - prevAudioPos| > 1.5s`) -> immediate exact resync seek
///   (`audioPos + 650ms` when playing, `audioPos` when paused) with `rate = 1.0`.
/// - Paused or buffering -> `holdNormalRate` (`1.0x`).
/// - `|drift| <= 0.12s` -> `holdNormalRate` (`1.0x` deadband — zero rate churn).
/// - `0.12s < |drift| <= 1.40s` (or inside `4.5s` seek cooldown) -> proportional
///   rate catch-up `rate = clamp(1.0 - drift * 0.22, 0.85, 1.20)`.
/// - `|drift| > 1.40s` while not buffering and `>= 4.5s` since last seek -> re-enter
///   exact `hr-seek=yes` seek-ahead & release lock (`audioPos + 650ms`).
VideoSyncDecision computeVideoSyncDecision({
  required Duration audioPosition,
  required Duration videoPosition,
  required Duration? previousAudioPosition,
  required double currentRate,
  required bool isPlaying,
  required bool isBuffering,
  required Duration timeSinceLastSeek,
  Duration? trackDuration,
}) {
  if (previousAudioPosition != null) {
    final audioJumpMs = (audioPosition - previousAudioPosition).inMilliseconds
        .abs();
    if (audioJumpMs > 1500) {
      final lead = isPlaying
          ? const Duration(milliseconds: 650)
          : Duration.zero;
      return VideoSyncDecision(
        kind: VideoSyncActionKind.seek,
        rate: 1.0,
        seekTarget: _clampToTrackDuration(audioPosition + lead, trackDuration),
      );
    }
  }

  if (!isPlaying || isBuffering) {
    return const VideoSyncDecision(
      kind: VideoSyncActionKind.holdNormalRate,
      rate: 1.0,
    );
  }

  // Negative drift = video is behind audio; positive drift = video is ahead.
  final driftSec =
      (videoPosition.inMilliseconds - audioPosition.inMilliseconds) / 1000.0;
  final absDriftSec = driftSec.abs();

  if (absDriftSec > 1.40 &&
      timeSinceLastSeek >= const Duration(milliseconds: 4500)) {
    return VideoSyncDecision(
      kind: VideoSyncActionKind.seek,
      rate: 1.0,
      seekTarget: _clampToTrackDuration(
        audioPosition + const Duration(milliseconds: 650),
        trackDuration,
      ),
    );
  }

  if (absDriftSec <= 0.12) {
    return const VideoSyncDecision(
      kind: VideoSyncActionKind.holdNormalRate,
      rate: 1.0,
    );
  }

  final rawRate = (1.0 - driftSec * 0.22).clamp(0.85, 1.20);
  final targetRate = double.parse(rawRate.toStringAsFixed(3));
  return VideoSyncDecision(
    kind: VideoSyncActionKind.nudgeRate,
    rate: targetRate,
  );
}

final class SyncedVideoViewport extends StatefulWidget {
  const SyncedVideoViewport({
    super.key,
    required this.videoUrl,
    required this.httpHeaders,
    required this.playbackState,
    this.isPresented = true,
    this.borderRadius = 12,
    this.errorLabel = 'Video failed to load',
    this.retryLabel = 'Retry',
    this.onRetry,
    this.onReadyChanged,
    this.onErrorChanged,
    this.onDebugBuild,
  });

  final String videoUrl;
  final Map<String, String> httpHeaders;
  final PlaybackState playbackState;

  /// Whether this viewport is currently visible in Video mode (`true`) or
  /// prewarming silently in lockstep behind Song artwork (`false`).
  final bool isPresented;
  final double borderRadius;
  final String errorLabel;
  final String retryLabel;

  /// Optional callback invoked when the user presses Retry so callers can
  /// invalidate stale caches and resolve a fresh video stream URL before
  /// reopening `libmpv`.
  final Future<bool> Function()? onRetry;

  /// Invoked when the viewport transitions between loading and locked live video.
  final ValueChanged<bool>? onReadyChanged;

  /// Invoked when the viewport enters or clears a fatal pre-first-frame error state.
  final ValueChanged<bool>? onErrorChanged;

  /// Optional test hook invoked on every `build()` to verify position ticks do NOT rebuild video.
  final VoidCallback? onDebugBuild;

  @override
  State<SyncedVideoViewport> createState() => _SyncedVideoViewportState();
}

final class _SyncedVideoViewportState extends State<SyncedVideoViewport> {
  static const Duration _firstFrameTimeout = Duration(seconds: 15);
  static const Duration _syncInterval = Duration(milliseconds: 350);
  static const Duration _coverFadeDuration = Duration(milliseconds: 180);
  static const int _maxVideoRecoveryAttempts = 2;
  static const int _maxPreLockSeekAttempts = 2;
  static const int _maxMicroReleaseWaits = 5;

  mk.Player? _player;
  mk_video.VideoController? _controller;
  StreamSubscription<Duration>? _posSub;
  StreamSubscription<bool>? _bufferingSub;
  StreamSubscription<bool>? _completedSub;
  StreamSubscription<String>? _errorSub;
  StreamSubscription<mk.PlayerLog>? _logSub;
  StreamSubscription<int?>? _widthSub;
  StreamSubscription<int?>? _heightSub;
  StreamSubscription<mk.VideoParams>? _videoParamsSub;
  Timer? _timeoutTimer;
  Timer? _syncTimer;
  Timer? _recoveryTimer;
  Timer? _releaseTimer;
  Timer? _preLockSettleTimer;

  Duration _videoPosition = Duration.zero;
  Duration _lastReportedAudioPos = Duration.zero;
  DateTime _lastReportedAudioAt = DateTime.now();
  Duration? _lastRawAudioPosForScrub;
  bool _videoBuffering = true;
  int _videoWidth = 0;
  int _videoHeight = 0;
  double _currentRate = 1.0;
  bool _firstFrameRendered = false;
  bool _isSyncedLocked = false;
  bool _awaitingPreLockSeek = false;
  int _preLockSeekAttempts = 0;
  int _microReleaseWaits = 0;
  int _lockGeneration = 0;
  int _videoRecoveryAttempts = 0;
  DateTime _lastSeekAt = DateTime.fromMillisecondsSinceEpoch(0);
  String? _errorMessage;
  String? _lastMpvDiagnostic;
  bool _retryingStream = false;
  bool _disposed = false;
  bool _lastNotifiedReady = false;
  bool _lastNotifiedError = false;

  bool get _isRealFlutterBinding =>
      WidgetsBinding.instance is WidgetsFlutterBinding;

  bool get _isVideoVisible => _firstFrameRendered && _isSyncedLocked;

  bool get _hasBlockingError => _errorMessage != null && !_firstFrameRendered;

  void _notifyStatusCallbacks() {
    if (_disposed) return;
    final ready = _isVideoVisible;
    final hasError = _hasBlockingError;
    final readyChanged = ready != _lastNotifiedReady;
    final errorChanged = hasError != _lastNotifiedError;
    if (!readyChanged && !errorChanged) return;
    _lastNotifiedReady = ready;
    _lastNotifiedError = hasError;
    Future.microtask(() {
      if (_disposed || !mounted) return;
      if (readyChanged) widget.onReadyChanged?.call(ready);
      if (errorChanged) widget.onErrorChanged?.call(hasError);
    });
  }

  @override
  void initState() {
    super.initState();
    final snap = widget.playbackState.snapshot;
    _lastReportedAudioPos = snap.position;
    _lastReportedAudioAt = DateTime.now();
    _lastRawAudioPosForScrub = snap.position;
    widget.playbackState.addListener(_onPlaybackStateChanged);

    if (_isRealFlutterBinding) {
      _syncTimer = Timer.periodic(_syncInterval, (_) => _runPeriodicSync());
      unawaited(_initPlayer(widget.videoUrl, widget.httpHeaders));
    }
  }

  @override
  void didUpdateWidget(covariant SyncedVideoViewport oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (oldWidget.playbackState != widget.playbackState) {
      oldWidget.playbackState.removeListener(_onPlaybackStateChanged);
      widget.playbackState.addListener(_onPlaybackStateChanged);
      final snap = widget.playbackState.snapshot;
      _lastReportedAudioPos = snap.position;
      _lastReportedAudioAt = DateTime.now();
      _lastRawAudioPosForScrub = snap.position;
    }
    if (oldWidget.videoUrl != widget.videoUrl) {
      if (_isRealFlutterBinding) {
        unawaited(_reopenUrl(widget.videoUrl, widget.httpHeaders));
      }
    } else if (!oldWidget.isPresented && widget.isPresented) {
      if (_isRealFlutterBinding) {
        if (_hasBlockingError && !_retryingStream) {
          // Self-heal once if background prewarming hit a transient error.
          unawaited(_handleUserRetry());
        } else if (_isVideoVisible) {
          _runPeriodicSync();
        }
      }
    }
  }

  Duration _expectedAudioPosition(DateTime now) {
    final pb = widget.playbackState.snapshot;
    return computeInterpolatedAudioPosition(
      lastReportedPosition: _lastReportedAudioPos,
      lastReportedAt: _lastReportedAudioAt,
      now: now,
      isPlaying: pb.phase == PlaybackPhase.playing,
      trackDuration: pb.duration > Duration.zero ? pb.duration : null,
    );
  }

  Duration _currentVideoPosition() {
    final playerPos = _player?.state.position ?? Duration.zero;
    if (_videoPosition == Duration.zero && playerPos > Duration.zero) {
      _videoPosition = playerPos;
    }
    return _videoPosition;
  }

  void _cancelLockTimers() {
    _releaseTimer?.cancel();
    _releaseTimer = null;
    _preLockSettleTimer?.cancel();
    _preLockSettleTimer = null;
    _microReleaseWaits = 0;
  }

  void _armFirstFrameTimeout() {
    _timeoutTimer?.cancel();
    _timeoutTimer = Timer(_firstFrameTimeout, () {
      if (_disposed || !mounted || _firstFrameRendered) return;
      final stateW = _player?.state.width ?? 0;
      if (stateW > 0) {
        _markFirstFrameReady();
        return;
      }
      final safeHost = Uri.tryParse(widget.videoUrl)?.host;
      debugPrint(
        '[SyncedVideoViewport] First frame timed out after ${_firstFrameTimeout.inSeconds}s'
        '${safeHost != null && safeHost.isNotEmpty ? ' ($safeHost)' : ''}',
      );
      setState(() {
        _errorMessage =
            _errorMessage ??
            _lastMpvDiagnostic ??
            'Timeout waiting for video frames (${_firstFrameTimeout.inSeconds}s)';
      });
      _notifyStatusCallbacks();
    });
  }

  void _markFirstFrameReady() {
    if (_disposed || !mounted || _firstFrameRendered) return;
    _timeoutTimer?.cancel();
    _firstFrameRendered = true;
    _errorMessage = null;
    _notifyStatusCallbacks();
    // Let position/buffering settle briefly (60ms) if still zero on a mid-song start,
    // otherwise evaluate lock immediately.
    if (_videoBuffering) {
      _schedulePreLockSettleCheck(const Duration(milliseconds: 220));
    } else {
      _evaluateSyncLock();
    }
  }

  void _schedulePreLockSettleCheck(Duration delay) {
    _preLockSettleTimer?.cancel();
    final gen = _lockGeneration;
    _preLockSettleTimer = Timer(delay, () {
      _preLockSettleTimer = null;
      if (_disposed || !mounted || gen != _lockGeneration || _isSyncedLocked) {
        return;
      }
      _videoBuffering = _player?.state.buffering ?? false;
      _awaitingPreLockSeek = false;
      _evaluateSyncLock();
    });
  }

  void _completeSyncLock({required bool startPlayback}) {
    if (_disposed) return;
    _cancelLockTimers();
    _awaitingPreLockSeek = false;
    final player = _player;
    if (player != null) {
      _setRateIfNeeded(player, 1.0, force: true);
      if (startPlayback && !player.state.playing) {
        unawaited(player.play().catchError((_) {}));
      } else if (!startPlayback && player.state.playing) {
        unawaited(player.pause().catchError((_) {}));
      }
    }
    _lastSeekAt = DateTime.now();
    _lastRawAudioPosForScrub = widget.playbackState.snapshot.position;
    if (!_isSyncedLocked) {
      _isSyncedLocked = true;
      _notifyStatusCallbacks();
      if (mounted) {
        setState(() {});
      }
    }
  }

  void _evaluateSyncLock() {
    if (_disposed ||
        !mounted ||
        !_firstFrameRendered ||
        _isSyncedLocked ||
        _awaitingPreLockSeek ||
        _releaseTimer != null) {
      return;
    }
    final player = _player;
    if (player == null) return;

    // Wait until libmpv finishes demuxing/decoding the target segment.
    _videoBuffering = player.state.buffering;
    if (_videoBuffering && _preLockSettleTimer == null) {
      _schedulePreLockSettleCheck(const Duration(milliseconds: 250));
      return;
    }

    final pb = widget.playbackState.snapshot;
    final isPlaying = pb.phase == PlaybackPhase.playing;
    final now = DateTime.now();
    final liveAudioPos = _expectedAudioPosition(now);
    final videoPos = _currentVideoPosition();
    final trackDur = pb.duration > Duration.zero ? pb.duration : null;

    final decision = computeVideoSyncLockDecision(
      liveAudioPosition: liveAudioPos,
      videoPosition: videoPos,
      isPlaying: isPlaying,
      preLockSeekAttempts: _preLockSeekAttempts,
      maxPreLockSeekAttempts: _maxPreLockSeekAttempts,
      trackDuration: trackDur,
    );

    switch (decision.action) {
      case VideoSyncLockAction.waitAndRelease:
        if (player.state.playing) {
          unawaited(player.pause().catchError((_) {}));
        }
        _schedulePrecisionRelease(
          targetVideoPos: videoPos,
          delay: decision.waitDuration,
        );
      case VideoSyncLockAction.playNow:
        _completeSyncLock(startPlayback: true);
      case VideoSyncLockAction.seekAheadAndRetry:
        _preLockSeekAttempts++;
        _startPausedSeekAhead(decision.seekTarget ?? liveAudioPos);
      case VideoSyncLockAction.holdPausedFrame:
        if (player.state.playing) {
          unawaited(player.pause().catchError((_) {}));
        }
        if (decision.seekTarget != null) {
          _preLockSeekAttempts++;
          _startPausedSeekAhead(decision.seekTarget!);
        } else {
          _completeSyncLock(startPlayback: false);
        }
    }
  }

  void _schedulePrecisionRelease({
    required Duration targetVideoPos,
    required Duration delay,
  }) {
    _releaseTimer?.cancel();
    final gen = _lockGeneration;
    _releaseTimer = Timer(delay, () {
      _releaseTimer = null;
      if (_disposed || !mounted || gen != _lockGeneration || _isSyncedLocked) {
        return;
      }
      final pb = widget.playbackState.snapshot;
      final isPlaying = pb.phase == PlaybackPhase.playing;
      if (!isPlaying) {
        _completeSyncLock(startPlayback: false);
        return;
      }

      final liveAudioPos = _expectedAudioPosition(DateTime.now());
      final currentVideoPos = _currentVideoPosition();
      final effectiveVideoPos = currentVideoPos > Duration.zero
          ? currentVideoPos
          : targetVideoPos;
      final remainingMs =
          effectiveVideoPos.inMilliseconds - liveAudioPos.inMilliseconds;

      // Release as soon as liveAudioPos >= videoPos - 30ms (or after micro-wait cap).
      if (remainingMs <= 35 || _microReleaseWaits >= _maxMicroReleaseWaits) {
        _completeSyncLock(startPlayback: true);
        return;
      }

      if (remainingMs > 2400) {
        // Audio jumped backwards while waiting; re-evaluate full lock decision.
        _evaluateSyncLock();
        return;
      }

      _microReleaseWaits++;
      final microWaitMs = (remainingMs - 25).clamp(15, 300);
      _schedulePrecisionRelease(
        targetVideoPos: effectiveVideoPos,
        delay: Duration(milliseconds: microWaitMs),
      );
    });
  }

  void _startPausedSeekAhead(Duration target) {
    final player = _player;
    if (player == null || _disposed) return;

    _cancelLockTimers();
    _awaitingPreLockSeek = true;
    _lastSeekAt = DateTime.now();
    _setRateIfNeeded(player, 1.0, force: true);
    final gen = _lockGeneration;

    if (player.state.playing) {
      unawaited(player.pause().catchError((_) {}));
    }

    unawaited(
      player
          .seek(target)
          .then((_) {
            if (_disposed || !mounted || gen != _lockGeneration) return;
            // Allow mpv to decode the exact frame and publish updated position.
            _schedulePreLockSettleCheck(const Duration(milliseconds: 160));
          })
          .catchError((_) {
            if (_disposed || !mounted || gen != _lockGeneration) return;
            _awaitingPreLockSeek = false;
            _evaluateSyncLock();
          }),
    );
  }

  void _enterResyncHandshake(Duration target, {required bool resetAttempts}) {
    if (_disposed || _player == null) return;
    _lockGeneration++;
    _cancelLockTimers();
    if (resetAttempts) {
      _preLockSeekAttempts = 0;
    }
    _isSyncedLocked = false;
    _startPausedSeekAhead(target);
  }

  void _setRateIfNeeded(
    mk.Player player,
    double targetRate, {
    bool force = false,
  }) {
    final delta = (targetRate - _currentRate).abs();
    final returningToNormal =
        (targetRate - 1.0).abs() <= 0.005 && (_currentRate - 1.0).abs() > 0.005;
    if (!force && !returningToNormal && delta < 0.02) return;
    if ((targetRate - _currentRate).abs() <= 0.002) return;
    _currentRate = targetRate;
    unawaited(player.setRate(targetRate).catchError((_) {}));
  }

  Map<String, String> _sanitizeHeaders(Map<String, String> raw) {
    final clean = <String, String>{};
    for (final entry in raw.entries) {
      final k = entry.key.trim();
      final v = entry.value.trim();
      if (k.isNotEmpty && v.isNotEmpty) {
        clean[k] = v;
      }
    }
    return clean;
  }

  Future<void> _configureNativePlayer(
    mk.Player player,
    Map<String, String> cleanHeaders,
  ) async {
    final platform = player.platform;
    if (platform is! mk.NativePlayer) return;
    await platform.setProperty('tls-verify', 'no');
    await platform.setProperty('aid', 'no');
    await platform.setProperty('ytdl', 'no');

    // Empirically verified on bundled Windows libmpv-2.dll:
    // hwdec=no + multi-threaded CPU decode avoids d3d11va-copy GPU->CPU readback
    // stalls while keeping ANGLE D3D11 shared-texture presentation smooth (0 drops).
    await platform.setProperty('hwdec', 'no');
    await platform.setProperty('vd-lavc-threads', '0');

    // Balanced non-bursty HLS buffers so video does not saturate bandwidth or starve
    // primary audio; keep-open=yes prevents unloading texture / snapping to 0:00 on hiccup.
    // NOTE: Do NOT set multiple_requests=1 or reconnect_streamed=1 on HLS — empirically
    // verified to cause FFmpeg byte-0 reconnect loops & Invalid video timestamp stalls.
    await platform.setProperty('cache', 'yes');
    await platform.setProperty('cache-secs', '12');
    await platform.setProperty('demuxer-readahead-secs', '12');
    await platform.setProperty('demuxer-max-bytes', '32MiB');
    await platform.setProperty('demuxer-max-back-bytes', '8MiB');
    await platform.setProperty('demuxer-thread', 'yes');
    await platform.setProperty('keep-open', 'yes');

    // Exact frame seeks (`hr-seek=yes`) prevent 2-5s backwards keyframe snaps on mid-song switch & resync.
    await platform.setProperty('hr-seek', 'yes');
    await platform.setProperty('framedrop', 'vo');
    await platform.setProperty('untimed', 'no');
    await platform.setProperty('video-latency-hacks', 'no');

    final ua = cleanHeaders['User-Agent'] ?? cleanHeaders['user-agent'];
    if (ua != null && ua.isNotEmpty) {
      await platform.setProperty('user-agent', ua);
    }
  }

  Future<void> _initPlayer(String url, Map<String, String> headers) async {
    try {
      final cleanHeaders = _sanitizeHeaders(headers);
      final player = mk.Player(
        configuration: const mk.PlayerConfiguration(
          title: 'Sona Video',
          muted: true,
          logLevel: mk.MPVLogLevel.warn,
        ),
      );
      await _configureNativePlayer(player, cleanHeaders);
      await player.setVolume(0.0);

      // Attach VideoController BEFORE opening media and mount mk_video.Video
      // immediately so Windows initializes the native ANGLE texture without deadlock.
      final controller = mk_video.VideoController(
        player,
        configuration: const mk_video.VideoControllerConfiguration(
          enableHardwareAcceleration: true,
          hwdec: 'no',
        ),
      );
      if (_disposed) {
        await player.dispose();
        return;
      }

      _player = player;
      _controller = controller;
      _posSub = player.stream.position.listen((pos) {
        _videoPosition = pos;
        if (!_disposed &&
            _firstFrameRendered &&
            !_isSyncedLocked &&
            !_videoBuffering &&
            !_awaitingPreLockSeek &&
            _releaseTimer == null) {
          _evaluateSyncLock();
        }
      });
      _bufferingSub = player.stream.buffering.listen((b) {
        final wasBuffering = _videoBuffering;
        _videoBuffering = b;
        if (!b &&
            wasBuffering &&
            !_disposed &&
            _firstFrameRendered &&
            !_isSyncedLocked) {
          _awaitingPreLockSeek = false;
          _preLockSettleTimer?.cancel();
          _preLockSettleTimer = null;
          _evaluateSyncLock();
        }
      });
      _completedSub = player.stream.completed.listen((completed) {
        if (!completed || _disposed || !mounted) return;
        _maybeRecoverVideoSilently('premature EOF');
      });
      _widthSub = player.stream.width.listen((w) {
        _videoWidth = w ?? 0;
        if (_videoWidth > 0) {
          _markFirstFrameReady();
        }
      });
      _heightSub = player.stream.height.listen((h) {
        _videoHeight = h ?? 0;
        if (_videoWidth > 0 && _videoHeight > 0) {
          _markFirstFrameReady();
        }
      });
      _videoParamsSub = player.stream.videoParams.listen((params) {
        final w = params.w ?? params.dw ?? 0;
        final h = params.h ?? params.dh ?? 0;
        if (w > 0 && h > 0) {
          _videoWidth = w;
          _videoHeight = h;
          _markFirstFrameReady();
        }
      });
      _logSub = player.stream.log.listen((entry) {
        final lvl = entry.level.toLowerCase();
        if (lvl == 'error' || lvl == 'fatal') {
          final msg = '[${entry.prefix}] ${entry.text.trim()}';
          _lastMpvDiagnostic = msg;
          debugPrint('[SyncedVideoViewport] mpv $lvl: $msg');
        }
      });
      _errorSub = player.stream.error.listen((err) {
        if (_disposed || !mounted) return;
        final trimmed = err.trim();
        if (trimmed.isEmpty) return;
        debugPrint('[SyncedVideoViewport] mpv error: $trimmed');
        _lastMpvDiagnostic = trimmed;
        if (_firstFrameRendered) {
          _maybeRecoverVideoSilently(trimmed);
        } else {
          _timeoutTimer?.cancel();
          setState(() => _errorMessage = trimmed);
          _notifyStatusCallbacks();
        }
      });

      if (mounted) {
        setState(() {
          _firstFrameRendered = false;
          _isSyncedLocked = false;
          _awaitingPreLockSeek = false;
          _preLockSeekAttempts = 0;
          _videoBuffering = true;
          _videoWidth = 0;
          _videoHeight = 0;
          _errorMessage = null;
          _lastMpvDiagnostic = null;
        });
      }
      _notifyStatusCallbacks();

      // Let Flutter mount the Video widget in the tree before opening media.
      await Future<void>.delayed(Duration.zero);
      if (_disposed) return;

      unawaited(
        controller.waitUntilFirstFrameRendered
            .then((_) => _markFirstFrameReady())
            .catchError((_) {}),
      );

      _armFirstFrameTimeout();
      await _openCurrentMedia(url, cleanHeaders);
      if (!_disposed && (player.state.width ?? 0) > 0) {
        _markFirstFrameReady();
      }
    } catch (e) {
      debugPrint('[SyncedVideoViewport] init error: $e');
      if (!_disposed && mounted) {
        _timeoutTimer?.cancel();
        setState(() => _errorMessage = e.toString());
        _notifyStatusCallbacks();
      }
    }
  }

  Future<void> _reopenUrl(String url, Map<String, String> headers) async {
    if (_player == null) {
      await _initPlayer(url, headers);
      return;
    }
    final cleanHeaders = _sanitizeHeaders(headers);
    final snap = widget.playbackState.snapshot;
    _recoveryTimer?.cancel();
    _lockGeneration++;
    _cancelLockTimers();
    _videoRecoveryAttempts = 0;
    if (mounted) {
      setState(() {
        _firstFrameRendered = false;
        _isSyncedLocked = false;
        _awaitingPreLockSeek = false;
        _preLockSeekAttempts = 0;
        _videoBuffering = true;
        _videoPosition = Duration.zero;
        _videoWidth = 0;
        _videoHeight = 0;
        _currentRate = 1.0;
        _lastReportedAudioPos = snap.position;
        _lastReportedAudioAt = DateTime.now();
        _lastRawAudioPosForScrub = snap.position;
        _errorMessage = null;
        _lastMpvDiagnostic = null;
      });
    }
    _notifyStatusCallbacks();
    // Clear any retained last frame from keep-open=yes while keeping the warm
    // libmpv player and ANGLE VideoController alive across track changes.
    await _player!.stop().catchError((_) {});
    if (_disposed) return;
    await _configureNativePlayer(_player!, cleanHeaders);
    _armFirstFrameTimeout();
    await _openCurrentMedia(url, cleanHeaders);
    if (!_disposed && (_player?.state.width ?? 0) > 0) {
      _markFirstFrameReady();
    }
  }

  Future<void> _openCurrentMedia(
    String url,
    Map<String, String> cleanHeaders,
  ) async {
    final player = _player;
    if (player == null || _disposed) return;

    _lockGeneration++;
    _cancelLockTimers();
    _isSyncedLocked = false;
    _awaitingPreLockSeek = false;
    _preLockSeekAttempts = 0;
    _videoPosition = Duration.zero;

    final parsedUri = Uri.tryParse(url);
    final isLocalFile = parsedUri != null && parsedUri.isScheme('file');
    final mediaResource = isLocalFile ? parsedUri.toFilePath() : url;

    final pb = widget.playbackState.snapshot;
    final isPlaying = pb.phase == PlaybackPhase.playing;
    final liveAudioPos = _expectedAudioPosition(DateTime.now());
    final trackDur = pb.duration > Duration.zero ? pb.duration : null;
    final startOffset = isLocalFile
        ? _clampToTrackDuration(
            liveAudioPos +
                (isPlaying ? const Duration(milliseconds: 120) : Duration.zero),
            trackDur,
          )
        : computeVideoOpenStart(
            liveAudioPosition: liveAudioPos,
            isPlaying: isPlaying,
            trackDuration: trackDur,
          );
    final startProp = formatMpvStartProperty(startOffset);

    final platform = player.platform;
    if (platform is mk.NativePlayer) {
      await platform.setProperty('hr-seek', 'yes');
      await platform.setProperty('start', startProp);
    }

    // Strip User-Agent from per-media httpHeaders since _configureNativePlayer
    // already assigns it to mpv's dedicated `user-agent` property (avoids
    // duplicate User-Agent headers in FFmpeg/libmpv requests).
    Map<String, String>? extraHeaders;
    if (!isLocalFile && cleanHeaders.isNotEmpty) {
      final filtered = <String, String>{
        for (final entry in cleanHeaders.entries)
          if (entry.key.toLowerCase() != 'user-agent') entry.key: entry.value,
      };
      if (filtered.isNotEmpty) {
        extraHeaders = filtered;
      }
    }

    // Pass `start` on Media as well so media_kit's on_load hook applies it even
    // after an on_unload reset when reusing the same Player instance.
    await player.open(
      mk.Media(
        mediaResource,
        httpHeaders: extraHeaders,
        start: startOffset > Duration.zero ? startOffset : null,
      ),
      play: false,
    );
    await player.setVolume(0.0);
  }

  Future<void> _handleUserRetry() async {
    if (_disposed || _retryingStream) return;
    _retryingStream = true;
    final previousUrl = widget.videoUrl;
    if (mounted) {
      setState(() {
        _errorMessage = null;
        _lastMpvDiagnostic = null;
        _videoBuffering = true;
      });
    }
    _notifyStatusCallbacks();
    try {
      final retryCb = widget.onRetry;
      if (retryCb != null) {
        final refreshed = await retryCb();
        if (_disposed || !mounted) return;
        final liveUrl = widget.playbackState.snapshot.videoStreamUrl;
        // If PlaybackState supplied a new videoStreamUrl, the parent rebuild
        // mounts/reopens the fresh URL cleanly on the next frame.
        if (refreshed &&
            liveUrl != null &&
            liveUrl.isNotEmpty &&
            liveUrl != previousUrl) {
          return;
        }
      }
      if (_disposed || !mounted) return;
      await _reopenUrl(widget.videoUrl, widget.httpHeaders);
    } finally {
      _retryingStream = false;
    }
  }

  /// Silently recovers the secondary video player on a transient mid-track error
  /// or premature EOF without ever mutating, pausing, or rewinding primary audio.
  void _maybeRecoverVideoSilently(String reason) {
    if (_disposed || !mounted) return;
    final pb = widget.playbackState.snapshot;
    if (pb.phase != PlaybackPhase.playing) return;
    final remaining = pb.duration - _expectedAudioPosition(DateTime.now());
    if (pb.duration > Duration.zero &&
        remaining <= const Duration(seconds: 5)) {
      // Near natural end of track — hold last frame cleanly via keep-open=yes.
      return;
    }
    if (_videoRecoveryAttempts >= _maxVideoRecoveryAttempts) return;
    if (_recoveryTimer?.isActive ?? false) return;

    _videoRecoveryAttempts++;
    final delay = _videoRecoveryAttempts == 1
        ? const Duration(seconds: 1)
        : const Duration(milliseconds: 2500);
    debugPrint(
      '[SyncedVideoViewport] Scheduling silent video recovery '
      '($_videoRecoveryAttempts/$_maxVideoRecoveryAttempts) after $reason',
    );
    _recoveryTimer = Timer(delay, () {
      if (_disposed || !mounted || _player == null) return;
      final cleanHeaders = _sanitizeHeaders(widget.httpHeaders);
      unawaited(
        _openCurrentMedia(widget.videoUrl, cleanHeaders)
            .then((_) {
              if (!_disposed && mounted) {
                _schedulePreLockSettleCheck(const Duration(milliseconds: 200));
              }
            })
            .catchError((_) {}),
      );
    });
  }

  void _onPlaybackStateChanged() {
    if (_disposed) return;
    final pb = widget.playbackState.snapshot;
    final now = DateTime.now();

    // Ignore bogus 0:00 glitches emitted during brief audio buffering.
    if (pb.phase == PlaybackPhase.buffering &&
        pb.position == Duration.zero &&
        _lastReportedAudioPos > const Duration(seconds: 3)) {
      return;
    }

    final prevRaw = _lastRawAudioPosForScrub;
    if (pb.position != _lastReportedAudioPos) {
      _lastReportedAudioPos = pb.position;
      _lastReportedAudioAt = now;
    }
    _lastRawAudioPosForScrub = pb.position;

    final player = _player;
    if (player == null || !_firstFrameRendered) return;

    final shouldPlay = pb.phase == PlaybackPhase.playing;

    // Immediate seek-ahead handshake on explicit user scrub (> 1.5s sudden jump).
    if (prevRaw != null &&
        (pb.position - prevRaw).inMilliseconds.abs() > 1500) {
      final trackDur = pb.duration > Duration.zero ? pb.duration : null;
      final lead = shouldPlay
          ? const Duration(milliseconds: 650)
          : Duration.zero;
      final target = _clampToTrackDuration(pb.position + lead, trackDur);
      _enterResyncHandshake(target, resetAttempts: true);
      return;
    }

    // While running the initial/resync lock handshake, do not blindly unpause;
    // only react to pause transitions or resume-from-paused-lock.
    if (!_isSyncedLocked) {
      if (!shouldPlay && _releaseTimer != null) {
        _cancelLockTimers();
        if (player.state.playing) {
          unawaited(player.pause().catchError((_) {}));
        }
        _evaluateSyncLock();
      }
      return;
    }

    // Post-lock immediate play / pause state lockstep.
    if (shouldPlay && !player.state.playing) {
      // Re-evaluate lock briefly on resume in case video drifted while paused.
      final driftMs =
          (_currentVideoPosition().inMilliseconds - pb.position.inMilliseconds)
              .abs();
      if (driftMs > 250) {
        final trackDur = pb.duration > Duration.zero ? pb.duration : null;
        final target = _clampToTrackDuration(
          pb.position + const Duration(milliseconds: 650),
          trackDur,
        );
        _enterResyncHandshake(target, resetAttempts: true);
      } else {
        unawaited(player.play().catchError((_) {}));
      }
    } else if (!shouldPlay && player.state.playing) {
      _setRateIfNeeded(player, 1.0, force: true);
      unawaited(player.pause().catchError((_) {}));
    }
  }

  void _runPeriodicSync() {
    final player = _player;
    if (player == null || _disposed || !_firstFrameRendered) return;

    if (!_isSyncedLocked) {
      if (!_videoBuffering && !_awaitingPreLockSeek && _releaseTimer == null) {
        _evaluateSyncLock();
      }
      return;
    }

    final pb = widget.playbackState.snapshot;
    final shouldPlay = pb.phase == PlaybackPhase.playing;
    if (!shouldPlay) {
      _setRateIfNeeded(player, 1.0);
      return;
    }

    final now = DateTime.now();
    final expectedAudioPos = _expectedAudioPosition(now);
    final decision = computeVideoSyncDecision(
      audioPosition: expectedAudioPos,
      videoPosition: _currentVideoPosition(),
      previousAudioPosition: null,
      currentRate: _currentRate,
      isPlaying: shouldPlay,
      isBuffering: _videoBuffering,
      timeSinceLastSeek: now.difference(_lastSeekAt),
      trackDuration: pb.duration > Duration.zero ? pb.duration : null,
    );

    switch (decision.kind) {
      case VideoSyncActionKind.holdNormalRate:
        _setRateIfNeeded(player, 1.0);
      case VideoSyncActionKind.nudgeRate:
        _setRateIfNeeded(player, decision.rate);
      case VideoSyncActionKind.seek:
        if (decision.seekTarget != null) {
          _enterResyncHandshake(decision.seekTarget!, resetAttempts: true);
        }
    }
  }

  @override
  void dispose() {
    _disposed = true;
    _lockGeneration++;
    _timeoutTimer?.cancel();
    _syncTimer?.cancel();
    _recoveryTimer?.cancel();
    _cancelLockTimers();
    widget.playbackState.removeListener(_onPlaybackStateChanged);
    unawaited(_posSub?.cancel());
    unawaited(_bufferingSub?.cancel());
    unawaited(_completedSub?.cancel());
    unawaited(_errorSub?.cancel());
    unawaited(_logSub?.cancel());
    unawaited(_widthSub?.cancel());
    unawaited(_heightSub?.cancel());
    unawaited(_videoParamsSub?.cancel());
    final player = _player;
    _player = null;
    _controller = null;
    if (player != null) {
      unawaited(player.dispose());
    }
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    widget.onDebugBuild?.call();
    final controller = _controller;

    return RepaintBoundary(
      child: Container(
        decoration: BoxDecoration(
          color: Colors.black,
          borderRadius: BorderRadius.circular(widget.borderRadius),
          border: Border.all(color: AppColors.border, width: 1),
        ),
        clipBehavior: Clip.antiAlias,
        child: Stack(
          fit: StackFit.expand,
          children: [
            // ALWAYS keep Video mounted as soon as VideoController exists so Windows
            // initializes the native texture and delivers frames without deadlock.
            if (controller != null)
              mk_video.Video(
                controller: controller,
                controls: mk_video.NoVideoControls,
                fit: BoxFit.contain,
                fill: Colors.black,
              ),

            if (_errorMessage != null && !_firstFrameRendered)
              Container(
                color: Colors.black.withValues(alpha: 0.92),
                alignment: Alignment.center,
                padding: const EdgeInsets.all(20),
                child: Column(
                  mainAxisSize: MainAxisSize.min,
                  children: [
                    const Icon(
                      Icons.videocam_off_rounded,
                      size: 36,
                      color: AppColors.textMuted,
                    ),
                    const SizedBox(height: 10),
                    Text(
                      '${widget.errorLabel} · ${widget.retryLabel}',
                      textAlign: TextAlign.center,
                      style: const TextStyle(
                        fontSize: 14,
                        fontWeight: FontWeight.w600,
                        color: AppColors.textPrimary,
                      ),
                    ),
                    if (_errorMessage != null && _errorMessage!.isNotEmpty) ...[
                      const SizedBox(height: 6),
                      ConstrainedBox(
                        constraints: const BoxConstraints(maxWidth: 420),
                        child: Text(
                          _errorMessage!,
                          maxLines: 2,
                          overflow: TextOverflow.ellipsis,
                          textAlign: TextAlign.center,
                          style: const TextStyle(
                            fontSize: 11.5,
                            color: AppColors.textMuted,
                          ),
                        ),
                      ),
                    ],
                    const SizedBox(height: 12),
                    OutlinedButton.icon(
                      onPressed: () {
                        unawaited(_handleUserRetry());
                      },
                      icon: const Icon(Icons.refresh_rounded, size: 16),
                      label: Text(widget.retryLabel),
                    ),
                  ],
                ),
              )
            else
              IgnorePointer(
                child: AnimatedOpacity(
                  opacity: _isVideoVisible ? 0.0 : 1.0,
                  duration: _coverFadeDuration,
                  curve: Curves.easeOut,
                  child: ColoredBox(
                    color: Colors.black,
                    child: Center(
                      child: _isRealFlutterBinding
                          ? const BeatIndicator(color: Colors.white)
                          : const Icon(
                              Icons.ondemand_video_rounded,
                              size: 48,
                              color: AppColors.textMuted,
                            ),
                    ),
                  ),
                ),
              ),
          ],
        ),
      ),
    );
  }
}
