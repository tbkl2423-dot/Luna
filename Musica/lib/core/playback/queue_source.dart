/// Stream resolution and gapless next-track preload coordinator respecting `StreamInfo.expiresAt`
/// and offline-first playback from completed local downloads (`DownloadDao`).
///
/// Ownership: `lib/core/playback/`. Pure Dart; checks local completed download files before
/// issuing network calls to [PlayerAdapter], and never caches `googlevideo` stream URLs across
/// sessions or beyond TTL.
library;

import 'dart:io';

import 'package:ytmusic_client/core/innertube/models/models.dart';
import 'package:ytmusic_client/core/innertube/player_adapter.dart';
import 'package:ytmusic_client/core/downloads/download_models.dart';
import 'package:ytmusic_client/core/storage/download_dao.dart';
import 'package:ytmusic_client/core/storage/track_dao.dart';

final class QueueSource {
  QueueSource({
    required this._playerAdapter,
    DateTime Function()? now,
    this.expirySafetyMargin = const Duration(minutes: 2),
    this._downloadDao,
    this._trackDao,
    Future<bool> Function(String path)? fileExists,
  }) : _now = now ?? DateTime.now,
       _fileExists = fileExists ?? _defaultNonEmptyFileExists;

  static const String localCacheClientName = 'LOCAL_CACHE';
  static const int maxCacheEntries = 16;

  final PlayerAdapter _playerAdapter;
  final DateTime Function() _now;
  final Duration expirySafetyMargin;
  DownloadDao? _downloadDao;
  TrackDao? _trackDao;
  final Future<bool> Function(String path) _fileExists;

  final Map<String, StreamInfo> _cache = <String, StreamInfo>{};
  final Map<String, Future<StreamInfo>> _inFlight =
      <String, Future<StreamInfo>>{};
  StreamInfo? _stagedNext;
  int _storeGeneration = 0;

  /// Luna: si esa cancion la va a tocar otra app, la direccion para pedirsela.
  Future<Uri?> Function(Track track)? deOtraApp;

  StreamInfo _ajena(Track t, Uri uri) => StreamInfo(
    videoId: t.videoId,
    audioFormats: [
      AudioFormat(
        itag: 0,
        mime: 'audio/x-apple-app',
        codec: 'app',
        bitrate: 0,
        sampleRate: 44100,
        channels: 2,
        url: '$uri',
      ),
    ],
    loudness: const LoudnessInfo(),
    origin: StreamOrigin.stream,
    resolvedAt: _now().toUtc(),
    resolvedByClient: 'Apple Music',
  );

  StreamInfo? get stagedNext => _stagedNext;

  void attachLocalStores({
    required DownloadDao downloadDao,
    required TrackDao trackDao,
  }) {
    clear();
    _downloadDao = downloadDao;
    _trackDao = trackDao;
  }

  static Future<bool> _defaultNonEmptyFileExists(String path) async {
    final file = File(path);
    if (!await file.exists()) return false;
    return (await file.length()) > 0;
  }

  void _putCache(StreamInfo info) {
    // Only cache remote network stream URLs in memory; local offline downloads
    // must always be verified against SQLite and disk so deleted files are never
    // returned from stale memory.
    if (info.origin != StreamOrigin.stream || isExpired(info)) return;
    _cache.remove(info.videoId);
    _cache[info.videoId] = info;
    while (_cache.length > maxCacheEntries) {
      _cache.remove(_cache.keys.first);
    }
  }

  /// Returns an unexpired cached or staged [StreamInfo] for [videoId] without clearing it.
  StreamInfo? peekValid(String videoId) {
    final staged = _stagedNext;
    if (staged != null && staged.videoId == videoId) {
      if (!isExpired(staged)) {
        return staged;
      }
      _stagedNext = null;
    }
    final cached = _cache[videoId];
    if (cached != null) {
      if (!isExpired(cached)) {
        return cached;
      }
      _cache.remove(videoId);
    }
    return null;
  }

  Future<StreamInfo> _resolveAndCache(Track track) {
    final existing = _inFlight[track.videoId];
    if (existing != null) {
      return existing;
    }
    final gen = _storeGeneration;
    final scope = _downloadDao;
    late final Future<StreamInfo> future;
    future = () async {
      try {
        if (await deOtraApp?.call(track) case final uri?) {
          final ajena = _ajena(track, uri);
          if (gen == _storeGeneration && scope == _downloadDao) {
            _putCache(ajena);
          }
          return ajena;
        }
        final local = await _tryResolveOfflineDownload(track.videoId);
        if (local != null) {
          if (gen == _storeGeneration && scope == _downloadDao) {
            _putCache(local);
          }
          return local;
        }

        final resolved = await _playerAdapter.resolveStream(track.videoId);
        if (gen == _storeGeneration && scope == _downloadDao) {
          _putCache(resolved);
        }
        return resolved;
      } finally {
        if (identical(_inFlight[track.videoId], future)) {
          _inFlight.remove(track.videoId);
        }
      }
    }();
    _inFlight[track.videoId] = future;
    return future;
  }

