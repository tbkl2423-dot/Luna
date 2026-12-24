/// Cross-platform SQLite database lifecycle and versioned migrations (`SCHEMA.sql`).
///
/// Ownership: `lib/core/storage/`. Uses `sqflite_common_ffi` + `sqlite3_flutter_libs`
/// for identical SQLite semantics across Windows, Android, and offline tests
/// (`databaseFactoryFfiNoIsolate` for `:memory:`). Never imports Flutter UI libraries.
library;

import 'dart:io';

import 'package:path/path.dart' as p;
import 'package:sqflite_common_ffi/sqflite_ffi.dart';
import 'package:ytmusic_client/core/util/util.dart';

final class AppDatabase {
  AppDatabase._({
    required this._db,
    required this.path,
    required this.isInMemory,
    required this.version,
    required this.deviceId,
    required this._now,
  });

  static const int schemaVersion = 4;
  static const String metaKeyDeviceId = 'device_id';

  static bool _ffiInitialized = false;

  final Database _db;
  final String path;
  final bool isInMemory;
  final int version;
  final String deviceId;
  final DateTime Function() _now;
  bool _closed = false;

  Database get db {
    if (_closed) {
      throw StateError('AppDatabase ($path) has been closed.');
    }
    return _db;
  }

  bool get isOpen => !_closed && _db.isOpen;

  static void ensureFfiInitialized() {
    if (!_ffiInitialized) {
      sqfliteFfiInit();
      _ffiInitialized = true;
    }
  }

  /// Opens a persistent file-backed SQLite database at [filePath] with WAL mode,
  /// foreign keys enforced, `busy_timeout = 5000`, and `PRAGMA user_version` migrations.
  static Future<AppDatabase> openFile(
    String filePath, {
    String? deviceId,
    DateTime Function()? now,
  }) async {
    ensureFfiInitialized();
    final absPath = p.normalize(filePath);
    final parent = Directory(p.dirname(absPath));
    if (!await parent.exists()) {
      await parent.create(recursive: true);
    }
    return _openWithFactory(
      factory: databaseFactoryFfi,
      path: absPath,
      isInMemory: false,
      deviceId: deviceId,
      now: now ?? DateTime.now,
    );
  }

  /// Opens an isolated in-memory SQLite database via `databaseFactoryFfiNoIsolate`
  /// (`singleInstance: false`) for deterministic offline tests.
  static Future<AppDatabase> openInMemory({
    String? deviceId,
    DateTime Function()? now,
  }) async {
    ensureFfiInitialized();
    return _openWithFactory(
      factory: databaseFactoryFfiNoIsolate,
      path: inMemoryDatabasePath,
      isInMemory: true,
      deviceId: deviceId,
      now: now ?? DateTime.now,
    );
  }

