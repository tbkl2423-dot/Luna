import 'dart:convert';

import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:material_ui/material_ui.dart';
import 'package:ytmusic_client/core/config/settings_store.dart';
import 'package:ytmusic_client/core/storage/app_database.dart';
import 'package:ytmusic_client/main.dart';
import 'package:ytmusic_client/state/app_state.dart';
import 'package:ytmusic_client/state/models/models.dart';

import '../helpers/fake_audio_engine.dart';
import '../helpers/signed_in_credential_store.dart';

const Map<String, String> _jsonHeaders = {
  'content-type': 'application/json; charset=utf-8',
};

Map<String, dynamic> _homeBrowsePayload() {
  return {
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
                                {'text': 'Song mixes'},
                              ],
                            },
                          },
                        },
                        'contents': [
                          {
                            'musicTwoRowItemRenderer': {
                              'title': {
                                'runs': [
                                  {'text': 'The End Of The World'},
                                ],
                              },
                              'subtitle': {
                                'runs': [
                                  {'text': 'SIENNA SPIRO'},
                                ],
                              },
                              'navigationEndpoint': {
                                'watchEndpoint': {'videoId': 'vid_world_01'},
                              },
                            },
                          },
                          {
                            'musicTwoRowItemRenderer': {
                              'title': {
                                'runs': [
                                  {'text': 'Unrelated Home Track'},
                                ],
                              },
                              'subtitle': {
                                'runs': [
                                  {'text': 'Other Artist'},
                                ],
                              },
                              'navigationEndpoint': {
                                'watchEndpoint': {'videoId': 'vid_other_02'},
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

Map<String, dynamic> _suggestionsPayload() {
  return {
    'contents': [
      {
        'searchSuggestionsSectionRenderer': {
          'contents': [
            {
              'searchSuggestionRenderer': {
                'suggestion': {
                  'runs': [
                    {'text': 'The End Of The World', 'bold': true},
                  ],
                },
                'navigationEndpoint': {
                  'searchEndpoint': {'query': 'The End Of The World'},
                },
              },
            },
          ],
        },
      },
    ],
  };
}

Map<String, dynamic> _searchPayload(String query) {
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
                            {'text': query},
                          ],
                        },
                        'subtitle': {
                          'runs': [
                            {'text': 'Single • SIENNA SPIRO'},
                          ],
                        },
                        'onTap': {
                          'watchEndpoint': {'videoId': 'vid_world_01'},
                        },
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
  testWidgets(
    'typing in global search does not filter HomeScreen and first submit opens SearchScreen directly',
    (WidgetTester tester) async {
      final db = await tester.runAsync(AppDatabase.openInMemory);
      final searchQueries = <String>[];
      final mockHttp = MockClient((req) async {
        final body = req.body.isEmpty
            ? const <String, dynamic>{}
            : jsonDecode(req.body) as Map<String, dynamic>;
        if (req.url.path.contains('/youtubei/v1/browse') &&
            body['browseId'] == 'FEmusic_home') {
          return http.Response(
            jsonEncode(_homeBrowsePayload()),
            200,
            headers: _jsonHeaders,
          );
        }
        if (req.url.path.contains(
          '/youtubei/v1/music/get_search_suggestions',
        )) {
          return http.Response(
            jsonEncode(_suggestionsPayload()),
            200,
            headers: _jsonHeaders,
          );
        }
        if (req.url.path.contains('/youtubei/v1/search')) {
          final q = body['query']?.toString() ?? '';
          searchQueries.add(q);
          return http.Response(
            jsonEncode(_searchPayload(q)),
            200,
            headers: _jsonHeaders,
          );
        }
        return http.Response('{}', 200, headers: _jsonHeaders);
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
        await appState.home.refresh();
      });

      tester.view.physicalSize = const Size(1440, 900);
      tester.view.devicePixelRatio = 1.0;

      try {
        await tester.pumpWidget(buildRootApp(appState));
        await tester.pump(const Duration(milliseconds: 600));

        // Both Home items are visible initially.
        expect(find.text('Song mixes'), findsOneWidget);
        expect(find.text('Unrelated Home Track'), findsWidgets);

        // Typing in the top search bar must NOT live-filter or shred HomeScreen.
        final searchField = find.byKey(const Key('global-search'));
        await tester.tap(searchField);
        await tester.pump(const Duration(milliseconds: 100));
        await tester.enterText(searchField, 'The End Of The World');
        await tester.pump(const Duration(milliseconds: 250));

        expect(find.text('Unrelated Home Track'), findsWidgets);

        // Submitting ONCE immediately switches from HomeScreen to SearchScreen.
        await tester.testTextInput.receiveAction(TextInputAction.search);
        await tester.pump(const Duration(milliseconds: 300));

        expect(searchQueries, ['The End Of The World']);
        expect(find.text('Top result'), findsOneWidget);
        expect(find.text('Song mixes'), findsNothing);

        // Return to Home, highlight a suggestion, and press NumpadEnter.
        await tester.tap(find.text('Home').first);
        await tester.pump(const Duration(milliseconds: 250));
        expect(find.text('Song mixes'), findsOneWidget);

        await tester.tap(searchField);
        await tester.pump(const Duration(milliseconds: 250));
        await tester.sendKeyEvent(LogicalKeyboardKey.arrowDown);
        await tester.pump(const Duration(milliseconds: 50));
        await tester.sendKeyEvent(LogicalKeyboardKey.numpadEnter);
        await tester.pump(const Duration(milliseconds: 300));

        expect(find.text('Top result'), findsOneWidget);
        expect(tester.takeException(), isNull);
      } finally {
        tester.view.resetPhysicalSize();
        tester.view.resetDevicePixelRatio();
        await tester.pumpWidget(const SizedBox.shrink());
        await tester.runAsync(() async {
          await appState.dispose();
          await db?.close();
          mockHttp.close();
        });
      }
    },
  );
}
