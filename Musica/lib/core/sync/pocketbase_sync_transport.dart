/// PocketBase v0.22+ REST transport backed by `pocketbase` SDK (`^0.26.0`).
///
/// Ownership: `lib/core/sync/`. Pure Dart; supports injecting a custom `http.Client`
/// factory for offline unit tests without closing caller-owned shared HTTP clients.
library;

import 'dart:async';
import 'dart:io';

import 'package:http/http.dart' as http;
import 'package:pocketbase/pocketbase.dart';
import 'package:ytmusic_client/core/sync/sync_models.dart';
import 'package:ytmusic_client/core/sync/sync_transport.dart';

/// Wraps a caller-owned [http.Client] so `PocketBase`'s per-request cleanup does
/// not close the shared application HTTP client.
final class _NonClosingHttpClient extends http.BaseClient {
  _NonClosingHttpClient(this._inner);

  final http.Client _inner;

  @override
  Future<http.StreamedResponse> send(http.BaseRequest request) =>
      _inner.send(request);

  @override
  void close() {
    // Intentionally a no-op; lifecycle is owned by the caller.
  }
}

final class PocketBaseSyncTransport implements SyncTransport {
  PocketBaseSyncTransport({
    http.Client Function()? httpClientFactory,
    http.Client? sharedHttpClient,
    this.timeout = const Duration(seconds: 15),
    this.usersCollection = 'users',
    this.playEventsCollection = 'play_events',
    this.userSettingsCollection = 'user_settings',
  }) : _httpClientFactory =
           httpClientFactory ??
           (sharedHttpClient != null
               ? (() => _NonClosingHttpClient(sharedHttpClient))
               : null);

  final http.Client Function()? _httpClientFactory;
  final Duration timeout;
  final String usersCollection;
  final String playEventsCollection;
  final String userSettingsCollection;

  PocketBase _clientFor(Uri baseUrl, {String? token}) {
    final normalized = _normalizeBaseUrl(baseUrl);
    final authStore = AuthStore();
    if (token != null && token.isNotEmpty) {
      authStore.save(token, null);
    }
    return PocketBase(
      normalized,
      authStore: authStore,
      httpClientFactory: _httpClientFactory,
    );
  }

  static String _normalizeBaseUrl(Uri baseUrl) {
    final raw = baseUrl.toString().trim();
    return raw.endsWith('/') ? raw.substring(0, raw.length - 1) : raw;
  }

  @override
  Future<SyncHealthResult> healthCheck(Uri baseUrl) async {
    final pb = _clientFor(baseUrl);
    try {
      final result = await pb.health.check().timeout(timeout);
      return SyncHealthResult(
        ok: result.code >= 200 && result.code < 300,
        code: result.code,
        message: result.message.isNotEmpty ? result.message : 'API is healthy.',
      );
    } catch (e) {
      throw _mapError(e, context: 'Health check failed');
    }
  }

  @override
  Future<SyncAuthSession> signInWithPassword(
    Uri baseUrl,
    String email,
    String password,
  ) async {
    final pb = _clientFor(baseUrl);
    try {
      final auth = await pb
          .collection(usersCollection)
          .authWithPassword(email.trim(), password)
          .timeout(timeout);
      final resolvedEmail = auth.record.get<String>('email', email.trim());
      return SyncAuthSession(
        token: auth.token,
        userId: auth.record.id,
        email: resolvedEmail.isNotEmpty ? resolvedEmail : email.trim(),
      );
    } catch (e) {
      throw _mapError(e, context: 'PocketBase sign-in failed');
    }
  }

  @override
  Future<SyncAuthSession> refreshAuth(Uri baseUrl, String token) async {
    final pb = _clientFor(baseUrl, token: token);
    try {
      final auth = await pb
          .collection(usersCollection)
          .authRefresh()
          .timeout(timeout);
      final resolvedEmail = auth.record.get<String>('email', '');
      return SyncAuthSession(
        token: auth.token,
        userId: auth.record.id,
        email: resolvedEmail,
      );
    } catch (e) {
      throw _mapError(e, context: 'PocketBase auth refresh failed');
    }
  }

  @override
  Future<List<String>> pushPlayEvents({
    required Uri baseUrl,
    required String token,
    required String userId,
    required List<RemotePlayEvent> events,
  }) async {
    if (events.isEmpty) {
      return const [];
    }
    final pb = _clientFor(baseUrl, token: token);
    final collection = pb.collection(playEventsCollection);
    final acknowledged = <String>[];

    for (final event in events) {
      final body = event.toRecordBody(userId: userId);
      try {
        await collection.create(body: body).timeout(timeout);
        acknowledged.add(event.clientId);
      } on ClientException catch (e) {
        if (_isUniqueConflict(e, fieldName: 'client_id')) {
          await _reconcileExistingPlayEvent(
            pb: pb,
            collection: collection,
            event: event,
            body: body,
          );
          acknowledged.add(event.clientId);
        } else {
          throw _mapError(e, context: 'Push play_events failed');
        }
      } catch (e) {
        throw _mapError(e, context: 'Push play_events failed');
      }
    }

    return acknowledged;
  }

  Future<void> _reconcileExistingPlayEvent({
    required PocketBase pb,
    required RecordService collection,
    required RemotePlayEvent event,
    required Map<String, dynamic> body,
  }) async {
    final list = await collection
        .getList(
          page: 1,
          perPage: 1,
          filter: pb.filter('client_id = {:cid}', {'cid': event.clientId}),
        )
        .timeout(timeout);
    if (list.items.isEmpty) {
      return;
    }
    final existing = list.items.first;
    final remoteUpdatedMs = (existing.data['updated_at_ms'] as num?)?.toInt();
    if (remoteUpdatedMs == null || event.updatedAtMs > remoteUpdatedMs) {
      await collection.update(existing.id, body: body).timeout(timeout);
    }
  }

