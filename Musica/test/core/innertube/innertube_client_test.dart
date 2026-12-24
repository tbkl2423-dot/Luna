import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:ytmusic_client/core/config/app_config.dart';
import 'package:ytmusic_client/core/config/client_identity.dart';
import 'package:ytmusic_client/core/innertube/auth.dart';
import 'package:ytmusic_client/core/innertube/innertube_client.dart';

void main() {
  group('InnerTubeClient', () {
    test('injects client headers, auth headers, and persists visitorData', () async {
      final store = InMemoryCredentialStore();
      final auth = SapisidHashAuth(
        store: store,
        now: () =>
            DateTime.fromMillisecondsSinceEpoch(1733850000000, isUtc: true),
      );
      await auth.importCookieHeader('SAPISID=secret_val; SID=sid1');

      final capturedRequests = <http.Request>[];
      final mockHttp = MockClient((request) async {
        capturedRequests.add(request);
        return http.Response(
          jsonEncode({
            'responseContext': {'visitorData': 'VISITOR_FROM_SERVER_1'},
            'ok': true,
          }),
          200,
        );
      });

      final client = InnerTubeClient(
        httpClient: mockHttp,
        config: AppConfig(),
        auth: auth,
        credentialStore: store,
        sleep: (_) async {},
      );

      final first = await client.post('browse', {'browseId': 'FEmusic_home'});
      expect(first['ok'], isTrue);
      expect(await store.readVisitorData(), 'VISITOR_FROM_SERVER_1');

      // Second request should automatically attach persisted X-Goog-Visitor-Id.
      await client.post('browse', {'browseId': 'FEmusic_home'});
      expect(capturedRequests, hasLength(2));

      final req1 = capturedRequests[0];
      expect(req1.url.path, '/youtubei/v1/browse');
      expect(req1.url.queryParameters['prettyPrint'], 'false');
      expect(
        req1.headers['X-YouTube-Client-Name'],
        ClientIdentities.webRemix.clientIdHeader,
      );
      expect(
        req1.headers['X-YouTube-Client-Version'],
        ClientIdentities.webRemix.clientVersion,
      );
      expect(
        req1.headers['Authorization'],
        startsWith('SAPISIDHASH 1733850000_'),
      );
      expect(req1.headers['Cookie'], contains('SAPISID=secret_val'));

      final req2 = capturedRequests[1];
      expect(req2.headers['X-Goog-Visitor-Id'], 'VISITOR_FROM_SERVER_1');
      final decodedBody2 = jsonDecode(req2.body) as Map<String, dynamic>;
      expect(
        ((decodedBody2['context'] as Map)['client'] as Map)['visitorData'],
        'VISITOR_FROM_SERVER_1',
      );
    });

    test('retries transient 5xx with bounded backoff and succeeds', () async {
      var attempts = 0;
      final recordedDelays = <Duration>[];
      final mockHttp = MockClient((request) async {
        attempts++;
        if (attempts < 3) {
          return http.Response('upstream error', 503);
        }
        return http.Response(jsonEncode({'recovered': true}), 200);
      });

      final store = InMemoryCredentialStore();
      final client = InnerTubeClient(
        httpClient: mockHttp,
        config: AppConfig(
          maxRetries: 3,
          initialRetryDelay: const Duration(milliseconds: 100),
        ),
        auth: SapisidHashAuth(store: store),
        credentialStore: store,
        sleep: (d) async => recordedDelays.add(d),
        randomDouble: () => 0.0,
      );

      final result = await client.post('browse', {'browseId': 'FEmusic_home'});
      expect(result['recovered'], isTrue);
      expect(attempts, 3);
      expect(recordedDelays, [
        const Duration(milliseconds: 100),
        const Duration(milliseconds: 200),
      ]);
    });

    test(
      'honors HTTP 429 Retry-After header and stops after maxRetries',
      () async {
        var attempts = 0;
        final recordedDelays = <Duration>[];
        final mockHttp = MockClient((request) async {
          attempts++;
          return http.Response(
            'rate limited',
            429,
            headers: {'retry-after': '4'},
          );
        });

        final store = InMemoryCredentialStore();
        final client = InnerTubeClient(
          httpClient: mockHttp,
          config: AppConfig(
            maxRetries: 2,
            maxRetryDelay: const Duration(seconds: 10),
          ),
          auth: SapisidHashAuth(store: store),
          credentialStore: store,
          sleep: (d) async => recordedDelays.add(d),
        );

        await expectLater(
          () => client.post('next', {'videoId': 'abc'}),
          throwsA(
            isA<InnerTubeNetworkException>()
                .having((e) => e.statusCode, 'statusCode', 429)
                .having(
                  (e) => e.retryAfter,
                  'retryAfter',
                  const Duration(seconds: 4),
                ),
          ),
        );
        expect(attempts, 3);
        expect(recordedDelays, [
          const Duration(seconds: 4),
          const Duration(seconds: 4),
        ]);
      },
    );

    test('maps HTTP 401 and 403 immediately to InnerTubeAuthException without retry', () async {
      for (final status in [401, 403]) {
        var attempts = 0;
        final mockHttp = MockClient((request) async {
          attempts++;
          return http.Response('unauthorized', status);
        });

        final store = InMemoryCredentialStore();
        final client = InnerTubeClient(
          httpClient: mockHttp,
          config: AppConfig(maxRetries: 3),
          auth: SapisidHashAuth(store: store),
          credentialStore: store,
          sleep: (_) async {},
        );

        await expectLater(
          () => client.post('browse', {'browseId': 'FEmusic_home'}),
          throwsA(
            isA<InnerTubeAuthException>().having(
              (e) => e.statusCode,
              'statusCode',
              status,
            ),
          ),
        );
        expect(attempts, 1);
      }
    });

    test('throws InnerTubeShapeException on non-JSON response', () async {
      final mockHttp = MockClient(
        (request) async => http.Response('<html>not json</html>', 200),
      );
      final store = InMemoryCredentialStore();
      final client = InnerTubeClient(
        httpClient: mockHttp,
        config: AppConfig(maxRetries: 1),
        auth: SapisidHashAuth(store: store),
        credentialStore: store,
        sleep: (_) async {},
      );

      await expectLater(
        () => client.post('browse', {'browseId': 'FEmusic_home'}),
        throwsA(isA<InnerTubeShapeException>()),
      );
    });
  });
}
