/// Cache-first three-tier lyrics waterfall: SQLite cache -> LRCLIB -> InnerTube (`MPLY...`).
///
/// Ownership: `lib/core/lyrics/`. Never throws into playback on missing lyrics or offline state.
library;

import 'package:ytmusic_client/core/innertube/lyrics_adapter.dart';
import 'package:ytmusic_client/core/innertube/models/models.dart';
import 'package:ytmusic_client/core/lyrics/lrc_parser.dart';
import 'package:ytmusic_client/core/lyrics/lrclib_client.dart';
import 'package:ytmusic_client/core/lyrics/lyrics_models.dart';
import 'package:ytmusic_client/core/storage/lyrics_cache_dao.dart';

final class LyricsService {
  LyricsService({
    required this._cacheDao,
    required this._lrclibClient,
    required this._innerTubeLyricsAdapter,
    DateTime Function()? now,
  }) : _now = now ?? DateTime.now;

  final LyricsCacheDao _cacheDao;
  final LrclibClient _lrclibClient;
  final LyricsAdapter _innerTubeLyricsAdapter;
  final DateTime Function() _now;
  final Set<String> _checkedPlainUpgrade = <String>{};

  Future<LyricsDocument> fetchForTrack(
    Track track, {
    String? lyricsBrowseId,
    bool forceRefresh = false,
  }) async {
    final nowMs = _now().toUtc().millisecondsSinceEpoch;
    LyricsDocument? cachedPlainFallback;

    if (!forceRefresh) {
      try {
        final cached = await _cacheDao.findByVideoId(track.videoId);
        if (cached != null && cached.hasLyrics && !cached.instrumental) {
          if (cached.synced || _checkedPlainUpgrade.contains(track.videoId)) {
            return cached;
          }
          // Try once per session to upgrade a plain-only cached entry if
          // synced LRC lyrics are now available on LRCLIB.
          _checkedPlainUpgrade.add(track.videoId);
          cachedPlainFallback = cached;
        }
      } catch (_) {
        // Ignore transient DB read failure and fall through to providers.
      }
    }

    LyricsDocument? instrumental;
    // 1. Primary provider: LRCLIB.
    try {
      final lrcMatch = await _lrclibClient.fetchLyrics(
        trackName: track.title,
        artistName: track.artistLabel,
        albumName: track.album?.name,
        duration: track.duration,
      );
      if (lrcMatch != null && lrcMatch.hasAnyLyrics) {
        final rawLrc = lrcMatch.syncedLyrics;
        final parsed = (rawLrc != null && rawLrc.trim().isNotEmpty)
            ? LrcParser.parse(rawLrc).lines
            : const <LyricLine>[];
        final doc = LyricsDocument(
          videoId: track.videoId,
          source: LyricsSource.lrclib,
          originProvider: LyricsSource.lrclib,
          synced: parsed.isNotEmpty,
          instrumental: lrcMatch.instrumental && !lrcMatch.hasText,
          lines: parsed,
          rawLrc: rawLrc,
          plainLyrics: lrcMatch.plainLyrics,
          fetchedAtMs: nowMs,
        );
        if (doc.instrumental) {
          instrumental = doc;
        } else if (doc.synced) {
          await _safeCacheUpsert(doc);
          return doc;
        } else if (doc.hasLyrics) {
          if (cachedPlainFallback != null) {
            return cachedPlainFallback;
          }
          await _safeCacheUpsert(doc);
          return doc;
        }
      }
    } catch (_) {
      // Fall through to secondary provider.
    }

    if (cachedPlainFallback != null) {
      return cachedPlainFallback;
    }

    // 2. Secondary fallback: InnerTube watch-next MPLY browse.
    try {
      final plain = await _innerTubeLyricsAdapter.fetchPlainLyrics(
        videoId: track.videoId,
        lyricsBrowseId: lyricsBrowseId,
      );
      if (plain != null && plain.trim().isNotEmpty) {
        final doc = LyricsDocument(
          videoId: track.videoId,
          source: LyricsSource.innertube,
          originProvider: LyricsSource.innertube,
          synced: false,
          instrumental: false,
          plainLyrics: plain.trim(),
          fetchedAtMs: nowMs,
        );
        await _safeCacheUpsert(doc);
        return doc;
      }
    } catch (_) {
      // Offline or browse unavailable -> fail gracefully to none.
    }

    return instrumental ??
        LyricsDocument.none(track.videoId, fetchedAtMs: nowMs);
  }

  Future<void> _safeCacheUpsert(LyricsDocument doc) async {
    try {
      await _cacheDao.upsert(doc);
    } catch (_) {
      // Cache write errors must not interrupt lyrics display.
    }
  }
}
