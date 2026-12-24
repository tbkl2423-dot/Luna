/// Offline downloads state and queue commands (`CONTRACTS.md` §6.7).
///
/// Ownership: `lib/state/`. Foundation-only reactivity (`ChangeNotifier`).
library;

import 'dart:async';

import 'package:flutter/foundation.dart';
import 'package:ytmusic_client/core/downloads/download_manager.dart';
import 'package:ytmusic_client/core/downloads/download_models.dart';
import 'package:ytmusic_client/core/innertube/models/models.dart';
import 'package:ytmusic_client/core/playback/diagnostics_formatter.dart';
import 'package:ytmusic_client/core/storage/download_dao.dart';
import 'package:ytmusic_client/state/commands.dart';

abstract interface class DownloadBatch implements Listenable {
  int get batchTotal;
  int get batchDone;
  int get batchFailed;
  int get batchSkipped;
  bool get batchBusy;
  bool get batchPaused;
  Future<void> pauseBatch();
  void resumeBatch();
  Future<void> cancelBatch();
  void dismissBatch();
}

final class DownloadsState extends ChangeNotifier implements DownloadBatch {
  DownloadDao? _dao;
  DownloadManager? _manager;
  StreamSubscription<DownloadItem>? _sub;
  bool _disposed = false;

  Map<String, DownloadItem> _byVideoId = const {};
  List<DownloadItem> _items = const [];
  int _totalStorageBytes = 0;
  CommandResult? _lastResult;

  final _pending = <String, Track>{};
  final _active = <String, Track>{};
  final _batch = <String>{};
  final _skipped = <String>{};
  final _errors = <String>{};
  final _batchPauses = <String>{};
  bool _paused = false;
  bool _canceling = false;

  @override
  bool get batchPaused => _paused;
  @override
  bool get batchBusy => _pending.isNotEmpty || _active.isNotEmpty;
  @override
  int get batchTotal => _batch.length;
  @override
  int get batchSkipped => _skipped.length;
  @override
  int get batchDone => _batch.where(isDownloaded).length;
  @override
  int get batchFailed => _batch
      .where(
        (id) =>
            _errors.contains(id) ||
            (!_pending.containsKey(id) &&
                statusFor(id) == DownloadStatus.failed),
      )
      .length;

  /// Returns a concise, privacy-safe failure reason for UI rows.
  String failureReasonFor(DownloadItem item) =>
      summarizeDownloadFailure(item.errorMessage);

  @override
  void dismissBatch() {
    if (batchBusy) return;
    _batch.clear();
    _skipped.clear();
    _errors.clear();
    _paused = false;
    if (!_disposed) notifyListeners();
  }

  /// Enqueues a batch of YouTube Music tracks (e.g. a playlist or album) using
  /// the shared throttled 2-concurrent batch downloader with pause/cancel support.
  bool downloadTracks(Iterable<Track> tracks) {
    if (_disposed || _manager == null || _canceling) return false;
    if (!batchBusy) dismissBatch();
    for (final track in tracks) {
      if (track.videoId.trim().isEmpty) continue;
      if (_batch.add(track.videoId)) _pending[track.videoId] = track;
    }
    _pumpBatch();
    return _batch.isNotEmpty;
  }

  void _pumpBatch() {
    if (_disposed) return;
    while (!_paused &&
        !_canceling &&
        _active.length < 2 &&
        _pending.isNotEmpty) {
      final id = _pending.keys.first;
      final track = _pending.remove(id)!;
      _active[id] = track;
      unawaited(_downloadOne(track));
    }
    notifyListeners();
  }

  Future<void> _downloadOne(Track track) async {
    final manager = _manager!;
    final id = track.videoId;
    try {
      final item = await manager.enqueue(track);
      if (_disposed || manager != _manager) return;
      if (item.isCompleted) {
        _skipped.add(id);
      } else {
        if (_canceling) {
          await manager.cancel(id);
        } else if (_paused) {
          _batchPauses.add(id);
          await manager.pause(id);
        }
        await manager.waitForVideo(id);
      }
      if (_disposed || manager != _manager) return;
      final last = await _dao!.findByVideoId(id);
      if (!_disposed && manager == _manager && last != null) {
        _handleUpdate(last);
        if (last.status == DownloadStatus.paused &&
            !_canceling &&
            _batchPauses.contains(id)) {
          _pending[id] = track;
        }
      }
    } catch (_) {
      if (manager == _manager) _errors.add(id);
    } finally {
      if (manager == _manager) {
        _batchPauses.remove(id);
        _active.remove(id);
        _pumpBatch();
      }
    }
  }

