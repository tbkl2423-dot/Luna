/// Resumable, bounded-concurrency chunked audio downloader (`ARCHITECTURE.md` §5, `SCHEMA.sql`).
///
/// Ownership: `lib/core/downloads/`. Pure Dart + `dart:io`; never imports Flutter UI libraries.
/// Writes bounded HTTP `Range` chunks to `<downloadsDir>/<videoId>.<ext>.part`, verifies byte
/// length + SHA-256, and atomically renames `.part` -> `<videoId>.<ext>` before marking
/// `DownloadStatus.completed` in [DownloadDao].
library;

import 'dart:async';
import 'dart:io';
import 'dart:math';

import 'package:crypto/crypto.dart';
import 'package:http/http.dart' as http;
import 'package:path/path.dart' as p;
import 'package:ytmusic_client/core/downloads/download_models.dart';
import 'package:ytmusic_client/core/innertube/models/models.dart';
import 'package:ytmusic_client/core/innertube/player_adapter.dart';
import 'package:ytmusic_client/core/storage/download_dao.dart';
import 'package:ytmusic_client/core/storage/track_dao.dart';

final class _DownloadFatalException implements Exception {
  const _DownloadFatalException(this.message);

  final String message;

  @override
  String toString() => message;
}

final class _DownloadTaskControl {
  bool paused = false;
  bool canceled = false;
  void Function()? _abortCallback;

  bool get interrupted => paused || canceled;

  void attachAbort(void Function() callback) {
    _abortCallback = callback;
  }

  void clearAbort() {
    _abortCallback = null;
  }

  void requestPause() {
    paused = true;
    _abortCallback?.call();
  }

  void requestCancel() {
    canceled = true;
    _abortCallback?.call();
  }
}

final class DownloadManager {
  DownloadManager({
    required this._downloadDao,
    required this._trackDao,
    required this._playerAdapter,
    required this._httpClient,
    required this.downloadsDirectory,
    this.maxConcurrent = 2,
    this.chunkSizeBytes = 512 * 1024,
    this.progressThrottle = const Duration(milliseconds: 200),
    this.requestTimeout = const Duration(seconds: 20),
    this._onDiagnosticLog,
    DateTime Function()? now,
  }) : assert(maxConcurrent >= 1),
       assert(chunkSizeBytes >= 1024),
       _now = now ?? DateTime.now;

  static const Duration _dbProgressInterval = Duration(seconds: 1);

  final DownloadDao _downloadDao;
  final TrackDao _trackDao;
  final PlayerAdapter _playerAdapter;
  final http.Client _httpClient;
  final String downloadsDirectory;
  final int maxConcurrent;
  final int chunkSizeBytes;
  final Duration progressThrottle;
  final Duration requestTimeout;
  final void Function(String line)? _onDiagnosticLog;
  final DateTime Function() _now;

  final StreamController<DownloadItem> _updatesController =
      StreamController<DownloadItem>.broadcast();
  final List<String> _pendingQueue = [];
  final Map<String, _DownloadTaskControl> _running = {};
  final Map<String, Track> _queuedTracks = {};
  final List<Completer<void>> _idleWaiters = [];
  bool _disposed = false;

  Stream<DownloadItem> get updates => _updatesController.stream;

  bool get isIdle => _running.isEmpty && _pendingQueue.isEmpty;

  Future<void> waitForIdle() {
    if (isIdle) return Future<void>.value();
    final completer = Completer<void>();
    _idleWaiters.add(completer);
    return completer.future;
  }

  Future<DownloadItem> enqueue(Track track) async {
    if (_disposed) {
      throw StateError('DownloadManager has been disposed.');
    }

    final existing = await _downloadDao.findByVideoId(track.videoId);
    if (existing != null && existing.status == DownloadStatus.completed) {
      final path = existing.filePath;
      if (path != null && await _isNonEmptyFile(path)) {
        _emit(existing);
        return existing;
      }
    }

    if (existing != null &&
        (_running.containsKey(track.videoId) ||
            _pendingQueue.contains(track.videoId))) {
      _emit(existing);
      return existing;
    }

    final nowMs = _now().toUtc().millisecondsSinceEpoch;
    final seededBytes =
        (existing != null && existing.status == DownloadStatus.paused)
        ? existing.downloadedBytes
        : 0;
    final item = DownloadItem(
      videoId: track.videoId,
      deviceId: _downloadDao.deviceId,
      title: track.title.isNotEmpty
          ? track.title
          : (existing?.title ?? 'Video ${track.videoId}'),
      artistLabel: track.artists.isNotEmpty
          ? track.artistLabel
          : (existing?.artistLabel ?? 'Unknown artist'),
      durationMs: track.duration > Duration.zero
          ? track.duration.inMilliseconds
          : (existing?.durationMs ?? 0),
      status: DownloadStatus.queued,
      filePath: existing?.status == DownloadStatus.paused
          ? existing?.filePath
          : null,
      itag: existing?.itag,
      mimeType: existing?.mimeType,
      codec: existing?.codec,
      bitrate: existing?.bitrate,
      sampleRate: existing?.sampleRate,
      channels: existing?.channels,
      totalBytes: existing?.status == DownloadStatus.paused
          ? existing?.totalBytes
          : null,
      downloadedBytes: seededBytes,
      loudnessDb: existing?.loudnessDb,
      errorMessage: null,
      createdAtMs: existing?.createdAtMs ?? nowMs,
      updatedAtMs: nowMs,
      completedAtMs: null,
      deleted: false,
    );

    await _trackDao.upsertTrack(track);
    await _downloadDao.upsert(item);
    _queuedTracks[track.videoId] = track;
    final persisted = await _downloadDao.findByVideoId(track.videoId) ?? item;
    _emit(persisted);

    if (!_pendingQueue.contains(track.videoId) &&
        !_running.containsKey(track.videoId)) {
      _pendingQueue.add(track.videoId);
      _pumpQueue();
    }
    return persisted;
  }

