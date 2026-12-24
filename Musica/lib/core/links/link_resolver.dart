/// Link resolver turning parsed YouTube / YouTube Music URLs into hydrated playable targets.
///
/// Ownership: `lib/core/links/`. Confines InnerTube adapter & oEmbed calls cleanly inside core.
library;

import 'dart:convert';

import 'package:http/http.dart' as http;
import 'package:ytmusic_client/core/innertube/browse_adapter.dart';
import 'package:ytmusic_client/core/innertube/models/models.dart';
import 'package:ytmusic_client/core/innertube/player_adapter.dart';
import 'package:ytmusic_client/core/innertube/radio_adapter.dart';
import 'package:ytmusic_client/core/links/link_parser.dart';
import 'package:ytmusic_client/core/storage/track_dao.dart';

final class ResolvedLinkTarget {
  ResolvedLinkTarget({
    required this.parsed,
    this.track,
    List<Track> playlistTracks = const [],
    this.continuation,
    this.radioPage,
  }) : playlistTracks = List<Track>.unmodifiable(playlistTracks);

  final ParsedLink parsed;
  final Track? track;
  final List<Track> playlistTracks;
  final String? continuation;

  /// Optional pre-fetched watch-next / radio page captured during single-track
  /// hydration so `QueueState.startRadio` can populate `UP NEXT` with zero
  /// duplicate `/next` round-trips.
  final RadioPage? radioPage;

  bool get isPlaylist =>
      (parsed.kind == ParsedLinkKind.playlist ||
          parsed.kind == ParsedLinkKind.browse) &&
      playlistTracks.isNotEmpty;
}

final class LinkResolver {
  const LinkResolver({
    required this.browseAdapter,
    this.trackDao,
    this.radioAdapter,
    this.playerAdapter,
    this.httpClient,
  });

  static const Duration _oEmbedTimeout = Duration(seconds: 4);

  final BrowseAdapter browseAdapter;
  final TrackDao? trackDao;
  final RadioAdapter? radioAdapter;
  final PlayerAdapter? playerAdapter;
  final http.Client? httpClient;

  /// Returns `true` when [track] looks like an unhydrated placeholder stub
  /// (e.g. `'Video <id>'` or missing artist/duration/thumbnails).
  static bool isStubTrack(Track track) {
    final trimmedTitle = track.title.trim();
    if (trimmedTitle.isEmpty ||
        trimmedTitle == track.videoId ||
        trimmedTitle == 'Video ${track.videoId}') {
      return true;
    }
    return false;
  }

  static bool _needsEnrichment(Track track) =>
      isStubTrack(track) ||
      track.artists.isEmpty ||
      track.duration <= Duration.zero ||
      track.thumbnails.isEmpty;

  Future<ResolvedLinkTarget> resolve(ParsedLink parsed) async {
    switch (parsed.kind) {
      case ParsedLinkKind.track:
        final videoId = parsed.videoId;
        if (videoId == null || videoId.isEmpty) {
          throw const FormatException('Parsed track link has no videoId.');
        }
        return _resolveTrackLink(parsed, videoId);

      case ParsedLinkKind.playlist:
        final playlistId = parsed.playlistId;
        if (playlistId == null || playlistId.isEmpty) {
          throw const FormatException(
            'Parsed playlist link has no playlistId.',
          );
        }
        final page = await browseAdapter.fetchPlaylist(playlistId);
        if (page.tracks.isEmpty) {
          throw FormatException(
            'Playlist $playlistId returned no playable tracks.',
          );
        }
        return ResolvedLinkTarget(
          parsed: parsed,
          track: page.tracks.first,
          playlistTracks: page.tracks,
          continuation: page.continuation,
        );

      case ParsedLinkKind.channel:
        throw FormatException(
          'Channel links (${parsed.browseId}) are not directly playable as tracks/playlists.',
        );

      case ParsedLinkKind.browse:
        final browseId = parsed.browseId?.trim() ?? '';
        final isPlayableBrowse =
            browseId.startsWith('MPRE') ||
            browseId.startsWith('MPSPP') ||
            browseId.startsWith('VL') ||
            browseId.startsWith('OLAK') ||
            browseId.startsWith('PL') ||
            browseId.startsWith('RD');
        if (isPlayableBrowse) {
          final page = await browseAdapter.fetchPlaylist(browseId);
          if (page.tracks.isEmpty) {
            throw FormatException(
              'Browse target $browseId returned no playable tracks.',
            );
          }
          return ResolvedLinkTarget(
            parsed: parsed,
            track: page.tracks.first,
            playlistTracks: page.tracks,
            continuation: page.continuation,
          );
        }
        throw FormatException(
          'Browse links (${parsed.browseId}) are not directly playable as tracks/playlists.',
        );

      case ParsedLinkKind.unsupported:
        throw FormatException(
          parsed.errorReason ?? 'Unsupported URL: ${parsed.rawInput}',
        );
    }
  }

