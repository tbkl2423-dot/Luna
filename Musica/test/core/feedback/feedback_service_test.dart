import 'dart:convert';
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:ytmusic_client/core/config/settings_store.dart';
import 'package:ytmusic_client/core/feedback/feedback_config.dart';
import 'package:ytmusic_client/core/feedback/feedback_models.dart';
import 'package:ytmusic_client/core/feedback/feedback_service.dart';
import 'package:ytmusic_client/state/commands.dart';
import 'package:ytmusic_client/state/feedback_state.dart';

void main() {
  group('detectFeedbackOsVersion', () {
    test('detects Windows 11 and Windows 10 cleanly from build numbers', () {
      expect(
        detectFeedbackOsVersion(
          operatingSystem: 'windows',
          operatingSystemVersion: '"Windows 10 Pro" 10.0 (Build 22631)',
        ),
        'Windows 11',
      );
      expect(
        detectFeedbackOsVersion(
          operatingSystem: 'windows',
          operatingSystemVersion: '10.0.22631',
        ),
        'Windows 11',
      );
      expect(
        detectFeedbackOsVersion(
          operatingSystem: 'windows',
          operatingSystemVersion: '10.0.19045',
        ),
        'Windows 10',
      );
    });
  });

  group('HttpFeedbackService', () {
    test(
      'sends expected headers and strictly scoped JSON payload over HTTPS',
      () async {
        http.Request? captured;
        final client = MockClient((req) async {
          captured = req;
          return http.Response('{"ok":true}', 200);
        });
        addTearDown(client.close);

        final service = HttpFeedbackService(
          client: client,
          endpoint: 'https://sona-feedback.example.workers.dev/feedback',
        );

        await service.submit(
          const FeedbackPayload(
            type: FeedbackType.suggestion,
            message: '  Add keyboard shortcut for lyrics view.  ',
            contact: '  @sona_user  ',
            appVersion: '1.0.0',
            osVersion: 'Windows 11',
          ),
        );

        expect(captured, isNotNull);
        expect(captured!.method, 'POST');
        expect(
          captured!.url.toString(),
          'https://sona-feedback.example.workers.dev/feedback',
        );
        expect(
          captured!.headers[kFeedbackClientHeaderName],
          kFeedbackClientHeaderValue,
        );
        expect(captured!.headers['content-type'], contains('application/json'));

        final body = jsonDecode(captured!.body) as Map<String, dynamic>;
        expect(body, {
          'type': 'suggestion',
          'message': 'Add keyboard shortcut for lyrics view.',
          'contact': '@sona_user',
          'appVersion': '1.0.0',
          'osVersion': 'Windows 11',
        });
        expect(body.containsKey('cookie'), isFalse);
        expect(body.containsKey('account'), isFalse);

        await service.submit(
          const FeedbackPayload(
            type: FeedbackType.feature,
            message: 'Please add crossfade support between queued songs.',
            appVersion: '1.0.0',
            osVersion: 'Windows 11',
          ),
        );
        final featureBody = jsonDecode(captured!.body) as Map<String, dynamic>;
        expect(featureBody['type'], 'feature');
      },
    );

    test(
      'rejects non-HTTPS endpoints and maps network/server failures',
      () async {
        final httpClient = MockClient((_) async => http.Response('{}', 200));
        addTearDown(httpClient.close);

        final insecure = HttpFeedbackService(
          client: httpClient,
          endpoint: 'http://sona-feedback.example.workers.dev/feedback',
        );
        expect(insecure.isConfigured, isFalse);
        await expectLater(
          () => insecure.submit(
            const FeedbackPayload(
              type: FeedbackType.bug,
              message: 'Valid length bug report text.',
              appVersion: '1.0.0',
              osVersion: 'Windows 11',
            ),
          ),
          throwsA(
            isA<FeedbackException>().having(
              (e) => e.code,
              'code',
              FeedbackErrorCode.notConfigured,
            ),
          ),
        );

        final failingClient = MockClient(
          (_) async => throw const SocketException('offline'),
        );
        addTearDown(failingClient.close);
        final netService = HttpFeedbackService(
          client: failingClient,
          endpoint: 'https://sona-feedback.example.workers.dev/feedback',
        );
        await expectLater(
          () => netService.submit(
            const FeedbackPayload(
              type: FeedbackType.other,
              message: 'Valid length feedback message.',
              appVersion: '1.0.0',
              osVersion: 'Windows 11',
            ),
          ),
          throwsA(
            isA<FeedbackException>().having(
              (e) => e.code,
              'code',
              FeedbackErrorCode.network,
            ),
          ),
        );
      },
    );
  });

  group('FeedbackState persistent 30-minute cooldown', () {
    test(
      'persists cooldown across restarts and unlocks after 30 minutes',
      () async {
        var now = DateTime.utc(2026, 12, 21, 12, 0);
        final store = InMemorySettingsStore();
        final sent = <FeedbackPayload>[];
        final fakeService = _RecordingFeedbackService(sent);

        final first = FeedbackState(
          service: fakeService,
          settingsStore: store,
          now: () => now,
          appVersion: '1.0.0',
          osVersion: 'Windows 11',
        );
        addTearDown(first.dispose);
        await first.restore();
        expect(first.isOnCooldown, isFalse);

        final ok = await first.submit(
          type: FeedbackType.bug,
          message: 'Playback skips when unplugging headphones.',
        );
        expect(ok.ok, isTrue);
        expect(sent, hasLength(1));
        expect(first.isOnCooldown, isTrue);
        expect(first.remainingCooldownMinutes(), 30);

        // Simulate app restart 12 minutes later: cooldown remains enforced.
        now = now.add(const Duration(minutes: 12));
        final restarted = FeedbackState(
          service: fakeService,
          settingsStore: store,
          now: () => now,
          appVersion: '1.0.0',
          osVersion: 'Windows 11',
        );
        addTearDown(restarted.dispose);
        await restarted.restore();
        expect(restarted.isOnCooldown, isTrue);
        expect(restarted.remainingCooldownMinutes(), 18);

        final blocked = await restarted.submit(
          type: FeedbackType.suggestion,
          message: 'Trying to submit again too soon.',
        );
        expect(blocked, isA<CommandFailure>());
        expect(sent, hasLength(1));

        // Advance past 30 minutes -> submission succeeds again.
        now = now.add(const Duration(minutes: 19));
        expect(restarted.isOnCooldown, isFalse);
        expect(restarted.remainingCooldownMinutes(), 0);
        final okAgain = await restarted.submit(
          type: FeedbackType.suggestion,
          message: 'Now submitting after cooldown elapsed.',
        );
        expect(okAgain.ok, isTrue);
        expect(sent, hasLength(2));
      },
    );

    test('does not start cooldown when network delivery fails', () async {
      final store = InMemorySettingsStore();
      final state = FeedbackState(
        service: _FailingFeedbackService(),
        settingsStore: store,
        appVersion: '1.0.0',
        osVersion: 'Windows 11',
      );
      addTearDown(state.dispose);

      final result = await state.submit(
        type: FeedbackType.bug,
        message: 'A valid bug report message for retry test.',
      );
      expect(result, isA<CommandFailure>());
      expect(state.isOnCooldown, isFalse);
    });
  });
}

final class _RecordingFeedbackService implements FeedbackService {
  _RecordingFeedbackService(this.recorded);

  final List<FeedbackPayload> recorded;

  @override
  bool get isConfigured => true;

  @override
  Future<void> submit(FeedbackPayload payload) async {
    recorded.add(payload);
  }
}

final class _FailingFeedbackService implements FeedbackService {
  @override
  bool get isConfigured => true;

  @override
  Future<void> submit(FeedbackPayload payload) async {
    throw const FeedbackException(
      FeedbackErrorCode.server,
      'The feedback service returned an error. Please try again later.',
      statusCode: 502,
    );
  }
}