  @override
  Future<void> pauseBatch() async {
    if (_paused || _canceling) return;
    _paused = true;
    _batchPauses.addAll(_active.keys);
    notifyListeners();
    await Future.wait([for (final id in _active.keys.toList()) pause(id)]);
  }

  @override
  void resumeBatch() {
    if (_canceling) return;
    _paused = false;
    _pumpBatch();
  }

  @override
  Future<void> cancelBatch() async {
    if (_canceling) return;
    final manager = _manager;
    _canceling = true;
    final ids = {
      ..._active.keys,
      ..._pending.keys.where((id) => statusFor(id) == DownloadStatus.paused),
    };
    _pending.clear();
    try {
      await Future.wait([for (final id in ids) cancel(id)]);
      while (_active.isNotEmpty && !_disposed && manager == _manager) {
        await Future<void>.delayed(const Duration(milliseconds: 10));
      }
    } finally {
      if (manager == _manager) {
        _canceling = false;
        dismissBatch();
      }
    }
  }

  List<DownloadItem> get items => _items;
  Map<String, DownloadItem> get byVideoId => _byVideoId;
  String? get downloadsDirectory => _manager?.downloadsDirectory;
  int get completedCount => _items.where((i) => i.isCompleted).length;
  int get activeCount => _items.where((i) => i.isActive).length;
  int get totalStorageBytes => _totalStorageBytes;
  String get phaseLabel =>
      'Phase 4 (Chunked resumable downloads & offline-first playback)';
  CommandResult? get lastResult => _lastResult;

  bool isDownloaded(String videoId) =>
      _byVideoId[videoId]?.status == DownloadStatus.completed;

  DownloadStatus? statusFor(String videoId) => _byVideoId[videoId]?.status;

  void attachManager({
    required DownloadDao downloadDao,
    required DownloadManager manager,
  }) {
    _items = const [];
    _byVideoId = const {};
    _totalStorageBytes = 0;
    _lastResult = null;
    _pending.clear();
    _active.clear();
    _batch.clear();
    _skipped.clear();
    _errors.clear();
    _batchPauses.clear();
    _canceling = _paused = false;
    _dao = downloadDao;
    _manager = manager;
    _sub?.cancel();
    _sub = manager.updates.listen(_handleUpdate);
    notifyListeners();
  }

  void _handleUpdate(DownloadItem updated) {
    if (_disposed || updated.deviceId != _dao?.deviceId) return;
    final nextMap = Map<String, DownloadItem>.from(_byVideoId);
    nextMap[updated.videoId] = updated;
    _byVideoId = Map<String, DownloadItem>.unmodifiable(nextMap);
    final list = nextMap.values.toList()
      ..sort((a, b) => b.updatedAtMs.compareTo(a.updatedAtMs));
    _items = List<DownloadItem>.unmodifiable(list);
    _recomputeTotalBytesLocally();
    notifyListeners();
  }

  void _recomputeTotalBytesLocally() {
    var total = 0;
    for (final item in _items) {
      if (item.isCompleted) {
        total += item.totalBytes ?? item.downloadedBytes;
      }
    }
    _totalStorageBytes = total;
  }

  Future<CommandResult> refresh() async {
    final dao = _dao;
    if (dao == null || _disposed) {
      const result = CommandFailure(
        StorageFailure('Download store is not attached.'),
      );
      _lastResult = result;
      if (!_disposed) notifyListeners();
      return result;
    }

    try {
      final list = await dao.listAll();
      final totalBytes = await dao.totalCompletedBytes();
      if (_disposed || dao != _dao) {
        return const CommandSuccess<void>();
      }
      _items = List<DownloadItem>.unmodifiable(list);
      _byVideoId = Map<String, DownloadItem>.unmodifiable({
        for (final item in list) item.videoId: item,
      });
      _totalStorageBytes = totalBytes;
      final result = CommandSuccess<int>(list.length);
      _lastResult = result;
      notifyListeners();
      return result;
    } catch (e) {
      final result = CommandFailure(
        StorageFailure('Failed to read downloads: $e'),
      );
      _lastResult = result;
      if (!_disposed) notifyListeners();
      return result;
    }
  }

  Future<CommandResult> enqueue(Track track) => downloadTrack(track);

  /// Luna: una cancion elegida en Apple primero necesita su audio.
  Future<Track?> Function(Track t)? alista;

