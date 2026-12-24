/// Android `audio_service` foreground mediaPlayback bridge and [AudioHandler].
///
/// Ownership: `lib/platform/`. Forwards notification, lockscreen, and headset events into
/// `PlaybackState` / `QueueState` commands and mirrors state back into `audio_service`.
library;

import 'dart:async';

import 'package:audio_service/audio_service.dart' as audio_svc;
import 'package:ytmusic_client/platform/media_controls_bridge.dart';
import 'package:ytmusic_client/state/app_state.dart';
import 'package:ytmusic_client/state/models/models.dart';

final class AndroidAudioServiceBridge implements MediaControlsBridge {
  AndroidAudioServiceBridge({required this._appState});

  final AppState _appState;
  _YtMusicAudioHandler? _handler;
  bool _initialized = false;
  bool _disposed = false;

  @override
  Future<void> initialize() async {
    if (_initialized || _disposed) return;
    try {
      final handler = await audio_svc.AudioService.init(
        builder: () => _YtMusicAudioHandler(_appState),
        config: const audio_svc.AudioServiceConfig(
          androidNotificationChannelId: 'app.sona.player.channel.audio',
          androidNotificationChannelName: 'Sona Playback',
          androidNotificationOngoing: true,
          androidStopForegroundOnPause: true,
        ),
      );
      _handler = handler;
      _appState.playback.addListener(_sync);
      _initialized = true;
      _sync();
    } catch (_) {
      // Never block app startup if Android foreground service cannot register.
    }
  }

  void _sync() {
    if (_disposed) return;
    _handler?.syncFromAppState();
  }

  @override
  Future<void> dispose() async {
    if (_disposed) return;
    _disposed = true;
    _appState.playback.removeListener(_sync);
    final handler = _handler;
    _handler = null;
    if (handler != null) {
      try {
        await handler.stop();
      } catch (_) {}
    }
  }
}

final class _YtMusicAudioHandler extends audio_svc.BaseAudioHandler
    with audio_svc.SeekHandler {
  _YtMusicAudioHandler(this._appState);

  final AppState _appState;
  String? _lastTrackId;

  @override
  Future<void> play() async {
    await _appState.playback.resume();
  }

  @override
  Future<void> pause() async {
    await _appState.playback.pause();
  }

  @override
  Future<void> stop() async {
    await _appState.playback.stop();
    await super.stop();
  }

  @override
  Future<void> seek(Duration position) async {
    await _appState.playback.seek(position);
  }

  @override
  Future<void> skipToNext() async {
    await _appState.queue.next();
  }

  @override
  Future<void> skipToPrevious() async {
    await _appState.queue.previous();
  }

  void syncFromAppState() {
    final snapshot = _appState.playback.snapshot;
    final track = snapshot.track;

    if (track != null && track.videoId != _lastTrackId) {
      _lastTrackId = track.videoId;
      final artUrl = track.thumbnails.isNotEmpty
          ? Uri.tryParse(track.thumbnails.last.url)
          : null;
      mediaItem.add(
        audio_svc.MediaItem(
          id: track.videoId,
          title: track.title,
          artist: track.artistLabel,
          album: track.album?.name,
          duration: snapshot.duration > Duration.zero
              ? snapshot.duration
              : track.duration,
          artUri: artUrl,
        ),
      );
    } else if (track == null && _lastTrackId != null) {
      _lastTrackId = null;
      mediaItem.add(null);
    }

    final isPlaying = snapshot.phase == PlaybackPhase.playing;
    final processingState = switch (snapshot.phase) {
      PlaybackPhase.idle ||
      PlaybackPhase.stopped => audio_svc.AudioProcessingState.idle,
      PlaybackPhase.resolving => audio_svc.AudioProcessingState.loading,
      PlaybackPhase.buffering => audio_svc.AudioProcessingState.buffering,
      PlaybackPhase.playing ||
      PlaybackPhase.paused => audio_svc.AudioProcessingState.ready,
      PlaybackPhase.error => audio_svc.AudioProcessingState.error,
    };

    playbackState.add(
      playbackState.value.copyWith(
        controls: [
          audio_svc.MediaControl.skipToPrevious,
          if (isPlaying)
            audio_svc.MediaControl.pause
          else
            audio_svc.MediaControl.play,
          audio_svc.MediaControl.skipToNext,
          audio_svc.MediaControl.stop,
        ],
        systemActions: const {
          audio_svc.MediaAction.seek,
          audio_svc.MediaAction.skipToNext,
          audio_svc.MediaAction.skipToPrevious,
        },
        androidCompactActionIndices: const [0, 1, 2],
        processingState: processingState,
        playing: isPlaying,
        updatePosition: snapshot.position,
        bufferedPosition: snapshot.bufferedPosition,
        speed: isPlaying ? 1.0 : 0.0,
        queueIndex: _appState.queue.snapshot.currentIndex >= 0
            ? _appState.queue.snapshot.currentIndex
            : null,
      ),
    );
  }
}
