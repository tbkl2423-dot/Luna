/// Playback session state owning [AudioEngine], gapless preload, `af` DSP, and [PlaybackReporter]
/// (`CONTRACTS.md` §6.1).
///
/// Ownership: `lib/state/`. Foundation-only reactivity (`ChangeNotifier`).
library;

import 'dart:async';

import 'package:flutter/foundation.dart';
import 'package:ytmusic_client/core/analytics/analytics_tracker.dart';
import 'package:ytmusic_client/core/config/app_config.dart';
import 'package:ytmusic_client/core/innertube/playback_reporter.dart';
import 'package:ytmusic_client/core/innertube/playback_tracker.dart';
import 'package:ytmusic_client/core/playback/audio_engine.dart';
import 'package:ytmusic_client/core/playback/motor_con_apple.dart';
import 'package:ytmusic_client/core/playback/diagnostics_formatter.dart';
import 'package:ytmusic_client/core/playback/equalizer.dart';
import 'package:ytmusic_client/core/playback/loudness.dart';
import 'package:ytmusic_client/core/playback/queue_source.dart';
import 'package:ytmusic_client/core/scrobble/scrobble_coordinator.dart';
import 'package:ytmusic_client/state/commands.dart';
import 'package:ytmusic_client/state/models/models.dart';

final class PlaybackState extends ChangeNotifier {
  PlaybackState({
    required this._engine,
    required this._queueSource,
    required this._reporter,
    required this._config,
    this._playbackTracker,
    this._onVolumeChanged,
    this._resolveVideoStream,
    this.fadeDuration = const Duration(milliseconds: 150),
    this.fadeSteps = 10,
    this.bufferingStallTimeout = const Duration(seconds: 15),
  });

  // Screens that only need track/transport changes can skip mpv clock ticks.
  final _transport = ValueNotifier<int>(0);
  Listenable get transport => _transport;
  @override
  void notifyListeners() {
    if (!_disposed) _transport.value++;
    super.notifyListeners();
  }

  static const int _maxDiagnosticLogs = 80;
  static const int _maxPrematureEofRecoveries = 2;
  // media_kit forwards low-level FFmpeg socket diagnostics on errorStream
  // even when FFmpeg reconnects while the decoder still has buffered audio.
  static final _tcpTransferDiagnostic = RegExp(
    r'^tcp:\s+ffurl_(?:read|write) returned (?:0x[0-9a-f]+|-\d+)$',
    caseSensitive: false,
  );
  static const Duration _eqPreviewThrottle = Duration(milliseconds: 140);

  /// Pure check distinguishing an unexpected mid-track stream EOF from a real
  /// end-of-track completion.
  static bool isPrematureCompletion({
    required Duration position,
    required Duration duration,
  }) {
    return position > const Duration(seconds: 3) &&
        duration > const Duration(seconds: 15) &&
        (duration - position) > const Duration(seconds: 5);
  }

  final AudioEngine _engine;

  /// Luna: para saber si suena Sona o la app de Apple.
  AudioEngine get motor => _engine;
  final QueueSource _queueSource;
  final PlaybackReporter _reporter;
  final AppConfig _config;
  final PlaybackTracker? _playbackTracker;
  final Future<({String url, Map<String, String> headers})?> Function(
    String videoId, {
    bool isCounterpart,
    bool forceRefresh,
  })?
  _resolveVideoStream;
  final Duration fadeDuration;
  final int fadeSteps;
  final Duration bufferingStallTimeout;

  final List<StreamSubscription<dynamic>> _subs = [];
  final List<String> _diagnosticLogs = [];
  bool _engineInitialized = false;
  bool _disposed = false;

  PlaybackSnapshot _snapshot = PlaybackSnapshot.initial;
  StreamInfo? _lastResolvedStream;
  CommandResult? _lastResult;

  Track? Function()? _peekNextTrack;
  Track? Function()? _peekCurrentTrack;
  List<Track> Function({int maxCount})? _peekUpcomingTracks;
  QueueItem? Function()? _onGaplessAdvance;
  Future<void> Function()? _onNaturalTrackComplete;
  AnalyticsTracker? _analyticsTracker;
  ScrobbleCoordinator? _scrobbleCoordinator;

  String? _preloadedNextVideoId;
  bool _preloadingNext = false;
  int _preloadGeneration = 0;
  bool _retriedExpiredUrl = false;
  bool _attemptedStallRecovery = false;
  bool _recoveringDeviceError = false;
  bool _recoveringPrematureEof = false;
  int _prematureEofRecoveries = 0;
  Duration _lastNonZeroPosition = Duration.zero;
  Duration _watchdogAnchorPosition = Duration.zero;
  Timer? _bufferingWatchdog;
  int _openGeneration = 0;
  bool _openFailedInGeneration = false;
  double _lastNonZeroVolume = 0.5;
  double _logicalVolume = 1.0;
  double _currentEngineVolume = 1.0;
  bool _smoothPauseFadeEnabled = true;

  /// La app de Apple usa el volumen de Windows: bajarlo para pausar la dejaria muda.
  bool get _seDesvanece {
    final m = _engine;
    return _smoothPauseFadeEnabled && !(m is MotorConApple && m.enApp);
  }

  bool _engineVolumeMutedForFade = false;
  bool _fadingToPause = false;
  int _fadeGeneration = 0;
  Timer? _fadeTimer;
  Completer<bool>? _activeFadeCompleter;
  Timer? _eqPreviewTimer;
  EqualizerSettings? _pendingPreviewEq;
  DateTime _lastEqAppliedAt = DateTime.fromMillisecondsSinceEpoch(0);

  PlaybackSnapshot get snapshot => _snapshot;
  bool get smoothPauseFadeEnabled => _smoothPauseFadeEnabled;
  bool get hasVideo => _snapshot.hasVideo;
  String? get videoStreamUrl => _snapshot.videoStreamUrl;
  Map<String, String> get videoHttpHeaders => _snapshot.videoHttpHeaders;
  Map<String, String> get videoStreamHeaders => _snapshot.videoHttpHeaders;
  bool get isMuted => _snapshot.volume <= 0.001;
  StreamInfo? get lastResolvedStream => _lastResolvedStream;
  ReportingStatus get reportingStatus => _reporter.status;
  List<AudioDevice> get currentAudioDevices => _engine.currentAudioDevices;
  String get phaseLabel =>
      'Phase 2 (mpv AudioEngine, gapless queue, 10-band EQ + loudness af, gated PlaybackReporter)';
  CommandResult? get lastResult => _lastResult;

  Stream<List<AudioDevice>> audioDevices() => _engine.audioDevices();

  void attachQueueHooks({
    required Track? Function() peekNextTrack,
    required QueueItem? Function() onGaplessAdvance,
    required Future<void> Function() onNaturalTrackComplete,
    Track? Function()? peekCurrentTrack,
    List<Track> Function({int maxCount})? peekUpcomingTracks,
  }) {
    _peekNextTrack = peekNextTrack;
    _onGaplessAdvance = onGaplessAdvance;
    _onNaturalTrackComplete = onNaturalTrackComplete;
    _peekCurrentTrack = peekCurrentTrack;
    _peekUpcomingTracks = peekUpcomingTracks;
  }

  void attachAnalyticsTracker(AnalyticsTracker tracker) {
    _analyticsTracker = tracker;
  }

  void attachScrobbleCoordinator(ScrobbleCoordinator coordinator) {
    _scrobbleCoordinator = coordinator;
  }

  Future<void> flushAnalytics({bool isShutdown = false}) async {
    await _analyticsTracker?.flush(isShutdown: isShutdown);
  }

  Future<void>? _initEngineFuture;

  Future<void> initEngine() async {
    if (_engineInitialized || _disposed) {
      return;
    }
    final pending = _initEngineFuture;
    if (pending != null) {
      await pending;
      return;
    }
    final future = () async {
      await _engine.initialize();
      if (_disposed) return;
      _wireEngineStreams();
      _engineInitialized = true;
      _appendDiagnosticLogs(_engine.recentLogs);
      _logicalVolume = _engine.volume;
      _currentEngineVolume = _engine.volume;
      _engineVolumeMutedForFade = false;
      _snapshot = _snapshot.copyWith(
        engineInstanceId: _engine.instanceId,
        audioDeviceId: _engine.selectedAudioDeviceId,
        activeAudioFilter: _engine.activeAudioFilter,
        volume: _logicalVolume,
        diagnosticLogs: List<String>.unmodifiable(_diagnosticLogs),
      );
      notifyListeners();
    }();
    _initEngineFuture = future;
    try {
      await future;
    } finally {
      if (identical(_initEngineFuture, future)) {
        _initEngineFuture = null;
      }
    }
  }

