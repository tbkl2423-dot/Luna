import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:ytmusic_client/core/config/app_config.dart';
import 'package:ytmusic_client/core/innertube/auth.dart';
import 'package:ytmusic_client/core/innertube/innertube_client.dart';
import 'package:ytmusic_client/core/innertube/lyrics_adapter.dart';
import 'package:ytmusic_client/core/innertube/models/models.dart';
import 'package:ytmusic_client/core/lyrics/lrc_parser.dart';
import 'package:ytmusic_client/core/lyrics/lrclib_client.dart';
import 'package:ytmusic_client/core/lyrics/lyrics_models.dart';
import 'package:ytmusic_client/core/lyrics/lyrics_service.dart';
import 'package:ytmusic_client/core/storage/app_database.dart';
import 'package:ytmusic_client/core/storage/lyrics_cache_dao.dart';

void main() {
  group('LyricsService waterfall & SQLite cache', () {
    const sampleTrack = Track(
      videoId: 'vid_lyrics_1',
      title: 'Black Sheep (Official Video)',
      artists: [ArtistRef(name: 'Metric')],
      album: AlbumRef(name: 'Fantasies'),
      duration: Duration(seconds: 225),
    );

    test('An instrumental cache hit can recover timed lyrics with alternate artist credits', () async {
      final db = await AppDatabase.openInMemory();
      addTearDown(db.close);
      final cache = LyricsCacheDao(db);
      const track = Track(
        videoId: 'lQJQvEsVfZ0',
        title: '1% Battery Girl (feat. ChiliChill)',
        artists: [
          ArtistRef(name: 'Sān-Z'),
          ArtistRef(name: 'HOYO-MiX'),
        ],
        duration: Duration(seconds: 209),
      );
      await cache.upsert(
        LyricsDocument(
          videoId: track.videoId,
          source: LyricsSource.lrclib,
          instrumental: true,
        ),
      );
      final client = MockClient((request) async {
        final query = request.url.queryParameters;
        final data = {
          'trackName': '1% Battery Girl',
          'artistName': 'Sān-Z and HOYO-MiX',
          'duration': 209,
          'syncedLyrics': '[00:01.00]test',
        };
        final silent = {...data, 'instrumental': true, 'syncedLyrics': null};
        final response = request.url.path.endsWith('get')
            ? silent
            : [
                silent,
                {...data, 'artistName': 'Another Artist'},
                {...data, 'duration': 245},
                {...data, 'trackName': '1% Battery Girl (Live)'},
                if (!query.containsKey('artist_name')) data,
              ];
        return http.Response.bytes(
          utf8.encode(jsonEncode(response)),
          200,
          headers: {'content-type': 'application/json; charset=utf-8'},
        );
      });
      final service = LyricsService(
        cacheDao: cache,
        lrclibClient: LrclibClient(httpClient: client),
        innerTubeLyricsAdapter: LyricsAdapter(
          InnerTubeClient(
            httpClient: client,
            config: AppConfig(),
            auth: SapisidHashAuth(store: InMemoryCredentialStore()),
            credentialStore: InMemoryCredentialStore(),
          ),
        ),
      );
      final doc = await service.fetchForTrack(track);
      expect(doc.synced, isTrue);
      expect(doc.instrumental, isFalse);
      expect((await service.fetchForTrack(track)).source, LyricsSource.cache);
    });
    test('LRCLIB synced hit persists to SQLite lyrics_cache and serves offline on subsequent fetch', () async {
      final db = await AppDatabase.openInMemory();
      addTearDown(db.close);
      final cacheDao = LyricsCacheDao(db);

      var lrclibCalls = 0;
      final onlineHttp = MockClient((request) async {
        lrclibCalls++;
        expect(request.headers['User-Agent'], contains('Sona/'));
        if (request.url.host == 'lrclib.net' &&
            request.url.path == '/api/get') {
          return http.Response(
            jsonEncode({
              'trackName': 'Black Sheep',
              'artistName': 'Metric',
              'duration': 225,
              'instrumental': false,
              'syncedLyrics':
                  '[00:05.00]Hello again\n[00:10.50]Friend of a friend',
              'plainLyrics': 'Hello again\nFriend of a friend',
            }),
            200,
            headers: {'content-type': 'application/json'},
          );
        }
        return http.Response('{}', 404);
      });

      final innerTube = InnerTubeClient(
        httpClient: onlineHttp,
        config: AppConfig(),
        auth: SapisidHashAuth(store: InMemoryCredentialStore()),
        credentialStore: InMemoryCredentialStore(),
      );
      final service = LyricsService(
        cacheDao: cacheDao,
        lrclibClient: LrclibClient(httpClient: onlineHttp),
        innerTubeLyricsAdapter: LyricsAdapter(innerTube),
      );

      final first = await service.fetchForTrack(sampleTrack);
      expect(first.source, LyricsSource.lrclib);
      expect(first.synced, isTrue);
      expect(first.lines, hasLength(2));
      expect(first.lines[0].text, 'Hello again');
      expect(lrclibCalls, 1);

      // Now recreate service with a failing offline HTTP client -> hits SQLite cache!
      final offlineHttp = MockClient(
        (_) async => throw Exception('No network'),
      );
      final offlineService = LyricsService(
        cacheDao: cacheDao,
        lrclibClient: LrclibClient(httpClient: offlineHttp),
        innerTubeLyricsAdapter: LyricsAdapter(
          InnerTubeClient(
            httpClient: offlineHttp,
            config: AppConfig(),
            auth: SapisidHashAuth(store: InMemoryCredentialStore()),
            credentialStore: InMemoryCredentialStore(),
          ),
        ),
      );

      final cached = await offlineService.fetchForTrack(sampleTrack);
      expect(cached.source, LyricsSource.cache);
      expect(cached.originProvider, LyricsSource.lrclib);
      expect(cached.synced, isTrue);
      expect(cached.lines, hasLength(2));
    });

    test('falls back to LRCLIB /api/search cleaned title then InnerTube MPLY browse plain lyrics', () async {
      final db = await AppDatabase.openInMemory();
      addTearDown(db.close);
      final cacheDao = LyricsCacheDao(db);

      expect(
        LrclibClient.cleanTrackName(
          'Track Name (Official Music Video) [Lyrics]',
        ),
        'Track Name',
      );

      final httpClient = MockClient((request) async {
        if (request.url.host == 'lrclib.net') {
          return http.Response('{"message":"Not Found"}', 404);
        }
        if (request.url.path.endsWith('/next')) {
          return http.Response(
            jsonEncode({
              'contents': {
                'singleColumnMusicWatchNextResultsRenderer': {
                  'tabbedRenderer': {
                    'watchNextTabbedResultsRenderer': {
                      'tabs': [
                        {
                          'tabRenderer': {
                            'endpoint': {
                              'browseEndpoint': {'browseId': 'MPLYt_12345'},
                            },
                          },
                        },
                      ],
                    },
                  },
                },
              },
            }),
            200,
          );
        }
        if (request.url.path.endsWith('/browse')) {
          final body = jsonDecode(request.body) as Map<String, dynamic>;
          expect(body['browseId'], 'MPLYt_12345');
          return http.Response(
            jsonEncode({
              'contents': {
                'sectionListRenderer': {
                  'contents': [
                    {
                      'musicDescriptionShelfRenderer': {
                        'description': {
                          'runs': [
                            {'text': 'Line one from YouTube\nLine two'},
                          ],
                        },
                      },
                    },
                  ],
                },
              },
            }),
            200,
          );
        }
        return http.Response('{}', 404);
      });

      final service = LyricsService(
        cacheDao: cacheDao,
        lrclibClient: LrclibClient(httpClient: httpClient),
        innerTubeLyricsAdapter: LyricsAdapter(
          InnerTubeClient(
            httpClient: httpClient,
            config: AppConfig(),
            auth: SapisidHashAuth(store: InMemoryCredentialStore()),
            credentialStore: InMemoryCredentialStore(),
          ),
        ),
      );

      final doc = await service.fetchForTrack(sampleTrack);
      expect(doc.source, LyricsSource.innertube);
      expect(doc.synced, isFalse);
      expect(doc.plainLyrics, 'Line one from YouTube\nLine two');
      expect(doc.displayPlainLines, ['Line one from YouTube', 'Line two']);
    });

    test(
      'returns LyricsSource.none gracefully when all providers fail or offline',
      () async {
        final db = await AppDatabase.openInMemory();
        addTearDown(db.close);
        final failingClient = MockClient(
          (_) async => http.Response('Too Many Requests', 429),
        );
        final service = LyricsService(
          cacheDao: LyricsCacheDao(db),
          lrclibClient: LrclibClient(httpClient: failingClient),
          innerTubeLyricsAdapter: LyricsAdapter(
            InnerTubeClient(
              httpClient: failingClient,
              config: AppConfig(maxRetries: 0),
              auth: SapisidHashAuth(store: InMemoryCredentialStore()),
              credentialStore: InMemoryCredentialStore(),
            ),
          ),
        );

        final doc = await service.fetchForTrack(sampleTrack);
        expect(doc.source, LyricsSource.none);
        expect(doc.hasLyrics, isFalse);
      },
    );

    test('LrcParser expands multi-timestamp lines, supports xx/xxx fractions, and applies +120ms visual lead', () {
      const raw =
          '[00:15.20][01:20.45]Refrain text\n'
          '[00:05.5]Opening centi\n'
          '[00:30.125]Exact milli line\n';
      final parsed = LrcParser.parse(raw);
      expect(parsed.lines, hasLength(4));
      expect(parsed.lines[0].timestampMs, 5500);
      expect(parsed.lines[0].text, 'Opening centi');
      expect(parsed.lines[1].timestampMs, 15200);
      expect(parsed.lines[1].text, 'Refrain text');
      expect(parsed.lines[2].timestampMs, 30125);
      expect(parsed.lines[2].text, 'Exact milli line');
      expect(parsed.lines[3].timestampMs, 80450);
      expect(parsed.lines[3].text, 'Refrain text');

      // Without lead, 15100ms is still on line 0; with +120ms lead, it activates line 1 (15200ms)
      expect(LrcParser.activeLineIndexAt(parsed.lines, 15100), 0);
      expect(
        LrcParser.activeLineIndexAt(
          parsed.lines,
          15100,
          leadMs: LrcParser.defaultVisualLeadMs,
        ),
        1,
      );
      expect(
        LrcParser.activeLineIndexAt(
          parsed.lines,
          80340,
          leadMs: LrcParser.defaultVisualLeadMs,
        ),
        3,
      );
    });

    test('plain-only /api/get hit continues to /api/search to find synced lyrics and upgrades stale plain SQLite cache', () async {
      final db = await AppDatabase.openInMemory();
      addTearDown(db.close);
      final cacheDao = LyricsCacheDao(db);

      const track = Track(
        videoId: 'sienna_end_world',
        title: 'The End Of The World (From \u201CAvengers: Doomsday\u201D)',
        artists: [ArtistRef(name: 'SIENNA SPIRO')],
        album: AlbumRef(
          name: 'The End Of The World (From \u201CAvengers: Doomsday\u201D)',
        ),
        duration: Duration(seconds: 170),
      );

      // Pre-seed SQLite cache with a previously stored plain-only record.
      await cacheDao.upsert(
        LyricsDocument(
          videoId: track.videoId,
          source: LyricsSource.lrclib,
          originProvider: LyricsSource.lrclib,
          synced: false,
          plainLyrics: 'Why does the sun go on shining?',
        ),
      );

      var getCalls = 0;
      var searchCalls = 0;
      final mockHttp = MockClient((req) async {
        if (req.url.host == 'lrclib.net' && req.url.path == '/api/get') {
          getCalls++;
          // Mimics LRCLIB returning record 42079988: plainLyrics only, no syncedLyrics.
          return http.Response(
            jsonEncode({
              'id': 42079988,
              'trackName':
                  'The End Of The World - From \u201CAvengers: Doomsday\u201D',
              'artistName': 'SIENNA SPIRO',
              'albumName':
                  'The End Of The World (From \u201CAvengers: Doomsday\u201D)',
              'duration': 169,
              'instrumental': false,
              'syncedLyrics': null,
              'plainLyrics': 'Why does the sun go on shining?',
            }),
            200,
            headers: const {'content-type': 'application/json; charset=utf-8'},
          );
        }
        if (req.url.host == 'lrclib.net' && req.url.path == '/api/search') {
          searchCalls++;
          return http.Response(
            jsonEncode([
              {
                'id': 42079988,
                'trackName': 'The End Of The World - From \u201CAvengers: Doomsday\u201D',
                'artistName': 'SIENNA SPIRO',
                'duration': 169,
                'instrumental': false,
                'syncedLyrics': null,
                'plainLyrics': 'Why does the sun go on shining?',
              },
              {
                'id': 41834555,
                'trackName': 'The End Of The World (From \u201CAvengers: Doomsday\u201D)',
                'artistName': 'SIENNA SPIRO',
                'duration': 170,
                'instrumental': false,
                'syncedLyrics':
                    '[00:07.32] Why does the sun go on shining?\n'
                    '[00:14.36] Why does the sea rush to shore?',
                'plainLyrics': 'Why does the sun go on shining?\nWhy does the sea rush to shore?',
              },
            ]),
            200,
            headers: const {'content-type': 'application/json; charset=utf-8'},
          );
        }
        return http.Response('{}', 404);
      });
      addTearDown(mockHttp.close);

      final service = LyricsService(
        cacheDao: cacheDao,
        lrclibClient: LrclibClient(httpClient: mockHttp),
        innerTubeLyricsAdapter: LyricsAdapter(
          InnerTubeClient(
            httpClient: mockHttp,
            config: AppConfig(),
            auth: SapisidHashAuth(store: InMemoryCredentialStore()),
            credentialStore: InMemoryCredentialStore(),
          ),
        ),
      );

      final upgraded = await service.fetchForTrack(track);
      expect(getCalls, 1);
      expect(searchCalls, 1);
      expect(upgraded.synced, isTrue);
      expect(upgraded.lines, hasLength(2));
      expect(upgraded.lines.first.timestampMs, 7320);

      // Subsequent fetch hits upgraded synced SQLite cache with 0 extra HTTP calls.
      final cachedAgain = await service.fetchForTrack(track);
      expect(cachedAgain.source, LyricsSource.cache);
      expect(cachedAgain.synced, isTrue);
      expect(getCalls, 1);
      expect(searchCalls, 1);
    });

    test('stripEditionSuffixes strips soundtrack qualifiers so base-title synced lyrics match', () {
      expect(
        LrclibClient.stripEditionSuffixes(
          'The End Of The World (From \u201CAvengers: Doomsday\u201D)',
        ),
        'The End Of The World',
      );
      expect(
        LrclibClient.stripEditionSuffixes(
          'The End Of The World - From "Avengers: Doomsday"',
        ),
        'The End Of The World',
      );
    });
  });
}
