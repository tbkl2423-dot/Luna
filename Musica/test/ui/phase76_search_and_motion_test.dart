import 'dart:convert';

import 'package:flutter/gestures.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:material_ui/material_ui.dart';
import 'package:ytmusic_client/core/config/app_config.dart';
import 'package:ytmusic_client/core/innertube/auth.dart';
import 'package:ytmusic_client/core/innertube/innertube_client.dart';
import 'package:ytmusic_client/core/innertube/radio_adapter.dart';
import 'package:ytmusic_client/core/innertube/search_adapter.dart';
import 'package:ytmusic_client/main.dart';
import 'package:ytmusic_client/state/app_state.dart';
import 'package:ytmusic_client/state/models/models.dart';
import 'package:ytmusic_client/state/queue_state.dart';
import 'package:ytmusic_client/state/search_state.dart';
import 'package:ytmusic_client/ui/i18n/app_strings.dart';
import 'package:ytmusic_client/ui/screens/home_screen.dart';
import 'package:ytmusic_client/ui/screens/search_screen.dart';
import 'package:ytmusic_client/ui/widgets/motion/sliding_tabs.dart';
import 'package:ytmusic_client/ui/widgets/motion/remove_gesture.dart';
import 'package:ytmusic_client/ui/widgets/motion/notice_stack.dart';

import '../helpers/fake_audio_engine.dart';
import '../helpers/signed_in_credential_store.dart';