  void _wireEngineStreams() {
    _subs.addAll([
      _engine.playingStream.listen((playing) {
        if (_disposed) return;
        // Ignore stale playing=true ticks while a smooth fade-out to pause is
        // in progress so the UI does not bounce back to playing mid-ramp.
        if (_fadingToPause && playing) {
          return;
        }
        final currentPhase = _snapshot.phase;
        // Never allow stale/asynchronous playing=true events to clobber an active error,
        // stop, or in-flight stream resolution.
        if (currentPhase == PlaybackPhase.resolving ||
            currentPhase == PlaybackPhase.stopped ||
            currentPhase == PlaybackPhase.error ||
            _openFailedInGeneration) {
          return;
        }
        final nextPhase = playing
            ? PlaybackPhase.playing
            : (_snapshot.track != null
                  ? PlaybackPhase.paused
                  : PlaybackPhase.idle);
        if (nextPhase != _snapshot.phase) {
          _snapshot = _snapshot.copyWith(phase: nextPhase);
          if (nextPhase != PlaybackPhase.buffering) {
            _cancelBufferingWatchdog();
          }
          unawaited(
            _analyticsTracker?.onPlaybackStateChanged(
              playing: nextPhase == PlaybackPhase.playing,
              buffering: nextPhase == PlaybackPhase.buffering,
              position: _snapshot.position,
            ),
          );
          _scrobbleCoordinator?.onPlaybackStateChanged(
            playing: nextPhase == PlaybackPhase.playing,
            buffering: nextPhase == PlaybackPhase.buffering,
          );
          notifyListeners();
        }
      }),
      _engine.bufferingStream.listen((buffering) {
        if (_disposed) return;
        if (_snapshot.phase == PlaybackPhase.error || _openFailedInGeneration) {
          return;
        }
        if (buffering && _snapshot.phase == PlaybackPhase.playing) {
          _snapshot = _snapshot.copyWith(phase: PlaybackPhase.buffering);
          _armBufferingWatchdog();
          unawaited(
            _analyticsTracker?.onPlaybackStateChanged(
              playing: false,
              buffering: true,
              position: _snapshot.position,
            ),
          );
          _scrobbleCoordinator?.onPlaybackStateChanged(
            playing: false,
            buffering: true,
          );
          notifyListeners();
        } else if (!buffering && _snapshot.phase == PlaybackPhase.buffering) {
          _cancelBufferingWatchdog();
          _snapshot = _snapshot.copyWith(phase: PlaybackPhase.playing);
          unawaited(
            _analyticsTracker?.onPlaybackStateChanged(
              playing: true,
              buffering: false,
              position: _snapshot.position,
            ),
          );
          _scrobbleCoordinator?.onPlaybackStateChanged(
            playing: true,
            buffering: false,
          );
          notifyListeners();
        }
      }),
      _engine.positionStream.listen((position) {
        if (_disposed) return;
        // Guard against transient 0:00 resets emitted by libmpv during buffering/EOF
        // while a track is actively mid-song.
        if (position == Duration.zero &&
            _lastNonZeroPosition > const Duration(seconds: 3) &&
            (_snapshot.phase == PlaybackPhase.buffering ||
                _recoveringPrematureEof)) {
          return;
        }
        if (position > Duration.zero) {
          _lastNonZeroPosition = position;
        }
        if (position > _watchdogAnchorPosition) {
          _cancelBufferingWatchdog();
          _attemptedStallRecovery = false;
        }
        _snapshot = _snapshot.copyWith(position: position);
        super.notifyListeners();
        final isPlaying = _snapshot.phase == PlaybackPhase.playing;
        unawaited(_reporter.onPositionTick(position, playing: isPlaying));
        unawaited(
          _playbackTracker?.onPositionTick(position, playing: isPlaying),
        );
        unawaited(_analyticsTracker?.onPositionUpdate(position));
        _scrobbleCoordinator?.onPositionUpdate();
        if (isPlaying) {
          _maybePreloadNextTrack();
        }
      }),
      _engine.durationStream.listen((duration) {
        if (_disposed) return;
        if (duration > Duration.zero && duration != _snapshot.duration) {
          _snapshot = _snapshot.copyWith(duration: duration);
          _playbackTracker?.updateTrackDuration(duration);
          _analyticsTracker?.updateTrackDuration(duration);
          _scrobbleCoordinator?.updateTrackDuration(duration);
          notifyListeners();
        }
      }),
      _engine.bufferedStream.listen((buffered) {
        if (_disposed) return;
        if (buffered != _snapshot.bufferedPosition) {
          _snapshot = _snapshot.copyWith(bufferedPosition: buffered);
          super.notifyListeners();
        }
      }),
      _engine.trackChangedStream.listen((transition) {
        if (_disposed || !transition.gapless) return;
        unawaited(_handleGaplessTransition());
      }),
      _engine.completedStream.listen((_) {
        if (_disposed) return;
        unawaited(_handleNaturalTrackCompleted());
      }),
      _engine.errorStream.listen((message) {
        if (_disposed) return;
        unawaited(_handleEngineError(message));
      }),
      _engine.logStream.listen((line) {
        if (_disposed) return;
        _appendDiagnosticLog(line);
        _snapshot = _snapshot.copyWith(
          diagnosticLogs: List<String>.unmodifiable(_diagnosticLogs),
        );
        notifyListeners();
      }),
      _engine.audioDevices().listen((_) {
        if (_disposed) return;
        notifyListeners();
      }),
    ]);
  }

