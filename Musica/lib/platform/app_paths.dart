/// Cross-platform filesystem paths for local SQLite storage and offline downloads (`lib/platform/`).
///
/// Ownership: `lib/platform/`. Wired only at `lib/main.dart`.
library;

import 'dart:io';

import 'package:path/path.dart' as p;
import 'package:sqflite_common_ffi/sqflite_ffi.dart';
import 'package:ytmusic_client/core/storage/app_database.dart';

abstract final class AppPaths {
  static const String _dbFilename = 'ytmusic.db';
  static const String _downloadsFolder = 'downloads';

  static Future<String> resolveDatabasePath() async {
    if (Platform.isWindows) {
      final base =
          Platform.environment['LOCALAPPDATA'] ??
          Platform.environment['APPDATA'] ??
          Directory.systemTemp.path;
      return p.join(base, 'luna_musica', _dbFilename);
    }

    AppDatabase.ensureFfiInitialized();
    final dbDir = await databaseFactoryFfi.getDatabasesPath();
    return p.join(dbDir, _dbFilename);
  }

  static Future<String> resolveDownloadsDirectory() async {
    final dbPath = await resolveDatabasePath();
    return p.join(p.dirname(dbPath), _downloadsFolder);
  }
}
