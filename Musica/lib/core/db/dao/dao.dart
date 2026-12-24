/// Data Access Objects barrel (`SCHEMA.sql`).
///
/// Ownership: `lib/core/db/dao/`. Re-exports Phase 3, 4, and 5 storage DAOs.
library;

export 'package:ytmusic_client/core/storage/analytics_dao.dart';
export 'package:ytmusic_client/core/storage/download_dao.dart';
export 'package:ytmusic_client/core/storage/listening_session_dao.dart';
export 'package:ytmusic_client/core/storage/lyrics_cache_dao.dart';
export 'package:ytmusic_client/core/storage/palette_cache_dao.dart';
export 'package:ytmusic_client/core/storage/sqlite_settings_store.dart';
export 'package:ytmusic_client/core/storage/sync_dao.dart';
export 'package:ytmusic_client/core/storage/track_dao.dart';
