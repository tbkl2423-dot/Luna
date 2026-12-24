import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:ytmusic_client/core/config/app_config.dart';
import 'package:ytmusic_client/core/innertube/auth.dart';
import 'package:ytmusic_client/core/innertube/innertube_client.dart';
import 'package:ytmusic_client/core/innertube/models/models.dart';
import 'package:ytmusic_client/core/innertube/search_adapter.dart';
import 'package:ytmusic_client/state/search_state.dart';

void main() {
  test('SearchAdapter parses English aurra All response: spell correction, hero topResult, musicCardShelfRenderer.contents, flat itemSectionRenderer rows, and all localized shelves', () {
    final results = SearchAdapter.parseSearchResponse(
      _sampleSearchPayload(),
      query: 'aurra',
      filter: SearchFilter.all,
    );

    // 1. Spell correction parsed cleanly without blocking subsequent sections.
    expect(results.spellCorrection, isNotNull);
    expect(results.spellCorrection!.correctedQuery, 'aurora');
    expect(results.spellCorrection!.originalQuery, 'aurra');
    expect(results.spellCorrection!.isDidYouMean, isFalse);

    // 2. Top Result hero card parsed.
    expect(results.topResult, isA<FeedTrack>());
    final hero = (results.topResult! as FeedTrack).track;
    expect(hero.videoId, 'hero_vid_001');
    expect(hero.title, 'River North - Supernova');

    // 3. Inline mixed items from BOTH musicCardShelfRenderer.contents (skipping
    // messageRenderer) AND flat itemSectionRenderer rows — preserving distinct
    // videoIds even when titles match hero, and deduplicating exact (kind, id).
    expect(results.topResultSubItems, hasLength(4));
    final sub0 = results.topResultSubItems[0] as FeedTrack;
    expect(sub0.track.videoId, 'card_song_001');
    expect(sub0.track.isVideo, isFalse);
    final sub1 = results.topResultSubItems[1] as FeedTrack;
    expect(sub1.track.videoId, 'card_video_002');
    expect(sub1.track.title, 'River North - Supernova');
    expect(sub1.track.isVideo, isTrue);
    final sub2 = results.topResultSubItems[2] as FeedTrack;
    expect(sub2.track.videoId, 'flat_song_003');
    expect(sub2.track.isVideo, isFalse);
    final sub3 = results.topResultSubItems[3] as FeedTrack;
    expect(sub3.track.videoId, 'flat_video_004');
    expect(sub3.track.isVideo, isTrue);

    // 4. All localized & custom category shelves preserved in order.
    expect(
      results.shelves.map((s) => s.title).toList(),
      equals([
        'Songs',
        'Videos',
        'Albums',
        'Artists',
        'Community playlists',
        'Other results',
      ]),
    );
    expect(results.shelves[0].showAllFilter, SearchFilter.songs);
    expect(results.shelves[1].showAllFilter, SearchFilter.videos);
    expect(results.shelves[1].isVideoShelf, isTrue);
    expect(results.shelves[2].showAllFilter, SearchFilter.albums);
    expect(results.shelves[2].items.single, isA<FeedAlbum>());
    expect(results.shelves[3].showAllFilter, SearchFilter.artists);
    expect(results.shelves[3].items.single, isA<FeedArtist>());
    expect(results.shelves[4].showAllFilter, SearchFilter.playlists);
    expect(results.shelves[4].items.single, isA<FeedPlaylist>());
    expect(results.shelves[5].items, hasLength(1));
  });

  test('SearchAdapter keeps flat itemSectionRenderer rows in a shelf on filtered category tabs', () {
    final filtered = SearchAdapter.parseSearchResponse(
      {
        'contents': {
          'tabbedSearchResultsRenderer': {
            'tabs': [
              {
                'tabRenderer': {
                  'content': {
                    'sectionListRenderer': {
                      'contents': [
                        {
                          'itemSectionRenderer': {
                            'contents': [
                              _responsiveSong(
                                videoId: 'song_only_1',
                                title: 'Aurora',
                                subtitle: 'Song • Neon River • 3:21',
                              ),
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
      },
      query: 'aurra',
      filter: SearchFilter.songs,
    );

    expect(filtered.topResultSubItems, isEmpty);
    expect(filtered.shelves, hasLength(1));
    expect(filtered.shelves.single.items, hasLength(1));
    expect(
      (filtered.shelves.single.items.single as FeedTrack).track.videoId,
      'song_only_1',
    );
  });

  test('SearchAdapter ignores reloadContinuationData and parses continuationItemRenderer + onResponseReceivedCommands', () {
    final reloadOnly = SearchAdapter.parseSearchResponse(
      {
        'contents': {
          'tabbedSearchResultsRenderer': {
            'tabs': [
              {
                'tabRenderer': {
                  'content': {
                    'sectionListRenderer': {
                      'continuations': [
                        {
                          'reloadContinuationData': {
                            'continuation': 'reload_not_pagination',
                          },
                        },
                      ],
                      'contents': [
                        {
                          'musicShelfRenderer': {
                            'title': {
                              'runs': [
                                {'text': 'Songs'},
                              ],
                            },
                            'contents': [
                              _responsiveSong(
                                videoId: 's1',
                                title: 'Song One',
                                subtitle: 'Song • Artist • 3:00',
                              ),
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
      },
      query: 'song',
      filter: SearchFilter.all,
    );
    expect(reloadOnly.continuation, isNull);

    final fromCommands = SearchAdapter.parseSearchResponse(
      {
        'onResponseReceivedCommands': [
          {
            'appendContinuationItemsAction': {
              'continuationItems': [
                _responsiveSong(
                  videoId: 'cmd_s1',
                  title: 'Command Song',
                  subtitle: 'Song • Artist • 2:45',
                ),
                {
                  'continuationItemRenderer': {
                    'continuationEndpoint': {
                      'continuationCommand': {'token': 'next_cmd_tok'},
                    },
                  },
                },
              ],
            },
          },
        ],
      },
      query: 'song',
      filter: SearchFilter.songs,
    );
    expect(fromCommands.shelves, hasLength(1));
    expect(
      (fromCommands.shelves.single.items.single as FeedTrack).track.videoId,
      'cmd_s1',
    );
    expect(fromCommands.continuation, 'next_cmd_tok');
  });

  test('SearchState.loadMore sends body-only continuation, deduplicates, appends All shelves, hops empty pages, and surfaces errors', () async {
    final requests = <({Uri url, Map<String, dynamic> body})>[];
    var shouldFail = false;

    final mockHttp = MockClient((req) async {
      final body = jsonDecode(req.body) as Map<String, dynamic>;
      requests.add((url: req.url, body: body));
      if (shouldFail) {
        return http.Response('Internal Error', 500);
      }
      final cont = body['continuation'] as String?;
      if (cont == null) {
        final params = body['params'] as String?;
        if (params == null) {
          return http.Response(
            jsonEncode({
              'contents': {
                'sectionListRenderer': {
                  'continuations': [
                    {
                      'nextContinuationData': {'continuation': 'all_p2'},
                    },
                  ],
                  'contents': [
                    {
                      'musicShelfRenderer': {
                        'title': {
                          'runs': [
                            {'text': 'Songs'},
                          ],
                        },
                        'contents': [
                          _responsiveSong(
                            videoId: 'a1',
                            title: 'Alpha',
                            subtitle: 'Song • A • 3:00',
                          ),
                        ],
                      },
                    },
                  ],
                },
              },
            }),
            200,
            headers: const {'content-type': 'application/json; charset=utf-8'},
          );
        }
        return http.Response(
          jsonEncode({
            'contents': {
              'sectionListRenderer': {
                'contents': [
                  {
                    'musicShelfRenderer': {
                      'title': {
                        'runs': [
                          {'text': 'Songs'},
                        ],
                      },
                      'continuations': [
                        {
                          'nextContinuationData': {
                            'continuation': 'tok_with_pct%3D',
                          },
                        },
                      ],
                      'contents': [
                        _responsiveSong(
                          videoId: 's1',
                          title: 'One',
                          subtitle: 'Song • A • 3:00',
                        ),
                        _responsiveSong(
                          videoId: 's2',
                          title: 'Two',
                          subtitle: 'Song • A • 3:10',
                        ),
                      ],
                    },
                  },
                ],
              },
            },
          }),
          200,
          headers: const {'content-type': 'application/json; charset=utf-8'},
        );
      }
      if (cont == 'all_p2') {
        return http.Response(
          jsonEncode({
            'continuationContents': {
              'sectionListContinuation': {
                'contents': [
                  {
                    'musicShelfRenderer': {
                      'title': {
                        'runs': [
                          {'text': 'Videos'},
                        ],
                      },
                      'contents': [
                        _responsiveVideo(
                          videoId: 'v1',
                          title: 'Video One',
                          subtitle: 'Video • A • 4:00',
                        ),
                      ],
                    },
                  },
                  {
                    'musicShelfRenderer': {
                      'title': {
                        'runs': [
                          {'text': 'Other'},
                        ],
                      },
                      'contents': [
                        _responsiveSong(
                          videoId: 'o1',
                          title: 'Other Song',
                          subtitle: 'Song • B • 2:30',
                        ),
                      ],
                    },
                  },
                ],
              },
            },
          }),
          200,
          headers: const {'content-type': 'application/json; charset=utf-8'},
        );
      }
      if (cont == 'tok_with_pct%3D') {
        // Return only duplicate items + a next token so SearchState auto-hops!
        return http.Response(
          jsonEncode({
            'continuationContents': {
              'musicShelfContinuation': {
                'continuations': [
                  {
                    'nextContinuationData': {'continuation': 'tok_p3'},
                  },
                ],
                'contents': [
                  _responsiveSong(
                    videoId: 's2',
                    title: 'Two',
                    subtitle: 'Song • A • 3:10',
                  ),
                ],
              },
            },
          }),
          200,
          headers: const {'content-type': 'application/json; charset=utf-8'},
        );
      }
      if (cont == 'tok_p3') {
        return http.Response(
          jsonEncode({
            'continuationContents': {
              'musicShelfContinuation': {
                'continuations': [
                  {
                    'nextContinuationData': {'continuation': 'tok_p4'},
                  },
                ],
                'contents': [
                  _responsiveSong(
                    videoId: 's2',
                    title: 'Two',
                    subtitle: 'Song • A • 3:10',
                  ),
                  _responsiveSong(
                    videoId: 's3',
                    title: 'Three',
                    subtitle: 'Song • A • 3:20',
                  ),
                ],
              },
            },
          }),
          200,
          headers: const {'content-type': 'application/json; charset=utf-8'},
        );
      }
      return http.Response('{}', 200);
    });

    final store = InMemoryCredentialStore();
    final client = InnerTubeClient(
      httpClient: mockHttp,
      config: AppConfig(maxRetries: 0),
      auth: SapisidHashAuth(store: store),
      credentialStore: store,
    );
    final search = SearchState(searchAdapter: SearchAdapter(client));
    addTearDown(search.dispose);

    // 1. All tab preserves multiple new shelves returned by sectionListContinuation.
    await search.search('test', filter: SearchFilter.all);
    expect(search.hasMore, isTrue);
    await search.loadMore();
    expect(
      search.shelves.map((s) => s.title).toList(),
      equals(['Songs', 'Videos', 'Other']),
    );
    expect(search.hasMore, isFalse);

    // 2. Songs tab sends body-only continuation (no double-encoded queryParams),
    //    auto-hops past duplicate-only page, and deduplicates overlapping items.
    await search.search('test', filter: SearchFilter.songs);
    expect(search.shelves.single.items, hasLength(2));
    await search.loadMore();
    final contReq = requests.firstWhere(
      (r) => r.body['continuation'] == 'tok_with_pct%3D',
    );
    expect(contReq.url.queryParameters.containsKey('ctoken'), isFalse);
    expect(contReq.url.queryParameters.containsKey('continuation'), isFalse);
    expect(
      search.shelves.single.items
          .map((i) => (i as FeedTrack).track.videoId)
          .toList(),
      equals(['s1', 's2', 's3']),
    );
    expect(search.hasMore, isTrue);

    // 3. Network failure surfaces loadMoreError cleanly instead of silent no-op.
    shouldFail = true;
    await search.loadMore();
    expect(search.loadMoreError, isNotNull);
    expect(search.hasMore, isTrue);
  });
}

Map<String, dynamic> _sampleSearchPayload() => {
  'contents': {
    'tabbedSearchResultsRenderer': {
      'tabs': [
        {
          'tabRenderer': {
            'content': {
              'sectionListRenderer': {
                'contents': [
                  {
                    'itemSectionRenderer': {
                      'contents': [
                        {
                          'showingResultsForRenderer': {
                            'showingResultsFor': {
                              'runs': [
                                {'text': 'Showing results for:'},
                              ],
                            },
                            'correctedQuery': {
                              'runs': [
                                {'text': 'aurora', 'italics': true},
                              ],
                            },
                            'correctedQueryEndpoint': {
                              'searchEndpoint': {'query': 'aurora'},
                            },
                            'searchInsteadFor': {
                              'runs': [
                                {'text': 'Search instead for:'},
                              ],
                            },
                            'originalQuery': {
                              'runs': [
                                {'text': 'aurra'},
                              ],
                            },
                            'originalQueryEndpoint': {
                              'searchEndpoint': {'query': 'aurra'},
                            },
                          },
                        },
                      ],
                    },
                  },
                  {
                    'musicCardShelfRenderer': {
                      'header': {
                        'musicCardShelfHeaderBasicRenderer': {
                          'title': {
                            'runs': [
                              {'text': 'Top result'},
                            ],
                          },
                        },
                      },
                      'title': {
                        'runs': [
                          {
                            'text': 'River North - Supernova',
                            'navigationEndpoint': {
                              'watchEndpoint': {
                                'videoId': 'hero_vid_001',
                                'watchEndpointMusicSupportedConfigs': {
                                  'watchEndpointMusicConfig': {
                                    'musicVideoType': 'MUSIC_VIDEO_TYPE_OMV',
                                  },
                                },
                              },
                            },
                          },
                        ],
                      },
                      'subtitle': {
                        'runs': [
                          {'text': 'Video'},
                          {'text': ' • '},
                          {'text': 'River North'},
                          {'text': ' • '},
                          {'text': '3:45'},
                        ],
                      },
                      'thumbnail': {
                        'musicThumbnailRenderer': {
                          'thumbnail': {
                            'thumbnails': [
                              {
                                'url': 'https://img.example/hero.jpg',
                                'width': 320,
                                'height': 180,
                              },
                            ],
                          },
                        },
                      },
                      'contents': [
                        {
                          'messageRenderer': {
                            'text': {
                              'runs': [
                                {'text': 'Others'},
                              ],
                            },
                          },
                        },
                        // Exact duplicate of hero should be deduplicated cleanly.
                        _responsiveVideo(
                          videoId: 'hero_vid_001',
                          title: 'River North - Supernova',
                          subtitle: 'Video • River North • 3:45',
                        ),
                        _responsiveSong(
                          videoId: 'card_song_001',
                          title: 'Supernova',
                          subtitle: 'Song • River North • 3:42',
                        ),
                        // Same title as hero but different videoId MUST be kept.
                        _responsiveVideo(
                          videoId: 'card_video_002',
                          title: 'River North - Supernova',
                          subtitle: 'Video • BARISMANCO-TV • 3:48',
                        ),
                      ],
                    },
                  },
                  // Flat itemSectionRenderer rows (live YouTube Music 2026 All shape)
                  {
                    'itemSectionRenderer': {
                      'contents': [
                        _responsiveSong(
                          videoId: 'flat_song_003',
                          title: 'Aurora',
                          subtitle: 'Song • Neon River • 3:20',
                        ),
                      ],
                    },
                  },
                  {
                    'itemSectionRenderer': {
                      'contents': [
                        _responsiveVideo(
                          videoId: 'flat_video_004',
                          title: 'Supernova (Live)',
                          subtitle: 'Video • Winter Sky • 4:02',
                        ),
                      ],
                    },
                  },
                  {
                    'musicShelfRenderer': {
                      'title': {
                        'runs': [
                          {'text': 'Songs'},
                        ],
                      },
                      'contents': [
                        _responsiveSong(
                          videoId: 'shelf_song_010',
                          title: 'Nightfall',
                          subtitle: 'Gazapizm • 3:15',
                        ),
                      ],
                    },
                  },
                  {
                    'musicShelfRenderer': {
                      'title': {
                        'runs': [
                          {'text': 'Videos'},
                        ],
                      },
                      'contents': [
                        _responsiveVideo(
                          videoId: 'shelf_vid_020',
                          title: 'Aurora Video',
                          subtitle: 'BARISMANCO-TV • 4:10',
                        ),
                      ],
                    },
                  },
                  {
                    'musicShelfRenderer': {
                      'title': {
                        'runs': [
                          {'text': 'Albums'},
                        ],
                      },
                      'contents': [
                        {
                          'musicResponsiveListItemRenderer': {
                            'navigationEndpoint': {
                              'browseEndpoint': {
                                'browseId': 'MPREb_super_aurora',
                                'browseEndpointContextSupportedConfigs': {
                                  'browseEndpointContextMusicConfig': {
                                    'pageType': 'MUSIC_PAGE_TYPE_ALBUM',
                                  },
                                },
                              },
                            },
                            'flexColumns': [
                              {
                                'musicResponsiveListItemFlexColumnRenderer': {
                                  'text': {
                                    'runs': [
                                      {'text': 'Night Journey'},
                                    ],
                                  },
                                },
                              },
                              {
                                'musicResponsiveListItemFlexColumnRenderer': {
                                  'text': {
                                    'runs': [
                                      {'text': 'Album • River North • 1986'},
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
                  {
                    'musicShelfRenderer': {
                      'title': {
                        'runs': [
                          {'text': 'Artists'},
                        ],
                      },
                      'contents': [
                        {
                          'musicResponsiveListItemRenderer': {
                            'navigationEndpoint': {
                              'browseEndpoint': {
                                'browseId': 'UC_baris_manco',
                                'browseEndpointContextSupportedConfigs': {
                                  'browseEndpointContextMusicConfig': {
                                    'pageType': 'MUSIC_PAGE_TYPE_ARTIST',
                                  },
                                },
                              },
                            },
                            'flexColumns': [
                              {
                                'musicResponsiveListItemFlexColumnRenderer': {
                                  'text': {
                                    'runs': [
                                      {'text': 'River North'},
                                    ],
                                  },
                                },
                              },
                              {
                                'musicResponsiveListItemFlexColumnRenderer': {
                                  'text': {
                                    'runs': [
                                      {
                                        'text':
                                            'Artist • 2.1M monthly listeners',
                                      },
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
                  {
                    'musicShelfRenderer': {
                      'title': {
                        'runs': [
                          {'text': 'Community playlists'},
                        ],
                      },
                      'contents': [
                        {
                          'musicResponsiveListItemRenderer': {
                            'navigationEndpoint': {
                              'browseEndpoint': {
                                'browseId': 'VLPL_baris_mix',
                                'browseEndpointContextSupportedConfigs': {
                                  'browseEndpointContextMusicConfig': {
                                    'pageType': 'MUSIC_PAGE_TYPE_PLAYLIST',
                                  },
                                },
                              },
                            },
                            'flexColumns': [
                              {
                                'musicResponsiveListItemFlexColumnRenderer': {
                                  'text': {
                                    'runs': [
                                      {'text': 'River North Essentials'},
                                    ],
                                  },
                                },
                              },
                              {
                                'musicResponsiveListItemFlexColumnRenderer': {
                                  'text': {
                                    'runs': [
                                      {'text': 'Playlist • 40 songs'},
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
                  {
                    'musicShelfRenderer': {
                      'title': {
                        'runs': [
                          {'text': 'Other results'},
                        ],
                      },
                      'contents': [
                        _responsiveSong(
                          videoId: 'other_song_099',
                          title: 'Blue Skies',
                          subtitle: 'Song • Valley Road • 2:55',
                        ),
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

Map<String, dynamic> _responsiveSong({
  required String videoId,
  required String title,
  required String subtitle,
}) => {
  'musicResponsiveListItemRenderer': {
    'playlistItemData': {'videoId': videoId},
    'thumbnail': {
      'musicThumbnailRenderer': {
        'thumbnail': {
          'thumbnails': [
            {
              'url': 'https://img.example/$videoId.jpg',
              'width': 120,
              'height': 120,
            },
          ],
        },
      },
    },
    'flexColumns': [
      {
        'musicResponsiveListItemFlexColumnRenderer': {
          'text': {
            'runs': [
              {
                'text': title,
                'navigationEndpoint': {
                  'watchEndpoint': {
                    'videoId': videoId,
                    'watchEndpointMusicSupportedConfigs': {
                      'watchEndpointMusicConfig': {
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
              {'text': subtitle},
            ],
          },
        },
      },
    ],
  },
};

Map<String, dynamic> _responsiveVideo({
  required String videoId,
  required String title,
  required String subtitle,
}) => {
  'musicResponsiveListItemRenderer': {
    'playlistItemData': {'videoId': videoId},
    'thumbnail': {
      'musicThumbnailRenderer': {
        'thumbnail': {
          'thumbnails': [
            {
              'url': 'https://img.example/$videoId.jpg',
              'width': 320,
              'height': 180,
            },
          ],
        },
      },
    },
    'flexColumns': [
      {
        'musicResponsiveListItemFlexColumnRenderer': {
          'text': {
            'runs': [
              {
                'text': title,
                'navigationEndpoint': {
                  'watchEndpoint': {
                    'videoId': videoId,
                    'watchEndpointMusicSupportedConfigs': {
                      'watchEndpointMusicConfig': {
                        'musicVideoType': 'MUSIC_VIDEO_TYPE_UGC',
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
              {'text': subtitle},
            ],
          },
        },
      },
    ],
  },
};
