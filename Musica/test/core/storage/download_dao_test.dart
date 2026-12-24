import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:path/path.dart' as p;
import 'package:sqflite_common_ffi/sqflite_ffi.dart';
import 'package:ytmusic_client/core/downloads/download_models.dart';
import 'package:ytmusic_client/core/storage/app_database.dart';
import 'package:ytmusic_client/core/storage/download_dao.dart';
import 'package:ytmusic_client/core/util/util.dart';

void main() {
  group('DownloadDao & v1 -> v2 schema migration', () {
    test(
      'supports CRUD, progress updates, disk usage total, and clear/delete',
      () async {
        final db = await AppDatabase.openInMemory(
          deviceId: '01900000000070008000000000000010',
        );
        addTearDown(db.close);
        final dao = DownloadDao(db);

        await dao.upsert(
          DownloadItem(
            videoId: 'v_dl_1',
            deviceId: db.deviceId,
            title: 'Track One',
            artistLabel: 'Artist A',
            durationMs: 200000,
            status: DownloadStatus.queued,
            totalBytes: 4096,
            downloadedBytes: 0,
            createdAtMs: 1000,
            updatedAtMs: 1000,
          ),
        );
        await dao.updateProgress(
          'v_dl_1',
          downloadedBytes: 2048,
          totalBytes: 4096,
        );
        var row = await dao.findByVideoId('v_dl_1');
        expect(row!.downloadedBytes, 2048);
        expect(row.progress, closeTo(0.5, 1e-6));

        await dao.updateStatus(
          'v_dl_1',
          status: DownloadStatus.completed,
          filePath: 'fixtures/audio/v_dl_1.webm',
          downloadedBytes: 4096,
          totalBytes: 4096,
          sha256: 'deadbeef',
          loudnessDb: -2.5,
          completedAtMs: 2000,
        );
        await dao.upsert(
          DownloadItem(
            videoId: 'v_dl_2',
            deviceId: db.deviceId,
            title: 'Track Two',
            status: DownloadStatus.completed,
            filePath: 'fixtures/audio/v_dl_2.m4a',
            totalBytes: 1024,
            downloadedBytes: 1024,
            createdAtMs: 1500,
            updatedAtMs: 2500,
          ),
        );

        expect(await dao.totalCompletedBytes(), 5120);
        expect(await dao.listAll(), hasLength(2));
        expect(await dao.findCompletedByVideoId('v_dl_1'), isNotNull);

        await dao.deleteByVideoId('v_dl_1');
        expect(await dao.findByVideoId('v_dl_1'), isNull);
        expect(await dao.totalCompletedBytes(), 1024);

        await dao.deleteAll();
        expect(await dao.listAll(), isEmpty);
        expect(await dao.totalCompletedBytes(), 0);
      },
    );

    test('reconcileOnStartup marks missing completed files failed and active rows paused', () async {
      final tempDir = await Directory.systemTemp.createTemp('ytm_dldao_');
      addTearDown(() async {
        if (await tempDir.exists()) {
          await tempDir.delete(recursive: true);
        }
      });

      final existingFile = File(p.join(tempDir.path, 'v_ok.webm'));
      await existingFile.writeAsBytes([1, 2, 3, 4]);
      final missingPath = p.join(tempDir.path, 'v_gone.webm');

      final db = await AppDatabase.openInMemory();
      addTearDown(db.close);
      final dao = DownloadDao(db);

      await dao.upsert(
        DownloadItem(
          videoId: 'v_ok',
          deviceId: db.deviceId,
          title: 'Existing',
          status: DownloadStatus.completed,
          filePath: existingFile.path,
          totalBytes: 4,
          downloadedBytes: 4,
          createdAtMs: 1000,
          updatedAtMs: 1000,
        ),
      );
      await dao.upsert(
        DownloadItem(
          videoId: 'v_gone',
          deviceId: db.deviceId,
          title: 'Deleted Externally',
          status: DownloadStatus.completed,
          filePath: missingPath,
          totalBytes: 100,
          downloadedBytes: 100,
          createdAtMs: 1000,
          updatedAtMs: 1000,
        ),
      );
      await dao.upsert(
        DownloadItem(
          videoId: 'v_crashed',
          deviceId: db.deviceId,
          title: 'In Flight',
          status: DownloadStatus.downloading,
          downloadedBytes: 50,
          createdAtMs: 1000,
          updatedAtMs: 1000,
        ),
      );

      final res = await dao.reconcileOnStartup();
      expect(res.missingFilesReconciled, 1);
      expect(res.interruptedPaused, 1);

      expect(
        (await dao.findByVideoId('v_ok'))!.status,
        DownloadStatus.completed,
      );
      final gone = await dao.findByVideoId('v_gone');
      expect(gone!.status, DownloadStatus.failed);
      expect(gone.filePath, isNull);
      expect(gone.errorMessage, contains('missing'));

      final crashed = await dao.findByVideoId('v_crashed');
      expect(crashed!.status, DownloadStatus.paused);
    });

    test('migrates Phase 3 v1 database cleanly to v2 preserving play_events, tracks, and old ready downloads', () async {
      final tempDir = await Directory.systemTemp.createTemp('ytm_v1_mig_');
      addTearDown(() async {
        if (await tempDir.exists()) {
          await tempDir.delete(recursive: true);
        }
      });
      final dbPath = p.join(tempDir.path, 'legacy_phase3.db');
      const devId = '01900000000070008000123456789abc';

      AppDatabase.ensureFfiInitialized();
      final rawV1 = await databaseFactoryFfi.openDatabase(
        dbPath,
        options: OpenDatabaseOptions(
          version: 1,
          singleInstance: false,
          onCreate: (db, _) async {
            await db.execute(
              'CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);',
            );
            await db.execute('''
              CREATE TABLE tracks (
                video_id TEXT PRIMARY KEY, title TEXT NOT NULL, artists_json TEXT NOT NULL,
                album_json TEXT, duration_ms INTEGER NOT NULL, thumbnails_json TEXT,
                explicit INTEGER NOT NULL DEFAULT 0, video_type TEXT, loudness_db REAL,
                loudness_per_format INTEGER NOT NULL DEFAULT 0, first_seen_ms INTEGER NOT NULL,
                updated_at_ms INTEGER NOT NULL, deleted INTEGER NOT NULL DEFAULT 0, device_id TEXT NOT NULL
              );
            ''');
            await db.execute('''
              CREATE TABLE play_events (
                id TEXT PRIMARY KEY, video_id TEXT NOT NULL, title_snapshot TEXT NOT NULL,
                artist_snapshot TEXT, started_at_ms INTEGER NOT NULL, ended_at_ms INTEGER,
                active_ms INTEGER NOT NULL DEFAULT 0, track_duration_ms INTEGER NOT NULL DEFAULT 0,
                source TEXT NOT NULL, offline INTEGER NOT NULL DEFAULT 0, outcome TEXT,
                device_id TEXT NOT NULL, app_version TEXT NOT NULL, created_at_ms INTEGER NOT NULL,
                updated_at_ms INTEGER NOT NULL
              );
            ''');
            await db.execute('''
              CREATE TABLE play_segments (
                id TEXT PRIMARY KEY, event_id TEXT NOT NULL REFERENCES play_events(id),
                wall_start_ms INTEGER NOT NULL, wall_end_ms INTEGER NOT NULL,
                position_start_ms INTEGER NOT NULL, position_end_ms INTEGER NOT NULL,
                active_ms INTEGER NOT NULL, end_reason TEXT NOT NULL
              );
            ''');
            await db.execute('''
              CREATE TABLE downloads (
                video_id TEXT NOT NULL, device_id TEXT NOT NULL,
                state TEXT NOT NULL CHECK (state IN ('queued','downloading','ready','failed','deleted')),
                file_path TEXT, itag INTEGER, mime TEXT, codec TEXT, bitrate INTEGER,
                sample_rate INTEGER, channels INTEGER, size_bytes INTEGER, sha256 TEXT,
                requested_at_ms INTEGER, completed_at_ms INTEGER, last_error TEXT,
                updated_at_ms INTEGER NOT NULL, deleted INTEGER NOT NULL DEFAULT 0,
                PRIMARY KEY (video_id, device_id)
              );
            ''');
            await db.execute(
              'CREATE INDEX idx_downloads_state ON downloads(device_id, state);',
            );
            await db.execute(
              'CREATE TABLE cache_entries (video_id TEXT PRIMARY KEY, file_path TEXT NOT NULL, itag INTEGER NOT NULL, size_bytes INTEGER NOT NULL, last_access_ms INTEGER NOT NULL, pinned INTEGER NOT NULL DEFAULT 0);',
            );
            await db.execute(
              'CREATE TABLE lyrics_cache (video_id TEXT PRIMARY KEY, provider TEXT NOT NULL, synced INTEGER NOT NULL, lrc TEXT, plain TEXT, fetched_at_ms INTEGER NOT NULL);',
            );
            await db.execute(
              'CREATE TABLE settings (key TEXT PRIMARY KEY, value_json TEXT NOT NULL, updated_at_ms INTEGER NOT NULL, deleted INTEGER NOT NULL DEFAULT 0, device_id TEXT NOT NULL);',
            );
            await db.execute(
              'CREATE TABLE sync_state (collection TEXT PRIMARY KEY, last_pushed_seq TEXT, last_pulled_seq TEXT, last_ok_at_ms INTEGER, last_error TEXT);',
            );

            await db.insert('meta', {'key': 'device_id', 'value': devId});
            await db.insert('play_events', {
              'id': generateUuidV7Hex32(),
              'video_id': 'v_p3',
              'title_snapshot': 'Phase 3 History Song',
              'artist_snapshot': 'Artist P3',
              'started_at_ms': 1000,
              'ended_at_ms': 46000,
              'active_ms': 45000,
              'track_duration_ms': 180000,
              'source': 'home',
              'offline': 0,
              'outcome': 'completed',
              'device_id': devId,
              'app_version': '1.0.0',
              'created_at_ms': 1000,
              'updated_at_ms': 46000,
            });
            await db.insert('downloads', {
              'video_id': 'v_old_ready',
              'device_id': devId,
              'state': 'ready',
              'file_path': p.join(tempDir.path, 'v_old_ready.webm'),
              'itag': 251,
              'mime': 'audio/webm',
              'size_bytes': 2048,
              'updated_at_ms': 5000,
              'deleted': 0,
            });
          },
        ),
      );
      await rawV1.close();

      // Reopen via current AppDatabase -> runs lossless v1 -> v2 -> v3 upgrade.
      final upgraded = await AppDatabase.openFile(dbPath);
      addTearDown(upgraded.close);

      expect(upgraded.version, AppDatabase.schemaVersion);
      expect(upgraded.deviceId, devId);

      final playRows = await upgraded.db.query('play_events');
      expect(playRows, hasLength(1));
      expect(playRows.first['active_ms'], 45000);

      final dao = DownloadDao(upgraded);
      final migratedReady = await dao.findCompletedByVideoId('v_old_ready');
      expect(migratedReady, isNotNull);
      expect(migratedReady!.status, DownloadStatus.completed);
      expect(migratedReady.downloadedBytes, 2048);

      // New v2 statuses (paused / canceled) must be accepted by migrated CHECK constraint.
      await dao.upsert(
        DownloadItem(
          videoId: 'v_paused_new',
          deviceId: devId,
          title: 'Paused Track',
          status: DownloadStatus.paused,
          downloadedBytes: 512,
          totalBytes: 1024,
          createdAtMs: 6000,
          updatedAtMs: 6000,
        ),
      );
      expect(
        (await dao.findByVideoId('v_paused_new'))!.status,
        DownloadStatus.paused,
      );
    });
  });
}
