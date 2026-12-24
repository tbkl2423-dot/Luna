/// Cookie-based `WEB_REMIX` authentication (`SAPISIDHASH`) and credential storage abstraction.
///
/// Ownership: `lib/core/innertube/`. Pure Dart; never imports Flutter plugins or UI libraries.
/// Secure platform storage (`flutter_secure_storage`) implements [CredentialStore] at `lib/main.dart`.
library;

import 'dart:convert';
import 'dart:math';

import 'package:crypto/crypto.dart';
import 'package:ytmusic_client/core/innertube/saved_account.dart';

/// Persistence boundary for sensitive cookie jars, `visitorData`, and PocketBase auth tokens.
///
/// Never backed by SQLite (per `SCHEMA.sql` security note).
abstract interface class CredentialStore {
  Future<String?> readAccounts();
  Future<void> writeAccounts(String json);

  Future<String?> readCookieHeader();
  Future<void> writeCookieHeader(String cookieHeader);
  Future<void> deleteCookieHeader();

  Future<String?> readVisitorData();
  Future<void> writeVisitorData(String visitorData);
  Future<void> deleteVisitorData();

  Future<String?> readPocketBaseToken();
  Future<void> writePocketBaseToken(String token);
  Future<void> deletePocketBaseToken();
}

/// Pure in-memory [CredentialStore] used in tests and ephemeral sessions.
final class InMemoryCredentialStore implements CredentialStore {
  String? _accounts;
  String? _cookieHeader;

  @override
  Future<String?> readAccounts() async => _accounts;

  @override
  Future<void> writeAccounts(String json) async => _accounts = json;
  String? _visitorData;
  String? _pocketBaseToken;

  @override
  Future<String?> readCookieHeader() async => _cookieHeader;

  @override
  Future<void> writeCookieHeader(String cookieHeader) async {
    _cookieHeader = cookieHeader;
  }

  @override
  Future<void> deleteCookieHeader() async {
    _cookieHeader = null;
  }

  @override
  Future<String?> readVisitorData() async => _visitorData;

  @override
  Future<void> writeVisitorData(String visitorData) async {
    _visitorData = visitorData;
  }

  @override
  Future<void> deleteVisitorData() async {
    _visitorData = null;
  }

  @override
  Future<String?> readPocketBaseToken() async => _pocketBaseToken;

  @override
  Future<void> writePocketBaseToken(String token) async {
    _pocketBaseToken = token;
  }

  @override
  Future<void> deletePocketBaseToken() async {
    _pocketBaseToken = null;
  }
}

enum AuthStateKind { anonymous, authenticated }

/// Non-secret authentication status safe to expose through `lib/state/` to UI.
final class AuthStatus {
  const AuthStatus({
    required this.kind,
    this.cookieCount = 0,
    this.hasSapisid = false,
    this.has1pSapisid = false,
    this.has3pSapisid = false,
  });

  static const AuthStatus anonymous = AuthStatus(kind: AuthStateKind.anonymous);

  final AuthStateKind kind;
  final int cookieCount;
  final bool hasSapisid;
  final bool has1pSapisid;
  final bool has3pSapisid;

  bool get isAuthenticated => kind == AuthStateKind.authenticated;

  @override
  bool operator ==(Object other) {
    return other is AuthStatus &&
        other.kind == kind &&
        other.cookieCount == cookieCount &&
        other.hasSapisid == hasSapisid &&
        other.has1pSapisid == has1pSapisid &&
        other.has3pSapisid == has3pSapisid;
  }

  @override
  int get hashCode =>
      Object.hash(kind, cookieCount, hasSapisid, has1pSapisid, has3pSapisid);

  @override
  String toString() =>
      'AuthStatus(kind: ${kind.name}, cookies: $cookieCount, '
      'sapisid: $hasSapisid, 1p: $has1pSapisid, 3p: $has3pSapisid)';
}

