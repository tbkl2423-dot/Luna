import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:path/path.dart' as p;
import 'package:ytmusic_client/core/config/app_config.dart';
import 'package:ytmusic_client/core/config/client_identity.dart';
import 'package:ytmusic_client/core/config/settings_store.dart';
import 'package:ytmusic_client/core/innertube/auth.dart';
import 'package:ytmusic_client/core/innertube/innertube_client.dart';
import 'package:ytmusic_client/core/innertube/player_adapter.dart';
import 'package:ytmusic_client/core/storage/app_database.dart';
import 'package:ytmusic_client/core/storage/download_dao.dart';
import 'package:ytmusic_client/state/app_state.dart';
import 'package:ytmusic_client/state/commands.dart';
import 'package:ytmusic_client/state/models/models.dart';

import '../helpers/fake_audio_engine.dart';

Map<String, dynamic> _playerResponseJson(
  String videoId, {
  required String streamUrl,
  double loudnessDb = -2.4,
}) {
  return {
    'playabilityStatus': {'status': 'OK'},
    'videoDetails': {'videoId': videoId, 'title': 'Title $videoId'},
    'playerConfig': {
      'audioConfig': {'loudnessDb': loudnessDb},
    },
    'streamingData': {
      'expiresInSeconds': '21600',
      'adaptiveFormats': [
        {
          'itag': 251,
          'url': streamUrl,
          'mimeType': 'audio/webm; codecs="opus"',
          'bitrate': 142000,
          'audioSampleRate': '48000',
          'audioChannels': 2,
          'loudnessDb': loudnessDb,
        },
      ],
    },
    'playbackTracking': {
      'videostatsPlaybackUrl': {
        'baseUrl': 'https://s.youtube.com/api/stats/playback?docid=$videoId',
      },
      'videostatsWatchtimeUrl': {
        'baseUrl': 'https://s.youtube.com/api/stats/watchtime?docid=$videoId',
      },
    },
  };
}

Map<String, dynamic> _radioResponseJson(
  List<String> videoIds, {
  String? continuation,
  bool isContinuation = false,
}) {
  final panelItems = [
    for (final id in videoIds)
      {
        'playlistPanelVideoRenderer': {
          'videoId': id,
          'title': {
            'runs': [
              {'text': 'Track $id'},
            ],
          },
          'shortBylineText': {
            'runs': [
              {'text': 'Artist $id'},
            ],
          },
          'lengthText': {
            'runs': [
              {'text': '3:00'},
            ],
          },
        },
      },
  ];
  final conts = continuation != null
      ? [
          {
            'nextRadioContinuationData': {'continuation': continuation},
          },
        ]
      : const [];

  if (isContinuation) {
    return {
      'continuationContents': {
        'playlistPanelContinuation': {
          'contents': panelItems,
          'continuations': conts,
        },
      },
    };
  }
  return {
    'contents': {
      'singleColumnMusicWatchNextResultsRenderer': {
        'tabbedRenderer': {
          'watchNextTabbedResultsRenderer': {
            'tabs': [
              {
                'tabRenderer': {
                  'title': 'Up next',
                  'content': {
                    'musicQueueRenderer': {
                      'content': {
                        'playlistPanelRenderer': {
                          'contents': panelItems,
                          'continuations': conts,
                        },
                      },
                    },
                  },
                },
              },
            ],
          },
        },
      },
    },
  };
}

