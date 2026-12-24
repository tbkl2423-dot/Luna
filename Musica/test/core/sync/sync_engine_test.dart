import 'dart:async';
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:path/path.dart' as p;
import 'package:sqflite_common_ffi/sqflite_ffi.dart';
import 'package:ytmusic_client/core/innertube/auth.dart';
import 'package:ytmusic_client/core/storage/analytics_dao.dart';
import 'package:ytmusic_client/core/storage/app_database.dart';
import 'package:ytmusic_client/core/storage/listening_session_dao.dart';
import 'package:ytmusic_client/core/storage/sqlite_settings_store.dart';
import 'package:ytmusic_client/core/storage/sync_dao.dart';
import 'package:ytmusic_client/core/sync/sync_engine.dart';
import 'package:ytmusic_client/core/sync/sync_models.dart';
import 'package:ytmusic_client/core/sync/sync_transport.dart';
import 'package:ytmusic_client/core/util/util.dart';
import 'package:ytmusic_client/state/app_state.dart';
import 'package:ytmusic_client/state/models/models.dart';

import '../../helpers/fake_audio_engine.dart';

/// Shared in-memory fake PocketBase server used to test two independent devices offline.
final class FakeSyncTransport implements SyncTransport {
  final Map<String, RemotePlayEvent> playEventsByClientId = {};
  final Map<String, RemoteSettingsRecord> settingsByUserId = {};

  int _serverTick = 0;
  bool failAllWithServerError = false;
  bool failWithAuthError = false;
  Completer<void>? holdHealthCheck;

  String _nextServerIso() {
    _serverTick++;
    final dt = DateTime.utc(2026, 12, 11, 0, 0, _serverTick);
    return dt.toIso8601String().replaceFirst('T', ' ');
  }

  void _checkFailure() {
    if (failAllWithServerError) {
      throw const SyncTransportException(
        'HTTP 500 Internal Server Error',
        statusCode: 500,
        isNetworkError: true,
      );
    }
    if (failWithAuthError) {
      throw const SyncTransportException(
        'HTTP 401 Unauthorized',
        statusCode: 401,
        isAuthError: true,
      );
    }
  }

  @override
  Future<SyncHealthResult> healthCheck(Uri baseUrl) async {
    if (holdHealthCheck != null) {
      await holdHealthCheck!.future;
    }
    _checkFailure();
    return const SyncHealthResult(ok: true, code: 200, message: 'OK');
  }

  @override
  Future<SyncAuthSession> signInWithPassword(
    Uri baseUrl,
    String email,
    String password,
  ) async {
    _checkFailure();
    if (password != 'secret123') {
      throw const SyncTransportException(
        'Invalid credentials',
        statusCode: 400,
        isAuthError: true,
      );
    }
    return SyncAuthSession(
      token: 'pb_tok_${email.hashCode}',
      userId: 'user_001',
      email: email,
    );
  }

  @override
  Future<SyncAuthSession> refreshAuth(Uri baseUrl, String token) async {
    _checkFailure();
    return SyncAuthSession(
      token: '${token}_refreshed',
      userId: 'user_001',
      email: fixtureEmail,
    );
  }

  @override
  Future<List<String>> pushPlayEvents({
    required Uri baseUrl,
    required String token,
    required String userId,
    required List<RemotePlayEvent> events,
  }) async {
    _checkFailure();
    final ack = <String>[];
    for (final ev in events) {
      final existing = playEventsByClientId[ev.clientId];
      if (existing == null || ev.updatedAtMs > existing.updatedAtMs) {
        playEventsByClientId[ev.clientId] = RemotePlayEvent(
          recordId: existing?.recordId ?? 'pb_${ev.clientId.substring(0, 12)}',
          userId: userId,
          clientId: ev.clientId,
          videoId: ev.videoId,
          titleSnapshot: ev.titleSnapshot,
          artistSnapshot: ev.artistSnapshot,
          startedAtMs: ev.startedAtMs,
          endedAtMs: ev.endedAtMs,
          activeMs: ev.activeMs,
          trackDurationMs: ev.trackDurationMs,
          source: ev.source,
          offline: ev.offline,
          outcome: ev.outcome,
          deviceId: ev.deviceId,
          appVersion: ev.appVersion,
          createdAtMs: ev.createdAtMs,
          updatedAtMs: ev.updatedAtMs,
          serverUpdatedIso: _nextServerIso(),
        );
      }
      ack.add(ev.clientId);
    }
    return ack;
  }