  Future<void> pause(String videoId) async {
    _pendingQueue.remove(videoId);
    final control = _running[videoId];
    if (control != null) {
      control.requestPause();
      return;
    }
    final existing = await _downloadDao.findByVideoId(videoId);
    if (existing != null &&
        (existing.status == DownloadStatus.queued ||
            existing.status == DownloadStatus.downloading)) {
      await _downloadDao.updateStatus(videoId, status: DownloadStatus.paused);
      final updated = await _downloadDao.findByVideoId(videoId);
      if (updated != null) _emit(updated);
    }
    _notifyIdleIfDone();
  }

  Future<void> resume(String videoId) async {
    if (_disposed) return;
    if (_running[videoId]?.paused ?? false) await waitForVideo(videoId);
    final existing = await _downloadDao.findByVideoId(videoId);
    if (existing == null) return;
    if (existing.status == DownloadStatus.completed) {
      final path = existing.filePath;
      if (path != null && await _isNonEmptyFile(path)) {
        _emit(existing);
        return;
      }
    }

    await _downloadDao.updateStatus(
      videoId,
      status: DownloadStatus.queued,
      clearError: true,
    );
    final updated = await _downloadDao.findByVideoId(videoId);
    if (updated != null) _emit(updated);

    if (!_running.containsKey(videoId) && !_pendingQueue.contains(videoId)) {
      _pendingQueue.add(videoId);
      _pumpQueue();
    }
  }

  Future<void> retry(String videoId) async {
    if (_disposed) return;
    final existing = await _downloadDao.findByVideoId(videoId);
    if (existing == null) return;
    await _downloadDao.updateStatus(
      videoId,
      status: DownloadStatus.queued,
      clearError: true,
    );
    final updated = await _downloadDao.findByVideoId(videoId);
    if (updated != null) _emit(updated);

    if (!_running.containsKey(videoId) && !_pendingQueue.contains(videoId)) {
      _pendingQueue.add(videoId);
      _pumpQueue();
    }
  }

  Future<void> cancel(String videoId) async {
    _pendingQueue.remove(videoId);
    final control = _running[videoId];
    if (control != null) {
      control.requestCancel();
      return;
    }
    final existing = await _downloadDao.findByVideoId(videoId);
    if (existing?.isCompleted ?? false) return;
    await _cleanupPartFilesForVideo(videoId, extraPath: existing?.filePath);
    if (existing != null) {
      await _downloadDao.updateStatus(
        videoId,
        status: DownloadStatus.canceled,
        downloadedBytes: 0,
        clearFilePath: true,
        clearError: true,
      );
      final updated = await _downloadDao.findByVideoId(videoId);
      if (updated != null) _emit(updated);
    }
    _notifyIdleIfDone();
  }

  Future<void> delete(String videoId) async {
    _pendingQueue.remove(videoId);
    final control = _running[videoId];
    if (control != null) {
      control.requestCancel();
      await waitForVideo(videoId);
    }
    final existing = await _downloadDao.findByVideoId(videoId);
    await _cleanupAllFilesForVideo(videoId, trackedPath: existing?.filePath);
    await _downloadDao.deleteByVideoId(videoId);
    _notifyIdleIfDone();
  }

  Future<void> clearAll() async {
    _pendingQueue.clear();
    for (final control in _running.values) {
      control.requestCancel();
    }
    await waitForIdle();
    final all = await _downloadDao.listAll(includeDeleted: true);
    for (final item in all) {
      await _cleanupAllFilesForVideo(item.videoId, trackedPath: item.filePath);
    }
    await _downloadDao.deleteAll();
  }

  Future<void> waitForVideo(String videoId) async {
    while (_running.containsKey(videoId) || _pendingQueue.contains(videoId)) {
      await Future<void>.delayed(const Duration(milliseconds: 10));
    }
  }

  Future<void> dispose() async {
    if (_disposed) return;
    _disposed = true;
    _pendingQueue.clear();
    for (final control in _running.values) {
      control.requestPause();
    }
    await waitForIdle();
    if (!_updatesController.isClosed) {
      await _updatesController.close();
    }
  }

  void _pumpQueue() {
    if (_disposed) return;
    while (_running.length < maxConcurrent && _pendingQueue.isNotEmpty) {
      final videoId = _pendingQueue.removeAt(0);
      if (_running.containsKey(videoId)) continue;
      final control = _DownloadTaskControl();
      _running[videoId] = control;
      unawaited(_runDownload(videoId, control));
    }
  }