  Future<ResolvedLinkTarget> _resolveTrackLink(
    ParsedLink parsed,
    String videoId,
  ) async {
    Track? cached;
    if (trackDao != null) {
      try {
        cached = (await trackDao!.findByVideoId(videoId))?.track;
      } catch (_) {
        cached = null;
      }
    }

    RadioPage? radioPage;
    Track? fromNext;

    // 1. Primary hydration: InnerTube `next` (same watch-next endpoint used by Search
    //    when starting radio), yielding both full Track metadata (title, artist,
    //    duration, thumbnails, videoType, pairedVideoId) AND the UP NEXT queue.
    if (radioAdapter != null) {
      try {
        radioPage = await radioAdapter!.startRadio(videoId);
        fromNext = _findTrackByVideoId(radioPage.tracks, videoId);
      } catch (_) {
        radioPage = null;
      }

      if (fromNext == null) {
        try {
          final watchPage = await radioAdapter!.fetchWatchNext(videoId);
          fromNext = _findTrackByVideoId(watchPage.tracks, videoId);
          if (radioPage == null || radioPage.tracks.isEmpty) {
            radioPage = watchPage;
          }
        } catch (_) {
          // Fall through to player / oEmbed metadata hydration.
        }
      }
    }

    var hydrated = _mergeTrack(
      primary: fromNext,
      secondary: cached != null && !isStubTrack(cached) ? cached : null,
    );

    // 2. Secondary hydration: InnerTube `player` `videoDetails` (works for any
    //    public YouTube video, including regular non-music uploads, and provides
    //    1280x720 thumbnails + exact duration + channel name).
    if (playerAdapter != null &&
        (hydrated == null || _needsEnrichment(hydrated))) {
      try {
        final fromPlayer = await playerAdapter!.fetchTrackMetadata(videoId);
        hydrated = _mergeTrack(primary: hydrated, secondary: fromPlayer);
      } catch (_) {
        // Fall through to oEmbed.
      }
    }

    // 3. Tertiary fallback: lightweight YouTube oEmbed JSON (title, author, thumbnail).
    if (httpClient != null && (hydrated == null || isStubTrack(hydrated))) {
      final fromOEmbed = await _fetchOEmbedMetadata(videoId);
      hydrated = _mergeTrack(primary: hydrated, secondary: fromOEmbed);
    }

    var resolvedTrack =
        hydrated ?? cached ?? Track(videoId: videoId, title: 'Video $videoId');
    resolvedTrack = _ensureFallbackThumbnail(resolvedTrack);

    // Upgrade any stale local stub row in SQLite when we have real metadata.
    if (trackDao != null && !isStubTrack(resolvedTrack)) {
      try {
        await trackDao!.upsertTrack(resolvedTrack);
      } catch (_) {
        // Best-effort cache refresh; never block playback.
      }
    }

    return ResolvedLinkTarget(
      parsed: parsed,
      track: resolvedTrack,
      radioPage: radioPage,
    );
  }

  static Track? _findTrackByVideoId(List<Track> tracks, String videoId) {
    for (final t in tracks) {
      if (t.videoId == videoId) return t;
    }
    return null;
  }

