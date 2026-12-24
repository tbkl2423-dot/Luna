/// Windows System Media Transport Controls bridge backed by `smtc_windows`.
///
/// Ownership: `lib/platform/`. Publishes metadata, playback status, and throttled timeline
/// updates from `PlaybackState`, and routes OS media keys into `PlaybackState` / `QueueState`.
library;

import 'dart:async';

import 'package:flutter/foundation.dart';
import 'package:smtc_windows/smtc_windows.dart';
import 'package:ytmusic_client/platform/media_controls_bridge.dart';
import 'package:ytmusic_client/state/app_state.dart';
import 'package:ytmusic_client/state/models/models.dart';

final class WindowsSmtcBridge implements MediaControlsBridge {
  WindowsSmtcBridge({required this._appState, this._createControls});

  final Future<SMTCWindows> Function(SMTCConfig)? _createControls;

  static Future<SMTCWindows> _createNative(SMTCConfig config) async {
    await SMTCWindows.initialize();
    return SMTCWindows(enabled: true, config: config);
  }

  final AppState _appState;

  SMTCWindows? _smtc;
  StreamSubscription<PressedButton>? _buttonSub;
  String? _lastMetadataSignature;
  PlaybackPhase? _lastPhase;
  DateTime _lastTimelinePush = DateTime.fromMillisecondsSinceEpoch(0);
  bool _initialized = false;
  bool _disposed = false;

  void _log(String message) {
    final line = '[smtc] $message';
    debugPrint(line);
    _appState.playback.recordDiagnosticLog(line);
  }

  @override
  Future<void> initialize() async {
    if (_initialized || _disposed) return;
    try {
      const config = SMTCConfig(
        playEnabled: true,
        pauseEnabled: true,
        nextEnabled: true,
        prevEnabled: true,
        stopEnabled: true,
        fastForwardEnabled: false,
        rewindEnabled: false,
      );
      final smtc = await (_createControls ?? _createNative)(config);
      if (_disposed) {
        await smtc.dispose();
        return;
      }
      _smtc = smtc;
      await smtc.enableSmtc();
      if (_disposed) {
        _smtc = null;
        await smtc.dispose();
        return;
      }
      await smtc.updateConfig(config);
      if (_disposed) {
        _smtc = null;
        await smtc.dispose();
        return;
      }
      _buttonSub = smtc.buttonPressStream.listen(
        _handleButtonPress,
        onError: (Object error, StackTrace stackTrace) {
          _log('buttonPressStream error: $error');
        },
      );
      _appState.playback.addListener(_syncFromPlayback);
      _appState.settings.addListener(_syncFromPlayback);
      _initialized = true;
      _log('initialized (enabled=${smtc.enabled})');
      _syncFromPlayback();
    } catch (e) {
      _log('init failed: $e');
    }
  }

  void _handleButtonPress(PressedButton button) {
    _log('button=${button.name}');
    if (_disposed) return;
    switch (button) {
      case PressedButton.play:
        final snapshot = _appState.playback.snapshot;
        if (snapshot.track != null) {
          unawaited(_appState.playback.resume());
        } else {
          final currentItem = _appState.queue.snapshot.currentItem;
          if (currentItem != null) {
            unawaited(
              _appState.playback.play(
                currentItem.track,
                origin: currentItem.origin,
              ),
            );
          }
        }
      case PressedButton.pause:
        unawaited(_appState.playback.pause());
      case PressedButton.stop:
        unawaited(_appState.playback.stop());
      case PressedButton.next:
        unawaited(_appState.queue.next());
      case PressedButton.previous:
        unawaited(_appState.queue.previous());
      case PressedButton.fastForward:
      case PressedButton.rewind:
      case PressedButton.record:
      case PressedButton.channelUp:
      case PressedButton.channelDown:
        break;
    }
  }

  static String? _validThumbnailUrl(Track track) {
    if (track.thumbnails.isEmpty) return null;
    final candidate = track.thumbnails.last.url.trim();
    final uri = Uri.tryParse(candidate);
    if (uri == null ||
        !(uri.scheme == 'https' || uri.scheme == 'http') ||
        uri.host.isEmpty) {
      return null;
    }
    return candidate;
  }

  void _syncFromPlayback() {
    final smtc = _smtc;
    if (smtc == null || _disposed) return;

    final snapshot = _appState.playback.snapshot;
    final track = snapshot.track;
    final phaseChanged = snapshot.phase != _lastPhase;
    final thumbUrl = track != null ? _validThumbnailUrl(track) : null;
    final metadataSignature = track == null
        ? null
        : '${track.videoId}|${track.title}|${track.artistLabel}|${track.album?.name ?? ''}|${thumbUrl ?? ''}';
    final trackChanged = metadataSignature != _lastMetadataSignature;

    if (trackChanged) {
      _lastMetadataSignature = metadataSignature;
      if (track != null) {
        unawaited(
          smtc
              .updateMetadata(
                MusicMetadata(
                  title: track.title,
                  artist: track.artistLabel,
                  album: track.album?.name,
                  thumbnail: thumbUrl,
                ),
              )
              .catchError((Object e) {
                _log('updateMetadata failed');
              }),
        );
      } else {
        unawaited(
          smtc.clearMetadata().catchError((Object e) {
            _log('clearMetadata error: $e');
          }),
        );
      }
    }

    if (phaseChanged) {
      _lastPhase = snapshot.phase;
      final smtcStatus = switch (snapshot.phase) {
        PlaybackPhase.playing => PlaybackStatus.playing,
        PlaybackPhase.paused => PlaybackStatus.paused,
        PlaybackPhase.resolving ||
        PlaybackPhase.buffering => PlaybackStatus.changing,
        PlaybackPhase.idle ||
        PlaybackPhase.stopped ||
        PlaybackPhase.error => PlaybackStatus.stopped,
      };
      unawaited(
        smtc.setPlaybackStatus(smtcStatus).catchError((Object e) {
          _log('setPlaybackStatus error: $e');
        }),
      );
    }

    final now = DateTime.now();
    if (phaseChanged ||
        trackChanged ||
        now.difference(_lastTimelinePush) >= const Duration(seconds: 1)) {
      _lastTimelinePush = now;
      final endMs = snapshot.duration.inMilliseconds < 0
          ? 0
          : snapshot.duration.inMilliseconds;
      final rawPosMs = snapshot.position.inMilliseconds < 0
          ? 0
          : snapshot.position.inMilliseconds;
      final posMs = endMs > 0 ? rawPosMs.clamp(0, endMs) : rawPosMs;
      unawaited(
        smtc
            .updateTimeline(
              PlaybackTimeline(
                startTimeMs: 0,
                endTimeMs: endMs,
                positionMs: posMs,
                minSeekTimeMs: endMs > 0 ? 0 : null,
                maxSeekTimeMs: endMs > 0 ? endMs : null,
              ),
            )
            .catchError((Object e) {
              _log('updateTimeline error: $e');
            }),
      );
    }
  }

  @override
  Future<void> dispose() async {
    if (_disposed) return;
    _disposed = true;
    _appState.playback.removeListener(_syncFromPlayback);
    _appState.settings.removeListener(_syncFromPlayback);
    await _buttonSub?.cancel();
    _buttonSub = null;
    final smtc = _smtc;
    _smtc = null;
    if (smtc != null) {
      try {
        await smtc.dispose();
      } catch (_) {}
    }
  }
}