  Future<void> _runDownload(
    String videoId,
    _DownloadTaskControl control,
  ) async {
    try {
      if (control.interrupted || _disposed) {
        return;
      }

      var stream = await _playerAdapter.resolveStream(videoId);
      if (control.canceled) {
        await _handleCanceledOutsideStream(videoId);
        return;
      }
      if (control.paused || _disposed) {
        await _handlePausedOutsideStream(videoId);
        return;
      }

      var format = _pickDirectAudioFormat(stream);
      if (format == null) {
        throw const _DownloadFatalException(
          'No direct downloadable audio format available (HLS-only streams cannot be saved as a raw audio file).',
        );
      }

      final dir = Directory(downloadsDirectory);
      if (!await dir.exists()) {
        await dir.create(recursive: true);
      }

      final ext = _extensionForMime(format.mime);
      final finalPath = p.join(
        downloadsDirectory,
        '${_safeFilename(videoId)}$ext',
      );
      final partPath = '$finalPath.part';
      final partFile = File(partPath);
      final finalFile = File(finalPath);

      int? expectedTotal = format.contentLength;
      var offset = 0;
      if (await partFile.exists()) {
        final existingLen = await partFile.length();
        if (existingLen > 0 &&
            (expectedTotal == null || existingLen <= expectedTotal)) {
          offset = existingLen;
        }
      }

      final existingItem = await _downloadDao.findByVideoId(videoId);
      final audioAlreadyCompleted =
          !await partFile.exists() &&
          existingItem?.filePath == finalPath &&
          await finalFile.exists() &&
          await finalFile.length() > 0;
      final loudnessDb =
          format.loudnessDb ??
          stream.loudness.trackLoudnessDb ??
          existingItem?.loudnessDb;
      final trackForMeta =
          existingItem?.toTrack() ??
          Track(videoId: videoId, title: 'Video $videoId');
      await _trackDao.upsertTrack(trackForMeta, loudnessDb: loudnessDb);

      await _downloadDao.updateStatus(
        videoId,
        status: DownloadStatus.downloading,
        filePath: audioAlreadyCompleted ? finalPath : partPath,
        itag: format.itag,
        mimeType: format.mime,
        codec: format.codec,
        bitrate: format.bitrate,
        sampleRate: format.sampleRate,
        channels: format.channels,
        totalBytes: expectedTotal,
        downloadedBytes: audioAlreadyCompleted
            ? await finalFile.length()
            : offset,
        loudnessDb: loudnessDb,
        clearError: true,
      );
      final initialItem = await _downloadDao.findByVideoId(videoId);
      if (initialItem != null) _emit(initialItem);

      var actualBytes = 0;
      late String digestHex;

      if (audioAlreadyCompleted) {
        actualBytes = await finalFile.length();
        digestHex = (await sha256.bind(finalFile.openRead()).first).toString();
      } else {
        var currentUri = Uri.parse(format.url);
        var streamHeaders = Map<String, String>.from(stream.httpHeaders);
        var reResolvedStream = false;
        var lastEmitAt = DateTime.fromMillisecondsSinceEpoch(0);
        var lastDbPersistAt = DateTime.fromMillisecondsSinceEpoch(0);

        RandomAccessFile raf = await partFile.open(
          mode: offset > 0 ? FileMode.append : FileMode.write,
        );

        try {
          var transientRetries = 0;
          while (true) {
            if (control.canceled || control.paused || _disposed) {
              break;
            }
            if (expectedTotal != null &&
                expectedTotal > 0 &&
                offset >= expectedTotal) {
              break;
            }

            final endByte = (expectedTotal != null && expectedTotal > 0)
                ? min(offset + chunkSizeBytes - 1, expectedTotal - 1)
                : (offset + chunkSizeBytes - 1);

            final request = http.Request('GET', currentUri)
              ..followRedirects = true;
            for (final entry in streamHeaders.entries) {
              if (entry.key.trim().isNotEmpty &&
                  entry.value.trim().isNotEmpty) {
                request.headers[entry.key] = entry.value;
              }
            }
            request.headers['Range'] = 'bytes=$offset-$endByte';

            http.StreamedResponse response;
            try {
              response = await _httpClient
                  .send(request)
                  .timeout(requestTimeout);
            } on TimeoutException catch (e) {
              if (transientRetries < 2) {
                transientRetries++;
                await Future<void>.delayed(
                  Duration(milliseconds: 250 * transientRetries),
                );
                continue;
              }
              throw _DownloadFatalException(
                'Download request timed out: ${e.message ?? "timeout"}',
              );
            } on http.ClientException catch (e) {
              if (transientRetries < 2) {
                transientRetries++;
                await Future<void>.delayed(
                  Duration(milliseconds: 250 * transientRetries),
                );
                continue;
              }
              throw _DownloadFatalException('Network error: ${e.message}');
            } on SocketException catch (e) {
              if (transientRetries < 2) {
                transientRetries++;
                await Future<void>.delayed(
                  Duration(milliseconds: 250 * transientRetries),
                );
                continue;
              }
              throw _DownloadFatalException('Socket error: ${e.message}');
            }

            final statusCode = response.statusCode;

            if ((statusCode == 403 || statusCode == 410) && !reResolvedStream) {
              reResolvedStream = true;
              await _drainQuietly(response);
              stream = await _playerAdapter.resolveStream(videoId);
              final nextFormat = _pickDirectAudioFormat(stream);
              if (nextFormat == null) {
                throw _DownloadFatalException(
                  'HTTP $statusCode and fallback stream is HLS-only.',
                );
              }
              format = nextFormat;
              currentUri = Uri.parse(format.url);
              streamHeaders = Map<String, String>.from(stream.httpHeaders);
              continue;
            }

            if ((statusCode == 429 ||
                    (statusCode >= 500 && statusCode < 600)) &&
                transientRetries < 2) {
              transientRetries++;
              await _drainQuietly(response);
              await Future<void>.delayed(
                Duration(milliseconds: 300 * transientRetries),
              );
              continue;
            }

            if (statusCode == 416) {
              await _drainQuietly(response);
              if (expectedTotal != null && offset >= expectedTotal) {
                break;
              }
              throw const _DownloadFatalException(
                'Server returned HTTP 416 Range Not Satisfiable.',
              );
            }

            if (statusCode != 200 && statusCode != 206) {
              await _drainQuietly(response);
              throw _DownloadFatalException(
                'HTTP $statusCode while downloading chunk at offset $offset.',
              );
            }

            transientRetries = 0;

            if (statusCode == 200) {
              // Server ignored Range and is streaming from byte 0.
              if (offset > 0) {
                await raf.close();
                raf = await partFile.open(mode: FileMode.write);
                offset = 0;
              }
              final contentLenHeader = response.headers['content-length'];
              final parsedLen = contentLenHeader != null
                  ? int.tryParse(contentLenHeader)
                  : null;
              if (parsedLen != null && parsedLen > 0) {
                expectedTotal = parsedLen;
              }
            } else {
              final totalFromRange = _parseContentRangeTotal(
                response.headers['content-range'],
              );
              if (totalFromRange != null && totalFromRange > 0) {
                expectedTotal = totalFromRange;
              }
            }

            var bytesInThisResponse = 0;
            await _consumeResponseStream(
              response.stream,
              control: control,
              onBytes: (chunk) async {
                await raf.writeFrom(chunk);
                bytesInThisResponse += chunk.length;
                offset += chunk.length;

                final nowUtc = _now().toUtc();
                if (nowUtc.difference(lastDbPersistAt) >= _dbProgressInterval) {
                  lastDbPersistAt = nowUtc;
                  await _downloadDao.updateProgress(
                    videoId,
                    downloadedBytes: offset,
                    totalBytes: expectedTotal,
                    now: nowUtc,
                  );
                }
                if (nowUtc.difference(lastEmitAt) >= progressThrottle) {
                  lastEmitAt = nowUtc;
                  final currentItem =
                      initialItem?.copyWith(
                        status: DownloadStatus.downloading,
                        downloadedBytes: offset,
                        totalBytes: expectedTotal,
                        updatedAtMs: nowUtc.millisecondsSinceEpoch,
                      ) ??
                      await _downloadDao.findByVideoId(videoId);
                  if (currentItem != null) _emit(currentItem);
                }
              },
            );

            await raf.flush();

            if (control.canceled || control.paused || _disposed) {
              break;
            }

            if (statusCode == 200) {
              expectedTotal ??= offset;
              break;
            }

            final requestedLen = endByte - (offset - bytesInThisResponse) + 1;
            if (bytesInThisResponse == 0 ||
                (expectedTotal == null && bytesInThisResponse < requestedLen)) {
              expectedTotal ??= offset;
              break;
            }
          }
        } finally {
          control.clearAbort();
          await raf.close();
        }

        if (control.canceled) {
          await _safeDeleteFile(partFile);
          await _downloadDao.updateStatus(
            videoId,
            status: DownloadStatus.canceled,
            downloadedBytes: 0,
            clearFilePath: true,
            clearError: true,
          );
          final canceledItem = await _downloadDao.findByVideoId(videoId);
          if (canceledItem != null) _emit(canceledItem);
          return;
        }

        if (control.paused || _disposed) {
          await _downloadDao.updateStatus(
            videoId,
            status: DownloadStatus.paused,
            downloadedBytes: offset,
            totalBytes: expectedTotal,
          );
          final pausedItem = await _downloadDao.findByVideoId(videoId);
          if (pausedItem != null) _emit(pausedItem);
          return;
        }

        if (!await partFile.exists()) {
          throw const _DownloadFatalException(
            'Temporary .part file disappeared before completion.',
          );
        }
        actualBytes = await partFile.length();
        if (actualBytes <= 0) {
          throw const _DownloadFatalException(
            'Downloaded audio file is empty (0 bytes).',
          );
        }
        if (expectedTotal != null &&
            expectedTotal > 0 &&
            actualBytes != expectedTotal) {
          throw _DownloadFatalException(
            'Incomplete download: expected $expectedTotal bytes, got $actualBytes bytes.',
          );
        }

        digestHex = (await sha256.bind(partFile.openRead()).first).toString();
        if (control.interrupted || _disposed) {
          throw const _DownloadFatalException('Interrupted');
        }
        if (await finalFile.exists()) await finalFile.delete();
        await partFile.rename(finalPath);
      }

      // If this YouTube Music track has a real music video (or paired official video),
      // download it alongside the audio into `<audioStem>.video.<ext>` for offline playback.
      // Never fails the audio download if the companion video is unavailable or fails.
      if (!control.interrupted && !_disposed) {
        final queuedTrack = _queuedTracks[videoId];
        final pairedId = queuedTrack?.pairedVideoId?.trim();
        final hasPaired =
            pairedId != null && pairedId.isNotEmpty && pairedId != videoId;
        final isExplicitAtv = queuedTrack?.videoType == 'MUSIC_VIDEO_TYPE_ATV';
        final videoTargetId = hasPaired
            ? pairedId
            : (isExplicitAtv ? null : videoId);

        if (videoTargetId != null) {
          final videoBytes = await _downloadCompanionVideoBestEffort(
            videoId: videoId,
            targetVideoId: videoTargetId,
            isCounterpart: hasPaired,
            audioFinalPath: finalPath,
            audioBytes: actualBytes,
            initialItem: initialItem,
            control: control,
          );
          if (control.canceled) {
            await _cleanupAllFilesForVideo(videoId, trackedPath: finalPath);
            await _downloadDao.updateStatus(
              videoId,
              status: DownloadStatus.canceled,
              downloadedBytes: 0,
              clearFilePath: true,
              clearError: true,
            );
            final canceledItem = await _downloadDao.findByVideoId(videoId);
            if (canceledItem != null) _emit(canceledItem);
            return;
          }
          if (control.paused || _disposed) {
            await _downloadDao.updateStatus(
              videoId,
              status: DownloadStatus.paused,
              filePath: finalPath,
              downloadedBytes: actualBytes,
              totalBytes: actualBytes,
            );
            final pausedItem = await _downloadDao.findByVideoId(videoId);
            if (pausedItem != null) _emit(pausedItem);
            return;
          }
          if (videoBytes > 0) {
            actualBytes += videoBytes;
          }
        }
      }

      final doneAt = _now().toUtc();
      await _trackDao.upsertTrack(
        trackForMeta,
        loudnessDb: loudnessDb,
        now: doneAt,
      );
      await _downloadDao.updateStatus(
        videoId,
        status: DownloadStatus.completed,
        filePath: finalPath,
        totalBytes: actualBytes,
        downloadedBytes: actualBytes,
        sha256: digestHex,
        loudnessDb: loudnessDb,
        completedAtMs: doneAt.millisecondsSinceEpoch,
        clearError: true,
        now: doneAt,
      );
      _queuedTracks.remove(videoId);
      final doneItem = await _downloadDao.findByVideoId(videoId);
      if (doneItem != null) _emit(doneItem);
    } catch (e) {
      if (control.canceled) {
        await _handleCanceledOutsideStream(videoId);
        return;
      }
      if (control.paused || _disposed) {
        await _handlePausedOutsideStream(videoId);
        return;
      }
      _onDiagnosticLog?.call('[download:error] $videoId: $e');
      await _downloadDao.updateStatus(
        videoId,
        status: DownloadStatus.failed,
        errorMessage: e.toString(),
      );
      final failedItem = await _downloadDao.findByVideoId(videoId);
      if (failedItem != null) _emit(failedItem);
    } finally {
      _running.remove(videoId);
      if (!_disposed) {
        _pumpQueue();
      }
      _notifyIdleIfDone();
    }
  }