void main() {
  const jsonHeaders = {'content-type': 'application/json; charset=utf-8'};

  group('FFmpeg reconnects', () {
    late FakeAudioEngine engine;
    late AppState app;
    late int resolutions;
    Completer<void>? refresh;
    const track = Track(
      videoId: 'stream_a',
      title: 'Track A',
      duration: Duration(seconds: 162),
    );

    setUp(() async {
      engine = FakeAudioEngine();
      resolutions = 0;
      refresh = null;
      app = AppState(
        uiMode: UiMode.debug,
        config: AppConfig(playerIdentity: ClientIdentities.webRemix),
        credentialStore: InMemoryCredentialStore(),
        httpClient: MockClient((req) async {
          if (req.url.path.endsWith('/player')) {
            final id = jsonDecode(req.body)['videoId'] as String;
            final attempt = ++resolutions;
            if (attempt == 2) await refresh?.future;
            return http.Response(
              jsonEncode(
                _playerResponseJson(
                  id,
                  streamUrl:
                      'https://rr1.googlevideo.com/videoplayback?id=$id&attempt=$attempt',
                ),
              ),
              200,
              headers: jsonHeaders,
            );
          }
          return http.Response('', 206);
        }),
        audioEngine: engine,
      );
      addTearDown(app.dispose);
      await app.init();
      expect(
        (await app.playback.play(track, origin: QueueOrigin.radio)).ok,
        isTrue,
      );
      engine.emitPosition(const Duration(milliseconds: 25209));
      await Future<void>.delayed(Duration.zero);
    });

    test(
      'socket read/write pair does not interrupt buffered playback',
      () async {
        final phases = <PlaybackPhase>[];
        app.playback.addListener(() => phases.add(app.playback.snapshot.phase));
        for (final second in [25, 50, 75]) {
          engine.emitError('tcp: ffurl_read returned 0xffffd8ba');
          engine.emitLog(
            '[mpv:warn/ffmpeg] https: Will reconnect at 983040 in 0 second(s), error=I/O error.',
          );
          await Future<void>.delayed(Duration.zero);
          engine.emitError('tcp: ffurl_write returned 0xffffd8ba');
          engine.emitPosition(Duration(seconds: second + 1));
          await Future<void>.delayed(Duration.zero);
        }
        expect(phases, isNot(contains(PlaybackPhase.error)));
        expect(app.playback.snapshot.phase, PlaybackPhase.playing);
        expect(app.playback.snapshot.position, const Duration(seconds: 76));
        expect(engine.pauseCalls, 0);
        expect(engine.openedUris, hasLength(1));
        expect(resolutions, 1);
      },
    );

    test('terminal errors after socket noise publish one failure', () async {
      engine.emitError('tcp: ffurl_read returned 0xffffd8ba');
      engine.emitError('Failed to open stream URL');
      engine.emitError('Error opening file');
      await Future<void>.delayed(Duration.zero);
      final failed = app.playback.snapshot;
      expect(failed.phase, PlaybackPhase.error);
      expect(failed.lastFailure, isA<EngineFailure>());
      engine.emitError('Error opening file');
      await Future<void>.delayed(Duration.zero);
      expect(app.playback.snapshot.lastFailure, same(failed.lastFailure));
      expect(engine.pauseCalls, 1);
    });

    test('a delayed HTTP refresh cannot restart the previous track', () async {
      refresh = Completer<void>();
      engine.emitError('HTTP error 403 Forbidden');
      engine.emitError('Failed to open stream');
      await Future<void>.delayed(Duration.zero);
      expect(resolutions, 2);
      expect(engine.pauseCalls, 0);
      await app.playback.play(
        const Track(videoId: 'stream_b', title: 'Track B'),
        origin: QueueOrigin.radio,
      );
      refresh!.complete();
      await Future<void>.delayed(Duration.zero);
      expect(engine.openedUris, hasLength(2));
      expect(engine.openedUris.last.queryParameters['id'], 'stream_b');
      expect(app.playback.snapshot.phase, PlaybackPhase.playing);
    });
  });

  test('plays, pauses, seeks, and re-applies lavfi EQ + loudness af live with persistence', () async {
    final engine = FakeAudioEngine();
    final settingsStore = InMemorySettingsStore();
    final mockHttp = MockClient((req) async {
      if (req.url.path.endsWith('/player')) {
        final body = jsonDecode(req.body) as Map<String, dynamic>;
        final vid = body['videoId'] as String;
        return http.Response(
          jsonEncode(
            _playerResponseJson(
              vid,
              streamUrl: 'https://rr1.googlevideo.com/videoplayback?id=$vid',
              loudnessDb: 4.0,
            ),
          ),
          200,
          headers: jsonHeaders,
        );
      }
      if (req.url.host.endsWith('googlevideo.com')) {
        return http.Response('', 206);
      }
      return http.Response('{}', 200, headers: jsonHeaders);
    });

    final appState = AppState(
      uiMode: UiMode.debug,
      config: AppConfig(playerIdentity: ClientIdentities.webRemix),
      credentialStore: InMemoryCredentialStore(),
      settingsStore: settingsStore,
      httpClient: mockHttp,
      audioEngine: engine,
    );
    await appState.init();
    addTearDown(appState.dispose);

    final playRes = await appState.playback.play(
      const Track(
        videoId: 'v1',
        title: 'Track 1',
        duration: Duration(minutes: 3),
      ),
      origin: QueueOrigin.home,
    );
    expect(playRes.ok, isTrue);
    expect(appState.playback.snapshot.phase, PlaybackPhase.playing);
    expect(appState.playback.snapshot.appliedVolumeTrimDb, closeTo(-4.0, 1e-6));
    expect(engine.loudnessTrimDb, closeTo(-4.0, 1e-6));
    expect(engine.activeAudioFilter, '');

    // Enable EQ preset -> immediately updates mpv af string (`format=floatp,lavfi=[equalizer=...]`).
    await appState.settings.setEqualizer(
      EqualizerPresets.bassBoost.toSettings(enabled: true),
    );
    expect(
      engine.activeAudioFilter,
      startsWith('format=floatp,lavfi=[equalizer=f=31'),
    );
    expect(
      appState.playback.snapshot.activeAudioFilter,
      engine.activeAudioFilter,
    );

    // Disable loudness normalization -> keeps EQ chain, resets engine loudness trim to 0 dB.
    await appState.settings.setLoudnessNormalization(false);
    expect(
      engine.activeAudioFilter,
      startsWith('format=floatp,lavfi=[equalizer=f=31'),
    );
    expect(engine.loudnessTrimDb, 0.0);
    expect(appState.playback.snapshot.appliedVolumeTrimDb, 0.0);

    // Pause, seek, volume.
    await appState.playback.pause();
    expect(appState.playback.snapshot.phase, PlaybackPhase.paused);
    await appState.playback.seek(const Duration(seconds: 42));
    expect(appState.playback.snapshot.position, const Duration(seconds: 42));
    await appState.playback.setVolume(0.65);
    expect(engine.volume, closeTo(0.65, 1e-6));

    // Verify settings persisted in SettingsStore and restore in a fresh AppState.
    final engine2 = FakeAudioEngine();
    final appState2 = AppState(
      uiMode: UiMode.debug,
      config: AppConfig(playerIdentity: ClientIdentities.webRemix),
      credentialStore: InMemoryCredentialStore(),
      settingsStore: settingsStore,
      httpClient: mockHttp,
      audioEngine: engine2,
    );
    await appState2.init();
    addTearDown(appState2.dispose);
    expect(appState2.settings.equalizer.enabled, isTrue);
    expect(appState2.settings.equalizer.presetName, 'Bass Boost');
    expect(appState2.settings.loudnessNormalizationEnabled, isFalse);
    expect(
      engine2.activeAudioFilter,
      startsWith('format=floatp,lavfi=[equalizer=f=31'),
    );
  });

  test(
    'passes winning fallback ClientIdentity httpHeaders into AudioEngine.open',
    () async {
      final engine = FakeAudioEngine();
      final mockHttp = MockClient((req) async {
        if (req.url.path.endsWith('/player')) {
          final clientId = req.headers['X-YouTube-Client-Name'];
          if (clientId == ClientIdentities.webRemix.clientIdHeader) {
            return http.Response(
              jsonEncode(
                _playerResponseJson(
                  'v_fb',
                  streamUrl:
                      'https://rr1.googlevideo.com/videoplayback?c=WEB_REMIX',
                ),
              ),
              200,
              headers: jsonHeaders,
            );
          }
          return http.Response(
            jsonEncode(
              _playerResponseJson(
                'v_fb',
                streamUrl:
                    'https://rr1.googlevideo.com/videoplayback?c=ANDROID',
              ),
            ),
            200,
            headers: jsonHeaders,
          );
        }
        if (req.url.host.endsWith('googlevideo.com')) {
          if (req.url.queryParameters['c'] == 'WEB_REMIX') {
            return http.Response('Forbidden', 403);
          }
          return http.Response('', 206);
        }
        return http.Response('{}', 200, headers: jsonHeaders);
      });

      final appState = AppState(
        uiMode: UiMode.debug,
        config: AppConfig(
          playerIdentities: const [
            ClientIdentities.webRemix,
            ClientIdentities.android,
          ],
          verifyStreamReachability: true,
        ),
        credentialStore: InMemoryCredentialStore(),
        httpClient: mockHttp,
        audioEngine: engine,
      );
      await appState.init();
      addTearDown(appState.dispose);

      final res = await appState.playback.play(
        const Track(videoId: 'v_fb', title: 'Fallback Track'),
        origin: QueueOrigin.home,
      );
      expect(res.ok, isTrue);
      expect(appState.playback.snapshot.resolvedByClient, 'ANDROID');
      expect(
        engine.openedHeaders.last?['User-Agent'],
        ClientIdentities.android.userAgent,
      );
      expect(engine.openedHeaders.last?.containsKey('Origin'), isFalse);
      expect(
        appState.playback.snapshot.diagnosticLogs.any(
          (l) => l.contains('WEB_REMIX'),
        ),
        isTrue,
      );
    },
  );

  test('transitions to PlaybackPhase.error (never stuck in playing) on unrecoverable Failed to open', () async {
    final engine = FakeAudioEngine();
    final mockHttp = MockClient((req) async {
      if (req.url.path.endsWith('/player')) {
        return http.Response(
          jsonEncode(
            _playerResponseJson(
              'v_fail',
              streamUrl: 'https://rr1.googlevideo.com/videoplayback?id=v_fail',
            ),
          ),
          200,
          headers: jsonHeaders,
        );
      }
      if (req.url.host.endsWith('googlevideo.com')) {
        return http.Response('', 206);
      }
      return http.Response('{}', 200, headers: jsonHeaders);
    });

    final appState = AppState(
      uiMode: UiMode.debug,
      config: AppConfig(playerIdentity: ClientIdentities.webRemix),
      credentialStore: InMemoryCredentialStore(),
      httpClient: mockHttp,
      audioEngine: engine,
    );
    await appState.init();
    addTearDown(appState.dispose);

    engine.errorDuringNextOpen =
        'Failed to open https://rr1.googlevideo.com/videoplayback?itag=251';

    final res = await appState.playback.play(
      const Track(videoId: 'v_fail', title: 'Broken Stream'),
      origin: QueueOrigin.home,
    );
    expect(res, isA<CommandFailure>());
    expect(appState.playback.snapshot.phase, PlaybackPhase.error);
    expect(appState.playback.snapshot.lastFailure, isA<EngineFailure>());

    // Stray playing=true from mpv after Failed to open must NOT override PlaybackPhase.error.
    engine.emitPlaying(true);
    engine.emitLog('[mpv:warn/ffmpeg] https: HTTP error 403 Forbidden');
    await Future<void>.delayed(Duration.zero);

    expect(appState.playback.snapshot.phase, PlaybackPhase.error);
    expect(
      appState.playback.snapshot.diagnosticLogs.any(
        (l) => l.contains('HTTP error 403 Forbidden'),
      ),
      isTrue,
    );
  });

  test('gapless preload advances queue without recreating mpv and triggers radio auto-extend', () async {
    final engine = FakeAudioEngine();
    var contCalls = 0;

    final mockHttp = MockClient((req) async {
      if (req.url.path.endsWith('/next')) {
        final body = jsonDecode(req.body) as Map<String, dynamic>;
        if (body.containsKey('continuation')) {
          contCalls++;
          return http.Response(
            jsonEncode(
              _radioResponseJson(['t7', 't8', 't9'], isContinuation: true),
            ),
            200,
            headers: jsonHeaders,
          );
        }
        return http.Response(
          jsonEncode(
            _radioResponseJson([
              't1',
              't2',
              't3',
              't4',
              't5',
              't6',
            ], continuation: 'cont_tok_1'),
          ),
          200,
          headers: jsonHeaders,
        );
      }
      if (req.url.path.endsWith('/player')) {
        final body = jsonDecode(req.body) as Map<String, dynamic>;
        final vid = body['videoId'] as String;
        final loud = vid == 't2' ? 3.0 : -1.0;
        return http.Response(
          jsonEncode(
            _playerResponseJson(
              vid,
              streamUrl: 'https://rr1.googlevideo.com/videoplayback?id=$vid',
              loudnessDb: loud,
            ),
          ),
          200,
          headers: jsonHeaders,
        );
      }
      if (req.url.host.endsWith('googlevideo.com')) {
        return http.Response('', 206);
      }
      return http.Response('{}', 200, headers: jsonHeaders);
    });

    final appState = AppState(
      uiMode: UiMode.debug,
      config: AppConfig(playerIdentity: ClientIdentities.webRemix),
      credentialStore: InMemoryCredentialStore(),
      httpClient: mockHttp,
      audioEngine: engine,
    );
    await appState.init();
    addTearDown(appState.dispose);

    await appState.queue.startRadio(
      const Track(videoId: 't1', title: 'Track t1'),
      autoPlay: true,
    );
    expect(appState.queue.snapshot.items.length, 6);
    expect(appState.queue.snapshot.currentIndex, 0);
    expect(engine.openedUris, hasLength(1));
    final initialInstanceId = engine.instanceId;

    // Approaching last 20 s triggers pre-resolution & engine.preloadNext(t2).
    engine.emitDuration(const Duration(minutes: 3));
    engine.emitPosition(const Duration(minutes: 2, seconds: 45));
    await Future<void>.delayed(const Duration(milliseconds: 20));

    expect(engine.preloadedUris, hasLength(1));
    expect(engine.preloadedUris.first.toString(), contains('id=t2'));

    // Simulate mpv native gapless transition -> advances queue index without re-opening or recreating mpv!
    engine.emitGaplessAdvance();
    await Future<void>.delayed(const Duration(milliseconds: 30));

    expect(appState.queue.snapshot.currentIndex, 1);
    expect(appState.playback.snapshot.track?.videoId, 't2');
    expect(engine.openedUris, hasLength(1));
    expect(engine.instanceId, initialInstanceId);
    expect(engine.loudnessTrimDb, closeTo(-3.0, 1e-6));
    expect(engine.activeAudioFilter, '');
    expect(contCalls, 1);
    expect(appState.queue.snapshot.items.length, 9);
  });

  test('re-resolves once on expired URL 403 error and preserves state on engine recreate', () async {
    final engine = FakeAudioEngine();
    var playerResolveCount = 0;

    final mockHttp = MockClient((req) async {
      if (req.url.path.endsWith('/player')) {
        playerResolveCount++;
        final body = jsonDecode(req.body) as Map<String, dynamic>;
        final vid = body['videoId'] as String;
        return http.Response(
          jsonEncode(
            _playerResponseJson(
              vid,
              streamUrl:
                  'https://rr1.googlevideo.com/videoplayback?id=$vid&attempt=$playerResolveCount',
              loudnessDb: -2.0,
            ),
          ),
          200,
          headers: jsonHeaders,
        );
      }
      if (req.url.host.endsWith('googlevideo.com')) {
        return http.Response('', 206);
      }
      return http.Response('{}', 200, headers: jsonHeaders);
    });

    final appState = AppState(
      uiMode: UiMode.debug,
      config: AppConfig(playerIdentity: ClientIdentities.webRemix),
      credentialStore: InMemoryCredentialStore(),
      httpClient: mockHttp,
      audioEngine: engine,
    );
    await appState.init();
    addTearDown(appState.dispose);

    await appState.playback.play(
      const Track(videoId: 'v_exp', title: 'Expiring Track'),
      origin: QueueOrigin.home,
    );
    await appState.playback.setVolume(0.75);
    await appState.playback.setAudioDevice('wasapi/headphones');
    engine.emitPosition(const Duration(seconds: 55));
    await Future<void>.delayed(Duration.zero);

    // 1. Mid-track 403 error -> single automatic re-resolve & resume from 55s.
    engine.emitError('HTTP error 403 Forbidden');
    await Future<void>.delayed(const Duration(milliseconds: 20));
    expect(playerResolveCount, 2);
    expect(engine.openedUris.last.toString(), contains('attempt=2'));
    expect(engine.openStartPositions.last, const Duration(seconds: 55));
    expect(appState.playback.snapshot.phase, PlaybackPhase.playing);

    // 2. Second 403 on the same track must NOT loop infinitely -> surfaces EngineFailure.
    engine.emitError('HTTP error 403 Forbidden');
    await Future<void>.delayed(const Duration(milliseconds: 20));
    expect(playerResolveCount, 2);
    expect(appState.playback.snapshot.phase, PlaybackPhase.error);
    expect(appState.playback.snapshot.lastFailure, isA<EngineFailure>());

    // 3. Explicit engine recreate increments instanceId and preserves volume, af, and audioDevice.
    final beforeId = engine.instanceId;
    final recreateRes = await appState.playback.recreateEngine();
    expect(recreateRes.ok, isTrue);
    expect(engine.instanceId, beforeId + 1);
    expect(engine.volume, closeTo(0.75, 1e-6));
    expect(engine.loudnessTrimDb, closeTo(2.0, 1e-6));
    expect(engine.activeAudioFilter, '');
    expect(engine.selectedAudioDeviceId, 'wasapi/headphones');
  });

  test('does not trigger redundant 403 player re-resolve on mbedtls_ssl_handshake TLS error', () async {
    final engine = FakeAudioEngine();
    var playerResolveCount = 0;

    final mockHttp = MockClient((req) async {
      if (req.url.path.endsWith('/player')) {
        playerResolveCount++;
        final body = jsonDecode(req.body) as Map<String, dynamic>;
        final vid = body['videoId'] as String;
        return http.Response(
          jsonEncode(
            _playerResponseJson(
              vid,
              streamUrl:
                  'https://rr5.googlevideo.com/videoplayback?id=$vid&c=VISIONOS&itag=251',
            ),
          ),
          200,
          headers: jsonHeaders,
        );
      }
      if (req.url.host.endsWith('googlevideo.com')) {
        return http.Response('', 206);
      }
      return http.Response('{}', 200, headers: jsonHeaders);
    });

    final store = InMemoryCredentialStore();
    await store.writeVisitorData('Cg9TestVisitorDataAlreadyCached12345');
    final appState = AppState(
      uiMode: UiMode.debug,
      config: AppConfig(playerIdentities: const [ClientIdentities.visionOs]),
      credentialStore: store,
      httpClient: mockHttp,
      audioEngine: engine,
    );
    await appState.init();
    addTearDown(appState.dispose);

    // Even if an earlier log line mentioned 403, a TLS handshake failure must NOT re-resolve player.
    engine.emitLog('[mpv:warn/ffmpeg] previous session HTTP error 403');
    engine.emitLog(
      '[mpv:error/ffmpeg] tls: mbedtls_ssl_handshake returned -0x2700',
    );
    engine.errorDuringNextOpen = 'Failed to open https://rr5.googlevideo.com/videoplayback?itag=251&c=VISIONOS';

    final res = await appState.playback.play(
      const Track(videoId: 'RAut3N1uZuI', title: 'Black Sheep'),
      origin: QueueOrigin.home,
    );

    expect(res, isA<CommandFailure>());
    expect(playerResolveCount, 1);
    expect(appState.playback.snapshot.phase, PlaybackPhase.error);
    expect(appState.playback.snapshot.lastFailure, isA<EngineFailure>());
  });

  test('PlaybackState feeds AnalyticsTracker across play, pause, seek, and gapless advance into SQLite', () async {
    var fakeNow = DateTime.utc(2026, 12, 10, 18, 0, 0);
    final engine = FakeAudioEngine();
    final mockHttp = MockClient((req) async {
      if (req.url.path.endsWith('/next')) {
        return http.Response(
          jsonEncode(_radioResponseJson(['s1', 's2'])),
          200,
          headers: jsonHeaders,
        );
      }
      if (req.url.path.endsWith('/player')) {
        final body = jsonDecode(req.body) as Map<String, dynamic>;
        final vid = body['videoId'] as String;
        return http.Response(
          jsonEncode(
            _playerResponseJson(
              vid,
              streamUrl: 'https://rr1.googlevideo.com/videoplayback?id=$vid',
            ),
          ),
          200,
          headers: jsonHeaders,
        );
      }
      if (req.url.host.endsWith('googlevideo.com')) {
        return http.Response('', 206);
      }
      return http.Response('{}', 200, headers: jsonHeaders);
    });

    final appState = AppState(
      uiMode: UiMode.debug,
      config: AppConfig(playerIdentity: ClientIdentities.webRemix),
      credentialStore: InMemoryCredentialStore(),
      httpClient: mockHttp,
      audioEngine: engine,
      now: () => fakeNow,
    );
    await appState.init();
    addTearDown(appState.dispose);

    await appState.queue.startRadio(
      const Track(
        videoId: 's1',
        title: 'Song 1',
        artists: [ArtistRef(name: 'Artist 1')],
        duration: Duration(minutes: 3),
      ),
      autoPlay: true,
    );

    fakeNow = fakeNow.add(const Duration(seconds: 10));
    await appState.playback.pause();
    // Paused 5s must NOT count.
    fakeNow = fakeNow.add(const Duration(seconds: 5));
    await appState.playback.resume();
    fakeNow = fakeNow.add(const Duration(seconds: 20));
    // Seek does NOT count.
    await appState.playback.seek(const Duration(minutes: 2));
    fakeNow = fakeNow.add(const Duration(seconds: 15));

    // Preload & gapless advance into s2.
    engine.emitDuration(const Duration(minutes: 3));
    engine.emitPosition(const Duration(minutes: 2, seconds: 50));
    await Future<void>.delayed(const Duration(milliseconds: 20));
    engine.emitGaplessAdvance();
    await Future<void>.delayed(const Duration(milliseconds: 20));

    fakeNow = fakeNow.add(const Duration(seconds: 5));
    await appState.playback.stop();
    await Future<void>.delayed(const Duration(milliseconds: 20));

    await appState.analytics.refresh();
    final summary = appState.analytics.current;
    // s1: 10s + 20s + 15s = 45,000 ms (completed via gapless advance)
    // s2: 5,000 ms (replaced/stopped) -> total 50,000 ms
    expect(summary.sessionCount, 2);
    expect(summary.totalListenedMs, 50000);
    expect(summary.completedCount, 1);
    expect(appState.analytics.cachedTrackCount, greaterThanOrEqualTo(2));
  });

  test('plays completed local download completely offline, preserves loudness/EQ, and increments analytics offlinePlays', () async {
    var fakeNow = DateTime.utc(2026, 12, 11, 1, 0, 0);
    final tempDir = await Directory.systemTemp.createTemp('ytm_offline_play_');
    addTearDown(() async {
      if (await tempDir.exists()) {
        await tempDir.delete(recursive: true);
      }
    });

    final localFile = File(p.join(tempDir.path, 'v_offline_1.webm'));
    await localFile.writeAsBytes([10, 20, 30, 40, 50]);

    final db = await AppDatabase.openInMemory(now: () => fakeNow);
    final dlDao = DownloadDao(db, now: () => fakeNow);
    await dlDao.upsert(
      DownloadItem(
        videoId: 'v_offline_1',
        deviceId: db.deviceId,
        title: 'Offline Song',
        artistLabel: 'Offline Artist',
        durationMs: 180000,
        status: DownloadStatus.completed,
        filePath: localFile.path,
        itag: 251,
        mimeType: 'audio/webm; codecs="opus"',
        codec: 'opus',
        bitrate: 142000,
        sampleRate: 48000,
        channels: 2,
        totalBytes: 5,
        downloadedBytes: 5,
        loudnessDb: -4.0,
        createdAtMs: fakeNow.millisecondsSinceEpoch,
        updatedAtMs: fakeNow.millisecondsSinceEpoch,
        completedAtMs: fakeNow.millisecondsSinceEpoch,
      ),
    );

    var playerCalls = 0;
    final engine = FakeAudioEngine();
    final mockHttp = MockClient((req) async {
      if (req.url.path.endsWith('/player')) {
        playerCalls++;
      }
      return http.Response('Network disabled', 503);
    });

    final appState = AppState(
      uiMode: UiMode.debug,
      database: db,
      downloadsDirectory: tempDir.path,
      config: AppConfig(playerIdentities: const [ClientIdentities.visionOs]),
      credentialStore: InMemoryCredentialStore(),
      httpClient: mockHttp,
      audioEngine: engine,
      now: () => fakeNow,
    );
    await appState.init();
    addTearDown(() async {
      await appState.dispose();
      await db.close();
    });

    await appState.settings.setEqualizer(
      EqualizerPresets.vocal.toSettings(enabled: true),
    );

    final playRes = await appState.playback.play(
      const Track(
        videoId: 'v_offline_1',
        title: 'Offline Song',
        artists: [ArtistRef(name: 'Offline Artist')],
        duration: Duration(minutes: 3),
      ),
      origin: QueueOrigin.download,
    );

    expect(playRes.ok, isTrue);
    expect(playerCalls, 0);
    expect(engine.openedUris.single, Uri.file(localFile.path));
    expect(appState.playback.snapshot.isOffline, isTrue);
    expect(appState.playback.snapshot.originLabel, 'offline');
    expect(appState.playback.snapshot.resolvedByClient, 'LOCAL_CACHE');
    expect(engine.loudnessTrimDb, closeTo(4.0, 1e-6));
    expect(
      engine.activeAudioFilter,
      startsWith('format=floatp,lavfi=[equalizer='),
    );

    fakeNow = fakeNow.add(const Duration(seconds: 25));
    await appState.playback.stop();
    await Future<void>.delayed(const Duration(milliseconds: 20));

    await appState.analytics.refresh();
    expect(appState.analytics.current.offlinePlays, 1);
    expect(appState.analytics.current.totalListenedMs, 25000);
  });

  test('falls back cleanly to online /player when local completed file disappeared from disk', () async {
    final tempDir = await Directory.systemTemp.createTemp('ytm_missing_dl_');
    addTearDown(() async {
      if (await tempDir.exists()) {
        await tempDir.delete(recursive: true);
      }
    });

    final missingPath = p.join(tempDir.path, 'v_missing.webm');
    final db = await AppDatabase.openInMemory();
    final dlDao = DownloadDao(db);
    await dlDao.upsert(
      DownloadItem(
        videoId: 'v_missing',
        deviceId: db.deviceId,
        title: 'Vanished File',
        status: DownloadStatus.completed,
        filePath: missingPath,
        totalBytes: 1000,
        downloadedBytes: 1000,
        createdAtMs: 1000,
        updatedAtMs: 1000,
      ),
    );

    var playerCalls = 0;
    final engine = FakeAudioEngine();
    final mockHttp = MockClient((req) async {
      if (req.url.path.endsWith('/player')) {
        playerCalls++;
        return http.Response(
          jsonEncode(
            _playerResponseJson(
              'v_missing',
              streamUrl:
                  'https://rr1.googlevideo.com/videoplayback?id=v_missing',
            ),
          ),
          200,
          headers: jsonHeaders,
        );
      }
      if (req.url.host.endsWith('googlevideo.com')) {
        return http.Response('', 206);
      }
      return http.Response('{}', 200, headers: jsonHeaders);
    });

    final appState = AppState(
      uiMode: UiMode.debug,
      database: db,
      downloadsDirectory: tempDir.path,
      config: AppConfig(
        playerIdentities: const [ClientIdentities.webRemix],
        bootstrapVisitorData: false,
      ),
      credentialStore: InMemoryCredentialStore(),
      httpClient: mockHttp,
      audioEngine: engine,
    );
    await appState.init();
    addTearDown(() async {
      await appState.dispose();
      await db.close();
    });

    // Startup reconciliation already flagged missing file as failed before play().
    final afterInit = await dlDao.findByVideoId('v_missing');
    expect(afterInit!.status, DownloadStatus.failed);

    final res = await appState.playback.play(
      const Track(videoId: 'v_missing', title: 'Vanished File'),
      origin: QueueOrigin.home,
    );
    expect(res.ok, isTrue);
    expect(playerCalls, 1);
    expect(appState.playback.snapshot.isOffline, isFalse);
  });

  test('eagerly preloads next track + warms lookahead, switches instantly via advanceToPreloaded without resolving spinner or duplicate /player calls', () async {
    final engine = FakeAudioEngine();
    final playerCallsById = <String, int>{};

    final mockHttp = MockClient((req) async {
      if (req.url.path.endsWith('/player')) {
        final body = jsonDecode(req.body) as Map<String, dynamic>;
        final vid = body['videoId'] as String;
        playerCallsById[vid] = (playerCallsById[vid] ?? 0) + 1;
        return http.Response(
          jsonEncode(
            _playerResponseJson(
              vid,
              streamUrl: 'https://rr1.googlevideo.com/videoplayback?id=$vid',
              loudnessDb: vid == 'q2' ? 2.5 : -1.0,
            ),
          ),
          200,
          headers: jsonHeaders,
        );
      }
      if (req.url.host.endsWith('googlevideo.com')) {
        return http.Response('', 206);
      }
      return http.Response('{}', 200, headers: jsonHeaders);
    });

    final appState = AppState(
      uiMode: UiMode.debug,
      config: AppConfig(playerIdentity: ClientIdentities.webRemix),
      credentialStore: InMemoryCredentialStore(),
      httpClient: mockHttp,
      audioEngine: engine,
    );
    await appState.init();
    addTearDown(appState.dispose);

    await appState.queue.loadTracks(const [
      Track(videoId: 'q1', title: 'Track 1', duration: Duration(minutes: 3)),
      Track(videoId: 'q2', title: 'Track 2', duration: Duration(minutes: 3)),
      Track(videoId: 'q3', title: 'Track 3', duration: Duration(minutes: 3)),
      Track(videoId: 'q4', title: 'Track 4', duration: Duration(minutes: 3)),
    ]);
    await Future<void>.delayed(const Duration(milliseconds: 40));

    // Immediately after q1 starts (position = 0:00, NOT waiting for last 20s):
    // q2 is staged into engine.preloadNext AND q3 is warmed in QueueSource cache!
    expect(engine.openedUris, hasLength(1));
    expect(engine.preloadedUris, hasLength(1));
    expect(engine.preloadedUris.first.toString(), contains('id=q2'));
    expect(playerCallsById['q1'], 1);
    expect(playerCallsById['q2'], 1);
    expect(playerCallsById['q3'], 1);

    // Record every PlaybackPhase seen during manual Next -> must NEVER flash resolving!
    final observedPhases = <PlaybackPhase>[];
    void trackPhase() => observedPhases.add(appState.playback.snapshot.phase);
    appState.playback.addListener(trackPhase);

    final nextRes = await appState.queue.next();
    appState.playback.removeListener(trackPhase);
    await Future<void>.delayed(const Duration(milliseconds: 40));

    expect(nextRes.ok, isTrue);
    expect(appState.playback.snapshot.track?.videoId, 'q2');
    expect(appState.playback.snapshot.phase, PlaybackPhase.playing);
    expect(observedPhases, isNot(contains(PlaybackPhase.resolving)));
    // Used native playlist-next fast handoff instead of cold open()!
    expect(engine.openedUris, hasLength(1));
    expect(engine.advancedPreloadedUris, hasLength(1));
    expect(engine.advancedPreloadedUris.first.toString(), contains('id=q2'));
    expect(engine.loudnessTrimDb, closeTo(-2.5, 1e-6));
    // Zero duplicate /player requests for q2 or already-warmed q3; q4 is now warmed!
    expect(playerCallsById['q2'], 1);
    expect(playerCallsById['q3'], 1);
    expect(playerCallsById['q4'], 1);
    expect(engine.preloadedUris.last.toString(), contains('id=q3'));

    // Removing a later track (q4) preserves q3 preloaded in engine without re-preloading.
    final preloadsBeforeRemove = engine.preloadedUris.length;
    await appState.queue.removeAt(3);
    await Future<void>.delayed(const Duration(milliseconds: 20));
    expect(engine.preloadedUris.length, preloadsBeforeRemove);

    // Inserting a new "Play Next" track immediately preloads it into engine!
    await appState.queue.playNext(
      const Track(
        videoId: 'q_urgent',
        title: 'Urgent Next',
        duration: Duration(minutes: 3),
      ),
    );
    await Future<void>.delayed(const Duration(milliseconds: 40));
    expect(engine.preloadedUris.last.toString(), contains('id=q_urgent'));
  });

  test(
    'manual Next never blocks on slow watchtime finishSession HTTP ping',
    () async {
      final engine = FakeAudioEngine();
      final finishPingCompleter = Completer<void>();
      var watchtimeFinalRequested = false;

      final mockHttp = MockClient((req) async {
        if (req.url.path.endsWith('/player')) {
          final body = jsonDecode(req.body) as Map<String, dynamic>;
          final vid = body['videoId'] as String;
          return http.Response(
            jsonEncode(
              _playerResponseJson(
                vid,
                streamUrl: 'https://rr1.googlevideo.com/videoplayback?id=$vid',
              ),
            ),
            200,
            headers: jsonHeaders,
          );
        }
        if (req.url.host.endsWith('googlevideo.com')) {
          return http.Response('', 206);
        }
        if (req.url.path.contains('/api/stats/watchtime') &&
            req.url.queryParameters['final'] == '1') {
          watchtimeFinalRequested = true;
          await finishPingCompleter.future;
          return http.Response('', 204);
        }
        return http.Response('', 204);
      });

      final credStore = InMemoryCredentialStore();
      final appState = AppState(
        uiMode: UiMode.debug,
        config: AppConfig(playerIdentity: ClientIdentities.webRemix),
        credentialStore: credStore,
        httpClient: mockHttp,
        audioEngine: engine,
      );
      await appState.init();
      addTearDown(() async {
        if (!finishPingCompleter.isCompleted) finishPingCompleter.complete();
        await appState.dispose();
      });
      await appState.settings.importCookieHeader('SAPISID=abc; SID=def');

      await appState.queue.loadTracks(const [
        Track(videoId: 'wt1', title: 'Track 1', duration: Duration(minutes: 3)),
        Track(videoId: 'wt2', title: 'Track 2', duration: Duration(minutes: 3)),
      ]);
      await Future<void>.delayed(const Duration(milliseconds: 30));

      // Simulate > 5s active playback so finishSession emits final=1 watchtime ping.
      for (var s = 2; s <= 8; s += 2) {
        engine.emitPosition(Duration(seconds: s));
        await Future<void>.delayed(Duration.zero);
      }

      // Press Next while final=1 HTTP ping is intentionally hung -> MUST complete immediately!
      final nextFuture = appState.queue.next();
      final res = await nextFuture.timeout(const Duration(milliseconds: 400));
      expect(res.ok, isTrue);
      expect(appState.playback.snapshot.track?.videoId, 'wt2');
      await Future<void>.delayed(Duration.zero);
      expect(watchtimeFinalRequested, isTrue);

      finishPingCompleter.complete();
      await Future<void>.delayed(const Duration(milliseconds: 20));
    },
  );

  test('PlayerAdapter remembers winning client per session and defers slow HLS video probe off the audio hot path', () async {
    final playerClientOrder = <String>[];
    final hlsCompleter = Completer<void>();
    var hlsFetchCount = 0;

    final mockHttp = MockClient((req) async {
      if (req.url.path == '/sw.js_data') {
        return http.Response(
          ')]}\'\n[[["Cg9WaXNpb3NPc1Zpc2l0b3JEYXRhVGVzdA%3D%3D"]]]',
          200,
        );
      }
      if (req.url.path.endsWith('/player')) {
        final clientId = req.headers['X-YouTube-Client-Name'] ?? '';
        final body = jsonDecode(req.body) as Map<String, dynamic>;
        final vid = body['videoId'] as String;
        playerClientOrder.add('$vid:$clientId');

        if (clientId == ClientIdentities.webRemix.clientIdHeader) {
          return http.Response(
            jsonEncode({
              'playabilityStatus': {
                'status': 'UNPLAYABLE',
                'reason': 'Blocked',
              },
            }),
            200,
            headers: jsonHeaders,
          );
        }
        return http.Response(
          jsonEncode({
            'playabilityStatus': {'status': 'OK'},
            'videoDetails': {'videoId': vid, 'title': 'Video $vid'},
            'streamingData': {
              'expiresInSeconds': '21600',
              'hlsManifestUrl':
                  'https://manifest.googlevideo.com/hls/$vid/master.m3u8',
              'adaptiveFormats': [
                {
                  'itag': 251,
                  'url':
                      'https://rr1.googlevideo.com/videoplayback?id=$vid&itag=251',
                  'mimeType': 'audio/webm; codecs="opus"',
                  'bitrate': 142000,
                  'contentLength': '3200000',
                },
                {
                  'itag': 136,
                  'url':
                      'https://rr1.googlevideo.com/videoplayback?id=$vid&itag=136',
                  'mimeType': 'video/mp4; codecs="avc1.4D401F"',
                  'width': 1280,
                  'height': 720,
                  'bitrate': 1500000,
                },
              ],
            },
          }),
          200,
          headers: jsonHeaders,
        );
      }
      if (req.url.host == 'manifest.googlevideo.com') {
        hlsFetchCount++;
        await hlsCompleter.future;
        return http.Response(
          '#EXTM3U\n'
          '#EXT-X-STREAM-INF:BANDWIDTH=2000000,CODECS="avc1.4D4020,mp4a.40.2",RESOLUTION=1280x720\n'
          'https://manifest.googlevideo.com/hls/720p_avc1.m3u8\n',
          200,
        );
      }
      if (req.url.host.endsWith('googlevideo.com')) {
        return http.Response('', 206);
      }
      return http.Response('{}', 200, headers: jsonHeaders);
    });

    final store = InMemoryCredentialStore();
    final auth = SapisidHashAuth(store: store);
    await auth.importCookieHeader('SAPISID=test_cookie; SID=test_sid');
    final client = InnerTubeClient(
      httpClient: mockHttp,
      config: AppConfig(
        playerIdentities: const [
          ClientIdentities.visionOs,
          ClientIdentities.webRemix,
        ],
      ),
      auth: auth,
      credentialStore: store,
    );
    final adapter = PlayerAdapter(client);

    // 1. Track 1: tries signed WEB_REMIX first -> fails -> VISIONOS wins immediately
    //    WITHOUT blocking on the intentionally hung HLS master manifest fetch!
    final s1 = await adapter
        .resolveStream('vid_a')
        .timeout(const Duration(milliseconds: 400));
    expect(s1.resolvedByClient, 'VISIONOS');
    expect(s1.preferredFormat?.itag, 251);
    expect(s1.videoProbePending, isTrue);
    await Future<void>.delayed(Duration.zero);
    expect(hlsFetchCount, 1);

    // 2. Track 2: remembers VISIONOS won -> skips WEB_REMIX completely!
    final s2 = await adapter
        .resolveStream('vid_b')
        .timeout(const Duration(milliseconds: 400));
    expect(s2.resolvedByClient, 'VISIONOS');
    expect(playerClientOrder, ['vid_a:67', 'vid_a:101', 'vid_b:101']);

    // 3. Joining background video lookup reuses the in-flight HLS probe with ZERO extra /player call!
    final callsBeforeVideo = playerClientOrder.length;
    final videoFuture = adapter.resolveVideoStreamUrl('vid_a');
    hlsCompleter.complete();
    final resolvedVideo = await videoFuture;
    expect(resolvedVideo, isNotNull);
    expect(
      resolvedVideo!.url,
      'https://manifest.googlevideo.com/hls/720p_avc1.m3u8',
    );
    expect(playerClientOrder.length, callsBeforeVideo);
  });

  test('PlaybackState exposes offline companion video (hasVideo=true) with zero network even for ATV tracks with pairedVideoId', () async {
    final tempDir = await Directory.systemTemp.createTemp(
      'ytm_offline_vid_test_',
    );
    final db = await AppDatabase.openInMemory(
      deviceId: '01900000000070008000abcdef012345',
    );
    addTearDown(() async {
      await db.close();
      if (await tempDir.exists()) {
        await tempDir.delete(recursive: true);
      }
    });

    final audioPath = p.join(tempDir.path, 'vid_off_mv.webm');
    final videoPath = p.join(tempDir.path, 'vid_off_mv.video.mp4');
    await File(audioPath).writeAsBytes(const [1, 2, 3, 4], flush: true);
    await File(videoPath).writeAsBytes(const [5, 6, 7, 8], flush: true);

    final downloadDao = DownloadDao(db);
    await downloadDao.upsert(
      DownloadItem(
        videoId: 'vid_off_mv',
        deviceId: db.deviceId,
        title: 'Offline MV Song',
        durationMs: 180000,
        status: DownloadStatus.completed,
        filePath: audioPath,
        mimeType: 'audio/webm; codecs="opus"',
        codec: 'opus',
        bitrate: 142000,
        totalBytes: 8,
        downloadedBytes: 8,
        createdAtMs: 1,
        updatedAtMs: 2,
      ),
    );

    // Network always fails 503 — must play purely from local disk.
    final offlineHttp = MockClient((_) async => http.Response('offline', 503));
    final fakeEngine = FakeAudioEngine();
    final app = AppState(
      uiMode: UiMode.debug,
      database: db,
      settingsStore: InMemorySettingsStore(),
      credentialStore: InMemoryCredentialStore(),
      httpClient: offlineHttp,
      audioEngine: fakeEngine,
      config: AppConfig(
        playerIdentities: const [ClientIdentities.visionOs],
        verifyStreamReachability: false,
        bootstrapVisitorData: false,
      ),
    );
    addTearDown(app.dispose);
    await app.init();

    final result = await app.playback.play(
      const Track(
        videoId: 'vid_off_mv',
        title: 'Offline MV Song',
        artists: [ArtistRef(name: 'Offline Artist')],
        duration: Duration(minutes: 3),
        videoType: 'MUSIC_VIDEO_TYPE_ATV',
        pairedVideoId: 'paired_online_mv',
      ),
      origin: QueueOrigin.download,
    );

    expect(result.ok, isTrue);
    expect(app.playback.snapshot.isOffline, isTrue);
    expect(app.playback.snapshot.hasVideo, isTrue);
    expect(
      app.playback.snapshot.videoStreamUrl,
      Uri.file(videoPath).toString(),
    );
    expect(app.playback.snapshot.videoHttpHeaders, isEmpty);
  });

  test('smooth pause/resume fade ramps engine volume without mutating logical volume, cancels on rapid toggle, and restores on track switch or recreate', () async {
    final engine = FakeAudioEngine();
    final settingsStore = InMemorySettingsStore();
    final mockHttp = MockClient((req) async {
      if (req.url.path.endsWith('/player')) {
        final vid =
            (jsonDecode(req.body) as Map<String, dynamic>)['videoId'] as String;
        return http.Response(
          jsonEncode(
            _playerResponseJson(
              vid,
              streamUrl: 'https://rr1.googlevideo.com/videoplayback?id=$vid',
            ),
          ),
          200,
          headers: jsonHeaders,
        );
      }
      return http.Response('', 206);
    });

    final app = AppState(
      uiMode: UiMode.debug,
      config: AppConfig(playerIdentity: ClientIdentities.webRemix),
      credentialStore: InMemoryCredentialStore(),
      settingsStore: settingsStore,
      httpClient: mockHttp,
      audioEngine: engine,
    );
    await app.init();
    addTearDown(app.dispose);

    expect(app.settings.smoothPauseFadeEnabled, isTrue);
    await app.playback.setVolume(0.8);
    expect(app.playback.snapshot.volume, closeTo(0.8, 1e-6));

    await app.playback.play(
      const Track(
        videoId: 'fade_1',
        title: 'Fade Track 1',
        duration: Duration(minutes: 3),
      ),
      origin: QueueOrigin.home,
    );
    engine.controlEvents.clear();
    engine.volumeHistory.clear();

    // 1. Pause fades engine volume smoothly down to 0.0 BEFORE pause(), while UI logical volume stays 0.80.
    await app.playback.pause();
    expect(app.playback.snapshot.phase, PlaybackPhase.paused);
    expect(app.playback.snapshot.volume, closeTo(0.8, 1e-6));
    expect(app.settings.localVolume, closeTo(0.8, 1e-6));
    expect(engine.volume, closeTo(0.0, 1e-6));
    expect(engine.pauseCalls, 1);
    final pauseIdx = engine.controlEvents.indexOf('pause');
    expect(pauseIdx, greaterThan(1));
    expect(engine.controlEvents[pauseIdx - 1], 'vol:0.00');

    // 2. Resume starts from 0.0, issues play(), and ramps smoothly back up to 0.80.
    engine.controlEvents.clear();
    await app.playback.resume();
    expect(app.playback.snapshot.phase, PlaybackPhase.playing);
    expect(app.playback.snapshot.volume, closeTo(0.8, 1e-6));
    expect(engine.volume, closeTo(0.8, 1e-6));
    final playIdx = engine.controlEvents.indexOf('play');
    expect(playIdx, greaterThan(0));
    expect(engine.controlEvents[playIdx - 1], 'vol:0.00');
    expect(engine.controlEvents.last, 'vol:0.80');

    // 3. Rapid play/pause toggle mid-fade cancels pause cleanly without issuing engine.pause().
    final pausesBeforeRapid = engine.pauseCalls;
    final pendingPause = app.playback.togglePlayPause();
    await Future<void>.delayed(const Duration(milliseconds: 35));
    await app.playback.togglePlayPause();
    await pendingPause;
    expect(engine.pauseCalls, pausesBeforeRapid);
    expect(app.playback.snapshot.phase, PlaybackPhase.playing);
    expect(app.playback.snapshot.volume, closeTo(0.8, 1e-6));
    expect(engine.volume, closeTo(0.8, 1e-6));

    // 4. Switching tracks while paused at 0% engine volume restores logical volume 0.80 cleanly.
    await app.playback.pause();
    expect(engine.volume, closeTo(0.0, 1e-6));
    await app.playback.play(
      const Track(
        videoId: 'fade_2',
        title: 'Fade Track 2',
        duration: Duration(minutes: 3),
      ),
      origin: QueueOrigin.home,
    );
    expect(app.playback.snapshot.volume, closeTo(0.8, 1e-6));
    expect(engine.volume, closeTo(0.8, 1e-6));

    // 5. User volume change during fade-out cancels fade and persists the user's new volume.
    final pauseDuringVolChange = app.playback.pause();
    await Future<void>.delayed(const Duration(milliseconds: 30));
    await app.playback.setVolume(0.45);
    await pauseDuringVolChange;
    expect(app.playback.snapshot.volume, closeTo(0.45, 1e-6));
    expect(app.settings.localVolume, closeTo(0.45, 1e-6));
    expect(engine.volume, closeTo(0.45, 1e-6));

    // 6. Disabling smoothPauseFadeEnabled persists and pauses immediately without ramping.
    await app.settings.setSmoothPauseFadeEnabled(false);
    await app.playback.play(
      const Track(
        videoId: 'fade_3',
        title: 'Fade Track 3',
        duration: Duration(minutes: 3),
      ),
      origin: QueueOrigin.home,
    );
    engine.controlEvents.clear();
    await app.playback.pause();
    expect(engine.controlEvents, ['pause']);
    expect(engine.volume, closeTo(0.45, 1e-6));

    final app2 = AppState(
      uiMode: UiMode.debug,
      config: AppConfig(playerIdentity: ClientIdentities.webRemix),
      credentialStore: InMemoryCredentialStore(),
      settingsStore: settingsStore,
      httpClient: mockHttp,
      audioEngine: FakeAudioEngine(),
    );
    await app2.init();
    addTearDown(app2.dispose);
    expect(app2.settings.smoothPauseFadeEnabled, isFalse);
    expect(app2.settings.localVolume, closeTo(0.45, 1e-6));
  });

  test('gapless preload refreshes an expired staged URL when entering the final 20-second lead window without duplicate requests', () async {
    var fakeNow = DateTime.now().toUtc();
    final engine = FakeAudioEngine();
    final resolveCounts = <String, int>{};

    final mockHttp = MockClient((req) async {
      if (req.url.path.endsWith('/player')) {
        final vid =
            (jsonDecode(req.body) as Map<String, dynamic>)['videoId'] as String;
        final attempt = (resolveCounts[vid] ?? 0) + 1;
        resolveCounts[vid] = attempt;
        return http.Response(
          jsonEncode(
            _playerResponseJson(
              vid,
              streamUrl:
                  'https://rr1.googlevideo.com/videoplayback?id=$vid&attempt=$attempt',
            ),
          ),
          200,
          headers: jsonHeaders,
        );
      }
      return http.Response('', 206);
    });

    final app = AppState(
      uiMode: UiMode.debug,
      config: AppConfig(playerIdentity: ClientIdentities.webRemix),
      credentialStore: InMemoryCredentialStore(),
      httpClient: mockHttp,
      audioEngine: engine,
      now: () => fakeNow,
    );
    await app.init();
    addTearDown(app.dispose);

    await app.queue.loadTracks(const [
      Track(
        videoId: 'gl_1',
        title: 'Long Mix 1',
        duration: Duration(minutes: 3),
      ),
      Track(
        videoId: 'gl_2',
        title: 'Next Track 2',
        duration: Duration(minutes: 3),
      ),
    ]);
    await Future<void>.delayed(const Duration(milliseconds: 30));
    expect(resolveCounts['gl_2'], 1);
    expect(engine.preloadedUris.last.queryParameters['attempt'], '1');

    // Mid-track ticks while URL is still valid must NOT duplicate /player calls.
    engine.emitDuration(const Duration(minutes: 3));
    engine.emitPosition(const Duration(minutes: 1));
    engine.emitPosition(const Duration(minutes: 2));
    await Future<void>.delayed(const Duration(milliseconds: 20));
    expect(resolveCounts['gl_2'], 1);

    // Advance clock past the 6-hour stream TTL (e.g. after long pause), then enter last 20s -> refreshes once!
    fakeNow = fakeNow.add(const Duration(hours: 7));
    engine.emitPosition(const Duration(minutes: 2, seconds: 45));
    engine.emitPosition(const Duration(minutes: 2, seconds: 46));
    await Future<void>.delayed(const Duration(milliseconds: 30));
    expect(resolveCounts['gl_2'], 2);
    expect(engine.preloadedUris.last.queryParameters['attempt'], '2');
  });
}
