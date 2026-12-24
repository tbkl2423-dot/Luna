import 'dart:convert';
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:path/path.dart' as p;
import 'package:ytmusic_client/core/playback/equalizer.dart';
import 'package:ytmusic_client/core/storage/app_database.dart';
import 'package:ytmusic_client/core/storage/sqlite_settings_store.dart';
import 'package:ytmusic_client/core/util/util.dart';
import 'package:ytmusic_client/platform/file_settings_store.dart';

void main() {
  group('UUIDv7 & AppDatabase', () {
    test(
      'generateUuidV7Hex32 produces valid monotonic lowercase hex32 ids',
      () {
        final t1 = DateTime.utc(2026, 12, 10, 12, 0, 0, 10);
        final t2 = DateTime.utc(2026, 12, 10, 12, 0, 0, 50);
        final id1 = generateUuidV7Hex32(now: t1);
        final id2 = generateUuidV7Hex32(now: t2);

        final re = RegExp(r'^[0-9a-f]{32}$');
        expect(re.hasMatch(id1), isTrue);
        expect(re.hasMatch(id2), isTrue);
        // Version nibble (index 12) must be '7'.
        expect(id1[12], '7');
        // RFC 9562 variant nibble (index 16) must be 8, 9, a, or b.
        expect(['8', '9', 'a', 'b'], contains(id1[16]));
        expect(id2.compareTo(id1), greaterThan(0));
      },
    );

    test(
      'creates the application tables, indexes, and enforces foreign keys',
      () async {
        final db = await AppDatabase.openInMemory();
        addTearDown(db.close);

        expect(db.version, AppDatabase.schemaVersion);
        expect(RegExp(r'^[0-9a-f]{32}$').hasMatch(db.deviceId), isTrue);

        final tables = await db.db.rawQuery(
          "SELECT name FROM sqlite_master WHERE type = 'table'",
        );
        final tableNames = tables.map((r) => r['name'] as String).toSet();
        expect(
          tableNames,
          containsAll([
            'meta',
            'tracks',
            'play_events',
            'play_segments',
            'downloads',
            'cache_entries',
            'lyrics_cache',
            'play_event_accounts',
            'settings',
            'sync_state',
          ]),
        );

        final fkStatus = await db.db.rawQuery('PRAGMA foreign_keys');
        expect(fkStatus.first.values.first, 1);

        // Foreign key on play_segments.event_id -> play_events(id) must reject orphan rows.
        await expectLater(
          () => db.db.insert('play_segments', {
            'id': generateUuidV7Hex32(),
            'event_id': 'non_existent_event_id',
            'wall_start_ms': 1000,
            'wall_end_ms': 2000,
            'position_start_ms': 0,
            'position_end_ms': 1000,
            'active_ms': 1000,
            'end_reason': 'pause',
          }),
          throwsException,
        );
      },
    );

    test('idempotent file reopen preserves device_id and closes interrupted open events', () async {
      final tempDir = await Directory.systemTemp.createTemp('ytm_db_test_');
      addTearDown(() async {
        if (await tempDir.exists()) {
          await tempDir.delete(recursive: true);
        }
      });
      final dbPath = p.join(tempDir.path, 'ytmusic.db');

      final db1 = await AppDatabase.openFile(dbPath);
      final initialDeviceId = db1.deviceId;
      final openId = generateUuidV7Hex32(now: DateTime.utc(2026, 12, 10, 10));
      await db1.db.insert('play_events', {
        'id': openId,
        'video_id': 'vid_crash_1',
        'title_snapshot': 'Crashed Mid Play',
        'artist_snapshot': 'Artist',
        'started_at_ms': 100000,
        'ended_at_ms': null,
        'active_ms': 12345,
        'track_duration_ms': 180000,
        'source': 'radio',
        'offline': 0,
        'outcome': 'open',
        'device_id': initialDeviceId,
        'app_version': '1.0.0',
        'created_at_ms': 100000,
        'updated_at_ms': 112345,
      });
      await db1.close();

      // Reopen same file -> preserves device_id & closes interrupted 'open' row bumping updated_at_ms.
      final closeTime = DateTime.fromMillisecondsSinceEpoch(
        200000,
        isUtc: true,
      );
      final db2 = await AppDatabase.openFile(dbPath);
      addTearDown(db2.close);

      expect(db2.deviceId, initialDeviceId);
      final closedCount = await db2.closeInterruptedPlayEvents(now: closeTime);
      expect(closedCount, 1);

      final rows = await db2.db.query(
        'play_events',
        where: 'id = ?',
        whereArgs: [openId],
      );
      expect(rows, hasLength(1));
      expect(rows.first['outcome'], 'interrupted');
      expect(rows.first['ended_at_ms'], 112345);
      expect(rows.first['updated_at_ms'], 200000);
      expect(rows.first['active_ms'], 12345);
    });
  });

  group('SqliteSettingsStore & legacy JSON migration', () {
    test(
      'round-trips settings and imports legacy Phase 2 JSON file on first run',
      () async {
        final tempDir = await Directory.systemTemp.createTemp('ytm_settings_');
        addTearDown(() async {
          if (await tempDir.exists()) {
            await tempDir.delete(recursive: true);
          }
        });

        final legacyFile = File(p.join(tempDir.path, 'phase2_settings.json'));
        await legacyFile.writeAsString(
          jsonEncode({
            'equalizer': EqualizerPresets.bassBoost
                .toSettings(enabled: true)
                .toJson(),
            'loudnessNormalizationEnabled': false,
            'watchtimeReportingEnabled': true,
            'cacheBudgetBytes': 1024 * 1024 * 128,
          }),
        );

        final legacyStore = FileSettingsStore(file: legacyFile);
        final db = await AppDatabase.openInMemory();
        addTearDown(db.close);

        final sqliteStore = SqliteSettingsStore(
          database: db,
          legacyFallbackStore: legacyStore,
          now: () => DateTime.utc(2026, 12, 10, 15, 0, 0),
        );

        // First read automatically imports from legacy JSON into SQLite settings table.
        final migrated = await sqliteStore.readAll();
        expect(migrated['loudnessNormalizationEnabled'], isFalse);
        expect(migrated['watchtimeReportingEnabled'], isTrue);
        expect(migrated['cacheBudgetBytes'], 1024 * 1024 * 128);
        expect(
          EqualizerSettings.fromJson(
            Map<String, dynamic>.from(migrated['equalizer'] as Map),
          ).presetName,
          'Bass Boost',
        );

        // Delete legacy JSON file -> SQLite still holds the migrated values.
        await legacyFile.delete();
        final sqliteStoreReloaded = SqliteSettingsStore(database: db);
        final fromSqlite = await sqliteStoreReloaded.readAll();
        expect(fromSqlite['loudnessNormalizationEnabled'], isFalse);
        expect(fromSqlite['cacheBudgetBytes'], 1024 * 1024 * 128);

        // Updating values persists new state cleanly.
        await sqliteStore.writeAll({
          'equalizer': EqualizerPresets.vocal
              .toSettings(enabled: true)
              .toJson(),
          'loudnessNormalizationEnabled': true,
        });
        final updated = await sqliteStore.readAll();
        expect(updated['loudnessNormalizationEnabled'], isTrue);
        expect(
          EqualizerSettings.fromJson(
            Map<String, dynamic>.from(updated['equalizer'] as Map),
          ).presetName,
          'Vocal',
        );
      },
    );
  });
}