  Future<void> _consumeResponseStream(
    Stream<List<int>> stream, {
    required _DownloadTaskControl control,
    required Future<void> Function(List<int> chunk) onBytes,
  }) async {
    final completer = Completer<void>();
    var workChain = Future<void>.value();
    late final StreamSubscription<List<int>> sub;

    void finish([Object? error, StackTrace? st]) {
      control.clearAbort();
      if (!completer.isCompleted) {
        if (error != null) {
          completer.completeError(error, st);
        } else {
          completer.complete();
        }
      }
    }

    sub = stream.listen(
      (chunk) {
        if (control.interrupted || _disposed) {
          sub.cancel();
          finish();
          return;
        }
        sub.pause();
        workChain = workChain.then((_) async {
          if (control.interrupted || _disposed) return;
          await onBytes(chunk);
        });
        workChain.then(
          (_) {
            if (!completer.isCompleted && !control.interrupted && !_disposed) {
              sub.resume();
            }
          },
          onError: (Object e, StackTrace st) {
            sub.cancel();
            finish(e, st);
          },
        );
      },
      onError: (Object e, StackTrace st) {
        workChain.whenComplete(() => finish(e, st));
      },
      onDone: () {
        workChain.then((_) => finish(), onError: finish);
      },
      cancelOnError: true,
    );

    control.attachAbort(() {
      sub.cancel();
      workChain.whenComplete(() => finish());
    });

    await completer.future;
  }

