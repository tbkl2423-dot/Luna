/// Platform-backed [ScrobbleSecretStore] using `flutter_secure_storage`
/// (Windows DPAPI / Credential Locker). Never writes secrets to SQLite or logs.
///
/// Ownership: `lib/platform/`. Wired at `lib/main.dart`.
library;

import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:ytmusic_client/core/scrobble/scrobble_secret_store.dart';

final class SecureScrobbleSecretStore implements ScrobbleSecretStore {
  SecureScrobbleSecretStore({FlutterSecureStorage? storage})
    : _storage = storage ?? const FlutterSecureStorage();

  final FlutterSecureStorage _storage;

  @override
  Future<String?> readSecret(String key) => _storage.read(key: key);

  @override
  Future<void> writeSecret(String key, String value) =>
      _storage.write(key: key, value: value);

  @override
  Future<void> deleteSecret(String key) => _storage.delete(key: key);
}