  @override
  Future<RemotePlayEventsPage> pullPlayEvents({
    required Uri baseUrl,
    required String token,
    String? updatedAfterIso,
    int page = 1,
    int perPage = 100,
  }) async {
    _checkFailure();
    final all =
        playEventsByClientId.values.where((e) {
          if (updatedAfterIso == null || updatedAfterIso.isEmpty) {
            return true;
          }
          return (e.serverUpdatedIso ?? '').compareTo(updatedAfterIso) >= 0;
        }).toList()..sort((a, b) {
          final cmp = (a.serverUpdatedIso ?? '').compareTo(
            b.serverUpdatedIso ?? '',
          );
          if (cmp != 0) return cmp;
          return a.clientId.compareTo(b.clientId);
        });

    final start = (page - 1) * perPage;
    final end = (start + perPage < all.length) ? start + perPage : all.length;
    final slice = start < all.length
        ? all.sublist(start, end)
        : const <RemotePlayEvent>[];
    final totalPages = all.isEmpty ? 1 : ((all.length - 1) ~/ perPage) + 1;
    return RemotePlayEventsPage(
      page: page,
      perPage: perPage,
      totalItems: all.length,
      totalPages: totalPages,
      items: slice,
    );
  }

  @override
  Future<RemoteSettingsRecord?> getSettingsRecord({
    required Uri baseUrl,
    required String token,
    required String userId,
  }) async {
    _checkFailure();
    return settingsByUserId[userId];
  }

  @override
  Future<RemoteSettingsRecord> upsertSettingsRecord({
    required Uri baseUrl,
    required String token,
    required String userId,
    required RemoteSettingsRecord record,
  }) async {
    _checkFailure();
    final stored = RemoteSettingsRecord(
      recordId: record.recordId ?? 'pb_settings_$userId',
      userId: userId,
      deviceId: record.deviceId,
      updatedAtMs: record.updatedAtMs,
      settingsJson: Map<String, dynamic>.from(record.settingsJson),
      serverUpdatedIso: _nextServerIso(),
    );
    settingsByUserId[userId] = stored;
    return stored;
  }
}

// Synthetic identity using a reserved, non-routable domain.
const fixtureDomain = 'example.invalid';
const fixtureEmail = 'listener@$fixtureDomain';