  /// Best-effort companion video download (`<audioStem>.video.<ext>`).
  ///
  /// Supports both direct single-file MP4/WebM (resumable bounded `Range` chunks)
  /// and HLS `.m3u8` variant playlists (concatenated `.ts` segments).
  /// Returns the saved video size in bytes, or `0` when no video exists or download fails.
  Future<int> _downloadCompanionVideoBestEffort({
    required String videoId,
    required String targetVideoId,
    required bool isCounterpart,
    required String audioFinalPath,
    required int audioBytes,
    required DownloadItem? initialItem,
    required _DownloadTaskControl control,
  }) async {
    File? partFile;
    try {
      final resolved = await _playerAdapter.resolveDownloadableVideo(
        targetVideoId,
        isCounterpart: isCounterpart,
      );
      if (resolved == null || control.interrupted || _disposed) {
        return 0;
      }

      final stem = p.withoutExtension(audioFinalPath);
      final videoFinalPath = '$stem.video${resolved.extension}';
      final videoPartPath = '$videoFinalPath.part';
      final finalFile = File(videoFinalPath);
      partFile = File(videoPartPath);

      if (await finalFile.exists()) {
        final len = await finalFile.length();
        if (len > 0) return len;
        await _safeDeleteFile(finalFile);
      }

      final videoBytes = resolved.isHls
          ? await _downloadHlsCompanionVideo(
              videoId: videoId,
              manifestUrl: resolved.url,
              headers: resolved.headers,
              partFile: partFile,
              finalFile: finalFile,
              audioBytes: audioBytes,
              initialItem: initialItem,
              control: control,
            )
          : await _downloadDirectCompanionVideo(
              videoId: videoId,
              videoUrl: resolved.url,
              headers: resolved.headers,
              partFile: partFile,
              finalFile: finalFile,
              audioBytes: audioBytes,
              initialItem: initialItem,
              control: control,
            );
      return videoBytes;
    } catch (_) {
      // Best-effort: never fail the primary audio download if companion video fails.
      if (!control.paused && partFile != null) {
        await _safeDeleteFile(partFile);
      }
      return 0;
    }
  }

