/// Secure secret storage boundary for per-profile scrobble tokens & session keys.
///
/// Ownership: `lib/core/scrobble/`. Pure Dart interface; Windows DPAPI /
/// `flutter_secure_storage` implementation lives in `lib/platform/`.
library;

abstract interface class ScrobbleSecretStore {
  Future<String?> readSecret(String key);
  Future<void> writeSecret(String key, String value);
  Future<void> deleteSecret(String key);
}

final class InMemoryScrobbleSecretStore implements ScrobbleSecretStore {
  final Map<String, String> _values = <String, String>{};

  @override
  Future<String?> readSecret(String key) async => _values[key];

  @override
  Future<void> writeSecret(String key, String value) async {
    _values[key] = value;
  }

  @override
  Future<void> deleteSecret(String key) async {
    _values.remove(key);
  }
}
