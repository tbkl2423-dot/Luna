import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:ytmusic_client/core/analytics/analytics_models.dart';
import 'package:ytmusic_client/core/sync/pocketbase_sync_transport.dart';
import 'package:ytmusic_client/core/sync/sync_models.dart';
import 'package:ytmusic_client/core/sync/sync_transport.dart';

// Synthetic identity using a reserved, non-routable domain.
const fixtureDomain = 'example.invalid';
const fixtureEmail = 'listener@$fixtureDomain';

void main() {
  group('PocketBaseSyncTransport (offline MockClient)', () {
    final baseUrl = Uri.parse('http://127.0.0.1:8090');

    test('healthCheck, signInWithPassword, idempotent pushPlayEvents conflict upsert, pullPlayEvents, and user_settings', () async {
      var patchCalled = false;
      var settingsUpdated = false;
      var closeCount = 0;
      final validJwt =
          '${base64Url.encode(utf8.encode('{"alg":"HS256","typ":"JWT"}'))}.'
          '${base64Url.encode(utf8.encode('{"exp":4102444800}'))}.sig';

      final mockInner = MockClient((request) async {
        final path = request.url.path;

        if (path == '/api/health' && request.method == 'GET') {
          return http.Response(
            jsonEncode({'code': 200, 'message': 'API is healthy.'}),
            200,
            headers: {'content-type': 'application/json'},
          );
        }

        if (path == '/api/collections/users/auth-with-password' &&
            request.method == 'POST') {
          final body = jsonDecode(request.body) as Map<String, dynamic>;
          expect(body['identity'], fixtureEmail);
          expect(body['password'], 'pw123');
          return http.Response(
            jsonEncode({
              'token': validJwt,
              'record': {
                'id': 'usr_abc123',
                'collectionId': '_pb_users_auth_',
                'collectionName': 'users',
                'email': fixtureEmail,
              },
            }),
            200,
            headers: {'content-type': 'application/json'},
          );
        }

        // Simulate duplicate client_id unique conflict on POST -> lookup -> PATCH.
        if (path == '/api/collections/play_events/records' &&
            request.method == 'POST') {
          return http.Response(
            jsonEncode({
              'status': 400,
              'message': 'Failed to create record.',
              'data': {
                'client_id': {
                  'code': 'validation_not_unique',
                  'message': 'Value must be unique.',
                },
              },
            }),
            400,
            headers: {'content-type': 'application/json'},
          );
        }

        if (path == '/api/collections/play_events/records' &&
            request.method == 'GET') {
          final filter = request.url.queryParameters['filter'] ?? '';
          if (filter.contains('client_id =')) {
            return http.Response(
              jsonEncode({
                'page': 1,
                'perPage': 1,
                'totalItems': 1,
                'totalPages': 1,
                'items': [
                  {
                    'id': 'pb_existing_rec',
                    'client_id': '01900000000070008000000000000001',
                    'updated_at_ms': 1000,
                  },
                ],
              }),
              200,
              headers: {'content-type': 'application/json'},
            );
          }
          return http.Response(
            jsonEncode({
              'page': 1,
              'perPage': 100,
              'totalItems': 1,
              'totalPages': 1,
              'items': [
                {
                  'id': 'pb_rec_2',
                  'user': 'usr_abc123',
                  'client_id': '01900000000070008000000000000002',
                  'video_id': 'vid_remote_1',
                  'title_snapshot': 'Remote Song',
                  'artist_snapshot': 'Remote Artist',
                  'started_at_ms': 10000,
                  'ended_at_ms': 70000,
                  'active_ms': 60000,
                  'track_duration_ms': 180000,
                  'source': 'radio',
                  'offline': false,
                  'outcome': 'completed',
                  'device_id': 'dev_other',
                  'app_version': '1.0.0',
                  'created_at_ms': 10000,
                  'updated_at_ms': 70000,
                  'updated': '2026-12-11 10:00:00.000Z',
                },
              ],
            }),
            200,
            headers: {'content-type': 'application/json'},
          );
        }

        if (path == '/api/collections/play_events/records/pb_existing_rec' &&
            request.method == 'PATCH') {
          patchCalled = true;
          return http.Response(
            jsonEncode({'id': 'pb_existing_rec'}),
            200,
            headers: {'content-type': 'application/json'},
          );
        }

        if (path == '/api/collections/user_settings/records' &&
            request.method == 'GET') {
          return http.Response(
            jsonEncode({
              'page': 1,
              'perPage': 1,
              'totalItems': 1,
              'totalPages': 1,
              'items': [
                {
                  'id': 'pb_set_1',
                  'user': 'usr_abc123',
                  'device_id': 'dev_a',
                  'updated_at_ms': 5000,
                  'settings_json': {'loudnessNormalizationEnabled': true},
                  'updated': '2026-12-11 09:00:00.000Z',
                },
              ],
            }),
            200,
            headers: {'content-type': 'application/json'},
          );
        }

        if (path == '/api/collections/user_settings/records/pb_set_1' &&
            request.method == 'PATCH') {
          settingsUpdated = true;
          final body = jsonDecode(request.body) as Map<String, dynamic>;
          return http.Response(
            jsonEncode({
              'id': 'pb_set_1',
              'user': 'usr_abc123',
              'device_id': body['device_id'],
              'updated_at_ms': body['updated_at_ms'],
              'settings_json': body['settings_json'],
              'updated': '2026-12-11 11:00:00.000Z',
            }),
            200,
            headers: {'content-type': 'application/json'},
          );
        }

        return http.Response('{"message":"not found"}', 404);
      });

      final trackingClient = _CloseTrackingClient(
        mockInner,
        onClose: () => closeCount++,
      );
      final transport = PocketBaseSyncTransport(
        sharedHttpClient: trackingClient,
      );

      final health = await transport.healthCheck(baseUrl);
      expect(health.ok, isTrue);

      final session = await transport.signInWithPassword(
        baseUrl,
        fixtureEmail,
        'pw123',
      );
      expect(session.userId, 'usr_abc123');
      expect(session.token, validJwt);

      final ack = await transport.pushPlayEvents(
        baseUrl: baseUrl,
        token: session.token,
        userId: session.userId,
        events: const [
          RemotePlayEvent(
            clientId: '01900000000070008000000000000001',
            videoId: 'vid_dup',
            titleSnapshot: 'Dup Song',
            startedAtMs: 500,
            endedAtMs: 2500,
            activeMs: 2000,
            source: AnalyticsSource.home,
            offline: false,
            outcome: PlayEventOutcome.completed,
            deviceId: 'dev_a',
            appVersion: '1.0.0',
            createdAtMs: 500,
            updatedAtMs: 2500,
          ),
        ],
      );
      expect(ack, ['01900000000070008000000000000001']);
      expect(patchCalled, isTrue);

      final pulled = await transport.pullPlayEvents(
        baseUrl: baseUrl,
        token: session.token,
      );
      expect(pulled.items, hasLength(1));
      expect(pulled.items.single.videoId, 'vid_remote_1');

      final existingSettings = await transport.getSettingsRecord(
        baseUrl: baseUrl,
        token: session.token,
        userId: session.userId,
      );
      expect(existingSettings?.recordId, 'pb_set_1');

      final updatedSettings = await transport.upsertSettingsRecord(
        baseUrl: baseUrl,
        token: session.token,
        userId: session.userId,
        record: const RemoteSettingsRecord(
          deviceId: 'dev_b',
          updatedAtMs: 9000,
          settingsJson: {'loudnessNormalizationEnabled': false},
        ),
      );
      expect(settingsUpdated, isTrue);
      expect(updatedSettings.updatedAtMs, 9000);

      // Shared caller-owned client must NEVER be closed by PocketBase requests.
      expect(closeCount, 0);
    });

    test('maps HTTP 401 to auth error and HTTP 500 to network error', () async {
      final authClient = MockClient(
        (_) async => http.Response(
          jsonEncode({'status': 401, 'message': 'Invalid token'}),
          401,
          headers: {'content-type': 'application/json'},
        ),
      );
      final authTransport = PocketBaseSyncTransport(
        sharedHttpClient: authClient,
      );

      await expectLater(
        () => authTransport.pullPlayEvents(baseUrl: baseUrl, token: 'expired'),
        throwsA(
          isA<SyncTransportException>()
              .having((e) => e.isAuthError, 'isAuthError', isTrue)
              .having((e) => e.statusCode, 'statusCode', 401),
        ),
      );

      final errClient = MockClient(
        (_) async => http.Response(
          jsonEncode({'status': 503, 'message': 'Service Unavailable'}),
          503,
          headers: {'content-type': 'application/json'},
        ),
      );
      final errTransport = PocketBaseSyncTransport(sharedHttpClient: errClient);

      await expectLater(
        () => errTransport.healthCheck(baseUrl),
        throwsA(
          isA<SyncTransportException>()
              .having((e) => e.isNetworkError, 'isNetworkError', isTrue)
              .having((e) => e.statusCode, 'statusCode', 503),
        ),
      );
    });
  });
}

final class _CloseTrackingClient extends http.BaseClient {
  _CloseTrackingClient(this._inner, {required this.onClose});

  final http.Client _inner;
  final void Function() onClose;

  @override
  Future<http.StreamedResponse> send(http.BaseRequest request) =>
      _inner.send(request);

  @override
  void close() {
    onClose();
    _inner.close();
  }
}
