/// SQLite DAO for profile-isolated offline scrobble retry queue (`pending_scrobbles`).
///
/// Ownership: `lib/core/storage/`. Pure Dart; never imports Flutter UI libraries.
library;

import 'package:sqflite_common_ffi/sqflite_ffi.dart';
import 'package:ytmusic_client/core/scrobble/scrobble_models.dart';
import 'package:ytmusic_client/core/storage/app_database.dart';
import 'package:ytmusic_client/core/util/util.dart';

final class ScrobbleDao {
  ScrobbleDao(this._database, {DateTime Function()? now})
    : _now = now ?? DateTime.now;

  final AppDatabase _database;
  final DateTime Function() _now;
  bool _knownGloballyEmpty = false;

  bool get knownGloballyEmpty => _knownGloballyEmpty;

  Database get _db => _database.db;

  Future<String> enqueue({
    required String profileId,
    required ScrobbleProvider provider,
    required ScrobbleTrack track,
    String? lastError,
    int initialRetryDelayMs = 0,
  }) async {
    final nowUtc = _now().toUtc();
    final nowMs = nowUtc.millisecondsSinceEpoch;
    final id = generateUuidV7Hex32(now: nowUtc);
    _knownGloballyEmpty = false;
    await _db.insert('pending_scrobbles', {
      'id': id,
      'profile_id': profileId,
      'provider': provider.storageKey,
      'artist': track.artist,
      'track_title': track.title,
      'album': track.album,
      'duration_sec': track.durationSeconds,
      'started_at_sec': track.startedAtSeconds,
      'video_id': track.videoId,
      'attempts': 1,
      'next_retry_at_ms': nowMs + initialRetryDelayMs,
      'last_error': lastError,
      'created_at_ms': nowMs,
    }, conflictAlgorithm: ConflictAlgorithm.replace);
    return id;
  }

  /// Returns due pending scrobbles for [profileId] in chronological order
  /// (`started_at_sec ASC`, `created_at_ms ASC`).
  Future<List<PendingScrobbleRecord>> listDue({
    required String profileId,
    required int nowMs,
    int limit = 50,
    bool ignoreBackoff = false,
  }) async {
    if (_knownGloballyEmpty) return const [];
    final rows = await _db.query(
      'pending_scrobbles',
      where: ignoreBackoff
          ? 'profile_id = ?'
          : 'profile_id = ? AND next_retry_at_ms <= ?',
      whereArgs: ignoreBackoff ? [profileId] : [profileId, nowMs],
      orderBy: 'started_at_sec ASC, created_at_ms ASC',
      limit: limit,
    );
    final out = <PendingScrobbleRecord>[];
    for (final row in rows) {
      final provider = ScrobbleProvider.fromStorageKey(
        row['provider']?.toString() ?? '',
      );
      if (provider == null) continue;
      out.add(
        PendingScrobbleRecord(
          id: row['id'].toString(),
          profileId: row['profile_id'].toString(),
          provider: provider,
          track: ScrobbleTrack(
            artist: row['artist'].toString(),
            title: row['track_title'].toString(),
            album: row['album']?.toString(),
            durationSeconds: (row['duration_sec'] as num?)?.toInt() ?? 0,
            startedAtSeconds: (row['started_at_sec'] as num?)?.toInt() ?? 0,
            videoId: row['video_id']?.toString(),
          ),
          attempts: (row['attempts'] as num?)?.toInt() ?? 0,
          nextRetryAtMs: (row['next_retry_at_ms'] as num?)?.toInt() ?? 0,
          lastError: row['last_error']?.toString(),
          createdAtMs: (row['created_at_ms'] as num?)?.toInt() ?? 0,
        ),
      );
    }
    return out;
  }

  Future<int> pendingCount({required String profileId}) async {
    if (_knownGloballyEmpty) return 0;
    final rows = await _db.rawQuery(
      'SELECT COUNT(*) AS cnt, '
      '(SELECT COUNT(*) FROM pending_scrobbles) AS total_cnt '
      'FROM pending_scrobbles WHERE profile_id = ?',
      [profileId],
    );
    if (rows.isEmpty) {
      _knownGloballyEmpty = true;
      return 0;
    }
    final total = (rows.first['total_cnt'] as num?)?.toInt() ?? 0;
    if (total == 0) {
      _knownGloballyEmpty = true;
      return 0;
    }
    return (rows.first['cnt'] as num?)?.toInt() ?? 0;
  }

  Future<void> deleteById(String id) async {
    await _db.delete('pending_scrobbles', where: 'id = ?', whereArgs: [id]);
  }

  Future<void> markRetryFailed({
    required String id,
    required int attempts,
    required int nextRetryAtMs,
    String? error,
  }) async {
    await _db.update(
      'pending_scrobbles',
      {
        'attempts': attempts,
        'next_retry_at_ms': nextRetryAtMs,
        'last_error': error,
      },
      where: 'id = ?',
      whereArgs: [id],
    );
  }

  Future<void> clearProfile({
    required String profileId,
    ScrobbleProvider? provider,
  }) async {
    if (provider == null) {
      await _db.delete(
        'pending_scrobbles',
        where: 'profile_id = ?',
        whereArgs: [profileId],
      );
    } else {
      await _db.delete(
        'pending_scrobbles',
        where: 'profile_id = ? AND provider = ?',
        whereArgs: [profileId, provider.storageKey],
      );
    }
  }
}
