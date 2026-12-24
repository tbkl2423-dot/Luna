/// Data Access Object for PocketBase sync cursors, non-secret config, dirty `play_events`,
/// and LWW `settings` records (`SCHEMA.sql` §1, §3).
///
/// Ownership: `lib/core/storage/`. Pure Dart; never stores PocketBase auth tokens or passwords.
library;

import 'dart:convert';

import 'package:sqflite_common_ffi/sqflite_ffi.dart';
import 'package:ytmusic_client/core/storage/app_database.dart';
import 'package:ytmusic_client/core/storage/listening_session_dao.dart';
import 'package:ytmusic_client/core/sync/sync_models.dart';

final class SyncDao {
  SyncDao(this._db);

  final AppDatabase _db;

  static const String collectionPlayEvents = 'play_events';
  static const String collectionUserSettings = 'user_settings';

  static const String metaKeyServerUrl = 'sync_server_url';
  static const String metaKeyUserId = 'sync_user_id';
  static const String metaKeyUserEmail = 'sync_user_email';
  static const String metaKeyAutoSync = 'sync_auto_enabled';

  static const Set<String> syncableSettingKeys = {
    'equalizer',
    'loudnessNormalizationEnabled',
    'watchtimeReportingEnabled',
    'cacheBudgetBytes',
  };

  // ---------------------------------------------------------------------------
  static final _profileKey = RegExp(r'^profile\.[0-9a-f]{64}\.([a-zA-Z]+)$');
  static bool _syncable(String key) => syncableSettingKeys.contains(
    _profileKey.firstMatch(key)?.group(1) ?? key,
  );

  // Non-secret Sync Configuration (`meta` table)
  // ---------------------------------------------------------------------------

  Future<SyncConfig> readConfig() async {
    final rows = await _db.db.query(
      'meta',
      columns: ['key', 'value'],
      where: 'key IN (?, ?, ?, ?)',
      whereArgs: [
        metaKeyServerUrl,
        metaKeyUserId,
        metaKeyUserEmail,
        metaKeyAutoSync,
      ],
    );
    final map = <String, String>{};
    for (final row in rows) {
      final key = row['key'];
      final val = row['value'];
      if (key is String && val is String) {
        map[key] = val;
      }
    }

    final rawUrl = map[metaKeyServerUrl]?.trim();
    final rawUserId = map[metaKeyUserId]?.trim();
    final rawEmail = map[metaKeyUserEmail]?.trim();
    final rawAuto = map[metaKeyAutoSync]?.trim().toLowerCase();

    return SyncConfig(
      serverUrl: (rawUrl == null || rawUrl.isEmpty) ? null : rawUrl,
      userId: (rawUserId == null || rawUserId.isEmpty) ? null : rawUserId,
      email: (rawEmail == null || rawEmail.isEmpty) ? null : rawEmail,
      autoSyncEnabled: rawAuto == 'true' || rawAuto == '1',
    );
  }

  Future<void> saveServerUrl(String? serverUrl) async {
    final trimmed = serverUrl?.trim();
    if (trimmed == null || trimmed.isEmpty) {
      await _db.db.delete(
        'meta',
        where: 'key = ?',
        whereArgs: [metaKeyServerUrl],
      );
      return;
    }
    await _db.db.insert('meta', {
      'key': metaKeyServerUrl,
      'value': trimmed,
    }, conflictAlgorithm: ConflictAlgorithm.replace);
  }

  Future<void> saveAuthProfile({
    required String userId,
    required String email,
  }) async {
    await _db.transaction((txn) async {
      await txn.insert('meta', {
        'key': metaKeyUserId,
        'value': userId.trim(),
      }, conflictAlgorithm: ConflictAlgorithm.replace);
      await txn.insert('meta', {
        'key': metaKeyUserEmail,
        'value': email.trim(),
      }, conflictAlgorithm: ConflictAlgorithm.replace);
    });
  }

  Future<void> clearAuthProfile() async {
    await _db.db.delete(
      'meta',
      where: 'key IN (?, ?)',
      whereArgs: [metaKeyUserId, metaKeyUserEmail],
    );
  }

  Future<void> saveAutoSyncEnabled(bool enabled) async {
    await _db.db.insert('meta', {
      'key': metaKeyAutoSync,
      'value': enabled ? 'true' : 'false',
    }, conflictAlgorithm: ConflictAlgorithm.replace);
  }

  // ---------------------------------------------------------------------------
  // Per-collection sync cursors (`sync_state` table)
  // ---------------------------------------------------------------------------