  Future<int> _downloadDirectCompanionVideo({
    required String videoId,
    required String videoUrl,
    required Map<String, String> headers,
    required File partFile,
    required File finalFile,
    required int audioBytes,
    required DownloadItem? initialItem,
    required _DownloadTaskControl control,
  }) async {
    final videoUri = Uri.parse(videoUrl);
    final videoChunkSize = max(chunkSizeBytes, 1024 * 1024);
    var offset = 0;
    if (await partFile.exists()) {
      final existingLen = await partFile.length();
      if (existingLen > 0) offset = existingLen;
    }
    int? expectedTotal;
    var lastEmitAt = DateTime.fromMillisecondsSinceEpoch(0);
    var lastDbPersistAt = DateTime.fromMillisecondsSinceEpoch(0);

    var raf = await partFile.open(
      mode: offset > 0 ? FileMode.append : FileMode.write,
    );
    try {
      var transientRetries = 0;
      while (true) {
        if (control.interrupted || _disposed) break;
        if (expectedTotal != null &&
            expectedTotal > 0 &&
            offset >= expectedTotal) {
          break;
        }

        final endByte = (expectedTotal != null && expectedTotal > 0)
            ? min(offset + videoChunkSize - 1, expectedTotal - 1)
            : (offset + videoChunkSize - 1);

        final request = http.Request('GET', videoUri)..followRedirects = true;
        for (final entry in headers.entries) {
          if (entry.key.trim().isNotEmpty && entry.value.trim().isNotEmpty) {
            request.headers[entry.key] = entry.value;
          }
        }
        request.headers['Range'] = 'bytes=$offset-$endByte';

        http.StreamedResponse response;
        try {
          response = await _httpClient.send(request).timeout(requestTimeout);
        } on Exception {
          if (transientRetries < 2) {
            transientRetries++;
            await Future<void>.delayed(
              Duration(milliseconds: 250 * transientRetries),
            );
            continue;
          }
          rethrow;
        }

        final statusCode = response.statusCode;
        if ((statusCode == 429 || (statusCode >= 500 && statusCode < 600)) &&
            transientRetries < 2) {
          transientRetries++;
          await _drainQuietly(response);
          await Future<void>.delayed(
            Duration(milliseconds: 300 * transientRetries),
          );
          continue;
        }
        if (statusCode == 416) {
          await _drainQuietly(response);
          if (expectedTotal != null && offset >= expectedTotal) break;
          throw const _DownloadFatalException('Video HTTP 416');
        }
        if (statusCode != 200 && statusCode != 206) {
          await _drainQuietly(response);
          throw _DownloadFatalException('Video HTTP $statusCode');
        }

        transientRetries = 0;
        if (statusCode == 200) {
          if (offset > 0) {
            await raf.close();
            raf = await partFile.open(mode: FileMode.write);
            offset = 0;
          }
          final parsedLen = int.tryParse(
            response.headers['content-length'] ?? '',
          );
          if (parsedLen != null && parsedLen > 0) {
            expectedTotal = parsedLen;
          }
        } else {
          final totalFromRange = _parseContentRangeTotal(
            response.headers['content-range'],
          );
          if (totalFromRange != null && totalFromRange > 0) {
            expectedTotal = totalFromRange;
          }
        }

        var bytesInThisResponse = 0;
        await _consumeResponseStream(
          response.stream,
          control: control,
          onBytes: (chunk) async {
            await raf.writeFrom(chunk);
            bytesInThisResponse += chunk.length;
            offset += chunk.length;

            final nowUtc = _now().toUtc();
            final combinedDone = audioBytes + offset;
            final combinedTotal = expectedTotal != null
                ? audioBytes + expectedTotal
                : null;
            if (nowUtc.difference(lastDbPersistAt) >= _dbProgressInterval) {
              lastDbPersistAt = nowUtc;
              await _downloadDao.updateProgress(
                videoId,
                downloadedBytes: combinedDone,
                totalBytes: combinedTotal,
                now: nowUtc,
              );
            }
            if (nowUtc.difference(lastEmitAt) >= progressThrottle) {
              lastEmitAt = nowUtc;
              final currentItem =
                  initialItem?.copyWith(
                    status: DownloadStatus.downloading,
                    downloadedBytes: combinedDone,
                    totalBytes: combinedTotal,
                    updatedAtMs: nowUtc.millisecondsSinceEpoch,
                  ) ??
                  await _downloadDao.findByVideoId(videoId);
              if (currentItem != null) _emit(currentItem);
            }
          },
        );
        await raf.flush();

        if (control.interrupted || _disposed) break;
        if (statusCode == 200) {
          expectedTotal ??= offset;
          break;
        }
        final requestedLen = endByte - (offset - bytesInThisResponse) + 1;
        if (bytesInThisResponse == 0 ||
            (expectedTotal == null && bytesInThisResponse < requestedLen)) {
          expectedTotal ??= offset;
          break;
        }
      }
    } finally {
      control.clearAbort();
      await raf.close();
    }

    if (control.interrupted || _disposed) return 0;
    if (!await partFile.exists()) return 0;
    final actualVideoBytes = await partFile.length();
    if (actualVideoBytes <= 0) {
      await _safeDeleteFile(partFile);
      return 0;
    }
    if (expectedTotal != null &&
        expectedTotal > 0 &&
        actualVideoBytes != expectedTotal) {
      await _safeDeleteFile(partFile);
      return 0;
    }
    if (await finalFile.exists()) await finalFile.delete();
    await partFile.rename(finalFile.path);
    return actualVideoBytes;
  }

