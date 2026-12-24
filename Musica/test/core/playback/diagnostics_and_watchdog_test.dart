import 'dart:async';
import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:ytmusic_client/core/config/app_config.dart';
import 'package:ytmusic_client/core/config/client_identity.dart';
import 'package:ytmusic_client/core/innertube/auth.dart';
import 'package:ytmusic_client/core/innertube/innertube_client.dart';
import 'package:ytmusic_client/core/innertube/playback_reporter.dart';
import 'package:ytmusic_client/core/innertube/player_adapter.dart';
import 'package:ytmusic_client/core/playback/diagnostics_formatter.dart';
import 'package:ytmusic_client/core/playback/queue_source.dart';
import 'package:ytmusic_client/state/models/models.dart';
import 'package:ytmusic_client/state/playback_state.dart';

import '../../helpers/fake_audio_engine.dart';

Map<String, dynamic> _playerResponseJson({
  String url = 'https://rr1---sn-test.googlevideo.com/videoplayback?itag=251&c=VISIONOS&sig=SECRET',
  int contentLength = 1200000,
}) {
  return {
    'playabilityStatus': {'status': 'OK'},
    'streamingData': {
      'expiresInSeconds': '21540',
      'adaptiveFormats': [
        {
          'itag': 251,
          'url': url,
          'mimeType': 'audio/webm; codecs="opus"',
          'bitrate': 142000,
          'audioSampleRate': '48000',
          'audioChannels': 2,
          'contentLength': '$contentLength',
        },
      ],
    },
  };
}