/// Parsed HTTP `Cookie:` jar for `WEB_REMIX` cookie authentication.
final class CookieJar {
  CookieJar._(this._cookies);

  factory CookieJar.parse(String rawInput) {
    var trimmed = rawInput.trim();
    if (trimmed.toLowerCase().startsWith('cookie:')) {
      trimmed = trimmed.substring('cookie:'.length).trim();
    }

    final parsed = <String, String>{};
    if (trimmed.isEmpty) {
      return CookieJar._(const {});
    }

    // Support semicolon-delimited Cookie headers and newline-separated `name=value` lines.
    final normalized = trimmed.replaceAll('\r\n', ';').replaceAll('\n', ';');
    for (final segment in normalized.split(';')) {
      final entry = segment.trim();
      if (entry.isEmpty) {
        continue;
      }
      final eqIndex = entry.indexOf('=');
      if (eqIndex <= 0) {
        continue;
      }
      final name = entry.substring(0, eqIndex).trim();
      final value = entry.substring(eqIndex + 1).trim();
      if (name.isEmpty || value.isEmpty) {
        continue;
      }
      parsed[name] = value;
    }

    return CookieJar._(Map.unmodifiable(parsed));
  }

  final Map<String, String> _cookies;

  Map<String, String> get cookies => _cookies;

  String? operator [](String name) => _cookies[name];

  String? get sapisid => _cookies['SAPISID'] ?? _cookies['__Secure-3PAPISID'];
  String? get sapisid1p => _cookies['__Secure-1PAPISID'];
  String? get sapisid3p => _cookies['__Secure-3PAPISID'];
  String? get visitorInfo => _cookies['VISITOR_INFO1_LIVE'];
  String? get visitorData => _cookies['VISITOR_DATA'];

  bool get hasSigningCookie => sapisid != null && sapisid!.isNotEmpty;

  String toHeaderValue() {
    return _cookies.entries.map((e) => '${e.key}=${e.value}').join('; ');
  }

  AuthStatus toAuthStatus() {
    if (!hasSigningCookie) {
      return AuthStatus.anonymous;
    }
    return AuthStatus(
      kind: AuthStateKind.authenticated,
      cookieCount: _cookies.length,
      hasSapisid: _cookies.containsKey('SAPISID'),
      has1pSapisid: _cookies.containsKey('__Secure-1PAPISID'),
      has3pSapisid: _cookies.containsKey('__Secure-3PAPISID'),
    );
  }
}

/// Outcome returned by a native/interactive Google Account Chooser flow.
final class GoogleSignInResult {
  const GoogleSignInResult({
    required this.cookieHeader,
    this.authUser = '0',
    this.pageId,
  });

  final String cookieHeader;
  final String authUser;
  final String? pageId;
}

/// Pure-Dart exception emitted when the native Google Sign-In window cannot run.
final class GoogleSignInException implements Exception {
  const GoogleSignInException(this.code, this.message);

  final String code;
  final String message;

  @override
  String toString() => 'GoogleSignInException($code): $message';
}

/// Platform-neutral boundary that opens Google's Account Chooser / Sign-In flow
/// and returns the captured `music.youtube.com` cookies (or `null` if cancelled).
abstract interface class GoogleSignInLauncher {
  Future<GoogleSignInResult?> signIn({String? windowTitle});
}

abstract interface class AuthStrategy {
  AuthStatus get status;
  bool get isAuthenticated;

  Future<AuthStatus> loadFromStore();
  Future<AuthStatus> importCookieHeader(
    String rawCookieHeader, {
    String authUser = '0',
    String? pageId,
  });
  Future<void> clear();

  Map<String, String> buildHeaders({required Uri origin});
}

/// Cookie-based `SAPISIDHASH` authentication strategy for InnerTube `WEB_REMIX`.
///
/// Computes `Authorization: SAPISIDHASH <unixSec>_<sha1("$unixSec $sapisid $origin")>`
/// per request (plus `SAPISID1PHASH` / `SAPISID3PHASH` when those secure cookies
/// are present). Falls back cleanly to anonymous mode when no cookies are stored.
final class SapisidHashAuth implements AuthStrategy {
  SapisidHashAuth({required this._store, DateTime Function()? now})
    : _now = now ?? DateTime.now;

