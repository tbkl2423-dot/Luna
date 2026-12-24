/// HTTP client for LRCLIB (`https://lrclib.net/api/get` + `/api/search`).
///
/// Ownership: `lib/core/lyrics/`. Pure Dart; never imports Flutter UI libraries.
library;

import 'dart:async';
import 'dart:convert';

import 'package:http/http.dart' as http;
import 'package:ytmusic_client/core/update/update_config.dart';

final class LrclibMatch {
  const LrclibMatch({
    required this.trackName,
    required this.artistName,
    this.albumName,
    this.durationSeconds,
    this.syncedLyrics,
    this.plainLyrics,
    this.instrumental = false,
  });

  factory LrclibMatch.fromJson(Map<String, dynamic> json) {
    final rawSynced = json['syncedLyrics'];
    final rawPlain = json['plainLyrics'];
    return LrclibMatch(
      trackName: (json['trackName'] as String?)?.trim() ?? '',
      artistName: (json['artistName'] as String?)?.trim() ?? '',
      albumName: (json['albumName'] as String?)?.trim(),
      durationSeconds: (json['duration'] as num?)?.round(),
      syncedLyrics: (rawSynced is String && rawSynced.trim().isNotEmpty)
          ? rawSynced
          : null,
      plainLyrics: (rawPlain is String && rawPlain.trim().isNotEmpty)
          ? rawPlain
          : null,
      instrumental: json['instrumental'] == true,
    );
  }

  final String trackName;
  final String artistName;
  final String? albumName;
  final int? durationSeconds;
  final String? syncedLyrics;
  final String? plainLyrics;
  final bool instrumental;

  bool get hasSynced => syncedLyrics != null && syncedLyrics!.trim().isNotEmpty;

  bool get hasText => syncedLyrics != null || plainLyrics != null;

  bool get hasAnyLyrics =>
      instrumental ||
      (syncedLyrics != null && syncedLyrics!.trim().isNotEmpty) ||
      (plainLyrics != null && plainLyrics!.trim().isNotEmpty);
}

final class LrclibClient {
  LrclibClient({
    required this._httpClient,
    this.baseUrl = 'https://lrclib.net',
    this.timeout = const Duration(seconds: 10),
    this.userAgent = 'Sona/$kAppVersion (https://github.com/icbelle/sona)',
  });

  final http.Client _httpClient;
  final String baseUrl;
  final Duration timeout;
  final String userAgent;

  static final List<RegExp> _noisePatterns = [
    RegExp(
      r'\s*[\(\[]\s*(?:official\s+)?(?:music\s+)?(?:video|audio|lyric(?:s)?(?:\s+video)?|visualizer|hd|4k|explicit|clean)\s*[\)\]]',
      caseSensitive: false,
    ),
    RegExp(
      r'\s*[\(\[]\s*(?:feat\.?|ft\.?)\s+[^\)\]]+[\)\]]',
      caseSensitive: false,
    ),
  ];

  static final List<RegExp> _editionSuffixPatterns = [
    RegExp(
      r'\s*[\(\[]\s*(?:from\s+[^\)\]]+|remaster(?:ed)?(?:\s+\d{4})?|\d{4}\s+remaster(?:ed)?|single\s+version|album\s+version|radio\s+edit|deluxe(?:\s+edition)?|original\s+motion\s+picture\s+soundtrack)\s*[\)\]]',
      caseSensitive: false,
    ),
    RegExp(
      r'\s*[-–—]\s*(?:from\s+.+|remaster(?:ed)?(?:\s+\d{4})?|\d{4}\s+remaster(?:ed)?|single\s+version|radio\s+edit)\s*$',
      caseSensitive: false,
    ),
  ];

  /// Strips common YouTube video suffixes such as `(Official Video)` or `[Lyrics]`.
  static String cleanTrackName(String raw) {
    var cleaned = raw.trim();
    for (final pattern in _noisePatterns) {
      cleaned = cleaned.replaceAll(pattern, '');
    }
    cleaned = cleaned.replaceAll(RegExp(r'\s{2,}'), ' ').trim();
    return cleaned.isEmpty ? raw.trim() : cleaned;
  }

