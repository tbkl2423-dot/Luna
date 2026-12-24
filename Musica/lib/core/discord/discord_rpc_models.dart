/// Activity payload builder and settings model for Discord Rich Presence.
///
/// Ownership: `lib/core/discord/`. Pure Dart; never imports Flutter UI libraries.
library;

import 'package:ytmusic_client/core/discord/discord_rpc_config.dart';
import 'package:ytmusic_client/core/innertube/models/models.dart';

final class DiscordRpcSettings {
  const DiscordRpcSettings({
    this.enabled = false,
    this.showWhenPaused = false,
    this.showListenButton = true,
    this.customApplicationId = '',
  });

  final bool enabled;
  final bool showWhenPaused;
  final bool showListenButton;
  final String customApplicationId;

  String resolveApplicationId({String bundledAppId = kDiscordAppId}) {
    final custom = customApplicationId.trim();
    if (custom.isNotEmpty) return custom;
    return bundledAppId.trim();
  }

  bool hasConfiguredApplicationId({String bundledAppId = kDiscordAppId}) =>
      resolveApplicationId(bundledAppId: bundledAppId).isNotEmpty;

  DiscordRpcSettings copyWith({
    bool? enabled,
    bool? showWhenPaused,
    bool? showListenButton,
    String? customApplicationId,
  }) => DiscordRpcSettings(
    enabled: enabled ?? this.enabled,
    showWhenPaused: showWhenPaused ?? this.showWhenPaused,
    showListenButton: showListenButton ?? this.showListenButton,
    customApplicationId: customApplicationId ?? this.customApplicationId,
  );
}

/// Builds a Discord `SET_ACTIVITY` command payload (`type: 2` = Listening).
///
/// Returns `activity: null` when [track] is null or when paused with
/// [showWhenPaused] disabled.
Map<String, dynamic> buildDiscordSetActivityPayload({
  required int processId,
  required String nonce,
  required Track? track,
  required bool isPlaying,
  required Duration position,
  required Duration duration,
  required DateTime nowUtc,
  required bool showWhenPaused,
  required bool showListenButton,
  String smallImageKey = kDiscordSmallImageKey,
}) {
  if (track == null || (!isPlaying && !showWhenPaused)) {
    return buildDiscordClearActivityPayload(processId: processId, nonce: nonce);
  }

  final details = _clampDiscordText(track.title, fallback: 'Listening on Sona');
  final rawArtist = track.artistLabel.trim().isNotEmpty
      ? track.artistLabel.trim()
      : 'Unknown Artist';
  final stateText = isPlaying ? rawArtist : 'Paused · $rawArtist';
  final state = _clampDiscordText(stateText, fallback: 'Sona');

  final thumbUrl = _bestHttpsThumbnail(track);
  final albumName = track.album?.name.trim() ?? '';
  final largeText = _clampDiscordText(
    albumName.isNotEmpty ? albumName : track.title,
    fallback: 'Sona',
  );

  final assets = <String, dynamic>{
    'large_image': thumbUrl ?? smallImageKey,
    'large_text': largeText,
    'small_image': smallImageKey,
    'small_text': isPlaying ? 'Sona' : 'Sona · Paused',
  };

  final activity = <String, dynamic>{
    'type': 2, // Listening
    'details': details,
    'state': state,
    'assets': assets,
  };

  if (isPlaying) {
    final nowMs = nowUtc.millisecondsSinceEpoch;
    final posMs = position.inMilliseconds < 0 ? 0 : position.inMilliseconds;
    final durMs = duration.inMilliseconds > 0
        ? duration.inMilliseconds
        : track.duration.inMilliseconds;
    final startMs = nowMs - posMs;
    final timestamps = <String, dynamic>{'start': startMs};
    if (durMs > 0) {
      timestamps['end'] = startMs + durMs;
    }
    activity['timestamps'] = timestamps;
  }

  final videoId = track.videoId.trim();
  if (showListenButton && _isValidYouTubeId(videoId)) {
    activity['buttons'] = [
      {
        'label': 'Listen on YouTube Music',
        'url': 'https://music.youtube.com/watch?v=$videoId',
      },
    ];
  }

  return {
    'cmd': 'SET_ACTIVITY',
    'args': {'pid': processId, 'activity': activity},
    'nonce': nonce,
  };
}

/// Builds a Discord `SET_ACTIVITY` clear payload (`activity: null`).
Map<String, dynamic> buildDiscordClearActivityPayload({
  required int processId,
  required String nonce,
}) => {
  'cmd': 'SET_ACTIVITY',
  'args': {'pid': processId, 'activity': null},
  'nonce': nonce,
};

String _clampDiscordText(String raw, {required String fallback}) {
  final clean = raw.trim();
  if (clean.isEmpty) return fallback;
  if (clean.length < 2) return '$clean ';
  if (clean.length > 128) return '${clean.substring(0, 125)}...';
  return clean;
}

String? _bestHttpsThumbnail(Track track) {
  for (final thumb in track.thumbnails.reversed) {
    final url = thumb.url.trim();
    if (url.startsWith('https://') && url.length <= 256) {
      return url;
    }
  }
  return null;
}

final RegExp _ytVideoIdPattern = RegExp(r'^[A-Za-z0-9_-]{6,32}$');
bool _isValidYouTubeId(String id) => _ytVideoIdPattern.hasMatch(id);
