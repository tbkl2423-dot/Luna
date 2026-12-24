/// Pure `cpn` generator, host/scheme validator, and parameter builder for YouTube `playbackTracking` URLs.
///
/// Ownership: `lib/core/innertube/`. Pure Dart, no I/O; unit-tested offline.
library;

import 'dart:math';

import 'package:ytmusic_client/core/innertube/models/models.dart';

const String _cpnAlphabet =
    'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_';
const int kCpnLength = 16;

/// Generates a 16-character URL-safe YouTube Client Playback Nonce (`[A-Za-z0-9_-]`).
String generateCpn([Random? random]) {
  final rng = random ?? Random.secure();
  return List<String>.generate(
    kCpnLength,
    (_) => _cpnAlphabet[rng.nextInt(_cpnAlphabet.length)],
    growable: false,
  ).join();
}

bool isValidCpn(String cpn) {
  return cpn.length == kCpnLength &&
      RegExp(r'^[A-Za-z0-9_-]{16}$').hasMatch(cpn);
}

/// Validates that [rawUrl] is a well-formed HTTPS URL on an official YouTube/Google host.
///
/// Rejects empty, malformed, non-HTTPS, or untrusted hosts before any network call.
Uri? parseValidTrackingUrl(String? rawUrl) {
  if (rawUrl == null) return null;
  final trimmed = rawUrl.trim();
  if (trimmed.isEmpty || RegExp(r'\s').hasMatch(trimmed)) {
    return null;
  }
  final uri = Uri.tryParse(trimmed);
  if (uri == null ||
      uri.scheme.toLowerCase() != 'https' ||
      uri.host.isEmpty ||
      uri.hasFragment) {
    return null;
  }
  final host = uri.host.toLowerCase();
  final trustedHost =
      host == 'youtube.com' ||
      host.endsWith('.youtube.com') ||
      host == 'google.com' ||
      host.endsWith('.google.com');
  if (!trustedHost) {
    return null;
  }
  return uri;
}

/// Builds the initial `videostatsPlaybackUrl` beacon URI with validated parameters.
Uri? buildPlaybackPingUrl({
  required PlaybackTrackingInfo tracking,
  required String videoId,
  String clientName = 'WEB_REMIX',
  String? clientVersion,
}) {
  if (!isValidCpn(tracking.cpn) || videoId.trim().isEmpty) {
    return null;
  }
  final base = parseValidTrackingUrl(tracking.videostatsPlaybackUrl);
  if (base == null) {
    return null;
  }

  final merged = <String, String>{
    ...base.queryParameters,
    'cpn': tracking.cpn,
    'ver': '2',
    'el': 'detailpage',
    'docid': videoId,
    'c': clientName,
    if (clientVersion != null && clientVersion.isNotEmpty)
      'cver': clientVersion,
  };
  return base.replace(queryParameters: merged);
}

/// Builds a periodic or final `videostatsWatchtimeUrl` beacon URI.
Uri? buildWatchtimePingUrl({
  required PlaybackTrackingInfo tracking,
  required String videoId,
  required Duration segmentStart,
  required Duration segmentEnd,
  required Duration currentMediaTime,
  required Duration realTimeElapsed,
  bool isFinal = false,
  String clientName = 'WEB_REMIX',
  String? clientVersion,
}) {
  if (!isValidCpn(tracking.cpn) || videoId.trim().isEmpty) {
    return null;
  }
  final base = parseValidTrackingUrl(tracking.videostatsWatchtimeUrl);
  if (base == null) {
    return null;
  }

  final startSec = _clampNonNegativeSeconds(segmentStart);
  final endSec = _clampNonNegativeSeconds(segmentEnd);
  final safeEnd = endSec < startSec ? startSec : endSec;
  final cmtSec = _clampNonNegativeSeconds(currentMediaTime);
  final rtSec = _clampNonNegativeSeconds(realTimeElapsed);

  final merged = <String, String>{
    ...base.queryParameters,
    'cpn': tracking.cpn,
    'ver': '2',
    'el': 'detailpage',
    'docid': videoId,
    'st': _formatSeconds(startSec),
    'et': _formatSeconds(safeEnd),
    'cmt': _formatSeconds(cmtSec),
    'rt': _formatSeconds(rtSec),
    'state': isFinal ? 'paused' : 'playing',
    'c': clientName,
    if (clientVersion != null && clientVersion.isNotEmpty)
      'cver': clientVersion,
    if (isFinal) 'final': '1',
  };
  return base.replace(queryParameters: merged);
}

/// Returns a display-safe sanitized URL string redacting tracking/session tokens.
String sanitizeBeaconUrlForLog(Uri uri) {
  const redactKeys = {'cpn', 'ei', 'plid', 'sig', 'lsig', 's', 'token'};
  final cleaned = <String, String>{};
  for (final entry in uri.queryParameters.entries) {
    cleaned[entry.key] = redactKeys.contains(entry.key.toLowerCase())
        ? 'REDACTED'
        : entry.value;
  }
  return uri.replace(queryParameters: cleaned).toString();
}

double _clampNonNegativeSeconds(Duration d) {
  final ms = d.inMilliseconds;
  return ms <= 0 ? 0.0 : ms / 1000.0;
}

String _formatSeconds(double seconds) {
  final fixed = seconds.toStringAsFixed(3);
  var trimmed = fixed.replaceFirst(RegExp(r'0+$'), '');
  if (trimmed.endsWith('.')) {
    trimmed = trimmed.substring(0, trimmed.length - 1);
  }
  return trimmed;
}
