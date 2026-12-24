import 'dart:convert';
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:ytmusic_client/core/config/app_config.dart';
import 'package:ytmusic_client/core/config/client_identity.dart';
import 'package:ytmusic_client/core/innertube/auth.dart';
import 'package:ytmusic_client/core/innertube/browse_adapter.dart';
import 'package:ytmusic_client/core/innertube/home_adapter.dart';
import 'package:ytmusic_client/core/innertube/innertube_client.dart';
import 'package:ytmusic_client/core/innertube/models/models.dart';
import 'package:ytmusic_client/core/innertube/player_adapter.dart';
import 'package:ytmusic_client/core/innertube/radio_adapter.dart';
import 'package:ytmusic_client/state/app_state.dart';
import 'package:ytmusic_client/state/commands.dart';
import 'package:ytmusic_client/state/models/models.dart' show UiMode;

import '../../helpers/fake_audio_engine.dart';

Map<String, dynamic> _loadFixture(String filename) {
  final file = File('test/fixtures/innertube/$filename');
  return jsonDecode(file.readAsStringSync()) as Map<String, dynamic>;
}

void main() {
  test('Music reload refreshes configuration once and prefers the signed-in client', () async {
    final store = InMemoryCredentialStore();
    final auth = SapisidHashAuth(store: store);
    await auth.importCookieHeader('SAPISID=fixture');
    var posts = 0;
    final httpClient = MockClient((req) async {
      expect(req.url.host, 'music.youtube.com');
      if (req.method == 'GET') {
        expect(req.headers.containsKey('Cookie'), isFalse);
        expect(req.url.path, '/watch');
        return http.Response(
          '{"INNERTUBE_CLIENT_VERSION":"1.20261213.01.00","STS":20500}',
          200,
        );
      }
      expect(req.headers['X-YouTube-Client-Name'], '67');
      expect(req.headers['Cookie'], contains('SAPISID=fixture'));
      if (++posts == 1) {
        return http.Response(
          '{"playabilityStatus":{"status":"UNPLAYABLE","reason":"Please reload the page"}}',
          200,
        );
      }
      final body = jsonDecode(req.body);
      expect(req.headers['X-YouTube-Client-Version'], '1.20261213.01.00');
      expect(body['context']['client']['clientVersion'], '1.20261213.01.00');
      expect(
        body['playbackContext']['contentPlaybackContext']['signatureTimestamp'],
        20500,
      );
      return http.Response(
        '{"playabilityStatus":{"status":"OK"},"streamingData":{"adaptiveFormats":[{"itag":140,"mimeType":"audio/mp4","url":"https://example.com/a"}]}}',
        200,
      );
    });
    final adapter = PlayerAdapter(
      InnerTubeClient(
        httpClient: httpClient,
        config: AppConfig(verifyStreamReachability: false),
        auth: auth,
        credentialStore: store,
      ),
    );
    final stream = await adapter.resolveStream('lQJQvEsVfZ0');
    expect(stream.preferredFormat?.itag, 140);
    expect(stream.httpHeaders.containsKey('Cookie'), isFalse);
    expect(posts, 2);
  });

  test('Nested YouTube Music channel controls resolve the right artist', () {
    final page = BrowseAdapter.parseArtistPageResponse({
      'header': {
        'musicImmersiveHeaderRenderer': {
          'buttons': [
            {
              'subscribeButtonRenderer': {
                'channelId': 'UCabc',
                'subscribed': true,
              },
            },
          ],
        },
      },
    }, browseId: 'other');
    expect(page.channelId, 'UCabc');
    expect(page.subscribed, isTrue);
  });
  test(
    'Playlist row identity and subscription readback are required',
    () async {
      final store = InMemoryCredentialStore();
      bool subscribed = false;
      bool reject = false;
      final calls = <String>[];
      final mock = MockClient((req) async {
        final path = req.url.path;
        calls.add(path);
        final data = jsonDecode(req.body) as Map;
        if (path.endsWith('edit_playlist')) {
          expect(data['actions'].single['setVideoId'], 'second');
          return http.Response(
            jsonEncode({
              'status': reject ? 'STATUS_FAILED' : 'STATUS_SUCCEEDED',
            }),
            200,
          );
        }
        if (path.endsWith('browse')) {
          return http.Response(
            jsonEncode({
              'header': {
                'musicImmersiveHeaderRenderer': {
                  'subscriptionButton': {
                    'subscribeButtonRenderer': {
                      'channelId': 'UC123',
                      'subscribed': subscribed,
                    },
                  },
                },
              },
            }),
            200,
          );
        }
        expect(data['channelIds'], ['UC123']);
        if (!reject) {
          subscribed = path.endsWith('/subscribe');
        }
        return http.Response('{}', 200);
      });
      final browse = BrowseAdapter(
        InnerTubeClient(
          httpClient: mock,
          config: AppConfig(
            playerIdentities: const [ClientIdentities.webRemix],
            verifyStreamReachability: false,
          ),
          auth: SapisidHashAuth(store: store),
          credentialStore: store,
        ),
      );
      const page = ArtistPage(browseId: 'UC123', name: 'Test');
      expect(await browse.subscribe(page, true), isTrue);
      reject = true;
      expect(await browse.subscribe(page, false), isFalse);
      reject = false;
      expect(await browse.subscribe(page, false), isTrue);
      final row = extractTrackFromResponsiveListItem({
        'playlistItemData': {'videoId': 'a', 'playlistSetVideoId': 'second'},
        'flexColumns': [
          {
            'musicResponsiveListItemFlexColumnRenderer': {
              'text': {
                'runs': [
                  {'text': 'Song'},
                ],
              },
            },
          },
        ],
      })!;
      expect(await browse.removeTrackFromPlaylist('pl', row), isTrue);
      reject = true;
      expect(await browse.removeTrackFromPlaylist('pl', row), isFalse);
      final n = calls.length;
      expect(
        await browse.removeTrackFromPlaylist(
          'pl',
          const Track(videoId: 'a', title: 'Song'),
        ),
        isFalse,
      );
      expect(calls, hasLength(n));
    },
  );

  group('HomeAdapter', () {
    test('parses synthetic FEmusic_home and continuation fixtures', () {
      final homeJson = _loadFixture('home.json');
      final feed = HomeAdapter.parseHomeResponse(homeJson);

      expect(feed.rows.length, greaterThanOrEqualTo(2));
      expect(feed.continuation, isNotNull);
      expect(feed.rows.every((r) => r.items.isNotEmpty), isTrue);

      final contJson = _loadFixture('home_continuation.json');
      final nextFeed = HomeAdapter.parseHomeResponse(contJson);
      expect(nextFeed.rows.length, greaterThanOrEqualTo(1));
      expect(nextFeed.continuation, isNotNull);
    });

    test('parses musicResponsiveListItemRenderer tracks and skips malformed items', () {
      final json = <String, dynamic>{
        'contents': {
          'singleColumnBrowseResultsRenderer': {
            'tabs': [
              {
                'tabRenderer': {
                  'content': {
                    'sectionListRenderer': {
                      'contents': [
                        {
                          'musicShelfRenderer': {
                            'title': {
                              'runs': [
                                {'text': 'Quick picks'},
                              ],
                            },
                            'contents': [
                              // Malformed item without flexColumns should be skipped cleanly.
                              {'musicResponsiveListItemRenderer': {}},
                              {
                                'unknownRenderer': {'foo': 'bar'},
                              },
                              {
                                'musicResponsiveListItemRenderer': {
                                  'playlistItemData': {
                                    'videoId': 'vid12345678',
                                  },
                                  'badges': [
                                    {
                                      'musicInlineBadgeRenderer': {
                                        'icon': {
                                          'iconType': 'MUSIC_EXPLICIT_BADGE',
                                        },
                                      },
                                    },
                                  ],
                                  'flexColumns': [
                                    {
                                      'musicResponsiveListItemFlexColumnRenderer': {
                                        'text': {
                                          'runs': [
                                            {
                                              'text': 'Midnight Track',
                                              'navigationEndpoint': {
                                                'watchEndpoint': {
                                                  'videoId': 'vid12345678',
                                                  'watchEndpointMusicSupportedConfigs': {
                                                    'watchEndpointMusicConfig':
                                                        {
                                                          'musicVideoType': 'MUSIC_VIDEO_TYPE_ATV',
                                                        },
                                                  },
                                                },
                                              },
                                            },
                                          ],
                                        },
                                      },
                                    },
                                    {
                                      'musicResponsiveListItemFlexColumnRenderer': {
                                        'text': {
                                          'runs': [
                                            {
                                              'text': 'Artist One',
                                              'navigationEndpoint': {
                                                'browseEndpoint': {
                                                  'browseId': 'UCartist1',
                                                  'browseEndpointContextSupportedConfigs': {
                                                    'browseEndpointContextMusicConfig':
                                                        {
                                                          'pageType': 'MUSIC_PAGE_TYPE_ARTIST',
                                                        },
                                                  },
                                                },
                                              },
                                            },
                                            {'text': ' • '},
                                            {
                                              'text': 'Album One',
                                              'navigationEndpoint': {
                                                'browseEndpoint': {
                                                  'browseId': 'MPREb_album1',
                                                  'browseEndpointContextSupportedConfigs': {
                                                    'browseEndpointContextMusicConfig':
                                                        {
                                                          'pageType': 'MUSIC_PAGE_TYPE_ALBUM',
                                                        },
                                                  },
                                                },
                                              },
                                            },
                                            {'text': ' • '},
                                            {'text': '3:42'},
                                          ],
                                        },
                                      },
                                    },
                                  ],
                                },
                              },
                            ],
                          },
                        },
                      ],
                    },
                  },
                },
              },
            ],
          },
        },
      };

      final feed = HomeAdapter.parseHomeResponse(json);
      expect(feed.rows, hasLength(1));
      expect(feed.rows.first.title, 'Quick picks');
      expect(feed.rows.first.items, hasLength(1));

      final item = feed.rows.first.items.first as FeedTrack;
      expect(item.track.videoId, 'vid12345678');
      expect(item.track.title, 'Midnight Track');
      expect(item.track.artists.first.name, 'Artist One');
      expect(item.track.artists.first.id, 'UCartist1');
      expect(item.track.album?.name, 'Album One');
      expect(item.track.duration, const Duration(minutes: 3, seconds: 42));
      expect(item.track.explicit, isTrue);
      expect(item.track.videoType, 'MUSIC_VIDEO_TYPE_ATV');
    });
  });

  group('RadioAdapter', () {
    test('parses live radio_initial (50 tracks + MPLY lyrics) and radio_continuation (49 tracks)', () {
      final initial = RadioAdapter.parseRadioResponse(
        _loadFixture('radio_initial.json'),
      );
      expect(initial.tracks.length, greaterThanOrEqualTo(25));
      expect(initial.continuation, isNotNull);
      expect(initial.lyricsBrowseId, startsWith('MPLY'));
      expect(initial.relatedBrowseId, startsWith('MPTR'));
      expect(initial.chips.length, greaterThanOrEqualTo(4));
      expect(initial.chips.first.label, 'All');
      expect(initial.chips.first.isSelected, isTrue);
      expect(initial.chips.first.playlistId, isNotEmpty);

      final cont = RadioAdapter.parseRadioResponse(
        _loadFixture('radio_continuation.json'),
      );
      expect(cont.tracks.length, greaterThanOrEqualTo(25));
      expect(
        initial.tracks.length + cont.tracks.length,
        greaterThanOrEqualTo(50),
      );

      final first = initial.tracks.first;
      expect(first.videoId, isNotEmpty);
      expect(first.title, isNotEmpty);
      expect(first.artists, isNotEmpty);
      expect(first.duration, greaterThan(Duration.zero));
    });

    test(
      'supports playlistPanelVideoWrapperRenderer and skips broken entries',
      () {
        final json = <String, dynamic>{
          'continuationContents': {
            'playlistPanelContinuation': {
              'contents': [
                {
                  'playlistPanelVideoRenderer': {
                    'title': {'runs': []},
                  },
                },
                {
                  'playlistPanelVideoWrapperRenderer': {
                    'primaryRenderer': {
                      'playlistPanelVideoRenderer': {
                        'videoId': 'wrap_vid_01',
                        'title': {
                          'runs': [
                            {'text': 'Wrapped Track'},
                          ],
                        },
                        'shortBylineText': {
                          'runs': [
                            {'text': 'Wrapped Artist'},
                          ],
                        },
                        'lengthText': {
                          'runs': [
                            {'text': '4:05'},
                          ],
                        },
                      },
                    },
                  },
                },
              ],
            },
          },
        };

        final page = RadioAdapter.parseRadioResponse(json);
        expect(page.tracks, hasLength(1));
        expect(page.tracks.first.videoId, 'wrap_vid_01');
        expect(page.tracks.first.title, 'Wrapped Track');
        expect(page.tracks.first.artists.first.name, 'Wrapped Artist');
        expect(
          page.tracks.first.duration,
          const Duration(minutes: 4, seconds: 5),
        );
      },
    );
  });

  group('PlayerAdapter', () {
    test('filters audio-only formats, sorts Opus then AAC, extracts loudness and playbackTracking', () {
      final resolvedAt = DateTime.utc(2026, 12, 10, 12, 0, 0);
      final info = PlayerAdapter.parsePlayerResponse(
        _loadFixture('player_ok.json'),
        requestedVideoId: 'fRyhqobl0sk',
        cpn: 'TestCpn123456789',
        resolvedAt: resolvedAt,
      );

      expect(info.videoId, 'fRyhqobl0sk');
      expect(info.origin, StreamOrigin.stream);
      // Video format (248) and cipher-only format (250) must be excluded.
      expect(info.audioFormats.map((f) => f.itag).toList(), [251, 249, 140]);

      final best = info.preferredFormat!;
      expect(best.itag, 251);
      expect(best.codec, 'opus');
      expect(best.bitrate, 142800);
      expect(best.sampleRate, 48000);
      expect(best.channels, 2);
      expect(best.contentLength, 4298120);
      expect(best.loudnessDb, -2.4);

      expect(info.loudness.trackLoudnessDb, -2.4);
      expect(info.loudness.perFormatAvailable, isTrue);

      expect(
        info.expiresAt,
        DateTime.fromMillisecondsSinceEpoch(1799600000 * 1000, isUtc: true),
      );

      final tracking = info.playbackTracking!;
      expect(tracking.cpn, 'TestCpn123456789');
      expect(tracking.hasAnyUrl, isTrue);
      expect(tracking.videostatsPlaybackUrl, contains('/api/stats/playback'));
      expect(tracking.videostatsWatchtimeUrl, contains('/api/stats/watchtime'));
      expect(tracking.videostatsDelayplayUrl, contains('/api/stats/delayplay'));
      expect(tracking.ptrackingUrl, contains('/ptracking'));
      expect(tracking.atrUrl, contains('/api/stats/atr'));
    });

    test(
      'maps sample player_login_required fixture to InnerTubeAuthException',
      () {
        expect(
          () => PlayerAdapter.parsePlayerResponse(
            _loadFixture('player_login_required.json'),
            requestedVideoId: 'fRyhqobl0sk',
            cpn: 'TestCpn123456789',
          ),
          throwsA(isA<InnerTubeAuthException>()),
        );
      },
    );

    test(
      'maps sample player_unplayable fixture to InnerTubeUnavailableException',
      () {
        expect(
          () => PlayerAdapter.parsePlayerResponse(
            _loadFixture('player_unplayable.json'),
            requestedVideoId: 'fRyhqobl0sk',
            cpn: 'TestCpn123456789',
          ),
          throwsA(
            isA<InnerTubeUnavailableException>()
                .having((e) => e.videoId, 'videoId', 'fRyhqobl0sk')
                .having(
                  (e) => e.playabilityStatus,
                  'playabilityStatus',
                  'UNPLAYABLE',
                ),
          ),
        );
      },
    );

    test(
      'falls back to expiresInSeconds when URL lacks expire query param',
      () {
        final resolvedAt = DateTime.utc(2026, 12, 10, 10, 0, 0);
        final info = PlayerAdapter.parsePlayerResponse(
          {
            'playabilityStatus': {'status': 'OK'},
            'streamingData': {
              'expiresInSeconds': '3600',
              'adaptiveFormats': [
                {
                  'itag': 140,
                  'url':
                      'https://example.googlevideo.com/videoplayback?itag=140',
                  'mimeType': 'audio/mp4; codecs="mp4a.40.2"',
                  'bitrate': 128000,
                },
              ],
            },
          },
          requestedVideoId: 'abc',
          cpn: '0123456789abcdef',
          resolvedAt: resolvedAt,
        );

        expect(info.expiresAt, resolvedAt.add(const Duration(seconds: 3600)));
        expect(info.loudness.trackLoudnessDb, isNull);
        expect(info.loudness.perFormatAvailable, isFalse);
      },
    );

    test('falls back to next ClientIdentity and format when Range probe returns HTTP 403', () async {
      final probeRequests = <http.Request>[];
      const jsonHeaders = {'content-type': 'application/json; charset=utf-8'};

      final mockHttp = MockClient((req) async {
        if (req.url.path.endsWith('/player')) {
          final clientId = req.headers['X-YouTube-Client-Name'];
          if (clientId == ClientIdentities.webRemix.clientIdHeader) {
            return http.Response(
              jsonEncode({
                'playabilityStatus': {'status': 'OK'},
                'streamingData': {
                  'adaptiveFormats': [
                    {
                      'itag': 251,
                      'url': 'https://rr1.googlevideo.com/videoplayback?c=WEB_REMIX&itag=251',
                      'mimeType': 'audio/webm; codecs="opus"',
                      'bitrate': 142000,
                    },
                  ],
                },
              }),
              200,
              headers: jsonHeaders,
            );
          }
          if (clientId == ClientIdentities.android.clientIdHeader) {
            return http.Response(
              jsonEncode({
                'playabilityStatus': {'status': 'OK'},
                'playerConfig': {
                  'audioConfig': {'loudnessDb': -1.5},
                },
                'streamingData': {
                  'adaptiveFormats': [
                    {
                      'itag': 251,
                      'url': 'https://rr1.googlevideo.com/videoplayback?c=ANDROID&itag=251',
                      'mimeType': 'audio/webm; codecs="opus"',
                      'bitrate': 148000,
                    },
                    {
                      'itag': 140,
                      'url': 'https://rr1.googlevideo.com/videoplayback?c=ANDROID&itag=140',
                      'mimeType': 'audio/mp4; codecs="mp4a.40.2"',
                      'bitrate': 129000,
                    },
                  ],
                },
              }),
              200,
              headers: jsonHeaders,
            );
          }
        }

        if (req.url.host.endsWith('googlevideo.com')) {
          probeRequests.add(req);
          if (req.url.queryParameters['c'] == 'ANDROID' &&
              req.url.queryParameters['itag'] == '140') {
            return http.Response('', 206);
          }
          return http.Response('Forbidden', 403);
        }

        return http.Response('not found', 404);
      });

      final store = InMemoryCredentialStore();
      final client = InnerTubeClient(
        httpClient: mockHttp,
        config: AppConfig(
          playerIdentities: const [
            ClientIdentities.webRemix,
            ClientIdentities.android,
          ],
          verifyStreamReachability: true,
        ),
        auth: SapisidHashAuth(store: store),
        credentialStore: store,
      );

      final adapter = PlayerAdapter(client);
      final info = await adapter.resolveStream('vid_fallback_1');

      expect(info.resolvedByClient, 'ANDROID');
      expect(info.preferredFormat?.itag, 140);
      expect(
        info.httpHeaders['User-Agent'],
        ClientIdentities.android.userAgent,
      );
      expect(info.httpHeaders.containsKey('Origin'), isFalse);
      expect(
        info.resolutionLogs.any(
          (l) => l.contains('WEB_REMIX') && l.contains('403'),
        ),
        isTrue,
      );
      expect(
        info.resolutionLogs.any(
          (l) => l.contains('ANDROID itag=140') && l.contains('206'),
        ),
        isTrue,
      );
      expect(
        probeRequests.any((r) => r.headers['Range'] == 'bytes=0-'),
        isTrue,
      );
    });

    test('VISIONOS sends full device context, bootstraps visitorData, and omits WEB_REMIX cookies', () async {
      expect(
        ClientIdentities.defaultPlayerFallbackChain.first,
        ClientIdentities.visionOs,
      );

      http.Request? capturedPlayerReq;
      const jsonHeaders = {'content-type': 'application/json; charset=utf-8'};

      final mockHttp = MockClient((req) async {
        if (req.url.path == '/sw.js_data') {
          return http.Response(
            ')]}\'\n[[["Cg9WaXNpb3NPc1Zpc2l0b3JEYXRhVGVzdA%3D%3D"]]]',
            200,
          );
        }
        if (req.url.path.endsWith('/player')) {
          capturedPlayerReq = req;
          return http.Response(
            jsonEncode({
              'playabilityStatus': {'status': 'OK'},
              'streamingData': {
                'adaptiveFormats': [
                  {
                    'itag': 251,
                    'url': 'https://rr1.googlevideo.com/videoplayback?c=VISIONOS&itag=251',
                    'mimeType': 'audio/webm; codecs="opus"',
                    'bitrate': 142322,
                    'contentLength': '4875947',
                  },
                ],
              },
            }),
            200,
            headers: jsonHeaders,
          );
        }
        if (req.url.host.endsWith('googlevideo.com')) {
          return http.Response('', 206);
        }
        return http.Response('not found', 404);
      });

      final store = InMemoryCredentialStore();
      final auth = SapisidHashAuth(store: store);
      await auth.importCookieHeader('SAPISID=secret_sapisid; SID=secret_sid');
      expect(auth.isAuthenticated, isTrue);

      final client = InnerTubeClient(
        httpClient: mockHttp,
        config: AppConfig(
          playerIdentities: const [ClientIdentities.visionOs],
          verifyStreamReachability: true,
        ),
        auth: auth,
        credentialStore: store,
      );

      final adapter = PlayerAdapter(client);
      final info = await adapter.resolveStream('RAut3N1uZuI');

      expect(info.resolvedByClient, 'VISIONOS');
      expect(info.preferredFormat?.itag, 251);
      expect(
        info.httpHeaders['User-Agent'],
        ClientIdentities.visionOs.userAgent,
      );
      expect(info.httpHeaders['Origin'], 'https://www.youtube.com');
      expect(info.httpHeaders['Referer'], 'https://www.youtube.com/');

      final req = capturedPlayerReq!;
      expect(req.url.host, 'www.youtube.com');
      expect(req.headers['X-YouTube-Client-Name'], '101');
      expect(
        req.headers['X-YouTube-Client-Version'],
        ClientIdentities.visionOs.clientVersion,
      );
      expect(
        req.headers['X-Goog-Visitor-Id'],
        'Cg9WaXNpb3NPc1Zpc2l0b3JEYXRhVGVzdA%3D%3D',
      );
      // Must NOT leak WEB_REMIX cookies when sendAuthCookies == false.
      expect(req.headers.containsKey('Authorization'), isFalse);
      expect(req.headers.containsKey('Cookie'), isFalse);

      final payload = jsonDecode(req.body) as Map<String, dynamic>;
      final ctxClient =
          (payload['context'] as Map<String, dynamic>)['client']
              as Map<String, dynamic>;
      expect(ctxClient['clientName'], 'VISIONOS');
      expect(ctxClient['deviceMake'], 'Apple');
      expect(ctxClient['deviceModel'], 'RealityDevice17,1');
      expect(ctxClient['osName'], 'visionOS');
      expect(ctxClient['osVersion'], '1.3.21O771');
      expect(ctxClient['userAgent'], ClientIdentities.visionOs.userAgent);
      expect(
        ctxClient['visitorData'],
        'Cg9WaXNpb3NPc1Zpc2l0b3JEYXRhVGVzdA%3D%3D',
      );
    });

    test('rejects format failing mid-file Range:bytes=524288-589823 (403) and falls back to next client', () async {
      final probedRanges = <String>[];
      const jsonHeaders = {'content-type': 'application/json; charset=utf-8'};

      final mockHttp = MockClient((req) async {
        if (req.url.path.endsWith('/player')) {
          final clientId = req.headers['X-YouTube-Client-Name'];
          if (clientId == ClientIdentities.android.clientIdHeader) {
            return http.Response(
              jsonEncode({
                'playabilityStatus': {'status': 'OK'},
                'streamingData': {
                  'adaptiveFormats': [
                    {
                      'itag': 251,
                      'url': 'https://rr1.googlevideo.com/videoplayback?c=ANDROID&itag=251',
                      'mimeType': 'audio/webm; codecs="opus"',
                      'bitrate': 148000,
                      'contentLength': '3500000',
                    },
                  ],
                },
              }),
              200,
              headers: jsonHeaders,
            );
          }
          return http.Response(
            jsonEncode({
              'playabilityStatus': {'status': 'OK'},
              'streamingData': {
                'adaptiveFormats': [
                  {
                    'itag': 251,
                    'url': 'https://rr1.googlevideo.com/videoplayback?c=VISIONOS&itag=251',
                    'mimeType': 'audio/webm; codecs="opus"',
                    'bitrate': 142000,
                    'contentLength': '3500000',
                  },
                ],
              },
            }),
            200,
            headers: jsonHeaders,
          );
        }

        if (req.url.host.endsWith('googlevideo.com')) {
          final range = req.headers['Range'] ?? '';
          probedRanges.add('${req.url.queryParameters['c']}:$range');
          if (req.url.queryParameters['c'] == 'ANDROID' &&
              range == PlayerAdapter.midFileProbeRange) {
            return http.Response('Forbidden past 512KB', 403);
          }
          return http.Response('', 206);
        }

        return http.Response('not found', 404);
      });

      final store = InMemoryCredentialStore();
      await store.writeVisitorData('Cg9TestVisitorDataAlreadyCached12345');
      final client = InnerTubeClient(
        httpClient: mockHttp,
        config: AppConfig(
          playerIdentities: const [
            ClientIdentities.android,
            ClientIdentities.visionOs,
          ],
          verifyStreamReachability: true,
        ),
        auth: SapisidHashAuth(store: store),
        credentialStore: store,
      );

      final adapter = PlayerAdapter(client);
      final info = await adapter.resolveStream('vid_mid_probe');

      expect(info.resolvedByClient, 'VISIONOS');
      expect(
        probedRanges,
        containsAllInOrder([
          'ANDROID:bytes=0-',
          'ANDROID:${PlayerAdapter.midFileProbeRange}',
          'VISIONOS:bytes=0-',
          'VISIONOS:${PlayerAdapter.midFileProbeRange}',
        ]),
      );
      expect(
        info.resolutionLogs.any(
          (l) =>
              l.contains('ANDROID') &&
              l.contains('524288-589823') &&
              l.contains('403'),
        ),
        isTrue,
      );
    });

    test('falls back to streamingData.hlsManifestUrl when adaptiveFormats only has signatureCipher', () async {
      const hlsUrl =
          'https://manifest.googlevideo.com/api/manifest/hls_variant/id/test123/index.m3u8';
      final cipherOnlyPayload = <String, dynamic>{
        'playabilityStatus': {'status': 'OK'},
        'streamingData': {
          'expiresInSeconds': '21600',
          'hlsManifestUrl': hlsUrl,
          'adaptiveFormats': [
            {
              'itag': 251,
              'signatureCipher': 's=abc&sp=sig&url=https%3A%2F%2Fexample.com',
              'mimeType': 'audio/webm; codecs="opus"',
              'bitrate': 142000,
            },
          ],
        },
      };

      // 1. Pure parser produces application/x-mpegURL fallback AudioFormat.
      final parsed = PlayerAdapter.parsePlayerResponse(
        cipherOnlyPayload,
        requestedVideoId: 'vid_hls_1',
        cpn: 'TestCpnHls123456',
      );
      expect(parsed.audioFormats, hasLength(1));
      expect(parsed.preferredFormat?.mime, PlayerAdapter.hlsMimeType);
      expect(parsed.preferredFormat?.codec, 'hls');
      expect(parsed.preferredFormat?.url, hlsUrl);

      // 2. Full resolveStream probes HLS manifest with plain GET (no Range header).
      http.Request? capturedHlsProbe;
      const jsonHeaders = {'content-type': 'application/json; charset=utf-8'};
      final mockHttp = MockClient((req) async {
        if (req.url.path.endsWith('/player')) {
          return http.Response(
            jsonEncode(cipherOnlyPayload),
            200,
            headers: jsonHeaders,
          );
        }
        if (req.url.toString() == hlsUrl) {
          capturedHlsProbe = req;
          return http.Response('#EXTM3U\n', 200);
        }
        return http.Response('not found', 404);
      });

      final store = InMemoryCredentialStore();
      await store.writeVisitorData('Cg9TestVisitorDataAlreadyCached12345');
      final client = InnerTubeClient(
        httpClient: mockHttp,
        config: AppConfig(
          playerIdentities: const [ClientIdentities.visionOs],
          verifyStreamReachability: true,
        ),
        auth: SapisidHashAuth(store: store),
        credentialStore: store,
      );

      final resolved = await PlayerAdapter(client).resolveStream('vid_hls_1');
      expect(resolved.resolvedByClient, 'VISIONOS');
      expect(resolved.preferredFormat?.mime, 'application/x-mpegURL');
      expect(resolved.preferredFormat?.url, hlsUrl);
      expect(capturedHlsProbe, isNotNull);
      expect(capturedHlsProbe!.headers.containsKey('Range'), isFalse);
      expect(
        capturedHlsProbe!.headers['User-Agent'],
        ClientIdentities.visionOs.userAgent,
      );
    });
  });

  group('State wiring over mocked fixtures', () {
    test('surfaces AuthRequired after auth clear and resolves radio + stream cleanly', () async {
      final homeFixture = File('test/fixtures/innertube/home.json')
          .readAsStringSync();
      final radioFixture = File('test/fixtures/innertube/radio_initial.json')
          .readAsStringSync();
      final radioContFixture = File(
        'test/fixtures/innertube/radio_continuation.json',
      ).readAsStringSync();
      final playerOkFixture = File('test/fixtures/innertube/player_ok.json')
          .readAsStringSync();
      final playerLoginFixture = File(
        'test/fixtures/innertube/player_login_required.json',
      ).readAsStringSync();

      const jsonHeaders = {'content-type': 'application/json; charset=utf-8'};
      final mockHttp = MockClient((request) async {
        final path = request.url.path;
        if (path.endsWith('/browse')) {
          return http.Response(homeFixture, 200, headers: jsonHeaders);
        }
        if (path.endsWith('/next')) {
          final body = jsonDecode(request.body) as Map<String, dynamic>;
          if (body.containsKey('continuation')) {
            return http.Response(radioContFixture, 200, headers: jsonHeaders);
          }
          return http.Response(radioFixture, 200, headers: jsonHeaders);
        }
        if (path.endsWith('/player')) {
          final hasAuth = request.headers.containsKey('Authorization');
          return http.Response(
            hasAuth ? playerOkFixture : playerLoginFixture,
            200,
            headers: jsonHeaders,
          );
        }
        if (request.url.host.endsWith('googlevideo.com')) {
          return http.Response('', 206);
        }
        return http.Response('not found', 404);
      });

      final appState = AppState(
        uiMode: UiMode.debug,
        config: AppConfig(playerIdentity: ClientIdentities.webRemix),
        credentialStore: InMemoryCredentialStore(),
        httpClient: mockHttp,
        audioEngine: FakeAudioEngine(),
      );
      await appState.init();
      addTearDown(appState.dispose);

      // 1. Anonymous home & radio work; anonymous player returns AuthRequired.
      final homeRes = await appState.home.refresh();
      expect(homeRes.ok, isTrue);
      expect(appState.home.snapshot.feed!.rows.length, greaterThanOrEqualTo(2));

      final radioRes = await appState.queue.startRadio(
        const Track(videoId: 'fRyhqobl0sk', title: 'Seed'),
        autoPlay: false,
      );
      expect(radioRes.ok, isTrue);
      final contRes = await appState.queue.loadMoreRadio();
      expect(contRes.ok, isTrue);
      expect(appState.queue.snapshot.items.length, greaterThanOrEqualTo(50));

      final anonPlayerRes = await appState.playback.resolveStreamByVideoId(
        'fRyhqobl0sk',
      );
      expect(anonPlayerRes, isA<CommandFailure>());
      expect((anonPlayerRes as CommandFailure).failure, isA<AuthRequired>());

      // 2. Import cookies -> signed player succeeds and calculates loudness trim.
      final importRes = await appState.settings.importCookieHeader(
        'SAPISID=test_cookie_val; SID=sid_val',
      );
      expect(importRes.ok, isTrue);
      expect(appState.settings.authStatus.isAuthenticated, isTrue);

      final signedPlayerRes = await appState.playback.resolveStreamByVideoId(
        'fRyhqobl0sk',
      );
      expect(signedPlayerRes.ok, isTrue);
      expect(appState.playback.lastResolvedStream?.preferredFormat?.itag, 251);
      expect(
        appState.playback.snapshot.appliedVolumeTrimDb,
        closeTo(2.4, 0.001),
      );

      // 3. Clear auth -> immediately returns to anonymous and surfaces AuthRequired again.
      await appState.settings.clearAuth();
      expect(appState.settings.authStatus.isAuthenticated, isFalse);

      final revokedRes = await appState.playback.resolveStreamByVideoId(
        'fRyhqobl0sk',
      );
      expect(revokedRes, isA<CommandFailure>());
      expect((revokedRes as CommandFailure).failure, isA<AuthRequired>());
    });
  });

  group('BrowseAdapter account/account_menu parsing', () {
    test('parses displayName, handle, and highest-res avatar URL', () {
      final json = <String, dynamic>{
        'actions': [
          {
            'openPopupAction': {
              'popup': {
                'multiPageMenuRenderer': {
                  'header': {
                    'activeAccountHeaderRenderer': {
                      'accountName': {
                        'runs': [
                          {'text': 'Sam Taylor'},
                        ],
                      },
                      'channelHandle': {
                        'runs': [
                          {'text': '@samplelistener'},
                        ],
                      },
                      'accountPhoto': {
                        'thumbnails': [
                          {
                            'url': '//lh3.googleusercontent.com/small=s64',
                            'width': 64,
                            'height': 64,
                          },
                          {
                            'url': '//lh3.googleusercontent.com/large=s256',
                            'width': 256,
                            'height': 256,
                          },
                        ],
                      },
                    },
                  },
                },
              },
            },
          },
        ],
      };

      final profile = BrowseAdapter.parseAccountMenuResponse(json);
      expect(profile, isNotNull);
      expect(profile!.displayName, 'Sam Taylor');
      expect(profile.accountHandle, '@samplelistener');
      expect(profile.avatarUrl, 'https://lh3.googleusercontent.com/large=s256');
    });

    test('handles missing avatar gracefully and returns null on anonymous/empty response', () {
      final noAvatarJson = <String, dynamic>{
        'actions': [
          {
            'openPopupAction': {
              'popup': {
                'multiPageMenuRenderer': {
                  'header': {
                    'activeAccountHeaderRenderer': {
                      'accountName': {
                        'runs': [
                          {'text': 'Demo User'},
                        ],
                      },
                    },
                  },
                },
              },
            },
          },
        ],
      };

      final profile = BrowseAdapter.parseAccountMenuResponse(noAvatarJson);
      expect(profile, isNotNull);
      expect(profile!.displayName, 'Demo User');
      expect(profile.avatarUrl, isNull);

      expect(BrowseAdapter.parseAccountMenuResponse(const {}), isNull);
      expect(
        BrowseAdapter.parseAccountMenuResponse({'actions': <dynamic>[]}),
        isNull,
      );
    });
  });

  group('Phase 7.4 video stream & paired music video extraction', () {
    test('PlayerAdapter extracts best non-AV1 MP4/WebM videoStreamUrl and sets hasVideo false on audio-only responses', () {
      final withVideoJson = <String, dynamic>{
        'playabilityStatus': {'status': 'OK'},
        'videoDetails': {
          'videoId': 'vid_mv_0001',
          'title': 'Official Video Track',
          'lengthSeconds': '200',
        },
        'streamingData': {
          'expiresInSeconds': '21540',
          'adaptiveFormats': [
            {
              'itag': 251,
              'url': 'https://rr1.googlevideo.com/videoplayback?itag=251',
              'mimeType': 'audio/webm; codecs="opus"',
              'bitrate': 135000,
            },
            {
              'itag': 399,
              'url': 'https://rr1.googlevideo.com/videoplayback?itag=399',
              'mimeType': 'video/mp4; codecs="av01.0.08M.08"',
              'width': 1920,
              'height': 1080,
              'bitrate': 1600000,
            },
            {
              'itag': 136,
              'url': 'https://rr1.googlevideo.com/videoplayback?itag=136',
              'mimeType': 'video/mp4; codecs="avc1.4d401f"',
              'width': 1280,
              'height': 720,
              'bitrate': 950000,
            },
            {
              'itag': 134,
              'url': 'https://rr1.googlevideo.com/videoplayback?itag=134',
              'mimeType': 'video/mp4; codecs="avc1.4d401e"',
              'width': 640,
              'height': 360,
              'bitrate': 450000,
            },
          ],
        },
      };

      final info = PlayerAdapter.parsePlayerResponse(
        withVideoJson,
        requestedVideoId: 'vid_mv_0001',
        cpn: 'TestCpn123456789',
        resolvedAt: DateTime.utc(2026, 12, 11),
      );
      expect(info.hasVideo, isTrue);
      expect(
        info.videoStreamUrl,
        'https://rr1.googlevideo.com/videoplayback?itag=136',
      );

      final audioOnlyJson = <String, dynamic>{
        'playabilityStatus': {'status': 'OK'},
        'videoDetails': {
          'videoId': 'vid_aud_001',
          'title': 'Audio Only Track',
          'lengthSeconds': '180',
        },
        'streamingData': {
          'expiresInSeconds': '21540',
          'adaptiveFormats': [
            {
              'itag': 251,
              'url': 'https://rr1.googlevideo.com/videoplayback?itag=251',
              'mimeType': 'audio/webm; codecs="opus"',
              'bitrate': 135000,
            },
          ],
        },
      };
      final audioOnly = PlayerAdapter.parsePlayerResponse(
        audioOnlyJson,
        requestedVideoId: 'vid_aud_001',
        cpn: 'TestCpn123456789',
        resolvedAt: DateTime.utc(2026, 12, 11),
      );
      expect(audioOnly.hasVideo, isFalse);
      expect(audioOnly.videoStreamUrl, isNull);
    });

    test('RadioAdapter extracts pairedVideoId from playlistPanelVideoWrapperRenderer counterpart', () {
      final json = <String, dynamic>{
        'continuationContents': {
          'playlistPanelContinuation': {
            'contents': [
              {
                'playlistPanelVideoWrapperRenderer': {
                  'primaryRenderer': {
                    'playlistPanelVideoRenderer': {
                      'videoId': 'atv_song_01',
                      'title': {
                        'runs': [
                          {'text': 'Song With Paired MV'},
                        ],
                      },
                      'shortBylineText': {
                        'runs': [
                          {'text': 'Paired Artist'},
                        ],
                      },
                      'lengthText': {
                        'runs': [
                          {'text': '3:25'},
                        ],
                      },
                    },
                  },
                  'counterpart': [
                    {
                      'counterpartRenderer': {
                        'playlistPanelVideoRenderer': {
                          'videoId': 'omv_video01',
                          'title': {
                            'runs': [
                              {'text': 'Song With Paired MV (Official Video)'},
                            ],
                          },
                        },
                      },
                    },
                  ],
                },
              },
            ],
          },
        },
      };

      final page = RadioAdapter.parseRadioResponse(json);
      expect(page.tracks, hasLength(1));
      expect(page.tracks.first.videoId, 'atv_song_01');
      expect(page.tracks.first.pairedVideoId, 'omv_video01');
    });

    test('PlayerAdapter.extractVideoStreamUrls skips signatureCipher-only entries and resolveVideoStreamUrl returns verified URL + matching headers', () async {
      final json = <String, dynamic>{
        'playabilityStatus': {'status': 'OK'},
        'streamingData': {
          'adaptiveFormats': [
            {
              'itag': 136,
              'signatureCipher': 's=encrypted&sp=sig&url=https://blocked',
              'mimeType': 'video/mp4; codecs="avc1.4d401f"',
              'width': 1280,
              'height': 720,
            },
            {
              'itag': 135,
              'url': 'https://rr2.googlevideo.com/videoplayback?itag=135',
              'mimeType': 'video/mp4; codecs="avc1.4d401e"',
              'width': 854,
              'height': 480,
            },
          ],
          'formats': [
            {
              'itag': 18,
              'url': 'https://rr2.googlevideo.com/videoplayback?itag=18',
              'mimeType': 'video/mp4; codecs="avc1.42001E, mp4a.40.2"',
              'width': 640,
              'height': 360,
            },
          ],
        },
      };

      final urls = PlayerAdapter.extractVideoStreamUrls(json);
      expect(urls, [
        'https://rr2.googlevideo.com/videoplayback?itag=135',
        'https://rr2.googlevideo.com/videoplayback?itag=18',
      ]);

      final probedHeaders = <Map<String, String>>[];
      final mockHttp = MockClient((req) async {
        if (req.url.path.endsWith('/player')) {
          return http.Response(jsonEncode(json), 200);
        }
        if (req.url.host == 'rr2.googlevideo.com') {
          probedHeaders.add(Map<String, String>.from(req.headers));
          if (req.url.queryParameters['itag'] == '135') {
            return http.Response('Forbidden', 403);
          }
          return http.Response('', 206);
        }
        return http.Response('{}', 200);
      });

      final credStore = InMemoryCredentialStore();
      final auth = SapisidHashAuth(store: credStore);
      final client = InnerTubeClient(
        httpClient: mockHttp,
        config: AppConfig(maxRetries: 0),
        auth: auth,
        credentialStore: credStore,
      );
      final adapter = PlayerAdapter(client);
      final resolved = await adapter.resolveVideoStreamUrl('vid_mv_0001');
      expect(resolved, isNotNull);
      expect(
        resolved!.url,
        'https://rr2.googlevideo.com/videoplayback?itag=18',
      );
      expect(resolved.headers['User-Agent'], isNotEmpty);
      expect(probedHeaders, isNotEmpty);
    });

    test('LibraryPlaylist ownership blocks auto-generated playlists and BrowseAdapter moves tracks via ACTION_MOVE_VIDEO_AFTER', () async {
      expect(
        const LibraryPlaylist(
          browseId: 'VLPL_recap',
          title: '2026 Recap',
          subtitle: 'YouTube Music',
        ).canManage,
        isFalse,
      );
      expect(
        const LibraryPlaylist(
          browseId: 'VLPL_archive',
          title: 'Archive Mix',
          subtitle: 'Auto playlist',
        ).canManage,
        isFalse,
      );
      expect(
        const LibraryPlaylist(
          browseId: 'VLSE',
          title: 'Episodes for Later',
        ).canManage,
        isFalse,
      );
      expect(
        const LibraryPlaylist(
          browseId: 'VLPL_user1',
          title: 'My Custom Mix',
          subtitle: '34 songs',
          isEditable: true,
        ).canManage,
        isTrue,
      );
      expect(
        const LibraryPlaylist(
          browseId: 'VLPL_other',
          title: 'Friend Playlist',
          subtitle: 'Alice',
          isEditable: false,
        ).canManage,
        isFalse,
      );

      final editablePage = BrowseAdapter.parsePlaylistBrowseResponse({
        'header': {
          'musicEditablePlaylistDetailHeaderRenderer': {
            'header': {
              'musicResponsiveHeaderRenderer': {
                'title': {
                  'runs': [
                    {'text': 'User List'},
                  ],
                },
              },
            },
          },
        },
      });
      expect(editablePage.isEditablePlaylist, isTrue);

      final readOnlyPage = BrowseAdapter.parsePlaylistBrowseResponse({
        'header': {
          'musicResponsiveHeaderRenderer': {
            'title': {
              'runs': [
                {'text': '2026 Recap'},
              ],
            },
          },
        },
      });
      expect(readOnlyPage.isEditablePlaylist, isFalse);

      final capturedBodies = <Map<String, dynamic>>[];
      final mockHttp = MockClient((req) async {
        if (req.url.path.endsWith('/browse/edit_playlist')) {
          capturedBodies.add(jsonDecode(req.body) as Map<String, dynamic>);
          return http.Response(
            jsonEncode({'status': 'STATUS_SUCCEEDED'}),
            200,
            headers: const {'content-type': 'application/json; charset=utf-8'},
          );
        }
        return http.Response('{}', 200);
      });
      final credStore = InMemoryCredentialStore();
      final auth = SapisidHashAuth(store: credStore);
      await auth.importCookieHeader('SAPISID=test_cookie; SID=test_sid');
      final adapter = BrowseAdapter(
        InnerTubeClient(
          httpClient: mockHttp,
          config: AppConfig(maxRetries: 0, bootstrapVisitorData: false),
          auth: auth,
          credentialStore: credStore,
        ),
      );

      final okMiddle = await adapter.moveTrackInPlaylist(
        playlistId: 'VLPL_user1',
        setVideoId: 'sv_3',
        movedSetVideoIdPredecessor: 'sv_1',
      );
      expect(okMiddle, isTrue);
      expect(capturedBodies.last['playlistId'], 'PL_user1');
      expect(capturedBodies.last['actions'], [
        {
          'action': 'ACTION_MOVE_VIDEO_AFTER',
          'setVideoId': 'sv_3',
          'movedSetVideoIdPredecessor': 'sv_1',
        },
      ]);

      final okTop = await adapter.moveTrackInPlaylist(
        playlistId: 'PL_user1',
        setVideoId: 'sv_3',
        movedSetVideoIdPredecessor: null,
      );
      expect(okTop, isTrue);
      expect(capturedBodies.last['actions'], [
        {'action': 'ACTION_MOVE_VIDEO_AFTER', 'setVideoId': 'sv_3'},
      ]);
    });
  });
}