  Future<CollectionSyncCursor?> readCursor(String collection) async {
    final rows = await _db.db.query(
      'sync_state',
      where: 'collection = ?',
      whereArgs: [collection],
      limit: 1,
    );
    if (rows.isEmpty) {
      return null;
    }
    final row = rows.first;
    return CollectionSyncCursor(
      collection: row['collection'] as String,
      lastPushedSeq: row['last_pushed_seq'] as String?,
      lastPulledSeq: row['last_pulled_seq'] as String?,
      lastOkAtMs: (row['last_ok_at_ms'] as num?)?.toInt(),
      lastError: row['last_error'] as String?,
    );
  }

  Future<void> upsertCursor(CollectionSyncCursor cursor) async {
    await _db.db.insert('sync_state', {
      'collection': cursor.collection,
      'last_pushed_seq': cursor.lastPushedSeq,
      'last_pulled_seq': cursor.lastPulledSeq,
      'last_ok_at_ms': cursor.lastOkAtMs,
      'last_error': cursor.lastError,
    }, conflictAlgorithm: ConflictAlgorithm.replace);
  }

  Future<void> recordCollectionError(String collection, String error) async {
    final existing = await readCursor(collection);
    await upsertCursor(
      CollectionSyncCursor(
        collection: collection,
        lastPushedSeq: existing?.lastPushedSeq,
        lastPulledSeq: existing?.lastPulledSeq,
        lastOkAtMs: existing?.lastOkAtMs,
        lastError: error,
      ),
    );
  }

  Future<int?> readLastSuccessAtMs() async {
    final rows = await _db.db.rawQuery(
      'SELECT MAX(last_ok_at_ms) AS max_ok FROM sync_state;',
    );
    if (rows.isEmpty) {
      return null;
    }
    return (rows.first['max_ok'] as num?)?.toInt();
  }

  // ---------------------------------------------------------------------------
  // Append-only `play_events` sync
  // ---------------------------------------------------------------------------

  Future<int> countPendingPlayEvents() async {
    final rows = await _db.db.rawQuery(
      'SELECT COUNT(*) AS cnt FROM play_events WHERE synced_at_ms IS NULL AND ${ListeningSessionDao.musicEventFilter}',
    );
    return (rows.first['cnt'] as num?)?.toInt() ?? 0;
  }

  Future<List<RemotePlayEvent>> listPendingPlayEvents({int limit = 200}) async {
    final rows = await _db.db.query(
      'play_events',
      where: 'synced_at_ms IS NULL AND ${ListeningSessionDao.musicEventFilter}',
      orderBy: 'updated_at_ms ASC, id ASC',
      limit: limit,
    );
    return rows.map(RemotePlayEvent.fromLocalRow).toList(growable: false);
  }

  Future<void> markPlayEventsSynced(
    List<String> eventIds, {
    required int syncedAtMs,
  }) async {
    if (eventIds.isEmpty) {
      return;
    }
    await _db.transaction((txn) async {
      // Chunk into <= 200 placeholders per query to stay well under SQLite variable limits.
      const chunkSize = 200;
      for (var i = 0; i < eventIds.length; i += chunkSize) {
        final end = (i + chunkSize < eventIds.length)
            ? i + chunkSize
            : eventIds.length;
        final slice = eventIds.sublist(i, end);
        final placeholders = List.filled(slice.length, '?').join(', ');
        await txn.rawUpdate(
          'UPDATE play_events SET synced_at_ms = ? WHERE id IN ($placeholders);',
          [syncedAtMs, ...slice],
        );
      }
    });
  }

