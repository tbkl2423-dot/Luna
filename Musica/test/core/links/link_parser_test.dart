import 'dart:convert';
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:path/path.dart' as p;
import 'package:sqflite_common_ffi/sqflite_ffi.dart';
import 'package:ytmusic_client/core/config/app_config.dart';
import 'package:ytmusic_client/core/config/client_identity.dart';
import 'package:ytmusic_client/core/innertube/auth.dart';
import 'package:ytmusic_client/core/innertube/browse_adapter.dart';
import 'package:ytmusic_client/core/innertube/innertube_client.dart';
import 'package:ytmusic_client/core/innertube/player_adapter.dart';
import 'package:ytmusic_client/core/innertube/radio_adapter.dart';
import 'package:ytmusic_client/core/links/link_parser.dart';
import 'package:ytmusic_client/core/links/link_resolver.dart';
import 'package:ytmusic_client/core/playback/audio_engine.dart';
import 'package:ytmusic_client/core/storage/app_database.dart';
import 'package:ytmusic_client/core/storage/track_dao.dart';
import 'package:ytmusic_client/core/util/util.dart';
import 'package:ytmusic_client/state/app_state.dart';
import 'package:ytmusic_client/state/models/models.dart';

import 'dart:async';

void main() {
  group('LinkParser & LinkResolver', () {
    test(
      'parses music.youtube.com, youtube.com, youtu.be, shorts, and timestamps',
      () {
        final ytmWatch = LinkParser.parse(
          'https://music.youtube.com/watch?v=RAut3N1uZul&list=RDAMVMRAut3N1uZul&t=90',
        );
        expect(ytmWatch.kind, ParsedLinkKind.track);
        expect(ytmWatch.videoId, 'RAut3N1uZul');
        expect(ytmWatch.playlistId, 'RDAMVMRAut3N1uZul');
        expect(ytmWatch.startPosition, const Duration(seconds: 90));

        final compoundTs = LinkParser.parse(
          'https://www.youtube.com/watch?v=RAut3N1uZul&t=1m30s',
        );
        expect(compoundTs.kind, ParsedLinkKind.track);
        expect(compoundTs.startPosition, const Duration(seconds: 90));

        final shortUrl = LinkParser.parse('https://youtu.be/YcxhmHEykPg?t=45');
        expect(shortUrl.kind, ParsedLinkKind.track);
        expect(shortUrl.videoId, 'YcxhmHEykPg');
        expect(shortUrl.startPosition, const Duration(seconds: 45));

        final shorts = LinkParser.parse(
          'https://youtube.com/shorts/abcdefghijk',
        );
        expect(shorts.kind, ParsedLinkKind.track);
        expect(shorts.videoId, 'abcdefghijk');

        final rawId = LinkParser.parse('RAut3N1uZul');
        expect(rawId.kind, ParsedLinkKind.track);
        expect(rawId.videoId, 'RAut3N1uZul');
        expect(
          rawId.normalizedUrl,
          'https://music.youtube.com/watch?v=RAut3N1uZul',
        );
      },
    );

    test(
      'parses playlist, channel, browse, and rejects invalid/non-YT URLs',
      () {
        final playlist = LinkParser.parse(
          'https://music.youtube.com/playlist?list=PL4fGSI1pDJn5kI81J1fYWK5eZRl1zJ5kM',
        );
        expect(playlist.kind, ParsedLinkKind.playlist);
        expect(playlist.playlistId, 'PL4fGSI1pDJn5kI81J1fYWK5eZRl1zJ5kM');

        final channel = LinkParser.parse(
          'https://music.youtube.com/channel/UC_9-kyTW8ZkZNDHQJ6FgpwQ',
        );
        expect(channel.kind, ParsedLinkKind.channel);
        expect(channel.browseId, 'UC_9-kyTW8ZkZNDHQJ6FgpwQ');

        final browse = LinkParser.parse(
          'https://music.youtube.com/browse/MPREb_12345',
        );
        expect(browse.kind, ParsedLinkKind.browse);
        expect(browse.browseId, 'MPREb_12345');

        final empty = LinkParser.parse('   ');
        expect(empty.kind, ParsedLinkKind.unsupported);

        final foreign = LinkParser.parse(
          'https://example.com/watch?v=RAut3N1uZul',
        );
        expect(foreign.kind, ParsedLinkKind.unsupported);
      },
    );

    test('LinkResolver resolves playlist tracks via InnerTube next fallback to VL browse', () async {
      final mockClient = MockClient((request) async {
        if (request.url.path.endsWith('/next')) {
          return http.Response('{}', 200);
        }
        if (request.url.path.endsWith('/browse')) {
          final body = jsonDecode(request.body) as Map<String, dynamic>;
          expect(body['browseId'], 'VLPL_TEST_123');
          return http.Response(
            jsonEncode({
              'contents': {
                'twoColumnBrowseResultsRenderer': {
                  'secondaryContents': {
                    'sectionListRenderer': {
                      'contents': [
                        {
                          'musicPlaylistShelfRenderer': {
                            'contents': [
                              {
                                'musicResponsiveListItemRenderer': {
                                  'playlistItemData': {
                                    'videoId': 'v_pl_track1',
                                  },
                                  'flexColumns': [
                                    {
                                      'musicResponsiveListItemFlexColumnRenderer':
                                          {
                                            'text': {
                                              'runs': [
                                                {'text': 'Playlist Track One'},
                                              ],
                                            },
                                          },
                                    },
                                    {
                                      'musicResponsiveListItemFlexColumnRenderer':
                                          {
                                            'text': {
                                              'runs': [
                                                {'text': 'Artist P'},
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
            }),
            200,
            headers: const {'content-type': 'application/json; charset=utf-8'},
          );
        }
        return http.Response('{}', 404);
      });

      final resolver = LinkResolver(
        browseAdapter: BrowseAdapter(
          InnerTubeClient(
            httpClient: mockClient,
            config: AppConfig(),
            auth: SapisidHashAuth(store: InMemoryCredentialStore()),
            credentialStore: InMemoryCredentialStore(),
          ),
        ),
      );

      final parsed = LinkParser.parse(
        'https://music.youtube.com/playlist?list=PL_TEST_123',
      );
      final target = await resolver.resolve(parsed);
      expect(target.isPlaylist, isTrue);
      expect(target.playlistTracks, hasLength(1));
      expect(target.playlistTracks.single.videoId, 'v_pl_track1');
      expect(target.playlistTracks.single.title, 'Playlist Track One');
    });

    test('LinkResolver resolves MPREb album browse links and enriches header artwork/artist', () async {
      final mockClient = MockClient((request) async {
        if (request.url.path.endsWith('/browse')) {
          final body = jsonDecode(request.body) as Map<String, dynamic>;
          expect(body['browseId'], 'MPREb_album_test');
          return http.Response(
            jsonEncode({
              'contents': {
                'twoColumnBrowseResultsRenderer': {
                  'tabs': [
                    {
                      'tabRenderer': {
                        'content': {
                          'sectionListRenderer': {
                            'contents': [
                              {
                                'musicResponsiveHeaderRenderer': {
                                  'title': {
                                    'runs': [
                                      {'text': 'Across the Bay'},
                                    ],
                                  },
                                  'straplineTextOne': {
                                    'runs': [
                                      {'text': 'Skyline'},
                                    ],
                                  },
                                  'thumbnail': {
                                    'musicThumbnailRenderer': {
                                      'thumbnail': {
                                        'thumbnails': [
                                          {
                                            'url':
                                                'https://img.example/alb.jpg',
                                            'width': 544,
                                            'height': 544,
                                          },
                                        ],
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
                  ],
                  'secondaryContents': {
                    'sectionListRenderer': {
                      'contents': [
                        {
                          'musicShelfRenderer': {
                            'contents': [
                              {
                                'musicResponsiveListItemRenderer': {
                                  'playlistItemData': {
                                    'videoId': 'T_xFn0YWJ34',
                                  },
                                  'flexColumns': [
                                    {
                                      'musicResponsiveListItemFlexColumnRenderer':
                                          {
                                            'text': {
                                              'runs': [
                                                {'text': 'Across the Bay'},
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
            }),
            200,
            headers: const {'content-type': 'application/json; charset=utf-8'},
          );
        }
        return http.Response('{}', 404);
      });

      final resolver = LinkResolver(
        browseAdapter: BrowseAdapter(
          InnerTubeClient(
            httpClient: mockClient,
            config: AppConfig(),
            auth: SapisidHashAuth(store: InMemoryCredentialStore()),
            credentialStore: InMemoryCredentialStore(),
          ),
        ),
      );

      final parsed = LinkParser.parse(
        'https://music.youtube.com/browse/MPREb_album_test',
      );
      final target = await resolver.resolve(parsed);
      expect(target.isPlaylist, isTrue);
      expect(target.playlistTracks, hasLength(1));
      final track = target.playlistTracks.single;
      expect(track.videoId, 'T_xFn0YWJ34');
      expect(track.artistLabel, 'Skyline');
      expect(track.thumbnails.single.url, 'https://img.example/alb.jpg');
    });

    test('lossless v3 -> v4 SQLite migration adds lyrics_cache.instrumental and palette_cache', () async {
      final tempDir = await Directory.systemTemp.createTemp('ytm_v3_v4_');
      addTearDown(() async {
        if (await tempDir.exists()) {
          await tempDir.delete(recursive: true);
        }
      });
      final dbPath = p.join(tempDir.path, 'phase5_v3.db');
      AppDatabase.ensureFfiInitialized();

      const devId = '019000000000700080000000000000v3';
      final rawV3 = await databaseFactoryFfi.openDatabase(
        dbPath,
        options: OpenDatabaseOptions(
          version: 3,
          singleInstance: false,
          onCreate: (db, version) async {
            await db.execute(
              'CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);',
            );
            await db.execute('''
              CREATE TABLE tracks (
                video_id TEXT PRIMARY KEY,
                title TEXT NOT NULL,
                artists_json TEXT NOT NULL,
                album_json TEXT,
                duration_ms INTEGER NOT NULL,
                thumbnails_json TEXT,
                explicit INTEGER NOT NULL DEFAULT 0,
                video_type TEXT,
                loudness_db REAL,
                loudness_per_format INTEGER NOT NULL DEFAULT 0,
                first_seen_ms INTEGER NOT NULL,
                updated_at_ms INTEGER NOT NULL,
                deleted INTEGER NOT NULL DEFAULT 0,
                device_id TEXT NOT NULL
              );
            ''');
            await db.execute('''
              CREATE TABLE play_events (
                id TEXT PRIMARY KEY,
                video_id TEXT NOT NULL,
                title_snapshot TEXT NOT NULL,
                artist_snapshot TEXT,
                started_at_ms INTEGER NOT NULL,
                ended_at_ms INTEGER,
                active_ms INTEGER NOT NULL DEFAULT 0,
                track_duration_ms INTEGER NOT NULL DEFAULT 0,
                source TEXT NOT NULL,
                offline INTEGER NOT NULL DEFAULT 0,
                outcome TEXT,
                device_id TEXT NOT NULL,
                app_version TEXT NOT NULL,
                created_at_ms INTEGER NOT NULL,
                updated_at_ms INTEGER NOT NULL,
                synced_at_ms INTEGER
              );
            ''');
            await db.execute('''
              CREATE TABLE lyrics_cache (
                video_id TEXT PRIMARY KEY,
                provider TEXT NOT NULL,
                synced INTEGER NOT NULL,
                lrc TEXT,
                plain TEXT,
                fetched_at_ms INTEGER NOT NULL
              );
            ''');
            await db.insert('meta', {'key': 'device_id', 'value': devId});
            await db.insert('play_events', {
              'id': generateUuidV7Hex32(),
              'video_id': 'v_v3_keep',
              'title_snapshot': 'Preserved V3 Play',
              'artist_snapshot': 'Artist',
              'started_at_ms': 1000,
              'ended_at_ms': 31000,
              'active_ms': 30000,
              'track_duration_ms': 180000,
              'source': 'home',
              'offline': 0,
              'outcome': 'completed',
              'device_id': devId,
              'app_version': '1.0.0',
              'created_at_ms': 1000,
              'updated_at_ms': 31000,
              'synced_at_ms': 32000,
            });
            await db.insert('lyrics_cache', {
              'video_id': 'v_v3_keep',
              'provider': 'lrclib',
              'synced': 0,
              'lrc': null,
              'plain': 'Old cached plain lyrics',
              'fetched_at_ms': 5000,
            });
          },
        ),
      );
      await rawV3.close();

      final upgraded = await AppDatabase.openFile(dbPath);
      addTearDown(upgraded.close);

      expect(upgraded.version, AppDatabase.schemaVersion);
      expect(upgraded.deviceId, devId);

      final playRows = await upgraded.db.query('play_events');
      expect(playRows, hasLength(1));
      expect(playRows.first['synced_at_ms'], 32000);

      final lyricsRows = await upgraded.db.query('lyrics_cache');
      expect(lyricsRows, hasLength(1));
      expect(lyricsRows.first['instrumental'], 0);
      expect(lyricsRows.first['plain'], 'Old cached plain lyrics');

      final tables = await upgraded.db.rawQuery(
        "SELECT name FROM sqlite_master WHERE type = 'table' AND name = 'palette_cache'",
      );
      expect(tables, hasLength(1));
      expect(await TrackDao(upgraded).countTracks(), 0);
    });

    test('LinkParser strips tracking params (si=) on youtu.be, watch, shorts, live, and embed URLs', () {
      final shared = LinkParser.parse(
        'https://youtu.be/i6QCZQXEn5s?si=zeuJiQ9RmbBMqMgS',
      );
      expect(shared.kind, ParsedLinkKind.track);
      expect(shared.videoId, 'i6QCZQXEn5s');
      expect(
        shared.normalizedUrl,
        'https://music.youtube.com/watch?v=i6QCZQXEn5s',
      );

      final liveUrl = LinkParser.parse(
        'https://www.youtube.com/live/i6QCZQXEn5s?si=abc&t=12',
      );
      expect(liveUrl.kind, ParsedLinkKind.track);
      expect(liveUrl.videoId, 'i6QCZQXEn5s');
      expect(liveUrl.startPosition, const Duration(seconds: 12));

      final embedUrl = LinkParser.parse(
        'https://www.youtube.com/embed/i6QCZQXEn5s?si=abc',
      );
      expect(embedUrl.kind, ParsedLinkKind.track);
      expect(embedUrl.videoId, 'i6QCZQXEn5s');
    });

    test('LinkResolver hydrates direct track links via next/player/oEmbed and upgrades stale SQLite stub rows', () async {
      final db = await AppDatabase.openInMemory();
      addTearDown(db.close);
      final trackDao = TrackDao(db);
      // Simulate a stale placeholder row left behind by an older build.
      await trackDao.upsertTrack(
        const Track(videoId: 'i6QCZQXEn5s', title: 'Video i6QCZQXEn5s'),
      );

      final mockHttp = MockClient((req) async {
        if (req.url.path.endsWith('/next')) {
          return http.Response(
            jsonEncode({
              'contents': {
                'singleColumnMusicWatchNextResultsRenderer': {
                  'tabbedRenderer': {
                    'watchNextTabbedResultsRenderer': {
                      'tabs': [
                        {
                          'tabRenderer': {
                            'content': {
                              'musicQueueRenderer': {
                                'content': {
                                  'playlistPanelRenderer': {
                                    'contents': [
                                      {
                                        'playlistPanelVideoRenderer': {
                                          'videoId': 'i6QCZQXEn5s',
                                          'title': {
                                            'runs': [
                                              {
                                                'text': 'Songs You Know Every Word To',
                                              },
                                            ],
                                          },
                                          'longBylineText': {
                                            'runs': [
                                              {'text': 'Shake Music'},
                                            ],
                                          },
                                          'lengthText': {
                                            'runs': [
                                              {'text': '44:36'},
                                            ],
                                          },
                                          'thumbnail': {
                                            'thumbnails': [
                                              {
                                                'url': 'https://i.ytimg.com/vi/i6QCZQXEn5s/hq720.jpg',
                                                'width': 1280,
                                                'height': 720,
                                              },
                                            ],
                                          },
                                          'navigationEndpoint': {
                                            'watchEndpoint': {
                                              'videoId': 'i6QCZQXEn5s',
                                              'watchEndpointMusicSupportedConfigs':
                                                  {
                                                    'watchEndpointMusicConfig':
                                                        {
                                                          'musicVideoType': 'MUSIC_VIDEO_TYPE_UGC',
                                                        },
                                                  },
                                            },
                                          },
                                        },
                                      },
                                      {
                                        'playlistPanelVideoRenderer': {
                                          'videoId': 'PTtTg3YVTxs',
                                          'title': {
                                            'runs': [
                                              {'text': 'Mad World (Remix)'},
                                            ],
                                          },
                                          'longBylineText': {
                                            'runs': [
                                              {'text': 'LABACK'},
                                            ],
                                          },
                                          'lengthText': {
                                            'runs': [
                                              {'text': '2:05'},
                                            ],
                                          },
                                        },
                                      },
                                    ],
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
            }),
            200,
            headers: const {'content-type': 'application/json; charset=utf-8'},
          );
        }
        return http.Response('{}', 404);
      });

      final client = InnerTubeClient(
        httpClient: mockHttp,
        config: AppConfig(maxRetries: 0),
        auth: SapisidHashAuth(store: InMemoryCredentialStore()),
        credentialStore: InMemoryCredentialStore(),
      );
      final resolver = LinkResolver(
        browseAdapter: BrowseAdapter(client),
        trackDao: trackDao,
        radioAdapter: RadioAdapter(client),
        playerAdapter: PlayerAdapter(client),
        httpClient: mockHttp,
      );

      final parsed = LinkParser.parse(
        'https://youtu.be/i6QCZQXEn5s?si=zeuJiQ9RmbBMqMgS',
      );
      final target = await resolver.resolve(parsed);
      expect(target.track, isNotNull);
      expect(target.track!.videoId, 'i6QCZQXEn5s');
      expect(target.track!.title, 'Songs You Know Every Word To');
      expect(target.track!.artistLabel, 'Shake Music');
      expect(target.track!.duration, const Duration(minutes: 44, seconds: 36));
      expect(target.track!.videoType, 'MUSIC_VIDEO_TYPE_UGC');
      expect(target.track!.isVideo, isTrue);
      expect(target.radioPage?.tracks, hasLength(2));

      // SQLite stub row must now be upgraded to the hydrated track metadata.
      final upgraded = await trackDao.findByVideoId('i6QCZQXEn5s');
      expect(upgraded?.track.title, 'Songs You Know Every Word To');
      expect(upgraded?.track.artistLabel, 'Shake Music');
    });

    test('LinkResolver falls back to InnerTube player videoDetails and then YouTube oEmbed', () async {
      final mockPlayerFallback = MockClient((req) async {
        if (req.url.path.endsWith('/next')) {
          return http.Response('{}', 200);
        }
        if (req.url.path.endsWith('/player')) {
          return http.Response(
            jsonEncode({
              'playabilityStatus': {'status': 'OK'},
              'videoDetails': {
                'videoId': 'jNQXAC9IVRw',
                'title': 'Me at the zoo',
                'author': 'jawed',
                'channelId': 'UC4QobU6STFB0P71PMvOGN5A',
                'lengthSeconds': '19',
                'thumbnail': {
                  'thumbnails': [
                    {
                      'url': 'https://i.ytimg.com/vi/jNQXAC9IVRw/mqdefault.jpg',
                      'width': 320,
                      'height': 180,
                    },
                  ],
                },
              },
            }),
            200,
            headers: const {'content-type': 'application/json; charset=utf-8'},
          );
        }
        return http.Response('{}', 404);
      });

      final client1 = InnerTubeClient(
        httpClient: mockPlayerFallback,
        config: AppConfig(
          maxRetries: 0,
          playerIdentities: const [ClientIdentities.visionOs],
        ),
        auth: SapisidHashAuth(store: InMemoryCredentialStore()),
        credentialStore: InMemoryCredentialStore(),
      );
      final resolver1 = LinkResolver(
        browseAdapter: BrowseAdapter(client1),
        radioAdapter: RadioAdapter(client1),
        playerAdapter: PlayerAdapter(client1),
        httpClient: mockPlayerFallback,
      );
      final res1 = await resolver1.resolve(
        LinkParser.parse('https://www.youtube.com/watch?v=jNQXAC9IVRw'),
      );
      expect(res1.track!.title, 'Me at the zoo');
      expect(res1.track!.artistLabel, 'jawed');
      expect(res1.track!.duration, const Duration(seconds: 19));
      expect(res1.track!.isVideo, isTrue);

      // When both next and player fail, fall back cleanly to oEmbed JSON.
      final mockOEmbed = MockClient((req) async {
        if (req.url.path == '/oembed') {
          return http.Response(
            jsonEncode({
              'title': 'Fallback Video Title',
              'author_name': 'Fallback Channel',
              'thumbnail_url':
                  'https://i.ytimg.com/vi/abc12345678/hqdefault.jpg',
              'thumbnail_width': 480,
              'thumbnail_height': 360,
            }),
            200,
            headers: const {'content-type': 'application/json; charset=utf-8'},
          );
        }
        return http.Response('{}', 500);
      });

      final client2 = InnerTubeClient(
        httpClient: mockOEmbed,
        config: AppConfig(
          maxRetries: 0,
          playerIdentities: const [ClientIdentities.visionOs],
        ),
        auth: SapisidHashAuth(store: InMemoryCredentialStore()),
        credentialStore: InMemoryCredentialStore(),
      );
      final resolver2 = LinkResolver(
        browseAdapter: BrowseAdapter(client2),
        radioAdapter: RadioAdapter(client2),
        playerAdapter: PlayerAdapter(client2),
        httpClient: mockOEmbed,
      );
      final res2 = await resolver2.resolve(
        LinkParser.parse('https://youtu.be/abc12345678?si=xyz'),
      );
      expect(res2.track!.title, 'Fallback Video Title');
      expect(res2.track!.artistLabel, 'Fallback Channel');
      expect(res2.track!.thumbnails.first.url, contains('hqdefault.jpg'));
    });

    test('Direct link resolveAndPlay hydrates metadata, replaces stale UP NEXT queue, resolves HLS video, and Retry refreshes URL', () async {
      var hlsGeneration = 0;
      final mockHttp = MockClient((req) async {
        if (req.url.path.endsWith('/next')) {
          return http.Response(
            jsonEncode({
              'contents': {
                'singleColumnMusicWatchNextResultsRenderer': {
                  'tabbedRenderer': {
                    'watchNextTabbedResultsRenderer': {
                      'tabs': [
                        {
                          'tabRenderer': {
                            'content': {
                              'musicQueueRenderer': {
                                'content': {
                                  'playlistPanelRenderer': {
                                    'contents': [
                                      {
                                        'playlistPanelVideoRenderer': {
                                          'videoId': 'i6QCZQXEn5s',
                                          'title': {
                                            'runs': [
                                              {
                                                'text': 'Songs You Know Every Word To',
                                              },
                                            ],
                                          },
                                          'longBylineText': {
                                            'runs': [
                                              {'text': 'Shake Music'},
                                            ],
                                          },
                                          'lengthText': {
                                            'runs': [
                                              {'text': '44:36'},
                                            ],
                                          },
                                          'thumbnail': {
                                            'thumbnails': [
                                              {
                                                'url': 'https://i.ytimg.com/vi/i6QCZQXEn5s/hq720.jpg',
                                                'width': 1280,
                                                'height': 720,
                                              },
                                            ],
                                          },
                                          'navigationEndpoint': {
                                            'watchEndpoint': {
                                              'videoId': 'i6QCZQXEn5s',
                                              'watchEndpointMusicSupportedConfigs':
                                                  {
                                                    'watchEndpointMusicConfig':
                                                        {
                                                          'musicVideoType': 'MUSIC_VIDEO_TYPE_UGC',
                                                        },
                                                  },
                                            },
                                          },
                                        },
                                      },
                                      {
                                        'playlistPanelVideoRenderer': {
                                          'videoId': 'next_vid_001',
                                          'title': {
                                            'runs': [
                                              {'text': 'Radio Followup Track'},
                                            ],
                                          },
                                          'longBylineText': {
                                            'runs': [
                                              {'text': 'Next Artist'},
                                            ],
                                          },
                                        },
                                      },
                                    ],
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
            }),
            200,
            headers: const {'content-type': 'application/json; charset=utf-8'},
          );
        }
        if (req.url.path.endsWith('/player')) {
          hlsGeneration++;
          return http.Response(
            jsonEncode({
              'playabilityStatus': {'status': 'OK'},
              'videoDetails': {
                'videoId': 'i6QCZQXEn5s',
                'title': 'Songs You Know Every Word To',
                'author': 'Shake Music',
                'lengthSeconds': '2676',
              },
              'streamingData': {
                'expiresInSeconds': '21600',
                'hlsManifestUrl':
                    'https://manifest.googlevideo.com/hls/gen$hlsGeneration/master.m3u8',
                'adaptiveFormats': [
                  {
                    'itag': 251,
                    'mimeType': 'audio/webm; codecs="opus"',
                    'bitrate': 132000,
                    'audioSampleRate': '48000',
                    'audioChannels': 2,
                    'contentLength': '120000',
                    'url': 'https://rr1.googlevideo.com/videoplayback?itag=251&c=VISIONOS',
                  },
                  {
                    'itag': 136,
                    'mimeType': 'video/mp4; codecs="avc1.4D401F"',
                    'width': 1280,
                    'height': 720,
                    'url': 'https://rr1.googlevideo.com/videoplayback?itag=136&c=VISIONOS',
                  },
                ],
              },
            }),
            200,
            headers: const {'content-type': 'application/json; charset=utf-8'},
          );
        }
        if (req.url.host == 'manifest.googlevideo.com') {
          final genMatch = RegExp(r'gen(\d+)').firstMatch(req.url.path);
          final gen = genMatch?.group(1) ?? '1';
          return http.Response(
            '#EXTM3U\n'
            '#EXT-X-STREAM-INF:BANDWIDTH=2000000,CODECS="avc1.4D401F",RESOLUTION=1280x720,FRAME-RATE=30\n'
            'https://manifest.googlevideo.com/hls/gen$gen/720p.m3u8\n',
            200,
          );
        }
        if (req.url.host == 'rr1.googlevideo.com') {
          return http.Response('', 206);
        }
        return http.Response('{}', 404);
      });

      final fakeEngine = _StubAudioEngine();
      final app = AppState(
        uiMode: UiMode.real,
        config: AppConfig(
          maxRetries: 0,
          playerIdentities: const [ClientIdentities.visionOs],
        ),
        credentialStore: InMemoryCredentialStore(),
        httpClient: mockHttp,
        audioEngine: fakeEngine,
      );
      await app.init();
      addTearDown(app.dispose);

      // Seed a previous queue to prove Direct Link replaces UP NEXT completely.
      await app.queue.loadTracks(const [
        Track(
          videoId: 'old_song_001',
          title: 'Previous Track',
          artists: [ArtistRef(name: 'Old Artist')],
        ),
      ], autoPlay: false);
      expect(app.queue.snapshot.items.single.track.videoId, 'old_song_001');

      final result = await app.links.resolveAndPlay(
        'https://youtu.be/i6QCZQXEn5s?si=zeuJiQ9RmbBMqMgS&t=30',
      );
      expect(result.ok, isTrue);

      // Wait briefly for deferred HLS video variant resolution.
      for (var i = 0; i < 20 && !app.playback.snapshot.hasVideo; i++) {
        await Future<void>.delayed(const Duration(milliseconds: 25));
      }

      final pb = app.playback.snapshot;
      final q = app.queue.snapshot;
      expect(pb.track?.videoId, 'i6QCZQXEn5s');
      expect(pb.track?.title, 'Songs You Know Every Word To');
      expect(pb.track?.artistLabel, 'Shake Music');
      expect(fakeEngine.lastStartPosition, const Duration(seconds: 30));

      // UP NEXT must contain the new track + radio items, NOT the stale track.
      expect(q.currentIndex, 0);
      expect(q.items.first.track.videoId, 'i6QCZQXEn5s');
      expect(q.items.length, greaterThanOrEqualTo(2));
      expect(q.items.any((i) => i.track.videoId == 'old_song_001'), isFalse);

      // Video mode must resolve the clean HLS 720p variant, NOT a raw rr*.googlevideo.com URL.
      expect(pb.hasVideo, isTrue);
      final initialVideoUrl = pb.videoStreamUrl;
      expect(
        initialVideoUrl,
        'https://manifest.googlevideo.com/hls/gen1/720p.m3u8',
      );

      // Retry must invalidate cache and obtain a fresh URL.
      final refreshed = await app.playback.refreshVideoStream();
      expect(refreshed, isTrue);
      expect(app.playback.snapshot.videoStreamUrl, isNot(initialVideoUrl));
      expect(app.playback.snapshot.videoStreamUrl, endsWith('/720p.m3u8'));
    });

    test('PlayerAdapter skips ANDROID/IOS direct video URLs failing unbounded bytes=0- probe and never falls back to VISIONOS direct when HLS is advertised', () async {
      // 1. ANDROID returns 206 for bytes=0-0 but 403 for unbounded bytes=0- -> must be rejected.
      final mockAndroid = MockClient((req) async {
        if (req.url.path.endsWith('/player')) {
          return http.Response(
            jsonEncode({
              'playabilityStatus': {'status': 'OK'},
              'streamingData': {
                'adaptiveFormats': [
                  {
                    'itag': 136,
                    'mimeType': 'video/mp4; codecs="avc1.4D401F"',
                    'width': 1280,
                    'height': 720,
                    'url': 'https://rr3.googlevideo.com/videoplayback?itag=136&c=ANDROID',
                  },
                ],
              },
            }),
            200,
          );
        }
        if (req.url.host == 'rr3.googlevideo.com') {
          return http.Response(
            '',
            req.headers['Range'] == 'bytes=0-0' ? 206 : 403,
          );
        }
        return http.Response('', 404);
      });

      final androidClient = InnerTubeClient(
        httpClient: mockAndroid,
        config: AppConfig(
          maxRetries: 0,
          playerIdentities: const [ClientIdentities.android],
        ),
        auth: SapisidHashAuth(store: InMemoryCredentialStore()),
        credentialStore: InMemoryCredentialStore(),
      );
      final androidResolved = await PlayerAdapter(androidClient)
          .resolveVideoStreamUrl('vid_android_403');
      expect(androidResolved, isNull);

      // 2. VISIONOS with failing HLS must NOT fall back to direct rr*.googlevideo.com.
      final mockVisionHlsFail = MockClient((req) async {
        if (req.url.path.endsWith('/player')) {
          return http.Response(
            jsonEncode({
              'playabilityStatus': {'status': 'OK'},
              'streamingData': {
                'hlsManifestUrl':
                    'https://manifest.googlevideo.com/hls/broken/master.m3u8',
                'adaptiveFormats': [
                  {
                    'itag': 136,
                    'mimeType': 'video/mp4; codecs="avc1.4D401F"',
                    'width': 1280,
                    'height': 720,
                    'url': 'https://rr3.googlevideo.com/videoplayback?itag=136&c=VISIONOS',
                  },
                ],
              },
            }),
            200,
          );
        }
        if (req.url.host == 'manifest.googlevideo.com') {
          return http.Response('', 503);
        }
        if (req.url.host == 'rr3.googlevideo.com') {
          return http.Response('', 206);
        }
        return http.Response('', 404);
      });

      final visionClient = InnerTubeClient(
        httpClient: mockVisionHlsFail,
        config: AppConfig(
          maxRetries: 0,
          playerIdentities: const [ClientIdentities.visionOs],
        ),
        auth: SapisidHashAuth(store: InMemoryCredentialStore()),
        credentialStore: InMemoryCredentialStore(),
      );
      final visionResolved = await PlayerAdapter(visionClient)
          .resolveVideoStreamUrl('vid_vision_hls_fail');
      expect(visionResolved, isNull);
    });
  });
}

final class _StubAudioEngine implements AudioEngine {
  final _playing = StreamController<bool>.broadcast();
  final _buffering = StreamController<bool>.broadcast();
  final _pos = StreamController<Duration>.broadcast();
  final _dur = StreamController<Duration>.broadcast();
  final _buf = StreamController<Duration>.broadcast();
  final _done = StreamController<void>.broadcast();
  final _err = StreamController<String>.broadcast();
  final _log = StreamController<String>.broadcast();
  final _tc = StreamController<AudioTrackTransition>.broadcast();
  final _dev = StreamController<List<AudioDevice>>.broadcast();

  Duration? lastStartPosition;

  @override
  int get instanceId => 1;
  @override
  String get activeAudioFilter => '';
  @override
  double get volume => 1.0;
  @override
  double get loudnessTrimDb => 0.0;
  @override
  String get selectedAudioDeviceId => AudioDevice.auto.id;
  @override
  List<AudioDevice> get currentAudioDevices => const [AudioDevice.auto];
  @override
  List<String> get recentLogs => const [];
  @override
  Stream<bool> get playingStream => _playing.stream;
  @override
  Stream<bool> get bufferingStream => _buffering.stream;
  @override
  Stream<Duration> get positionStream => _pos.stream;
  @override
  Stream<Duration> get durationStream => _dur.stream;
  @override
  Stream<Duration> get bufferedStream => _buf.stream;
  @override
  Stream<void> get completedStream => _done.stream;
  @override
  Stream<String> get errorStream => _err.stream;
  @override
  Stream<String> get logStream => _log.stream;
  @override
  Stream<AudioTrackTransition> get trackChangedStream => _tc.stream;
  @override
  Stream<List<AudioDevice>> audioDevices() => _dev.stream;

  @override
  Future<void> initialize() async {}
  @override
  Future<void> open(
    Uri streamUri, {
    Map<String, String>? httpHeaders,
    Duration? startPosition,
    bool autoPlay = true,
  }) async {
    lastStartPosition = startPosition;
    _playing.add(autoPlay);
  }

  @override
  Future<void> preloadNext(
    Uri streamUri, {
    Map<String, String>? httpHeaders,
  }) async {}
  @override
  Future<bool> advanceToPreloaded({Uri? expectedUri}) async => false;
  @override
  Future<void> clearPreloadedNext() async {}
  @override
  Future<void> play() async => _playing.add(true);
  @override
  Future<void> pause() async => _playing.add(false);
  @override
  Future<void> stop() async => _playing.add(false);
  @override
  Future<void> seek(Duration position) async => _pos.add(position);
  @override
  Future<void> setVolume(double volume01) async {}
  @override
  Future<void> setLoudnessTrimDb(double trimDb) async {}
  @override
  Future<void> setAudioFilter(String afString) async {}
  @override
  Future<void> setAudioDevice(String deviceId) async {}
  @override
  Future<void> recreate({Duration? resumePosition, bool? autoPlay}) async {}
  @override
  Future<void> dispose() async {
    await Future.wait([
      _playing.close(),
      _buffering.close(),
      _pos.close(),
      _dur.close(),
      _buf.close(),
      _done.close(),
      _err.close(),
      _log.close(),
      _tc.close(),
      _dev.close(),
    ]);
  }
}