void main() {
  group('Diagnostics sanitizer & report formatter', () {
    test('redacts cookies, tokens, emails, googlevideo signatures, and local user paths', () {
      const raw =
          r'Error at C:\Users\alice\AppData\Local\Sona for alice@example.com '
          'Cookie: SAPISID=supersecret123 Authorization: SAPISIDHASH_abc '
          'https://rr2---sn-abc.googlevideo.com/videoplayback?itag=251&c=VISIONOS&sig=TOPSECRET&ip=1.2.3.4';

      final safe = sanitizeDiagnosticLine(raw);
      expect(safe, isNot(contains('alice')));
      expect(safe, isNot(contains('supersecret123')));
      expect(safe, isNot(contains('SAPISIDHASH_abc')));
      expect(safe, isNot(contains('TOPSECRET')));
      expect(safe, contains('<user-dir>'));
      expect(safe, contains('<redacted-email>'));
      expect(
        safe,
        contains(
          'https://rr2---sn-abc.googlevideo.com/videoplayback?itag=251&c=VISIONOS&...',
        ),
      );
    });

    test('summarizeDownloadFailure classifies common failure causes cleanly', () {
      expect(
        summarizeDownloadFailure('InnerTubeAuthException: AUTH_REQUIRED'),
        'Sign in required',
      );
      expect(
        summarizeDownloadFailure('TimeoutException after 0:00:08'),
        'Network timeout',
      );
      expect(
        summarizeDownloadFailure(
          'No direct downloadable audio format available (HLS-only streams)',
        ),
        'HLS-only stream (not downloadable)',
      );
      expect(
        summarizeDownloadFailure(
          'No reachable audio stream across player clients: ALL_CLIENTS_FAILED',
        ),
        'Stream unavailable or blocked',
      );
      expect(
        summarizeDownloadFailure('HTTP 403 forbidden'),
        'Access blocked (HTTP 403)',
      );
    });

    test(
      'buildDiagnosticReport formats sanitized summary and recent events',
      () {
        final report = buildDiagnosticReport(
          timestampUtc: DateTime.utc(2026, 12, 23, 20, 0),
          appVersion: '1.1.0',
          osVersion: 'Windows 11',
          isAuthenticated: true,
          accountCount: 1,
          audioDeviceId: 'auto',
          audioDeviceCount: 2,
          engineInstanceId: 1,
          playbackPhase: 'buffering',
          resolvedByClient: 'VISIONOS',
          activeVideoId: 'vid_diag_01',
          position: Duration.zero,
          duration: const Duration(minutes: 3, seconds: 19),
          bufferedPosition: Duration.zero,
          lastError: 'Stream timed out for bob@example.com',
          failedDownloads: const [
            'vid_diag_01: Network timeout (C:\\Users\\bob\\dl)',
          ],
          recentLogs: const ['[probe] VISIONOS itag=251 -> HTTP 206'],
        );

        expect(report, contains('Sona Diagnostics Report'));
        expect(report, contains('App Version: 1.1.0'));
        expect(
          report,
          contains(
            'Playback: phase=buffering | client=VISIONOS | pos=0:00/3:19 | buffered=0:00',
          ),
        );
        expect(report, contains('Failed Downloads: 1'));
        expect(report, isNot(contains('bob')));
        expect(report, contains('[probe] VISIONOS itag=251 -> HTTP 206'));
      },
    );
  });

  group('PlayerAdapter bounded-range timeout fallback', () {
    test('falls back to bounded bytes=0-65535 when unbounded bytes=0- times out while keeping mid-file check', () async {
      final seenRanges = <String?>[];
      final mockHttp = MockClient((req) async {
        if (req.url.path.endsWith('/player')) {
          return http.Response(
            jsonEncode(_playerResponseJson()),
            200,
            headers: {'content-type': 'application/json'},
          );
        }
        final range = req.headers['Range'];
        seenRanges.add(range);
        if (range == 'bytes=0-') {
          throw TimeoutException('Proxy/antivirus buffered unbounded range');
        }
        return http.Response('', 206);
      });

      final store = InMemoryCredentialStore();
      final auth = SapisidHashAuth(store: store);
      final client = InnerTubeClient(
        httpClient: mockHttp,
        config: AppConfig(
          playerIdentities: const [ClientIdentities.visionOs],
          verifyStreamReachability: true,
          bootstrapVisitorData: false,
        ),
        auth: auth,
        credentialStore: store,
      );
      final adapter = PlayerAdapter(client);

      final info = await adapter.resolveStream('vid_timeout_fb');
      expect(info.resolvedByClient, 'VISIONOS');
      expect(seenRanges, contains('bytes=0-'));
      expect(seenRanges, contains(PlayerAdapter.boundedStartProbeRange));
      expect(seenRanges, contains(PlayerAdapter.midFileProbeRange));
      expect(
        info.resolutionLogs.any((l) => l.contains('timeout fallback')),
        isTrue,
      );
    });
  });

  group('PlaybackState buffering stall watchdog', () {
    PlaybackState createState({
      required FakeAudioEngine engine,
      required MockClient httpClient,
      Duration stallTimeout = const Duration(milliseconds: 90),
    }) {
      final store = InMemoryCredentialStore();
      final auth = SapisidHashAuth(store: store);
      final config = AppConfig(
        playerIdentities: const [ClientIdentities.visionOs],
        verifyStreamReachability: false,
        bootstrapVisitorData: false,
      );
      final client = InnerTubeClient(
        httpClient: httpClient,
        config: config,
        auth: auth,
        credentialStore: store,
      );
      final adapter = PlayerAdapter(client);
      final queueSource = QueueSource(playerAdapter: adapter);
      final reporter = PlaybackReporter(
        httpClient: httpClient,
        auth: auth,
        config: config,
        isEnabled: () => false,
      );
      return PlaybackState(
        engine: engine,
        queueSource: queueSource,
        reporter: reporter,
        config: config,
        bufferingStallTimeout: stallTimeout,
      );
    }

    test('refreshes stream on first 0s-buffered stall and surfaces PlaybackPhase.error on persistent stall', () async {
      var playerCalls = 0;
      final mockHttp = MockClient((req) async {
        if (req.url.path.endsWith('/player')) {
          playerCalls++;
          return http.Response(
            jsonEncode(_playerResponseJson()),
            200,
            headers: {'content-type': 'application/json'},
          );
        }
        return http.Response('', 206);
      });
      final engine = FakeAudioEngine();
      final state = createState(engine: engine, httpClient: mockHttp);
      addTearDown(state.dispose);

      const track = Track(
        videoId: 'vid_stall_net',
        title: 'Stalled Network Track',
        duration: Duration(minutes: 3),
      );
      await state.play(track, origin: QueueOrigin.search);
      expect(playerCalls, 1);

      // Simulate mpv stuck in buffering with 0s buffered.
      engine.emitBuffering(true);
      await Future<void>.delayed(const Duration(milliseconds: 140));

      // First stall triggers force-refresh stream resolution.
      expect(playerCalls, 2);
      expect(
        state.snapshot.diagnosticLogs.any(
          (l) => l.contains('force-refreshing stream'),
        ),
        isTrue,
      );

      // Simulate the reopened stream also stalling in buffering with 0s buffered
      // -> cleanly transitions to PlaybackPhase.error instead of spinning forever.
      engine.emitBuffering(true);
      await Future<void>.delayed(const Duration(milliseconds: 150));
      expect(state.snapshot.phase, PlaybackPhase.error);
      expect(
        state.snapshot.lastFailure?.userMessage,
        contains('Stream timed out while buffering'),
      );
    });

    test('reloads audio engine when buffering stalls with buffered bytes already present (WASAPI hang)', () async {
      final mockHttp = MockClient((req) async {
        if (req.url.path.endsWith('/player')) {
          return http.Response(
            jsonEncode(_playerResponseJson()),
            200,
            headers: {'content-type': 'application/json'},
          );
        }
        return http.Response('', 206);
      });
      final engine = FakeAudioEngine();
      final state = createState(engine: engine, httpClient: mockHttp);
      addTearDown(state.dispose);

      const track = Track(
        videoId: 'vid_stall_ao',
        title: 'Stalled WASAPI Track',
        duration: Duration(minutes: 3),
      );
      await state.play(track, origin: QueueOrigin.search);
      final initialInstance = engine.instanceId;

      engine.emitBuffered(const Duration(seconds: 12));
      engine.emitBuffering(true);
      await Future<void>.delayed(const Duration(milliseconds: 140));

      expect(engine.instanceId, greaterThan(initialInstance));
      expect(
        state.snapshot.diagnosticLogs.any(
          (l) => l.contains('reloading audio engine'),
        ),
        isTrue,
      );
    });

    test('cancels watchdog when position advances normally', () async {
      var playerCalls = 0;
      final mockHttp = MockClient((req) async {
        if (req.url.path.endsWith('/player')) {
          playerCalls++;
          return http.Response(
            jsonEncode(_playerResponseJson()),
            200,
            headers: {'content-type': 'application/json'},
          );
        }
        return http.Response('', 206);
      });
      final engine = FakeAudioEngine();
      final state = createState(
        engine: engine,
        httpClient: mockHttp,
        stallTimeout: const Duration(milliseconds: 120),
      );
      addTearDown(state.dispose);

      const track = Track(
        videoId: 'vid_ok_01',
        title: 'Healthy Track',
        duration: Duration(minutes: 3),
      );
      await state.play(track, origin: QueueOrigin.search);
      engine.emitBuffering(true);
      await Future<void>.delayed(const Duration(milliseconds: 50));
      engine.emitPosition(const Duration(seconds: 1));
      engine.emitBuffering(false);
      await Future<void>.delayed(const Duration(milliseconds: 120));

      expect(playerCalls, 1);
      expect(state.snapshot.phase, PlaybackPhase.playing);
    });
  });
}
