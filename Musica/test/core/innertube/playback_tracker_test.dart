import 'dart:async';
import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:ytmusic_client/core/config/app_config.dart';
import 'package:ytmusic_client/core/config/client_identity.dart';
import 'package:ytmusic_client/core/innertube/auth.dart';
import 'package:ytmusic_client/core/innertube/innertube_client.dart';
import 'package:ytmusic_client/core/innertube/models/models.dart';
import 'package:ytmusic_client/core/innertube/playback_tracker.dart';
import 'package:ytmusic_client/core/innertube/player_adapter.dart';

StreamInfo _streamWithTracking({
  StreamOrigin origin = StreamOrigin.stream,
  String cpn = 'AbCdEfGhIjKlMnOp',
  bool authenticated = false,
  String? playbackUrl =
      'https://s.youtube.com/api/stats/playback?cl=111&ei=abc',
  String? watchtimeUrl =
      'https://s.youtube.com/api/stats/watchtime?cl=111&ei=abc',
}) {
  return StreamInfo(
    videoId: 'vid_hist_01',
    audioFormats: const [
      AudioFormat(
        itag: 251,
        mime: 'audio/webm; codecs="opus"',
        codec: 'opus',
        bitrate: 140000,
        sampleRate: 48000,
        channels: 2,
        url: 'https://rr1.googlevideo.com/videoplayback?itag=251',
      ),
    ],
    loudness: const LoudnessInfo(trackLoudnessDb: -2.0),
    origin: origin,
    resolvedAt: DateTime.utc(2026, 12, 11, 10, 0),
    playbackTracking: playbackUrl == null && watchtimeUrl == null
        ? null
        : PlaybackTrackingInfo(
            cpn: cpn,
            videostatsPlaybackUrl: playbackUrl,
            videostatsWatchtimeUrl: watchtimeUrl,
            authenticated: authenticated,
          ),
  );
}