  @override
  Future<RemotePlayEventsPage> pullPlayEvents({
    required Uri baseUrl,
    required String token,
    String? updatedAfterIso,
    int page = 1,
    int perPage = 100,
  }) async {
    final pb = _clientFor(baseUrl, token: token);
    try {
      final filter =
          (updatedAfterIso != null && updatedAfterIso.trim().isNotEmpty)
          ? pb.filter('updated >= {:cursor}', {
              'cursor': updatedAfterIso.trim(),
            })
          : null;
      final list = await pb
          .collection(playEventsCollection)
          .getList(
            page: page,
            perPage: perPage,
            filter: filter,
            sort: 'updated,id',
          )
          .timeout(timeout);
      final events = list.items
          .map((record) => RemotePlayEvent.fromRecordMap(record.toJson()))
          .toList(growable: false);
      return RemotePlayEventsPage(
        page: list.page,
        perPage: list.perPage,
        totalItems: list.totalItems,
        totalPages: list.totalPages,
        items: events,
      );
    } catch (e) {
      throw _mapError(e, context: 'Pull play_events failed');
    }
  }

  @override
  Future<RemoteSettingsRecord?> getSettingsRecord({
    required Uri baseUrl,
    required String token,
    required String userId,
  }) async {
    final pb = _clientFor(baseUrl, token: token);
    try {
      final list = await pb
          .collection(userSettingsCollection)
          .getList(
            page: 1,
            perPage: 1,
            filter: pb.filter('user = {:uid}', {'uid': userId}),
            sort: '-updated_at_ms,-updated',
          )
          .timeout(timeout);
      if (list.items.isEmpty) {
        return null;
      }
      return RemoteSettingsRecord.fromRecordMap(list.items.first.toJson());
    } catch (e) {
      throw _mapError(e, context: 'Fetch user_settings failed');
    }
  }

  @override
  Future<RemoteSettingsRecord> upsertSettingsRecord({
    required Uri baseUrl,
    required String token,
    required String userId,
    required RemoteSettingsRecord record,
  }) async {
    final pb = _clientFor(baseUrl, token: token);
    final collection = pb.collection(userSettingsCollection);
    final body = record.toRecordBody(userId: userId);

    try {
      var targetRecordId = record.recordId;
      if (targetRecordId == null || targetRecordId.isEmpty) {
        final existing = await getSettingsRecord(
          baseUrl: baseUrl,
          token: token,
          userId: userId,
        );
        targetRecordId = existing?.recordId;
      }

      if (targetRecordId != null && targetRecordId.isNotEmpty) {
        final updated = await collection
            .update(targetRecordId, body: body)
            .timeout(timeout);
        return RemoteSettingsRecord.fromRecordMap(updated.toJson());
      }

      try {
        final created = await collection.create(body: body).timeout(timeout);
        return RemoteSettingsRecord.fromRecordMap(created.toJson());
      } on ClientException catch (e) {
        if (_isUniqueConflict(e, fieldName: 'user')) {
          final existing = await getSettingsRecord(
            baseUrl: baseUrl,
            token: token,
            userId: userId,
          );
          if (existing?.recordId != null && existing!.recordId!.isNotEmpty) {
            final updated = await collection
                .update(existing.recordId!, body: body)
                .timeout(timeout);
            return RemoteSettingsRecord.fromRecordMap(updated.toJson());
          }
        }
        rethrow;
      }
    } catch (e) {
      if (e is SyncTransportException) {
        rethrow;
      }
      throw _mapError(e, context: 'Upsert user_settings failed');
    }
  }

  static bool _isUniqueConflict(
    ClientException error, {
    required String fieldName,
  }) {
    if (error.statusCode != 400) {
      return false;
    }
    final data = error.response['data'];
    if (data is! Map) {
      return false;
    }
    final fieldErr = data[fieldName];
    if (fieldErr is! Map) {
      return false;
    }
    final code = fieldErr['code']?.toString().toLowerCase() ?? '';
    final message = fieldErr['message']?.toString().toLowerCase() ?? '';
    return code.contains('unique') || message.contains('unique');
  }

  static SyncTransportException _mapError(
    Object error, {
    required String context,
  }) {
    if (error is SyncTransportException) {
      return error;
    }
    if (error is TimeoutException) {
      return SyncTransportException(
        '$context: request timed out.',
        isNetworkError: true,
      );
    }
    if (error is SocketException) {
      return SyncTransportException(
        '$context: server unreachable (${error.message}).',
        isNetworkError: true,
      );
    }
    if (error is ClientException) {
      final status = error.statusCode;
      final apiMessage = error.response['message']?.toString().trim();
      final isAuth = status == 401 || status == 403;
      final isNetwork = status == 0 || status >= 500 || error.isAbort;
      final detail = (apiMessage != null && apiMessage.isNotEmpty)
          ? apiMessage
          : (status > 0
                ? 'HTTP $status'
                : (error.originalError?.toString() ?? 'connection failed'));
      return SyncTransportException(
        '$context: $detail',
        statusCode: status > 0 ? status : null,
        isAuthError: isAuth,
        isNetworkError: isNetwork,
      );
    }
    return SyncTransportException(
      '$context: $error',
      isNetworkError: error is http.ClientException,
    );
  }
}
