/// Data Access Object for device-local `downloads` state (`SCHEMA.sql` v2).
///
/// Ownership: `lib/core/storage/`. Never imports Flutter UI libraries.
library;

import 'dart:io';

import 'package:sqflite_common_ffi/sqflite_ffi.dart';
import 'package:ytmusic_client/core/downloads/download_models.dart';
import 'package:ytmusic_client/core/storage/app_database.dart';

final class DownloadDao {
  DownloadDao(this._db, {DateTime Function()? now, this.profileScope})
    : _now = now ?? DateTime.now;

  final AppDatabase _db;
  final DateTime Function() _now;

  // Keep the v4 composite primary key. Each DAO is bound to one immutable
  // profile, so delayed writes cannot be redirected by an account switch.
  final String? profileScope;
  String get deviceId =>
      profileScope == null ? _db.deviceId : '${_db.deviceId}/$profileScope';

  Future<void> upsert(DownloadItem item) async {
    await _db.db.insert('downloads', {
      'video_id': item.videoId,
      'device_id': deviceId,
      'state': item.status.name,
      'file_path': item.filePath,
      'itag': item.itag,
      'mime': item.mimeType,
      'codec': item.codec,
      'bitrate': item.bitrate,
      'sample_rate': item.sampleRate,
      'channels': item.channels,
      'size_bytes': item.totalBytes,
      'downloaded_bytes': item.downloadedBytes,
      'sha256': item.sha256,
      'loudness_db': item.loudnessDb,
      'title_snapshot': item.title,
      'artist_snapshot': item.artistLabel,
      'duration_ms': item.durationMs,
      'requested_at_ms': item.createdAtMs,
      'completed_at_ms': item.completedAtMs,
      'last_error': item.errorMessage,
      'updated_at_ms': item.updatedAtMs,
      'deleted': item.deleted ? 1 : 0,
    }, conflictAlgorithm: ConflictAlgorithm.replace);
  }

  Future<void> updateStatus(
    String videoId, {
    required DownloadStatus status,
    int? downloadedBytes,
    int? totalBytes,
    String? filePath,
    bool clearFilePath = false,
    int? itag,
    String? mimeType,
    String? codec,
    int? bitrate,
    int? sampleRate,
    int? channels,
    String? sha256,
    double? loudnessDb,
    String? errorMessage,
    bool clearError = false,
    int? completedAtMs,
    DateTime? now,
  }) async {
    final nowMs = (now ?? _now()).toUtc().millisecondsSinceEpoch;
    final values = <String, Object?>{
      'state': status.name,
      'updated_at_ms': nowMs,
      'deleted': status == DownloadStatus.deleted ? 1 : 0,
    };
    if (downloadedBytes != null) {
      values['downloaded_bytes'] = downloadedBytes;
    }
    if (totalBytes != null) {
      values['size_bytes'] = totalBytes;
    }
    if (clearFilePath) {
      values['file_path'] = null;
    } else if (filePath != null) {
      values['file_path'] = filePath;
    }
    if (itag != null) values['itag'] = itag;
    if (mimeType != null) values['mime'] = mimeType;
    if (codec != null) values['codec'] = codec;
    if (bitrate != null) values['bitrate'] = bitrate;
    if (sampleRate != null) values['sample_rate'] = sampleRate;
    if (channels != null) values['channels'] = channels;
    if (sha256 != null) values['sha256'] = sha256;
    if (loudnessDb != null) values['loudness_db'] = loudnessDb;
    if (clearError) {
      values['last_error'] = null;
    } else if (errorMessage != null) {
      values['last_error'] = errorMessage;
    }
    if (completedAtMs != null) {
      values['completed_at_ms'] = completedAtMs;
    }

    await _db.db.update(
      'downloads',
      values,
      where: 'video_id = ? AND device_id = ?',
      whereArgs: [videoId, deviceId],
    );
  }

  Future<void> updateProgress(
    String videoId, {
    required int downloadedBytes,
    int? totalBytes,
    DateTime? now,
  }) async {
    final nowMs = (now ?? _now()).toUtc().millisecondsSinceEpoch;
    final values = <String, Object?>{
      'downloaded_bytes': downloadedBytes,
      'updated_at_ms': nowMs,
    };
    if (totalBytes != null) {
      values['size_bytes'] = totalBytes;
    }
    await _db.db.update(
      'downloads',
      values,
      where: 'video_id = ? AND device_id = ?',
      whereArgs: [videoId, deviceId],
    );
  }

  Future<DownloadItem?> findByVideoId(String videoId) async {
    final rows = await _db.db.rawQuery(
      '''
      SELECT d.*,
             CASE WHEN json_valid(t.album_json) THEN json_extract(t.album_json,'\$.name') END AS resolved_album,
             COALESCE(NULLIF(d.title_snapshot, ''), t.title, 'Video ' || d.video_id) AS resolved_title,
             COALESCE(NULLIF(d.artist_snapshot, ''), 'Unknown artist') AS resolved_artist,
             CASE WHEN d.duration_ms > 0 THEN d.duration_ms ELSE COALESCE(t.duration_ms, 0) END AS resolved_duration_ms,
             COALESCE(d.loudness_db, t.loudness_db) AS resolved_loudness_db
      FROM downloads d
      LEFT JOIN tracks t ON t.video_id = d.video_id
      WHERE instr(d.video_id, ':') = 0 AND d.video_id = ? AND d.device_id = ? AND d.deleted = 0
      LIMIT 1
      ''',
      [videoId, deviceId],
    );
    if (rows.isEmpty) {
      return null;
    }
    return _rowToItem(rows.first);
  }