Map<String, dynamic> _mockSearchPayload() {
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
                              'text': 'Top Hit Song',
                              'navigationEndpoint': {
                                'watchEndpoint': {
                                  'videoId': 'top_vid_001',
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
                        'subtitle': {
                          'runs': [
                            {'text': 'Song'},
                            {'text': ' • '},
                            {'text': 'Starline'},
                            {'text': ' • '},
                            {'text': '3:45'},
                          ],
                        },
                        'thumbnail': {
                          'musicThumbnailRenderer': {
                            'thumbnail': {
                              'thumbnails': [
                                {
                                  'url': 'https://img.example/top_sq.jpg',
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
                        'contents': [
                          {
                            'musicResponsiveListItemRenderer': {
                              'playlistItemData': {'videoId': 'song_sq_001'},
                              'thumbnail': {
                                'musicThumbnailRenderer': {
                                  'thumbnail': {
                                    'thumbnails': [
                                      {
                                        'url': 'https://img.example/sq.jpg',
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
                                          'text': 'Audio Track',
                                          'navigationEndpoint': {
                                            'watchEndpoint': {
                                              'videoId': 'song_sq_001',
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
                                        {'text': 'Starline'},
                                        {'text': ' • '},
                                        {'text': '3:12'},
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
                        'contents': [
                          {
                            'musicResponsiveListItemRenderer': {
                              'playlistItemData': {'videoId': 'vid_wide_01'},
                              'thumbnail': {
                                'musicThumbnailRenderer': {
                                  'thumbnail': {
                                    'thumbnails': [
                                      {
                                        'url': 'https://img.example/wide.jpg',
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
                                          'text': 'Official Live Video',
                                          'navigationEndpoint': {
                                            'watchEndpoint': {
                                              'videoId': 'vid_wide_01',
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
                                        {'text': 'Starline'},
                                        {'text': ' • '},
                                        {'text': '4:20'},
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
                                  'browseId': 'MPREb_album01',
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
                                        {'text': 'Follow the Signal'},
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
                                  'browseId': 'UC_artist01',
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
                                        {'text': 'Starline'},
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

void main() {
  group('SearchAdapter & SearchState', () {
    test('parses Top Result, Songs (square), Videos (isVideo=true), Albums, and Artists', () {
      final results = SearchAdapter.parseSearchResponse(
        _mockSearchPayload(),
        query: 'Starline',
      );

      expect(results.topResult, isA<FeedTrack>());
      expect((results.topResult! as FeedTrack).track.videoId, 'top_vid_001');
      expect(results.topResult!.isVideo, isFalse);

      expect(results.shelves, hasLength(4));
      expect(results.shelves[0].title, 'Songs');
      expect(results.shelves[0].isVideoShelf, isFalse);
      expect(results.shelves[0].items.first.isVideo, isFalse);

      expect(results.shelves[1].title, 'Videos');
      expect(results.shelves[1].isVideoShelf, isTrue);
      expect(results.shelves[1].items.first.isVideo, isTrue);

      expect(results.shelves[2].items.first, isA<FeedAlbum>());
      expect(results.shelves[3].items.first, isA<FeedArtist>());
    });

    test('SearchState runs search, sends filter params, tracks recentQueries, and clears cleanly', () async {
      final seenParams = <String?>[];
      final mockHttp = MockClient((req) async {
        if (req.url.path.endsWith('/search')) {
          final body = jsonDecode(req.body) as Map<String, dynamic>;
          seenParams.add(body['params'] as String?);
          return http.Response(
            jsonEncode(_mockSearchPayload()),
            200,
            headers: const {'content-type': 'application/json; charset=utf-8'},
          );
        }
        return http.Response('{}', 200);
      });

      final store = InMemoryCredentialStore();
      final auth = SapisidHashAuth(store: store);
      final client = InnerTubeClient(
        httpClient: mockHttp,
        config: AppConfig(maxRetries: 0),
        auth: auth,
        credentialStore: store,
      );
      final search = SearchState(searchAdapter: SearchAdapter(client));
      addTearDown(search.dispose);

      await search.search('Starline');
      expect(search.query, 'Starline');
      expect(search.hasResults, isTrue);
      expect(search.recentQueries, ['Starline']);
      expect(seenParams.last, isNull);

      await search.setFilter(SearchFilter.videos);
      expect(search.activeFilter, SearchFilter.videos);
      expect(
        seenParams.last,
        SearchAdapter.paramsForFilter(SearchFilter.videos),
      );

      search.clear();
      expect(search.query, isEmpty);
      expect(search.hasResults, isFalse);
    });
  });

  group('QueueState.reorder & insertAt', () {
    test('maintains exact currentIndex when reordering before, after, and across playing track, plus undo insertAt', () async {
      final store = InMemoryCredentialStore();
      final auth = SapisidHashAuth(store: store);
      final client = InnerTubeClient(
        httpClient: MockClient((_) async => http.Response('{}', 200)),
        config: AppConfig(maxRetries: 0),
        auth: auth,
        credentialStore: store,
      );
      final queue = QueueState(radioAdapter: RadioAdapter(client));
      addTearDown(queue.dispose);

      await queue.loadTracks(const [
        Track(videoId: 'v0', title: 'Track 0'),
        Track(videoId: 'v1', title: 'Track 1'),
        Track(videoId: 'v2', title: 'Track 2'),
        Track(videoId: 'v3', title: 'Track 3'),
      ], autoPlay: false);
      await queue.jumpTo(1); // Playing v1
      expect(queue.snapshot.currentIndex, 1);
      expect(queue.snapshot.currentItem?.track.videoId, 'v1');

      // Move v0 (before current) to index 3 (after current) -> currentIndex shifts 1 -> 0
      await queue.reorder(0, 3);
      expect(queue.snapshot.items.map((i) => i.track.videoId).toList(), [
        'v1',
        'v2',
        'v3',
        'v0',
      ]);
      expect(queue.snapshot.currentIndex, 0);
      expect(queue.snapshot.currentItem?.track.videoId, 'v1');

      // Move v3 (index 2, after current) to index 0 -> currentIndex shifts 0 -> 1
      await queue.reorder(2, 0);
      expect(queue.snapshot.items.map((i) => i.track.videoId).toList(), [
        'v3',
        'v1',
        'v2',
        'v0',
      ]);
      expect(queue.snapshot.currentIndex, 1);
      expect(queue.snapshot.currentItem?.track.videoId, 'v1');

      // Move currently playing track (v1 at 1) to index 3 -> currentIndex becomes 3
      await queue.reorder(1, 3);
      expect(queue.snapshot.items.map((i) => i.track.videoId).toList(), [
        'v3',
        'v2',
        'v0',
        'v1',
      ]);
      expect(queue.snapshot.currentIndex, 3);
      expect(queue.snapshot.currentItem?.track.videoId, 'v1');

      // Remove index 0 (v3) then undo with insertAt -> restores exact order & currentIndex
      final removed = queue.snapshot.items[0];
      await queue.removeAt(0);
      expect(queue.snapshot.currentIndex, 2);
      await queue.insertAt(0, removed);
      expect(queue.snapshot.items.map((i) => i.track.videoId).toList(), [
        'v3',
        'v2',
        'v0',
        'v1',
      ]);
      expect(queue.snapshot.currentIndex, 3);
    });
  });

  group('Phase 7.6 Native Motion Widgets', () {
    testWidgets('SlidingTabs switches on tap and horizontal drag', (
      WidgetTester tester,
    ) async {
      var selected = 'a';
      await tester.pumpWidget(
        MaterialApp(
          home: Scaffold(
            body: Center(
              child: StatefulBuilder(
                builder: (context, setState) => SlidingTabs<String>(
                  key: const Key('test_rubber'),
                  selected: selected,
                  onSelected: (v) => setState(() => selected = v),
                  options: const [
                    SlidingTabsOption(value: 'a', label: 'Alpha'),
                    SlidingTabsOption(value: 'b', label: 'Beta'),
                    SlidingTabsOption(value: 'c', label: 'Gamma'),
                  ],
                ),
              ),
            ),
          ),
        ),
      );

      await tester.tap(find.text('Gamma'));
      await tester.pumpAndSettle();
      expect(selected, 'c');

      // Drag left across slots back towards Alpha
      final rect = tester.getRect(find.byKey(const Key('test_rubber')));
      await tester.dragFrom(
        Offset(rect.right - 16, rect.center.dy),
        Offset(-(rect.width - 24), 0),
      );
      await tester.pumpAndSettle();
      expect(selected, 'a');
    });

    testWidgets(
      'Notice shows, pauses fuse on hover, invokes Undo action, and supports swipe-to-dismiss',
      (WidgetTester tester) async {
        final ctrl = AppToastController();
        addTearDown(ctrl.dispose);
        var undoCalled = false;

        await tester.pumpWidget(
          MaterialApp(
            home: AppToastHost(
              controller: ctrl,
              child: const Scaffold(body: SizedBox.expand()),
            ),
          ),
        );

        ctrl.show(
          message: 'Removed from queue',
          duration: const Duration(milliseconds: 2500),
          actionLabel: 'Undo',
          onAction: () => undoCalled = true,
        );
        await tester.pump();
        await tester.pump(const Duration(milliseconds: 450));
        expect(find.text('Removed from queue'), findsOneWidget);
        expect(find.text('Undo'), findsOneWidget);

        // Hover over toast -> fuse pauses so advancing 3 seconds keeps toast visible
        final toastCenter = tester.getCenter(find.text('Removed from queue'));
        final mouse = await tester.createGesture(kind: PointerDeviceKind.mouse);
        await mouse.addPointer(location: toastCenter);
        await tester.pump(const Duration(seconds: 3));
        expect(find.text('Removed from queue'), findsOneWidget);

        // Tap Undo action
        await tester.tap(find.text('Undo'));
        await tester.pumpAndSettle();
        expect(undoCalled, isTrue);
        expect(find.text('Removed from queue'), findsNothing);
        await mouse.removePointer();

        // Show second toast and swipe rightward > 40px to dismiss
        ctrl.show(
          message: 'Swipe me away',
          duration: const Duration(seconds: 4),
        );
        await tester.pump();
        await tester.pump(const Duration(milliseconds: 450));
        expect(find.text('Swipe me away'), findsOneWidget);

        await tester.drag(find.text('Swipe me away'), const Offset(80, 0));
        await tester.pumpAndSettle();
        expect(find.text('Swipe me away'), findsNothing);
      },
    );

    testWidgets(
      'RemoveGesture with automatic removal disabled always waits for a tap',
      (WidgetTester tester) async {
        var deleted = false;
        await tester.pumpWidget(
          MaterialApp(
            home: Scaffold(
              body: SizedBox(
                width: 320,
                child: RemoveGesture(
                  autoCommitOnFullSwipe: false,
                  onDelete: () => deleted = true,
                  child: Container(
                    height: 56,
                    color: const Color(0xFF18181C),
                    alignment: Alignment.centerLeft,
                    padding: const EdgeInsets.symmetric(horizontal: 16),
                    child: const Text('Swipeable Queue Track'),
                  ),
                ),
              ),
            ),
          ),
        );

        await tester.drag(
          find.text('Swipeable Queue Track'),
          const Offset(-260, 0),
        );
        await tester.pumpAndSettle();
        expect(deleted, isFalse);
        expect(find.text('Remove'), findsOneWidget);

        await tester.tap(find.text('Remove'));
        await tester.pumpAndSettle();
        expect(deleted, isTrue);
      },
    );
  });

  group('Phase 7.6 SearchScreen & Widescreen Video Cards', () {
    testWidgets(
      'AppShell search Enter navigates to SearchScreen with SlidingTabs & widescreen 16:9 video cards with zero overflow on 1440x900 and 390x844',
      (WidgetTester tester) async {
        final mockHttp = MockClient((req) async {
          if (req.url.path.endsWith('/search')) {
            return http.Response(
              jsonEncode(_mockSearchPayload()),
              200,
              headers: const {
                'content-type': 'application/json; charset=utf-8',
              },
            );
          }
          if (req.url.path.endsWith('/browse')) {
            return http.Response(
              jsonEncode({
                'contents': {
                  'singleColumnBrowseResultsRenderer': {
                    'tabs': [
                      {
                        'tabRenderer': {
                          'content': {
                            'sectionListRenderer': {
                              'contents': [
                                {
                                  'musicCarouselShelfRenderer': {
                                    'header': {
                                      'musicCarouselShelfBasicHeaderRenderer': {
                                        'title': {
                                          'runs': [
                                            {
                                              'text':
                                                  'Recommended music videos',
                                            },
                                          ],
                                        },
                                      },
                                    },
                                    'contents': [
                                      {
                                        'musicTwoRowItemRenderer': {
                                          'title': {
                                            'runs': [
                                              {'text': 'Widescreen Clip'},
                                            ],
                                          },
                                          'subtitle': {
                                            'runs': [
                                              {'text': 'Starline'},
                                            ],
                                          },
                                          'thumbnailRenderer': {
                                            'musicThumbnailRenderer': {
                                              'thumbnail': {
                                                'thumbnails': [
                                                  {
                                                    'url': 'https://img.example/v.jpg',
                                                    'width': 320,
                                                    'height': 180,
                                                  },
                                                ],
                                              },
                                            },
                                          },
                                          'navigationEndpoint': {
                                            'watchEndpoint': {
                                              'videoId': 'home_vid_01',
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
              }),
              200,
            );
          }
          return http.Response('{}', 200);
        });

        final appState = AppState(
          uiMode: UiMode.real,
          credentialStore: signedInCredentialStore(),
          httpClient: mockHttp,
          audioEngine: FakeAudioEngine(),
        );
        await tester.runAsync(() async {
          await appState.init();
          await appState.home.refresh();
        });
        addTearDown(() => tester.runAsync(appState.dispose));

        // 1. Desktop 1440x900: HomeScreen renders widescreen 16:9 card (> 300px wide)
        tester.view.physicalSize = const Size(1440, 900);
        tester.view.devicePixelRatio = 1.0;
        addTearDown(tester.view.resetPhysicalSize);
        addTearDown(tester.view.resetDevicePixelRatio);

        await tester.pumpWidget(buildRootApp(appState));
        await tester.pumpAndSettle();

        expect(find.byType(HomeScreen), findsOneWidget);
        final homeVideoCard = find.byKey(const Key('widescreen_video_card'));
        expect(homeVideoCard, findsOneWidget);
        expect(tester.getSize(homeVideoCard).width, greaterThan(300));

        // 2. Enter search query in top bar -> navigates to SearchScreen
        final searchField = find.byType(TextField).first;
        await tester.enterText(searchField, 'Starline');
        await tester.testTextInput.receiveAction(TextInputAction.done);
        await tester.pumpAndSettle();

        expect(find.byType(SearchScreen), findsOneWidget);
        expect(
          find.byKey(const Key('search_filter_sliding_tabs')),
          findsOneWidget,
        );
        expect(find.byKey(const Key('search_top_result_card')), findsOneWidget);
        expect(find.text('Top Hit Song'), findsOneWidget);
        expect(find.text('Official Live Video'), findsOneWidget);

        // 3. Mobile 390x844: SearchScreen renders cleanly with zero overflow
        tester.view.physicalSize = const Size(390, 844);
        await tester.pumpWidget(
          MaterialApp(
            home: Scaffold(
              body: SearchScreen(
                appState: appState,
                strings: AppStrings.en,
                onSelectRecentQuery: (_) {},
              ),
            ),
          ),
        );
        await tester.pumpAndSettle();
        expect(find.byType(SearchScreen), findsOneWidget);
        expect(find.text('Top Hit Song'), findsOneWidget);
      },
    );
  });
}