  static Future<AppDatabase> _openWithFactory({
    required DatabaseFactory factory,
    required String path,
    required bool isInMemory,
    required String? deviceId,
    required DateTime Function() now,
  }) async {
    final db = await factory.openDatabase(
      path,
      options: OpenDatabaseOptions(
        version: schemaVersion,
        singleInstance: false,
        onConfigure: (db) async {
          await db.execute('PRAGMA foreign_keys = ON;');
          await db.rawQuery('PRAGMA busy_timeout = 5000;');
          if (!isInMemory) {
            await db.rawQuery('PRAGMA journal_mode = WAL;');
          }
        },
        onCreate: (db, version) async {
          await _applySchemaV1(db);
        },
        onUpgrade: (db, oldVersion, newVersion) async {
          if (oldVersion < 1) {
            await _applySchemaV1(db);
          } else {
            if (oldVersion < 2) {
              await _upgradeDownloadsV1ToV2(db);
            }
            if (oldVersion < 3) {
              await _upgradeSyncV2ToV3(db);
            }
            if (oldVersion < 4) {
              await _upgradePhase6V3ToV4(db);
            }
          }
        },
      ),
    );

    // Additive local attribution for existing v4 databases. Keep the synced
    // play_events format unchanged. Legacy rows remain in the all-account view.
    await db.execute('''
      CREATE TABLE IF NOT EXISTS play_event_accounts (
        event_id TEXT PRIMARY KEY REFERENCES play_events(id) ON DELETE CASCADE,
        account_id TEXT NOT NULL,
        provider TEXT NOT NULL
      )
    ''');
    await db.execute(
      'CREATE INDEX IF NOT EXISTS play_event_account_lookup '
      'ON play_event_accounts(account_id, provider, event_id)',
    );
    await db.execute('''
      CREATE TABLE IF NOT EXISTS pending_scrobbles (
        id               TEXT PRIMARY KEY,
        profile_id       TEXT NOT NULL,
        provider         TEXT NOT NULL,
        artist           TEXT NOT NULL,
        track_title      TEXT NOT NULL,
        album            TEXT,
        duration_sec     INTEGER NOT NULL,
        started_at_sec   INTEGER NOT NULL,
        video_id         TEXT,
        attempts         INTEGER NOT NULL DEFAULT 0,
        next_retry_at_ms INTEGER NOT NULL DEFAULT 0,
        last_error       TEXT,
        created_at_ms    INTEGER NOT NULL
      )
    ''');
    await db.execute(
      'CREATE INDEX IF NOT EXISTS idx_pending_scrobbles_profile '
      'ON pending_scrobbles(profile_id, started_at_sec, created_at_ms)',
    );
    final effectiveDeviceId = await _ensureDeviceId(
      db,
      preferredDeviceId: deviceId,
      now: now,
    );
    final actualVersion = await db.getVersion();

    return AppDatabase._(
      db: db,
      path: path,
      isInMemory: isInMemory,
      version: actualVersion,
      deviceId: effectiveDeviceId,
      now: now,
    );
  }

  static Future<String> _ensureDeviceId(
    Database db, {
    required String? preferredDeviceId,
    required DateTime Function() now,
  }) async {
    final rows = await db.query(
      'meta',
      columns: ['value'],
      where: 'key = ?',
      whereArgs: [metaKeyDeviceId],
      limit: 1,
    );
    if (rows.isNotEmpty) {
      final existing = rows.first['value'];
      if (existing is String && existing.isNotEmpty) {
        return existing;
      }
    }

    final created = (preferredDeviceId != null && preferredDeviceId.isNotEmpty)
        ? preferredDeviceId
        : generateUuidV7Hex32(now: now());
    await db.insert('meta', {
      'key': metaKeyDeviceId,
      'value': created,
    }, conflictAlgorithm: ConflictAlgorithm.replace);
    return created;
  }

  Future<T> transaction<T>(Future<T> Function(Transaction txn) action) {
    return db.transaction(action);
  }

  /// Closes any lingering `outcome = 'open'` `play_events` rows left behind after an
  /// ungraceful process termination, marking them `'interrupted'` and bumping `updated_at_ms`.
  Future<int> closeInterruptedPlayEvents({DateTime? now}) async {
    final nowMs = (now ?? _now()).toUtc().millisecondsSinceEpoch;
    return db.rawUpdate(
      '''
      UPDATE play_events
      SET outcome = 'interrupted',
          ended_at_ms = COALESCE(ended_at_ms, updated_at_ms, started_at_ms),
          updated_at_ms = CASE WHEN ? > updated_at_ms THEN ? ELSE updated_at_ms + 1 END,
          synced_at_ms = NULL
      WHERE outcome = 'open'
      ''',
      [nowMs, nowMs],
    );
  }

  Future<void> close() async {
    if (_closed) {
      return;
    }
    _closed = true;
    if (_db.isOpen) {
      await _db.close();
    }
  }

