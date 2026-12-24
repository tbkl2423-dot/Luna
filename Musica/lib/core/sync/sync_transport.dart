/// Transport abstraction for PocketBase cross-device sync (`SCHEMA.sql` §2-§3).
///
/// Ownership: `lib/core/sync/`. Pure Dart; never imports Flutter UI libraries.
library;

import 'package:ytmusic_client/core/sync/sync_models.dart';

/// Sanitized transport-level error. Never carries raw passwords or auth tokens.
final class SyncTransportException implements Exception {
  const SyncTransportException(
    this.message, {
    this.statusCode,
    this.isAuthError = false,
    this.isNetworkError = false,
  });

  final String message;
  final int? statusCode;
  final bool isAuthError;
  final bool isNetworkError;

  @override
  String toString() =>
      'SyncTransportException(status: $statusCode, auth: $isAuthError, '
      'network: $isNetworkError, message: $message)';
}

abstract interface class SyncTransport {
  Future<SyncHealthResult> healthCheck(Uri baseUrl);

  Future<SyncAuthSession> signInWithPassword(
    Uri baseUrl,
    String email,
    String password,
  );

  Future<SyncAuthSession> refreshAuth(Uri baseUrl, String token);

  /// Idempotently pushes a batch of [events] by `client_id` and returns the
  /// acknowledged `client_id`s.
  Future<List<String>> pushPlayEvents({
    required Uri baseUrl,
    required String token,
    required String userId,
    required List<RemotePlayEvent> events,
  });

  /// Fetches paginated `play_events` records updated at or after [updatedAfterIso].
  Future<RemotePlayEventsPage> pullPlayEvents({
    required Uri baseUrl,
    required String token,
    String? updatedAfterIso,
    int page = 1,
    int perPage = 100,
  });

  /// Fetches the authenticated user's LWW `user_settings` record, or `null` if none exists.
  Future<RemoteSettingsRecord?> getSettingsRecord({
    required Uri baseUrl,
    required String token,
    required String userId,
  });

  /// Creates or updates the authenticated user's LWW `user_settings` record.
  Future<RemoteSettingsRecord> upsertSettingsRecord({
    required Uri baseUrl,
    required String token,
    required String userId,
    required RemoteSettingsRecord record,
  });
}