  Future<int> _downloadHlsCompanionVideo({
    required String videoId,
    required String manifestUrl,
    required Map<String, String> headers,
    required File partFile,
    required File finalFile,
    required int audioBytes,
    required DownloadItem? initialItem,
    required _DownloadTaskControl control,
  }) async {
    final manifestUri = Uri.parse(manifestUrl);
    final manifestReq = http.Request('GET', manifestUri)
      ..followRedirects = true;
    for (final entry in headers.entries) {
      if (entry.key.trim().isNotEmpty && entry.value.trim().isNotEmpty) {
        manifestReq.headers[entry.key] = entry.value;
      }
    }
    final manifestRes = await _httpClient
        .send(manifestReq)
        .timeout(requestTimeout);
    if (manifestRes.statusCode != 200 && manifestRes.statusCode != 206) {
      await _drainQuietly(manifestRes);
      return 0;
    }
    final manifestText = await manifestRes.stream.bytesToString().timeout(
      requestTimeout,
    );
    final segmentUrls = <Uri>[];
    for (final rawLine in manifestText.split(RegExp(r'\r?\n'))) {
      final line = rawLine.trim();
      if (line.isEmpty || line.startsWith('#')) continue;
      final segUri = Uri.tryParse(line);
      if (segUri != null) {
        segmentUrls.add(
          segUri.hasScheme ? segUri : manifestUri.resolveUri(segUri),
        );
      }
    }
    if (segmentUrls.isEmpty) return 0;

    var totalWritten = 0;
    var lastEmitAt = DateTime.fromMillisecondsSinceEpoch(0);
    final raf = await partFile.open(mode: FileMode.write);
    try {
      for (var i = 0; i < segmentUrls.length; i++) {
        if (control.interrupted || _disposed) break;
        final segReq = http.Request('GET', segmentUrls[i])
          ..followRedirects = true;
        for (final entry in headers.entries) {
          if (entry.key.trim().isNotEmpty && entry.value.trim().isNotEmpty) {
            segReq.headers[entry.key] = entry.value;
          }
        }
        final segRes = await _httpClient.send(segReq).timeout(requestTimeout);
        if (segRes.statusCode != 200 && segRes.statusCode != 206) {
          await _drainQuietly(segRes);
          throw _DownloadFatalException(
            'HLS segment $i failed (HTTP ${segRes.statusCode})',
          );
        }
        await _consumeResponseStream(
          segRes.stream,
          control: control,
          onBytes: (chunk) async {
            await raf.writeFrom(chunk);
            totalWritten += chunk.length;
          },
        );
        final nowUtc = _now().toUtc();
        if (nowUtc.difference(lastEmitAt) >= progressThrottle) {
          lastEmitAt = nowUtc;
          final currentItem =
              initialItem?.copyWith(
                status: DownloadStatus.downloading,
                downloadedBytes: audioBytes + totalWritten,
                updatedAtMs: nowUtc.millisecondsSinceEpoch,
              ) ??
              await _downloadDao.findByVideoId(videoId);
          if (currentItem != null) _emit(currentItem);
        }
      }
      await raf.flush();
    } finally {
      control.clearAbort();
      await raf.close();
    }

    if (control.interrupted || _disposed || totalWritten <= 0) {
      if (!control.paused) {
        await _safeDeleteFile(partFile);
      }
      return 0;
    }
    if (await finalFile.exists()) await finalFile.delete();
    await partFile.rename(finalFile.path);
    return totalWritten;
  }

