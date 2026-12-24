/// Cover-art palette extraction service with memory LRU + SQLite caching and Isolate offload.
///
/// Ownership: `lib/core/palette/`. Zero `dart:ui` or Flutter imports.
library;

import 'dart:async';
import 'dart:collection';
import 'dart:isolate';
import 'dart:typed_data';

import 'package:http/http.dart' as http;
import 'package:ytmusic_client/core/innertube/models/models.dart';
import 'package:ytmusic_client/core/palette/palette_extractor.dart';
import 'package:ytmusic_client/core/palette/palette_models.dart';
import 'package:ytmusic_client/core/storage/palette_cache_dao.dart';

final class PaletteService {
  PaletteService({
    required this._cacheDao,
    required this._httpClient,
    this.timeout = const Duration(seconds: 10),
    this.maxMemoryEntries = 128,
    this.useIsolate = true,
    DateTime Function()? now,
  }) : _now = now ?? DateTime.now;

  final PaletteCacheDao _cacheDao;
  final http.Client _httpClient;
  final Duration timeout;
  final int maxMemoryEntries;
  final bool useIsolate;
  final DateTime Function() _now;

  final LinkedHashMap<String, TrackPalette> _memoryCache =
      LinkedHashMap<String, TrackPalette>();

  static String? selectPreferredThumbnailUrl(Track track) {
    if (track.thumbnails.isEmpty) {
      return null;
    }
    Thumbnail? bestMedium;
    Thumbnail? largest;
    for (final thumb in track.thumbnails) {
      if (thumb.url.trim().isEmpty) continue;
      if (largest == null || thumb.width > largest.width) {
        largest = thumb;
      }
      if (thumb.width >= 180 && thumb.width <= 544) {
        if (bestMedium == null || thumb.width > bestMedium.width) {
          bestMedium = thumb;
        }
      }
    }
    return (bestMedium ?? largest)?.url.trim();
  }

  Future<TrackPalette> getPaletteForTrack(
    Track track, {
    bool forceRefresh = false,
  }) async {
    final thumbUrl = selectPreferredThumbnailUrl(track);
    if (!forceRefresh) {
      final memHit =
          _lookupMemory(track.videoId) ??
          (thumbUrl != null ? _lookupMemory(thumbUrl) : null);
      if (memHit != null) {
        return memHit.copyWith(
          fromCache: true,
          sourceUrl: memHit.sourceUrl ?? thumbUrl,
        );
      }

      try {
        final dbByVideo = await _cacheDao.findByKey(track.videoId);
        if (dbByVideo != null) {
          _putMemory(track.videoId, dbByVideo);
          if (thumbUrl != null) {
            _putMemory(thumbUrl, dbByVideo);
          }
          return dbByVideo;
        }
        if (thumbUrl != null) {
          final dbByUrl = await _cacheDao.findByKey(thumbUrl);
          if (dbByUrl != null) {
            _putMemory(track.videoId, dbByUrl);
            _putMemory(thumbUrl, dbByUrl);
            await _cacheDao.upsert(track.videoId, dbByUrl);
            return dbByUrl;
          }
        }
      } catch (_) {
        // Ignore DB error and continue to download or fallback.
      }
    }

    if (thumbUrl == null || thumbUrl.isEmpty) {
      return TrackPalette.fallback;
    }

    final extracted = await _downloadAndExtract(thumbUrl);
    if (!extracted.isFallback) {
      _putMemory(track.videoId, extracted);
      _putMemory(thumbUrl, extracted);
      try {
        await _cacheDao.upsert(track.videoId, extracted);
        await _cacheDao.upsert(thumbUrl, extracted);
      } catch (_) {
        // Best-effort cache persistence.
      }
    }
    return extracted;
  }

  Future<TrackPalette> extractForUrl(
    String url, {
    bool forceRefresh = false,
  }) async {
    final trimmed = url.trim();
    if (trimmed.isEmpty) {
      return TrackPalette.fallback;
    }
    if (!forceRefresh) {
      final memHit = _lookupMemory(trimmed);
      if (memHit != null) {
        return memHit.copyWith(fromCache: true);
      }
      try {
        final dbHit = await _cacheDao.findByKey(trimmed);
        if (dbHit != null) {
          _putMemory(trimmed, dbHit);
          return dbHit;
        }
      } catch (_) {}
    }

    final extracted = await _downloadAndExtract(trimmed);
    if (!extracted.isFallback) {
      _putMemory(trimmed, extracted);
      try {
        await _cacheDao.upsert(trimmed, extracted);
      } catch (_) {}
    }
    return extracted;
  }

  Future<TrackPalette> _downloadAndExtract(String url) async {
    final uri = Uri.tryParse(url);
    if (uri == null ||
        !(uri.scheme == 'http' || uri.scheme == 'https') ||
        uri.host.isEmpty) {
      return TrackPalette.fallback.copyWith(sourceUrl: url);
    }

    try {
      final response = await _httpClient.get(uri).timeout(timeout);
      if (response.statusCode < 200 ||
          response.statusCode >= 300 ||
          response.bodyBytes.isEmpty) {
        return TrackPalette.fallback.copyWith(sourceUrl: url);
      }
      final Uint8List rawBytes = response.bodyBytes;
      final nowMs = _now().toUtc().millisecondsSinceEpoch;
      final TrackPalette palette;
      if (useIsolate) {
        palette = await Isolate.run(
          () => extractFromImageBytes(
            rawBytes,
            sourceUrl: url,
            extractedAtMs: nowMs,
          ),
        );
      } else {
        palette = extractFromImageBytes(
          rawBytes,
          sourceUrl: url,
          extractedAtMs: nowMs,
        );
      }
      return palette;
    } catch (_) {
      return TrackPalette.fallback.copyWith(sourceUrl: url);
    }
  }

  TrackPalette? _lookupMemory(String key) {
    final existing = _memoryCache.remove(key);
    if (existing == null) {
      return null;
    }
    _memoryCache[key] = existing;
    return existing;
  }

  void _putMemory(String key, TrackPalette palette) {
    _memoryCache.remove(key);
    _memoryCache[key] = palette;
    while (_memoryCache.length > maxMemoryEntries) {
      _memoryCache.remove(_memoryCache.keys.first);
    }
  }
}