  /// Resolves a playable [StreamInfo] for [track], preferring an unexpired in-memory
  /// pre-resolved stream or completed local downloaded file on disk before issuing
  /// a network call to [PlayerAdapter]. Deduplicates against in-flight preloads.
  Future<StreamInfo> resolveForPlay(
    Track track, {
    bool forceRefresh = false,
  }) async {
    if (forceRefresh) {
      invalidate(track.videoId);
    } else {
      final cached = peekValid(track.videoId);
      if (cached != null) {
        if (_stagedNext?.videoId == track.videoId) {
          _stagedNext = null;
        }
        if (cached.origin == StreamOrigin.stream) {
          return cached;
        }
        final localUri = Uri.tryParse(cached.preferredFormat?.url ?? '');
        if (localUri != null &&
            localUri.isScheme('file') &&
            await _fileExists(localUri.toFilePath())) {
          return cached;
        }
      }
      final inFlight = _inFlight[track.videoId];
      if (inFlight != null) {
        final resolved = await inFlight;
        if (_stagedNext?.videoId == track.videoId) {
          _stagedNext = null;
        }
        if (!isExpired(resolved)) {
          return resolved;
        }
      }
    }

    return _resolveAndCache(track);
  }

  /// Pre-resolves [nextTrack] into the in-memory cache and stages it for instant/gapless handoff.
  ///
  /// Prefers an unexpired cached entry or a completed local download on disk, and joins any
  /// already-in-flight resolution for the same track without duplicating network calls.
  Future<StreamInfo?> preloadNext(Track nextTrack) async {
    final cached = peekValid(nextTrack.videoId);
    if (cached != null) {
      _stagedNext = cached;
      return cached;
    }

    final gen = _storeGeneration;
    final scope = _downloadDao;

    final resolved = await _resolveAndCache(nextTrack);
    if (gen != _storeGeneration || scope != _downloadDao) return null;
    if (!isExpired(resolved)) {
      _stagedNext = resolved;
      return resolved;
    }
    return null;
  }

  /// Warms an upcoming track's [StreamInfo] into the ephemeral in-memory cache
  /// without replacing the currently staged next track in the native player playlist.
  Future<StreamInfo?> warmTrack(Track track) async {
    final cached = peekValid(track.videoId);
    if (cached != null) {
      return cached;
    }
    final gen = _storeGeneration;
    final scope = _downloadDao;
    try {
      final resolved = await _resolveAndCache(track);
      if (gen != _storeGeneration || scope != _downloadDao) return null;
      return isExpired(resolved) ? null : resolved;
    } catch (_) {
      return null;
    }
  }

  Future<StreamInfo?> _tryResolveOfflineDownload(String videoId) async {
    final dao = _downloadDao;
    if (dao == null) return null;

    final completed = await dao.findCompletedByVideoId(videoId);
    if (completed == null) return null;

    final filePath = completed.filePath;
    if (filePath == null || filePath.isEmpty || !await _fileExists(filePath)) {
      await dao.updateStatus(
        videoId,
        status: DownloadStatus.failed,
        clearFilePath: true,
        downloadedBytes: 0,
        errorMessage: 'Local file missing on disk',
      );
      return null;
    }

    double? loudnessDb = completed.loudnessDb;
    if (loudnessDb == null && _trackDao != null) {
      final cachedTrack = await _trackDao!.findByVideoId(videoId);
      loudnessDb = cachedTrack?.loudnessDb;
    }

    if (dao != _downloadDao) return null;
    final localUri = Uri.file(filePath).toString();
    String? localVideoUri;
    for (final candidateVideoPath in companionVideoCandidatePaths(filePath)) {
      if (await _fileExists(candidateVideoPath)) {
        localVideoUri = Uri.file(candidateVideoPath).toString();
        break;
      }
    }
    if (dao != _downloadDao) return null;

    final format = AudioFormat(
      itag: completed.itag ?? 0,
      mime: completed.mimeType ?? 'audio/webm',
      codec: completed.codec ?? 'opus',
      bitrate: completed.bitrate ?? 0,
      sampleRate: completed.sampleRate ?? 48000,
      channels: completed.channels ?? 2,
      url: localUri,
      contentLength: completed.totalBytes,
      loudnessDb: loudnessDb,
    );

    return StreamInfo(
      videoId: videoId,
      audioFormats: List<AudioFormat>.unmodifiable([format]),
      loudness: LoudnessInfo(
        trackLoudnessDb: loudnessDb,
        perFormatAvailable: loudnessDb != null,
      ),
      origin: StreamOrigin.download,
      resolvedAt: _now().toUtc(),
      expiresAt: null,
      playbackTracking: null,
      resolvedByClient: localCacheClientName,
      httpHeaders: const {},
      videoStreamUrl: localVideoUri,
      videoHttpHeaders: const {},
      resolutionLogs: List<String>.unmodifiable([
        '[offline] resolved $localCacheClientName itag=${format.itag} ($filePath)',
        if (localVideoUri != null)
          '[offline] companion video ready ($localVideoUri)',
      ]),
    );
  }