  static Track? _mergeTrack({Track? primary, Track? secondary}) {
    if (primary == null) return secondary;
    if (secondary == null) return primary;

    final title = !isStubTrack(primary)
        ? primary.title
        : (!isStubTrack(secondary) ? secondary.title : primary.title);
    final artists = primary.artists.isNotEmpty
        ? primary.artists
        : secondary.artists;
    final album = primary.album ?? secondary.album;
    final duration = primary.duration > Duration.zero
        ? primary.duration
        : secondary.duration;
    final thumbnails = _pickRicherThumbnails(
      primary.thumbnails,
      secondary.thumbnails,
    );
    final videoType = primary.videoType ?? secondary.videoType;
    final pairedVideoId = primary.pairedVideoId ?? secondary.pairedVideoId;
    final isVideo =
        primary.isVideo ||
        secondary.isVideo ||
        videoType == 'MUSIC_VIDEO_TYPE_OMV' ||
        videoType == 'MUSIC_VIDEO_TYPE_UGC';

    return Track(
      videoId: primary.videoId,
      setVideoId: primary.setVideoId ?? secondary.setVideoId,
      title: title,
      artists: artists,
      album: album,
      duration: duration,
      thumbnails: thumbnails,
      explicit: primary.explicit || secondary.explicit,
      videoType: videoType,
      itagHint: primary.itagHint ?? secondary.itagHint,
      likeStatus: primary.likeStatus ?? secondary.likeStatus,
      pairedVideoId: pairedVideoId,
      isVideo: isVideo,
      subtitle: primary.subtitle ?? secondary.subtitle,
    );
  }

  static List<Thumbnail> _pickRicherThumbnails(
    List<Thumbnail> a,
    List<Thumbnail> b,
  ) {
    if (a.isEmpty) return b;
    if (b.isEmpty) return a;
    int maxWidth(List<Thumbnail> list) {
      var best = 0;
      for (final t in list) {
        if (t.width > best) best = t.width;
      }
      return best;
    }

    return maxWidth(b) > maxWidth(a) ? b : a;
  }

  static Track _ensureFallbackThumbnail(Track track) {
    if (track.thumbnails.isNotEmpty) return track;
    return Track(
      videoId: track.videoId,
      setVideoId: track.setVideoId,
      title: track.title,
      artists: track.artists,
      album: track.album,
      duration: track.duration,
      thumbnails: [
        Thumbnail(
          url: 'https://i.ytimg.com/vi/${track.videoId}/hqdefault.jpg',
          width: 480,
          height: 360,
        ),
      ],
      explicit: track.explicit,
      videoType: track.videoType,
      itagHint: track.itagHint,
      likeStatus: track.likeStatus,
      pairedVideoId: track.pairedVideoId,
      isVideo: track.isVideo,
      subtitle: track.subtitle,
    );
  }

  Future<Track?> _fetchOEmbedMetadata(String videoId) async {
    final client = httpClient;
    if (client == null) return null;
    try {
      final uri = Uri.https('www.youtube.com', '/oembed', {
        'url': 'https://www.youtube.com/watch?v=$videoId',
        'format': 'json',
      });
      final response = await client.get(uri).timeout(_oEmbedTimeout);
      if (response.statusCode != 200) return null;
      final decoded = jsonDecode(
        utf8.decode(response.bodyBytes, allowMalformed: true),
      );
      if (decoded is! Map<String, dynamic>) return null;
      final title = asNonEmptyString(decoded['title']);
      if (title == null) return null;
      final author = asNonEmptyString(decoded['author_name']);
      final thumbUrl = asNonEmptyString(decoded['thumbnail_url']);
      final thumbW = asIntValue(decoded['thumbnail_width']) ?? 480;
      final thumbH = asIntValue(decoded['thumbnail_height']) ?? 360;
      return Track(
        videoId: videoId,
        title: title,
        artists: author != null ? [ArtistRef(name: author)] : const [],
        thumbnails: thumbUrl != null
            ? [Thumbnail(url: thumbUrl, width: thumbW, height: thumbH)]
            : const [],
        videoType: 'MUSIC_VIDEO_TYPE_UGC',
        isVideo: true,
      );
    } catch (_) {
      return null;
    }
  }
}