  /// Resolves `StreamInfo` via `QueueSource` (TTL-aware) and opens it in `AudioEngine`.
  ///
  /// When [track] is already prefetched as the next item in `AudioEngine`'s native
  /// playlist, switches immediately via [AudioEngine.advanceToPreloaded] with zero
  /// network resolution or re-buffering delay.
  Future<CommandResult> play(
    Track track, {
    required QueueOrigin origin,
    Duration? startPosition,
    bool explicitSkip = false,
  }) async {
    await initEngine();

    final prevPos = _snapshot.position;
    if (_snapshot.track != null) {
      // Never block the next track's startup on previous-track HTTP watchtime pings.
      unawaited(_reporter.onTrackEnd(prevPos));
      unawaited(_playbackTracker?.finishSession(prevPos));
    }
    if (_analyticsTracker?.hasActiveSession ?? false) {
      unawaited(_analyticsTracker!.onStop(explicitSkip: explicitSkip));
    }

    final gen = ++_openGeneration;
    _preloadGeneration++;
    _cancelBufferingWatchdog();
    await _cancelActiveFade(restoreEngineVolume: true);
    if (_disposed || gen != _openGeneration) {
      return const CommandFailure(InvalidState('Playback request superseded.'));
    }
    _openFailedInGeneration = false;
    _retriedExpiredUrl = false;
    _attemptedStallRecovery = false;
    _recoveringPrematureEof = false;
    _prematureEofRecoveries = 0;
    _lastNonZeroPosition = startPosition ?? Duration.zero;

    // Fast path: target track is already prefetched in libmpv's native playlist queue!
    final wantsStartAtZero =
        startPosition == null || startPosition == Duration.zero;
    final preloadedStream =
        wantsStartAtZero && _preloadedNextVideoId == track.videoId
        ? _queueSource.peekValid(track.videoId)
        : null;
    final preloadedPreferred = preloadedStream?.preferredFormat;
    _preloadedNextVideoId = null;

    if (preloadedStream != null && preloadedPreferred != null) {
      final advanced = await _engine.advanceToPreloaded(
        expectedUri: Uri.parse(preloadedPreferred.url),
      );
      if (advanced &&
          !_disposed &&
          gen == _openGeneration &&
          !_openFailedInGeneration) {
        _queueSource.takeValidStaged(track.videoId);
        _lastResolvedStream = preloadedStream;
        _appendDiagnosticLogs(preloadedStream.resolutionLogs);

        final trimDb = _computeTrimDb(preloadedStream);
        final af = bandsToAf(_snapshot.equalizer, loudnessTrimDb: trimDb);
        await Future.wait<void>([
          _engine.setLoudnessTrimDb(trimDb),
          _engine.setAudioFilter(af),
        ]);
        if (_disposed || gen != _openGeneration) {
          return CommandSuccess<StreamInfo>(preloadedStream);
        }

        final pairedId = _pairedCounterpartVideoId(track);
        final isExplicitAtv = track.videoType == 'MUSIC_VIDEO_TYPE_ATV';
        final useDirectStreamVideo =
            (preloadedStream.origin == StreamOrigin.download &&
                preloadedStream.hasVideo) ||
            (pairedId == null && !isExplicitAtv && preloadedStream.hasVideo);

        _snapshot = _snapshot.copyWith(
          phase: PlaybackPhase.playing,
          track: track,
          position: Duration.zero,
          duration: track.duration,
          bufferedPosition: Duration.zero,
          appliedVolumeTrimDb: trimDb,
          activeAudioFilter: af,
          engineInstanceId: _engine.instanceId,
          resolvedByClient: preloadedStream.resolvedByClient,
          diagnosticLogs: List<String>.unmodifiable(_diagnosticLogs),
          isOffline: preloadedStream.origin != StreamOrigin.stream,
          clearFailure: true,
          videoStreamUrl: useDirectStreamVideo
              ? preloadedStream.videoStreamUrl
              : null,
          videoHttpHeaders: useDirectStreamVideo
              ? preloadedStream.videoHttpHeaders
              : const {},
          clearVideoStream: !useDirectStreamVideo,
        );

        final secondaryTarget = _secondaryVideoTarget(track, preloadedStream);
        if (secondaryTarget != null) {
          unawaited(
            _resolveVideoInBackground(
              videoId: secondaryTarget.videoId,
              isCounterpart: secondaryTarget.isCounterpart,
              generation: gen,
            ),
          );
        }

        unawaited(
          _reporter.onTrackStart(
            track: track,
            streamInfo: preloadedStream,
            startPosition: Duration.zero,
          ),
        );
        _playbackTracker?.startSession(
          track: track,
          streamInfo: preloadedStream,
          startPosition: Duration.zero,
        );
        unawaited(
          _analyticsTracker?.onTrackStart(
            track,
            origin: origin,
            offline: preloadedStream.origin != StreamOrigin.stream,
            loudnessDb:
                preloadedStream.preferredFormat?.loudnessDb ??
                preloadedStream.loudness.trackLoudnessDb,
            startPosition: Duration.zero,
            isPlaying: true,
            isBuffering: false,
          ),
        );
        _scrobbleCoordinator?.onTrackStart(
          track,
          isPlaying: true,
          isBuffering: false,
        );

        final result = CommandSuccess<StreamInfo>(preloadedStream);
        _lastResult = result;
        notifyListeners();
        _maybePreloadNextTrack();
        return result;
      }
      if (_disposed || gen != _openGeneration) {
        return const CommandFailure(
          InvalidState('Playback request superseded.'),
        );
      }
    }

    final hasWarmStream = _queueSource.peekValid(track.videoId) != null;
    _snapshot = _snapshot.copyWith(
      phase: hasWarmStream ? PlaybackPhase.buffering : PlaybackPhase.resolving,
      track: track,
      position: startPosition ?? Duration.zero,
      duration: track.duration,
      bufferedPosition: Duration.zero,
      clearResolvedByClient: true,
      clearFailure: true,
      clearVideoStream: true,
    );
    notifyListeners();

    try {
      final stream = await _queueSource.resolveForPlay(track);
      if (_disposed || gen != _openGeneration) {
        return const CommandFailure(
          InvalidState('Playback request superseded.'),
        );
      }
      final preferred = stream.preferredFormat;
      if (preferred == null) {
        throw const InvalidState('No playable audio format found.');
      }

      _lastResolvedStream = stream;
      _appendDiagnosticLogs(stream.resolutionLogs);

      final trimDb = _computeTrimDb(stream);
      final af = bandsToAf(_snapshot.equalizer, loudnessTrimDb: trimDb);
      await Future.wait<void>([
        _engine.setLoudnessTrimDb(trimDb),
        _engine.setAudioFilter(af),
      ]);
      if (_disposed || gen != _openGeneration) {
        return const CommandFailure(
          InvalidState('Playback request superseded.'),
        );
      }

      // Enforce strict hasVideo rules:
      // 1. If a paired counterpartVideoId exists, resolve THAT video (never ATV track's static art).
      // 2. If track is MUSIC_VIDEO_TYPE_ATV with NO counterpart, hasVideo MUST stay false.
      // 3. Otherwise use stream's verified widescreen/OMV/UGC video stream if present.
      final pairedId = _pairedCounterpartVideoId(track);
      final isExplicitAtv = track.videoType == 'MUSIC_VIDEO_TYPE_ATV';
      final useDirectStreamVideo =
          (stream.origin == StreamOrigin.download && stream.hasVideo) ||
          (pairedId == null && !isExplicitAtv && stream.hasVideo);

      // Transition to buffering before open() so an async error emitted during open()
      // can set PlaybackPhase.error without being clobbered back to playing.
      _snapshot = _snapshot.copyWith(
        phase: PlaybackPhase.buffering,
        track: track,
        appliedVolumeTrimDb: trimDb,
        activeAudioFilter: af,
        engineInstanceId: _engine.instanceId,
        resolvedByClient: stream.resolvedByClient,
        diagnosticLogs: List<String>.unmodifiable(_diagnosticLogs),
        isOffline: stream.origin != StreamOrigin.stream,
        clearFailure: true,
        videoStreamUrl: useDirectStreamVideo ? stream.videoStreamUrl : null,
        videoHttpHeaders: useDirectStreamVideo
            ? stream.videoHttpHeaders
            : const {},
        clearVideoStream: !useDirectStreamVideo,
      );

      final secondaryTarget = _secondaryVideoTarget(track, stream);
      if (secondaryTarget != null) {
        unawaited(
          _resolveVideoInBackground(
            videoId: secondaryTarget.videoId,
            isCounterpart: secondaryTarget.isCounterpart,
            generation: gen,
          ),
        );
      }
      notifyListeners();

      await _engine.open(
        Uri.parse(preferred.url),
        httpHeaders: _headersForStream(stream),
        startPosition: startPosition,
        autoPlay: true,
      );

      if (_disposed || gen != _openGeneration) {
        return const CommandFailure(
          InvalidState('Playback request superseded.'),
        );
      }

      // If an engine error already fired during open(), preserve PlaybackPhase.error.
      if (_openFailedInGeneration || _snapshot.phase == PlaybackPhase.error) {
        final failure =
            _snapshot.lastFailure ??
            const EngineFailure('Audio engine failed to open stream.');
        final result = CommandFailure(failure);
        _lastResult = result;
        notifyListeners();
        return result;
      }

      final preservedVideoUrl = useDirectStreamVideo
          ? stream.videoStreamUrl
          : _snapshot.videoStreamUrl;
      final preservedVideoHeaders = useDirectStreamVideo
          ? stream.videoHttpHeaders
          : _snapshot.videoHttpHeaders;

      _snapshot = _snapshot.copyWith(
        phase: PlaybackPhase.playing,
        track: track,
        appliedVolumeTrimDb: trimDb,
        activeAudioFilter: af,
        engineInstanceId: _engine.instanceId,
        resolvedByClient: stream.resolvedByClient,
        diagnosticLogs: List<String>.unmodifiable(_diagnosticLogs),
        isOffline: stream.origin != StreamOrigin.stream,
        clearFailure: true,
        videoStreamUrl: preservedVideoUrl,
        videoHttpHeaders: preservedVideoHeaders,
        clearVideoStream: preservedVideoUrl == null,
      );

      unawaited(
        _reporter.onTrackStart(
          track: track,
          streamInfo: stream,
          startPosition: startPosition ?? Duration.zero,
        ),
      );
      _playbackTracker?.startSession(
        track: track,
        streamInfo: stream,
        startPosition: startPosition ?? Duration.zero,
      );
      unawaited(
        _analyticsTracker?.onTrackStart(
          track,
          origin: origin,
          offline: stream.origin != StreamOrigin.stream,
          loudnessDb:
              stream.preferredFormat?.loudnessDb ??
              stream.loudness.trackLoudnessDb,
          startPosition: startPosition ?? Duration.zero,
          isPlaying: true,
          isBuffering: false,
        ),
      );
      _scrobbleCoordinator?.onTrackStart(
        track,
        isPlaying: true,
        isBuffering: false,
      );

      final result = CommandSuccess<StreamInfo>(stream);
      _lastResult = result;
      notifyListeners();
      _maybePreloadNextTrack();
      return result;
    } catch (e) {
      _cancelBufferingWatchdog();
      final failure = e is AppFailure ? e : mapInnerTubeException(e);
      _lastResolvedStream = null;
      _openFailedInGeneration = true;
      _appendDiagnosticLog(
        '[resolve:error] ${failure.runtimeType}: ${e.toString()}',
      );
      _snapshot = _snapshot.copyWith(
        phase: PlaybackPhase.error,
        lastFailure: failure,
        diagnosticLogs: List<String>.unmodifiable(_diagnosticLogs),
      );
      final result = CommandFailure(failure);
      _lastResult = result;
      notifyListeners();
      return result;
    }
  }

  Future<CommandResult> playTrack(
    Track track, {
    QueueOrigin origin = QueueOrigin.unknown,
  }) => play(track, origin: origin);

  Future<CommandResult> playByVideoId(String videoId) async {
    final cleanId = videoId.trim();
    if (cleanId.isEmpty) {
      const result = CommandFailure(InvalidState('videoId must not be empty.'));
      _lastResult = result;
      notifyListeners();
      return result;
    }
    return play(
      Track(videoId: cleanId, title: 'Video $cleanId'),
      origin: QueueOrigin.unknown,
    );
  }

  /// Phase 1 compatibility helper: resolves `StreamInfo` without starting audio playback.
  Future<CommandResult> resolveStreamPreview(Track track) async {
    final gen = ++_openGeneration;
    _snapshot = _snapshot.copyWith(
      phase: PlaybackPhase.resolving,
      track: track,
      duration: track.duration,
      clearResolvedByClient: true,
      clearFailure: true,
    );
    notifyListeners();

    try {
      final stream = await _queueSource.resolveForPlay(track);
      final trimDb = _computeTrimDb(stream);
      final af = bandsToAf(_snapshot.equalizer, loudnessTrimDb: trimDb);
      final pairedId = _pairedCounterpartVideoId(track);
      final isExplicitAtv = track.videoType == 'MUSIC_VIDEO_TYPE_ATV';
      final useDirectStreamVideo =
          (stream.origin == StreamOrigin.download && stream.hasVideo) ||
          (pairedId == null && !isExplicitAtv && stream.hasVideo);

      _lastResolvedStream = stream;
      _appendDiagnosticLogs(stream.resolutionLogs);
      _snapshot = _snapshot.copyWith(
        phase: PlaybackPhase.idle,
        track: track,
        appliedVolumeTrimDb: trimDb,
        activeAudioFilter: af,
        resolvedByClient: stream.resolvedByClient,
        diagnosticLogs: List<String>.unmodifiable(_diagnosticLogs),
        isOffline: stream.origin != StreamOrigin.stream,
        clearFailure: true,
        videoStreamUrl: useDirectStreamVideo ? stream.videoStreamUrl : null,
        videoHttpHeaders: useDirectStreamVideo
            ? stream.videoHttpHeaders
            : const {},
        clearVideoStream: !useDirectStreamVideo,
      );

      final secondaryTarget = _secondaryVideoTarget(track, stream);
      if (secondaryTarget != null) {
        unawaited(
          _resolveVideoInBackground(
            videoId: secondaryTarget.videoId,
            isCounterpart: secondaryTarget.isCounterpart,
            generation: gen,
          ),
        );
      }
      final result = CommandSuccess<StreamInfo>(stream);
      _lastResult = result;
      notifyListeners();
      return result;
    } catch (e) {
      final failure = mapInnerTubeException(e);
      _lastResolvedStream = null;
      _appendDiagnosticLog(
        '[resolve:error] ${failure.runtimeType}: ${failure.userMessage}',
      );
      _snapshot = _snapshot.copyWith(
        phase: PlaybackPhase.error,
        lastFailure: failure,
        diagnosticLogs: List<String>.unmodifiable(_diagnosticLogs),
      );
      final result = CommandFailure(failure);
      _lastResult = result;
      notifyListeners();
      return result;
    }
  }

