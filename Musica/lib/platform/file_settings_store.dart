/// Legacy JSON file fallback implementation of [SettingsStore] used to migrate
/// pre-SQLite local settings into `SqliteSettingsStore`.
///
/// Ownership: `lib/platform/`. Wired only at `lib/main.dart`.
library;

import 'dart:convert';
import 'dart:io';

import 'package:ytmusic_client/core/config/settings_store.dart';

final class FileSettingsStore implements SettingsStore {
  FileSettingsStore({File? file}) : _file = file ?? _defaultSettingsFile();

  final File _file;
  Future<void> _pending = Future.value();

  static File _defaultSettingsFile() {
    if (Platform.isWindows) {
      final base =
          Platform.environment['LOCALAPPDATA'] ??
          Platform.environment['APPDATA'] ??
          Directory.systemTemp.path;
      return File('$base\\luna_musica\\phase2_settings.json');
    }
    return File(
      '${Directory.systemTemp.path}${Platform.pathSeparator}ytmusic_client_phase2_settings.json',
    );
  }

  @override
  Future<Map<String, dynamic>> readAll() async {
    try {
      if (!await _file.exists()) {
        return const {};
      }
      final raw = await _file.readAsString();
      final decoded = jsonDecode(raw);
      if (decoded is Map<String, dynamic>) {
        return decoded;
      }
    } catch (_) {
      // Corrupt or unreadable settings file falls back cleanly to defaults.
    }
    return const {};
  }

  @override
  Future<void> writeAll(Map<String, dynamic> values) =>
      _pending = _pending.then((_) => _merge(values));
  Future<void> _merge(Map<String, dynamic> values) async {
    try {
      await _file.parent.create(recursive: true);
      final tmp = File('${_file.path}.tmp');
      await tmp.writeAsString(jsonEncode({...await readAll(), ...values}));
      if (await _file.exists()) {
        await _file.delete();
      }
      await tmp.rename(_file.path);
    } catch (_) {
      // Best-effort persistence in Phase 2; SQLite transactional storage lands in Phase 3.
    }
  }
}
