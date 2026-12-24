import 'dart:async';
import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:ytmusic_client/core/config/app_config.dart';
import 'package:ytmusic_client/core/innertube/auth.dart';
import 'package:ytmusic_client/core/innertube/browse_adapter.dart';
import 'package:ytmusic_client/core/innertube/innertube_client.dart';
import 'package:ytmusic_client/core/innertube/radio_adapter.dart';
import 'package:ytmusic_client/core/storage/app_database.dart';
import 'package:ytmusic_client/core/storage/sqlite_settings_store.dart';
import 'package:ytmusic_client/state/commands.dart';
import 'package:ytmusic_client/state/library_state.dart';
import 'package:ytmusic_client/state/models/models.dart';
import 'package:ytmusic_client/state/queue_state.dart';
import 'package:ytmusic_client/state/settings_state.dart';

Map<String, dynamic> _responsiveTrackItem(String videoId, String title) {
  return {
    'musicResponsiveListItemRenderer': {
      'playlistItemData': {'videoId': videoId},
      'flexColumns': [
        {
          'musicResponsiveListItemFlexColumnRenderer': {
            'text': {
              'runs': [
                {
                  'text': title,
                  'navigationEndpoint': {
                    'watchEndpoint': {'videoId': videoId},
                  },
                },
              ],
            },
          },
        },
      ],
    },
  };
}