  static Future<void> _applySchemaV1(Database db) async {
    await db.execute('''
      CREATE TABLE IF NOT EXISTS meta (
        key    TEXT PRIMARY KEY,
        value  TEXT NOT NULL
      );
    ''');

    await db.execute('''
      CREATE TABLE IF NOT EXISTS tracks (
        video_id            TEXT PRIMARY KEY,
        title               TEXT NOT NULL,
        artists_json        TEXT NOT NULL,
        album_json          TEXT,
        duration_ms         INTEGER NOT NULL,
        thumbnails_json     TEXT,
        explicit            INTEGER NOT NULL DEFAULT 0,
        video_type          TEXT,
        loudness_db         REAL,
        loudness_per_format INTEGER NOT NULL DEFAULT 0,
        first_seen_ms       INTEGER NOT NULL,
        updated_at_ms       INTEGER NOT NULL,
        deleted             INTEGER NOT NULL DEFAULT 0,
        device_id           TEXT NOT NULL
      );
    ''');
    await db.execute(
      'CREATE INDEX IF NOT EXISTS idx_tracks_updated ON tracks(updated_at_ms);',
    );

    await db.execute('''
      CREATE TABLE IF NOT EXISTS play_events (
        id                TEXT PRIMARY KEY,
        video_id          TEXT NOT NULL,
        title_snapshot    TEXT NOT NULL,
        artist_snapshot   TEXT,
        started_at_ms     INTEGER NOT NULL,
        ended_at_ms       INTEGER,
        active_ms         INTEGER NOT NULL DEFAULT 0,
        track_duration_ms INTEGER NOT NULL DEFAULT 0,
        source            TEXT NOT NULL CHECK (source IN
                            ('home','radio','link','search','resume','download','unknown')),
        offline           INTEGER NOT NULL DEFAULT 0,
        outcome           TEXT CHECK (outcome IN
                            ('open','completed','skipped','error','replaced','interrupted')),
        device_id         TEXT NOT NULL,
        app_version       TEXT NOT NULL,
        created_at_ms     INTEGER NOT NULL,
        updated_at_ms     INTEGER NOT NULL,
        synced_at_ms      INTEGER
      );
    ''');
    await db.execute(
      'CREATE INDEX IF NOT EXISTS idx_play_events_started ON play_events(started_at_ms);',
    );
    await db.execute(
      'CREATE INDEX IF NOT EXISTS idx_play_events_updated ON play_events(updated_at_ms);',
    );
    await db.execute(
      'CREATE INDEX IF NOT EXISTS idx_play_events_synced ON play_events(synced_at_ms);',
    );
    await db.execute(
      'CREATE INDEX IF NOT EXISTS idx_play_events_device ON play_events(device_id, started_at_ms);',
    );
    await db.execute(
      'CREATE INDEX IF NOT EXISTS idx_play_events_video ON play_events(video_id, started_at_ms);',
    );

    await db.execute('''
      CREATE TABLE IF NOT EXISTS play_segments (
        id                TEXT PRIMARY KEY,
        event_id          TEXT NOT NULL REFERENCES play_events(id),
        wall_start_ms     INTEGER NOT NULL,
        wall_end_ms       INTEGER NOT NULL,
        position_start_ms INTEGER NOT NULL,
        position_end_ms   INTEGER NOT NULL,
        active_ms         INTEGER NOT NULL,
        end_reason        TEXT NOT NULL CHECK (end_reason IN
                            ('pause','seek','track_end','track_switch',
                             'app_background_stop','error','shutdown'))
      );
    ''');
    await db.execute(
      'CREATE INDEX IF NOT EXISTS idx_segments_event ON play_segments(event_id);',
    );
    await db.execute(
      'CREATE INDEX IF NOT EXISTS idx_segments_wall ON play_segments(wall_start_ms);',
    );

    await db.execute('''
      CREATE TABLE IF NOT EXISTS downloads (
        video_id         TEXT NOT NULL,
        device_id        TEXT NOT NULL,
        state            TEXT NOT NULL CHECK (state IN
                           ('queued','downloading','paused','completed','ready','failed','canceled','deleted')),
        file_path        TEXT,
        itag             INTEGER,
        mime             TEXT,
        codec            TEXT,
        bitrate          INTEGER,
        sample_rate      INTEGER,
        channels         INTEGER,
        size_bytes       INTEGER,
        downloaded_bytes INTEGER NOT NULL DEFAULT 0,
        sha256           TEXT,
        loudness_db      REAL,
        title_snapshot   TEXT,
        artist_snapshot  TEXT,
        duration_ms      INTEGER NOT NULL DEFAULT 0,
        requested_at_ms  INTEGER,
        completed_at_ms  INTEGER,
        last_error       TEXT,
        updated_at_ms    INTEGER NOT NULL,
        deleted          INTEGER NOT NULL DEFAULT 0,
        PRIMARY KEY (video_id, device_id)
      );
    ''');
    await db.execute(
      'CREATE INDEX IF NOT EXISTS idx_downloads_state ON downloads(device_id, state);',
    );

    await db.execute('''
      CREATE TABLE IF NOT EXISTS cache_entries (
        video_id       TEXT PRIMARY KEY,
        file_path      TEXT NOT NULL,
        itag           INTEGER NOT NULL,
        size_bytes     INTEGER NOT NULL,
        last_access_ms INTEGER NOT NULL,
        pinned         INTEGER NOT NULL DEFAULT 0
      );
    ''');
    await db.execute(
      'CREATE INDEX IF NOT EXISTS idx_cache_lru ON cache_entries(pinned, last_access_ms);',
    );

    await db.execute('''
      CREATE TABLE IF NOT EXISTS lyrics_cache (
        video_id      TEXT PRIMARY KEY,
        provider      TEXT NOT NULL,
        synced        INTEGER NOT NULL,
        instrumental  INTEGER NOT NULL DEFAULT 0,
        lrc           TEXT,
        plain         TEXT,
        fetched_at_ms INTEGER NOT NULL
      );
    ''');

    await db.execute('''
      CREATE TABLE IF NOT EXISTS palette_cache (
        cache_key            TEXT PRIMARY KEY,
        thumbnail_url        TEXT,
        dominant_argb        INTEGER NOT NULL,
        vibrant_argb         INTEGER NOT NULL,
        muted_argb           INTEGER NOT NULL,
        dark_surface_argb    INTEGER NOT NULL,
        light_accent_argb    INTEGER NOT NULL,
        on_dark_surface_argb INTEGER NOT NULL,
        contrast_ratio       REAL NOT NULL,
        extracted_at_ms      INTEGER NOT NULL
      );
    ''');

    await db.execute('''
      CREATE TABLE IF NOT EXISTS settings (
        key           TEXT PRIMARY KEY,
        value_json    TEXT NOT NULL,
        updated_at_ms INTEGER NOT NULL,
        deleted       INTEGER NOT NULL DEFAULT 0,
        device_id     TEXT NOT NULL
      );
    ''');

    await db.execute('''
      CREATE TABLE IF NOT EXISTS sync_state (
        collection      TEXT PRIMARY KEY,
        last_pushed_seq TEXT,
        last_pulled_seq TEXT,
        last_ok_at_ms   INTEGER,
        last_error      TEXT
      );
    ''');
  }