void main() {
  group('Two-device SyncEngine (append-only play_events + LWW settings)', () {
    test('merges play_events from Device A into Device B without local tracks cache and stays idempotent', () async {
      final server = FakeSyncTransport();
      var clockA = DateTime.utc(2026, 12, 11, 10, 0, 0);
      var clockB = DateTime.utc(2026, 12, 11, 10, 1, 0);

      final dbA = await AppDatabase.openInMemory(
        deviceId: '019000000000700080000000000000aa',
        now: () => clockA,
      );
      final dbB = await AppDatabase.openInMemory(
        deviceId: '019000000000700080000000000000bb',
        now: () => clockB,
      );
      addTearDown(dbA.close);
      addTearDown(dbB.close);

      final credsA = InMemoryCredentialStore();
      final credsB = InMemoryCredentialStore();
      var deviceBMergedCallbacks = 0;

      final engineA = SyncEngine(
        syncDao: SyncDao(dbA),
        transport: server,
        credentialStore: credsA,
        deviceId: dbA.deviceId,
        now: () => clockA,
      );
      final engineB = SyncEngine(
        syncDao: SyncDao(dbB),
        transport: server,
        credentialStore: credsB,
        deviceId: dbB.deviceId,
        now: () => clockB,
        onRemotePlayEventsMerged: (count) async {
          deviceBMergedCallbacks += count;
        },
      );
      addTearDown(engineA.dispose);
      addTearDown(engineB.dispose);

      final serverUri = Uri.parse('http://127.0.0.1:8090');
      await engineA.signIn(
        baseUrl: serverUri,
        email: fixtureEmail,
        password: 'secret123',
      );
      await engineB.signIn(
        baseUrl: serverUri,
        email: fixtureEmail,
        password: 'secret123',
      );

      // Device A records two completed listening sessions.
      final sessionDaoA = ListeningSessionDao(dbA);
      final ev1Id = generateUuidV7Hex32(now: clockA);
      final ev2Id = generateUuidV7Hex32(
        now: clockA.add(const Duration(seconds: 5)),
      );
      await sessionDaoA.insertCompletedSession(
        ListeningSessionRecord(
          id: ev1Id,
          videoId: 'vid_sync_1',
          title: 'Cross Device Track 1',
          artistLabel: 'Artist Alpha',
          startedAtMs: clockA.millisecondsSinceEpoch,
          endedAtMs: clockA.millisecondsSinceEpoch + 120000,
          activeMs: 120000,
          trackDurationMs: 180000,
          source: AnalyticsSource.radio,
          offline: false,
          outcome: PlayEventOutcome.completed,
          deviceId: dbA.deviceId,
          appVersion: '1.0.0',
          createdAtMs: clockA.millisecondsSinceEpoch,
          updatedAtMs: clockA.millisecondsSinceEpoch + 120000,
        ),
      );
      await sessionDaoA.insertCompletedSession(
        ListeningSessionRecord(
          id: ev2Id,
          videoId: 'vid_sync_2',
          title: 'Cross Device Track 2',
          artistLabel: 'Artist Beta',
          startedAtMs: clockA.millisecondsSinceEpoch + 130000,
          endedAtMs: clockA.millisecondsSinceEpoch + 190000,
          activeMs: 60000,
          trackDurationMs: 200000,
          source: AnalyticsSource.download,
          offline: true,
          outcome: PlayEventOutcome.skipped,
          deviceId: dbA.deviceId,
          appVersion: '1.0.0',
          createdAtMs: clockA.millisecondsSinceEpoch + 130000,
          updatedAtMs: clockA.millisecondsSinceEpoch + 190000,
        ),
      );

      expect(await engineA.countPendingPlayEvents(), 2);

      // Sync Device A -> pushes both sessions.
      final resA1 = await engineA.syncNow();
      expect(resA1.ok, isTrue);
      expect(resA1.pushedPlayEvents, 2);
      expect(resA1.pulledPlayEvents, 0);
      expect(await engineA.countPendingPlayEvents(), 0);

      // Sync Device B -> pulls both sessions into Device B's analytics (with empty `tracks` table).
      final resB1 = await engineB.syncNow();
      expect(resB1.ok, isTrue);
      expect(resB1.pushedPlayEvents, 0);
      expect(resB1.pulledPlayEvents, 2);
      expect(deviceBMergedCallbacks, 2);
      expect(await engineB.countPendingPlayEvents(), 0);

      final summaryB = await AnalyticsDao(
        dbB,
        now: () => clockB,
      ).loadSummary(timeframe: AnalyticsTimeframe.allTime);
      expect(summaryB.plays, 2);
      expect(summaryB.activeListening.inMilliseconds, 180000);
      expect(summaryB.completedCount, 1);
      expect(summaryB.skips, 1);
      expect(summaryB.offlinePlays, 1);
      expect(summaryB.topTracks.first.title, 'Cross Device Track 1');

      // Re-sync both devices -> zero duplicates and zero pending writes.
      final resA2 = await engineA.syncNow();
      final resB2 = await engineB.syncNow();
      expect(resA2.ok, isTrue);
      expect(resA2.pushedPlayEvents, 0);
      expect(resA2.pulledPlayEvents, 0);
      expect(resB2.ok, isTrue);
      expect(resB2.pushedPlayEvents, 0);
      expect(resB2.pulledPlayEvents, 0);

      final summaryBAfter = await AnalyticsDao(
        dbB,
        now: () => clockB,
      ).loadSummary(timeframe: AnalyticsTimeframe.allTime);
      expect(summaryBAfter.plays, 2);
      expect(summaryBAfter.activeListening.inMilliseconds, 180000);

      // Security check: token lives ONLY in CredentialStore, never in SQLite or logs.
      final tokenA = await credsA.readPocketBaseToken();
      expect(tokenA, isNotNull);
      final metaRowsA = await dbA.db.query('meta');
      for (final row in metaRowsA) {
        expect(row['value'].toString(), isNot(contains(tokenA!)));
      }
      for (final line in engineA.recentLogs) {
        expect(line, isNot(contains(tokenA!)));
        expect(line, isNot(contains('secret123')));
      }
    });

    test(
      'resolves LWW settings bidirectionally between Device A and Device B',
      () async {
        final server = FakeSyncTransport();
        var clockA = DateTime.utc(2026, 12, 11, 11, 0, 0);
        var clockB = DateTime.utc(2026, 12, 11, 11, 0, 10);

        final dbA = await AppDatabase.openInMemory(
          deviceId: '019000000000700080000000000001aa',
          now: () => clockA,
        );
        final dbB = await AppDatabase.openInMemory(
          deviceId: '019000000000700080000000000001bb',
          now: () => clockB,
        );
        addTearDown(dbA.close);
        addTearDown(dbB.close);

        final storeA = SqliteSettingsStore(database: dbA, now: () => clockA);
        final storeB = SqliteSettingsStore(database: dbB, now: () => clockB);

        var appliedOnA = 0;
        var appliedOnB = 0;

        final engineA = SyncEngine(
          syncDao: SyncDao(dbA),
          transport: server,
          credentialStore: InMemoryCredentialStore(),
          deviceId: dbA.deviceId,
          now: () => clockA,
          onRemoteSettingsApplied: () async => appliedOnA++,
        );
        final engineB = SyncEngine(
          syncDao: SyncDao(dbB),
          transport: server,
          credentialStore: InMemoryCredentialStore(),
          deviceId: dbB.deviceId,
          now: () => clockB,
          onRemoteSettingsApplied: () async => appliedOnB++,
        );
        addTearDown(engineA.dispose);
        addTearDown(engineB.dispose);

        final serverUri = Uri.parse('http://127.0.0.1:8090');
        await engineA.signIn(
          baseUrl: serverUri,
          email: fixtureEmail,
          password: 'secret123',
        );
        await engineB.signIn(
          baseUrl: serverUri,
          email: fixtureEmail,
          password: 'secret123',
        );

        // 1. Device A writes Bass Boost EQ at T0 -> sync A -> sync B.
        final bassBoost = EqualizerSettings(
          enabled: true,
          bandGainsDb: EqualizerPresets.byName('Bass Boost')!.bandGainsDb,
          presetName: 'Bass Boost',
        );
        await storeA.writeAll({
          'equalizer': bassBoost.toJson(),
          'loudnessNormalizationEnabled': true,
          'watchtimeReportingEnabled': false,
          'cacheBudgetBytes': 512 * 1024 * 1024,
        });

        final pushA = await engineA.syncNow();
        expect(pushA.ok, isTrue);
        expect(pushA.settingsAction, SettingsSyncAction.pushed);

        final pullB = await engineB.syncNow();
        expect(pullB.ok, isTrue);
        expect(pullB.settingsAction, SettingsSyncAction.pulled);
        expect(appliedOnB, 1);

        final restoredB = await storeB.readAll();
        final eqB = EqualizerSettings.fromJson(
          Map<String, dynamic>.from(restoredB['equalizer'] as Map),
        );
        expect(eqB.enabled, isTrue);
        expect(eqB.presetName, 'Bass Boost');
        expect(restoredB['loudnessNormalizationEnabled'], isTrue);

        // Repeat sync on B with identical timestamps -> no-op.
        final noopB = await engineB.syncNow();
        expect(noopB.ok, isTrue);
        expect(noopB.settingsAction, SettingsSyncAction.unchanged);

        // 2. Device B disables loudness at a strictly newer timestamp (T0 + 60s) -> sync B -> sync A.
        clockB = clockA.add(const Duration(seconds: 60));
        await storeB.writeAll({
          'equalizer': bassBoost.toJson(),
          'loudnessNormalizationEnabled': false,
          'watchtimeReportingEnabled': false,
          'cacheBudgetBytes': 512 * 1024 * 1024,
        });

        final pushB = await engineB.syncNow();
        expect(pushB.ok, isTrue);
        expect(pushB.settingsAction, SettingsSyncAction.pushed);

        final pullA = await engineA.syncNow();
        expect(pullA.ok, isTrue);
        expect(pullA.settingsAction, SettingsSyncAction.pulled);
        expect(appliedOnA, 1);

        final restoredA = await storeA.readAll();
        expect(restoredA['loudnessNormalizationEnabled'], isFalse);
      },
    );

    test('survives HTTP 500 offline failures without losing dirty play_events and recovers on retry', () async {
      final server = FakeSyncTransport();
      final clock = DateTime.utc(2026, 12, 11, 12, 0, 0);
      final db = await AppDatabase.openInMemory(now: () => clock);
      addTearDown(db.close);

      final syncDao = SyncDao(db);
      final engine = SyncEngine(
        syncDao: syncDao,
        transport: server,
        credentialStore: InMemoryCredentialStore(),
        deviceId: db.deviceId,
        now: () => clock,
      );
      addTearDown(engine.dispose);

      await engine.signIn(
        baseUrl: Uri.parse('http://127.0.0.1:8090'),
        email: fixtureEmail,
        password: 'secret123',
      );

      await ListeningSessionDao(db).insertCompletedSession(
        ListeningSessionRecord(
          id: generateUuidV7Hex32(now: clock),
          videoId: 'vid_retry_1',
          title: 'Retry Track',
          artistLabel: 'Artist Retry',
          startedAtMs: clock.millisecondsSinceEpoch,
          endedAtMs: clock.millisecondsSinceEpoch + 45000,
          activeMs: 45000,
          trackDurationMs: 180000,
          source: AnalyticsSource.home,
          offline: false,
          outcome: PlayEventOutcome.completed,
          deviceId: db.deviceId,
          appVersion: '1.0.0',
          createdAtMs: clock.millisecondsSinceEpoch,
          updatedAtMs: clock.millisecondsSinceEpoch + 45000,
        ),
      );

      // Simulate server outage -> does not throw, dirty row stays pending.
      server.failAllWithServerError = true;
      final failed = await engine.syncNow();
      expect(failed.ok, isFalse);
      expect(failed.errorMessage, contains('500'));
      expect(await engine.countPendingPlayEvents(), 1);
      final cursorErr = await syncDao.readCursor(SyncDao.collectionPlayEvents);
      expect(cursorErr?.lastError, contains('500'));

      // Server recovers -> retry succeeds cleanly and clears pending count.
      server.failAllWithServerError = false;
      final recovered = await engine.syncNow();
      expect(recovered.ok, isTrue);
      expect(recovered.pushedPlayEvents, 1);
      expect(await engine.countPendingPlayEvents(), 0);
    });

    test('single-flight guard skips overlapping syncNow calls', () async {
      final server = FakeSyncTransport();
      final gate = Completer<void>();
      server.holdHealthCheck = gate;

      final db = await AppDatabase.openInMemory();
      addTearDown(db.close);
      final engine = SyncEngine(
        syncDao: SyncDao(db),
        transport: server,
        credentialStore: InMemoryCredentialStore(),
        deviceId: db.deviceId,
      );
      addTearDown(engine.dispose);

      server.holdHealthCheck = null;
      await engine.signIn(
        baseUrl: Uri.parse('http://127.0.0.1:8090'),
        email: fixtureEmail,
        password: 'secret123',
      );

      server.holdHealthCheck = gate;
      final firstFuture = engine.syncNow();
      await Future<void>.delayed(const Duration(milliseconds: 10));
      expect(engine.isSyncing, isTrue);

      final secondResult = await engine.syncNow();
      expect(secondResult.ok, isFalse);
      expect(secondResult.skipped, isTrue);

      gate.complete();
      final firstResult = await firstFuture;
      expect(firstResult.ok, isTrue);
      expect(engine.isSyncing, isFalse);
    });

    test('AppState wiring updates SettingsState + AudioEngine DSP and AnalyticsState on remote sync', () async {
      final server = FakeSyncTransport();
      var clockA = DateTime.utc(2026, 12, 11, 13, 0, 0);
      var clockB = DateTime.utc(2026, 12, 11, 13, 0, 5);

      final engineAudioA = FakeAudioEngine();
      final engineAudioB = FakeAudioEngine();

      final appA = AppState(
        uiMode: UiMode.debug,
        audioEngine: engineAudioA,
        syncTransport: server,
        now: () => clockA,
      );
      final appB = AppState(
        uiMode: UiMode.debug,
        audioEngine: engineAudioB,
        syncTransport: server,
        now: () => clockB,
      );
      await appA.init();
      await appB.init();
      addTearDown(appA.dispose);
      addTearDown(appB.dispose);

      await appA.sync.setServerUrl('http://127.0.0.1:8090');
      await appA.sync.signIn(fixtureEmail, 'secret123');
      await appB.sync.setServerUrl('http://127.0.0.1:8090');
      await appB.sync.signIn(fixtureEmail, 'secret123');

      // Change EQ preset on App A with a newer timestamp than App B.
      clockA = clockB.add(const Duration(seconds: 30));
      final vocalEq = EqualizerSettings(
        enabled: true,
        bandGainsDb: EqualizerPresets.byName('Vocal')!.bandGainsDb,
        presetName: 'Vocal',
      );
      await appA.settings.setEqualizer(vocalEq);
      final syncResA = await appA.sync.syncNow();
      expect(syncResA.ok, isTrue);

      final syncResB = await appB.sync.syncNow();
      expect(syncResB.ok, isTrue);
      expect(appB.settings.equalizer.presetName, 'Vocal');
      expect(appB.settings.equalizer.enabled, isTrue);
      expect(engineAudioB.activeAudioFilter, contains('equalizer='));
    });

    test('lossless v2 -> v3 migration adds play_events.synced_at_ms preserving all rows as pending', () async {
      final tempDir = await Directory.systemTemp.createTemp('ytm_v2_v3_');
      addTearDown(() async {
        if (await tempDir.exists()) {
          await tempDir.delete(recursive: true);
        }
      });
      final dbPath = p.join(tempDir.path, 'phase4_v2.db');
      AppDatabase.ensureFfiInitialized();

      const devId = '019000000000700080000000000000v2';
      final rawV2 = await databaseFactoryFfi.openDatabase(
        dbPath,
        options: OpenDatabaseOptions(
          version: 2,
          singleInstance: false,
          onCreate: (db, version) async {
            await db.execute(
              'CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);',
            );
            await db.execute('''
                CREATE TABLE play_events (
                  id TEXT PRIMARY KEY,
                  video_id TEXT NOT NULL,
                  title_snapshot TEXT NOT NULL,
                  artist_snapshot TEXT,
                  started_at_ms INTEGER NOT NULL,
                  ended_at_ms INTEGER,
                  active_ms INTEGER NOT NULL DEFAULT 0,
                  track_duration_ms INTEGER NOT NULL DEFAULT 0,
                  source TEXT NOT NULL,
                  offline INTEGER NOT NULL DEFAULT 0,
                  outcome TEXT,
                  device_id TEXT NOT NULL,
                  app_version TEXT NOT NULL,
                  created_at_ms INTEGER NOT NULL,
                  updated_at_ms INTEGER NOT NULL
                );
              ''');
            await db.execute(
              'CREATE TABLE sync_state (collection TEXT PRIMARY KEY, last_pushed_seq TEXT, last_pulled_seq TEXT, last_ok_at_ms INTEGER, last_error TEXT);',
            );
            await db.insert('meta', {'key': 'device_id', 'value': devId});
            await db.insert('play_events', {
              'id': generateUuidV7Hex32(),
              'video_id': 'v_legacy_v2',
              'title_snapshot': 'Legacy V2 Play',
              'artist_snapshot': 'Old Artist',
              'started_at_ms': 1000,
              'ended_at_ms': 61000,
              'active_ms': 60000,
              'track_duration_ms': 180000,
              'source': 'radio',
              'offline': 0,
              'outcome': 'completed',
              'device_id': devId,
              'app_version': '1.0.0',
              'created_at_ms': 1000,
              'updated_at_ms': 61000,
            });
          },
        ),
      );
      await rawV2.close();

      final upgraded = await AppDatabase.openFile(dbPath);
      addTearDown(upgraded.close);

      expect(upgraded.version, AppDatabase.schemaVersion);
      expect(upgraded.deviceId, devId);

      final syncDao = SyncDao(upgraded);
      expect(await syncDao.countPendingPlayEvents(), 1);
      final pending = await syncDao.listPendingPlayEvents();
      expect(pending.single.videoId, 'v_legacy_v2');
      expect(pending.single.activeMs, 60000);
    });
  });
}
