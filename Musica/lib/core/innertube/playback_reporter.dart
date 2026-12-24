/// Best-effort, gated YouTube playback/watchtime beacon reporter (`ARCHITECTURE.md` §6).
///
/// Ownership: `lib/core/innertube/`. Pure Dart; never blocks playback or throws into callers.
/// Hard gate: emits ZERO HTTP requests whenever [isEnabled] returns `false`.
library;

import 'dart:async';

import 'package:http/http.dart' as http;
import 'package:ytmusic_client/core/config/app_config.dart';
import 'package:ytmusic_client/core/innertube/auth.dart';
import 'package:ytmusic_client/core/innertube/models/models.dart';
import 'package:ytmusic_client/core/innertube/watchtime_urls.dart';

final class ReportingBeaconRecord {
  const ReportingBeaconRecord({
    required this.timestamp,
    required this.kind,
    required this.sanitizedUrl,
    required this.succeeded,
    this.statusCode,
    this.error,
  });

  final DateTime timestamp;
  final String kind;
  final String sanitizedUrl;
  final bool succeeded;
  final int? statusCode;
  final String? error;
}

final class ReportingStatus {
  const ReportingStatus({
    required this.enabled,
    this.emittedCount = 0,
    this.droppedCount = 0,
    this.errorCount = 0,
    this.recentBeacons = const [],
  });

  final bool enabled;
  final int emittedCount;
  final int droppedCount;
  final int errorCount;
  final List<ReportingBeaconRecord> recentBeacons;
}

final class PlaybackReporter {
  PlaybackReporter({
    required this._httpClient,
    required this._auth,
    required this._config,
    required this._isEnabled,
    DateTime Function()? now,
    this.pingInterval = const Duration(seconds: 30),
    this.retryDelay = const Duration(milliseconds: 500),
    this.maxRecentBeacons = 5,
    Future<void> Function(Duration)? sleep,
    this._onStatusChanged,
  }) : _now = now ?? DateTime.now,
       _sleep = sleep ?? Future<void>.delayed;

  final http.Client _httpClient;
  final AuthStrategy _auth;
  final AppConfig _config;
  final bool Function() _isEnabled;
  final DateTime Function() _now;
  final Duration pingInterval;
  final Duration retryDelay;
  final int maxRecentBeacons;
  final Future<void> Function(Duration) _sleep;
  final void Function(ReportingStatus status)? _onStatusChanged;

  Track? _activeTrack;
  PlaybackTrackingInfo? _activeTracking;
  DateTime? _episodeWallStart;
  Duration _segmentStart = Duration.zero;
  Duration _lastMediaPosition = Duration.zero;
  Duration _accumulatedSincePing = Duration.zero;
  bool _hasOpenSegment = false;

  int _emittedCount = 0;
  int _droppedCount = 0;
  int _errorCount = 0;
  final List<ReportingBeaconRecord> _recentBeacons = [];

  ReportingStatus get status => ReportingStatus(
    enabled: _isEnabled(),
    emittedCount: _emittedCount,
    droppedCount: _droppedCount,
    errorCount: _errorCount,
    recentBeacons: List<ReportingBeaconRecord>.unmodifiable(_recentBeacons),
  );

  void notifyGateChanged() {
    _emitStatus();
  }

  Future<void> onTrackStart({
    required Track track,
    required StreamInfo streamInfo,
    Duration startPosition = Duration.zero,
  }) async {
    _activeTrack = track;
    _activeTracking = streamInfo.playbackTracking;
    _episodeWallStart = _now().toUtc();
    _segmentStart = startPosition;
    _lastMediaPosition = startPosition;
    _accumulatedSincePing = Duration.zero;
    _hasOpenSegment = true;

    if (!_isEnabled()) {
      _emitStatus();
      return;
    }

    final tracking = _activeTracking;
    if (tracking == null) {
      return;
    }
    final uri = buildPlaybackPingUrl(
      tracking: tracking,
      videoId: track.videoId,
      clientName: _config.browseIdentity.clientName,
      clientVersion: _config.browseIdentity.clientVersion,
    );
    if (uri == null) {
      _droppedCount++;
      _emitStatus();
      return;
    }
    await _sendBeacon(kind: 'playback', uri: uri);
  }

  Future<void> onPositionTick(
    Duration position, {
    required bool playing,
  }) async {
    if (!playing || _activeTrack == null || _activeTracking == null) {
      return;
    }
    if (!_hasOpenSegment) {
      _segmentStart = position;
      _lastMediaPosition = position;
      _accumulatedSincePing = Duration.zero;
      _hasOpenSegment = true;
      return;
    }

    final delta = position - _lastMediaPosition;
    if (delta > Duration.zero && delta <= const Duration(seconds: 5)) {
      _accumulatedSincePing += delta;
      _lastMediaPosition = position;
    } else if (delta > const Duration(seconds: 5)) {
      // Treat large forward jump without explicit seek callback as a segment reset.
      _segmentStart = position;
      _lastMediaPosition = position;
      _accumulatedSincePing = Duration.zero;
      return;
    }

    if (_accumulatedSincePing >= pingInterval) {
      await _flushWatchtime(endPosition: position, isFinal: false);
      _segmentStart = position;
      _accumulatedSincePing = Duration.zero;
    }
  }

  Future<void> onPause(Duration position) async {
    if (!_hasOpenSegment) return;
    final endPos = position >= _segmentStart ? position : _lastMediaPosition;
    await _flushWatchtime(endPosition: endPos, isFinal: true);
    _hasOpenSegment = false;
    _accumulatedSincePing = Duration.zero;
  }