  Future<CommandResult> resolveStreamByVideoId(String videoId) async {
    final cleanId = videoId.trim();
    if (cleanId.isEmpty) {
      const result = CommandFailure(InvalidState('videoId must not be empty.'));
      _lastResult = result;
      notifyListeners();
      return result;
    }
    return resolveStreamPreview(
      Track(videoId: cleanId, title: 'Video $cleanId'),
    );
  }

  void setSmoothPauseFadeEnabled(bool enabled) {
    if (_smoothPauseFadeEnabled == enabled) return;
    _smoothPauseFadeEnabled = enabled;
    if (!enabled && _fadeTimer != null) {
      unawaited(
        _cancelActiveFade(
          restoreEngineVolume: _snapshot.phase == PlaybackPhase.playing,
        ),
      );
    }
  }

  Future<void> _cancelActiveFade({bool restoreEngineVolume = false}) async {
    _fadeGeneration++;
    _fadingToPause = false;
    final timer = _fadeTimer;
    _fadeTimer = null;
    timer?.cancel();
    final completer = _activeFadeCompleter;
    _activeFadeCompleter = null;
    if (completer != null && !completer.isCompleted) {
      completer.complete(false);
    }
    if (restoreEngineVolume &&
        !_disposed &&
        (_engineVolumeMutedForFade ||
            (_currentEngineVolume - _logicalVolume).abs() > 0.001)) {
      _engineVolumeMutedForFade = false;
      _currentEngineVolume = _logicalVolume;
      try {
        await _engine.setVolume(_logicalVolume);
      } catch (_) {
        // Non-fatal transient engine volume restore failure.
      }
    }
  }

  Future<bool> _runVolumeFade({
    required double fromVolume,
    required double toVolume,
    required int generation,
    required bool followLogicalTarget,
  }) {
    final steps = fadeSteps <= 0 ? 1 : fadeSteps;
    final totalMs = fadeDuration.inMilliseconds;
    if (totalMs <= 0) {
      return Future<bool>.value(!_disposed && generation == _fadeGeneration);
    }
    final stepMs = (totalMs / steps).round().clamp(1, 50);
    final completer = Completer<bool>();
    _activeFadeCompleter = completer;

    var step = 0;
    _fadeTimer = Timer.periodic(Duration(milliseconds: stepMs), (timer) {
      if (_disposed || generation != _fadeGeneration) {
        timer.cancel();
        if (identical(_fadeTimer, timer)) _fadeTimer = null;
        if (!completer.isCompleted) completer.complete(false);
        return;
      }
      step++;
      final target = followLogicalTarget ? _logicalVolume : toVolume;
      final t = (step / steps).clamp(0.0, 1.0);
      final value = (fromVolume + (target - fromVolume) * t)
          .clamp(0.0, 1.0)
          .toDouble();
      _currentEngineVolume = value;
      unawaited(_engine.setVolume(value).catchError((_) {}));
      if (step >= steps) {
        timer.cancel();
        if (identical(_fadeTimer, timer)) _fadeTimer = null;
        if (identical(_activeFadeCompleter, completer)) {
          _activeFadeCompleter = null;
        }
        if (!completer.isCompleted) completer.complete(true);
      }
    });

    return completer.future;
  }

  Future<CommandResult> pause() async {
    try {
      final shouldFade =
          _seDesvanece &&
          _logicalVolume > 0.001 &&
          (_snapshot.phase == PlaybackPhase.playing ||
              _snapshot.phase == PlaybackPhase.buffering);

      await _cancelActiveFade(restoreEngineVolume: false);
      if (_disposed) return const CommandSuccess<void>();

      if (shouldFade) {
        final fadeGen = ++_fadeGeneration;
        _fadingToPause = true;
        final startVol = _currentEngineVolume.clamp(0.0, _logicalVolume);
        // Flip UI state immediately so Play/Pause feels instantaneous while
        // mpv smoothly attenuates audio over ~150 ms.
        if (_snapshot.phase != PlaybackPhase.error) {
          _snapshot = _snapshot.copyWith(phase: PlaybackPhase.paused);
          notifyListeners();
        }
        final completed = await _runVolumeFade(
          fromVolume: startVol,
          toVolume: 0.0,
          generation: fadeGen,
          followLogicalTarget: false,
        );
        if (!completed || _disposed || fadeGen != _fadeGeneration) {
          return const CommandSuccess<void>();
        }
        await _engine.setVolume(0.0);
        if (_disposed || fadeGen != _fadeGeneration) {
          return const CommandSuccess<void>();
        }
        _currentEngineVolume = 0.0;
        _engineVolumeMutedForFade = true;
        await _engine.pause();
        _fadingToPause = false;
      } else {
        await _engine.pause();
      }

      if (_disposed) return const CommandSuccess<void>();
      _cancelBufferingWatchdog();
      await _reporter.onPause(_snapshot.position);
      await _playbackTracker?.onPause(_snapshot.position);
      await _analyticsTracker?.onPlaybackStateChanged(
        playing: false,
        buffering: false,
        position: _snapshot.position,
      );
      _scrobbleCoordinator?.onPlaybackStateChanged(
        playing: false,
        buffering: false,
      );
      if (_snapshot.phase != PlaybackPhase.error) {
        _snapshot = _snapshot.copyWith(phase: PlaybackPhase.paused);
      }
      const result = CommandSuccess<void>();
      _lastResult = result;
      notifyListeners();
      return result;
    } catch (e) {
      _fadingToPause = false;
      final result = CommandFailure(EngineFailure('Pause failed: $e'));
      _lastResult = result;
      notifyListeners();
      return result;
    }
  }

  Future<CommandResult> resume() async {
    if (_snapshot.track == null) {
      const result = CommandFailure(
        InvalidState('No active track loaded to resume.'),
      );
      _lastResult = result;
      notifyListeners();
      return result;
    }
    if (_snapshot.phase == PlaybackPhase.error) {
      final resumePos = _snapshot.position > Duration.zero
          ? _snapshot.position
          : _lastNonZeroPosition;
      return play(
        _snapshot.track!,
        origin: QueueOrigin.resume,
        startPosition: resumePos > Duration.zero ? resumePos : null,
      );
    }
    try {
      final wasFadingOut = _fadingToPause;
      await _cancelActiveFade(restoreEngineVolume: false);
      if (_disposed) return const CommandSuccess<void>();

      _openFailedInGeneration = false;
      final shouldFade = _seDesvanece && _logicalVolume > 0.001;

      if (shouldFade) {
        final fadeGen = ++_fadeGeneration;
        final double startVol;
        if (wasFadingOut) {
          startVol = _currentEngineVolume.clamp(0.0, _logicalVolume);
        } else {
          startVol = 0.0;
          _currentEngineVolume = 0.0;
          await _engine.setVolume(0.0);
          if (_disposed || fadeGen != _fadeGeneration) {
            return const CommandSuccess<void>();
          }
        }
        _engineVolumeMutedForFade = false;
        await _engine.play();
        if (_disposed || fadeGen != _fadeGeneration) {
          return const CommandSuccess<void>();
        }
        await _analyticsTracker?.onPlaybackStateChanged(
          playing: true,
          buffering: false,
          position: _snapshot.position,
        );
        _scrobbleCoordinator?.onPlaybackStateChanged(
          playing: true,
          buffering: false,
        );
        _snapshot = _snapshot.copyWith(
          phase: PlaybackPhase.playing,
          clearFailure: true,
        );
        const result = CommandSuccess<void>();
        _lastResult = result;
        notifyListeners();
        _maybePreloadNextTrack();

        final completed = await _runVolumeFade(
          fromVolume: startVol,
          toVolume: _logicalVolume,
          generation: fadeGen,
          followLogicalTarget: true,
        );
        if (completed && !_disposed && fadeGen == _fadeGeneration) {
          _currentEngineVolume = _logicalVolume;
          await _engine.setVolume(_logicalVolume);
        }
        return result;
      }

      if (_engineVolumeMutedForFade ||
          (_currentEngineVolume - _logicalVolume).abs() > 0.001) {
        _engineVolumeMutedForFade = false;
        _currentEngineVolume = _logicalVolume;
        await _engine.setVolume(_logicalVolume);
      }
      await _engine.play();
      await _analyticsTracker?.onPlaybackStateChanged(
        playing: true,
        buffering: false,
        position: _snapshot.position,
      );
      _scrobbleCoordinator?.onPlaybackStateChanged(
        playing: true,
        buffering: false,
      );
      _snapshot = _snapshot.copyWith(
        phase: PlaybackPhase.playing,
        clearFailure: true,
      );
      const result = CommandSuccess<void>();
      _lastResult = result;
      notifyListeners();
      _maybePreloadNextTrack();
      return result;
    } catch (e) {
      final result = CommandFailure(EngineFailure('Resume failed: $e'));
      _lastResult = result;
      notifyListeners();
      return result;
    }
  }