  /// Consumes the staged [StreamInfo] if it matches [videoId] and is not expired,
  /// falling back to any unexpired in-memory cached entry for [videoId].
  StreamInfo? takeValidStaged(String videoId) {
    final staged = _stagedNext;
    if (staged != null && staged.videoId == videoId) {
      _stagedNext = null;
      if (!isExpired(staged)) {
        return staged;
      }
      _cache.remove(videoId);
      return null;
    }
    final cached = _cache[videoId];
    if (cached != null) {
      if (!isExpired(cached)) {
        return cached;
      }
      _cache.remove(videoId);
    }
    return null;
  }

  /// Peeks at the staged [StreamInfo] without clearing it, returning `null` if expired.
  StreamInfo? peekValidStaged(String videoId) {
    final staged = _stagedNext;
    if (staged == null || staged.videoId != videoId) {
      return null;
    }
    if (isExpired(staged)) {
      _stagedNext = null;
      return null;
    }
    return staged;
  }

  bool isExpired(StreamInfo info) {
    final expiresAt = info.expiresAt;
    if (expiresAt == null) {
      return false;
    }
    return !_now().toUtc().add(expirySafetyMargin).isBefore(expiresAt.toUtc());
  }

  void invalidate(String videoId) {
    if (_stagedNext?.videoId == videoId) {
      _stagedNext = null;
    }
    _cache.remove(videoId);
    _inFlight.remove(videoId);
  }

  /// Clears only the currently staged next-track pointer while keeping unexpired
  /// in-memory stream URLs warm across queue edits and reorders.
  void clearStagedNext() {
    _stagedNext = null;
  }

  void clear() {
    _storeGeneration++;
    _stagedNext = null;
    _cache.clear();
    _inFlight.clear();
  }

  /// Pure helper indicating when playback is close enough to track end to preload the next URL.
  static bool shouldPreloadNext({
    required Duration position,
    required Duration duration,
    Duration leadWindow = const Duration(seconds: 20),
  }) {
    if (duration <= Duration.zero) {
      return false;
    }
    final remaining = duration - position;
    return remaining <= leadWindow;
  }

  /// Returns `true` when [errorMessage] indicates a TLS/SSL certificate or handshake failure
  /// (e.g. `mbedtls_ssl_handshake returned -0x2700`), which re-resolving `player` cannot fix.
  static bool isTlsError(String errorMessage) {
    final lower = errorMessage.toLowerCase();
    return lower.contains('mbedtls') ||
        lower.contains('ssl_handshake') ||
        lower.contains('ssl handshake') ||
        lower.contains('x509') ||
        lower.contains('tls:') ||
        lower.contains('certificate');
  }

  /// Heuristic matching libmpv/FFmpeg HTTP expiry errors (403/410) for one-shot re-resolve.
  ///
  /// Explicitly excludes TLS handshake errors so certificate failures do not trigger
  /// redundant `player` re-resolutions.
  static bool isLikelyExpiredUrlError(String errorMessage) {
    if (isTlsError(errorMessage)) {
      return false;
    }
    final lower = errorMessage.toLowerCase();
    return lower.contains('http error 403') ||
        lower.contains('http error 410') ||
        lower.contains('http 403') ||
        lower.contains('http 410') ||
        lower.contains('403 forbidden') ||
        lower.contains('410 gone') ||
        lower.contains('forbidden') ||
        lower.contains('expired');
  }
}
