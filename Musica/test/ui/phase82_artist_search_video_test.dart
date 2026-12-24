import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:material_ui/material_ui.dart';
import 'package:ytmusic_client/core/config/app_config.dart';
import 'package:ytmusic_client/core/config/client_identity.dart';
import 'package:ytmusic_client/core/config/settings_store.dart';
import 'package:ytmusic_client/core/innertube/auth.dart';
import 'package:ytmusic_client/core/innertube/browse_adapter.dart';
import 'package:ytmusic_client/core/innertube/innertube_client.dart';
import 'package:ytmusic_client/core/innertube/player_adapter.dart';
import 'package:ytmusic_client/core/innertube/search_adapter.dart';
import 'package:ytmusic_client/core/storage/analytics_dao.dart';
import 'package:ytmusic_client/core/storage/app_database.dart';
import 'package:ytmusic_client/core/storage/listening_session_dao.dart';
import 'package:ytmusic_client/core/storage/track_dao.dart';
import 'package:ytmusic_client/main.dart';
import 'package:ytmusic_client/state/analytics_state.dart';
import 'package:ytmusic_client/state/app_state.dart';
import 'package:ytmusic_client/state/models/models.dart';
import 'package:ytmusic_client/state/search_state.dart';

import '../helpers/fake_audio_engine.dart';
import '../helpers/signed_in_credential_store.dart';

const Map<String, String> _utf8JsonHeaders = {
  'content-type': 'application/json; charset=utf-8',
};