  Future<CommandResult> togglePlayPause() async {
    if (_fadingToPause) {
      return resume();
    }
    if (_snapshot.phase == PlaybackPhase.playing ||
        _snapshot.phase == PlaybackPhase.buffering) {
      return pause();
    }
    return resume();
  }

  Future<void> resetForProfileChange() async {
    final generation = ++_openGeneration;
    await stop();
    if (!_disposed && generation == _openGeneration) {
      _lastResolvedStream = null;
      _snapshot = PlaybackSnapshot.initial.copyWith(volume: _snapshot.volume);
      notifyListeners();
    }
  }

  Future<CommandResult> stop() async {
    try {
      _cancelBufferingWatchdog();
      await _cancelActiveFade(restoreEngineVolume: true);
      await _reporter.onTrackEnd(_snapshot.position);
      await _playbackTracker?.finishSession(_snapshot.position);
      await _analyticsTracker?.onStop();
      _scrobbleCoordinator?.onStop();
      await _engine.stop();
      _preloadGeneration++;
      _queueSource.clear();
      _preloadedNextVideoId = null;
      _openFailedInGeneration = false;
      _attemptedStallRecovery = false;
      _recoveringPrematureEof = false;
      _prematureEofRecoveries = 0;
      _lastNonZeroPosition = Duration.zero;
      _snapshot = _snapshot.copyWith(
        phase: PlaybackPhase.stopped,
        position: Duration.zero,
        bufferedPosition: Duration.zero,
        clearFailure: true,
        clearVideoStream: true,
      );
      const result = CommandSuccess<void>();
      _lastResult = result;
      notifyListeners();
      return result;
    } catch (e) {
      final result = CommandFailure(EngineFailure('Stop failed: $e'));
      _lastResult = result;
      notifyListeners();
      return result;
    }
  }

  Future<CommandResult> seek(Duration position) async {
    final safePos = position.isNegative ? Duration.zero : position;
    final fromPos = _snapshot.position;
    _cancelBufferingWatchdog();
    try {
      await _engine.seek(safePos);
      await _reporter.onSeek(fromPos, safePos);
      await _playbackTracker?.onSeek(fromPos, safePos);
      await _analyticsTracker?.onSeek(fromPos, safePos);
      _scrobbleCoordinator?.onSeek();
      _lastNonZeroPosition = safePos;
      _snapshot = _snapshot.copyWith(position: safePos);
      final result = CommandSuccess<Duration>(safePos);
      _lastResult = result;
      notifyListeners();
      return result;
    } catch (e) {
      final result = CommandFailure(EngineFailure('Seek failed: $e'));
      _lastResult = result;
      notifyListeners();
      return result;
    }
  }

  final Future<void> Function(double)? _onVolumeChanged;
  int _volumeRequest = 0;
  Future<void> restoreVolume(double volume) async {
    _lastNonZeroVolume = volume > 0.001 ? volume : 0.5;
    await setVolume(volume, restoring: true);
  }

  Future<CommandResult> setVolume(
    double volume01, {
    bool restoring = false,
  }) async {
    final request = ++_volumeRequest;
    final clamped = volume01.clamp(0.0, 1.0).toDouble();
    if (clamped > 0.001) {
      _lastNonZeroVolume = clamped;
    }
    // User volume adjustments always supersede any transient fade ramp so the
    // logical volume and live engine gain stay aligned and never stick at 0%.
    await _cancelActiveFade(restoreEngineVolume: false);
    _logicalVolume = clamped;
    _currentEngineVolume = clamped;
    _engineVolumeMutedForFade = false;
    try {
      await _engine.setVolume(clamped);
      if (_disposed || request != _volumeRequest) {
        return CommandSuccess<double>(clamped);
      }
      _snapshot = _snapshot.copyWith(volume: clamped);
      if (!restoring) {
        await _onVolumeChanged?.call(clamped);
      }
      if (_disposed || request != _volumeRequest) {
        return CommandSuccess<double>(clamped);
      }
      final result = CommandSuccess<double>(clamped);
      _lastResult = result;
      notifyListeners();
      return result;
    } catch (e) {
      final result = CommandFailure(EngineFailure('Volume failed: $e'));
      _lastResult = result;
      notifyListeners();
      return result;
    }
  }

  /// Mutes when volume > 0 (remembering the previous non-zero volume),
  /// or restores the remembered volume immediately when already muted.
  Future<CommandResult> toggleMute() async {
    final current = _snapshot.volume;
    if (current > 0.001) {
      _lastNonZeroVolume = current;
      return setVolume(0.0);
    }
    final restore = _lastNonZeroVolume > 0.001 ? _lastNonZeroVolume : 0.5;
    return setVolume(restore);
  }

  Future<CommandResult> setLoudnessNormalization(bool enabled) async {
    _snapshot = _snapshot.copyWith(loudnessNormalizationEnabled: enabled);
    return _reapplyAudioFilter();
  }

  /// Coalesced live EQ preview during slider drag: updates `libmpv` at most once
  /// every 140ms (trailing-edge) with ZERO SQLite writes and ZERO UI `notifyListeners()`.
  void previewEqualizer(EqualizerSettings eq) {
    if (_disposed) return;
    _snapshot = _snapshot.copyWith(equalizer: eq);
    _pendingPreviewEq = eq;

    final now = DateTime.now();
    final elapsed = now.difference(_lastEqAppliedAt);
    if (elapsed >= _eqPreviewThrottle && _eqPreviewTimer == null) {
      _lastEqAppliedAt = now;
      _pendingPreviewEq = null;
      unawaited(_applyPreviewFilterNow(eq));
      return;
    }

    _eqPreviewTimer ??= Timer(
      elapsed >= _eqPreviewThrottle
          ? _eqPreviewThrottle
          : (_eqPreviewThrottle - elapsed),
      () {
        _eqPreviewTimer = null;
        final pending = _pendingPreviewEq;
        _pendingPreviewEq = null;
        if (pending != null && !_disposed) {
          _lastEqAppliedAt = DateTime.now();
          unawaited(_applyPreviewFilterNow(pending));
        }
      },
    );
  }

  Future<void> _applyPreviewFilterNow(EqualizerSettings eq) async {
    final trimDb = _computeTrimDb(_lastResolvedStream);
    final af = bandsToAf(eq, loudnessTrimDb: trimDb);
    if (af == _snapshot.activeAudioFilter) {
      return;
    }
    try {
      await _engine.setAudioFilter(af);
      if (!_disposed) {
        _snapshot = _snapshot.copyWith(activeAudioFilter: af);
      }
    } catch (_) {
      // Transient preview error; final commit will retry cleanly.
    }
  }

  Future<CommandResult> applyEqualizer(EqualizerSettings eq) async {
    _eqPreviewTimer?.cancel();
    _eqPreviewTimer = null;
    _pendingPreviewEq = null;
    _lastEqAppliedAt = DateTime.now();
    _snapshot = _snapshot.copyWith(equalizer: eq);
    return _reapplyAudioFilter();
  }

  Future<CommandResult> _reapplyAudioFilter() async {
    final trimDb = _computeTrimDb(_lastResolvedStream);
    final af = bandsToAf(_snapshot.equalizer, loudnessTrimDb: trimDb);
    try {
      await _engine.setLoudnessTrimDb(trimDb);
      await _engine.setAudioFilter(af);
      _snapshot = _snapshot.copyWith(
        appliedVolumeTrimDb: trimDb,
        activeAudioFilter: af,
      );
      final result = CommandSuccess<String>(af);
      _lastResult = result;
      notifyListeners();
      return result;
    } catch (e) {
      final result = CommandFailure(
        EngineFailure('Failed to apply mpv af filter: $e'),
      );
      _lastResult = result;
      notifyListeners();
      return result;
    }
  }

  Future<CommandResult> setAudioDevice(String? deviceId) async {
    final targetId = (deviceId == null || deviceId.trim().isEmpty)
        ? AudioDevice.auto.id
        : deviceId.trim();
    try {
      await _engine.setAudioDevice(targetId);
      _snapshot = _snapshot.copyWith(audioDeviceId: targetId);
      final result = CommandSuccess<String>(targetId);
      _lastResult = result;
      notifyListeners();
      return result;
    } catch (e) {
      final result = CommandFailure(
        EngineFailure('Audio device switch failed: $e'),
      );
      _lastResult = result;
      notifyListeners();
      return result;
    }
  }