  static Future<void> _upgradeDownloadsV1ToV2(Database db) async {
    await db.execute('''
      CREATE TABLE IF NOT EXISTS downloads_v2 (
        video_id         TEXT NOT NULL,
        device_id        TEXT NOT NULL,
        state            TEXT NOT NULL CHECK (state IN
                           ('queued','downloading','paused','completed','ready','failed','canceled','deleted')),
        file_path        TEXT,
        itag             INTEGER,
        mime             TEXT,
        codec            TEXT,
        bitrate          INTEGER,
        sample_rate      INTEGER,
        channels         INTEGER,
        size_bytes       INTEGER,
        downloaded_bytes INTEGER NOT NULL DEFAULT 0,
        sha256           TEXT,
        loudness_db      REAL,
        title_snapshot   TEXT,
        artist_snapshot  TEXT,
        duration_ms      INTEGER NOT NULL DEFAULT 0,
        requested_at_ms  INTEGER,
        completed_at_ms  INTEGER,
        last_error       TEXT,
        updated_at_ms    INTEGER NOT NULL,
        deleted          INTEGER NOT NULL DEFAULT 0,
        PRIMARY KEY (video_id, device_id)
      );
    ''');
    await db.execute('''
      INSERT INTO downloads_v2 (
        video_id, device_id, state, file_path, itag, mime, codec, bitrate,
        sample_rate, channels, size_bytes, downloaded_bytes, sha256,
        loudness_db, title_snapshot, artist_snapshot, duration_ms,
        requested_at_ms, completed_at_ms, last_error, updated_at_ms, deleted
      )
      SELECT
        video_id,
        device_id,
        CASE state WHEN 'ready' THEN 'completed' ELSE state END,
        file_path,
        itag,
        mime,
        codec,
        bitrate,
        sample_rate,
        channels,
        size_bytes,
        CASE WHEN state IN ('ready', 'completed') THEN COALESCE(size_bytes, 0) ELSE 0 END,
        sha256,
        NULL,
        NULL,
        NULL,
        0,
        requested_at_ms,
        completed_at_ms,
        last_error,
        updated_at_ms,
        deleted
      FROM downloads;
    ''');
    await db.execute('DROP TABLE downloads;');
    await db.execute('ALTER TABLE downloads_v2 RENAME TO downloads;');
    await db.execute(
      'CREATE INDEX IF NOT EXISTS idx_downloads_state ON downloads(device_id, state);',
    );
  }