  final CredentialStore _store;
  final DateTime Function() _now;

  CookieJar? _jar;
  String _authUser = '0';
  String? _pageId;
  List<SavedAccount> _accounts = const [];
  SavedAccount? _activeAccount;
  int _sessionRevision = 0;
  bool _managed = false;

  List<SavedAccount> get accounts => _accounts;
  SavedAccount? get activeAccount => _activeAccount;
  String get activeAuthUser => _authUser;
  String? get activePageId => _pageId;
  int get sessionRevision => _sessionRevision;
  bool get managesAccounts => _managed;

  Future<void> restoreAccounts() async {
    _managed = true;
    final json = await _store.readAccounts();
    if (json != null) {
      final data = jsonDecode(json) as Map<String, dynamic>;
      final accounts = (data['accounts'] as List)
          .cast<Map<String, dynamic>>()
          .where(
            (row) =>
                row['provider'] == null || row['provider'] == 'youtubeMusic',
          )
          .map(SavedAccount.fromJson)
          .where((account) {
            return CookieJar.parse(account.authCredentials).hasSigningCookie;
          })
          .toList();
      final active = accounts
          .where((account) => account.id == data['activeAccountId'])
          .firstOrNull;
      _activate(accounts, active ?? accounts.firstOrNull);
      return;
    }

    final legacy = CookieJar.parse(await _store.readCookieHeader() ?? '');
    if (!legacy.hasSigningCookie) return;
    final account = newAccount(
      legacy.toHeaderValue(),
      visitorData: legacy.visitorData ?? await _store.readVisitorData(),
    );
    _activate([account], account);
    await saveAccounts([account], account);
    // Keep the original credential available until the new snapshot is durable.
    await _store.deleteCookieHeader();
    await _store.deleteVisitorData();
  }

  SavedAccount newAccount(
    String rawCookieHeader, {
    String displayName = '',
    String? handleOrEmail,
    String? avatarUrl,
    String? visitorData,
    String authUser = '0',
    String? pageId,
  }) {
    final jar = _parseCredentials(rawCookieHeader);
    final random = Random.secure();
    return SavedAccount(
      id: List.generate(
        16,
        (_) => random.nextInt(256).toRadixString(16).padLeft(2, '0'),
      ).join(),
      displayName: displayName,
      handleOrEmail: handleOrEmail,
      avatarUrl: avatarUrl,
      authCredentials: jar.toHeaderValue(),
      visitorData: visitorData ?? jar.visitorData,
      authUser: SavedAccount.normalizeAuthUser(authUser),
      pageId: SavedAccount.normalizePageId(pageId),
      addedAt: _now(),
    );
  }

  Future<void> saveAccounts(
    List<SavedAccount> accounts,
    SavedAccount? active,
  ) async {
    if (active != null) {
      _parseCredentials(active.authCredentials);
    }
    await _store.writeAccounts(
      jsonEncode({
        'accounts': accounts.map((account) => account.toJson()).toList(),
        'activeAccountId': active?.id,
      }),
    );
    _activate(accounts, active);
  }

  void _activate(List<SavedAccount> accounts, SavedAccount? active) {
    if (_activeAccount?.id != active?.id ||
        _activeAccount?.authCredentials != active?.authCredentials ||
        _activeAccount?.authUser != active?.authUser ||
        _activeAccount?.pageId != active?.pageId) {
      _sessionRevision++;
    }
    _accounts = List.unmodifiable(accounts);
    _activeAccount = active;
    if (active != null) {
      _jar = CookieJar.parse(active.authCredentials);
      _authUser = SavedAccount.normalizeAuthUser(active.authUser);
      _pageId = SavedAccount.normalizePageId(active.pageId);
    } else {
      _jar = null;
      _authUser = '0';
      _pageId = null;
    }
  }