  Future<CommandResult> recreateEngine() async {
    final resumePos = _snapshot.position;
    final wasPlaying =
        _snapshot.phase == PlaybackPhase.playing ||
        _snapshot.phase == PlaybackPhase.buffering;
    try {
      await _cancelActiveFade(restoreEngineVolume: true);
      _openFailedInGeneration = false;
      _preloadGeneration++;
      await _engine.recreate(resumePosition: resumePos, autoPlay: wasPlaying);
      _preloadedNextVideoId = null;
      _currentEngineVolume = _logicalVolume;
      _snapshot = _snapshot.copyWith(
        engineInstanceId: _engine.instanceId,
        activeAudioFilter: _engine.activeAudioFilter,
        volume: _logicalVolume,
        audioDeviceId: _engine.selectedAudioDeviceId,
        clearFailure: true,
      );
      final result = CommandSuccess<int>(_engine.instanceId);
      _lastResult = result;
      notifyListeners();
      return result;
    } catch (e) {
      final failure = EngineFailure('Engine recreate failed: $e');
      _openFailedInGeneration = true;
      _snapshot = _snapshot.copyWith(
        phase: PlaybackPhase.error,
        lastFailure: failure,
      );
      final result = CommandFailure(failure);
      _lastResult = result;
      notifyListeners();
      return result;
    }
  }

  Future<void> clearPreloadedNext() async {
    final nextTrack = _peekNextTrack?.call();
    final currentMatches =
        _peekCurrentTrack == null ||
        _peekCurrentTrack!()?.videoId == _snapshot.track?.videoId;

    // Preserve libmpv's prefetched buffer when queue mutations occur further down
    // the queue (e.g. radio auto-extend or removing a later track) without changing
    // the immediate next track.
    if (currentMatches &&
        nextTrack != null &&
        nextTrack.videoId == _preloadedNextVideoId &&
        _queueSource.peekValid(nextTrack.videoId) != null) {
      _warmLookaheadTrack();
      return;
    }

    _preloadGeneration++;
    _preloadedNextVideoId = null;
    _queueSource.clearStagedNext();
    await _engine.clearPreloadedNext();

    if (!_disposed &&
        currentMatches &&
        _snapshot.phase == PlaybackPhase.playing &&
        nextTrack != null) {
      _maybePreloadNextTrack();
    }
  }

  void notifyReportingStatusChanged() {
    if (!_disposed) {
      notifyListeners();
    }
  }

  /// Appends a platform or diagnostic log line into the 25-line debug diagnostics ring buffer.
  void recordDiagnosticLog(String line) {
    if (_disposed) return;
    _appendDiagnosticLog(line);
    _snapshot = _snapshot.copyWith(
      diagnosticLogs: List<String>.unmodifiable(_diagnosticLogs),
    );
    notifyListeners();
  }

  Future<void> _handleGaplessTransition() async {
    await _cancelActiveFade(restoreEngineVolume: true);
    final prevPos = _snapshot.position;
    unawaited(_reporter.onTrackEnd(prevPos));
    unawaited(_playbackTracker?.finishSession(prevPos));

    final nextQueueItem = _onGaplessAdvance?.call();
    if (nextQueueItem == null) {
      return;
    }

    final nextTrack = nextQueueItem.track;
    final stagedStream = _queueSource.takeValidStaged(nextTrack.videoId);
    _lastResolvedStream = stagedStream;
    _preloadGeneration++;
    _retriedExpiredUrl = false;
    _attemptedStallRecovery = false;
    _cancelBufferingWatchdog();
    _recoveringPrematureEof = false;
    _prematureEofRecoveries = 0;
    _lastNonZeroPosition = Duration.zero;
    _openFailedInGeneration = false;
    _preloadedNextVideoId = null;
    if (stagedStream != null) {
      _appendDiagnosticLogs(stagedStream.resolutionLogs);
    }

    final trimDb = _computeTrimDb(stagedStream);
    final af = bandsToAf(_snapshot.equalizer, loudnessTrimDb: trimDb);
    await Future.wait<void>([
      _engine.setLoudnessTrimDb(trimDb),
      _engine.setAudioFilter(af),
    ]);

    final nextPairedId = _pairedCounterpartVideoId(nextTrack);
    final nextIsAtv = nextTrack.videoType == 'MUSIC_VIDEO_TYPE_ATV';
    final useNextDirectVideo =
        (stagedStream != null &&
            stagedStream.origin == StreamOrigin.download &&
            stagedStream.hasVideo) ||
        (nextPairedId == null &&
            !nextIsAtv &&
            (stagedStream?.hasVideo ?? false));

    _snapshot = _snapshot.copyWith(
      phase: PlaybackPhase.playing,
      track: nextTrack,
      position: Duration.zero,
      duration: nextTrack.duration,
      appliedVolumeTrimDb: trimDb,
      activeAudioFilter: af,
      resolvedByClient: stagedStream?.resolvedByClient,
      diagnosticLogs: List<String>.unmodifiable(_diagnosticLogs),
      isOffline:
          stagedStream != null && stagedStream.origin != StreamOrigin.stream,
      clearFailure: true,
      videoStreamUrl: useNextDirectVideo ? stagedStream?.videoStreamUrl : null,
      videoHttpHeaders: useNextDirectVideo
          ? (stagedStream?.videoHttpHeaders ?? const {})
          : const {},
      clearVideoStream: !useNextDirectVideo,
    );

    if (stagedStream == null || stagedStream.origin == StreamOrigin.stream) {
      final nextTarget = _secondaryVideoTarget(nextTrack, stagedStream);
      if (nextTarget != null) {
        unawaited(
          _resolveVideoInBackground(
            videoId: nextTarget.videoId,
            isCounterpart: nextTarget.isCounterpart,
            generation: _openGeneration,
          ),
        );
      }
    }

    if (stagedStream != null) {
      unawaited(
        _reporter.onTrackStart(
          track: nextTrack,
          streamInfo: stagedStream,
          startPosition: Duration.zero,
        ),
      );
      _playbackTracker?.startSession(
        track: nextTrack,
        streamInfo: stagedStream,
        startPosition: Duration.zero,
      );
    }
    unawaited(
      _analyticsTracker?.onGaplessTransition(
        nextTrack,
        origin: nextQueueItem.origin,
        offline:
            stagedStream != null && stagedStream.origin != StreamOrigin.stream,
        loudnessDb:
            stagedStream?.preferredFormat?.loudnessDb ??
            stagedStream?.loudness.trackLoudnessDb,
      ),
    );
    _scrobbleCoordinator?.onGaplessTransition(nextTrack);

    notifyListeners();
    _maybePreloadNextTrack();
  }

  Future<void> _handleNaturalTrackCompleted() async {
    if (_snapshot.phase == PlaybackPhase.error ||
        _openFailedInGeneration ||
        _recoveringPrematureEof) {
      return;
    }

    final currentTrack = _snapshot.track;
    final effectivePos = _snapshot.position > Duration.zero
        ? _snapshot.position
        : _lastNonZeroPosition;

    // Guard against premature mid-track EOF (e.g. transient googlevideo disconnect):
    // recover in-place at the last known position instead of rewinding to 0:00 or skipping.
    if (currentTrack != null &&
        _prematureEofRecoveries < _maxPrematureEofRecoveries &&
        isPrematureCompletion(
          position: effectivePos,
          duration: _snapshot.duration,
        )) {
      _prematureEofRecoveries++;
      _recoveringPrematureEof = true;
      final gen = _openGeneration;
      _appendDiagnosticLog(
        '[recovery:premature-eof] Re-opening ${currentTrack.videoId} at '
        '${effectivePos.inSeconds}s (attempt $_prematureEofRecoveries/$_maxPrematureEofRecoveries)',
      );
      _snapshot = _snapshot.copyWith(
        phase: PlaybackPhase.buffering,
        position: effectivePos,
        diagnosticLogs: List<String>.unmodifiable(_diagnosticLogs),
      );
      notifyListeners();

      try {
        _queueSource.invalidate(currentTrack.videoId);
        final refreshed = await _queueSource.resolveForPlay(
          currentTrack,
          forceRefresh: true,
        );
        if (_disposed || gen != _openGeneration) return;
        final preferred = refreshed.preferredFormat;
        if (preferred != null) {
          _lastResolvedStream = refreshed;
          _preloadGeneration++;
          _preloadedNextVideoId = null;
          _openFailedInGeneration = false;
          _appendDiagnosticLogs(refreshed.resolutionLogs);
          final trimDb = _computeTrimDb(refreshed);
          final af = bandsToAf(_snapshot.equalizer, loudnessTrimDb: trimDb);
          await Future.wait<void>([
            _engine.setLoudnessTrimDb(trimDb),
            _engine.setAudioFilter(af),
          ]);
          await _engine.open(
            Uri.parse(preferred.url),
            httpHeaders: _headersForStream(refreshed),
            startPosition: effectivePos,
            autoPlay: true,
          );
          if (!_disposed &&
              gen == _openGeneration &&
              !_openFailedInGeneration) {
            _snapshot = _snapshot.copyWith(
              phase: PlaybackPhase.playing,
              position: effectivePos,
              appliedVolumeTrimDb: trimDb,
              activeAudioFilter: af,
              resolvedByClient: refreshed.resolvedByClient,
              diagnosticLogs: List<String>.unmodifiable(_diagnosticLogs),
              clearFailure: true,
            );
            notifyListeners();
            _maybePreloadNextTrack();
            return;
          }
        }
      } catch (e) {
        _appendDiagnosticLog('[recovery:premature-eof:failed] $e');
      } finally {
        _recoveringPrematureEof = false;
      }
      // If recovery failed, pause cleanly at lastKnownPosition instead of rewinding to 0:00.
      if (!_disposed && gen == _openGeneration) {
        _snapshot = _snapshot.copyWith(
          phase: PlaybackPhase.paused,
          position: effectivePos,
          diagnosticLogs: List<String>.unmodifiable(_diagnosticLogs),
        );
        notifyListeners();
      }
      return;
    }

    unawaited(_reporter.onTrackEnd(_snapshot.duration));
    unawaited(_playbackTracker?.finishSession(_snapshot.duration));
    unawaited(_analyticsTracker?.onTrackCompleted());
    _scrobbleCoordinator?.onTrackCompleted();
    if (_onNaturalTrackComplete != null) {
      await _onNaturalTrackComplete!();
    } else {
      _snapshot = _snapshot.copyWith(phase: PlaybackPhase.stopped);
      notifyListeners();
    }
  }

