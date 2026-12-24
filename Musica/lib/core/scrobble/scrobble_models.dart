/// Domain models and YouTube Music metadata cleanup for scrobbling.
///
/// Ownership: `lib/core/scrobble/`. Pure Dart; never imports Flutter UI libraries.
library;

import 'package:ytmusic_client/core/innertube/models/models.dart';
import 'package:ytmusic_client/core/scrobble/scrobble_config.dart';

enum ScrobbleProvider {
  listenBrainz('listenbrainz');

  const ScrobbleProvider(this.storageKey);
  final String storageKey;

  static ScrobbleProvider? fromStorageKey(String raw) {
    final normalized = raw.trim().toLowerCase();
    for (final p in values) {
      if (p.storageKey == normalized) return p;
    }
    return null;
  }
}

final RegExp _topicSuffixPattern = RegExp(
  r'\s*[-–—]\s*topic\s*$',
  caseSensitive: false,
);

/// Strips YouTube Music auto-generated channel suffixes (e.g. `" - Topic"`)
/// from an artist display string.
String cleanScrobbleArtist(String raw) {
  final trimmed = raw.trim();
  if (trimmed.isEmpty) return '';
  final parts = trimmed.split(RegExp(r'\s*,\s*'));
  final cleaned = <String>[];
  for (final part in parts) {
    final cleanPart = part.replaceFirst(_topicSuffixPattern, '').trim();
    if (cleanPart.isNotEmpty) {
      cleaned.add(cleanPart);
    }
  }
  return cleaned.join(', ');
}

/// Cleans a track title for scrobble submission.
String cleanScrobbleTitle(String raw) => raw.trim();

/// Computes the standard scrobble threshold in milliseconds:
/// track must be `>= 30s`, and listened active time must reach `>= 50%` of
/// duration OR `>= 4 minutes` (whichever comes first).
/// Returns `null` if the track is too short (`< 30s`) to scrobble.
int? computeScrobbleThresholdMs(int trackDurationMs) {
  if (trackDurationMs < kScrobbleMinTrackDuration.inMilliseconds) {
    return null;
  }
  final halfMs = (trackDurationMs * kScrobbleDurationRatio).round();
  final capMs = kScrobbleMaxListenThreshold.inMilliseconds;
  return halfMs < capMs ? halfMs : capMs;
}

final class ScrobbleTrack {
  const ScrobbleTrack({
    required this.artist,
    required this.title,
    this.album,
    required this.durationSeconds,
    required this.startedAtSeconds,
    this.videoId,
  });

  factory ScrobbleTrack.fromTrack(
    Track track, {
    required int startedAtSeconds,
    Duration? durationOverride,
  }) {
    final effectiveDuration =
        (durationOverride != null && durationOverride > Duration.zero)
        ? durationOverride
        : track.duration;
    final rawArtist = track.artists.isNotEmpty
        ? track.artists.map((a) => a.name).join(', ')
        : track.artistLabel;
    final cleanedArtist = cleanScrobbleArtist(rawArtist);
    final albumName = track.album?.name.trim();
    return ScrobbleTrack(
      artist: cleanedArtist.isNotEmpty ? cleanedArtist : 'Unknown Artist',
      title: cleanScrobbleTitle(track.title),
      album: (albumName != null && albumName.isNotEmpty) ? albumName : null,
      durationSeconds: effectiveDuration.inSeconds < 0
          ? 0
          : effectiveDuration.inSeconds,
      startedAtSeconds: startedAtSeconds,
      videoId: track.videoId.trim().isNotEmpty ? track.videoId.trim() : null,
    );
  }

  final String artist;
  final String title;
  final String? album;
  final int durationSeconds;
  final int startedAtSeconds;
  final String? videoId;

  bool get isValid =>
      artist.trim().isNotEmpty &&
      title.trim().isNotEmpty &&
      durationSeconds >= kScrobbleMinTrackDuration.inSeconds;
}

final class PendingScrobbleRecord {
  const PendingScrobbleRecord({
    required this.id,
    required this.profileId,
    required this.provider,
    required this.track,
    required this.attempts,
    required this.nextRetryAtMs,
    this.lastError,
    required this.createdAtMs,
  });

  final String id;
  final String profileId;
  final ScrobbleProvider provider;
  final ScrobbleTrack track;
  final int attempts;
  final int nextRetryAtMs;
  final String? lastError;
  final int createdAtMs;
}

final class ScrobbleProfileStatus {
  const ScrobbleProfileStatus({
    this.listenBrainzEnabled = false,
    this.listenBrainzConnected = false,
    this.listenBrainzUsername,
    this.listenBrainzBaseUrl = kDefaultListenBrainzBaseUrl,
    this.pendingQueueCount = 0,
    this.busy = false,
  });

  final bool listenBrainzEnabled;
  final bool listenBrainzConnected;
  final String? listenBrainzUsername;
  final String listenBrainzBaseUrl;
  final int pendingQueueCount;
  final bool busy;

  ScrobbleProfileStatus copyWith({
    bool? listenBrainzEnabled,
    bool? listenBrainzConnected,
    String? listenBrainzUsername,
    bool clearListenBrainzUsername = false,
    String? listenBrainzBaseUrl,
    int? pendingQueueCount,
    bool? busy,
  }) => ScrobbleProfileStatus(
    listenBrainzEnabled: listenBrainzEnabled ?? this.listenBrainzEnabled,
    listenBrainzConnected: listenBrainzConnected ?? this.listenBrainzConnected,
    listenBrainzUsername: clearListenBrainzUsername
        ? null
        : (listenBrainzUsername ?? this.listenBrainzUsername),
    listenBrainzBaseUrl: listenBrainzBaseUrl ?? this.listenBrainzBaseUrl,
    pendingQueueCount: pendingQueueCount ?? this.pendingQueueCount,
    busy: busy ?? this.busy,
  );
}

final class ScrobbleApiException implements Exception {
  const ScrobbleApiException(
    this.message, {
    this.permanent = false,
    this.statusCode,
  });

  final String message;
  final bool permanent;
  final int? statusCode;

  @override
  String toString() => message;
}