  static CookieJar _parseCredentials(String rawCookieHeader) {
    final parsed = CookieJar.parse(rawCookieHeader);
    if (!parsed.hasSigningCookie) {
      throw const FormatException(
        'Cookie header must include SAPISID (or __Secure-3PAPISID) from music.youtube.com.',
      );
    }
    return parsed;
  }

  @override
  AuthStatus get status => _jar?.toAuthStatus() ?? AuthStatus.anonymous;

  @override
  bool get isAuthenticated => status.isAuthenticated;

  @override
  Future<AuthStatus> loadFromStore() async {
    final stored = await _store.readCookieHeader();
    if (stored == null || stored.trim().isEmpty) {
      _jar = null;
      return AuthStatus.anonymous;
    }
    final parsed = CookieJar.parse(stored);
    _jar = parsed.hasSigningCookie ? parsed : null;
    return status;
  }

  @override
  Future<AuthStatus> importCookieHeader(
    String rawCookieHeader, {
    String authUser = '0',
    String? pageId,
  }) async {
    final parsed = _parseCredentials(rawCookieHeader);
    final normalizedHeader = parsed.toHeaderValue();
    await _store.writeCookieHeader(normalizedHeader);
    if (parsed.visitorData != null && parsed.visitorData!.isNotEmpty) {
      await _store.writeVisitorData(parsed.visitorData!);
    }
    _jar = parsed;
    _authUser = SavedAccount.normalizeAuthUser(authUser);
    _pageId = SavedAccount.normalizePageId(pageId);
    return status;
  }

  @override
  Future<void> clear() async {
    _jar = null;
    _authUser = '0';
    _pageId = null;
    await _store.deleteCookieHeader();
  }

  @override
  Map<String, String> buildHeaders({required Uri origin}) {
    final jar = _jar;
    if (jar == null || !jar.hasSigningCookie) {
      return const {};
    }

    final originStr = _normalizeOrigin(origin);
    final unixSeconds = _now().toUtc().millisecondsSinceEpoch ~/ 1000;
    final schemes = <String>[];

    final primary = jar.sapisid;
    if (primary != null && primary.isNotEmpty) {
      schemes.add(
        'SAPISIDHASH ${computeHashToken(unixSeconds: unixSeconds, sapisid: primary, origin: originStr)}',
      );
    }
    final s1p = jar.sapisid1p;
    if (s1p != null && s1p.isNotEmpty) {
      schemes.add(
        'SAPISID1PHASH ${computeHashToken(unixSeconds: unixSeconds, sapisid: s1p, origin: originStr)}',
      );
    }
    final s3p = jar.sapisid3p;
    if (s3p != null && s3p.isNotEmpty) {
      schemes.add(
        'SAPISID3PHASH ${computeHashToken(unixSeconds: unixSeconds, sapisid: s3p, origin: originStr)}',
      );
    }

    return {
      'Authorization': schemes.join(' '),
      'Cookie': jar.toHeaderValue(),
      'Origin': originStr,
      'X-Origin': originStr,
      'X-Goog-AuthUser': _authUser,
      if (_pageId != null && _pageId!.isNotEmpty) 'X-Goog-PageId': _pageId!,
    };
  }

  static String computeHashToken({
    required int unixSeconds,
    required String sapisid,
    required String origin,
  }) {
    final digest = sha1.convert(utf8.encode('$unixSeconds $sapisid $origin'));
    return '${unixSeconds}_$digest';
  }

  static String _normalizeOrigin(Uri origin) {
    final hasExplicitPort =
        origin.hasPort &&
        !((origin.scheme == 'https' && origin.port == 443) ||
            (origin.scheme == 'http' && origin.port == 80));
    final portSuffix = hasExplicitPort ? ':${origin.port}' : '';
    return '${origin.scheme}://${origin.host}$portSuffix';
  }
}