Map<String, dynamic> _mockFullAllSearchPayload() {
  return {
    'contents': {
      'tabbedSearchResultsRenderer': {
        'tabs': [
          {
            'tabRenderer': {
              'content': {
                'sectionListRenderer': {
                  'contents': [
                    {
                      'musicCardShelfRenderer': {
                        'title': {
                          'runs': [
                            {
                              'text': 'Petite Meller',
                              'navigationEndpoint': {
                                'browseEndpoint': {
                                  'browseId': 'UCpetite_meller_01',
                                },
                              },
                            },
                          ],
                        },
                        'subtitle': {
                          'runs': [
                            {'text': 'Artist'},
                            {'text': ' • '},
                            {'text': '412K monthly listeners'},
                          ],
                        },
                        'thumbnail': {
                          'musicThumbnailRenderer': {
                            'thumbnail': {
                              'thumbnails': [
                                {
                                  'url':
                                      'https://img.example/petite_avatar.jpg',
                                  'width': 226,
                                  'height': 226,
                                },
                              ],
                            },
                          },
                        },
                      },
                    },
                    {
                      'musicShelfRenderer': {
                        'title': {
                          'runs': [
                            {'text': 'Songs'},
                          ],
                        },
                        'bottomEndpoint': {
                          'searchEndpoint': {
                            'query': 'Petite Meller',
                            'params': 'EgWKAQIIAWoMEAMQBBAJEAoQBRAV',
                          },
                        },
                        'contents': [
                          {
                            'musicResponsiveListItemRenderer': {
                              'playlistItemData': {'videoId': 'pm_song_001'},
                              'thumbnail': {
                                'musicThumbnailRenderer': {
                                  'thumbnail': {
                                    'thumbnails': [
                                      {
                                        'url':
                                            'https://img.example/baby_love.jpg',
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
                                          'text': 'Baby Love',
                                          'navigationEndpoint': {
                                            'watchEndpoint': {
                                              'videoId': 'pm_song_001',
                                              'watchEndpointMusicSupportedConfigs':
                                                  {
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
                                        {'text': 'Song'},
                                        {'text': ' • '},
                                        {
                                          'text': 'Petite Meller',
                                          'navigationEndpoint': {
                                            'browseEndpoint': {
                                              'browseId': 'UCpetite_meller_01',
                                            },
                                          },
                                        },
                                        {'text': ' • '},
                                        {'text': 'Lil Empire'},
                                        {'text': ' • '},
                                        {'text': '3:32'},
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
                            {'text': 'Videos'},
                          ],
                        },
                        'bottomEndpoint': {
                          'searchEndpoint': {
                            'query': 'Petite Meller',
                            'params': 'EgWKAQIQAWoMEAMQBBAJEAoQBRAV',
                          },
                        },
                        'contents': [
                          {
                            'musicResponsiveListItemRenderer': {
                              'playlistItemData': {'videoId': 'pm_vid_001'},
                              'thumbnail': {
                                'musicThumbnailRenderer': {
                                  'thumbnail': {
                                    'thumbnails': [
                                      {
                                        'url':
                                            'https://img.example/mv_16x9.jpg',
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
                                          'text': 'Baby Love (Official Video)',
                                          'navigationEndpoint': {
                                            'watchEndpoint': {
                                              'videoId': 'pm_vid_001',
                                              'watchEndpointMusicSupportedConfigs':
                                                  {
                                                    'watchEndpointMusicConfig':
                                                        {
                                                          'musicVideoType': 'MUSIC_VIDEO_TYPE_OMV',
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
                                        {'text': 'Petite Meller'},
                                        {'text': ' • '},
                                        {'text': '18M views'},
                                        {'text': ' • '},
                                        {'text': '3:49'},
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
                            {'text': 'Albums'},
                          ],
                        },
                        'contents': [
                          {
                            'musicResponsiveListItemRenderer': {
                              'navigationEndpoint': {
                                'browseEndpoint': {
                                  'browseId': 'MPREb_lil_empire',
                                },
                              },
                              'thumbnail': {
                                'musicThumbnailRenderer': {
                                  'thumbnail': {
                                    'thumbnails': [
                                      {
                                        'url': 'https://img.example/lil_empire.jpg',
                                        'width': 226,
                                        'height': 226,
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
                                        {'text': 'Lil Empire'},
                                      ],
                                    },
                                  },
                                },
                                {
                                  'musicResponsiveListItemFlexColumnRenderer': {
                                    'text': {
                                      'runs': [
                                        {'text': 'Album'},
                                        {'text': ' • '},
                                        {
                                          'text': 'Petite Meller',
                                          'navigationEndpoint': {
                                            'browseEndpoint': {
                                              'browseId': 'UCpetite_meller_01',
                                            },
                                          },
                                        },
                                        {'text': ' • '},
                                        {'text': '2016'},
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
                                  'browseId': 'UCpetite_meller_01',
                                },
                              },
                              'thumbnail': {
                                'musicThumbnailRenderer': {
                                  'thumbnail': {
                                    'thumbnails': [
                                      {
                                        'url': 'https://img.example/petite_avatar.jpg',
                                        'width': 226,
                                        'height': 226,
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
                                        {'text': 'Petite Meller'},
                                      ],
                                    },
                                  },
                                },
                                {
                                  'musicResponsiveListItemFlexColumnRenderer': {
                                    'text': {
                                      'runs': [
                                        {'text': 'Artist'},
                                        {'text': ' • '},
                                        {'text': '412K monthly listeners'},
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
                            {'text': 'Playlists'},
                          ],
                        },
                        'contents': [
                          {
                            'musicResponsiveListItemRenderer': {
                              'navigationEndpoint': {
                                'browseEndpoint': {
                                  'browseId': 'VLPLpetite_best',
                                },
                              },
                              'thumbnail': {
                                'musicThumbnailRenderer': {
                                  'thumbnail': {
                                    'thumbnails': [
                                      {
                                        'url': 'https://img.example/pl.jpg',
                                        'width': 226,
                                        'height': 226,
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
                                        {'text': 'Presenting Petite Meller'},
                                      ],
                                    },
                                  },
                                },
                                {
                                  'musicResponsiveListItemFlexColumnRenderer': {
                                    'text': {
                                      'runs': [
                                        {'text': 'YouTube Music'},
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
}

Map<String, dynamic> _mockSearchSuggestionsPayload() {
  return {
    'contents': [
      {
        'searchSuggestionsSectionRenderer': {
          'contents': [
            {
              'historySuggestionRenderer': {
                'suggestion': {
                  'runs': [
                    {'text': 'petite meller', 'bold': true},
                  ],
                },
                'navigationEndpoint': {
                  'searchEndpoint': {'query': 'petite meller'},
                },
                'serviceEndpoint': {
                  'feedbackEndpoint': {
                    'feedbackToken': 'FB_TOKEN_DELETE_HIST_1',
                  },
                },
              },
            },
            {
              'searchSuggestionRenderer': {
                'suggestion': {
                  'runs': [
                    {'text': 'petite ', 'bold': false},
                    {'text': 'meller baby love', 'bold': true},
                  ],
                },
                'navigationEndpoint': {
                  'searchEndpoint': {'query': 'petite meller baby love'},
                },
              },
            },
            {
              'musicResponsiveListItemRenderer': {
                'navigationEndpoint': {
                  'browseEndpoint': {'browseId': 'UCpetite_meller_01'},
                },
                'thumbnail': {
                  'musicThumbnailRenderer': {
                    'thumbnail': {
                      'thumbnails': [
                        {
                          'url': 'https://img.example/petite_avatar.jpg',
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
                          {'text': 'Petite Meller'},
                        ],
                      },
                    },
                  },
                  {
                    'musicResponsiveListItemFlexColumnRenderer': {
                      'text': {
                        'runs': [
                          {'text': 'Artist'},
                          {'text': ' • '},
                          {'text': '412K monthly listeners'},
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
  };
}

Map<String, dynamic> _mockArtistPagePayload() {
  return {
    'header': {
      'musicImmersiveHeaderRenderer': {
        'title': {
          'runs': [
            {'text': 'Petite Meller'},
          ],
        },
        'monthlyListenerCount': {
          'runs': [
            {'text': '412K monthly listeners'},
          ],
        },
        'description': {
          'runs': [
            {'text': 'French-Israeli pop artist.'},
          ],
        },
        'thumbnail': {
          'musicThumbnailRenderer': {
            'thumbnail': {
              'thumbnails': [
                {
                  'url': 'https://img.example/petite_banner.jpg',
                  'width': 800,
                  'height': 450,
                },
              ],
            },
          },
        },
      },
    },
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
                            {'text': 'Songs'},
                          ],
                        },
                        'bottomEndpoint': {
                          'browseEndpoint': {'browseId': 'VLOLAK5uy_top_songs'},
                        },
                        'contents': [
                          {
                            'musicResponsiveListItemRenderer': {
                              'playlistItemData': {'videoId': 'pm_song_001'},
                              'thumbnail': {
                                'musicThumbnailRenderer': {
                                  'thumbnail': {
                                    'thumbnails': [
                                      {
                                        'url':
                                            'https://img.example/baby_love.jpg',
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
                                        {'text': 'Baby Love'},
                                      ],
                                    },
                                  },
                                },
                                {
                                  'musicResponsiveListItemFlexColumnRenderer': {
                                    'text': {
                                      'runs': [
                                        {
                                          'text': 'Petite Meller',
                                          'navigationEndpoint': {
                                            'browseEndpoint': {
                                              'browseId': 'UCpetite_meller_01',
                                            },
                                          },
                                        },
                                        {'text': ' • '},
                                        {'text': '3:32'},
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
                      'musicCarouselShelfRenderer': {
                        'header': {
                          'musicCarouselShelfBasicHeaderRenderer': {
                            'title': {
                              'runs': [
                                {'text': 'Albums'},
                              ],
                            },
                          },
                        },
                        'contents': [
                          {
                            'musicTwoRowItemRenderer': {
                              'title': {
                                'runs': [
                                  {'text': 'Lil Empire'},
                                ],
                              },
                              'subtitle': {
                                'runs': [
                                  {'text': 'Album'},
                                  {'text': ' • '},
                                  {'text': '2016'},
                                ],
                              },
                              'navigationEndpoint': {
                                'browseEndpoint': {
                                  'browseId': 'MPREb_lil_empire',
                                  'browseEndpointContextSupportedConfigs': {
                                    'browseEndpointContextMusicConfig': {
                                      'pageType': 'MUSIC_PAGE_TYPE_ALBUM',
                                    },
                                  },
                                },
                              },
                              'thumbnailRenderer': {
                                'musicThumbnailRenderer': {
                                  'thumbnail': {
                                    'thumbnails': [
                                      {
                                        'url': 'https://img.example/lil_empire.jpg',
                                        'width': 226,
                                        'height': 226,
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
                    {
                      'musicCarouselShelfRenderer': {
                        'header': {
                          'musicCarouselShelfBasicHeaderRenderer': {
                            'title': {
                              'runs': [
                                {'text': 'Similar artists'},
                              ],
                            },
                          },
                        },
                        'contents': [
                          {
                            'musicTwoRowItemRenderer': {
                              'title': {
                                'runs': [
                                  {'text': 'L\'Impératrice'},
                                ],
                              },
                              'subtitle': {
                                'runs': [
                                  {'text': '1,2 Mn abone'},
                                ],
                              },
                              'navigationEndpoint': {
                                'browseEndpoint': {
                                  'browseId': 'UCimperatrice_02',
                                  'browseEndpointContextSupportedConfigs': {
                                    'browseEndpointContextMusicConfig': {
                                      'pageType': 'MUSIC_PAGE_TYPE_ARTIST',
                                    },
                                  },
                                },
                              },
                              'thumbnailRenderer': {
                                'musicThumbnailRenderer': {
                                  'thumbnail': {
                                    'thumbnails': [
                                      {
                                        'url': 'https://img.example/imp.jpg',
                                        'width': 226,
                                        'height': 226,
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
                  ],
                },
              },
            },
          },
        ],
      },
    },
  };
}

void main() {
  test('PlayerAdapter.extractPlayableVideoCandidates prefers VISIONOS/IOS HLS and skips cipher-only formats', () {
    final json = {
      'streamingData': {
        'hlsManifestUrl': 'https://manifest.googlevideo.com/api/manifest/hls_variant/id/test123/file/index.m3u8',
        'formats': [
          {
            'itag': 18,
            'mimeType': 'video/mp4; codecs="avc1.42001E, mp4a.40.2"',
            'width': 640,
            'height': 360,
            'url': 'https://rr1.googlevideo.com/videoplayback?itag=18',
          },
        ],
        'adaptiveFormats': [
          {
            'itag': 137,
            'mimeType': 'video/mp4; codecs="avc1.640028"',
            'width': 1920,
            'height': 1080,
            'signatureCipher': 's=abc&sp=sig&url=https://example.invalid',
          },
          {
            'itag': 136,
            'mimeType': 'video/mp4; codecs="avc1.4d401f"',
            'width': 1280,
            'height': 720,
            'url': 'https://rr1.googlevideo.com/videoplayback?itag=136',
          },
        ],
      },
    };

    final hlsFirst = PlayerAdapter.extractPlayableVideoCandidates(
      json,
      preferHls: true,
    );
    expect(hlsFirst, isNotEmpty);
    expect(hlsFirst.first.isHls, isTrue);
    expect(hlsFirst.first.url, contains('index.m3u8'));
    // Cipher-only 1080p must be skipped; 720p (itag=136) direct MP4 comes before 360p (itag=18).
    final directUrls = hlsFirst
        .where((c) => !c.isHls)
        .map((c) => c.url)
        .toList();
    expect(directUrls, [
      'https://rr1.googlevideo.com/videoplayback?itag=136',
      'https://rr1.googlevideo.com/videoplayback?itag=18',
    ]);

    final directFirst = PlayerAdapter.extractPlayableVideoCandidates(
      json,
      preferHls: false,
    );
    expect(directFirst.first.isHls, isFalse);
    expect(directFirst.first.url, contains('itag=136'));
    expect(directFirst.last.isHls, isTrue);
  });

  test('PlayerAdapter.resolveVideoStreamUrl probes VISIONOS HLS and returns matching client headers', () async {
    final requestedUrls = <String>[];
    final mockHttp = MockClient((req) async {
      requestedUrls.add(req.url.toString());
      if (req.url.path.contains('/youtubei/v1/player')) {
        return http.Response(
          jsonEncode({
            'playabilityStatus': {'status': 'OK'},
            'streamingData': {
              'hlsManifestUrl':
                  'https://manifest.googlevideo.com/hls/v1/index.m3u8',
            },
          }),
          200,
          headers: _utf8JsonHeaders,
        );
      }
      if (req.url.toString().contains('index.m3u8')) {
        expect(req.headers['User-Agent'], ClientIdentities.visionOs.userAgent);
        return http.Response(
          '#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=1200000\n',
          200,
        );
      }
      return http.Response('{}', 404);
    });

    final credStore = InMemoryCredentialStore();
    final client = InnerTubeClient(
      auth: SapisidHashAuth(store: credStore),
      credentialStore: credStore,
      httpClient: mockHttp,
      config: AppConfig(
        playerIdentities: const [
          ClientIdentities.visionOs,
          ClientIdentities.ios,
        ],
      ),
    );
    final adapter = PlayerAdapter(client);

    final resolved = await adapter.resolveVideoStreamUrl('pm_vid_001');
    expect(resolved, isNotNull);
    expect(resolved!.url, contains('index.m3u8'));
    expect(resolved.headers['User-Agent'], ClientIdentities.visionOs.userAgent);
    expect(requestedUrls.any((u) => u.contains('index.m3u8')), isTrue);
  });

  test('PlayerAdapter rejects MUSIC_VIDEO_TYPE_ATV and square 1:1 cover-art videos (720x720 / 1080x1080) even when HLS is present', () {
    // 1. Explicit MUSIC_VIDEO_TYPE_ATV with widescreen or square formats -> empty
    final atvPayload = {
      'videoDetails': {
        'videoId': 'atv_song_01',
        'musicVideoType': 'MUSIC_VIDEO_TYPE_ATV',
      },
      'streamingData': {
        'hlsManifestUrl': 'https://manifest.googlevideo.com/atv/index.m3u8',
        'adaptiveFormats': [
          {
            'itag': 136,
            'mimeType': 'video/mp4; codecs="avc1.4D401F"',
            'width': 720,
            'height': 720,
            'url': 'https://rr1.googlevideo.com/videoplayback?itag=136',
          },
        ],
      },
    };
    expect(PlayerAdapter.extractPlayableVideoCandidates(atvPayload), isEmpty);
    expect(PlayerAdapter.extractBestVideoStreamUrl(atvPayload), isNull);

    // 2. Unknown musicVideoType (e.g. VISIONOS omits musicVideoType) with ONLY 1:1 square cover-art video -> empty!
    final squareCoverPayload = {
      'videoDetails': {'videoId': 'RAut3N1uZuI'},
      'streamingData': {
        'hlsManifestUrl': 'https://manifest.googlevideo.com/sq/index.m3u8',
        'adaptiveFormats': [
          {
            'itag': 137,
            'mimeType': 'video/mp4; codecs="avc1.640020"',
            'width': 1080,
            'height': 1080,
            'url': 'https://rr1.googlevideo.com/videoplayback?itag=137',
          },
          {
            'itag': 136,
            'mimeType': 'video/mp4; codecs="avc1.4D401F"',
            'width': 720,
            'height': 720,
            'url': 'https://rr1.googlevideo.com/videoplayback?itag=136',
          },
        ],
      },
    };
    expect(
      PlayerAdapter.extractPlayableVideoCandidates(squareCoverPayload),
      isEmpty,
    );
    expect(PlayerAdapter.extractBestVideoStreamUrl(squareCoverPayload), isNull);

    // 3. Real widescreen OMV (1280x720) -> H.264 (avc1) MP4 selected first over VP9/AV1 & HLS
    final realVideoPayload = {
      'videoDetails': {
        'videoId': 'YcxhmHEykPg',
        'musicVideoType': 'MUSIC_VIDEO_TYPE_OMV',
      },
      'streamingData': {
        'hlsManifestUrl': 'https://manifest.googlevideo.com/omv/index.m3u8',
        'adaptiveFormats': [
          {
            'itag': 398,
            'mimeType': 'video/mp4; codecs="av01.0.05M.08"',
            'width': 1280,
            'height': 720,
            'url': 'https://rr1.googlevideo.com/videoplayback?itag=398',
          },
          {
            'itag': 247,
            'mimeType': 'video/webm; codecs="vp9"',
            'width': 1280,
            'height': 720,
            'url': 'https://rr1.googlevideo.com/videoplayback?itag=247',
          },
          {
            'itag': 136,
            'mimeType': 'video/mp4; codecs="avc1.4D401F"',
            'width': 1280,
            'height': 720,
            'url': 'https://rr1.googlevideo.com/videoplayback?itag=136',
          },
        ],
      },
    };
    final picked = PlayerAdapter.extractPlayableVideoCandidates(
      realVideoPayload,
    );
    expect(picked.first.isHls, isFalse);
    expect(picked.first.url, contains('itag=136'));
    expect(picked[1].url, contains('itag=247'));
    expect(picked[2].url, contains('itag=398'));
    expect(picked.last.isHls, isTrue);
  });

  test('PlayerAdapter.resolveVideoStreamUrl skips HTTP 403 candidate, picks 206 fallback, and caches per videoId', () async {
    var playerPostCount = 0;
    var probeCount = 0;
    final mockHttp = MockClient((req) async {
      if (req.url.path.contains('/youtubei/v1/player')) {
        playerPostCount++;
        return http.Response(
          jsonEncode({
            'playabilityStatus': {'status': 'OK'},
            'videoDetails': {
              'videoId': 'omv_fb_01',
              'musicVideoType': 'MUSIC_VIDEO_TYPE_OMV',
            },
            'streamingData': {
              'adaptiveFormats': [
                {
                  'itag': 136,
                  'mimeType': 'video/mp4; codecs="avc1.4D401F"',
                  'width': 1280,
                  'height': 720,
                  'url': 'https://rr1.googlevideo.com/videoplayback?itag=136',
                },
                {
                  'itag': 135,
                  'mimeType': 'video/mp4; codecs="avc1.4D401E"',
                  'width': 854,
                  'height': 480,
                  'url': 'https://rr1.googlevideo.com/videoplayback?itag=135',
                },
              ],
            },
          }),
          200,
          headers: _utf8JsonHeaders,
        );
      }
      if (req.url.host == 'rr1.googlevideo.com') {
        probeCount++;
      }
      if (req.url.toString().contains('itag=136')) {
        expect(req.headers['Range'], 'bytes=0-0');
        return http.Response('', 403);
      }
      if (req.url.toString().contains('itag=135')) {
        expect(req.headers['Range'], 'bytes=0-0');
        return http.Response('x', 206);
      }
      return http.Response('', 404);
    });

    final credStore = InMemoryCredentialStore();
    final client = InnerTubeClient(
      auth: SapisidHashAuth(store: credStore),
      credentialStore: credStore,
      httpClient: mockHttp,
      config: AppConfig(playerIdentities: const [ClientIdentities.visionOs]),
    );
    final adapter = PlayerAdapter(client);

    final first = await adapter.resolveVideoStreamUrl('omv_fb_01');
    expect(first, isNotNull);
    expect(first!.url, contains('itag=135'));
    expect(playerPostCount, 1);
    expect(probeCount, 2);

    // Second lookup hits in-memory cache with ZERO additional network calls
    final second = await adapter.resolveVideoStreamUrl('omv_fb_01');
    expect(second?.url, first.url);
    expect(playerPostCount, 1);
    expect(probeCount, 2);
  });

  test('PlayerAdapter.selectBestHlsVideoVariant picks 720p H.264 variant and rejects square 1:1 HLS art playlists', () {
    const squareMaster = '''
#EXTM3U
#EXT-X-STREAM-INF:BANDWIDTH=173902,CODECS="avc1.4D401E,mp4a.40.2",RESOLUTION=480x480
https://manifest.googlevideo.com/sq/480.m3u8
#EXT-X-STREAM-INF:BANDWIDTH=163544,CODECS="avc1.4D4015,mp4a.40.2",RESOLUTION=360x360
https://manifest.googlevideo.com/sq/360.m3u8
''';
    final sqResult = PlayerAdapter.selectBestHlsVideoVariant(squareMaster);
    expect(sqResult.onlySquareArt, isTrue);
    expect(sqResult.variantUrl, isNull);

    const wideMaster = '''
#EXTM3U
#EXT-X-STREAM-INF:BANDWIDTH=2481108,CODECS="vp09.00.40.08,mp4a.40.2",RESOLUTION=1280x720
https://manifest.googlevideo.com/wide/vp9_720.m3u8
#EXT-X-STREAM-INF:BANDWIDTH=6208834,CODECS="avc1.64002A,mp4a.40.2",RESOLUTION=1920x1080
https://manifest.googlevideo.com/wide/avc1_1080.m3u8
#EXT-X-STREAM-INF:BANDWIDTH=3788133,CODECS="avc1.4D4020,mp4a.40.2",RESOLUTION=1280x720
https://manifest.googlevideo.com/wide/avc1_720.m3u8
''';
    final wideResult = PlayerAdapter.selectBestHlsVideoVariant(wideMaster);
    expect(wideResult.onlySquareArt, isFalse);
    expect(
      wideResult.variantUrl,
      'https://manifest.googlevideo.com/wide/avc1_720.m3u8',
    );
  });

  test(
    'BrowseAdapter parses artist page and extracts primary artist name cleanly',
    () {
      expect(
        BrowseAdapter.extractPrimaryArtistName(
          'Petite Meller, Kalman & Guest feat. X',
        ),
        'Petite Meller',
      );
      expect(
        BrowseAdapter.extractPrimaryArtistName('Mac DeMarco • 2019'),
        'Mac DeMarco',
      );

      final page = BrowseAdapter.parseArtistPageResponse(
        _mockArtistPagePayload(),
        browseId: 'UCpetite_meller_01',
      );
      expect(page.name, 'Petite Meller');
      expect(page.subtitle, contains('412K'));
      expect(page.description, contains('French-Israeli'));
      expect(page.topSongs, hasLength(1));
      expect(page.topSongs.first.title, 'Baby Love');
      expect(page.topSongsBrowseId, 'VLOLAK5uy_top_songs');
      expect(page.shelves.map((s) => s.title).toList(), [
        'Albums',
        'Similar artists',
      ]);
      expect(page.shelves.last.items.first, isA<FeedArtist>());
    },
  );

  test('SearchAdapter parses ALL All shelves (including Songs), suggestions, and deletes YT history via /feedback', () async {
    final feedbackTokensPosted = <String>[];
    final mockHttp = MockClient((req) async {
      final body = req.body.isEmpty
          ? const <String, dynamic>{}
          : jsonDecode(req.body) as Map<String, dynamic>;
      if (req.url.path.contains('/youtubei/v1/search')) {
        return http.Response(
          jsonEncode(_mockFullAllSearchPayload()),
          200,
          headers: _utf8JsonHeaders,
        );
      }
      if (req.url.path.contains('/youtubei/v1/music/get_search_suggestions')) {
        return http.Response(
          jsonEncode(_mockSearchSuggestionsPayload()),
          200,
          headers: _utf8JsonHeaders,
        );
      }
      if (req.url.path.contains('/youtubei/v1/feedback')) {
        final tokens = (body['feedbackTokens'] as List?) ?? const [];
        for (final t in tokens) {
          feedbackTokensPosted.add(t.toString());
        }
        return http.Response(
          jsonEncode({'status': 'STATUS_SUCCEEDED'}),
          200,
          headers: _utf8JsonHeaders,
        );
      }
      return http.Response('{}', 200, headers: _utf8JsonHeaders);
    });

    final credStore = InMemoryCredentialStore();
    final client = InnerTubeClient(
      config: AppConfig(),
      auth: SapisidHashAuth(store: credStore),
      credentialStore: credStore,
      httpClient: mockHttp,
    );
    final adapter = SearchAdapter(client);

    // 1. Complete "All" search parsing
    final results = await adapter.search(
      'Petite Meller',
      filter: SearchFilter.all,
    );
    expect(results.topResult, isA<FeedArtist>());
    expect(results.shelves.map((s) => s.title).toList(), [
      'Songs',
      'Videos',
      'Albums',
      'Artists',
      'Playlists',
    ]);
    final songsShelf = results.shelves.first;
    expect(songsShelf.showAllParams, 'EgWKAQIIAWoMEAMQBBAJEAoQBRAV');
    expect(songsShelf.showAllFilter, SearchFilter.songs);
    final firstSong = (songsShelf.items.first as FeedTrack).track;
    expect(firstSong.title, 'Baby Love');
    expect(firstSong.subtitle, contains('Petite Meller'));
    expect(firstSong.artists.first.id, 'UCpetite_meller_01');

    // 2. Suggestions + history delete via /feedback
    final store = InMemorySettingsStore();
    final state = SearchState(searchAdapter: adapter, settingsStore: store);
    await state.loadSuggestions('petite');
    expect(state.suggestions, hasLength(3));
    expect(state.suggestions[0].isHistory, isTrue);
    expect(state.suggestions[0].feedbackToken, 'FB_TOKEN_DELETE_HIST_1');
    expect(state.suggestions[1].isHistory, isFalse);
    expect(state.suggestions[1].runs.last.bold, isTrue);
    expect(state.suggestions[2].isEntity, isTrue);
    expect(state.suggestions[2].entity, isA<FeedArtist>());

    final deleted = await state.removeSearchHistoryItem(state.suggestions[0]);
    expect(deleted, isTrue);
    expect(feedbackTokensPosted, ['FB_TOKEN_DELETE_HIST_1']);
    expect(state.suggestions.where((s) => s.isHistory), isEmpty);
  });

  test('AnalyticsState hydrates and caches real artist photos & browseIds without SQLite schema bump', () async {
    final db = await AppDatabase.openInMemory();
    addTearDown(db.close);
    final trackDao = TrackDao(db);
    final sessionDao = ListeningSessionDao(db);
    final analyticsDao = AnalyticsDao(db);

    const track = Track(
      videoId: 'pm_song_001',
      title: 'Baby Love',
      artists: [ArtistRef(id: 'UCpetite_meller_01', name: 'Petite Meller')],
      duration: Duration(seconds: 212),
    );
    await trackDao.upsertTrack(track);
    final nowMs = DateTime.now().millisecondsSinceEpoch;
    await sessionDao.insertOpenEvent(
      ListeningSessionRecord(
        id: 'evt-1',
        videoId: 'pm_song_001',
        title: 'Baby Love',
        artistLabel: 'Petite Meller',
        startedAtMs: nowMs - 120000,
        endedAtMs: nowMs,
        activeMs: 120000,
        trackDurationMs: 212000,
        source: AnalyticsSource.search,
        offline: false,
        outcome: PlayEventOutcome.completed,
        deviceId: 'win-test',
        appVersion: '0.1.0',
        createdAtMs: nowMs - 120000,
        updatedAtMs: nowMs,
      ),
    );

    final store = InMemorySettingsStore();
    final analytics = AnalyticsState(
      settingsStore: store,
      resolveArtistProfile: (name) async => ArtistProfileCacheEntry(
        artistName: name,
        browseId: 'UCpetite_meller_01',
        avatarUrl: 'https://img.example/petite_avatar.jpg',
      ),
    );
    analytics.attachDatabase(
      database: db,
      analyticsDao: analyticsDao,
      trackDao: trackDao,
    );
    await analytics.refresh();
    // Give fire-and-forget profile hydration microtask a tick to persist.
    await Future<void>.delayed(const Duration(milliseconds: 25));

    final profile = analytics.artistProfileFor('Petite Meller');
    expect(profile, isNotNull);
    expect(profile!.browseId, 'UCpetite_meller_01');
    expect(profile.avatarUrl, 'https://img.example/petite_avatar.jpg');

    // Re-instantiate AnalyticsState from persisted SettingsStore and verify cache restore.
    final analytics2 = AnalyticsState(settingsStore: store);
    await analytics2.restoreArtistCache();
    expect(
      analytics2.artistProfileFor('Petite Meller')?.avatarUrl,
      'https://img.example/petite_avatar.jpg',
    );
    expect(AppDatabase.schemaVersion, 4);
  });

  testWidgets(
    'Phase 8.2 E2E: clean sidebar (no 0 songs), search suggestions dropdown, All Songs shelf, and ArtistDetailScreen navigation across 1440x900 & 390x844',
    (tester) async {
      final db = await tester.runAsync(AppDatabase.openInMemory);
      addTearDown(() => tester.runAsync(db!.close));
      await tester.runAsync(() async {
        await TrackDao(db!).upsertTrack(
          const Track(
            videoId: 'pm_song_001',
            title: 'Baby Love',
            artists: [
              ArtistRef(id: 'UCpetite_meller_01', name: 'Petite Meller'),
            ],
            duration: Duration(seconds: 212),
          ),
        );
        final nowMs = DateTime.now().millisecondsSinceEpoch;
        await ListeningSessionDao(db).insertOpenEvent(
          ListeningSessionRecord(
            id: 'evt-ui-1',
            videoId: 'pm_song_001',
            title: 'Baby Love',
            artistLabel: 'Petite Meller',
            startedAtMs: nowMs - 90000,
            endedAtMs: nowMs,
            activeMs: 90000,
            trackDurationMs: 212000,
            source: AnalyticsSource.search,
            offline: false,
            outcome: PlayEventOutcome.completed,
            deviceId: 'win-test',
            appVersion: '0.1.0',
            createdAtMs: nowMs - 90000,
            updatedAtMs: nowMs,
          ),
        );
      });

      final mockHttp = MockClient((req) async {
        final body = req.body.isEmpty
            ? const <String, dynamic>{}
            : jsonDecode(req.body) as Map<String, dynamic>;
        if (req.url.path.contains(
          '/youtubei/v1/music/get_search_suggestions',
        )) {
          return http.Response(
            jsonEncode(_mockSearchSuggestionsPayload()),
            200,
            headers: _utf8JsonHeaders,
          );
        }
        if (req.url.path.contains('/youtubei/v1/search')) {
          return http.Response(
            jsonEncode(_mockFullAllSearchPayload()),
            200,
            headers: _utf8JsonHeaders,
          );
        }
        if (req.url.path.contains('/youtubei/v1/browse')) {
          final bid = body['browseId']?.toString() ?? '';
          if (bid == 'UCpetite_meller_01') {
            return http.Response(
              jsonEncode(_mockArtistPagePayload()),
              200,
              headers: _utf8JsonHeaders,
            );
          }
          return http.Response('{}', 200, headers: _utf8JsonHeaders);
        }
        return http.Response('{}', 200, headers: _utf8JsonHeaders);
      });

      final appState = AppState(
        uiMode: UiMode.real,
        credentialStore: signedInCredentialStore(),
        settingsStore: InMemorySettingsStore(),
        audioEngine: FakeAudioEngine(),
        httpClient: mockHttp,
        database: db,
      );
      await tester.runAsync(() async {
        await appState.init();
        await appState.analytics.refresh();
      });
      addTearDown(() => tester.runAsync(appState.dispose));

      // 1. Desktop 1440x900
      tester.view.physicalSize = const Size(1440, 900);
      tester.view.devicePixelRatio = 1.0;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);

      await tester.pumpWidget(buildRootApp(appState));
      await tester.pumpAndSettle();

      // Sidebar must NOT display offline track count or "Offline Ready"
      expect(find.textContaining('0 songs'), findsNothing);
      expect(find.textContaining('Offline Ready'), findsNothing);
      expect(tester.takeException(), isNull);

      // 2. Focus search bar -> floating suggestions dropdown appears
      final searchField = find.byType(TextField).first;
      await tester.tap(searchField);
      await tester.pumpAndSettle();
      expect(
        find.byKey(const Key('search_suggestions_dropdown')),
        findsOneWidget,
      );

      // Submit search -> SearchScreen renders ALL All shelves including Songs
      await tester.enterText(searchField, 'Petite Meller');
      await tester.testTextInput.receiveAction(TextInputAction.done);
      await tester.pumpAndSettle();
      expect(find.text('Songs'), findsWidgets);
      expect(find.text('Baby Love'), findsWidgets);
      expect(find.text('Albums'), findsWidgets);
      expect(tester.takeException(), isNull);

      // 3. Open ArtistDetailScreen via LibraryState.openArtist (same path as ⋮ -> Go to artist & Analytics row)
      await appState.library.openArtist(
        browseId: 'UCpetite_meller_01',
        artistName: 'Petite Meller',
      );
      await tester.pumpAndSettle();
      expect(find.text('Top Songs'), findsOneWidget);
      expect(find.text('412K monthly listeners'), findsOneWidget);
      expect(find.text('Lil Empire'), findsOneWidget);
      expect(tester.takeException(), isNull);

      // 4. Switch to Analytics tab and tap Top Artist row -> opens ArtistDetailScreen
      await tester.tap(find.text('Statistics').first);
      await tester.pumpAndSettle();
      // Target the Top Artist row inside AnalyticsScreen (not the top search TextField).
      final artistRowFinder = find.text('Petite Meller').last;
      await tester.ensureVisible(artistRowFinder);
      await tester.tap(artistRowFinder);
      await tester.pumpAndSettle();
      expect(find.text('Top Songs'), findsOneWidget);
      expect(tester.takeException(), isNull);

      // 5. Mobile 390x844 zero-overflow check on ArtistDetailScreen & SearchScreen
      tester.view.physicalSize = const Size(390, 844);
      await tester.pumpAndSettle();
      expect(tester.takeException(), isNull);

      await appState.search.search('Petite Meller', filter: SearchFilter.all);
      await tester.pumpAndSettle();
      expect(tester.takeException(), isNull);
    },
  );
}