void main() {
  test('Group C | YouTube Music waits for acknowledgement and rejects ambiguous playlist writes', () async {
    final likeResponse = Completer<http.Response>();
    final requests = <Map<String, dynamic>>[];
    var response = <String, dynamic>{};
    var libraryPage = <String, dynamic>{};
    final mockHttp = MockClient((request) async {
      requests.add(jsonDecode(request.body) as Map<String, dynamic>);
      if (request.url.path.endsWith('/browse')) {
        return http.Response(jsonEncode(libraryPage), 200);
      }
      if (request.url.path.endsWith('like/like')) return likeResponse.future;
      return http.Response(jsonEncode(response), 200);
    });
    addTearDown(mockHttp.close);
    final credStore = InMemoryCredentialStore();
    final auth = SapisidHashAuth(store: credStore);
    await auth.importCookieHeader('SAPISID=test_cookie; SID=test_sid');

    final client = InnerTubeClient(
      httpClient: mockHttp,
      config: AppConfig(maxRetries: 0, bootstrapVisitorData: false),
      auth: auth,
      credentialStore: credStore,
    );
    final library = LibraryState(browseAdapter: BrowseAdapter(client));
    addTearDown(library.dispose);
    const track = Track(
      videoId: 'scoped',
      title: 'Song',
      setVideoId: 'instance',
    );
    const playlist = LibraryPlaylist(browseId: 'VLROAD', title: 'Road');
    final pending = library.toggleLike(track);
    await Future<void>.delayed(Duration.zero);
    expect(library.isLiked(track.videoId), isFalse);
    likeResponse.complete(http.Response('{}', 200));
    expect((await pending).ok, isTrue);
    expect(library.isLiked(track.videoId), isTrue);
    response = {'status': 'STATUS_FAILED'};
    expect((await library.toggleLike(track)).ok, isFalse);
    expect(library.isLiked(track.videoId), isTrue);
    expect(await library.updatePlaylist(playlist, 'New', 'Details'), isFalse);
    response = {'playlistEditResults': []};
    expect(
      (await library.addTrackToPlaylist(
        playlist: playlist,
        videoId: track.videoId,
      )).ok,
      isFalse,
    );
    response = {'status': 'STATUS_SUCCEEDED'};
    expect(await library.updatePlaylist(playlist, 'New', 'Details'), isTrue);
    expect(requests.last['playlistId'], 'ROAD');
    expect(requests.last['actions'], [
      {'action': 'ACTION_SET_PLAYLIST_NAME', 'playlistName': 'New'},
      {
        'action': 'ACTION_SET_PLAYLIST_DESCRIPTION',
        'playlistDescription': 'Details',
      },
    ]);
    expect(await library.removePlaylistTrack(playlist, track), isTrue);
    expect(requests.last['actions'].single['setVideoId'], 'instance');
    response = {'playlistId': 'PLnew'};
    expect(
      (await library.createPlaylist(
        title: 'Trip',
        privacyStatus: 'UNLISTED',
      )).ok,
      isTrue,
    );
    expect(requests.last['privacyStatus'], 'UNLISTED');
    final created = library.playlists.single;
    expect(created.browseId, 'VLPLnew');
    await library.togglePinSidebarPlaylist(created);
    response = {'status': 'STATUS_SUCCEEDED'};
    expect(
      await library.updatePlaylist(
        created,
        'Drive',
        'Evening',
        privacyStatus: 'PUBLIC',
      ),
      isTrue,
    );
    expect(requests.last['actions'], [
      {'action': 'ACTION_SET_PLAYLIST_NAME', 'playlistName': 'Drive'},
      {
        'action': 'ACTION_SET_PLAYLIST_DESCRIPTION',
        'playlistDescription': 'Evening',
      },
      {'action': 'ACTION_SET_PLAYLIST_PRIVACY', 'playlistPrivacy': 'PUBLIC'},
    ]);
    expect(library.orderedSidebarPlaylists.single.title, 'Drive');
    expect(library.playlistDescription('PLnew'), 'Evening');
    expect(library.playlistPrivacy('PLnew'), 'PUBLIC');

    final parsedEditable = BrowseAdapter.parsePlaylistBrowseResponse({
      'header': {
        'musicEditablePlaylistDetailHeaderRenderer': {
          'editHeader': {
            'musicPlaylistEditHeaderRenderer': {'privacy': 'UNLISTED'},
          },
          'header': {
            'musicResponsiveHeaderRenderer': {
              'title': {
                'runs': [
                  {'text': 'Drive'},
                ],
              },
            },
          },
        },
      },
    });
    expect(parsedEditable.isEditablePlaylist, isTrue);
    expect(parsedEditable.playlistPrivacy, 'UNLISTED');
    response = {};
    expect(await library.deletePlaylist(created), isFalse);
    expect(library.playlists.single.title, 'Drive');
    response = {'responseContext': {}};
    final adapter = BrowseAdapter(client);
    libraryPage = {
      'contents': {
        'gridRenderer': {
          'items': [
            {'browseId': 'VLPLnew'},
          ],
        },
      },
    };
    expect(await adapter.deletePlaylist('PLnew'), isFalse);
    libraryPage = {
      'contents': {
        'gridRenderer': {
          'items': [
            {'continuationItemRenderer': {}},
          ],
        },
      },
    };
    expect(await adapter.deletePlaylist('PLnew'), isFalse);
    libraryPage = {
      'contents': {
        'gridRenderer': {'items': []},
      },
    };
    expect(await adapter.deletePlaylist('PLnew'), isTrue);
    response = {'status': 'STATUS_SUCCEEDED'};
    expect(await library.deletePlaylist(created), isTrue);
    expect(requests.last['playlistId'], 'PLnew');
    expect(library.orderedSidebarPlaylists, isEmpty);
    expect(
      await library.deletePlaylist(
        const LibraryPlaylist(browseId: 'VLLM', title: 'Liked'),
      ),
      isFalse,
    );

    // Real WEB_REMIX delete responses: command redirect, guide removal, and
    // reloadContinuationData in FEmusic_liked_playlists must all succeed cleanly.
    response = {
      'responseContext': {},
      'command': {
        'browseEndpoint': {'browseId': 'FEmusic_liked_playlists'},
      },
    };
    expect(await adapter.deletePlaylist('VLPLredirect'), isTrue);
    expect(requests.last['playlistId'], 'PLredirect');

    response = {
      'responseContext': {},
      'actions': [
        {
          'removeFromGuideSectionAction': {'guideEntryId': 'VLPLguide'},
        },
      ],
    };
    expect(await adapter.deletePlaylist('PLguide'), isTrue);

    response = {'responseContext': {}};
    libraryPage = {
      'contents': {
        'sectionListRenderer': {
          'continuations': [
            {
              'reloadContinuationData': {'continuation': 'reload_token'},
            },
          ],
          'contents': [
            {
              'gridRenderer': {'items': []},
            },
          ],
        },
      },
    };
    expect(await adapter.deletePlaylist('PLreload'), isTrue);

    // Menu editability detection handles confirmDialogEndpoint nested under
    // menuServiceItemRenderer.serviceEndpoint as well as responsive headers.
    final parsedLibrary = BrowseAdapter.parseLibraryPlaylistsResponse({
      'contents': {
        'singleColumnBrowseResultsRenderer': {
          'tabs': [
            {
              'tabRenderer': {
                'content': {
                  'sectionListRenderer': {
                    'contents': [
                      {
                        'gridRenderer': {
                          'items': [
                            {
                              'musicTwoRowItemRenderer': {
                                'title': {
                                  'runs': [
                                    {'text': 'My Owned Mix'},
                                  ],
                                },
                                'navigationEndpoint': {
                                  'browseEndpoint': {
                                    'browseId': 'VLPLowned123',
                                  },
                                },
                                'menu': {
                                  'menuRenderer': {
                                    'items': [
                                      {
                                        'menuServiceItemRenderer': {
                                          'icon': {
                                            'iconType': 'DELETE_OUTLINE',
                                          },
                                          'serviceEndpoint': {
                                            'confirmDialogEndpoint': {
                                              'content': {
                                                'confirmDialogRenderer': {
                                                  'confirmButton': {
                                                    'buttonRenderer': {
                                                      'serviceEndpoint': {
                                                        'deletePlaylistServiceEndpoint':
                                                            {
                                                              'playlistId':
                                                                  'PLowned123',
                                                            },
                                                      },
                                                    },
                                                  },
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
    });
    expect(parsedLibrary, hasLength(1));
    expect(parsedLibrary.single.isEditable, isTrue);
    expect(parsedLibrary.single.canManage, isTrue);

    final parsedResponsiveOwned = BrowseAdapter.parsePlaylistBrowseResponse({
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
                              {'text': 'My Owned Mix'},
                            ],
                          },
                          'buttons': [
                            {
                              'buttonRenderer': {
                                'icon': {'iconType': 'EDIT'},
                                'navigationEndpoint': {
                                  'playlistEditorEndpoint': {
                                    'playlistId': 'PLowned123',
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
    });
    expect(parsedResponsiveOwned.isEditablePlaylist, isTrue);
  });

  group('LibraryState bidirectional VLLM likes sync', () {
    test('hydrates multi-page VLLM liked videoIds, applies confirmed ratings and preserves them on failure', () async {
      final calledEndpoints = <String>[];
      var failRatingCalls = false;

      final mockHttp = MockClient((req) async {
        final path = req.url.path;
        final body = jsonDecode(req.body) as Map<String, dynamic>;

        if (path.endsWith('/browse') && body['browseId'] == 'VLLM') {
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
                                'musicPlaylistShelfRenderer': {
                                  'contents': [
                                    _responsiveTrackItem(
                                      'liked_00001',
                                      'Liked Track 1',
                                    ),
                                    _responsiveTrackItem(
                                      'liked_00002',
                                      'Liked Track 2',
                                    ),
                                  ],
                                  'continuations': [
                                    {
                                      'nextContinuationData': {
                                        'continuation': 'vllm_page_2_token',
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

        if (path.endsWith('/browse') &&
            body['continuation'] == 'vllm_page_2_token') {
          return http.Response(
            jsonEncode({
              'continuationContents': {
                'musicPlaylistShelfContinuation': {
                  'contents': [
                    _responsiveTrackItem('liked_00003', 'Liked Track 3'),
                  ],
                },
              },
            }),
            200,
          );
        }

        if (path.contains('/like/')) {
          calledEndpoints.add(path.substring(path.indexOf('like/')));
          if (failRatingCalls) {
            return http.Response('Internal Server Error', 500);
          }
          return http.Response('{}', 200);
        }

        return http.Response('{}', 200);
      });

      final credStore = InMemoryCredentialStore();
      final auth = SapisidHashAuth(store: credStore);
      await auth.importCookieHeader('SAPISID=test_cookie; SID=test_sid');

      final client = InnerTubeClient(
        httpClient: mockHttp,
        config: AppConfig(maxRetries: 0),
        auth: auth,
        credentialStore: credStore,
      );
      final library = LibraryState(browseAdapter: BrowseAdapter(client));
      addTearDown(library.dispose);

      // 1. Hydrate VLLM across 2 pages
      final res = await library.hydrateLikedTracks(maxPages: 5);
      expect(res.ok, isTrue);
      expect(library.likedVideoIds, {
        'liked_00001',
        'liked_00002',
        'liked_00003',
      });
      expect(library.isLiked('liked_00001'), isTrue);
      expect(library.isLiked('liked_00003'), isTrue);
      expect(library.isLiked('fresh_00009'), isFalse);

      // Open VLLM playlist so we verify live local cache updates
      await library.openPlaylist(
        const LibraryPlaylist(
          browseId: 'VLLM',
          title: 'Liked Music',
          isPinned: true,
        ),
      );

      // 2. Optimistic like on a fresh track -> adds to likedVideoIds & VLLM list
      const freshTrack = Track(videoId: 'fresh_00009', title: 'Fresh Song');
      final likeRes = await library.toggleLike(freshTrack);
      expect(likeRes.ok, isTrue);
      expect(library.isLiked('fresh_00009'), isTrue);
      expect(calledEndpoints.last, 'like/like');
      expect(
        library.activePlaylistTracks.any((t) => t.videoId == 'fresh_00009'),
        isTrue,
      );

      // 3. Toggle like again -> calls like/removelike and removes from VLLM list
      final unlikeRes = await library.toggleLike(freshTrack);
      expect(unlikeRes.ok, isTrue);
      expect(library.isLiked('fresh_00009'), isFalse);
      expect(calledEndpoints.last, 'like/removelike');
      expect(
        library.activePlaylistTracks.any((t) => t.videoId == 'fresh_00009'),
        isFalse,
      );

      // 4. Dislike an existing liked track -> removes from likedVideoIds, adds to dislikedVideoIds
      const liked1 = Track(videoId: 'liked_00001', title: 'Liked Track 1');
      final dislikeRes = await library.toggleDislike(liked1);
      expect(dislikeRes.ok, isTrue);
      expect(library.isLiked('liked_00001'), isFalse);
      expect(library.isDisliked('liked_00001'), isTrue);
      expect(calledEndpoints.last, 'like/dislike');

      // 5. Remote failure rolls back optimistic state cleanly
      failRatingCalls = true;
      final failedLike = await library.toggleLike(freshTrack);
      expect(failedLike.ok, isFalse);
      expect(library.isLiked('fresh_00009'), isFalse);
      expect(library.lastRatingError, isNotNull);

      // 6. Sign-out clears liked & disliked sets
      library.clearUserLibrary();
      expect(library.likedVideoIds, isEmpty);
      expect(library.dislikedVideoIds, isEmpty);
    });
  });

  group('SettingsState reportYouTubeHistory persistence', () {
    test(
      'defaults to true and persists toggle value via SqliteSettingsStore',
      () async {
        final db = await AppDatabase.openInMemory();
        addTearDown(db.close);
        final store = SqliteSettingsStore(database: db);
        final auth = SapisidHashAuth(store: InMemoryCredentialStore());

        final settings = SettingsState(auth: auth, settingsStore: store);
        expect(settings.reportYouTubeHistory, isTrue);

        await settings.setReportYouTubeHistory(false);
        expect(settings.reportYouTubeHistory, isFalse);

        final reloaded = SettingsState(auth: auth, settingsStore: store);
        await reloaded.restoreAll();
        expect(reloaded.reportYouTubeHistory, isFalse);

        await reloaded.setReportYouTubeHistory(true);
        expect(reloaded.reportYouTubeHistory, isTrue);
      },
    );
  });

  group('Phase 7.4 algorithmic dislike & Resonance persistence', () {
    Map<String, dynamic> radioPanelItem(String videoId, String title) => {
      'playlistPanelVideoRenderer': {
        'videoId': videoId,
        'title': {
          'runs': [
            {'text': title},
          ],
        },
        'shortBylineText': {
          'runs': [
            {'text': 'Artist'},
          ],
        },
        'lengthText': {
          'runs': [
            {'text': '3:10'},
          ],
        },
      },
    };

    test('disliking currently playing track removes all occurrences, auto-skips, filters future radio/related, and un-disliking does not skip', () async {
      final playedIds = <String>[];
      final mockHttp = MockClient((req) async {
        final path = req.url.path;
        final body = jsonDecode(req.body) as Map<String, dynamic>;

        if (path.contains('/like/')) {
          return http.Response('{}', 200);
        }
        if (path.endsWith('/next') && body['continuation'] == 'radio_cont_2') {
          return http.Response(
            jsonEncode({
              'continuationContents': {
                'playlistPanelContinuation': {
                  'contents': [
                    radioPanelItem('track_bad01', 'Bad Track Again'),
                    radioPanelItem('track_ok004', 'Fresh Good Track'),
                  ],
                },
              },
            }),
            200,
          );
        }
        if (path.endsWith('/next')) {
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
                                      radioPanelItem(
                                        'track_bad01',
                                        'Bad Track',
                                      ),
                                      radioPanelItem(
                                        'track_ok002',
                                        'Second Track',
                                      ),
                                      radioPanelItem(
                                        'track_bad01',
                                        'Bad Track Duplicate',
                                      ),
                                      radioPanelItem(
                                        'track_ok003',
                                        'Third Track',
                                      ),
                                    ],
                                    'continuations': [
                                      {
                                        'nextRadioContinuationData': {
                                          'continuation': 'radio_cont_2',
                                        },
                                      },
                                    ],
                                  },
                                },
                              },
                            },
                          },
                        },
                        {
                          'tabRenderer': {
                            'title': 'Related',
                            'endpoint': {
                              'browseEndpoint': {'browseId': 'MPTR_rel_1'},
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
        if (path.endsWith('/browse') && body['browseId'] == 'MPTR_rel_1') {
          return http.Response(
            jsonEncode({
              'contents': {
                'sectionListRenderer': {
                  'contents': [
                    {
                      'musicShelfRenderer': {
                        'title': {
                          'runs': [
                            {'text': 'You might also like'},
                          ],
                        },
                        'contents': [
                          _responsiveTrackItem('track_bad01', 'Bad Track'),
                          _responsiveTrackItem('track_rel01', 'Related Gem'),
                        ],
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

      final credStore = InMemoryCredentialStore();
      final auth = SapisidHashAuth(store: credStore);
      await auth.importCookieHeader('SAPISID=test_cookie; SID=test_sid');

      final client = InnerTubeClient(
        httpClient: mockHttp,
        config: AppConfig(maxRetries: 0),
        auth: auth,
        credentialStore: credStore,
      );
      final browseAdapter = BrowseAdapter(client);
      final radioAdapter = RadioAdapter(client);
      final library = LibraryState(browseAdapter: browseAdapter);
      final queue = QueueState(
        radioAdapter: radioAdapter,
        browseAdapter: browseAdapter,
        isTrackDisliked: library.isDisliked,
      );
      queue.attachPlaybackCallbacks(
        onPlayQueueItem:
            (item, {bool explicitSkip = true, Duration? startPosition}) async {
              playedIds.add(item.track.videoId);
              return CommandSuccess<QueueItem>(item);
            },
        onQueueMutated: () async {},
      );
      library.attachDislikeHandler(
        (track) => queue.handleTrackDisliked(track.videoId),
      );
      addTearDown(() {
        library.dispose();
        queue.dispose();
      });

      const badTrack = Track(videoId: 'track_bad01', title: 'Bad Track');
      await queue.startRadio(badTrack);
      expect(queue.snapshot.currentItem?.track.videoId, 'track_bad01');
      expect(playedIds, ['track_bad01']);

      // Dislike the currently playing track -> removes ALL occurrences & auto-skips to track_ok002.
      final dislikeRes = await library.toggleDislike(badTrack);
      expect(dislikeRes.ok, isTrue);
      expect(library.isDisliked('track_bad01'), isTrue);
      expect(library.dislikeEventCount, 1);
      expect(
        queue.snapshot.items.any((i) => i.track.videoId == 'track_bad01'),
        isFalse,
      );
      expect(queue.snapshot.currentItem?.track.videoId, 'track_ok002');
      expect(playedIds, ['track_bad01', 'track_ok002']);

      // Future radio continuation filters out track_bad01.
      await queue.loadMoreRadio();
      expect(
        queue.snapshot.items.map((i) => i.track.videoId),
        contains('track_ok004'),
      );
      expect(
        queue.snapshot.items.any((i) => i.track.videoId == 'track_bad01'),
        isFalse,
      );

      // Related feed (MPTR) filters out track_bad01.
      await queue.loadRelated(forceRefresh: true);
      final relatedTracks = queue.snapshot.relatedFeed!.rows
          .expand((r) => r.items)
          .whereType<FeedTrack>()
          .map((f) => f.track.videoId)
          .toList();
      expect(relatedTracks, ['track_rel01']);

      // Un-disliking does NOT skip the currently playing track.
      final undislikeRes = await library.toggleDislike(badTrack);
      expect(undislikeRes.ok, isTrue);
      expect(library.isDisliked('track_bad01'), isFalse);
      expect(queue.snapshot.currentItem?.track.videoId, 'track_ok002');
      expect(playedIds, ['track_bad01', 'track_ok002']);
    });

    test('SettingsState heatwaveEnabled defaults to true and persists across reload', () async {
      final db = await AppDatabase.openInMemory();
      addTearDown(db.close);
      final store = SqliteSettingsStore(database: db);
      final auth = SapisidHashAuth(store: InMemoryCredentialStore());

      final settings = SettingsState(auth: auth, settingsStore: store);
      expect(settings.heatwaveEnabled, isTrue);
      expect(settings.queueNoticeDuration, const Duration(milliseconds: 2500));
      expect(settings.playerBarLayout, PlayerBarLayout.youtubeMusic);
      expect(
        settings.sidebarPlaylistLayout,
        SidebarPlaylistLayout.youtubeMusic,
      );

      await settings.setPlayerBarLayout(PlayerBarLayout.centered);
      await settings.setSidebarPlaylistLayout(SidebarPlaylistLayout.artwork);
      await settings.setResonanceEnabled(false);
      expect(settings.heatwaveEnabled, isFalse);
      expect(settings.isCenteredPlayerBarLayout, isTrue);
      expect(settings.showSidebarPlaylistArtwork, isTrue);

      final reloaded = SettingsState(auth: auth, settingsStore: store);
      await reloaded.restoreAll();
      expect(reloaded.heatwaveEnabled, isFalse);
      expect(reloaded.queueNoticeDuration, const Duration(milliseconds: 2500));
      expect(reloaded.playerBarLayout, PlayerBarLayout.centered);
      expect(reloaded.sidebarPlaylistLayout, SidebarPlaylistLayout.artwork);

      await reloaded.setResonanceEnabled(true);
      expect(reloaded.heatwaveEnabled, isTrue);
    });

    test('SettingsState reducedMotion defaults to false and persists across reload', () async {
      final db = await AppDatabase.openInMemory();
      addTearDown(db.close);
      final store = SqliteSettingsStore(database: db);
      final auth = SapisidHashAuth(store: InMemoryCredentialStore());

      final settings = SettingsState(auth: auth, settingsStore: store);
      expect(settings.reducedMotion, isFalse);

      await settings.setReducedMotion(true);
      expect(settings.reducedMotion, isTrue);

      final reloaded = SettingsState(auth: auth, settingsStore: store);
      await reloaded.restoreAll();
      expect(reloaded.reducedMotion, isTrue);

      await reloaded.setReducedMotion(false);
      expect(reloaded.reducedMotion, isFalse);
    });
  });
}