  static Future<void> _upgradeSyncV2ToV3(Database db) async {
    final columns = await db.rawQuery('PRAGMA table_info(play_events);');
    final hasSyncedAt = columns.any((col) => col['name'] == 'synced_at_ms');
    if (!hasSyncedAt) {
      await db.execute(
        'ALTER TABLE play_events ADD COLUMN synced_at_ms INTEGER;',
      );
    }
    await db.execute(
      'CREATE INDEX IF NOT EXISTS idx_play_events_synced ON play_events(synced_at_ms);',
    );
  }

  static Future<void> _upgradePhase6V3ToV4(Database db) async {
    await db.execute('''
      CREATE TABLE IF NOT EXISTS lyrics_cache (
        video_id      TEXT PRIMARY KEY,
        provider      TEXT NOT NULL,
        synced        INTEGER NOT NULL,
        instrumental  INTEGER NOT NULL DEFAULT 0,
        lrc           TEXT,
        plain         TEXT,
        fetched_at_ms INTEGER NOT NULL
      );
    ''');
    final columns = await db.rawQuery('PRAGMA table_info(lyrics_cache);');
    final hasInstrumental = columns.any((col) => col['name'] == 'instrumental');
    if (!hasInstrumental) {
      await db.execute(
        'ALTER TABLE lyrics_cache ADD COLUMN instrumental INTEGER NOT NULL DEFAULT 0;',
      );
    }

    await db.execute('''
      CREATE TABLE IF NOT EXISTS palette_cache (
        cache_key            TEXT PRIMARY KEY,
        thumbnail_url        TEXT,
        dominant_argb        INTEGER NOT NULL,
        vibrant_argb         INTEGER NOT NULL,
        muted_argb           INTEGER NOT NULL,
        dark_surface_argb    INTEGER NOT NULL,
        light_accent_argb    INTEGER NOT NULL,
        on_dark_surface_argb INTEGER NOT NULL,
        contrast_ratio       REAL NOT NULL,
        extracted_at_ms      INTEGER NOT NULL
      );
    ''');
  }
}
