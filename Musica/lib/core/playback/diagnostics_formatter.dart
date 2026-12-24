/// Privacy-safe diagnostic log sanitizer and plain-text report formatter.
///
/// Ownership: `lib/core/playback/`. Pure Dart; never imports Flutter UI or I/O.
/// Strips cookies, tokens, signed googlevideo parameters, email addresses, and
/// local user profile paths so users can safely share diagnostics for debugging.
library;

final RegExp _googleVideoUrlRegex = RegExp(
  r'https://[^\s]+\.googlevideo\.com/videoplayback\?[^\s]+',
  caseSensitive: false,
);

final RegExp _sensitiveHeaderRegex = RegExp(
  r'(authorization|cookie|sapisid|__secure-[a-z0-9_-]+|x-goog-pageid|token|api[_-]?key|password)\s*[:=]\s*[^\s,;]+',
  caseSensitive: false,
);

final RegExp _windowsUserPathRegex = RegExp(
  r'[A-Za-z]:\\Users\\[^\\\s]+',
  caseSensitive: false,
);

final RegExp _unixUserPathRegex = RegExp(r'/(?:Users|home)/[^/\s]+');

final RegExp _emailRegex = RegExp(
  r'[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}',
);

/// Scrubs sensitive session tokens, cookies, emails, and user home directories
/// from a single diagnostic log line while keeping HTTP codes, client names,
/// and error messages readable.
String sanitizeDiagnosticLine(String raw) {
  var cleaned = raw.trim();
  if (cleaned.isEmpty) return '';

  cleaned = cleaned.replaceAllMapped(_googleVideoUrlRegex, (match) {
    final uri = Uri.tryParse(match.group(0)!);
    if (uri == null) return 'https://googlevideo.com/videoplayback?...';
    final itag = uri.queryParameters['itag'] ?? '?';
    final client = uri.queryParameters['c'] ?? '?';
    return 'https://${uri.host}/videoplayback?itag=$itag&c=$client&...';
  });

  cleaned = cleaned.replaceAllMapped(
    _sensitiveHeaderRegex,
    (m) => '${m.group(1)}=REDACTED',
  );
  cleaned = cleaned.replaceAll(_windowsUserPathRegex, '<user-dir>');
  cleaned = cleaned.replaceAll(_unixUserPathRegex, '<user-dir>');
  cleaned = cleaned.replaceAll(_emailRegex, '<redacted-email>');
  return cleaned;
}

/// Maps a raw download failure message into a short, user-readable, privacy-safe
/// reason label suitable for compact UI rows.
String summarizeDownloadFailure(String? rawError) {
  final text = (rawError ?? '').trim();
  if (text.isEmpty) return 'Download failed';
  final lower = text.toLowerCase();
  if (lower.contains('auth_required') ||
      lower.contains('innertubeauthexception') ||
      lower.contains('sign in') ||
      lower.contains('login_required')) {
    return 'Sign in required';
  }
  if (lower.contains('hls-only')) {
    return 'HLS-only stream (not downloadable)';
  }
  if (lower.contains('timed out') || lower.contains('timeoutexception')) {
    return 'Network timeout';
  }
  if (lower.contains('http 403') || lower.contains('status 403')) {
    return 'Access blocked (HTTP 403)';
  }
  if (lower.contains('socketexception') ||
      lower.contains('network error') ||
      lower.contains('clientexception')) {
    return 'Network error';
  }
  if (lower.contains('all_clients_failed') ||
      lower.contains('probe_failed') ||
      lower.contains('no reachable audio stream')) {
    return 'Stream unavailable or blocked';
  }
  return 'Download error';
}

/// Builds a compact, privacy-safe plain-text diagnostic report ready to paste
/// into GitHub Issues or support messages.
String buildDiagnosticReport({
  required DateTime timestampUtc,
  required String appVersion,
  required String osVersion,
  required bool isAuthenticated,
  required int accountCount,
  required String audioDeviceId,
  required int audioDeviceCount,
  required int engineInstanceId,
  required String playbackPhase,
  required String? resolvedByClient,
  required String? activeVideoId,
  required Duration position,
  required Duration duration,
  required Duration bufferedPosition,
  required String? lastError,
  required List<String> failedDownloads,
  required List<String> recentLogs,
  int maxLogs = 80,
}) {
  String fmtDur(Duration d) {
    final total = d.inSeconds < 0 ? 0 : d.inSeconds;
    final m = total ~/ 60;
    final s = (total % 60).toString().padLeft(2, '0');
    return '$m:$s';
  }

  final buf = StringBuffer()
    ..writeln('Sona Diagnostics Report')
    ..writeln('Timestamp (UTC): ${timestampUtc.toUtc().toIso8601String()}')
    ..writeln('App Version: $appVersion')
    ..writeln('OS: ${sanitizeDiagnosticLine(osVersion)}')
    ..writeln(
      'Signed In: ${isAuthenticated ? "yes" : "no"} (accounts: $accountCount)',
    )
    ..writeln(
      'Audio Output: ${sanitizeDiagnosticLine(audioDeviceId)} (devices: $audioDeviceCount)',
    )
    ..writeln('Audio Engine Instance: #$engineInstanceId')
    ..writeln(
      'Playback: phase=$playbackPhase | client=${resolvedByClient ?? "none"} | '
      'pos=${fmtDur(position)}/${fmtDur(duration)} | buffered=${fmtDur(bufferedPosition)}',
    )
    ..writeln('Active Video ID: ${activeVideoId ?? "none"}');

  final cleanLastError = lastError == null
      ? ''
      : sanitizeDiagnosticLine(lastError);
  buf.writeln(
    'Last Playback Error: ${cleanLastError.isEmpty ? "none" : cleanLastError}',
  );

  if (failedDownloads.isEmpty) {
    buf.writeln('Failed Downloads: 0');
  } else {
    buf.writeln('Failed Downloads: ${failedDownloads.length}');
    for (final entry in failedDownloads.take(5)) {
      buf.writeln('  - ${sanitizeDiagnosticLine(entry)}');
    }
  }

  final safeLogs = recentLogs
      .map(sanitizeDiagnosticLine)
      .where((line) => line.isNotEmpty)
      .toList(growable: false);
  buf.writeln();
  buf.writeln('Recent Events (${safeLogs.length}/$maxLogs):');
  if (safeLogs.isEmpty) {
    buf.writeln('  (no events recorded yet)');
  } else {
    for (final line in safeLogs) {
      buf.writeln('  $line');
    }
  }

  return buf.toString().trimRight();
}