  Future<CommandResult> downloadTrack(Track track) async {
    if (track.videoId.startsWith('apple:')) {
      final lista = await alista?.call(track);
      if (lista == null) {
        return const CommandFailure(NotFound('Sona no encontró esa canción.'));
      }
      track = lista;
    }
    final manager = _manager;
    if (manager == null) {
      const result = CommandFailure(
        InvalidState('DownloadManager is not initialized.'),
      );
      _lastResult = result;
      notifyListeners();
      return result;
    }
    try {
      final item = await manager.enqueue(track);
      _handleUpdate(item);
      final result = CommandSuccess<DownloadItem>(item);
      _lastResult = result;
      notifyListeners();
      return result;
    } catch (e) {
      final result = CommandFailure(
        StorageFailure('Failed to enqueue download: $e'),
      );
      _lastResult = result;
      notifyListeners();
      return result;
    }
  }

  Future<CommandResult> downloadByVideoId(String videoId) {
    final clean = videoId.trim();
    if (clean.isEmpty) {
      const result = CommandFailure(InvalidState('videoId must not be empty.'));
      _lastResult = result;
      notifyListeners();
      return Future.value(result);
    }
    return downloadTrack(Track(videoId: clean, title: 'Video $clean'));
  }

  Future<CommandResult> pause(String videoId) async {
    final manager = _manager;
    if (manager == null) {
      return const CommandFailure(InvalidState('DownloadManager unavailable.'));
    }
    try {
      await manager.pause(videoId);
      const result = CommandSuccess<void>();
      _lastResult = result;
      notifyListeners();
      return result;
    } catch (e) {
      final result = CommandFailure(StorageFailure('Pause failed: $e'));
      _lastResult = result;
      notifyListeners();
      return result;
    }
  }

  Future<CommandResult> resume(String videoId) async {
    final manager = _manager;
    if (manager == null) {
      return const CommandFailure(InvalidState('DownloadManager unavailable.'));
    }
    try {
      if (_paused && _batch.contains(videoId)) {
        resumeBatch();
      } else {
        await manager.resume(videoId);
      }
      const result = CommandSuccess<void>();
      _lastResult = result;
      notifyListeners();
      return result;
    } catch (e) {
      final result = CommandFailure(StorageFailure('Resume failed: $e'));
      _lastResult = result;
      notifyListeners();
      return result;
    }
  }

  Future<CommandResult> cancel(String videoId) async {
    final manager = _manager;
    if (manager == null) {
      return const CommandFailure(InvalidState('DownloadManager unavailable.'));
    }
    try {
      _pending.remove(videoId);
      _batchPauses.remove(videoId);
      await manager.cancel(videoId);
      const result = CommandSuccess<void>();
      _lastResult = result;
      notifyListeners();
      return result;
    } catch (e) {
      final result = CommandFailure(StorageFailure('Cancel failed: $e'));
      _lastResult = result;
      notifyListeners();
      return result;
    }
  }

  Future<CommandResult> retry(String videoId) async {
    final manager = _manager;
    if (manager == null) {
      return const CommandFailure(InvalidState('DownloadManager unavailable.'));
    }
    try {
      await manager.retry(videoId);
      const result = CommandSuccess<void>();
      _lastResult = result;
      notifyListeners();
      return result;
    } catch (e) {
      final result = CommandFailure(StorageFailure('Retry failed: $e'));
      _lastResult = result;
      notifyListeners();
      return result;
    }
  }

  Future<CommandResult> remove(String videoId) => delete(videoId);

  Future<CommandResult> delete(String videoId) async {
    final manager = _manager;
    if (manager == null) {
      return const CommandFailure(InvalidState('DownloadManager unavailable.'));
    }
    try {
      await manager.delete(videoId);
      return await refresh();
    } catch (e) {
      final result = CommandFailure(StorageFailure('Delete failed: $e'));
      _lastResult = result;
      notifyListeners();
      return result;
    }
  }

  Future<CommandResult> clearAll() async {
    final manager = _manager;
    if (manager == null) {
      return const CommandFailure(InvalidState('DownloadManager unavailable.'));
    }
    try {
      if (batchBusy) await cancelBatch();
      await manager.clearAll();
      return await refresh();
    } catch (e) {
      final result = CommandFailure(StorageFailure('Clear all failed: $e'));
      _lastResult = result;
      notifyListeners();
      return result;
    }
  }

  @override
  void dispose() {
    _disposed = true;
    _sub?.cancel();
    super.dispose();
  }
}
