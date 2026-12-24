/// ListenBrainz (and compatible self-hosted / Maloja) scrobbling client.
///
/// Ownership: `lib/core/scrobble/`. Pure Dart; never logs tokens.
library;

import 'dart:convert';

import 'package:http/http.dart' as http;
import 'package:ytmusic_client/core/scrobble/scrobble_config.dart';
import 'package:ytmusic_client/core/scrobble/scrobble_models.dart';

/// Builds a ListenBrainz `/1/submit-listens` JSON payload (`playing_now` or `single`).
Map<String, dynamic> buildListenBrainzPayload({
  required ScrobbleTrack track,
  required bool playingNow,
}) {
  final additionalInfo = <String, dynamic>{
    'media_player': 'Sona',
    'submission_client': 'Sona',
    if (track.durationSeconds > 0) 'duration_ms': track.durationSeconds * 1000,
    if (track.videoId != null && track.videoId!.isNotEmpty)
      'origin_url': 'https://music.youtube.com/watch?v=${track.videoId}',
  };

  final metadata = <String, dynamic>{
    'artist_name': track.artist,
    'track_name': track.title,
    if (track.album != null && track.album!.isNotEmpty)
      'release_name': track.album,
    'additional_info': additionalInfo,
  };

  final entry = <String, dynamic>{
    if (!playingNow) 'listened_at': track.startedAtSeconds,
    'track_metadata': metadata,
  };

  return {
    'listen_type': playingNow ? 'playing_now' : 'single',
    'payload': [entry],
  };
}

final class ListenBrainzClient {
  ListenBrainzClient({
    required this._httpClient,
    this.timeout = const Duration(seconds: 12),
  });

  final http.Client _httpClient;
  final Duration timeout;

  static Uri _resolveEndpoint(String? baseUrl, String pathSuffix) {
    final raw = (baseUrl ?? '').trim();
    final effective = raw.isEmpty ? kDefaultListenBrainzBaseUrl : raw;
    final trimmed = effective.endsWith('/')
        ? effective.substring(0, effective.length - 1)
        : effective;
    final parsed = Uri.tryParse('$trimmed$pathSuffix');
    if (parsed == null ||
        (parsed.scheme != 'https' && parsed.scheme != 'http') ||
        parsed.host.isEmpty) {
      throw const ScrobbleApiException(
        'Invalid ListenBrainz server URL.',
        permanent: true,
      );
    }
    return parsed;
  }

  /// Validates a user token via `GET /1/validate-token` and returns the
  /// associated ListenBrainz username.
  Future<String> validateToken({required String token, String? baseUrl}) async {
    final cleanToken = token.trim();
    if (cleanToken.isEmpty) {
      throw const ScrobbleApiException(
        'ListenBrainz token cannot be empty.',
        permanent: true,
      );
    }
    final uri = _resolveEndpoint(baseUrl, '/1/validate-token');
    final response = await _httpClient
        .get(
          uri,
          headers: {
            'Authorization': 'Token $cleanToken',
            'Accept': 'application/json',
          },
        )
        .timeout(timeout);
    if (response.statusCode == 401 || response.statusCode == 403) {
      throw const ScrobbleApiException(
        'ListenBrainz rejected this token.',
        permanent: true,
        statusCode: 401,
      );
    }
    if (response.statusCode < 200 || response.statusCode >= 300) {
      throw ScrobbleApiException(
        'ListenBrainz returned HTTP ${response.statusCode}.',
        statusCode: response.statusCode,
      );
    }
    final decoded = jsonDecode(utf8.decode(response.bodyBytes));
    if (decoded is! Map<String, dynamic> || decoded['valid'] != true) {
      throw const ScrobbleApiException(
        'ListenBrainz token is invalid.',
        permanent: true,
      );
    }
    final username = decoded['user_name']?.toString().trim() ?? '';
    return username.isNotEmpty ? username : 'ListenBrainz User';
  }

  Future<void> submitPlayingNow({
    required String token,
    required ScrobbleTrack track,
    String? baseUrl,
  }) => _submit(
    token: token,
    payload: buildListenBrainzPayload(track: track, playingNow: true),
    baseUrl: baseUrl,
  );

  Future<void> submitSingle({
    required String token,
    required ScrobbleTrack track,
    String? baseUrl,
  }) => _submit(
    token: token,
    payload: buildListenBrainzPayload(track: track, playingNow: false),
    baseUrl: baseUrl,
  );

  Future<void> _submit({
    required String token,
    required Map<String, dynamic> payload,
    String? baseUrl,
  }) async {
    final uri = _resolveEndpoint(baseUrl, '/1/submit-listens');
    final response = await _httpClient
        .post(
          uri,
          headers: {
            'Authorization': 'Token ${token.trim()}',
            'Content-Type': 'application/json',
            'Accept': 'application/json',
          },
          body: jsonEncode(payload),
        )
        .timeout(timeout);
    if (response.statusCode >= 200 && response.statusCode < 300) {
      return;
    }
    final permanent = response.statusCode == 400 || response.statusCode == 401;
    throw ScrobbleApiException(
      'ListenBrainz returned HTTP ${response.statusCode}.',
      permanent: permanent,
      statusCode: response.statusCode,
    );
  }
}