  /// Strips soundtrack and release-edition qualifiers such as
  /// `(From "Avengers: Doomsday")` or `- 2023 Remaster` as a secondary search
  /// fallback when the full title only matches plain-text entries.
  static String stripEditionSuffixes(String raw) {
    var cleaned = cleanTrackName(raw);
    for (final pattern in _editionSuffixPatterns) {
      cleaned = cleaned.replaceAll(pattern, '');
    }
    cleaned = cleaned.replaceAll(RegExp(r'\s{2,}'), ' ').trim();
    return cleaned.isEmpty ? cleanTrackName(raw) : cleaned;
  }

  /// Fetches lyrics from LRCLIB `/api/get` with fallback to `/api/search`.
  ///
  /// Never short-circuits on a plain-only `/api/get` response so `/api/search`
  /// can still discover synced LRC entries for the same recording.
  /// Returns `null` on 404, 429, 5xx, timeout, or network error without throwing.
  Future<LrclibMatch?> fetchLyrics({
    required String trackName,
    required String artistName,
    String? albumName,
    Duration? duration,
  }) async {
    final trimmedTrack = trackName.trim();
    final trimmedArtist = artistName.trim();
    if (trimmedTrack.isEmpty) {
      return null;
    }

    final durationSeconds = duration != null && duration.inSeconds > 0
        ? duration.inSeconds
        : null;

    LrclibMatch? plainFallback;

    final exactMatch = await _tryGetEndpoint(
      trackName: trimmedTrack,
      artistName: trimmedArtist,
      albumName: albumName?.trim(),
      durationSeconds: durationSeconds,
    );
    if (exactMatch != null) {
      if (exactMatch.hasSynced) {
        return exactMatch;
      }
      if (exactMatch.hasText) {
        plainFallback = exactMatch;
      }
    }

    final cleanedTrack = cleanTrackName(trimmedTrack);
    if (cleanedTrack != trimmedTrack) {
      final cleanedMatch = await _tryGetEndpoint(
        trackName: cleanedTrack,
        artistName: trimmedArtist,
        albumName: albumName?.trim(),
        durationSeconds: durationSeconds,
      );
      if (cleanedMatch != null) {
        if (cleanedMatch.hasSynced) {
          return cleanedMatch;
        }
        if (cleanedMatch.hasText) {
          plainFallback ??= cleanedMatch;
        }
      }
    }

    final result = await _trySearchEndpoint(
      trackName: cleanedTrack,
      artistName: trimmedArtist,
      durationSeconds: durationSeconds,
    );
    if (result != null) {
      if (result.hasSynced) return result;
      if (result.hasText) plainFallback ??= result;
    }

    final baseTrack = stripEditionSuffixes(cleanedTrack);
    if (baseTrack != cleanedTrack) {
      final baseResult = await _trySearchEndpoint(
        trackName: baseTrack,
        artistName: trimmedArtist,
        durationSeconds: durationSeconds,
      );
      if (baseResult != null) {
        if (baseResult.hasSynced) return baseResult;
        if (baseResult.hasText) plainFallback ??= baseResult;
      }
    }

    // Provider-specific separators and guest credits often differ across releases.
    if (trimmedArtist.isNotEmpty) {
      final alternative = await _trySearchEndpoint(
        trackName: baseTrack,
        artistName: trimmedArtist,
        durationSeconds: durationSeconds,
        titleOnly: true,
      );
      if (alternative != null) {
        if (alternative.hasSynced) return alternative;
        if (alternative.hasText) plainFallback ??= alternative;
      }
    }
    return plainFallback ?? exactMatch;
  }

  static String _key(String s) =>
      s.toLowerCase().replaceAll(RegExp(r'[^\p{L}\p{N}%]', unicode: true), '');