  Future<void> _handlePausedOutsideStream(String videoId) async {
    await _downloadDao.updateStatus(videoId, status: DownloadStatus.paused);
    final updated = await _downloadDao.findByVideoId(videoId);
    if (updated != null) _emit(updated);
  }

  Future<void> _handleCanceledOutsideStream(String videoId) async {
    final existing = await _downloadDao.findByVideoId(videoId);
    await _cleanupPartFilesForVideo(videoId, extraPath: existing?.filePath);
    await _downloadDao.updateStatus(
      videoId,
      status: DownloadStatus.canceled,
      downloadedBytes: 0,
      clearFilePath: true,
      clearError: true,
    );
    final updated = await _downloadDao.findByVideoId(videoId);
    if (updated != null) _emit(updated);
  }

  void _emit(DownloadItem item) {
    if (!_updatesController.isClosed) {
      _updatesController.add(item);
    }
  }

  void _notifyIdleIfDone() {
    if (!isIdle) return;
    final waiters = List<Completer<void>>.from(_idleWaiters);
    _idleWaiters.clear();
    for (final waiter in waiters) {
      if (!waiter.isCompleted) {
        waiter.complete();
      }
    }
  }

  static AudioFormat? _pickDirectAudioFormat(StreamInfo stream) {
    for (final fmt in stream.audioFormats) {
      if (PlayerAdapter.isHlsFormat(fmt)) continue;
      if (fmt.mime.toLowerCase().startsWith('audio/') && fmt.url.isNotEmpty) {
        return fmt;
      }
    }
    return null;
  }

  static String _extensionForMime(String mime) {
    final lower = mime.toLowerCase();
    if (lower.startsWith('audio/webm')) return '.webm';
    if (lower.startsWith('audio/mp4')) return '.m4a';
    if (lower.startsWith('audio/mpeg') || lower.startsWith('audio/mp3')) {
      return '.mp3';
    }
    if (lower.startsWith('audio/ogg')) return '.ogg';
    return '.audio';
  }

  static String _safeFilename(String videoId) {
    return videoId.replaceAll(RegExp(r'[^A-Za-z0-9_-]'), '_');
  }

  static int? _parseContentRangeTotal(String? header) {
    if (header == null) return null;
    final slashIdx = header.lastIndexOf('/');
    if (slashIdx < 0 || slashIdx + 1 >= header.length) return null;
    final totalStr = header.substring(slashIdx + 1).trim();
    if (totalStr == '*') return null;
    return int.tryParse(totalStr);
  }

  static Future<void> _drainQuietly(http.StreamedResponse response) async {
    try {
      final sub = response.stream.listen((_) {});
      await sub.cancel();
    } catch (_) {}
  }

  static Future<bool> _isNonEmptyFile(String path) async {
    final file = File(path);
    if (!await file.exists()) return false;
    return (await file.length()) > 0;
  }

  static Future<void> _safeDeleteFile(File file) async {
    try {
      if (await file.exists()) {
        await file.delete();
      }
    } catch (_) {}
  }

  Future<void> _cleanupPartFilesForVideo(
    String videoId, {
    String? extraPath,
  }) async {
    final base = _safeFilename(videoId);
    for (final ext in const ['.webm', '.m4a', '.mp3', '.ogg', '.audio']) {
      await _safeDeleteFile(File(p.join(downloadsDirectory, '$base$ext.part')));
    }
    for (final vext in kCompanionVideoExtensions) {
      await _safeDeleteFile(
        File(p.join(downloadsDirectory, '$base.video$vext.part')),
      );
    }
    if (extraPath != null && extraPath.isNotEmpty) {
      if (extraPath.endsWith('.part')) {
        await _safeDeleteFile(File(extraPath));
      }
      for (final videoPath in companionVideoCandidatePaths(extraPath)) {
        await _safeDeleteFile(File('$videoPath.part'));
      }
    }
  }

  Future<void> _cleanupAllFilesForVideo(
    String videoId, {
    String? trackedPath,
  }) async {
    _queuedTracks.remove(videoId);
    await _cleanupPartFilesForVideo(videoId, extraPath: trackedPath);
    final base = _safeFilename(videoId);
    for (final ext in const ['.webm', '.m4a', '.mp3', '.ogg', '.audio']) {
      await _safeDeleteFile(File(p.join(downloadsDirectory, '$base$ext')));
    }
    for (final vext in kCompanionVideoExtensions) {
      await _safeDeleteFile(
        File(p.join(downloadsDirectory, '$base.video$vext')),
      );
    }
    if (trackedPath != null && trackedPath.isNotEmpty) {
      await _safeDeleteFile(File(trackedPath));
      for (final videoPath in companionVideoCandidatePaths(trackedPath)) {
        await _safeDeleteFile(File(videoPath));
      }
    }
  }
}