  Future<DownloadItem?> findCompletedByVideoId(String videoId) async {
    final item = await findByVideoId(videoId);
    if (item == null || item.status != DownloadStatus.completed) {
      return null;
    }
    return item;
  }

  Future<List<DownloadItem>> listAll({bool includeDeleted = false}) async {
    final deletedClause = includeDeleted ? '' : 'AND d.deleted = 0';
    final rows = await _db.db.rawQuery(
      '''
      SELECT d.*,
             CASE WHEN json_valid(t.album_json) THEN json_extract(t.album_json,'\$.name') END AS resolved_album,
             COALESCE(NULLIF(d.title_snapshot, ''), t.title, 'Video ' || d.video_id) AS resolved_title,
             COALESCE(NULLIF(d.artist_snapshot, ''), 'Unknown artist') AS resolved_artist,
             CASE WHEN d.duration_ms > 0 THEN d.duration_ms ELSE COALESCE(t.duration_ms, 0) END AS resolved_duration_ms,
             COALESCE(d.loudness_db, t.loudness_db) AS resolved_loudness_db
      FROM downloads d
      LEFT JOIN tracks t ON t.video_id = d.video_id
      WHERE d.device_id = ? AND instr(d.video_id, ':') = 0 $deletedClause
      ORDER BY d.updated_at_ms DESC, d.video_id ASC
      ''',
      [deviceId],
    );
    return rows.map(_rowToItem).toList(growable: false);
  }

  Future<int> totalCompletedBytes() async {
    final rows = await _db.db.rawQuery(
      '''
      SELECT COALESCE(SUM(COALESCE(size_bytes, downloaded_bytes, 0)), 0) AS total_bytes
      FROM downloads
      WHERE device_id = ? AND instr(video_id, ':') = 0 AND state IN ('completed', 'ready') AND deleted = 0
      ''',
      [deviceId],
    );
    if (rows.isEmpty) return 0;
    return (rows.first['total_bytes'] as num?)?.toInt() ?? 0;
  }

  Future<int> deleteByVideoId(String videoId) {
    return _db.db.delete(
      'downloads',
      where: 'video_id = ? AND device_id = ?',
      whereArgs: [videoId, deviceId],
    );
  }

  Future<int> deleteAll() {
    return _db.db.delete(
      'downloads',
      where: "device_id = ? AND instr(video_id, ':') = 0",
      whereArgs: [deviceId],
    );
  }

  /// Reconciles download rows at startup:
  /// - Completed rows whose files disappeared or became empty on disk are marked `failed`.
  /// - Active (`downloading` / `queued`) rows left from an abrupt termination become `paused`.
  Future<DownloadReconcileResult> reconcileOnStartup({
    Future<bool> Function(String path)? fileExists,
  }) async {
    final existsCheck = fileExists ?? _defaultNonEmptyFileExists;
    final items = await listAll();
    var missingFiles = 0;
    var interrupted = 0;

    for (final item in items) {
      if (item.status == DownloadStatus.completed) {
        final path = item.filePath;
        final ok = path != null && path.isNotEmpty && await existsCheck(path);
        if (!ok) {
          missingFiles++;
          await updateStatus(
            item.videoId,
            status: DownloadStatus.failed,
            clearFilePath: true,
            downloadedBytes: 0,
            errorMessage: 'Local file missing on disk',
          );
        }
      } else if (item.status == DownloadStatus.downloading ||
          item.status == DownloadStatus.queued) {
        interrupted++;
        await updateStatus(
          item.videoId,
          status: DownloadStatus.paused,
          errorMessage: 'Interrupted by app restart',
        );
      }
    }

    return DownloadReconcileResult(
      missingFilesReconciled: missingFiles,
      interruptedPaused: interrupted,
    );
  }

  static Future<bool> _defaultNonEmptyFileExists(String path) async {
    final file = File(path);
    if (!await file.exists()) return false;
    return (await file.length()) > 0;
  }

  static DownloadItem _rowToItem(Map<String, Object?> row) {
    final videoId = row['video_id'] as String;
    return DownloadItem(
      videoId: videoId,
      deviceId: row['device_id'] as String,
      title: (row['resolved_title'] as String?) ?? 'Video $videoId',
      albumName: row['resolved_album'] as String?,
      artistLabel: (row['resolved_artist'] as String?) ?? 'Unknown artist',
      durationMs: (row['resolved_duration_ms'] as num?)?.toInt() ?? 0,
      status: DownloadStatus.fromDbValue(row['state'] as String?),
      filePath: row['file_path'] as String?,
      itag: (row['itag'] as num?)?.toInt(),
      mimeType: row['mime'] as String?,
      codec: row['codec'] as String?,
      bitrate: (row['bitrate'] as num?)?.toInt(),
      sampleRate: (row['sample_rate'] as num?)?.toInt(),
      channels: (row['channels'] as num?)?.toInt(),
      totalBytes: (row['size_bytes'] as num?)?.toInt(),
      downloadedBytes: (row['downloaded_bytes'] as num?)?.toInt() ?? 0,
      sha256: row['sha256'] as String?,
      loudnessDb: (row['resolved_loudness_db'] as num?)?.toDouble(),
      errorMessage: row['last_error'] as String?,
      createdAtMs:
          (row['requested_at_ms'] as num?)?.toInt() ??
          (row['updated_at_ms'] as num?)?.toInt() ??
          0,
      updatedAtMs: (row['updated_at_ms'] as num?)?.toInt() ?? 0,
      completedAtMs: (row['completed_at_ms'] as num?)?.toInt(),
      deleted: ((row['deleted'] as num?)?.toInt() ?? 0) != 0,
    );
  }
}
