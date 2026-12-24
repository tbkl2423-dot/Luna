/// Discord Rich Presence coordinator (`lib/state/`).
///
/// Ownership: `lib/state/`. Foundation-only reactivity (`ChangeNotifier`).
library;

import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:flutter/foundation.dart';
import 'package:ytmusic_client/core/discord/discord_rpc_config.dart';
import 'package:ytmusic_client/core/discord/discord_rpc_models.dart';
import 'package:ytmusic_client/core/discord/discord_rpc_transport.dart';
import 'package:ytmusic_client/state/models/models.dart';

final class DiscordRpcState extends ChangeNotifier {
  DiscordRpcState({
    required this._transport,
    this.bundledAppId = kDiscordAppId,
    DateTime Function()? now,
    int? processId,
  }) : _now = now ?? DateTime.now,
       _processId = processId ?? pid;

  final DiscordRpcTransport _transport;
  final String bundledAppId;
  final DateTime Function() _now;
  final int _processId;

  DiscordRpcSettings _settings = const DiscordRpcSettings();
  Track? _lastTrack;
  PlaybackPhase _lastPhase = PlaybackPhase.idle;
  Duration _lastPosition = Duration.zero;
  Duration _lastDuration = Duration.zero;
  DateTime? _lastSentAt;
  String? _lastSentSignature;
  int _nonceCounter = 0;
  bool _disposed = false;

  DiscordRpcSettings get settings => _settings;
  bool get enabled => _settings.enabled;
  bool get showWhenPaused => _settings.showWhenPaused;
  bool get showListenButton => _settings.showListenButton;
  String get customApplicationId => _settings.customApplicationId;
  String get effectiveApplicationId =>
      _settings.resolveApplicationId(bundledAppId: bundledAppId);
  bool get isConfigured => effectiveApplicationId.isNotEmpty;
  bool get hasBundledAppId => bundledAppId.trim().isNotEmpty;

  void applySettings(DiscordRpcSettings next) {
    if (_disposed) return;
    final prevAppId = effectiveApplicationId;
    final wasEnabled = _settings.enabled;
    _settings = next;
    notifyListeners();

    final nextAppId = effectiveApplicationId;
    if (!next.enabled || nextAppId.isEmpty) {
      _lastSentSignature = null;
      if (wasEnabled && prevAppId.isNotEmpty) {
        unawaited(_clearAndDisconnect(prevAppId));
      } else {
        unawaited(_transport.disconnect());
      }
      return;
    }

    // Re-push immediately with updated flags/App ID.
    _lastSentSignature = null;
    unawaited(_syncNow(force: true));
  }

  /// Called when playback state changes (track, play/pause, duration, or seek).
  void onPlaybackUpdated(
    PlaybackSnapshot snapshot, {
    bool forceSeekSync = false,
  }) {
    if (_disposed) return;
    final prevTrackId = _lastTrack?.videoId;
    final prevPhase = _lastPhase;
    final prevPos = _lastPosition;
    final prevDur = _lastDuration;

    _lastTrack = snapshot.track;
    _lastPhase = snapshot.phase;
    _lastPosition = snapshot.position;
    _lastDuration = snapshot.duration;

    if (!_settings.enabled || effectiveApplicationId.isEmpty) {
      return;
    }

    final trackChanged = prevTrackId != snapshot.track?.videoId;
    final phaseChanged = prevPhase != snapshot.phase;
    final durChanged =
        snapshot.duration > Duration.zero && prevDur != snapshot.duration;
    // Detect seeks (> 2.5s divergence from expected wall-clock elapsed).
    var seekDetected = forceSeekSync;
    if (!seekDetected &&
        !trackChanged &&
        snapshot.phase == PlaybackPhase.playing &&
        _lastSentAt != null) {
      final elapsedMs = _now().toUtc().difference(_lastSentAt!).inMilliseconds;
      final expectedPosMs = prevPos.inMilliseconds + elapsedMs;
      if ((snapshot.position.inMilliseconds - expectedPosMs).abs() > 2500) {
        seekDetected = true;
      }
    }

    if (trackChanged || phaseChanged || durChanged || seekDetected) {
      unawaited(_syncNow(force: seekDetected || durChanged));
    }
  }

  Future<void> clearPresence() async {
    _lastSentSignature = null;
    final appId = effectiveApplicationId;
    if (appId.isEmpty) {
      await _transport.disconnect();
      return;
    }
    final clearPayload = jsonEncode(
      buildDiscordClearActivityPayload(
        processId: _processId,
        nonce: _nextNonce(),
      ),
    );
    await _transport.clearActivity(
      clientId: appId,
      clearPayloadJson: clearPayload,
    );
  }

  Future<void> _clearAndDisconnect(String appId) async {
    final clearPayload = jsonEncode(
      buildDiscordClearActivityPayload(
        processId: _processId,
        nonce: _nextNonce(),
      ),
    );
    await _transport.clearActivity(
      clientId: appId,
      clearPayloadJson: clearPayload,
    );
    await _transport.disconnect();
  }

  Future<void> _syncNow({bool force = false}) async {
    if (_disposed) return;
    final appId = effectiveApplicationId;
    if (!_settings.enabled || appId.isEmpty) return;

    final track = _lastTrack;
    final isPlaying = _lastPhase == PlaybackPhase.playing;
    final isPaused = _lastPhase == PlaybackPhase.paused;
    final shouldShow =
        track != null && (isPlaying || (isPaused && _settings.showWhenPaused));

    if (!shouldShow) {
      if (_lastSentSignature != 'cleared' || force) {
        _lastSentSignature = 'cleared';
        _lastSentAt = _now().toUtc();
        final clearPayload = jsonEncode(
          buildDiscordClearActivityPayload(
            processId: _processId,
            nonce: _nextNonce(),
          ),
        );
        await _transport.clearActivity(
          clientId: appId,
          clearPayloadJson: clearPayload,
        );
      }
      return;
    }

    final signature =
        '$appId|${track.videoId}|${track.title}|${track.artistLabel}|'
        '$isPlaying|${_settings.showWhenPaused}|${_settings.showListenButton}|'
        '${_lastDuration.inSeconds}';
    if (!force && signature == _lastSentSignature) {
      return;
    }

    final nowUtc = _now().toUtc();
    _lastSentSignature = signature;
    _lastSentAt = nowUtc;
    final payload = buildDiscordSetActivityPayload(
      processId: _processId,
      nonce: _nextNonce(),
      track: track,
      isPlaying: isPlaying,
      position: _lastPosition,
      duration: _lastDuration,
      nowUtc: nowUtc,
      showWhenPaused: _settings.showWhenPaused,
      showListenButton: _settings.showListenButton,
    );
    await _transport.updateActivity(
      clientId: appId,
      payloadJson: jsonEncode(payload),
    );
  }

  String _nextNonce() => 'sona-${++_nonceCounter}';

  @override
  void dispose() {
    if (_disposed) return;
    _disposed = true;
    final appId = effectiveApplicationId;
    if (_settings.enabled && appId.isNotEmpty) {
      unawaited(_clearAndDisconnect(appId));
    } else {
      unawaited(_transport.dispose());
    }
    super.dispose();
  }
}