  /// Idempotently merges remote `play_events` into local SQLite.
  ///
  /// - New rows are inserted via `INSERT OR IGNORE` with `synced_at_ms` set so they
  ///   are not immediately re-pushed.
  /// - Existing rows from another device are updated ONLY if the remote row has a
  ///   strictly newer `updated_at_ms` (e.g., an open episode that closed on the author device).
  /// - Returns the number of newly inserted or updated rows.
  Future<int> upsertRemotePlayEvents(
    List<RemotePlayEvent> events, {
    required int syncedAtMs,
  }) async {
    if (events.isEmpty) {
      return 0;
    }

    var mergedCount = 0;
    final localDeviceId = _db.deviceId;

    await _db.transaction((txn) async {
      for (final event in events) {
        if (event.clientId.isEmpty ||
            event.videoId.isEmpty ||
            event.videoId.contains(':')) {
          continue;
        }
        final existing = await txn.query(
          'play_events',
          columns: ['id', 'device_id', 'updated_at_ms'],
          where: 'id = ?',
          whereArgs: [event.clientId],
          limit: 1,
        );
        if (existing.isEmpty) {
          final insertedRowId = await txn.insert('play_events', {
            'id': event.clientId,
            'video_id': event.videoId,
            'title_snapshot': event.titleSnapshot,
            'artist_snapshot': event.artistSnapshot,
            'started_at_ms': event.startedAtMs,
            'ended_at_ms': event.endedAtMs,
            'active_ms': event.activeMs,
            'track_duration_ms': event.trackDurationMs,
            'source': event.source.name,
            'offline': event.offline ? 1 : 0,
            'outcome': event.outcome.name,
            'device_id': event.deviceId,
            'app_version': event.appVersion,
            'created_at_ms': event.createdAtMs,
            'updated_at_ms': event.updatedAtMs,
            'synced_at_ms': syncedAtMs,
          }, conflictAlgorithm: ConflictAlgorithm.ignore);
          if (insertedRowId > 0) {
            mergedCount++;
          }
        } else {
          final row = existing.first;
          final existingDevice = row['device_id'] as String?;
          final existingUpdated = (row['updated_at_ms'] as num?)?.toInt() ?? 0;
          if (existingDevice != localDeviceId &&
              event.updatedAtMs > existingUpdated) {
            final updated = await txn.update(
              'play_events',
              {
                'title_snapshot': event.titleSnapshot,
                'artist_snapshot': event.artistSnapshot,
                'ended_at_ms': event.endedAtMs,
                'active_ms': event.activeMs,
                'track_duration_ms': event.trackDurationMs,
                'outcome': event.outcome.name,
                'updated_at_ms': event.updatedAtMs,
                'synced_at_ms': syncedAtMs,
              },
              where: 'id = ?',
              whereArgs: [event.clientId],
            );
            if (updated > 0) {
              mergedCount++;
            }
          }
        }
      }
    });

    return mergedCount;
  }

  // ---------------------------------------------------------------------------
  // LWW syncable `settings` (`settings` table)
  // ---------------------------------------------------------------------------

  Future<LocalSettingsSnapshot?> readLocalSyncableSettings() async {
    final rows = await _db.db.query(
      'settings',
      columns: ['key', 'value_json', 'updated_at_ms', 'device_id'],
      where: 'deleted = 0',
    );
    if (rows.isEmpty) {
      return null;
    }

    final values = <String, dynamic>{};
    var maxUpdatedAtMs = 0;
    var latestDeviceId = _db.deviceId;

    for (final row in rows) {
      final key = row['key'];
      final rawJson = row['value_json'];
      if (key is! String || rawJson is! String || !_syncable(key)) {
        continue;
      }
      try {
        values[key] = jsonDecode(rawJson);
      } catch (_) {
        continue;
      }
      final updatedAtMs = (row['updated_at_ms'] as num?)?.toInt() ?? 0;
      if (updatedAtMs >= maxUpdatedAtMs) {
        maxUpdatedAtMs = updatedAtMs;
        final dev = row['device_id'];
        if (dev is String && dev.isNotEmpty) {
          latestDeviceId = dev;
        }
      }
    }

    if (values.isEmpty) {
      return null;
    }

    return LocalSettingsSnapshot(
      values: Map.unmodifiable(values),
      updatedAtMs: maxUpdatedAtMs,
      deviceId: latestDeviceId,
    );
  }

  /// Writes remote LWW settings into SQLite `settings`, preserving [remote.updatedAtMs]
  /// and [remote.deviceId] so subsequent sync runs see equal timestamps (no-op).
  Future<void> applyRemoteSettings(RemoteSettingsRecord remote) async {
    final filtered = <String, dynamic>{};
    for (final entry in remote.settingsJson.entries) {
      if (_syncable(entry.key)) {
        filtered[entry.key] = entry.value;
      }
    }
    if (filtered.isEmpty) {
      return;
    }
    final sourceDevice = remote.deviceId.isNotEmpty
        ? remote.deviceId
        : _db.deviceId;

    await _db.transaction((txn) async {
      for (final entry in filtered.entries) {
        await txn.insert('settings', {
          'key': entry.key,
          'value_json': jsonEncode(entry.value),
          'updated_at_ms': remote.updatedAtMs,
          'deleted': 0,
          'device_id': sourceDevice,
        }, conflictAlgorithm: ConflictAlgorithm.replace);
      }
    });
  }
}