  Future<void> onSeek(Duration fromPosition, Duration toPosition) async {
    if (_hasOpenSegment && fromPosition > _segmentStart) {
      await _flushWatchtime(endPosition: fromPosition, isFinal: false);
    }
    _segmentStart = toPosition;
    _lastMediaPosition = toPosition;
    _accumulatedSincePing = Duration.zero;
    _hasOpenSegment = true;
  }

  Future<void> onTrackEnd(Duration finalPosition) async {
    Uri? watchtimeUri;
    var dropped = false;
    if (_hasOpenSegment && _isEnabled()) {
      final track = _activeTrack;
      final tracking = _activeTracking;
      final endPos = finalPosition >= _segmentStart
          ? finalPosition
          : _lastMediaPosition;
      if (track != null && tracking != null && endPos > _segmentStart) {
        final wallStart = _episodeWallStart ?? _now().toUtc();
        final elapsed = _now().toUtc().difference(wallStart);
        watchtimeUri = buildWatchtimePingUrl(
          tracking: tracking,
          videoId: track.videoId,
          segmentStart: _segmentStart,
          segmentEnd: endPos,
          currentMediaTime: endPos,
          realTimeElapsed: elapsed.isNegative ? Duration.zero : elapsed,
          isFinal: true,
          clientName: _config.browseIdentity.clientName,
          clientVersion: _config.browseIdentity.clientVersion,
        );
        if (watchtimeUri == null) {
          dropped = true;
        }
      }
    }
    _activeTrack = null;
    _activeTracking = null;
    _episodeWallStart = null;
    _hasOpenSegment = false;
    _accumulatedSincePing = Duration.zero;
    if (dropped) {
      _droppedCount++;
      _emitStatus();
      return;
    }
    if (watchtimeUri != null) {
      await _sendBeacon(kind: 'watchtime', uri: watchtimeUri);
    }
  }

  Future<void> _flushWatchtime({
    required Duration endPosition,
    required bool isFinal,
  }) async {
    if (!_isEnabled()) {
      return;
    }
    final track = _activeTrack;
    final tracking = _activeTracking;
    if (track == null || tracking == null) {
      return;
    }
    if (endPosition <= _segmentStart) {
      return;
    }

    final wallStart = _episodeWallStart ?? _now().toUtc();
    final elapsed = _now().toUtc().difference(wallStart);
    final uri = buildWatchtimePingUrl(
      tracking: tracking,
      videoId: track.videoId,
      segmentStart: _segmentStart,
      segmentEnd: endPosition,
      currentMediaTime: endPosition,
      realTimeElapsed: elapsed.isNegative ? Duration.zero : elapsed,
      isFinal: isFinal,
      clientName: _config.browseIdentity.clientName,
      clientVersion: _config.browseIdentity.clientVersion,
    );
    if (uri == null) {
      _droppedCount++;
      _emitStatus();
      return;
    }
    await _sendBeacon(kind: 'watchtime', uri: uri);
  }

  Future<void> _sendBeacon({required String kind, required Uri uri}) async {
    if (!_isEnabled()) {
      return;
    }

    final headers = <String, String>{
      'User-Agent': _config.browseIdentity.userAgent,
      if (_config.browseIdentity.origin != null)
        'Origin': _config.browseIdentity.origin!,
      if (_config.browseIdentity.referer != null)
        'Referer': _config.browseIdentity.referer!,
      if (_auth.isAuthenticated)
        ..._auth.buildHeaders(origin: _config.musicOrigin),
    };

    final sanitized = sanitizeBeaconUrlForLog(uri);
    int? lastStatusCode;
    String? lastError;

    // Best-effort: initial attempt + at most 1 retry on transient failure.
    for (var attempt = 0; attempt < 2; attempt++) {
      try {
        final response = await _httpClient
            .get(uri, headers: headers)
            .timeout(_config.requestTimeout);
        lastStatusCode = response.statusCode;

        if (response.statusCode >= 200 && response.statusCode < 300) {
          _emittedCount++;
          _pushRecord(
            ReportingBeaconRecord(
              timestamp: _now().toUtc(),
              kind: kind,
              sanitizedUrl: sanitized,
              succeeded: true,
              statusCode: response.statusCode,
            ),
          );
          return;
        }

        lastError = 'HTTP ${response.statusCode}';
        final transient =
            response.statusCode == 429 ||
            (response.statusCode >= 500 && response.statusCode < 600);
        if (transient && attempt == 0) {
          await _sleep(retryDelay);
          continue;
        }
        break;
      } catch (e) {
        lastError = e.toString();
        if (attempt == 0) {
          await _sleep(retryDelay);
          continue;
        }
        break;
      }
    }

    _droppedCount++;
    _errorCount++;
    _pushRecord(
      ReportingBeaconRecord(
        timestamp: _now().toUtc(),
        kind: kind,
        sanitizedUrl: sanitized,
        succeeded: false,
        statusCode: lastStatusCode,
        error: lastError,
      ),
    );
  }

  void _pushRecord(ReportingBeaconRecord record) {
    _recentBeacons.insert(0, record);
    if (_recentBeacons.length > maxRecentBeacons) {
      _recentBeacons.removeRange(maxRecentBeacons, _recentBeacons.length);
    }
    _emitStatus();
  }

  void _emitStatus() {
    _onStatusChanged?.call(status);
  }
}