  static Set<String> _credits(String s) => s
      .toLowerCase()
      .split(RegExp(r'\s*(?:,|&|;|、|\s+(?:feat\.?|ft\.?|and|ve|및|e)\s+)\s*'))
      .map(_key)
      .where((e) => e.isNotEmpty)
      .toSet();

  Future<LrclibMatch?> _tryGetEndpoint({
    required String trackName,
    required String artistName,
    String? albumName,
    int? durationSeconds,
  }) async {
    if (artistName.isEmpty) {
      return null;
    }
    final query = <String, String>{
      'track_name': trackName,
      'artist_name': artistName,
      if (albumName != null && albumName.isNotEmpty) 'album_name': albumName,
      if (durationSeconds != null) 'duration': durationSeconds.toString(),
    };
    final uri = Uri.parse('$baseUrl/api/get').replace(queryParameters: query);

    try {
      final response = await _httpClient
          .get(
            uri,
            headers: {'User-Agent': userAgent, 'Accept': 'application/json'},
          )
          .timeout(timeout);
      if (response.statusCode != 200) {
        return null;
      }
      final decoded = jsonDecode(response.body);
      if (decoded is! Map) {
        return null;
      }
      return LrclibMatch.fromJson(Map<String, dynamic>.from(decoded));
    } catch (_) {
      return null;
    }
  }

  Future<LrclibMatch?> _trySearchEndpoint({
    required String trackName,
    required String artistName,
    int? durationSeconds,
    bool titleOnly = false,
  }) async {
    final query = <String, String>{
      'track_name': trackName,
      if (!titleOnly && artistName.isNotEmpty) 'artist_name': artistName,
    };
    final uri = Uri.parse('$baseUrl/api/search')
        .replace(queryParameters: query);

    try {
      final response = await _httpClient
          .get(
            uri,
            headers: {'User-Agent': userAgent, 'Accept': 'application/json'},
          )
          .timeout(timeout);
      if (response.statusCode != 200) {
        return null;
      }
      final decoded = jsonDecode(response.body);
      if (decoded is! List || decoded.isEmpty) {
        return null;
      }

      LrclibMatch? best;
      var bestScore = -1000;
      for (final rawItem in decoded) {
        if (rawItem is! Map) continue;
        final candidate = LrclibMatch.fromJson(
          Map<String, dynamic>.from(rawItem),
        );
        if (!candidate.hasAnyLyrics) {
          continue;
        }

        final candidateCleanKey = _key(cleanTrackName(candidate.trackName));
        final wantedCleanKey = _key(trackName);
        final exactTitleMatch = candidateCleanKey == wantedCleanKey;
        final baseTitleMatch =
            !exactTitleMatch &&
            _key(stripEditionSuffixes(candidate.trackName)) ==
                _key(stripEditionSuffixes(trackName));
        if (!exactTitleMatch && !baseTitleMatch) {
          continue;
        }
        final wanted = _credits(artistName);
        final common = _credits(candidate.artistName).intersection(wanted);
        if (titleOnly &&
            (common.isEmpty ||
                (durationSeconds != null &&
                    durationSeconds > 0 &&
                    (candidate.durationSeconds == null ||
                        (candidate.durationSeconds! - durationSeconds).abs() >
                            5)))) {
          continue;
        }
        var score = common.length * 3 + (exactTitleMatch ? 4 : 0);
        if (candidate.hasSynced) {
          score += 50;
        } else if (candidate.plainLyrics != null) {
          score += 20;
        }
        if (durationSeconds != null && candidate.durationSeconds != null) {
          final diff = (candidate.durationSeconds! - durationSeconds).abs();
          if (diff <= 5) {
            score += 30 - diff;
          } else if (diff <= 15) {
            score += 5;
          } else {
            score -= 20;
          }
        }
        if (score > bestScore) {
          bestScore = score;
          best = candidate;
        }
      }
      return best;
    } catch (_) {
      return null;
    }
  }
}