void main() {
  group('PlayerAdapter playbackTracking extraction & PlaybackTracker URIs', () {
    test('PlayerAdapter.parsePlayerResponse extracts videostatsPlaybackUrl and videostatsWatchtimeUrl', () {
      final json = <String, dynamic>{
        'playabilityStatus': {'status': 'OK'},
        'streamingData': {
          'expiresInSeconds': '21540',
          'adaptiveFormats': [
            {
              'itag': 251,
              'url': 'https://rr1.googlevideo.com/videoplayback?itag=251',
              'mimeType': 'audio/webm; codecs="opus"',
              'bitrate': 142000,
              'audioSampleRate': '48000',
              'audioChannels': 2,
            },
          ],
        },
        'playbackTracking': {
          'videostatsPlaybackUrl': {
            'baseUrl': 'https://s.youtube.com/api/stats/playback?cl=99',
          },
          'videostatsWatchtimeUrl': {
            'baseUrl': 'https://s.youtube.com/api/stats/watchtime?cl=99',
          },
        },
      };

      final info = PlayerAdapter.parsePlayerResponse(
        json,
        requestedVideoId: 'vid_hist_01',
        cpn: 'AbCdEfGhIjKlMnOp',
        resolvedAt: DateTime.utc(2026, 12, 11, 10, 0),
      );

      expect(info.playbackTracking, isNotNull);
      expect(
        info.playbackTracking!.videostatsPlaybackUrl,
        'https://s.youtube.com/api/stats/playback?cl=99',
      );
      expect(
        info.playbackTracking!.videostatsWatchtimeUrl,
        'https://s.youtube.com/api/stats/watchtime?cl=99',
      );
    });

    test('buildStartPingUri and buildWatchtimePingUri include required YouTube query params', () {
      final startUri = PlaybackTracker.buildStartPingUri(
        baseUrl: 'https://s.youtube.com/api/stats/playback?cl=99',
        cpn: 'AbCdEfGhIjKlMnOp',
        videoId: 'vid_hist_01',
        trackDuration: const Duration(minutes: 3, seconds: 20),
        currentPosition: const Duration(seconds: 3),
        clientName: 'WEB_REMIX',
        clientVersion: '1.20261208.11.00',
      );
      expect(startUri, isNotNull);
      expect(startUri!.queryParameters['ver'], '2');
      expect(startUri.queryParameters['cpn'], 'AbCdEfGhIjKlMnOp');
      expect(startUri.queryParameters['c'], 'WEB_REMIX');
      expect(startUri.queryParameters['cver'], '1.20261208.11.00');
      expect(startUri.queryParameters['el'], 'detailpage');
      expect(startUri.queryParameters['len'], '200');
      expect(startUri.queryParameters['cmt'], '3');

      final watchUri = PlaybackTracker.buildWatchtimePingUri(
        baseUrl: 'https://s.youtube.com/api/stats/watchtime?cl=99',
        cpn: 'AbCdEfGhIjKlMnOp',
        videoId: 'vid_hist_01',
        trackDuration: const Duration(minutes: 3, seconds: 20),
        segmentStart: const Duration(seconds: 0),
        segmentEnd: const Duration(seconds: 30),
        currentPosition: const Duration(seconds: 30),
        realTimeElapsed: const Duration(seconds: 31),
        isFinal: true,
        state: 'paused',
        clientName: 'WEB_REMIX',
        clientVersion: '1.20261208.11.00',
      );
      expect(watchUri, isNotNull);
      expect(watchUri!.queryParameters['ver'], '2');
      expect(watchUri.queryParameters['cpn'], 'AbCdEfGhIjKlMnOp');
      expect(watchUri.queryParameters['st'], '0');
      expect(watchUri.queryParameters['et'], '30');
      expect(watchUri.queryParameters['cmt'], '30');
      expect(watchUri.queryParameters['len'], '200');
      expect(watchUri.queryParameters['state'], 'paused');
      expect(watchUri.queryParameters['final'], '1');
    });
  });

  group('PlaybackTracker lifecycle & guardrails', () {
    const track = Track(
      videoId: 'vid_hist_01',
      title: 'Test Song',
      duration: Duration(minutes: 3),
    );

    test('emits start ping once at >= 3s, watchtime at 30s and +40s, and final=1 on finishSession', () async {
      final requests = <http.Request>[];
      final mockHttp = MockClient((req) async {
        requests.add(req);
        return http.Response('', 204);
      });

      final auth = SapisidHashAuth(store: InMemoryCredentialStore());
      await auth.importCookieHeader('SAPISID=secret_val; SID=sid_val');

      var clock = DateTime.utc(2026, 12, 11, 10, 0, 0);
      final tracker = PlaybackTracker(
        httpClient: mockHttp,
        auth: auth,
        config: AppConfig(),
        isEnabled: () => true,
        now: () => clock,
      );

      tracker.startSession(track: track, streamInfo: _streamWithTracking());

      // 2s played -> below 3s threshold, zero pings.
      clock = clock.add(const Duration(seconds: 2));
      await tracker.onPositionTick(const Duration(seconds: 2), playing: true);
      expect(requests, isEmpty);

      // 4s played -> fires start ping ONCE.
      clock = clock.add(const Duration(seconds: 2));
      await tracker.onPositionTick(const Duration(seconds: 4), playing: true);
      expect(requests, hasLength(1));
      expect(requests.first.url.path, '/api/stats/playback');
      expect(
        requests.first.headers['Authorization'],
        startsWith('SAPISIDHASH'),
      );
      expect(requests.first.headers['Cookie'], contains('SAPISID=secret_val'));

      // Advance in 2s steps up to 30s -> triggers first watchtime ping, NO duplicate start ping.
      for (var sec = 6; sec <= 30; sec += 2) {
        clock = clock.add(const Duration(seconds: 2));
        await tracker.onPositionTick(Duration(seconds: sec), playing: true);
      }
      expect(tracker.startPingsSent, 1);
      expect(tracker.watchtimePingsSent, 1);
      expect(requests.last.url.path, '/api/stats/watchtime');
      expect(requests.last.url.queryParameters['st'], '0');
      expect(requests.last.url.queryParameters['et'], '30');
      expect(requests.last.url.queryParameters['final'], isNull);

      // Advance another 40s (to 70s) -> triggers periodic watchtime ping.
      for (var sec = 32; sec <= 70; sec += 2) {
        clock = clock.add(const Duration(seconds: 2));
        await tracker.onPositionTick(Duration(seconds: sec), playing: true);
      }
      expect(tracker.watchtimePingsSent, 2);
      expect(requests.last.url.queryParameters['st'], '30');
      expect(requests.last.url.queryParameters['et'], '70');

      // Advance 6s then finish -> triggers final=1 ping.
      for (var sec = 72; sec <= 76; sec += 2) {
        clock = clock.add(const Duration(seconds: 2));
        await tracker.onPositionTick(Duration(seconds: sec), playing: true);
      }
      await tracker.finishSession(const Duration(seconds: 76));
      expect(tracker.watchtimePingsSent, 3);
      expect(requests.last.url.queryParameters['final'], '1');
      expect(requests.last.url.queryParameters['st'], '70');
      expect(requests.last.url.queryParameters['et'], '76');
    });

    test('emits ZERO HTTP pings when disabled, anonymous, or playing an offline file', () async {
      final requests = <http.Request>[];
      final mockHttp = MockClient((req) async {
        requests.add(req);
        return http.Response('', 204);
      });

      // 1. Anonymous user -> zero pings
      final anonAuth = SapisidHashAuth(store: InMemoryCredentialStore());
      final anonTracker = PlaybackTracker(
        httpClient: mockHttp,
        auth: anonAuth,
        config: AppConfig(),
        isEnabled: () => true,
      );
      anonTracker.startSession(track: track, streamInfo: _streamWithTracking());
      for (var sec = 2; sec <= 34; sec += 2) {
        await anonTracker.onPositionTick(Duration(seconds: sec), playing: true);
      }
      await anonTracker.finishSession(const Duration(seconds: 34));
      expect(requests, isEmpty);

      // 2. Signed in, but reportYouTubeHistory == false -> zero pings
      final signedAuth = SapisidHashAuth(store: InMemoryCredentialStore());
      await signedAuth.importCookieHeader('SAPISID=secret_val; SID=sid_val');
      final disabledTracker = PlaybackTracker(
        httpClient: mockHttp,
        auth: signedAuth,
        config: AppConfig(),
        isEnabled: () => false,
      );
      disabledTracker.startSession(
        track: track,
        streamInfo: _streamWithTracking(),
      );
      for (var sec = 2; sec <= 34; sec += 2) {
        await disabledTracker.onPositionTick(
          Duration(seconds: sec),
          playing: true,
        );
      }
      await disabledTracker.finishSession(const Duration(seconds: 34));
      expect(requests, isEmpty);

      // 3. Offline downloaded file -> zero pings
      final offlineTracker = PlaybackTracker(
        httpClient: mockHttp,
        auth: signedAuth,
        config: AppConfig(),
        isEnabled: () => true,
      );
      offlineTracker.startSession(
        track: track,
        streamInfo: _streamWithTracking(origin: StreamOrigin.download),
      );
      for (var sec = 2; sec <= 34; sec += 2) {
        await offlineTracker.onPositionTick(
          Duration(seconds: sec),
          playing: true,
        );
      }
      await offlineTracker.finishSession(const Duration(seconds: 34));
      expect(requests, isEmpty);
    });

    test('rewrites s.youtube.com stats URLs to music.youtube.com and sends WEB_REMIX headers', () async {
      final requests = <http.Request>[];
      final mockHttp = MockClient((req) async {
        requests.add(req);
        return http.Response('', 204);
      });

      final auth = SapisidHashAuth(store: InMemoryCredentialStore());
      await auth.importCookieHeader('SAPISID=secret_val; SID=sid_val');

      final tracker = PlaybackTracker(
        httpClient: mockHttp,
        auth: auth,
        config: AppConfig(),
        isEnabled: () => true,
      );

      tracker.startSession(
        track: const Track(videoId: 'vid_hist_01', title: 'Zero Duration Song'),
        streamInfo: _streamWithTracking(authenticated: true),
      );
      tracker.updateTrackDuration(const Duration(minutes: 2, seconds: 30));

      await tracker.onPositionTick(const Duration(seconds: 4), playing: true);
      expect(requests, hasLength(1));
      expect(requests.first.url.host, 'music.youtube.com');
      expect(requests.first.url.path, '/api/stats/playback');
      expect(requests.first.url.queryParameters['ns'], 'yt');
      expect(requests.first.url.queryParameters['len'], '150');
      expect(requests.first.headers['X-YouTube-Client-Name'], '67');
      expect(
        requests.first.headers['X-YouTube-Client-Version'],
        ClientIdentities.webRemix.clientVersion,
      );
    });

    test('hydrates authenticated WEB_REMIX tracking instead of pinging anonymous VISIONOS URLs and refreshes on replay', () async {
      final requests = <http.Request>[];
      final mockHttp = MockClient((req) async {
        requests.add(req);
        return http.Response('', 204);
      });

      final auth = SapisidHashAuth(store: InMemoryCredentialStore());
      await auth.importCookieHeader('SAPISID=secret_val; SID=sid_val');

      final hydrationCompleter = Completer<PlaybackTrackingInfo?>();
      var fetchCount = 0;
      final tracker = PlaybackTracker(
        httpClient: mockHttp,
        auth: auth,
        config: AppConfig(),
        isEnabled: () => true,
        fetchAuthenticatedTracking: (videoId) async {
          fetchCount++;
          if (fetchCount == 1) {
            return hydrationCompleter.future;
          }
          return const PlaybackTrackingInfo(
            cpn: 'ReplayFreshCpn02',
            videostatsPlaybackUrl:
                'https://s.youtube.com/api/stats/playback?ei=auth_replay_02',
            videostatsWatchtimeUrl:
                'https://s.youtube.com/api/stats/watchtime?ei=auth_replay_02',
            authenticated: true,
          );
        },
      );

      // 1. Stream came from anonymous VISIONOS (authenticated == false).
      tracker.startSession(
        track: track,
        streamInfo: _streamWithTracking(
          cpn: 'AnonVisionOsCpn1',
          authenticated: false,
          playbackUrl:
              'https://s.youtube.com/api/stats/playback?ei=anon_visionos',
          watchtimeUrl:
              'https://s.youtube.com/api/stats/watchtime?ei=anon_visionos',
        ),
      );

      // Even after passing 3s, anonymous VISIONOS tracking must NEVER be pinged.
      await tracker.onPositionTick(const Duration(seconds: 4), playing: true);
      expect(requests, isEmpty);
      expect(fetchCount, 1);

      // Once authenticated WEB_REMIX tracking resolves, catch-up ping fires immediately.
      hydrationCompleter.complete(
        const PlaybackTrackingInfo(
          cpn: 'AuthWebRemixCpn1',
          videostatsPlaybackUrl:
              'https://s.youtube.com/api/stats/playback?ei=auth_web_remix_1',
          videostatsWatchtimeUrl:
              'https://s.youtube.com/api/stats/watchtime?ei=auth_web_remix_1',
          authenticated: true,
        ),
      );
      await Future<void>.delayed(Duration.zero);

      expect(requests, hasLength(1));
      expect(requests.first.url.host, 'music.youtube.com');
      expect(requests.first.url.queryParameters['ei'], 'auth_web_remix_1');
      expect(requests.first.url.queryParameters['cpn'], 'AuthWebRemixCpn1');

      // 2. Replaying a cached StreamInfo whose authenticated CPN was already used
      //    triggers a fresh authenticated WEB_REMIX tracking fetch.
      final cachedAuthStream = _streamWithTracking(
        cpn: 'AuthWebRemixCpn1',
        authenticated: true,
        playbackUrl:
            'https://s.youtube.com/api/stats/playback?ei=auth_web_remix_1',
        watchtimeUrl:
            'https://s.youtube.com/api/stats/watchtime?ei=auth_web_remix_1',
      );
      tracker.startSession(track: track, streamInfo: cachedAuthStream);
      await Future<void>.delayed(Duration.zero);
      await tracker.onPositionTick(const Duration(seconds: 4), playing: true);

      expect(fetchCount, 2);
      expect(requests, hasLength(2));
      expect(requests.last.url.queryParameters['ei'], 'auth_replay_02');
      expect(requests.last.url.queryParameters['cpn'], 'ReplayFreshCpn02');
    });

    test('PlayerAdapter.resolveStream preserves authenticated WEB_REMIX playbackTracking across VISIONOS fallback', () async {
      final store = InMemoryCredentialStore();
      final auth = SapisidHashAuth(store: store);
      await auth.importCookieHeader('SAPISID=secret_val; SID=sid_val');

      final mockHttp = MockClient((req) async {
        if (req.url.path.endsWith('/player')) {
          final body = jsonDecode(req.body) as Map<String, dynamic>;
          final clientName =
              ((body['context'] as Map<String, dynamic>)['client']
                  as Map<String, dynamic>)['clientName'];
          if (clientName == 'WEB_REMIX') {
            // Signed-in WEB_REMIX returns authenticated playbackTracking,
            // but ciphered-only audioFormats (no direct URL) -> forces fallback.
            return http.Response(
              jsonEncode({
                'playabilityStatus': {'status': 'OK'},
                'streamingData': {
                  'adaptiveFormats': [
                    {
                      'itag': 251,
                      'signatureCipher': 's=abc&sp=sig&url=https://example.com',
                      'mimeType': 'audio/webm; codecs="opus"',
                    },
                  ],
                },
                'playbackTracking': {
                  'videostatsPlaybackUrl': {
                    'baseUrl': 'https://s.youtube.com/api/stats/playback?ei=web_auth_ei',
                  },
                  'videostatsWatchtimeUrl': {
                    'baseUrl': 'https://s.youtube.com/api/stats/watchtime?ei=web_auth_ei',
                  },
                },
              }),
              200,
              headers: {'content-type': 'application/json'},
            );
          }
          // Anonymous VISIONOS fallback provides playable audio + anonymous tracking.
          return http.Response(
            jsonEncode({
              'playabilityStatus': {'status': 'OK'},
              'streamingData': {
                'expiresInSeconds': '21540',
                'adaptiveFormats': [
                  {
                    'itag': 251,
                    'url': 'https://rr1.googlevideo.com/videoplayback?itag=251',
                    'mimeType': 'audio/webm; codecs="opus"',
                    'bitrate': 142000,
                    'audioSampleRate': '48000',
                    'audioChannels': 2,
                  },
                ],
              },
              'playbackTracking': {
                'videostatsPlaybackUrl': {
                  'baseUrl': 'https://s.youtube.com/api/stats/playback?ei=visionos_anon_ei',
                },
                'videostatsWatchtimeUrl': {
                  'baseUrl': 'https://s.youtube.com/api/stats/watchtime?ei=visionos_anon_ei',
                },
              },
            }),
            200,
            headers: {'content-type': 'application/json'},
          );
        }
        return http.Response('', 206);
      });

      final client = InnerTubeClient(
        httpClient: mockHttp,
        config: AppConfig(
          playerIdentities: const [
            ClientIdentities.webRemix,
            ClientIdentities.visionOs,
          ],
          verifyStreamReachability: false,
          bootstrapVisitorData: false,
        ),
        auth: auth,
        credentialStore: store,
      );
      final adapter = PlayerAdapter(client);

      final info = await adapter.resolveStream('vid_hist_01');
      expect(info.resolvedByClient, 'VISIONOS');
      expect(info.playbackTracking, isNotNull);
      expect(info.playbackTracking!.authenticated, isTrue);
      expect(
        info.playbackTracking!.videostatsPlaybackUrl,
        contains('ei=web_auth_ei'),
      );
      expect(
        info.playbackTracking!.videostatsWatchtimeUrl,
        contains('ei=web_auth_ei'),
      );
    });
  });
}
