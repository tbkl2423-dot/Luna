/// Pluggable key/value settings persistence boundary for EQ, loudness, and preferences.
///
/// Ownership: `lib/core/config/`. Pure Dart interface; SQLite and JSON file
/// implementations live in `lib/core/storage/` and `lib/platform/`.
library;

abstract interface class SettingsStore {
  Future<Map<String, dynamic>> readAll();

  /// Upsert the supplied keys, preserving all other accounts and settings.
  Future<void> writeAll(Map<String, dynamic> values);
}

final class InMemorySettingsStore implements SettingsStore {
  Map<String, dynamic> _data = const {};

  @override
  Future<Map<String, dynamic>> readAll() async =>
      Map<String, dynamic>.from(_data);

  @override
  Future<void> writeAll(Map<String, dynamic> values) async {
    _data = {..._data, ...values};
  }
}
