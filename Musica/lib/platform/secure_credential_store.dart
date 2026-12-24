/// Platform-backed [CredentialStore] using `flutter_secure_storage`.
///
/// Ownership: `lib/platform/`. Wired only at `lib/main.dart` so `lib/core/` stays pure Dart.
library;

import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:ytmusic_client/core/innertube/auth.dart';

final class SecureCredentialStore implements CredentialStore {
  SecureCredentialStore({FlutterSecureStorage? storage})
    : _storage = storage ?? const FlutterSecureStorage();

  static const String _accountsKey = 'ytmusic_saved_accounts_v1';

  @override
  Future<String?> readAccounts() => _storage.read(key: _accountsKey);

  @override
  Future<void> writeAccounts(String json) =>
      _storage.write(key: _accountsKey, value: json);

  static const String _cookieHeaderKey = 'ytmusic_web_remix_cookie_header';
  static const String _visitorDataKey = 'ytmusic_visitor_data';
  static const String _pocketBaseTokenKey = 'ytmusic_pocketbase_auth_token';

  final FlutterSecureStorage _storage;

  @override
  Future<String?> readCookieHeader() => _storage.read(key: _cookieHeaderKey);

  @override
  Future<void> writeCookieHeader(String cookieHeader) =>
      _storage.write(key: _cookieHeaderKey, value: cookieHeader);

  @override
  Future<void> deleteCookieHeader() => _storage.delete(key: _cookieHeaderKey);

  @override
  Future<String?> readVisitorData() => _storage.read(key: _visitorDataKey);

  @override
  Future<void> writeVisitorData(String visitorData) =>
      _storage.write(key: _visitorDataKey, value: visitorData);

  @override
  Future<void> deleteVisitorData() => _storage.delete(key: _visitorDataKey);

  @override
  Future<String?> readPocketBaseToken() =>
      _storage.read(key: _pocketBaseTokenKey);

  @override
  Future<void> writePocketBaseToken(String token) =>
      _storage.write(key: _pocketBaseTokenKey, value: token);

  @override
  Future<void> deletePocketBaseToken() =>
      _storage.delete(key: _pocketBaseTokenKey);
}