  Future<void> _handleEngineError(String errorMessage) async {
    _appendDiagnosticLog('[engine:error] $errorMessage');
    // Keep both read/write messages in diagnostics. An actual failed open,
    // HTTP rejection or premature EOF is reported separately by the player.
    if (_tcpTransferDiagnostic.hasMatch(errorMessage.trim())) return;
    final currentTrack = _snapshot.track;
    if (currentTrack == null ||
        _snapshot.phase == PlaybackPhase.stopped ||
        _snapshot.phase == PlaybackPhase.resolving ||
        _snapshot.phase == PlaybackPhase.error ||
        _openFailedInGeneration) {
      return;
    }
    final gen = _openGeneration;
    bool isCurrent() =>
        !_disposed &&
        gen == _openGeneration &&
        identical(_snapshot.track, currentTrack) &&
        _snapshot.phase != PlaybackPhase.stopped;
    // Claim this failure before any await so several reports from the same
    // open cannot pause twice or interrupt an in-flight refresh.
    _openFailedInGeneration = true;

    final recentLogs = _engine.recentLogs;
    final tailLogs = recentLogs.length <= 5
        ? recentLogs
        : recentLogs.sublist(recentLogs.length - 5);
    final hasTlsFailure =
        QueueSource.isTlsError(errorMessage) ||
        tailLogs.any(QueueSource.isTlsError);
    final expiredHint =
        !hasTlsFailure &&
        (QueueSource.isLikelyExpiredUrlError(errorMessage) ||
            tailLogs.any(QueueSource.isLikelyExpiredUrlError));

    // 1. Single automatic re-resolve on expired/403 googlevideo URL.
    if (!_retriedExpiredUrl && expiredHint) {
      _retriedExpiredUrl = true;
      final resumePos = _snapshot.position > Duration.zero
          ? _snapshot.position
          : _lastNonZeroPosition;
      try {
        final refreshed = await _queueSource.resolveForPlay(
          currentTrack,
          forceRefresh: true,
        );
        if (!isCurrent()) return;
        final preferred = refreshed.preferredFormat;
        if (preferred != null) {
          _lastResolvedStream = refreshed;
          _appendDiagnosticLogs(refreshed.resolutionLogs);
          final trimDb = _computeTrimDb(refreshed);
          final af = bandsToAf(_snapshot.equalizer, loudnessTrimDb: trimDb);
          await _engine.setLoudnessTrimDb(trimDb);
          await _engine.setAudioFilter(af);
          if (!isCurrent()) return;
          _preloadGeneration++;
          _preloadedNextVideoId = null;
          _openFailedInGeneration = false;
          await _engine.open(
            Uri.parse(preferred.url),
            httpHeaders: _headersForStream(refreshed),
            startPosition: resumePos > Duration.zero ? resumePos : null,
            autoPlay: true,
          );
          if (!isCurrent() || _openFailedInGeneration) return;
          _snapshot = _snapshot.copyWith(
            phase: PlaybackPhase.playing,
            appliedVolumeTrimDb: trimDb,
            activeAudioFilter: af,
            resolvedByClient: refreshed.resolvedByClient,
            diagnosticLogs: List<String>.unmodifiable(_diagnosticLogs),
            clearFailure: true,
          );
          notifyListeners();
          _maybePreloadNextTrack();
          return;
        }
      } catch (e) {
        if (!isCurrent() || _snapshot.phase == PlaybackPhase.error) return;
        final failure = mapInnerTubeException(e);
        _openFailedInGeneration = true;
        _appendDiagnosticLog(
          '[retry:failed] ${failure.runtimeType}: ${failure.userMessage}',
        );
        unawaited(_engine.pause().catchError((_) {}));
        _snapshot = _snapshot.copyWith(
          phase: PlaybackPhase.error,
          lastFailure: failure,
          diagnosticLogs: List<String>.unmodifiable(_diagnosticLogs),
        );
        _lastResult = CommandFailure(failure);
        notifyListeners();
        return;
      }
    }

    // 2. One-shot engine recreate on audio output device loss.
    final lower = errorMessage.toLowerCase();
    final isDeviceError =
        lower.contains('wasapi') ||
        lower.contains('audio device') ||
        lower.contains('device invalidated') ||
        lower.contains('failed to open audio');
    if (isDeviceError && !_recoveringDeviceError) {
      _recoveringDeviceError = true;
      try {
        await recreateEngine();
        return;
      } finally {
        _recoveringDeviceError = false;
      }
    }

    // 3. Unrecoverable failure: transition strictly to PlaybackPhase.error.
    await _analyticsTracker?.onStop(isError: true);
    if (!isCurrent()) return;
    final failure = EngineFailure(errorMessage);
    unawaited(_engine.pause().catchError((_) {}));
    _snapshot = _snapshot.copyWith(
      phase: PlaybackPhase.error,
      lastFailure: failure,
      diagnosticLogs: List<String>.unmodifiable(_diagnosticLogs),
    );
    _lastResult = CommandFailure(failure);
    notifyListeners();
  }

  void _maybePreloadNextTrack() {
    if (_disposed || _preloadingNext) return;
    if (_snapshot.phase != PlaybackPhase.playing || _snapshot.track == null) {
      return;
    }
    final nextTrack = _peekNextTrack?.call();
    if (nextTrack == null) {
      return;
    }
    if (nextTrack.videoId == _preloadedNextVideoId) {
      // When approaching the final 20 seconds of a long track (or after a long
      // pause), verify that the staged URL has not expired before gapless end.
      final inLeadWindow = QueueSource.shouldPreloadNext(
        position: _snapshot.position,
        duration: _snapshot.duration,
        leadWindow: const Duration(seconds: 20),
      );
      if (inLeadWindow && _queueSource.peekValid(nextTrack.videoId) == null) {
        _preloadedNextVideoId = null;
      } else {
        _warmLookaheadTrack();
        return;
      }
    }

    _preloadingNext = true;
    final preloadGen = _preloadGeneration;
    unawaited(_performPreload(nextTrack, generation: preloadGen));
  }

  Future<void> _performPreload(
    Track nextTrack, {
    required int generation,
  }) async {
    try {
      final stream = await _queueSource.preloadNext(nextTrack);
      final preferred = stream?.preferredFormat;
      if (_disposed ||
          generation != _preloadGeneration ||
          stream == null ||
          preferred == null) {
        return;
      }
      // Verify the queue still expects this exact track next before staging into mpv.
      if (_peekNextTrack?.call()?.videoId != nextTrack.videoId) {
        return;
      }
      await _engine.preloadNext(
        Uri.parse(preferred.url),
        httpHeaders: _headersForStream(stream),
      );
      if (!_disposed && generation == _preloadGeneration) {
        _preloadedNextVideoId = nextTrack.videoId;
        _warmLookaheadTrack();
      }
    } catch (_) {
      // Best-effort preload; natural completion or manual skip falls back to normal open().
    } finally {
      _preloadingNext = false;
    }
  }

  void _warmLookaheadTrack() {
    if (_disposed) return;
    final upcoming = _peekUpcomingTracks?.call(maxCount: 2);
    if (upcoming == null || upcoming.length < 2) return;
    final lookahead = upcoming[1];
    if (_queueSource.peekValid(lookahead.videoId) != null) return;
    unawaited(_queueSource.warmTrack(lookahead));
  }

  double _computeTrimDb(StreamInfo? stream) {
    if (!_snapshot.loudnessNormalizationEnabled || stream == null) {
      return 0.0;
    }
    final rawLoudness =
        stream.preferredFormat?.loudnessDb ?? stream.loudness.trackLoudnessDb;
    return volumeTrimDbFromLoudness(rawLoudness);
  }

  Map<String, String> _headersForStream(StreamInfo stream) {
    if (stream.httpHeaders.isNotEmpty) {
      return stream.httpHeaders;
    }
    return _config.playerIdentity.toStreamHttpHeaders();
  }

  String? _pairedCounterpartVideoId(Track track) {
    final paired = track.pairedVideoId?.trim();
    if (paired != null && paired.isNotEmpty && paired != track.videoId) {
      return paired;
    }
    return null;
  }

  ({String videoId, bool isCounterpart})? _secondaryVideoTarget(
    Track track,
    StreamInfo? stream,
  ) {
    if (stream != null && stream.origin != StreamOrigin.stream) return null;
    // 1. Paired official music video from `/next` counterpart ALWAYS wins.
    final paired = _pairedCounterpartVideoId(track);
    if (paired != null) {
      return (videoId: paired, isCounterpart: true);
    }
    // 2. Explicit Topic/Art Track (`MUSIC_VIDEO_TYPE_ATV`) with no counterpart -> NEVER resolve video.
    if (track.videoType == 'MUSIC_VIDEO_TYPE_ATV') {
      return null;
    }
    // 3. If primary stream already has a verified widescreen/OMV/UGC video URL, no secondary lookup needed.
    if (stream != null && stream.hasVideo) {
      return null;
    }
    // 4. Deferred HLS video verification started during resolveStream -> await in-flight result.
    if (stream != null && stream.videoProbePending) {
      return (videoId: track.videoId, isCounterpart: false);
    }
    // 5. Explicit OMV / UGC / widescreen video track lacking a video URL on primary audio client -> secondary lookup.
    if (track.isWidescreenVideo) {
      return (videoId: track.videoId, isCounterpart: false);
    }
    return null;
  }

  /// Forces a fresh secondary video stream resolution (bypassing cached/stale
  /// video URLs) for the currently playing track when the user taps Retry.
  /// Returns `true` when a fresh URL was obtained and applied to [snapshot].
  Future<bool> refreshVideoStream() async {
    final resolver = _resolveVideoStream;
    final track = _snapshot.track;
    if (resolver == null || track == null || _disposed) return false;
    final currentUrl = _snapshot.videoStreamUrl ?? '';
    final parsedCurrent = Uri.tryParse(currentUrl);
    if (parsedCurrent != null && parsedCurrent.isScheme('file')) {
      return false;
    }

    final gen = _openGeneration;
    final paired = _pairedCounterpartVideoId(track);
    final targetVideoId = paired ?? track.videoId;
    final isCounterpart = paired != null;
    try {
      final resolved = await resolver(
        targetVideoId,
        isCounterpart: isCounterpart,
        forceRefresh: true,
      );
      if (_disposed ||
          gen != _openGeneration ||
          resolved == null ||
          resolved.url.trim().isEmpty) {
        return false;
      }
      _snapshot = _snapshot.copyWith(
        videoStreamUrl: resolved.url,
        videoHttpHeaders: resolved.headers,
      );
      notifyListeners();
      return true;
    } catch (_) {
      return false;
    }
  }

  /// Luna: el video de Apple para lo que suena.
  void ponerVideo(String videoId, String url) {
    if (_disposed || _snapshot.track?.videoId != videoId) return;
    _snapshot = _snapshot.copyWith(videoStreamUrl: url, videoHttpHeaders: {});
    notifyListeners();
  }

  Future<void> _resolveVideoInBackground({
    required String videoId,
    required bool isCounterpart,
    required int generation,
  }) async {
    final resolver = _resolveVideoStream;
    if (resolver == null || _disposed) return;
    try {
      final resolved = await resolver(
        videoId,
        isCounterpart: isCounterpart,
        forceRefresh: false,
      );
      if (_disposed || generation != _openGeneration || resolved == null) {
        return;
      }
      _snapshot = _snapshot.copyWith(
        videoStreamUrl: resolved.url,
        videoHttpHeaders: resolved.headers,
      );
      notifyListeners();
    } catch (_) {
      // Best-effort secondary lookup; never interrupt audio playback.
    }
  }

  void _armBufferingWatchdog() {
    _bufferingWatchdog?.cancel();
    if (_disposed ||
        bufferingStallTimeout <= Duration.zero ||
        _snapshot.phase != PlaybackPhase.buffering ||
        _snapshot.track == null) {
      return;
    }
    final gen = _openGeneration;
    _watchdogAnchorPosition = _snapshot.position;
    _bufferingWatchdog = Timer(bufferingStallTimeout, () {
      _bufferingWatchdog = null;
      unawaited(_handleBufferingStall(gen));
    });
  }

  void _cancelBufferingWatchdog() {
    _bufferingWatchdog?.cancel();
    _bufferingWatchdog = null;
  }

  Future<void> _handleBufferingStall(int gen) async {
    if (_disposed ||
        gen != _openGeneration ||
        _snapshot.phase != PlaybackPhase.buffering ||
        _openFailedInGeneration) {
      return;
    }
    final track = _snapshot.track;
    if (track == null) return;
    if (_snapshot.position > _watchdogAnchorPosition) {
      return;
    }

    final hasBufferedAudio = _snapshot.bufferedPosition > Duration.zero;
    if (!_attemptedStallRecovery) {
      _attemptedStallRecovery = true;
      if (hasBufferedAudio) {
        _appendDiagnosticLog(
          '[watchdog] Buffering stalled ${bufferingStallTimeout.inSeconds}s at '
          '${_snapshot.position.inSeconds}s with buffered=${_snapshot.bufferedPosition.inSeconds}s; '
          'reloading audio engine',
        );
        _snapshot = _snapshot.copyWith(
          diagnosticLogs: List<String>.unmodifiable(_diagnosticLogs),
        );
        notifyListeners();
        try {
          await recreateEngine();
        } catch (e) {
          _appendDiagnosticLog('[watchdog:reload-failed] $e');
        }
        if (!_disposed &&
            gen == _openGeneration &&
            _snapshot.phase == PlaybackPhase.buffering) {
          _armBufferingWatchdog();
        }
        return;
      }

      _appendDiagnosticLog(
        '[watchdog] Buffering stalled ${bufferingStallTimeout.inSeconds}s at '
        '${_snapshot.position.inSeconds}s (buffered=0s); force-refreshing stream',
      );
      _snapshot = _snapshot.copyWith(
        diagnosticLogs: List<String>.unmodifiable(_diagnosticLogs),
      );
      notifyListeners();

      final resumePos = _snapshot.position > Duration.zero
          ? _snapshot.position
          : _lastNonZeroPosition;
      try {
        _queueSource.invalidate(track.videoId);
        final refreshed = await _queueSource.resolveForPlay(
          track,
          forceRefresh: true,
        );
        if (_disposed ||
            gen != _openGeneration ||
            _snapshot.phase != PlaybackPhase.buffering) {
          return;
        }
        final preferred = refreshed.preferredFormat;
        if (preferred == null) {
          throw const InvalidState('No playable audio format found.');
        }
        _lastResolvedStream = refreshed;
        _appendDiagnosticLogs(refreshed.resolutionLogs);
        final trimDb = _computeTrimDb(refreshed);
        final af = bandsToAf(_snapshot.equalizer, loudnessTrimDb: trimDb);
        await Future.wait<void>([
          _engine.setLoudnessTrimDb(trimDb),
          _engine.setAudioFilter(af),
        ]);
        if (_disposed || gen != _openGeneration) return;
        await _engine.open(
          Uri.parse(preferred.url),
          httpHeaders: _headersForStream(refreshed),
          startPosition: resumePos > Duration.zero ? resumePos : null,
          autoPlay: true,
        );
        if (!_disposed &&
            gen == _openGeneration &&
            !_openFailedInGeneration &&
            _snapshot.phase == PlaybackPhase.buffering) {
          _armBufferingWatchdog();
        }
        return;
      } catch (e) {
        if (_disposed || gen != _openGeneration) return;
        final failure = e is AppFailure ? e : mapInnerTubeException(e);
        _openFailedInGeneration = true;
        _appendDiagnosticLog('[watchdog:refresh-failed] $e');
        unawaited(_engine.pause().catchError((_) {}));
        _snapshot = _snapshot.copyWith(
          phase: PlaybackPhase.error,
          lastFailure: failure,
          diagnosticLogs: List<String>.unmodifiable(_diagnosticLogs),
        );
        _lastResult = CommandFailure(failure);
        notifyListeners();
        return;
      }
    }

    // Already attempted recovery and still stalled: surface a clear failure
    // instead of spinning indefinitely at 0:00.
    _openFailedInGeneration = true;
    final message = hasBufferedAudio
        ? 'Audio output did not respond. Choose your device in Settings > Audio Output or restart the engine.'
        : 'Stream timed out while buffering. Check your network, VPN/proxy, or antivirus HTTPS scanning, and copy diagnostic logs in Settings.';
    _appendDiagnosticLog('[watchdog:aborted] $message');
    unawaited(_engine.pause().catchError((_) {}));
    final failure = EngineFailure(message);
    _snapshot = _snapshot.copyWith(
      phase: PlaybackPhase.error,
      lastFailure: failure,
      diagnosticLogs: List<String>.unmodifiable(_diagnosticLogs),
    );
    _lastResult = CommandFailure(failure);
    notifyListeners();
  }

  void _appendDiagnosticLogs(Iterable<String> lines) {
    for (final line in lines) {
      _appendDiagnosticLog(line);
    }
  }

  void _appendDiagnosticLog(String line) {
    final trimmed = sanitizeDiagnosticLine(line);
    if (trimmed.isEmpty) return;
    _diagnosticLogs.add(trimmed);
    if (_diagnosticLogs.length > _maxDiagnosticLogs) {
      _diagnosticLogs.removeRange(
        0,
        _diagnosticLogs.length - _maxDiagnosticLogs,
      );
    }
  }

  @override
  void dispose() {
    _disposed = true;
    _cancelBufferingWatchdog();
    _fadeGeneration++;
    _fadeTimer?.cancel();
    _fadeTimer = null;
    if (_activeFadeCompleter != null && !_activeFadeCompleter!.isCompleted) {
      _activeFadeCompleter!.complete(false);
    }
    _activeFadeCompleter = null;
    _eqPreviewTimer?.cancel();
    _eqPreviewTimer = null;
    for (final sub in _subs) {
      unawaited(sub.cancel());
    }
    _subs.clear();
    _playbackTracker?.dispose();
    unawaited(_engine.dispose());
    _transport.dispose();
    super.dispose();
  }
}
