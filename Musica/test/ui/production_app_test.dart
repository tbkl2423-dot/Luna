import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:flutter/gestures.dart';
import 'package:flutter/rendering.dart' show RenderRepaintBoundary;
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:material_ui/material_ui.dart';
import 'package:ytmusic_client/core/config/app_config.dart';
import 'package:ytmusic_client/core/config/settings_store.dart';
import 'package:ytmusic_client/core/innertube/auth.dart';
import 'package:ytmusic_client/core/innertube/browse_adapter.dart';
import 'package:ytmusic_client/core/innertube/innertube_client.dart';
import 'package:ytmusic_client/core/storage/app_database.dart';
import 'package:ytmusic_client/core/storage/download_dao.dart';
import 'package:ytmusic_client/core/storage/lyrics_cache_dao.dart';
import 'package:ytmusic_client/core/storage/sqlite_settings_store.dart';
import 'package:ytmusic_client/core/update/update_models.dart';
import 'package:ytmusic_client/main.dart';
import 'package:ytmusic_client/state/app_state.dart';
import 'package:ytmusic_client/state/library_state.dart';
import 'package:ytmusic_client/state/models/models.dart';
import 'package:ytmusic_client/state/settings_state.dart';
import 'package:ytmusic_client/ui/i18n/app_strings.dart';
import 'package:ytmusic_client/ui/production_app.dart';
import 'package:ytmusic_client/ui/screens/analytics_screen.dart';
import 'package:ytmusic_client/ui/screens/downloads_screen.dart';
import 'package:ytmusic_client/ui/screens/library_screen.dart';
import 'package:ytmusic_client/ui/screens/now_playing_screen.dart';
import 'package:ytmusic_client/ui/screens/search_screen.dart';
import 'package:ytmusic_client/ui/screens/settings_screen.dart';
import 'package:ytmusic_client/ui/shell/queue_drawer.dart';
import 'package:ytmusic_client/ui/theme/app_theme.dart';
import 'package:ytmusic_client/ui/theme/formatters.dart';
import 'package:ytmusic_client/ui/theme/sona_icons.dart';
import 'package:ytmusic_client/ui/widgets/app_controls.dart';
import 'package:ytmusic_client/ui/widgets/shore_backdrop.dart';
import 'package:ytmusic_client/ui/widgets/resonance_backdrop.dart';
import 'package:ytmusic_client/ui/widgets/dawn_intro.dart';
import 'package:ytmusic_client/ui/widgets/interactive_seek_bar.dart';
import 'package:ytmusic_client/ui/widgets/motion/tactile_reorder_list.dart';
import 'package:ytmusic_client/ui/widgets/performance_backdrop.dart';
import 'package:ytmusic_client/ui/widgets/playing_bars_indicator.dart';
import 'package:ytmusic_client/ui/widgets/provider_badge.dart';
import 'package:ytmusic_client/ui/widgets/release_notes_dialog.dart';
import 'package:ytmusic_client/ui/widgets/sona_logo_mark.dart';
import 'package:ytmusic_client/ui/widgets/synced_video_viewport.dart';
import 'package:ytmusic_client/ui/widgets/track_actions.dart';
import 'package:ytmusic_client/ui/widgets/visual_effects_preferences.dart';
import 'package:ytmusic_client/ui/widgets/visual_frame_clock.dart';

import '../helpers/fake_audio_engine.dart';
import '../helpers/fake_update_service.dart';
import '../helpers/signed_in_credential_store.dart';

MockClient _playerClient() => MockClient((req) async {
  if (req.url.path.endsWith('/player')) {
    return http.Response(
      jsonEncode({
        'playabilityStatus': {'status': 'OK'},
        'videoDetails': {
          'videoId': 'bar_track_1',
          'title': 'First song',
          'lengthSeconds': '180',
        },
        'streamingData': {
          'expiresInSeconds': '21600',
          'adaptiveFormats': [
            {
              'itag': 251,
              'url': 'https://example.invalid/test.webm',
              'mimeType': 'audio/webm; codecs="opus"',
              'bitrate': 128000,
            },
          ],
        },
      }),
      200,
    );
  }
  if (req.url.host == 'example.invalid') return http.Response('', 206);
  return http.Response('{}', 200);
});

const _barTrack = Track(
  videoId: 'bar_track_1',
  title: 'First song',
  artists: [ArtistRef(name: 'Test artist')],
  duration: Duration(minutes: 3),
);
const _slotKey = ValueKey('bottom-player-slot');

Future<void> _startPlayer(WidgetTester tester, AppState app) async {
  await tester.runAsync(() async {
    await app.queue.loadTracks(const [_barTrack]);
    await Future<void>.delayed(const Duration(milliseconds: 30));
  });
  expect(app.playback.snapshot.phase, PlaybackPhase.playing);
  await tester.pumpAndSettle();
}

void main() {
  testWidgets('Quick queue removal and Undo work in both desktop players', (
    tester,
  ) async {
    tester.view.devicePixelRatio = 1;
    tester.view.physicalSize = const Size(1440, 900);
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);
    final app = AppState(
      uiMode: UiMode.real,
      credentialStore: signedInCredentialStore(),
      httpClient: _playerClient(),
      audioEngine: FakeAudioEngine(),
    );
    await tester.runAsync(app.init);
    addTearDown(() => tester.runAsync(app.dispose));
    await tester.pumpWidget(buildRootApp(app));
    await tester.pumpAndSettle();
    await _startPlayer(tester, app);
    await tester.runAsync(() async {
      await app.queue.addToQueue(
        const Track(
          videoId: 'bar_track_2',
          title: 'Second song',
          artists: [ArtistRef(name: 'Test artist')],
        ),
      );
    });
    await tester.pumpAndSettle();
    final target = app.queue.snapshot.items[1];
    for (final expanded in [false, true]) {
      if (expanded) {
        await tester.tap(find.byTooltip('Fullscreen (Esc to close)'));
        await tester.pumpAndSettle();
      }
      final row = find.byKey(
        ValueKey(
          expanded ? 'np_primary_1_bar_track_2' : 'drawer_q_1_bar_track_2',
        ),
      );
      expect(row, findsOneWidget);
      if (expanded) {
        await tester.drag(row, const Offset(-220, 0));
      } else {
        await tester.fling(row, const Offset(-95, 0), 1600);
      }
      // Let the row collapse and the action appear before the toast expires.
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 180));
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 350));
      expect(app.queue.snapshot.items, hasLength(1));
      expect(app.playback.snapshot.track?.videoId, _barTrack.videoId);
      await tester.tap(find.text('Undo'));
      await tester.pumpAndSettle();
      expect(app.queue.snapshot.items[1].track, target.track);
    }
    await tester.pumpWidget(const SizedBox.shrink());
  });

  for (final size in [const Size(1440, 900), const Size(390, 844)]) {
    testWidgets(
      'Player slides with content, stays on pause and closes on clear at $size',
      (tester) async {
        tester.view.devicePixelRatio = 1;
        tester.view.physicalSize = size;
        addTearDown(tester.view.resetPhysicalSize);
        addTearDown(tester.view.resetDevicePixelRatio);
        final app = AppState(
          uiMode: UiMode.real,
          credentialStore: signedInCredentialStore(),
          httpClient: _playerClient(),
          audioEngine: FakeAudioEngine(),
        );
        await tester.runAsync(app.init);
        addTearDown(() => tester.runAsync(app.dispose));
        await tester.pumpWidget(buildRootApp(app));
        await tester.pumpAndSettle();
        final slot = find.byKey(_slotKey);
        final home = find.byType(ShoreBackdrop);
        final initialHeight = tester.getSize(home).height;
        expect(slot, findsNothing);
        await tester.runAsync(
          () => app.queue.loadTracks(const [_barTrack], autoPlay: false),
        );
        await tester.pumpAndSettle();
        expect(slot, findsNothing);
        await tester.runAsync(() async {
          await app.queue.jumpTo(0);
          await Future<void>.delayed(const Duration(milliseconds: 30));
        });
        await tester.pump();
        expect(tester.getSize(home).height, initialHeight);
        await tester.pump(const Duration(milliseconds: 200));
        final mid = tester.getSize(slot).height;
        expect(mid, greaterThan(0));
        expect(tester.getSize(home).height, closeTo(initialHeight - mid, 0.1));
        await tester.pump(const Duration(milliseconds: 200));
        final full = tester.getSize(slot).height;
        expect(mid, closeTo(full * Curves.easeInOutCubic.transform(.5), 0.1));
        await tester.runAsync(app.playback.pause);
        await tester.pumpAndSettle();
        expect(tester.getSize(slot).height, full);
        await tester.runAsync(app.queue.clear);
        await tester.pump();
        await tester.pump(const Duration(milliseconds: 200));
        expect(tester.getSize(slot).height, closeTo(mid, 0.5));
        await tester.pump(const Duration(milliseconds: 200));
        expect(slot, findsNothing);
        expect(tester.getSize(home).height, initialHeight);
        expect(tester.takeException(), isNull);
      },
    );
  }

  testWidgets('Desktop quick access shows nine pinned tracks in a 3x3 grid', (
    tester,
  ) async {
    final app = AppState(
      uiMode: UiMode.real,
      credentialStore: signedInCredentialStore(),
      httpClient: MockClient((_) async => http.Response('{}', 200)),
      audioEngine: FakeAudioEngine(),
    );
    await tester.runAsync(() => app.init());
    addTearDown(() => tester.runAsync(app.dispose));
    tester.view.physicalSize = const Size(1440, 900);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);
    for (var i = 0; i < 10; i++) {
      await tester.runAsync(
        () => app.settings.togglePinTrack(
          Track(videoId: 'quicktrack$i', title: 'Pinned $i'),
        ),
      );
    }
    await tester.pumpWidget(buildRootApp(app));
    await tester.pumpAndSettle();
    expect(find.text('Pinned 0'), findsNothing);
    final positions = [
      for (var i = 1; i <= 9; i++) tester.getTopLeft(find.text('Pinned $i')),
    ];
    expect(positions.map((p) => p.dx).toSet(), hasLength(3));
    expect(positions.map((p) => p.dy).toSet(), hasLength(3));
    expect(tester.takeException(), isNull);
  });

  for (final size in [const Size(1440, 900), const Size(390, 844)]) {
    testWidgets(
      'Profile switcher adds, switches and removes accounts at $size',
      (tester) async {
        Future<void> settleRoute() async {
          await tester.pump();
          await tester.pump(const Duration(milliseconds: 400));
          await tester.pump();
        }

        final semantics = tester.ensureSemantics();
        tester.view.devicePixelRatio = 1;
        tester.view.physicalSize = size;
        addTearDown(tester.view.resetDevicePixelRatio);
        addTearDown(tester.view.resetPhysicalSize);

        final signInCompleters = <Completer<GoogleSignInResult?>>[];
        final fakeLauncher = _QueuedGoogleSignInLauncher(signInCompleters);

        final client = MockClient((request) async {
          if (request.url.path.endsWith('/account/account_menu')) {
            final authUser =
                request.headers['X-Goog-AuthUser'] ??
                request.headers['x-goog-authuser'];
            final isFourth =
                request.headers['cookie']?.contains('fourth') ?? false;
            return http.Response(
              jsonEncode({
                'activeAccountHeaderRenderer': {
                  'accountName': {
                    'simpleText': isFourth
                        ? 'Fourth Listener'
                        : 'Third Listener',
                  },
                  'channelHandle': {
                    'simpleText': isFourth
                        ? '@fourth'
                        : (authUser == '1' ? '@third' : '@other'),
                  },
                },
              }),
              200,
              headers: {'content-type': 'application/json; charset=utf-8'},
            );
          }
          return http.Response('{}', 200);
        });
        addTearDown(client.close);
        final app = AppState(
          uiMode: UiMode.real,
          config: AppConfig(bootstrapVisitorData: false),
          googleSignInLauncher: fakeLauncher,
          httpClient: client,
          audioEngine: FakeAudioEngine(),
        );
        await tester.runAsync(app.init);
        addTearDown(() => tester.runAsync(app.dispose));
        await tester.runAsync(() async {
          await app.settings.setPerformanceMode(true);
          for (final (id, name) in [
            ('first', 'First Listener'),
            ('second', 'Second Listener'),
          ]) {
            await app.settings.addAccount(
              SavedAccount(
                id: id,
                displayName: name,
                handleOrEmail: '@$id',
                authCredentials: 'SAPISID=$id',
                addedAt: DateTime.utc(2026),
              ),
            );
          }
          await app.settings.switchAccount('first');
          await app.home.refresh();
        });

        await tester.pumpWidget(buildRootApp(app));
        await settleRoute();

        final chip = find.byKey(const ValueKey('profile-account-switcher'));
        expect(
          find.descendant(of: chip, matching: find.byType(ProviderLogo)),
          findsNothing,
        );
        await tester.tap(chip);
        await settleRoute();
        expect(find.byType(ProviderBadge), findsNothing);
        expect(find.byType(ProviderLogo), findsNothing);
        expect(find.text('@first'), findsOneWidget);
        expect(find.text('@second'), findsOneWidget);
        expect(
          find.descendant(
            of: find.byKey(const ValueKey('saved-account-first')),
            matching: find.byIcon(SonaIcons.check),
          ),
          findsOneWidget,
        );
        expect(tester.takeException(), isNull);

        await tester.tap(find.byKey(const ValueKey('saved-account-second')));
        await settleRoute();
        expect(
          find.bySemanticsLabel('Switch account: Second Listener'),
          findsOneWidget,
        );
        expect(find.text('@first'), findsNothing);

        // Adding an account starts Google sign-in directly.
        await tester.tap(chip);
        await settleRoute();
        final cancelCompleter = Completer<GoogleSignInResult?>();
        signInCompleters.add(cancelCompleter);
        await tester.tap(find.byKey(const ValueKey('add-saved-account')));
        await settleRoute();
        expect(fakeLauncher.calls, 1);
        expect(
          find.byKey(const ValueKey('account-cookie-input')),
          findsNothing,
        );
        expect(find.text('Waiting for Google sign-in…'), findsOneWidget);
        // Cancelling keeps active account untouched.
        cancelCompleter.complete(null);
        await settleRoute();
        expect(app.settings.activeAccount?.id, 'second');
        expect(app.settings.accounts, hasLength(2));

        // Completing Google Sign-In adds and switches to @third with authUser=1.
        final successCompleter = Completer<GoogleSignInResult?>();
        signInCompleters.add(successCompleter);
        await tester.tap(find.byKey(const ValueKey('add-saved-account')));
        await settleRoute();
        expect(fakeLauncher.calls, 2);
        successCompleter.complete(
          const GoogleSignInResult(
            cookieHeader: 'SAPISID=third',
            authUser: '1',
          ),
        );
        await settleRoute();
        expect(app.settings.activeAccount?.handleOrEmail, '@third');
        expect(app.settings.activeAccount?.authUser, '1');
        expect(app.settings.accounts, hasLength(3));

        // Account switcher stays clean without manual cookie fallback button.
        await tester.tap(chip);
        await settleRoute();
        expect(
          find.byKey(const ValueKey('manual-cookie-fallback')),
          findsNothing,
        );

        await tester.tap(find.byKey(const ValueKey('remove-active-account')));
        await settleRoute();
        expect(find.text('@third'), findsNothing);
        expect(app.settings.activeAccount?.id, 'first');
        expect(app.settings.accounts, hasLength(2));
        semantics.dispose();
        expect(tester.takeException(), isNull);
      },
    );
  }

  test(
    'Legacy reduced motion is reflected in the single performance setting',
    () async {
      final store = InMemorySettingsStore();
      await store.writeAll({'reducedMotion': true, 'performanceMode': false});
      final settings = SettingsState(
        auth: SapisidHashAuth(store: InMemoryCredentialStore()),
        settingsStore: store,
      );
      addTearDown(settings.dispose);
      await settings.reloadFromStore();
      expect(settings.reducedMotion, isTrue);
      expect(settings.performanceMode, isTrue);
      await settings.setPerformanceMode(false);
      await settings.reloadFromStore();
      expect(settings.reduceVisualMotion, isFalse);
      expect((await store.readAll())['reducedMotion'], isFalse);
    },
  );

  testWidgets('Performance settings persist and replace both shader hosts', (
    tester,
  ) async {
    final db = (await tester.runAsync(AppDatabase.openInMemory))!;
    addTearDown(() => tester.runAsync(db.close));
    final store = SqliteSettingsStore(database: db);
    final credStore = signedInCredentialStore();
    final app = AppState(
      uiMode: UiMode.real,
      credentialStore: credStore,
      settingsStore: store,
      database: db,
      httpClient: _playerClient(),
      audioEngine: FakeAudioEngine(),
    );
    await tester.runAsync(app.init);
    addTearDown(() => tester.runAsync(app.dispose));
    expect(app.settings.performanceMode, isFalse);
    expect(app.settings.pauseAnimationsWhenUnfocused, isTrue);

    tester.view.devicePixelRatio = 1;
    tester.view.physicalSize = const Size(1440, 900);
    addTearDown(tester.view.resetDevicePixelRatio);
    addTearDown(tester.view.resetPhysicalSize);
    await tester.pumpWidget(buildRootApp(app));
    await tester.pumpAndSettle();
    expect(find.byType(ShoreBackdrop), findsOneWidget);

    await tester.tap(find.text(AppStrings.en.navSettings));
    await tester.pumpAndSettle();
    final performance = find.byKey(
      const Key('settings_performance_mode_toggle'),
    );
    final pause = find.byKey(
      const Key('settings_pause_unfocused_animations_toggle'),
    );
    final scroll = find
        .descendant(
          of: find.byType(SettingsScreen),
          matching: find.byType(Scrollable),
        )
        .first;
    final position = tester.state<ScrollableState>(scroll).position;
    for (var step = 0; step < 12 && pause.evaluate().isEmpty; step++) {
      position.jumpTo(
        (position.pixels + 300).clamp(0.0, position.maxScrollExtent),
      );
      await tester.pumpAndSettle();
    }
    await tester.ensureVisible(pause);
    await tester.pumpAndSettle();
    expect(find.text(AppStrings.en.performanceModeTitle), findsOneWidget);
    expect(find.text('Performance mode (reduced motion)'), findsNothing);
    expect(
      find.byKey(const Key('settings_reduced_motion_toggle')),
      findsNothing,
    );
    expect(tester.widget<AppToggle>(pause).value, isTrue);
    Future<void> tapAndSave(Finder toggle) async {
      await tester.runAsync(() async {
        final saved = Completer<void>();
        void onSaved() {
          if (!saved.isCompleted) saved.complete();
        }

        app.settings.addListener(onSaved);
        try {
          await tester.tap(toggle);
          await saved.future;
        } finally {
          app.settings.removeListener(onSaved);
        }
      });
      await tester.pumpAndSettle();
    }

    await tapAndSave(pause);
    expect(app.settings.pauseAnimationsWhenUnfocused, isFalse);
    await tester.ensureVisible(performance);
    await tester.pumpAndSettle();
    expect(tester.widget<AppToggle>(performance).value, isFalse);
    await tapAndSave(performance);
    expect(app.settings.performanceMode, isTrue);
    expect(tester.widget<AppToggle>(pause).onChanged, isNull);
    expect(tester.widget<AppToggle>(pause).value, isFalse);

    // Explicitly turning Live GPU effects back ON unlocks Performance Mode and
    // immediately re-enables the unfocused-animations toggle.
    final heatwave = find.byKey(const Key('settings_heatwave_toggle'));
    await tester.ensureVisible(heatwave);
    await tester.pumpAndSettle();
    expect(tester.widget<AppToggle>(heatwave).value, isFalse);
    expect(tester.widget<AppToggle>(heatwave).onChanged, isNotNull);
    await tapAndSave(heatwave);
    expect(app.settings.heatwaveEnabled, isTrue);
    expect(app.settings.performanceMode, isFalse);
    expect(tester.widget<AppToggle>(heatwave).value, isTrue);
    expect(tester.widget<AppToggle>(pause).onChanged, isNotNull);

    // Ordinary switches update the control immediately without rebuilding the shell.
    var shellUpdates = 0;
    void countUpdate() => shellUpdates++;
    app.settings.addListener(countUpdate);
    for (final enabled in [false, true]) {
      await tester.runAsync(() async {
        await tester.tap(heatwave);
        expect(app.settings.heatwaveEnabled, enabled);
        final record = await store.readAll();
        expect(record['${app.settings.profilePrefix}heatwaveEnabled'], enabled);
      });
      await tester.pumpAndSettle();
      expect(tester.widget<AppToggle>(heatwave).value, enabled);
    }
    app.settings.removeListener(countUpdate);
    expect(shellUpdates, 0);

    // Queue notification duration setting is removed and fixed at 2.5 seconds.
    expect(find.byKey(const Key('queue_notice_duration')), findsNothing);
    expect(
      app.settings.queueNoticeDuration,
      const Duration(milliseconds: 2500),
    );

    // Player bar layout and Sidebar playlist layout use the Statistics-style select dropdown.
    final barLayoutTrigger = find.byKey(
      const Key('settings_player_bar_layout'),
    );
    await tester.ensureVisible(barLayoutTrigger);
    await tester.pumpAndSettle();
    expect(app.settings.playerBarLayout, PlayerBarLayout.youtubeMusic);
    await tester.tap(barLayoutTrigger);
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('player-bar-layout-menu')), findsOneWidget);
    expect(
      find.byKey(const Key('player-bar-layout-highlight')),
      findsOneWidget,
    );
    await tester.tap(find.byKey(const ValueKey('player-bar-layout-centered')));
    await tester.pumpAndSettle();
    expect(app.settings.playerBarLayout, PlayerBarLayout.centered);

    final sidebarLayoutTrigger = find.byKey(
      const Key('settings_sidebar_playlist_layout'),
    );
    await tester.ensureVisible(sidebarLayoutTrigger);
    await tester.pumpAndSettle();
    expect(
      app.settings.sidebarPlaylistLayout,
      SidebarPlaylistLayout.youtubeMusic,
    );
    await tester.tap(sidebarLayoutTrigger);
    await tester.pumpAndSettle();
    expect(
      find.byKey(const Key('sidebar-playlist-layout-menu')),
      findsOneWidget,
    );
    await tester.tap(
      find.byKey(const ValueKey('sidebar-playlist-layout-artwork')),
    );
    await tester.pumpAndSettle();
    expect(app.settings.sidebarPlaylistLayout, SidebarPlaylistLayout.artwork);
    expect(app.queue.snapshot.items, isEmpty);
    await tester.ensureVisible(pause);
    await tester.pumpAndSettle();
    await tapAndSave(pause);
    expect(app.settings.pauseAnimationsWhenUnfocused, isTrue);

    // Re-enable performanceMode and turn pause OFF for the persistence check below.
    await tapAndSave(pause);
    expect(app.settings.pauseAnimationsWhenUnfocused, isFalse);
    await tester.ensureVisible(performance);
    await tester.pumpAndSettle();
    await tapAndSave(performance);
    expect(app.settings.performanceMode, isTrue);

    final saved = await tester.runAsync(store.readAll);
    final prefix = app.settings.profilePrefix;
    expect(saved?['${prefix}performanceMode'], isTrue);
    expect(saved?['${prefix}pauseAnimationsWhenUnfocused'], isFalse);
    final restoredAuth = SapisidHashAuth(store: credStore);
    final restored = SettingsState(auth: restoredAuth, settingsStore: store);
    addTearDown(restored.dispose);
    await tester.runAsync(() async {
      await restoredAuth.restoreAccounts();
      await restored.reloadFromStore();
    });
    expect(restored.performanceMode, isTrue);
    expect(restored.pauseAnimationsWhenUnfocused, isFalse);

    await tester.tap(find.text(AppStrings.en.navHome));
    await tester.pumpAndSettle();
    await _startPlayer(tester, app);
    for (final viewport in [const Size(1440, 900), const Size(390, 844)]) {
      tester.view.physicalSize = viewport;
      await tester.pumpAndSettle();
      expect(find.byType(ShoreBackdrop), findsNothing);
      expect(find.byType(PerformanceBackdrop), findsOneWidget);
      expect(
        tester
            .widget<MaterialApp>(find.byType(MaterialApp))
            .themeAnimationDuration,
        AppTheme.accentDuration,
      );

      final expand = viewport.width >= 900
          ? find.byTooltip(AppStrings.en.tooltipExpand)
          : find.text('First song');
      await tester.tap(expand.first);
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 160));
      await tester.pump();
      final nowPlaying = find.byType(NowPlayingScreen);
      expect(nowPlaying, findsOneWidget);
      expect(
        tester.widget<NowPlayingScreen>(nowPlaying).isTransitioning,
        isFalse,
      );
      expect(find.byType(ResonanceBackdrop), findsNothing);
      expect(
        find.descendant(
          of: nowPlaying,
          matching: find.byType(PerformanceBackdrop),
        ),
        findsOneWidget,
      );
      expect(
        find.descendant(of: nowPlaying, matching: find.byType(ImageFiltered)),
        findsNothing,
      );
      expect(tester.takeException(), isNull);
      await tester.sendKeyEvent(LogicalKeyboardKey.escape);
      await tester.pumpAndSettle();
      expect(nowPlaying, findsNothing);
    }
  });

  testWidgets('Visual frame clock caps requests and cancels when paused', (
    tester,
  ) async {
    final frames = <Duration>[];
    final clock = VisualFrameClock(frames.add);
    addTearDown(() => clock.setInterval(null));
    final track = VisualFrameClock.intervalFor(hasTrack: true);
    final idle = VisualFrameClock.intervalFor(hasTrack: false);
    clock.setInterval(track);
    await tester.pump(const Duration(milliseconds: 120));
    expect(frames, [track, track, track]);
    frames.clear();
    clock.setInterval(idle);
    await tester.pump(const Duration(milliseconds: 120));
    expect(frames, [idle, idle]);
    clock.setInterval(null);
    await tester.pump(const Duration(seconds: 2));
    expect(frames, [idle, idle]);
    clock.setInterval(track);
    await tester.pump(track);
    expect(frames.last, track);
    clock.setInterval(null);
  });

  for (final viewport in [const Size(1440, 900), const Size(390, 844)]) {
    testWidgets(
      'Update Settings and banner at ${viewport.width.toInt()}x${viewport.height.toInt()}',
      (tester) async {
        tester.view.physicalSize = viewport;
        tester.view.devicePixelRatio = 1;
        addTearDown(tester.view.resetPhysicalSize);
        addTearDown(tester.view.resetDevicePixelRatio);
        final updateService = FakeUpdateService();
        final app = AppState(
          uiMode: UiMode.real,
          credentialStore: signedInCredentialStore(),
          settingsStore: InMemorySettingsStore(),
          httpClient: MockClient((_) async => http.Response('{}', 200)),
          audioEngine: FakeAudioEngine(),
          updateService: updateService,
        );
        await tester.runAsync(app.init);
        addTearDown(() => tester.runAsync(app.dispose));
        await tester.pumpWidget(buildRootApp(app));
        await tester.pumpAndSettle();
        await tester.pump(const Duration(seconds: 4));
        expect(updateService.checks, 0);

        final strings = AppStrings.en;
        await tester.tap(find.text(strings.navSettings));
        await tester.pumpAndSettle();
        final settings = find.byType(SettingsScreen);
        final settingsScroll = find
            .descendant(of: settings, matching: find.byType(Scrollable))
            .first;
        final check = find.widgetWithText(OutlinedButton, strings.updateCheck);
        final position = tester.state<ScrollableState>(settingsScroll).position;
        for (var step = 0; step < 30 && check.evaluate().isEmpty; step++) {
          position.jumpTo(
            (position.pixels + 350).clamp(0.0, position.maxScrollExtent),
          );
          await tester.pumpAndSettle();
        }
        await tester.ensureVisible(check);
        await tester.pumpAndSettle();
        expect(
          find.text(strings.updateCurrentVersion(app.updates.currentVersion)),
          findsOneWidget,
        );

        await tester.tap(check);
        await tester.pumpAndSettle();
        expect(updateService.checks, 1);
        final banner = find.byKey(const Key('app_update_banner'));
        expect(
          find.descendant(
            of: banner,
            matching: find.text(
              strings.updateAvailable(fakeUpdateRelease.version),
            ),
          ),
          findsOneWidget,
        );
        final notes = find.text(strings.updateWhatsNew);
        Future<void> verifyNotes(Finder button) async {
          await tester.tap(button);
          await tester.pumpAndSettle();
          final dialog = find.byType(AlertDialog);
          expect(
            find.descendant(
              of: dialog,
              matching: find.text('Improvements', findRichText: true),
            ),
            findsOneWidget,
          );
          expect(
            find.descendant(
              of: dialog,
              matching: find.text(
                'Performance settings are now unified.',
                findRichText: true,
              ),
            ),
            findsOneWidget,
          );
          await tester.tap(
            find.descendant(of: dialog, matching: find.text(strings.close)),
          );
          await tester.pumpAndSettle();
        }

        await verifyNotes(find.descendant(of: banner, matching: notes));
        await tester.tap(
          find.descendant(of: banner, matching: find.byIcon(SonaIcons.close)),
        );
        await tester.pumpAndSettle();
        expect(banner, findsNothing);

        final download = Completer<File>();
        updateService.onDownload = (progress) {
          progress(0.42);
          return download.future;
        };
        final update = find.widgetWithText(FilledButton, strings.updateNow);
        final settingsNotes = find.descendant(of: settings, matching: notes);
        await tester.ensureVisible(settingsNotes);
        await tester.pumpAndSettle();
        await verifyNotes(settingsNotes);
        await tester.ensureVisible(update);
        await tester.pumpAndSettle();
        await tester.tap(update);
        await tester.pumpAndSettle();
        expect(
          find.descendant(
            of: banner,
            matching: find.text(strings.updateDownloading(42)),
          ),
          findsOneWidget,
        );
        final progress = find.descendant(
          of: banner,
          matching: find.byType(LinearProgressIndicator),
        );
        expect(tester.widget<LinearProgressIndicator>(progress).value, 0.42);

        download.complete(File(fakeUpdateRelease.assetName));
        await tester.pumpAndSettle();
        expect(
          find.descendant(
            of: banner,
            matching: find.text(strings.updateInstalling),
          ),
          findsOneWidget,
        );
        expect(
          updateService.launchedInstaller?.path,
          fakeUpdateRelease.assetName,
        );
        expect(tester.takeException(), isNull);
      },
    );
  }

  testWidgets(
    'Downloads show completed size independently of the legacy budget',
    (tester) async {
      final db = (await tester.runAsync(AppDatabase.openInMemory))!;
      addTearDown(() => tester.runAsync(db.close));
      final store = SqliteSettingsStore(database: db);
      const mb = 1024 * 1024;
      const legacyBudget = 1024 * mb;
      final appState = AppState(
        uiMode: UiMode.real,
        credentialStore: signedInCredentialStore(),
        settingsStore: store,
        database: db,
        httpClient: MockClient((_) async => http.Response('{}', 200)),
        audioEngine: FakeAudioEngine(),
      );
      await tester.runAsync(() async {
        await store.writeAll({'cacheBudgetBytes': legacyBudget});
        await appState.init();
      });
      addTearDown(() => tester.runAsync(appState.dispose));
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.resetDevicePixelRatio);
      addTearDown(tester.view.resetPhysicalSize);

      const viewports = [Size(1440, 900), Size(390, 844)];
      final settings = find.byType(SettingsScreen);
      final downloads = find.byType(DownloadsScreen);
      final total = find.byKey(const Key('downloads_total_size'));
      final quota = RegExp(r'/\s*\d+(?:[.,]\d+)?\s*(?:MB|GB)\b');

      void expectTotal(String label, String size) {
        expect(
          find.descendant(of: downloads, matching: find.text(label)),
          findsOneWidget,
        );
        final value = tester.widget<Text>(total);
        expect(value.data, size);
        expect(value.style?.fontFamily, 'Inter');
        expect(value.style?.fontFeatures, AppTheme.tabularNums);
        expect(
          find.descendant(of: downloads, matching: find.textContaining(quota)),
          findsNothing,
        );
        expect(
          find.descendant(
            of: downloads,
            matching: find.byType(LinearProgressIndicator),
          ),
          findsNothing,
        );
        expect(tester.takeException(), isNull);
      }

      final dao = DownloadDao(db, profileScope: appState.settings.libraryScope);
      Future<void> addDownload(
        String id,
        int bytes, {
        bool legacy = false,
      }) async {
        await tester.runAsync(() async {
          await dao.upsert(
            DownloadItem(
              videoId: id,
              deviceId: db.deviceId,
              title: 'Offline track $id',
              status: DownloadStatus.completed,
              totalBytes: legacy ? null : bytes,
              downloadedBytes: bytes,
              createdAtMs: 1,
              updatedAtMs: 1,
            ),
          );
          await appState.downloads.refresh();
        });
        await tester.pumpAndSettle();
      }

      tester.view.physicalSize = viewports.first;
      await tester.pumpWidget(buildRootApp(appState));
      await tester.pumpAndSettle();
      for (final viewport in viewports) {
        tester.view.physicalSize = viewport;
        await tester.pumpAndSettle();
        await tester.tap(find.text(AppStrings.en.navSettings));
        await tester.pumpAndSettle();
        final settingsList = find.descendant(
          of: settings,
          matching: find.byType(ListView),
        );
        final settingsScroll = find.descendant(
          of: settingsList,
          matching: find.byType(Scrollable),
        );
        final position = tester
            .state<ScrollableState>(settingsScroll.first)
            .position;
        final quotaChoice = find.descendant(
          of: settings,
          matching: find.textContaining(
            RegExp(r'\b(?:GB|MB|quota|storage|cache)\b', caseSensitive: false),
          ),
        );
        for (var step = 0; step < 30; step++) {
          expect(quotaChoice, findsNothing);
          if (position.extentAfter == 0) break;
          position.jumpTo(
            (position.pixels + 300).clamp(0.0, position.maxScrollExtent),
          );
          await tester.pumpAndSettle();
        }
        expect(position.extentAfter, 0);
        expect(tester.takeException(), isNull);

        await tester.tap(find.text(AppStrings.en.navDownloads));
        await tester.pumpAndSettle();
        expectTotal('Total size', '0 MB');
      }

      await addDownload('offline_kb0', 16 * 1024);
      expectTotal('Total size', '<0.1 MB');
      await addDownload('offline_mb1', 248 * mb, legacy: true);
      for (final viewport in viewports) {
        tester.view.physicalSize = viewport;
        await tester.pumpAndSettle();
        expectTotal('Total size', '248 MB');
      }

      await addDownload('offline_gb2', 1206 * mb);
      await tester.runAsync(() => appState.settings.setLocaleCode('en'));
      for (final viewport in viewports) {
        tester.view.physicalSize = viewport;
        await tester.pumpAndSettle();
        expectTotal('Total size', '1.42 GB');
      }
      final settingsOnDisk = await tester.runAsync(store.readAll);
      expect(
        settingsOnDisk?['${appState.settings.profilePrefix}cacheBudgetBytes'],
        legacyBudget,
      );
    },
  );

  for (final viewport in [const Size(1440, 900), const Size(390, 844)]) {
    testWidgets('Seek bar previews mouse and drag positions at '
        '${viewport.width.toInt()}x${viewport.height.toInt()}', (tester) async {
      tester.view.physicalSize = viewport;
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);

      final seeks = <Duration>[];
      Future<void> showSeekBar(Duration duration, {bool enabled = true}) =>
          tester.pumpWidget(
            MaterialApp(
              home: Scaffold(
                body: Center(
                  child: Padding(
                    padding: const EdgeInsets.symmetric(horizontal: 24),
                    child: InteractiveSeekBar(
                      position: const Duration(seconds: 12),
                      duration: duration,
                      buffered: const Duration(seconds: 30),
                      accentColor: AppColors.defaultAccent,
                      compact: true,
                      enabled: enabled,
                      onSeek: seeks.add,
                    ),
                  ),
                ),
              ),
            ),
          );

      const duration = Duration(minutes: 4);
      await showSeekBar(duration);
      final seekBar = find.byType(InteractiveSeekBar);
      final region = find.descendant(
        of: seekBar,
        matching: find.byType(MouseRegion),
      );
      final hitArea = tester.getRect(region);
      final track = Rect.fromLTRB(
        hitArea.left + 12,
        hitArea.top,
        hitArea.right - 12,
        hitArea.bottom,
      );
      final pill = find.descendant(
        of: seekBar,
        matching: find.byType(CustomSingleChildLayout),
      );
      final previewText = find.descendant(
        of: pill,
        matching: find.byType(Text),
      );
      final previewBox = find.descendant(
        of: pill,
        matching: find.byType(DecoratedBox),
      );
      final sliderSemantics = find.descendant(
        of: seekBar,
        matching: find.byWidgetPredicate(
          (widget) => widget is Semantics && widget.properties.slider == true,
        ),
      );
      Offset at(double fraction) =>
          Offset(track.left + track.width * fraction, track.center.dy);

      final mouse = await tester.createGesture(kind: PointerDeviceKind.mouse);
      await mouse.addPointer(location: Offset.zero);
      addTearDown(mouse.removePointer);

      await mouse.moveTo(at(0.25));
      await tester.pump();
      expect(tester.widget<Text>(previewText).data, '1:00');
      expect(tester.getCenter(previewText).dx, closeTo(at(0.25).dx, 0.01));
      expect(
        tester.getRect(previewBox).bottom,
        closeTo(track.center.dy - 13, 0.01),
      );
      expect(
        tester.getSemantics(sliderSemantics).getSemanticsData().value,
        '5%',
      );
      expect(find.bySemanticsLabel('1:00'), findsNothing);
      expect(
        find.ancestor(of: previewText, matching: find.byType(ExcludeSemantics)),
        findsOneWidget,
      );
      expect(
        find.ancestor(of: previewText, matching: find.byType(IgnorePointer)),
        findsWidgets,
      );

      await mouse.moveTo(at(0.5));
      await tester.pump();
      expect(tester.widget<Text>(previewText).data, '2:00');
      expect(seeks, isEmpty);

      await mouse.moveTo(at(0));
      await tester.pump();
      expect(tester.widget<Text>(previewText).data, '0:00');
      expect(tester.getRect(previewBox).left, greaterThanOrEqualTo(track.left));
      await mouse.moveTo(at(1));
      await tester.pump();
      expect(tester.widget<Text>(previewText).data, '4:00');
      expect(tester.getRect(previewBox).right, lessThanOrEqualTo(track.right));

      await mouse.moveTo(Offset.zero);
      await tester.pump();
      expect(pill, findsNothing);

      await mouse.down(at(0.25));
      await mouse.moveTo(at(0.5));
      await tester.pump();
      await mouse.moveTo(at(0.75) - const Offset(0, 32));
      await tester.pump();
      expect(tester.widget<Text>(previewText).data, '3:00');
      expect(seeks, isEmpty);
      await mouse.up();
      await tester.pump();
      expect(seeks, [const Duration(minutes: 3)]);
      expect(pill, findsNothing);

      await showSeekBar(const Duration(hours: 2));
      await mouse.moveTo(at(0.25));
      await tester.pump();
      expect(tester.widget<Text>(previewText).data, '0:30:00');
      await showSeekBar(duration, enabled: false);
      expect(pill, findsNothing);
      await mouse.moveTo(at(0.5));
      await tester.pump();
      expect(pill, findsNothing);
      await showSeekBar(Duration.zero);
      await mouse.moveTo(at(0.75));
      await tester.pump();
      expect(pill, findsNothing);
      expect(tester.takeException(), isNull);
    });
  }

  for (final viewport in [const Size(1440, 900), const Size(390, 844)]) {
    testWidgets('Official Sona emblem renders on startup and in the sidebar at '
        '${viewport.width.toInt()}x${viewport.height.toInt()}', (tester) async {
      final appState = AppState(
        uiMode: UiMode.real,
        credentialStore: signedInCredentialStore(),
        settingsStore: InMemorySettingsStore(),
        httpClient: MockClient((_) async => http.Response('{}', 200)),
        audioEngine: FakeAudioEngine(),
      );
      await tester.runAsync(appState.init);
      addTearDown(() => tester.runAsync(appState.dispose));

      tester.view.physicalSize = viewport;
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);

      final splash = find.byType(DawnIntro);
      final marks = find.byType(SonaLogoMark);
      final splashMark = find.descendant(of: splash, matching: marks);
      final oldLogo = find.byIcon(Icons.play_arrow_rounded);
      final toggle = find.byTooltip(AppStrings.en.toggleSidebarTooltip);

      await tester.pumpWidget(
        ProductionApp(appState: appState, enableStartupSplash: true),
      );
      expect(splashMark, findsOneWidget);
      expect(tester.getSize(splashMark), const Size.square(52));
      expect(oldLogo, findsNothing);
      expect(tester.takeException(), isNull);

      await tester.pump(const Duration(milliseconds: 1000));
      await tester.pump(const Duration(milliseconds: 16));
      expect(splashMark, findsOneWidget);
      await tester.pump(const Duration(milliseconds: 2200));
      await tester.pumpAndSettle();
      expect(splash, findsNothing);

      final desktop = viewport.width == 1440;
      final theme = Theme.of(tester.element(find.byType(Scaffold).first));
      const idleAccent = Color(0xFFF4F4F6);
      const idleForeground = Color(0xFF0A0A0C);
      expect(appState.playback.snapshot.track, isNull);
      expect(theme.extension<AppPaletteColors>()?.accent, idleAccent);
      expect(theme.colorScheme.primary, idleAccent);
      expect(theme.colorScheme.onPrimary, idleForeground);

      if (desktop) {
        final autoplay = tester.widget<Switch>(
          find.descendant(
            of: find.byType(QueueDrawerContent),
            matching: find.byType(Switch),
          ),
        );
        expect(autoplay.value, isTrue);
        expect(autoplay.activeTrackColor, idleAccent);
        expect(autoplay.activeThumbColor, idleForeground);
        expect(find.byIcon(SonaIcons.queueActive), findsNothing);
      }

      if (!desktop) {
        await tester.tap(toggle);
        await tester.pumpAndSettle();
      }
      expect(marks, findsOneWidget);
      expect(tester.getSize(marks), const Size.square(28));
      final wordmark = find.text('Sona');
      expect(wordmark, findsOneWidget);
      expect(tester.getTopLeft(wordmark).dx - tester.getTopRight(marks).dx, 10);
      expect(tester.getCenter(marks).dy, tester.getCenter(wordmark).dy);
      expect(oldLogo, findsNothing);
      expect(tester.takeException(), isNull);

      if (desktop) {
        await tester.tap(toggle);
        await tester.pumpAndSettle();
        expect(marks, findsOneWidget);
        expect(tester.getSize(marks), const Size.square(28));
        expect(tester.getCenter(marks).dx, tester.getCenter(toggle).dx);
        expect(wordmark, findsNothing);
        expect(oldLogo, findsNothing);
        expect(tester.takeException(), isNull);
      }
    });
  }

  test('UiMode defaults to ProductionApp (real) unless UI=debug', () {
    expect(UiMode.fromDefine(''), UiMode.real);
    expect(UiMode.fromDefine('production'), UiMode.real);
    expect(UiMode.fromDefine('real'), UiMode.real);
    expect(UiMode.fromDefine('debug'), UiMode.debug);
  });

  test('English catalog preserves song names and normalizes whitespace', () {
    final catalog = AppStrings.ofCode('unsupported');
    expect(catalog.code, 'en');
    expect(catalog.localizeShelfTitle(' Song mixes '), 'Song mixes');
    expect(catalog.localizeShelfTitle('Quick picks'), 'Quick picks');
    expect(catalog.localizeShelfTitle('Similar to North'), 'Similar to North');
    expect(catalog.localizeItemTitle('My Mix 3'), 'My Mix 3');
    expect(catalog.localizeArtist('Unknown artist'), 'Unknown artist');
    expect(AppStrings.en.localizeShelfTitle('Listen again'), 'Listen again');
    expect(AppStrings.en.localizeItemTitle('My Supermix'), 'My Supermix');
  });

  test(
    'pickBestThumbnailUrl falls back to YouTube hqdefault for valid videoId',
    () {
      expect(
        pickBestThumbnailUrl(const [], videoId: 'RAut3N1uZul'),
        'https://i.ytimg.com/vi/RAut3N1uZul/hqdefault.jpg',
      );
      expect(
        pickBestThumbnailUrl(const [
          Thumbnail(
            url: 'https://lh3.example/art.jpg',
            width: 544,
            height: 544,
          ),
        ], videoId: 'RAut3N1uZul'),
        'https://lh3.example/art.jpg',
      );
      expect(pickBestThumbnailUrl(const [], videoId: 'invalid'), isNull);
    },
  );

  test('BrowseAdapter.parseLibraryPlaylistsResponse pins Liked Music (VLLM) first and skips creation card', () {
    final parsed = BrowseAdapter.parseLibraryPlaylistsResponse({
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
                                    {'text': 'New playlist'},
                                  ],
                                },
                              },
                            },
                            {
                              'musicTwoRowItemRenderer': {
                                'title': {
                                  'runs': [
                                    {'text': 'ders'},
                                  ],
                                },
                                'subtitle': {
                                  'runs': [
                                    {'text': 'Listener'},
                                  ],
                                },
                                'navigationEndpoint': {
                                  'browseEndpoint': {'browseId': 'VLPL123456'},
                                },
                              },
                            },
                            {
                              'musicTwoRowItemRenderer': {
                                'title': {
                                  'runs': [
                                    {'text': 'Liked Music'},
                                  ],
                                },
                                'subtitle': {
                                  'runs': [
                                    {'text': 'Auto playlist'},
                                  ],
                                },
                                'navigationEndpoint': {
                                  'browseEndpoint': {'browseId': 'VLLM'},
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

    expect(parsed, hasLength(2));
    expect(parsed.first.browseId, 'VLLM');
    expect(parsed.first.isPinned, isTrue);
    expect(parsed[1].browseId, 'VLPL123456');
    expect(parsed[1].title, 'ders');
  });

  test('QueueState previous() rewinds to 0:00 on first track or >3s in, and Repeat/Shuffle/Pin work cleanly', () async {
    final fakeEngine = FakeAudioEngine();
    final appState = AppState(
      uiMode: UiMode.real,
      credentialStore: InMemoryCredentialStore(),
      httpClient: MockClient((_) async => http.Response('{}', 200)),
      audioEngine: fakeEngine,
    );
    await appState.init();
    addTearDown(appState.dispose);

    const t1 = Track(videoId: 'AAAAAAAAAAA', title: 'Track 1');
    const t2 = Track(videoId: 'BBBBBBBBBBB', title: 'Track 2');
    const t3 = Track(videoId: 'CCCCCCCCCCC', title: 'Track 3');
    await appState.queue.loadTracks(
      const [t1, t2, t3],
      origin: QueueOrigin.home,
      autoPlay: false,
    );

    // At index 0, previous() seeks to 0:00 instead of failing.
    final prevAtStart = await appState.queue.previous();
    expect(prevAtStart.ok, isTrue);

    // Repeat cycles off -> all -> one -> off.
    expect(appState.queue.repeatMode, QueueRepeatMode.off);
    await appState.queue.cycleRepeatMode();
    expect(appState.queue.repeatMode, QueueRepeatMode.all);
    await appState.queue.cycleRepeatMode();
    expect(appState.queue.repeatMode, QueueRepeatMode.one);
    expect(appState.queue.peekNextTrackForPreload(), isNull);
    await appState.queue.cycleRepeatMode();
    expect(appState.queue.repeatMode, QueueRepeatMode.off);

    // Shuffle toggles on and off cleanly preserving current track.
    expect(appState.queue.shuffleEnabled, isFalse);
    await appState.queue.toggleShuffle();
    expect(appState.queue.shuffleEnabled, isTrue);
    expect(appState.queue.snapshot.currentItem?.track.videoId, t1.videoId);
    await appState.queue.toggleShuffle();
    expect(appState.queue.shuffleEnabled, isFalse);

    // Pin track to "Listen again" persists via SettingsState.
    expect(appState.settings.isTrackPinned(t2.videoId), isFalse);
    await appState.settings.togglePinTrack(t2);
    expect(appState.settings.isTrackPinned(t2.videoId), isTrue);
    await appState.settings.togglePinTrack(t2);
    expect(appState.settings.isTrackPinned(t2.videoId), isFalse);
  });

  test('addToQueue automatically turns Autoplay OFF so only manually queued tracks play, and toggling Autoplay restores radio', () async {
    final radioResponse = {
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
                        'subHeaderChipCloud': {
                          'chipCloudRenderer': {
                            'chips': [
                              {
                                'chipCloudChipRenderer': {
                                  'text': {
                                    'runs': [
                                      {'text': 'All'},
                                    ],
                                  },
                                  'isSelected': true,
                                  'navigationEndpoint': {
                                    'queueUpdateCommand': {
                                      'fetchContentsCommand': {
                                        'watchEndpoint': {
                                          'playlistId': 'RDAMVMseed1111111',
                                          'params': 'pAll',
                                        },
                                      },
                                    },
                                  },
                                },
                              },
                              {
                                'chipCloudChipRenderer': {
                                  'text': {
                                    'runs': [
                                      {'text': 'Discover'},
                                    ],
                                  },
                                  'isSelected': false,
                                  'navigationEndpoint': {
                                    'queueUpdateCommand': {
                                      'fetchContentsCommand': {
                                        'watchEndpoint': {
                                          'playlistId': 'RDATdisc1111111',
                                          'params': 'pDisc',
                                        },
                                      },
                                    },
                                  },
                                },
                              },
                            ],
                          },
                        },
                        'content': {
                          'playlistPanelRenderer': {
                            'contents': [
                              {
                                'playlistPanelVideoRenderer': {
                                  'videoId': 'seed1111111',
                                  'title': {
                                    'runs': [
                                      {'text': 'Seed Song'},
                                    ],
                                  },
                                  'longBylineText': {
                                    'runs': [
                                      {'text': 'Artist A'},
                                    ],
                                  },
                                },
                              },
                              {
                                'playlistPanelVideoRenderer': {
                                  'videoId': 'auto2222222',
                                  'title': {
                                    'runs': [
                                      {'text': 'Autoplay Song 1'},
                                    ],
                                  },
                                  'longBylineText': {
                                    'runs': [
                                      {'text': 'Artist B'},
                                    ],
                                  },
                                },
                              },
                              {
                                'playlistPanelVideoRenderer': {
                                  'videoId': 'auto3333333',
                                  'title': {
                                    'runs': [
                                      {'text': 'Autoplay Song 2'},
                                    ],
                                  },
                                  'longBylineText': {
                                    'runs': [
                                      {'text': 'Artist C'},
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
                {
                  'tabRenderer': {
                    'title': 'Related',
                    'endpoint': {
                      'browseEndpoint': {'browseId': 'MPTRt_test123'},
                    },
                  },
                },
              ],
            },
          },
        },
      },
    };

    final appState = AppState(
      uiMode: UiMode.real,
      credentialStore: InMemoryCredentialStore(),
      httpClient: MockClient(
        (_) async => http.Response(jsonEncode(radioResponse), 200),
      ),
      audioEngine: FakeAudioEngine(),
    );
    await appState.init();
    addTearDown(appState.dispose);

    const seed = Track(videoId: 'seed1111111', title: 'Seed Song');
    const userAdded = Track(videoId: 'user9999999', title: 'Manual Pick');

    await appState.queue.startRadio(seed, autoPlay: false);
    expect(appState.queue.autoplayEnabled, isTrue);
    expect(appState.queue.snapshot.primaryCount, 1);
    expect(appState.queue.snapshot.items, hasLength(3));
    expect(appState.queue.snapshot.moodChips, hasLength(2));
    expect(appState.queue.snapshot.relatedBrowseId, 'MPTRt_test123');

    // Adding a song via "Add to queue" MUST automatically turn Autoplay OFF,
    // leaving ONLY [seed, userAdded] in the playable queue.
    await appState.queue.addToQueue(userAdded);
    expect(appState.queue.autoplayEnabled, isFalse);
    expect(appState.queue.snapshot.items.map((i) => i.track.videoId).toList(), [
      'seed1111111',
      'user9999999',
    ]);

    // Re-enabling Autoplay restores the radio items after the manual queue.
    await appState.queue.setAutoplayEnabled(true);
    expect(appState.queue.autoplayEnabled, isTrue);
    expect(appState.queue.snapshot.items.map((i) => i.track.videoId).toList(), [
      'seed1111111',
      'user9999999',
      'auto2222222',
      'auto3333333',
    ]);
  });

  test('SettingsState custom profile override persists in SqliteSettingsStore and resets cleanly to Google profile', () async {
    final db = await AppDatabase.openInMemory();
    addTearDown(db.close);
    final store = SqliteSettingsStore(database: db);
    final credStore = InMemoryCredentialStore();
    final auth = SapisidHashAuth(store: credStore);

    const googleProfile = AccountProfile(
      displayName: 'Google Sam',
      accountHandle: '@sam',
      avatarUrl: 'https://lh3.googleusercontent.com/avatar=s256',
    );

    final settings = SettingsState(
      auth: auth,
      settingsStore: store,
      fetchAccountProfile: () async => googleProfile,
    );
    await settings.importCookieHeader('SAPISID=test_cookie; SID=test_sid');
    await settings.refreshAccountProfile();

    expect(settings.googleDisplayName, 'Google Sam');
    expect(settings.effectiveDisplayName, 'Google Sam');
    expect(
      settings.effectiveAvatarSource,
      'https://lh3.googleusercontent.com/avatar=s256',
    );
    expect(settings.hasCustomProfile, isFalse);

    // Save custom override and verify it wins & persists across reload
    await settings.setCustomProfile(
      displayName: 'Kaptan Sona',
      avatarPath: 'https://example.com/custom.png',
    );
    expect(settings.hasCustomProfile, isTrue);
    expect(settings.effectiveDisplayName, 'Kaptan Sona');
    expect(settings.effectiveAvatarSource, 'https://example.com/custom.png');

    final reloaded = SettingsState(
      auth: auth,
      settingsStore: store,
      fetchAccountProfile: () async => googleProfile,
    );
    await reloaded.restoreAll();
    await reloaded.refreshAccountProfile();
    expect(reloaded.customDisplayName, 'Kaptan Sona');
    expect(reloaded.effectiveDisplayName, 'Kaptan Sona');
    expect(reloaded.effectiveAvatarSource, 'https://example.com/custom.png');

    // Reset custom override -> persists empty and reverts to Google profile
    await reloaded.resetCustomProfile();
    expect(reloaded.hasCustomProfile, isFalse);
    expect(reloaded.effectiveDisplayName, 'Google Sam');
    expect(
      reloaded.effectiveAvatarSource,
      'https://lh3.googleusercontent.com/avatar=s256',
    );

    final afterReset = SettingsState(
      auth: auth,
      settingsStore: store,
      fetchAccountProfile: () async => googleProfile,
    );
    await afterReset.restoreAll();
    await afterReset.refreshAccountProfile();
    expect(afterReset.hasCustomProfile, isFalse);
    expect(afterReset.effectiveDisplayName, 'Google Sam');
  });

  testWidgets(
    'ProductionApp desktop (1440x900) shows Sona brand, live custom profile pill, toggles Queue drawer, uses English, and opens Expanded Player with zero overflow',
    (WidgetTester tester) async {
      tester.view.physicalSize = const Size(1440, 900);
      tester.view.devicePixelRatio = 1.0;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);

      final appState = AppState(
        uiMode: UiMode.real,
        credentialStore: signedInCredentialStore(
          displayName: 'Google Listener',
        ),
        httpClient: _playerClient(),
        audioEngine: FakeAudioEngine(),
      );
      await tester.runAsync(() => appState.init());
      addTearDown(() => tester.runAsync(appState.dispose));

      await tester.pumpWidget(buildRootApp(appState));
      await tester.pumpAndSettle();

      // Default English sidebar: Sona brand + Home, Explore, Library, Downloads, Statistics, Settings,
      // + New playlist — NO "Upgrade", NO "Queue"
      expect(find.text('Sona'), findsOneWidget);
      expect(find.text('Ezgi'), findsNothing);
      expect(find.text('Home'), findsOneWidget);
      expect(find.text('Explore'), findsOneWidget);
      expect(find.text('Library'), findsOneWidget);
      expect(find.text('Downloads'), findsOneWidget);
      expect(find.text('Statistics'), findsOneWidget);
      expect(find.text('Settings'), findsOneWidget);
      expect(find.text('New playlist'), findsOneWidget);
      expect(find.text('Upgrade'), findsNothing);
      expect(find.text('Queue'), findsNothing);
      expect(find.text('Queue'), findsNothing);

      // Custom profile name updates top-right account pill live and resets cleanly
      await tester.runAsync(
        () => appState.settings.setCustomProfile(displayName: 'Sam Test'),
      );
      await tester.pumpAndSettle();
      expect(find.text('Sam Test'), findsOneWidget);

      await tester.runAsync(() => appState.settings.resetCustomProfile());
      await tester.pumpAndSettle();
      expect(find.text('Sam Test'), findsNothing);
      expect(find.text('Google Listener'), findsOneWidget);

      // Top-left ☰ button collapses and re-expands the left sidebar cleanly
      await tester.tap(find.byTooltip('Toggle sidebar'));
      await tester.pumpAndSettle();
      expect(find.text('New playlist'), findsNothing);
      await tester.tap(find.byTooltip('Toggle sidebar'));
      await tester.pumpAndSettle();
      expect(find.text('New playlist'), findsOneWidget);

      // Navigate Explore & Library cleanly
      await tester.tap(find.text('Explore'));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Library'));
      await tester.pumpAndSettle();
      expect(find.byType(LibraryScreen), findsOneWidget);

      // Right Queue drawer is open by default on 1440px desktop
      expect(find.text('Play Queue'), findsOneWidget);
      expect(find.text('NOW PLAYING'), findsOneWidget);
      expect(find.text('UP NEXT'), findsWidgets);

      await _startPlayer(tester, appState);
      // Toggle Queue drawer closed then open again
      await tester.tap(find.byTooltip('Toggle Queue'));
      await tester.pumpAndSettle();
      await tester.tap(find.byTooltip('Toggle Queue'));
      await tester.pumpAndSettle();
      expect(find.text('Play Queue'), findsOneWidget);

      // Navigate Downloads (English)
      await tester.tap(find.text('Downloads'));
      await tester.pumpAndSettle();
      expect(find.text('Play All Offline'), findsOneWidget);
      expect(find.text('Offline Library'), findsOneWidget);

      // Navigate Analytics (English)
      await tester.tap(find.text('Statistics'));
      await tester.pumpAndSettle();
      expect(find.text('Listening Statistics'), findsOneWidget);
      expect(find.text('Daily Listening'), findsOneWidget);
      expect(find.text('7 Days'), findsOneWidget);
      expect(find.text('30 Days'), findsOneWidget);
      expect(find.text('All Time'), findsOneWidget);

      // Menu navigation must not adjust volume or toggle the audio engine.
      final beforeMenu = appState.playback.snapshot;
      await tester.tap(find.byKey(const Key('analytics-account-scope')));
      await tester.pumpAndSettle();
      await tester.sendKeyEvent(LogicalKeyboardKey.arrowDown);
      await tester.sendKeyEvent(LogicalKeyboardKey.space);
      await tester.pumpAndSettle();
      expect(
        appState.analytics.selectedAccountId,
        appState.settings.activeAccount!.id,
      );
      expect(appState.playback.snapshot.volume, beforeMenu.volume);
      expect(appState.playback.snapshot.phase, beforeMenu.phase);

      // Navigate Settings -> verify Profile card, 10-band EQ curve & Audio Output cards
      await tester.tap(find.text('Settings'));
      await tester.pumpAndSettle();
      expect(find.text('Profile'), findsOneWidget);
      expect(find.text('Choose Photo'), findsOneWidget);
      expect(find.text('10-Band Equalizer'), findsOneWidget);
      expect(find.text('31'), findsOneWidget);
      expect(find.text('16k'), findsOneWidget);
      await tester.scrollUntilVisible(
        find.text('Audio Output Device'),
        200,
        scrollable: find
            .descendant(
              of: find.byType(ListView).first,
              matching: find.byType(Scrollable),
            )
            .first,
      );
      expect(find.text('Audio Output Device'), findsOneWidget);

      // Installed profiles always resolve to the bundled locale.
      expect(
        find.byKey(const Key('settings_locale_sliding_tabs')),
        findsNothing,
      );
      await tester.runAsync(
        () => appState.settings.setLocaleCode('unsupported'),
      );
      await tester.pumpAndSettle();
      expect(appState.settings.localeCode, 'en');
      expect(find.text('Home'), findsOneWidget);
      expect(find.text('Downloads'), findsOneWidget);
      expect(find.text('Statistics'), findsOneWidget);
      // Open Expanded YouTube Music Player Page (UP NEXT / LYRICS / RELATED)
      await tester.tap(find.byTooltip('Fullscreen (Esc to close)'));
      await tester.pumpAndSettle();
      expect(find.byTooltip('Toggle Queue'), findsNothing);
      expect(find.text('UP NEXT'), findsWidgets);
      expect(find.text('LYRICS'), findsOneWidget);
      expect(find.text('RELATED'), findsOneWidget);
      expect(find.text('Autoplay'), findsWidgets);

      await tester.runAsync(() => appState.playback.setVolume(.15));
      await tester.sendKeyEvent(LogicalKeyboardKey.arrowUp);
      await tester.pumpAndSettle();
      expect(appState.playback.snapshot.volume, .16);
      await tester.sendKeyDownEvent(LogicalKeyboardKey.shiftLeft);
      try {
        await tester.sendKeyEvent(LogicalKeyboardKey.arrowDown);
        await tester.pumpAndSettle();
        expect(appState.playback.snapshot.volume, .155);
      } finally {
        await tester.sendKeyUpEvent(LogicalKeyboardKey.shiftLeft);
      }

      // Switch to LYRICS tab inside expanded player — clutter pills must be gone
      await tester.tap(find.text('LYRICS'));
      await tester.pumpAndSettle();
      expect(find.text('Live Lyrics'), findsNothing);
      expect(find.textContaining('LRCLIB'), findsNothing);
      expect(find.text('Stream'), findsNothing);
      expect(find.textContaining('kbps'), findsNothing);

      // Escape closes Now Playing cleanly
      await tester.sendKeyEvent(LogicalKeyboardKey.escape);
      await tester.pumpAndSettle();
      expect(find.byTooltip('Toggle Queue'), findsOneWidget);
      expect(find.text('Audio Output Device'), findsOneWidget);
    },
  );

  testWidgets(
    'ProductionApp mobile (390x844) renders 4-tab bottom nav + mini-player and Fullscreen Now Playing with zero overflow',
    (WidgetTester tester) async {
      tester.view.physicalSize = const Size(390, 844);
      tester.view.devicePixelRatio = 1.0;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);

      final appState = AppState(
        uiMode: UiMode.real,
        credentialStore: signedInCredentialStore(),
        httpClient: _playerClient(),
        audioEngine: FakeAudioEngine(),
      );
      await tester.runAsync(() => appState.init());
      addTearDown(() => tester.runAsync(appState.dispose));

      await tester.pumpWidget(buildRootApp(appState));
      await tester.pumpAndSettle();

      // Navigation stays visible before playback.
      expect(find.byType(NavigationBar), findsOneWidget);
      expect(find.byKey(_slotKey), findsNothing);

      // Switch tabs on mobile
      await tester.tap(find.text('Downloads'));
      await tester.pumpAndSettle();
      expect(find.text('Total size'), findsOneWidget);
      expect(find.text('0 MB'), findsOneWidget);
      await tester.scrollUntilVisible(
        find.text('Offline Library'),
        200,
        scrollable: find
            .descendant(
              of: find.byType(ListView).first,
              matching: find.byType(Scrollable),
            )
            .first,
      );
      expect(find.text('Offline Library'), findsOneWidget);

      await tester.tap(find.text('Statistics'));
      await tester.pumpAndSettle();
      expect(find.text('7 Days'), findsOneWidget);
      expect(find.text('Total Time'), findsOneWidget);
      await tester.scrollUntilVisible(
        find.text('Daily Listening'),
        200,
        scrollable: find
            .descendant(
              of: find.byType(ListView).first,
              matching: find.byType(Scrollable),
            )
            .first,
      );
      expect(find.text('Daily Listening'), findsOneWidget);

      await tester.tap(find.text('Settings'));
      await tester.pumpAndSettle();
      expect(find.text('10-Band Equalizer'), findsOneWidget);

      await _startPlayer(tester, appState);
      // Tap Mini Player to open Fullscreen Now Playing
      await tester.tap(find.text('First song'));
      await tester.pumpAndSettle();
      expect(find.text('Player'), findsOneWidget);
      expect(find.text('Lyrics'), findsOneWidget);

      await tester.tap(find.text('Lyrics'));
      await tester.pumpAndSettle();
      expect(find.text(AppStrings.en.lyricsNotFound), findsOneWidget);

      await tester.tap(find.byTooltip('Close'));
      await tester.pumpAndSettle();
      expect(find.byType(NavigationBar), findsOneWidget);
    },
  );

  testWidgets(
    'Phase 7.4 NowPlayingScreen shows Song|Video toggle when hasVideo, switches to SyncedVideoViewport, and renders Resonance on/off cleanly across desktop & mobile without blocking pointer events',
    (WidgetTester tester) async {
      final mockHttp = MockClient((req) async {
        final path = req.url.path;
        if (path.endsWith('/player')) {
          final body = jsonDecode(req.body) as Map<String, dynamic>;
          final vid = body['videoId'] as String?;
          final hasVideo = vid == 'mv_track_01';
          return http.Response(
            jsonEncode({
              'playabilityStatus': {'status': 'OK'},
              'videoDetails': {
                'videoId': vid ?? 'mv_track_01',
                'title': hasVideo ? 'Video Track' : 'Audio Track',
                'author': 'Test Artist',
                'lengthSeconds': '210',
              },
              'streamingData': {
                'expiresInSeconds': '21540',
                'adaptiveFormats': [
                  {
                    'itag': 251,
                    'url': 'https://rr1.googlevideo.com/audio?itag=251',
                    'mimeType': 'audio/webm; codecs="opus"',
                    'bitrate': 130000,
                    'contentLength': '100000',
                  },
                  if (hasVideo)
                    {
                      'itag': 136,
                      'url': 'https://rr1.googlevideo.com/video?itag=136',
                      'mimeType': 'video/mp4; codecs="avc1.4d401f"',
                      'width': 1280,
                      'height': 720,
                      'bitrate': 900000,
                    }
                  else
                    {
                      'itag': 136,
                      'url': 'https://rr1.googlevideo.com/square?itag=136',
                      'mimeType': 'video/mp4; codecs="avc1.4d401f"',
                      'width': 720,
                      'height': 720,
                      'bitrate': 400000,
                    },
                ],
              },
            }),
            200,
          );
        }
        if (req.url.host == 'rr1.googlevideo.com') {
          return http.Response('', 206);
        }
        return http.Response('{}', 200);
      });

      final appState = AppState(
        uiMode: UiMode.real,
        credentialStore: InMemoryCredentialStore(),
        httpClient: mockHttp,
        audioEngine: FakeAudioEngine(),
      );
      await tester.runAsync(() => appState.init());
      addTearDown(() => tester.runAsync(appState.dispose));

      // Play a track WITH video stream
      await tester.runAsync(() async {
        await appState.queue.loadTracks(const [
          Track(
            videoId: 'mv_track_01',
            title: 'Video Track',
            artists: [ArtistRef(name: 'Test Artist')],
            duration: Duration(seconds: 210),
          ),
          Track(
            videoId: 'aud_only_02',
            title: 'Audio Track',
            artists: [ArtistRef(name: 'Test Artist')],
            duration: Duration(seconds: 180),
          ),
        ]);
        // Allow background mocked lyrics fetch to settle before entering fake-async pumpAndSettle.
        await Future<void>.delayed(const Duration(milliseconds: 30));
      });
      expect(appState.playback.hasVideo, isTrue);

      // 1. Desktop (1440x900) with Resonance ON
      tester.view.physicalSize = const Size(1440, 900);
      tester.view.devicePixelRatio = 1.0;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);

      await tester.pumpWidget(
        MaterialApp(
          home: NowPlayingScreen(
            appState: appState,
            strings: AppStrings.en,
            onClose: () {},
          ),
        ),
      );
      await tester.pumpAndSettle();

      expect(find.byType(ResonanceBackdrop), findsOneWidget);
      expect(
        find.byKey(const Key('now_playing_media_mode_pill')),
        findsOneWidget,
      );
      // Prewarmed behind Song artwork while NowPlaying is open (not presented yet).
      expect(find.byType(SyncedVideoViewport), findsOneWidget);
      expect(
        tester
            .widget<SyncedVideoViewport>(find.byType(SyncedVideoViewport))
            .isPresented,
        isFalse,
      );
      final prewarmedVideoState = tester.state(
        find.byType(SyncedVideoViewport),
      );

      // Move mouse over Resonance backdrop and tap Video -> non-blocking pointer + smooth instant handoff
      final gesture = await tester.createGesture(kind: PointerDeviceKind.mouse);
      await gesture.addPointer(location: const Offset(300, 300));
      await gesture.moveTo(const Offset(420, 360));
      await tester.pump();
      await gesture.removePointer();

      final songStageSize = tester.getSize(
        find.byKey(const Key('now_playing_media_stage')),
      );
      expect(songStageSize.width, closeTo(songStageSize.height, 2.0));

      await tester.tap(find.byKey(const Key('media_mode_video')));
      await tester.pumpAndSettle();
      expect(find.byType(SyncedVideoViewport), findsOneWidget);
      expect(
        tester
            .widget<SyncedVideoViewport>(find.byType(SyncedVideoViewport))
            .isPresented,
        isTrue,
      );
      // Same persistent SyncedVideoViewport State instance is revealed without teardown/reload.
      expect(
        tester.state(find.byType(SyncedVideoViewport)),
        same(prewarmedVideoState),
      );

      // Desktop Video stage expands wider in 16:9 than square cover mode
      final videoStageSize = tester.getSize(
        find.byKey(const Key('now_playing_media_stage')),
      );
      expect(videoStageSize.width, greaterThan(songStageSize.width));
      expect(
        videoStageSize.width / videoStageSize.height,
        closeTo(16.0 / 9.0, 0.05),
      );

      // Verify compact desktop 1100x720 in Video mode has zero overflow
      tester.view.physicalSize = const Size(1100, 720);
      await tester.pumpAndSettle();
      expect(find.byType(SyncedVideoViewport), findsOneWidget);

      // Restore 1440x900 and switch back to Song -> same viewport stays prewarmed behind cover art
      tester.view.physicalSize = const Size(1440, 900);
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const Key('media_mode_song')));
      await tester.pumpAndSettle();
      expect(find.byType(SyncedVideoViewport), findsOneWidget);
      expect(
        tester
            .widget<SyncedVideoViewport>(find.byType(SyncedVideoViewport))
            .isPresented,
        isFalse,
      );
      expect(
        tester.state(find.byType(SyncedVideoViewport)),
        same(prewarmedVideoState),
      );

      // Performance Mode disables background video prewarming in Song mode
      await tester.runAsync(() => appState.settings.setPerformanceMode(true));
      await tester.pumpAndSettle();
      expect(find.byType(SyncedVideoViewport), findsNothing);
      await tester.runAsync(() => appState.settings.setPerformanceMode(false));
      await tester.pumpAndSettle();
      expect(find.byType(SyncedVideoViewport), findsOneWidget);

      // Pointer events still reach right-column tabs cleanly; clutter pills stay hidden
      await tester.tap(find.text('LYRICS'));
      await tester.pumpAndSettle();
      expect(find.text('Live Lyrics'), findsNothing);
      expect(find.textContaining('LRCLIB'), findsNothing);

      // The inactive canvas keeps its resources and the lyrics tab mounted.
      final canvas = tester.state(find.byType(ResonanceBackdrop));
      final tabs = tester.element(find.text('LYRICS'));
      await tester.runAsync(() => appState.settings.setResonanceEnabled(false));
      await tester.pumpAndSettle();
      expect(tester.state(find.byType(ResonanceBackdrop)), same(canvas));
      expect((canvas as dynamic).debugCanTick, isFalse);
      expect(tester.element(find.text('LYRICS')), same(tabs));

      // 3. Switch to audio-only / square-cover ATV track -> Song|Video pill hides completely
      await tester.runAsync(() async {
        await appState.queue.jumpTo(1);
        // jumpTo(1) now switches instantly via advanceToPreloaded(); allow background lyrics fetch to settle.
        await Future<void>.delayed(const Duration(milliseconds: 30));
      });
      await tester.pumpAndSettle();
      expect(appState.playback.hasVideo, isFalse);
      expect(appState.playback.videoStreamUrl, isNull);
      expect(
        find.byKey(const Key('now_playing_media_mode_pill')),
        findsNothing,
      );
      expect(find.byType(SyncedVideoViewport), findsNothing);

      // 4. Mobile (390x844) with Resonance ON and video track -> zero overflow
      await tester.runAsync(() async {
        await appState.settings.setResonanceEnabled(true);
        await appState.queue.jumpTo(0);
      });
      tester.view.physicalSize = const Size(390, 844);
      await tester.pumpWidget(
        MaterialApp(
          home: NowPlayingScreen(
            appState: appState,
            strings: AppStrings.en,
            onClose: () {},
          ),
        ),
      );
      await tester.pumpAndSettle();
      expect(find.byType(ResonanceBackdrop), findsOneWidget);
      expect(
        find.byKey(const Key('now_playing_media_mode_pill')),
        findsOneWidget,
      );
    },
  );

  testWidgets(
    'PlaybackState.toggleMute restores exact previous volume and M shortcut ignores focused text inputs',
    (WidgetTester tester) async {
      tester.view.physicalSize = const Size(1440, 900);
      tester.view.devicePixelRatio = 1.0;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);

      final appState = AppState(
        uiMode: UiMode.real,
        credentialStore: signedInCredentialStore(),
        httpClient: MockClient((_) async => http.Response('{}', 200)),
        audioEngine: FakeAudioEngine(),
      );
      await tester.runAsync(() => appState.init());
      addTearDown(() => tester.runAsync(appState.dispose));

      // Direct PlaybackState.toggleMute() preserves exact previous volume
      await tester.runAsync(() => appState.playback.setVolume(0.62));
      expect(appState.playback.snapshot.volume, closeTo(0.62, 0.001));
      expect(appState.playback.isMuted, isFalse);

      await tester.runAsync(() => appState.playback.toggleMute());
      expect(appState.playback.snapshot.volume, closeTo(0.0, 0.001));
      expect(appState.playback.isMuted, isTrue);

      await tester.runAsync(() => appState.playback.toggleMute());
      expect(appState.playback.snapshot.volume, closeTo(0.62, 0.001));
      expect(appState.playback.isMuted, isFalse);

      // Mount ProductionApp: M key mutes & unmutes globally when no text input is focused
      await tester.pumpWidget(buildRootApp(appState));
      await tester.pumpAndSettle();

      await tester.sendKeyEvent(LogicalKeyboardKey.keyM);
      await tester.pumpAndSettle();
      expect(appState.playback.isMuted, isTrue);

      await tester.sendKeyEvent(LogicalKeyboardKey.keyM);
      await tester.pumpAndSettle();
      expect(appState.playback.isMuted, isFalse);
      expect(appState.playback.snapshot.volume, closeTo(0.62, 0.001));

      // Focus search TextField -> pressing M must NOT mute
      await tester.tap(find.byType(TextField).first);
      await tester.pumpAndSettle();
      await tester.sendKeyEvent(LogicalKeyboardKey.keyM);
      await tester.pumpAndSettle();
      expect(appState.playback.isMuted, isFalse);
      expect(appState.playback.snapshot.volume, closeTo(0.62, 0.001));
    },
  );

  testWidgets(
    'Phase 8.1 Elastic Spring Curtain expands/collapses NowPlayingScreen cleanly (unmounted when idle) and respects reducedMotion across desktop 1440x900 and mobile 390x844',
    (WidgetTester tester) async {
      final appState = AppState(
        uiMode: UiMode.real,
        credentialStore: signedInCredentialStore(),
        httpClient: _playerClient(),
        audioEngine: FakeAudioEngine(),
      );
      await tester.runAsync(() => appState.init());
      addTearDown(() => tester.runAsync(appState.dispose));

      // 1. Desktop 1440x900
      tester.view.physicalSize = const Size(1440, 900);
      tester.view.devicePixelRatio = 1.0;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);

      await tester.pumpWidget(buildRootApp(appState));
      await tester.pumpAndSettle();

      // Unmounted when collapsed/idle
      expect(find.byType(NowPlayingScreen), findsNothing);

      await _startPlayer(tester, appState);
      // Expand via Spring Curtain -> ResonanceBackdrop active, zero overflow
      await tester.tap(find.byTooltip('Fullscreen (Esc to close)'));
      await tester.pumpAndSettle();
      expect(find.byType(NowPlayingScreen), findsOneWidget);
      expect(find.byType(ResonanceBackdrop), findsOneWidget);

      // Collapse via Escape -> unmounts cleanly after settle
      await tester.sendKeyEvent(LogicalKeyboardKey.escape);
      await tester.pumpAndSettle();
      expect(find.byType(NowPlayingScreen), findsNothing);

      // 2. Enable Performance Mode (reducedMotion = true) -> disables Resonance & fades cleanly
      await tester.runAsync(() => appState.settings.setReducedMotion(true));
      await tester.pumpAndSettle();

      await tester.tap(find.byTooltip('Fullscreen (Esc to close)'));
      await tester.pumpAndSettle();
      expect(find.byType(NowPlayingScreen), findsOneWidget);
      expect(find.byType(ResonanceBackdrop), findsNothing);

      await tester.sendKeyEvent(LogicalKeyboardKey.escape);
      await tester.pumpAndSettle();
      expect(find.byType(NowPlayingScreen), findsNothing);

      // 3. Mobile 390x844 expand/collapse with zero overflow
      await tester.runAsync(() => appState.settings.setReducedMotion(false));
      tester.view.physicalSize = const Size(390, 844);
      await tester.pumpAndSettle();

      await tester.tap(find.text('First song'));
      await tester.pumpAndSettle();
      expect(find.byType(NowPlayingScreen), findsOneWidget);

      await tester.tap(find.byTooltip('Close'));
      await tester.pumpAndSettle();
      expect(find.byType(NowPlayingScreen), findsNothing);
    },
  );

  test('Phase 8.4j LibraryState starts with empty pinned list (VLLM not forced) and allows free pin/unpin + persistence on every playlist including VLLM', () async {
    final mockHttp = MockClient((req) async {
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
                            'gridRenderer': {
                              'items': [
                                {
                                  'musicTwoRowItemRenderer': {
                                    'title': {
                                      'runs': [
                                        {'text': 'Liked Music'},
                                      ],
                                    },
                                    'navigationEndpoint': {
                                      'browseEndpoint': {'browseId': 'VLLM'},
                                    },
                                  },
                                },
                                {
                                  'musicTwoRowItemRenderer': {
                                    'title': {
                                      'runs': [
                                        {'text': 'ders'},
                                      ],
                                    },
                                    'navigationEndpoint': {
                                      'browseEndpoint': {
                                        'browseId': 'VLPL_DERS',
                                      },
                                    },
                                  },
                                },
                                {
                                  'musicTwoRowItemRenderer': {
                                    'title': {
                                      'runs': [
                                        {'text': 'Night Drive'},
                                      ],
                                    },
                                    'navigationEndpoint': {
                                      'browseEndpoint': {
                                        'browseId': 'VLPL_NIGHT',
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
        headers: const {'content-type': 'application/json; charset=utf-8'},
      );
    });

    final store = InMemorySettingsStore();
    final cred = InMemoryCredentialStore();
    final client = InnerTubeClient(
      config: AppConfig(),
      auth: SapisidHashAuth(store: cred),
      credentialStore: cred,
      httpClient: mockHttp,
    );
    final browse = BrowseAdapter(client);

    final lib = LibraryState(browseAdapter: browse, settingsStore: store);
    await lib.refreshPlaylists();
    // Clean state: zero playlists pinned by default (including VLLM).
    expect(lib.pinnedSidebarPlaylists, isEmpty);
    expect(lib.isPinnedToSidebar('VLLM'), isFalse);
    expect(lib.isUserPinnedToSidebar('VLLM'), isFalse);
    expect(lib.orderedSidebarPlaylists.every((p) => !p.isPinned), isTrue);
    expect(lib.orderedSidebarPlaylists.map((p) => p.browseId).toList(), [
      'VLLM',
      'VLPL_DERS',
      'VLPL_NIGHT',
    ]);

    // Pin Night Drive AND an external discovered playlist -> pinned move to top, deduplicated
    final external = const LibraryPlaylist(
      browseId: 'VLPL_EXT',
      title: 'External Mix',
      subtitle: 'YouTube Music',
    );
    expect(await lib.togglePinSidebarPlaylist(lib.playlists[2]), isTrue);
    expect(await lib.togglePinSidebarPlaylist(external), isTrue);
    expect(lib.orderedSidebarPlaylists.map((p) => p.browseId).toList(), [
      'VLPL_NIGHT',
      'VLPL_EXT',
      'VLLM',
      'VLPL_DERS',
    ]);
    expect(lib.isPinnedToSidebar('VLLM'), isFalse);
    expect(lib.isUserPinnedToSidebar('VLPL_NIGHT'), isTrue);
    expect(lib.isUserPinnedToSidebar('VLPL_EXT'), isTrue);
    expect(lib.isUserPinnedToSidebar('VLPL_DERS'), isFalse);

    // Pin VLLM (Liked Music) -> moves into pinned list and persists
    expect(await lib.togglePinSidebarPlaylist(lib.playlists.first), isTrue);
    expect(lib.isPinnedToSidebar('VLLM'), isTrue);
    expect(lib.orderedSidebarPlaylists.map((p) => p.browseId).toList(), [
      'VLPL_NIGHT',
      'VLPL_EXT',
      'VLLM',
      'VLPL_DERS',
    ]);
    expect(
      lib.orderedSidebarPlaylists
          .firstWhere((p) => p.browseId == 'VLLM')
          .isPinned,
      isTrue,
    );

    // Reload from SettingsStore -> persisted pinned order (including VLLM) survives cleanly
    final lib2 = LibraryState(browseAdapter: browse, settingsStore: store);
    await lib2.restorePinnedSidebarPlaylists();
    await lib2.refreshPlaylists();
    expect(lib2.isPinnedToSidebar('VLLM'), isTrue);
    expect(lib2.orderedSidebarPlaylists.map((p) => p.browseId).toList(), [
      'VLPL_NIGHT',
      'VLPL_EXT',
      'VLLM',
      'VLPL_DERS',
    ]);

    // Unpin Night Drive and VLLM -> both return to unpinned tail and persist unpinned state
    expect(
      await lib2.togglePinSidebarPlaylist(lib2.orderedSidebarPlaylists[0]),
      isFalse,
    );
    expect(
      await lib2.togglePinSidebarPlaylist(
        lib2.orderedSidebarPlaylists.firstWhere((p) => p.browseId == 'VLLM'),
      ),
      isFalse,
    );
    expect(lib2.isPinnedToSidebar('VLLM'), isFalse);
    expect(lib2.orderedSidebarPlaylists.map((p) => p.browseId).toList(), [
      'VLPL_EXT',
      'VLLM',
      'VLPL_DERS',
      'VLPL_NIGHT',
    ]);
    expect(
      lib2.orderedSidebarPlaylists
          .firstWhere((p) => p.browseId == 'VLLM')
          .isPinned,
      isFalse,
    );

    // Reload again -> VLLM stays unpinned across restarts
    final lib3 = LibraryState(browseAdapter: browse, settingsStore: store);
    await lib3.restorePinnedSidebarPlaylists();
    await lib3.refreshPlaylists();
    expect(lib3.isPinnedToSidebar('VLLM'), isFalse);
    expect(lib3.orderedSidebarPlaylists.map((p) => p.browseId).toList(), [
      'VLPL_EXT',
      'VLLM',
      'VLPL_DERS',
      'VLPL_NIGHT',
    ]);
  });

  testWidgets(
    'Phase 8.2 sidebar hover Play button, pinned playlist icon, clutter badge removal, and zero-reflow synced lyrics',
    (WidgetTester tester) async {
      final db = await tester.runAsync(AppDatabase.openInMemory);
      addTearDown(() => tester.runAsync(db!.close));

      await tester.runAsync(() async {
        await LyricsCacheDao(db!).upsert(
          LyricsDocument(
            videoId: 'sync_lyr_01',
            source: LyricsSource.lrclib,
            originProvider: LyricsSource.lrclib,
            synced: true,
            lines: [
              LyricLine(
                timestampMs: 0,
                text:
                    'First line of the synced chorus that could wrap near edge',
              ),
              LyricLine(
                timestampMs: 12000,
                text:
                    'Second line of the synced verse staying completely stable',
              ),
            ],
            rawLrc: '[00:00.00]First line of the synced chorus that could wrap near edge\n[00:12.00]Second line of the synced verse staying completely stable',
          ),
        );
      });

      final mockHttp = MockClient((req) async {
        final body = req.body.isEmpty
            ? const <String, dynamic>{}
            : jsonDecode(req.body) as Map<String, dynamic>;
        if (req.url.path.contains('/youtubei/v1/browse')) {
          final bid = body['browseId']?.toString() ?? '';
          if (bid == 'VLPL_PINNED') {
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
                                      'videoId': 'sync_lyr_01',
                                    },
                                    'flexColumns': [
                                      {
                                        'musicResponsiveListItemFlexColumnRenderer':
                                            {
                                              'text': {
                                                'runs': [
                                                  {'text': 'Evening Star'},
                                                ],
                                              },
                                            },
                                      },
                                      {
                                        'musicResponsiveListItemFlexColumnRenderer':
                                            {
                                              'text': {
                                                'runs': [
                                                  {'text': 'Sample Artist'},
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
              headers: const {
                'content-type': 'application/json; charset=utf-8',
              },
            );
          }
        }
        if (req.url.path.contains('/youtubei/v1/player')) {
          return http.Response(
            jsonEncode({
              'playabilityStatus': {'status': 'OK'},
              'streamingData': {
                'expiresInSeconds': '3600',
                'adaptiveFormats': [
                  {
                    'itag': 251,
                    'url': 'https://rr1.googlevideo.com/videoplayback?itag=251',
                    'mimeType': 'audio/webm; codecs="opus"',
                    'bitrate': 129000,
                    'contentLength': '100000',
                  },
                ],
              },
            }),
            200,
            headers: const {'content-type': 'application/json; charset=utf-8'},
          );
        }
        return http.Response(
          '{}',
          200,
          headers: const {'content-type': 'application/json; charset=utf-8'},
        );
      });

      final engine = FakeAudioEngine();
      final appState = AppState(
        uiMode: UiMode.real,
        credentialStore: signedInCredentialStore(),
        settingsStore: InMemorySettingsStore(),
        httpClient: mockHttp,
        audioEngine: engine,
        database: db,
      );
      await tester.runAsync(() async {
        await appState.init();
        await appState.library.togglePinSidebarPlaylist(
          const LibraryPlaylist(
            browseId: 'VLPL_PINNED',
            title: 'Sabit Liste',
            subtitle: 'Sona',
          ),
          emitToastEvent: false,
        );
      });
      addTearDown(() => tester.runAsync(appState.dispose));

      tester.view.physicalSize = const Size(1440, 900);
      tester.view.devicePixelRatio = 1.0;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);

      await tester.pumpWidget(buildRootApp(appState));
      await tester.pumpAndSettle();

      // Pinned playlist appears in left sidebar with Phosphor push_pin icon
      expect(find.text('Sabit Liste'), findsOneWidget);
      expect(find.byIcon(SonaIcons.pinActive), findsOneWidget);

      // Hover over sidebar playlist tile -> circular Play button fades in & starts playback directly
      final gesture = await tester.createGesture(kind: PointerDeviceKind.mouse);
      await gesture.addPointer(location: Offset.zero);
      addTearDown(gesture.removePointer);
      await gesture.moveTo(tester.getCenter(find.text('Sabit Liste')));
      await tester.pumpAndSettle();

      final playBtn = find.byKey(const Key('sidebar_playlist_play_PL_PINNED'));
      expect(playBtn, findsOneWidget);
      expect(tester.getSize(playBtn), const Size(30, 30));
      // Trigger direct play in real async zone so sqflite_common_ffi isolate completes cleanly
      await tester.runAsync(
        () => appState.library.playPlaylistDirect(
          appState.library.orderedSidebarPlaylists.first,
        ),
      );
      await tester.pump(const Duration(milliseconds: 200));
      expect(appState.queue.snapshot.currentItem?.track.videoId, 'sync_lyr_01');

      // Queue drawer must NOT show removed Stream / kbps / Opus badges
      expect(find.text('Stream'), findsNothing);
      expect(find.textContaining('kbps'), findsNothing);
      expect(find.textContaining('Opus'), findsNothing);
      expect(find.byTooltip(AppStrings.en.tooltipLyrics), findsNothing);

      // Load synced lyrics for the active track & open NowPlayingScreen -> LYRICS
      await tester.runAsync(() async {
        await appState.lyrics.fetchForCurrentTrack(forceRefresh: false);
        engine.emitPosition(const Duration(seconds: 2));
        engine.emitDuration(const Duration(minutes: 4));
      });
      await tester.pump(const Duration(milliseconds: 200));

      await tester.pump(const Duration(milliseconds: 400));
      final seekBar = find.byType(InteractiveSeekBar);
      final seekRegion = find.descendant(
        of: seekBar,
        matching: find.byType(MouseRegion),
      );
      await gesture.moveTo(tester.getCenter(seekRegion));
      await tester.pump();
      expect(
        find.descendant(of: seekBar, matching: find.text('2:00')),
        findsOneWidget,
      );
      await gesture.moveTo(Offset.zero);
      await tester.pump();

      await tester.tap(find.byTooltip('Fullscreen (Esc to close)'));
      await tester.pump(const Duration(milliseconds: 380));
      await tester.tap(find.text('LYRICS'));
      await tester.pump(const Duration(milliseconds: 320));

      // Clutter pills must NOT be rendered
      expect(find.text('Live Lyrics'), findsNothing);
      expect(find.textContaining('LRCLIB'), findsNothing);
      expect(find.text('Stream'), findsNothing);
      expect(find.textContaining('kbps'), findsNothing);

      // Active vs inactive synced lyric lines must keep identical fontSize & fontWeight (zero reflow jump)
      final line0Finder = find.byKey(const Key('synced_lyric_line_0'));
      final line1Finder = find.byKey(const Key('synced_lyric_line_1'));
      expect(line0Finder, findsOneWidget);
      expect(line1Finder, findsOneWidget);

      final style0 = DefaultTextStyle.of(tester.element(line0Finder)).style;
      final style1 = DefaultTextStyle.of(tester.element(line1Finder)).style;
      expect(style0.fontSize, 20.0);
      expect(style1.fontSize, 20.0);
      expect(style0.fontWeight, FontWeight.w700);
      expect(style1.fontWeight, FontWeight.w700);
      expect(style0.color, Colors.white);
      expect(style1.color!.a, lessThan(0.5));
      expect(tester.takeException(), isNull);

      tester.view.physicalSize = const Size(390, 844);
      await tester.pumpAndSettle();
      expect(find.byTooltip(AppStrings.en.tooltipLyrics), findsNothing);
      expect(
        find.descendant(of: find.byType(NowPlayingScreen), matching: seekBar),
        findsOneWidget,
      );
      await tester.ensureVisible(seekRegion);
      await tester.pumpAndSettle();
      await gesture.moveTo(tester.getCenter(seekRegion));
      await tester.pump();
      expect(
        find.descendant(of: seekBar, matching: find.text('2:00')),
        findsOneWidget,
      );
      expect(tester.takeException(), isNull);
    },
  );

  test('Phase 8.4i computeVideoOpenStart, VideoSyncLockDecision handshake, and tightened post-lock computeVideoSyncDecision', () {
    // 0a. Real-time interpolated audio clock advances when playing and freezes when paused
    final t0 = DateTime(2026, 12, 11, 14, 0, 0);
    expect(
      computeInterpolatedAudioPosition(
        lastReportedPosition: const Duration(seconds: 10),
        lastReportedAt: t0,
        now: t0.add(const Duration(milliseconds: 350)),
        isPlaying: true,
        trackDuration: const Duration(seconds: 180),
      ),
      const Duration(milliseconds: 10350),
    );
    expect(
      computeInterpolatedAudioPosition(
        lastReportedPosition: const Duration(seconds: 10),
        lastReportedAt: t0,
        now: t0.add(const Duration(milliseconds: 350)),
        isPlaying: false,
        trackDuration: const Duration(seconds: 180),
      ),
      const Duration(seconds: 10),
    );

    // 0b. Native start offset calculation & mpv property formatting
    final midSongStart = computeVideoOpenStart(
      liveAudioPosition: const Duration(seconds: 45),
      isPlaying: true,
      trackDuration: const Duration(seconds: 210),
    );
    expect(midSongStart, const Duration(milliseconds: 45850));
    expect(formatMpvStartProperty(midSongStart), '+45.85');

    final pausedStart = computeVideoOpenStart(
      liveAudioPosition: const Duration(seconds: 45),
      isPlaying: false,
      trackDuration: const Duration(seconds: 210),
    );
    expect(pausedStart, const Duration(seconds: 45));
    expect(formatMpvStartProperty(pausedStart), '+45.00');

    final freshTrackStart = computeVideoOpenStart(
      liveAudioPosition: Duration.zero,
      isPlaying: false,
      trackDuration: const Duration(seconds: 210),
    );
    expect(freshTrackStart, Duration.zero);
    expect(formatMpvStartProperty(freshTrackStart), '0');

    final clampedNearEnd = computeVideoOpenStart(
      liveAudioPosition: const Duration(seconds: 209, milliseconds: 900),
      isPlaying: true,
      trackDuration: const Duration(seconds: 210),
    );
    expect(clampedNearEnd, const Duration(milliseconds: 209750));

    // 1. VideoSyncLockDecision — Case A: video ahead by +0.45s -> wait & release (~420ms)
    final lockAhead = computeVideoSyncLockDecision(
      liveAudioPosition: const Duration(seconds: 45),
      videoPosition: const Duration(milliseconds: 45450),
      isPlaying: true,
      preLockSeekAttempts: 0,
      trackDuration: const Duration(seconds: 210),
    );
    expect(lockAhead.action, VideoSyncLockAction.waitAndRelease);
    expect(lockAhead.waitDuration, const Duration(milliseconds: 420));
    expect(lockAhead.seekTarget, isNull);

    // 2. VideoSyncLockDecision — Case B: video already locked (-0.05s) -> playNow
    final lockTight = computeVideoSyncLockDecision(
      liveAudioPosition: const Duration(seconds: 45),
      videoPosition: const Duration(milliseconds: 44950),
      isPlaying: true,
      preLockSeekAttempts: 0,
      trackDuration: const Duration(seconds: 210),
    );
    expect(lockTight.action, VideoSyncLockAction.playNow);

    // 3. VideoSyncLockDecision — Case C: video behind (-0.80s) -> single seek-ahead retry (+700ms), capped at max 2
    final lockBehindRetry1 = computeVideoSyncLockDecision(
      liveAudioPosition: const Duration(seconds: 45),
      videoPosition: const Duration(milliseconds: 44200),
      isPlaying: true,
      preLockSeekAttempts: 0,
      trackDuration: const Duration(seconds: 210),
    );
    expect(lockBehindRetry1.action, VideoSyncLockAction.seekAheadAndRetry);
    expect(lockBehindRetry1.seekTarget, const Duration(milliseconds: 45700));

    final lockBehindRetry2 = computeVideoSyncLockDecision(
      liveAudioPosition: const Duration(seconds: 45),
      videoPosition: const Duration(milliseconds: 44200),
      isPlaying: true,
      preLockSeekAttempts: 1,
      trackDuration: const Duration(seconds: 210),
    );
    expect(lockBehindRetry2.action, VideoSyncLockAction.seekAheadAndRetry);

    final lockBehindCapped = computeVideoSyncLockDecision(
      liveAudioPosition: const Duration(seconds: 45),
      videoPosition: const Duration(milliseconds: 44200),
      isPlaying: true,
      preLockSeekAttempts: 2,
      trackDuration: const Duration(seconds: 210),
    );
    expect(lockBehindCapped.action, VideoSyncLockAction.playNow);

    // 4. VideoSyncLockDecision — Case D: audio paused -> seek once to exact frame and stay paused
    final lockPausedOff = computeVideoSyncLockDecision(
      liveAudioPosition: const Duration(seconds: 45),
      videoPosition: const Duration(seconds: 40),
      isPlaying: false,
      preLockSeekAttempts: 0,
      trackDuration: const Duration(seconds: 210),
    );
    expect(lockPausedOff.action, VideoSyncLockAction.holdPausedFrame);
    expect(lockPausedOff.seekTarget, const Duration(seconds: 45));

    final lockPausedExact = computeVideoSyncLockDecision(
      liveAudioPosition: const Duration(seconds: 45),
      videoPosition: const Duration(milliseconds: 45040),
      isPlaying: false,
      preLockSeekAttempts: 0,
      trackDuration: const Duration(seconds: 210),
    );
    expect(lockPausedExact.action, VideoSyncLockAction.holdPausedFrame);
    expect(lockPausedExact.seekTarget, isNull);

    // 5. Post-lock deadband (<= 120ms) -> hold 1.0x
    final deadband = computeVideoSyncDecision(
      audioPosition: const Duration(milliseconds: 10000),
      videoPosition: const Duration(milliseconds: 10110),
      previousAudioPosition: const Duration(milliseconds: 9900),
      currentRate: 1.0,
      isPlaying: true,
      isBuffering: false,
      timeSinceLastSeek: const Duration(seconds: 20),
    );
    expect(deadband.kind, VideoSyncActionKind.holdNormalRate);
    expect(deadband.rate, 1.0);

    // 6. Post-lock video ahead by 500ms -> proportional slow-down (1.0 - 0.5*0.22 = 0.89x)
    final ahead = computeVideoSyncDecision(
      audioPosition: const Duration(milliseconds: 10000),
      videoPosition: const Duration(milliseconds: 10500),
      previousAudioPosition: const Duration(milliseconds: 9900),
      currentRate: 1.0,
      isPlaying: true,
      isBuffering: false,
      timeSinceLastSeek: const Duration(seconds: 20),
    );
    expect(ahead.kind, VideoSyncActionKind.nudgeRate);
    expect(ahead.rate, closeTo(0.89, 0.005));
    expect(ahead.seekTarget, isNull);

    // 7. Post-lock video behind by 800ms -> proportional speed-up (1.0 + 0.8*0.22 = 1.176x)
    final behind = computeVideoSyncDecision(
      audioPosition: const Duration(milliseconds: 10800),
      videoPosition: const Duration(milliseconds: 10000),
      previousAudioPosition: const Duration(milliseconds: 10700),
      currentRate: 1.0,
      isPlaying: true,
      isBuffering: false,
      timeSinceLastSeek: const Duration(seconds: 20),
    );
    expect(behind.kind, VideoSyncActionKind.nudgeRate);
    expect(behind.rate, closeTo(1.176, 0.005));
    expect(behind.seekTarget, isNull);

    // 8. Post-lock video behind by 1200ms -> clamped to 1.20x (NO seek!)
    final behindClamped = computeVideoSyncDecision(
      audioPosition: const Duration(milliseconds: 11200),
      videoPosition: const Duration(milliseconds: 10000),
      previousAudioPosition: const Duration(milliseconds: 11100),
      currentRate: 1.0,
      isPlaying: true,
      isBuffering: false,
      timeSinceLastSeek: const Duration(seconds: 20),
    );
    expect(behindClamped.kind, VideoSyncActionKind.nudgeRate);
    expect(behindClamped.rate, closeTo(1.20, 0.005));
    expect(behindClamped.seekTarget, isNull);

    // 9. Settled inside deadband (<= 120ms) -> snaps back to 1.0x
    final settled = computeVideoSyncDecision(
      audioPosition: const Duration(milliseconds: 10000),
      videoPosition: const Duration(milliseconds: 10090),
      previousAudioPosition: const Duration(milliseconds: 9900),
      currentRate: 0.90,
      isPlaying: true,
      isBuffering: false,
      timeSinceLastSeek: const Duration(seconds: 20),
    );
    expect(settled.kind, VideoSyncActionKind.holdNormalRate);
    expect(settled.rate, 1.0);

    // 10. Buffering -> NEVER seek, hold 1.0x
    final buffering = computeVideoSyncDecision(
      audioPosition: const Duration(milliseconds: 15000),
      videoPosition: const Duration(milliseconds: 10000),
      previousAudioPosition: const Duration(milliseconds: 14900),
      currentRate: 1.0,
      isPlaying: true,
      isBuffering: true,
      timeSinceLastSeek: const Duration(seconds: 20),
    );
    expect(buffering.kind, VideoSyncActionKind.holdNormalRate);

    // 11. User scrub (> 1.5s abrupt jump in audioPosition) -> immediate exact resync (+650ms lead)
    final scrub = computeVideoSyncDecision(
      audioPosition: const Duration(seconds: 60),
      videoPosition: const Duration(seconds: 10),
      previousAudioPosition: const Duration(seconds: 10),
      currentRate: 1.0,
      isPlaying: true,
      isBuffering: false,
      timeSinceLastSeek: const Duration(seconds: 1),
    );
    expect(scrub.kind, VideoSyncActionKind.seek);
    expect(scrub.seekTarget, const Duration(milliseconds: 60650));

    // 12. Large drift (> 1.40s): clamps to 1.20x inside <4.5s cooldown,
    //     exact resync (+650ms) once >= 4.5s elapsed
    final cooldownBlocked = computeVideoSyncDecision(
      audioPosition: const Duration(seconds: 22),
      videoPosition: const Duration(seconds: 20),
      previousAudioPosition: const Duration(milliseconds: 21900),
      currentRate: 1.0,
      isPlaying: true,
      isBuffering: false,
      timeSinceLastSeek: const Duration(seconds: 2),
    );
    expect(cooldownBlocked.kind, VideoSyncActionKind.nudgeRate);
    expect(cooldownBlocked.rate, closeTo(1.20, 0.005));

    final hardSeek = computeVideoSyncDecision(
      audioPosition: const Duration(seconds: 22),
      videoPosition: const Duration(seconds: 20),
      previousAudioPosition: const Duration(milliseconds: 21900),
      currentRate: 1.0,
      isPlaying: true,
      isBuffering: false,
      timeSinceLastSeek: const Duration(milliseconds: 4600),
    );
    expect(hardSeek.kind, VideoSyncActionKind.seek);
    expect(hardSeek.seekTarget, const Duration(milliseconds: 22650));
  });

  testWidgets(
    'Phase 8.2e dual GPU backdrops: HomeScreen mounts Shore (hidden on reducedMotion/off), NowPlaying mounts Resonance, and both persist uTime across unmount/remount on 1440x900 & 390x844',
    (WidgetTester tester) async {
      addTearDown(ShoreBackdrop.resetPersistedStateForTest);
      addTearDown(ResonanceBackdrop.resetPersistedStateForTest);
      ShoreBackdrop.resetPersistedStateForTest();
      ResonanceBackdrop.resetPersistedStateForTest();
      ShoreBackdrop.seedPersistedStateForTest(simTime: 18.42);
      ResonanceBackdrop.seedPersistedStateForTest(simTime: 24.75);

      final appState = AppState(
        uiMode: UiMode.real,
        credentialStore: signedInCredentialStore(),
        httpClient: _playerClient(),
        audioEngine: FakeAudioEngine(),
      );
      await tester.runAsync(() => appState.init());
      addTearDown(() => tester.runAsync(appState.dispose));

      // 1. Desktop 1440x900: HomeScreen mounts ShoreBackdrop (NOT ResonanceBackdrop)
      tester.view.physicalSize = const Size(1440, 900);
      tester.view.devicePixelRatio = 1.0;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);

      await tester.pumpWidget(buildRootApp(appState));
      await tester.pumpAndSettle();
      expect(find.byType(ShoreBackdrop), findsOneWidget);
      expect(find.byType(ResonanceBackdrop), findsNothing);
      expect(ShoreBackdrop.persistedSimTime, closeTo(18.42, 0.001));
      expect(tester.takeException(), isNull);

      await _startPlayer(tester, appState);
      // Open NowPlayingScreen -> mounts ResonanceBackdrop & preserves phase across collapse/re-expand
      await tester.tap(find.byTooltip('Fullscreen (Esc to close)'));
      await tester.pumpAndSettle();
      expect(find.byType(ResonanceBackdrop), findsOneWidget);
      expect(ResonanceBackdrop.persistedSimTime, closeTo(24.75, 0.001));

      await tester.sendKeyEvent(LogicalKeyboardKey.escape);
      await tester.pumpAndSettle();
      expect(find.byType(ResonanceBackdrop), findsNothing);
      expect(ResonanceBackdrop.persistedSimTime, closeTo(24.75, 0.001));

      // Switch tab Home -> Explore -> Home -> Shore phase stays 18.42 (zero reset)
      await tester.tap(find.text('Explore'));
      await tester.pumpAndSettle();
      expect(find.byType(ShoreBackdrop), findsNothing);
      await tester.tap(find.text('Home'));
      await tester.pumpAndSettle();
      expect(find.byType(ShoreBackdrop), findsOneWidget);
      expect(ShoreBackdrop.persistedSimTime, closeTo(18.42, 0.001));

      // Toggling reducedMotion or heatwaveEnabled=false hides Shore on HomeScreen
      await tester.runAsync(() => appState.settings.setReducedMotion(true));
      await tester.pumpAndSettle();
      expect(find.byType(ShoreBackdrop), findsNothing);

      await tester.runAsync(() async {
        await appState.settings.setReducedMotion(false);
        await appState.settings.setResonanceEnabled(false);
      });
      await tester.pumpAndSettle();
      final dynamic disabled = tester.state(find.byType(ShoreBackdrop));
      expect(disabled.debugCanTick, isFalse);
      expect(disabled.shader, isNull);

      // 2. Mobile 390x844 with GPU backdrops enabled -> zero overflow
      await tester.runAsync(() => appState.settings.setResonanceEnabled(true));
      tester.view.physicalSize = const Size(390, 844);
      await tester.pumpAndSettle();
      expect(find.byType(ShoreBackdrop), findsOneWidget);
      expect(tester.takeException(), isNull);
    },
  );

  testWidgets(
    'Phase 8.2f beat & palette-reactive Shore on HomeScreen updates cleanly with zero platform errors and zero overflow on 1440x900 & 390x844',
    (WidgetTester tester) async {
      addTearDown(ShoreBackdrop.resetPersistedStateForTest);
      ShoreBackdrop.resetPersistedStateForTest();
      ShoreBackdrop.seedPersistedStateForTest(
        simTime: 9.25,
        horizonColor: const Color(0xFF1A3A5C),
        waveColor: const Color(0xFF3FA37A),
        crestColor: const Color(0xFFE8FFF4),
      );

      final fakeEngine = FakeAudioEngine();
      final appState = AppState(
        uiMode: UiMode.real,
        credentialStore: signedInCredentialStore(),
        httpClient: MockClient((_) async => http.Response('{}', 200)),
        audioEngine: fakeEngine,
      );
      await tester.runAsync(() => appState.init());
      addTearDown(() => tester.runAsync(appState.dispose));

      tester.view.physicalSize = const Size(1440, 900);
      tester.view.devicePixelRatio = 1.0;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);

      await tester.pumpWidget(buildRootApp(appState));
      await tester.pumpAndSettle();

      // HomeScreen mounts ShoreBackdrop with isPlaying == false initially
      final initialWaves = tester.widget<ShoreBackdrop>(
        find.byType(ShoreBackdrop),
      );
      expect(initialWaves.isPlaying, isFalse);
      expect(ShoreBackdrop.persistedSimTime, closeTo(9.25, 0.001));
      expect(tester.takeException(), isNull);

      // Simulate active playback + palette update -> zero MissingPluginException
      await tester.runAsync(() async {
        await fakeEngine.open(Uri.parse('https://example.invalid/audio.opus'));
        await fakeEngine.play();
      });
      await tester.pumpAndSettle();

      final playingWaves = tester.widget<ShoreBackdrop>(
        find.byType(ShoreBackdrop),
      );
      expect(playingWaves.isPlaying, isTrue);
      expect(tester.takeException(), isNull);

      // Mobile 390x844 with active beat-reactive backdrop -> zero overflow & clean dispose
      tester.view.physicalSize = const Size(390, 844);
      await tester.pumpAndSettle();
      expect(find.byType(ShoreBackdrop), findsOneWidget);
      expect(tester.takeException(), isNull);
    },
  );

  testWidgets(
    'Phase 8.3 DawnIntro runs intro -> radial reveal -> unmounts cleanly on 1440x900 & 390x844 and completes fast in reducedMotion',
    (WidgetTester tester) async {
      final appState = AppState(
        uiMode: UiMode.real,
        credentialStore: InMemoryCredentialStore(),
        httpClient: MockClient((_) async => http.Response('{}', 200)),
        audioEngine: FakeAudioEngine(),
      );
      await tester.runAsync(() => appState.init());
      addTearDown(() => tester.runAsync(appState.dispose));

      // 1. Desktop 1440x900: DawnIntro mounts over AppShell, then unmounts cleanly
      tester.view.physicalSize = const Size(1440, 900);
      tester.view.devicePixelRatio = 1.0;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);

      await tester.pumpWidget(
        ProductionApp(appState: appState, enableStartupSplash: true),
      );
      await tester.pump(const Duration(milliseconds: 100));
      expect(find.byType(DawnIntro), findsOneWidget);
      expect(tester.takeException(), isNull);

      // Still holding during 950ms intro showcase (at 600ms it has not unmounted)
      await tester.pump(const Duration(milliseconds: 500));
      expect(find.byType(DawnIntro), findsOneWidget);

      // Advance past minShowcaseDuration (950ms) + revealDuration (2000ms)
      await tester.pump(const Duration(milliseconds: 450));
      await tester.pumpAndSettle();
      expect(find.byType(DawnIntro), findsNothing);
      expect(tester.takeException(), isNull);

      // 2. Mobile 390x844 standalone DawnIntro lifecycle + onFinished callback
      tester.view.physicalSize = const Size(390, 844);
      var mobileFinished = false;
      await tester.pumpWidget(
        MaterialApp(
          home: DawnIntro(
            key: const ValueKey('mobile_splash'),
            isReady: true,
            reducedMotion: false,
            onFinished: () => mobileFinished = true,
          ),
        ),
      );
      await tester.pump(const Duration(milliseconds: 600));
      expect(mobileFinished, isFalse);
      expect(find.text('Sona'), findsOneWidget);

      await tester.pump(const Duration(milliseconds: 450));
      await tester.pumpAndSettle();
      expect(mobileFinished, isTrue);
      expect(tester.takeException(), isNull);

      // 3. reducedMotion == true completes quickly (~180ms) without shader errors
      var reducedFinished = false;
      await tester.pumpWidget(
        MaterialApp(
          home: DawnIntro(
            key: const ValueKey('reduced_splash'),
            isReady: true,
            reducedMotion: true,
            onFinished: () => reducedFinished = true,
          ),
        ),
      );
      await tester.pump(const Duration(milliseconds: 220));
      await tester.pumpAndSettle();
      expect(reducedFinished, isTrue);
      expect(tester.takeException(), isNull);
    },
  );

  testWidgets(
    'Visual effects pause on focus loss by default and stay live with opt-out',
    (tester) async {
      final binding = tester.binding;
      binding.handleAppLifecycleStateChanged(AppLifecycleState.resumed);
      addTearDown(
        () => binding.handleAppLifecycleStateChanged(AppLifecycleState.resumed),
      );
      addTearDown(ShoreBackdrop.resetPersistedStateForTest);
      addTearDown(ResonanceBackdrop.resetPersistedStateForTest);
      ShoreBackdrop.seedPersistedStateForTest(simTime: 12.5);
      ResonanceBackdrop.seedPersistedStateForTest(simTime: 34.0);

      Future<void> showEffects({bool pause = true, bool performance = false}) =>
          tester.pumpWidget(
            MaterialApp(
              home: VisualEffectsPreferences(
                performanceMode: performance,
                pauseAnimationsWhenUnfocused: pause,
                child: const Stack(
                  children: [
                    ShoreBackdrop(isPlaying: true, child: SizedBox.expand()),
                    ResonanceBackdrop(
                      palette: TrackPalette.fallback,
                      isPlaying: true,
                      child: SizedBox.expand(),
                    ),
                    PlayingBarsIndicator(color: Colors.white),
                  ],
                ),
              ),
            ),
          );

      await showEffects();
      final dynamic waves = tester.state(find.byType(ShoreBackdrop));
      final dynamic heat = tester.state(find.byType(ResonanceBackdrop));
      final dynamic bars = tester.state(find.byType(PlayingBarsIndicator));
      void expectMotion(bool enabled) {
        expect(waves.debugIsAppVisible, enabled);
        expect(heat.debugCanTick, enabled);
        expect(bars.debugIsAnimating, enabled);
      }

      expectMotion(true);
      await tester.pump(const Duration(milliseconds: 68));
      final double heldPhase = bars.debugPhase;
      expect(heldPhase, greaterThan(0));
      binding.handleAppLifecycleStateChanged(AppLifecycleState.inactive);
      await tester.pump(const Duration(milliseconds: 200));
      expectMotion(false);
      expect(bars.debugPhase, heldPhase);

      await showEffects(pause: false);
      expectMotion(true);
      await tester.pump(const Duration(milliseconds: 34));
      expect(bars.debugPhase, closeTo(heldPhase + 34 / 900, 0.0001));

      for (final state in [
        AppLifecycleState.hidden,
        AppLifecycleState.paused,
      ]) {
        final double previous = bars.debugPhase;
        binding.handleAppLifecycleStateChanged(state);
        await tester.pump(const Duration(milliseconds: 100));
        expectMotion(false);
        expect(bars.debugPhase, previous);
      }
      binding.handleAppLifecycleStateChanged(AppLifecycleState.resumed);
      await tester.pump();
      expectMotion(true);
      await showEffects(pause: false, performance: true);
      expect(bars.debugIsAnimating, isFalse);
      expect(ShoreBackdrop.persistedSimTime, 12.5);
      expect(ResonanceBackdrop.persistedSimTime, 34.0);
      expect(tester.takeException(), isNull);
    },
  );

  testWidgets(
    'Phase 8.3d unified 2000ms ThemeExtension crossfade + mid-transition shader retargeting with zero snap',
    (WidgetTester tester) async {
      // 1. ThemeExtension<AppPaletteColors>.lerp interpolates all palette roles
      const palA = TrackPalette(
        dominantArgb: 0xFF102030,
        vibrantArgb: 0xFFE5484D,
        mutedArgb: 0xFF556677,
        darkSurfaceArgb: 0xFF0A1018,
        onDarkSurfaceArgb: 0xFFF4F4F5,
        lightAccentArgb: 0xFFFF9999,
        onDarkContrastRatio: 12.0,
      );
      const palB = TrackPalette(
        dominantArgb: 0xFF205030,
        vibrantArgb: 0xFF3FA37A,
        mutedArgb: 0xFF447755,
        darkSurfaceArgb: 0xFF0A1810,
        onDarkSurfaceArgb: 0xFFFFFFFF,
        lightAccentArgb: 0xFF99FFCC,
        onDarkContrastRatio: 12.0,
      );
      const palC = TrackPalette(
        dominantArgb: 0xFF301060,
        vibrantArgb: 0xFF5227FF,
        mutedArgb: 0xFF664488,
        darkSurfaceArgb: 0xFF120B24,
        onDarkSurfaceArgb: 0xFFEDE8FF,
        lightAccentArgb: 0xFFC2B2FF,
        onDarkContrastRatio: 12.0,
      );

      final extA = AppPaletteColors.fromTrackPalette(palA);
      final extB = AppPaletteColors.fromTrackPalette(palB);
      final idle = AppPaletteColors.fromTrackPalette(TrackPalette.fallback);
      expect(
        extA.lerp(idle, 0.5).accent,
        Color.lerp(extA.accent, idle.accent, 0.5),
      );
      expect(extA.lerp(idle, 1).accent, const Color(0xFFF4F4F6));
      final midExt = extA.lerp(extB, 0.5);
      expect(midExt.accent, Color.lerp(extA.accent, extB.accent, 0.5));
      expect(midExt.dominant, Color.lerp(extA.dominant, extB.dominant, 0.5));
      expect(
        midExt.lightAccent,
        Color.lerp(extA.lightAccent, extB.lightAccent, 0.5),
      );

      // 2. MaterialApp uses 2000ms normally and 250ms in reducedMotion
      final appState = AppState(
        uiMode: UiMode.real,
        credentialStore: InMemoryCredentialStore(),
        httpClient: MockClient((_) async => http.Response('{}', 200)),
        audioEngine: FakeAudioEngine(),
      );
      await tester.runAsync(() => appState.init());
      addTearDown(() => tester.runAsync(appState.dispose));

      tester.view.physicalSize = const Size(1440, 900);
      tester.view.devicePixelRatio = 1.0;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);

      await tester.pumpWidget(buildRootApp(appState));
      await tester.pumpAndSettle();

      var matApp = tester.widget<MaterialApp>(find.byType(MaterialApp));
      expect(matApp.themeAnimationDuration, const Duration(milliseconds: 2000));
      expect(matApp.themeAnimationCurve, Curves.easeInOutCubic);

      await tester.runAsync(() => appState.settings.setReducedMotion(true));
      await tester.pumpAndSettle();
      matApp = tester.widget<MaterialApp>(find.byType(MaterialApp));
      expect(matApp.themeAnimationDuration, const Duration(milliseconds: 250));

      // 3. Mid-transition retargeting in ShoreBackdrop & ResonanceBackdrop
      addTearDown(ShoreBackdrop.resetPersistedStateForTest);
      addTearDown(ResonanceBackdrop.resetPersistedStateForTest);
      ShoreBackdrop.resetPersistedStateForTest();
      ResonanceBackdrop.resetPersistedStateForTest();

      Widget buildShaderPair(TrackPalette p) => MaterialApp(
        home: Stack(
          children: [
            ShoreBackdrop(
              palette: p,
              isPlaying: true,
              child: const SizedBox.expand(),
            ),
            ResonanceBackdrop(
              palette: p,
              isPlaying: true,
              child: const SizedBox.expand(),
            ),
          ],
        ),
      );

      await tester.pumpWidget(buildShaderPair(palA));
      await tester.pump();

      final dynamic waves = tester.state(find.byType(ShoreBackdrop));
      final dynamic heat = tester.state(find.byType(ResonanceBackdrop));
      expect(waves.debugColorLerpDuration, const Duration(milliseconds: 2000));
      expect(heat.debugColorLerpDuration, const Duration(milliseconds: 2000));

      // Switch Track A -> Track B, advance 1.0s (halfway through 2.0s crossfade)
      await tester.pumpWidget(buildShaderPair(palB));
      await tester.pump();
      waves.debugStepColorLerpForTest(1.0);
      heat.debugStepColorLerpForTest(1.0);

      final midWaveHorizon = waves.debugCurrentHorizonColor as Color;
      final midHeatVibrant = heat.debugCurrentVibrantColor as Color;
      expect(midWaveHorizon, isNot(equals(Color(palA.dominantArgb))));
      expect(midHeatVibrant, isNot(equals(Color(palA.vibrantArgb))));
      expect(midHeatVibrant, isNot(equals(Color(palB.vibrantArgb))));

      // Rapidly skip to Track C mid-transition -> fromColor MUST snapshot mid-blend (zero snap!)
      await tester.pumpWidget(buildShaderPair(palC));
      await tester.pump();
      expect(waves.debugFromHorizonColor, equals(midWaveHorizon));
      expect(heat.debugFromVibrantColor, equals(midHeatVibrant));
      expect(heat.debugTargetVibrantColor, equals(Color(palC.vibrantArgb)));

      // Complete remaining 2.0s transition -> arrives cleanly at Track C
      waves.debugStepColorLerpForTest(2.0);
      heat.debugStepColorLerpForTest(2.0);
      expect(heat.debugCurrentVibrantColor, equals(Color(palC.vibrantArgb)));
      expect(tester.takeException(), isNull);
    },
  );

  testWidgets(
    'Phase 8.4 mid-song synced lyrics auto-centers wrapped line 35/50 in viewport with zero reflow, and Video mode keeps Resonance animating without rebuilding SyncedVideoViewport on position ticks',
    (WidgetTester tester) async {
      final db = await tester.runAsync(AppDatabase.openInMemory);
      addTearDown(() => tester.runAsync(() => db!.close()));

      // Build 50 wrapped multi-line synced lyrics (every 3 seconds -> line 35 = 105s)
      final lrcLines = <LyricLine>[
        for (var i = 0; i < 50; i++)
          LyricLine(
            timestampMs: i * 3000,
            text:
                'Line $i — this is a deliberately long wrapped lyric phrase that spans two or three lines in the lyrics pane',
          ),
      ];
      final lrcRaw = lrcLines
          .map((l) {
            final totalSec = l.timestampMs ~/ 1000;
            final mm = (totalSec ~/ 60).toString().padLeft(2, '0');
            final ss = (totalSec % 60).toString().padLeft(2, '0');
            return '[$mm:$ss.00]${l.text}';
          })
          .join('\n');

      await tester.runAsync(() async {
        final dao = LyricsCacheDao(db!);
        await dao.upsert(
          LyricsDocument(
            videoId: 'vid_p84_01',
            source: LyricsSource.lrclib,
            synced: true,
            rawLrc: lrcRaw,
            lines: lrcLines,
            fetchedAtMs: DateTime.now().millisecondsSinceEpoch,
          ),
        );
      });

      final fakeEngine = FakeAudioEngine();
      final mockHttp = MockClient((req) async {
        if (req.url.path.endsWith('/player')) {
          return http.Response(
            jsonEncode({
              'playabilityStatus': {'status': 'OK'},
              'videoDetails': {
                'videoId': 'vid_p84_01',
                'title': 'Phase 8.4 Video Track',
                'lengthSeconds': '200',
                'musicVideoType': 'MUSIC_VIDEO_TYPE_OMV',
              },
              'streamingData': {
                'expiresInSeconds': '21600',
                'adaptiveFormats': [
                  {
                    'itag': 251,
                    'url': 'https://example.invalid/audio_p84.webm',
                    'mimeType': 'audio/webm; codecs="opus"',
                    'bitrate': 128000,
                  },
                  {
                    'itag': 136,
                    'url': 'https://example.invalid/video_p84_720p.mp4',
                    'mimeType': 'video/mp4; codecs="avc1.4d401f"',
                    'bitrate': 1500000,
                    'width': 1280,
                    'height': 720,
                  },
                ],
              },
            }),
            200,
          );
        }
        return http.Response('{}', 200);
      });

      final appState = AppState(
        uiMode: UiMode.real,
        database: db,
        credentialStore: InMemoryCredentialStore(),
        httpClient: mockHttp,
        audioEngine: fakeEngine,
      );
      await tester.runAsync(() => appState.init());
      addTearDown(() => tester.runAsync(appState.dispose));

      await tester.runAsync(() async {
        await appState.queue.loadTracks(const [
          Track(
            videoId: 'vid_p84_01',
            title: 'Phase 8.4 Video Track',
            artists: [ArtistRef(name: 'Test Band')],
            duration: Duration(seconds: 200),
          ),
        ]);
        // Jump mid-song to 105.0s -> active line 35!
        fakeEngine.emitPosition(const Duration(seconds: 105));
        await appState.lyrics.fetchForCurrentTrack();
      });
      expect(appState.lyrics.snapshot.activeLineIndex, 35);
      expect(appState.playback.hasVideo, isTrue);

      // 1. Desktop 1440x900: open NowPlayingScreen directly on LYRICS tab mid-song
      tester.view.physicalSize = const Size(1440, 900);
      tester.view.devicePixelRatio = 1.0;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);

      var videoBuildCount = 0;
      await tester.pumpWidget(
        MaterialApp(
          home: NowPlayingScreen(
            appState: appState,
            strings: AppStrings.en,
            initialTab: NowPlayingTab.lyrics,
            onClose: () {},
            onDebugVideoViewportBuild: () => videoBuildCount++,
          ),
        ),
      );
      await tester.pumpAndSettle();

      // Line 35 MUST be scrolled cleanly inside the SingleChildScrollView viewport!
      final scrollViewFinder = find.byType(SingleChildScrollView).last;
      final line35Finder = find.byKey(const Key('synced_lyric_line_35'));
      expect(line35Finder, findsOneWidget);
      final viewportRect = tester.getRect(scrollViewFinder);
      final line35Rect = tester.getRect(line35Finder);
      expect(
        viewportRect.overlaps(line35Rect),
        isTrue,
        reason:
            'Expected line 35 ($line35Rect) to be centered inside lyrics viewport ($viewportRect)',
      );

      // Measure inactive line 36 size, advance to line 36 -> identical layout size (zero reflow jump!)
      final line36Finder = find.byKey(const Key('synced_lyric_line_36'));
      final inactiveSize36 = tester.getSize(line36Finder);
      fakeEngine.emitPosition(const Duration(seconds: 108));
      await tester.pumpAndSettle();
      expect(appState.lyrics.snapshot.activeLineIndex, 36);
      final activeSize36 = tester.getSize(line36Finder);
      expect(activeSize36.width, closeTo(inactiveSize36.width, 0.5));
      expect(activeSize36.height, closeTo(inactiveSize36.height, 0.5));

      // 2. Switch to Video mode -> ResonanceBackdrop stays active (~30 FPS + WASAPI beat),
      //    and 15 PlaybackState position ticks do NOT rebuild SyncedVideoViewport!
      await tester.tap(find.byKey(const Key('media_mode_video')));
      await tester.pumpAndSettle();
      expect(find.byType(SyncedVideoViewport), findsOneWidget);
      final dynamic heatState = tester.state(find.byType(ResonanceBackdrop));
      expect(heatState.debugCanTick, isTrue);

      final buildsBeforeTicks = videoBuildCount;
      for (var step = 1; step <= 15; step++) {
        // Emit small 150ms position ticks (stays on line 36, no track/phase change)
        fakeEngine.emitPosition(Duration(milliseconds: 108000 + step * 100));
        await tester.pump();
      }
      expect(videoBuildCount, equals(buildsBeforeTicks));

      // Switch back to Song -> ResonanceBackdrop remains active cleanly
      await tester.tap(find.byKey(const Key('media_mode_song')));
      await tester.pumpAndSettle();
      expect(heatState.debugCanTick, isTrue);

      // 3. Mobile 390x844 layout check -> zero overflow
      tester.view.physicalSize = const Size(390, 844);
      await tester.pumpAndSettle();
      expect(tester.takeException(), isNull);
    },
  );

  testWidgets(
    'Phase 8.4b premature mid-track completed recovers in-place at 42s (no rewind to 0:00 or skip), normal end advances cleanly, and SyncedVideoViewport stays read-only',
    (WidgetTester tester) async {
      final fakeEngine = FakeAudioEngine();
      final mockHttp = MockClient((req) async {
        if (req.url.path.endsWith('/player')) {
          final body = jsonDecode(req.body) as Map<String, dynamic>;
          final vid = body['videoId'] as String? ?? 'trk_1';
          return http.Response(
            jsonEncode({
              'playabilityStatus': {'status': 'OK'},
              'videoDetails': {
                'videoId': vid,
                'title': 'Track $vid',
                'lengthSeconds': '190',
                'musicVideoType': 'MUSIC_VIDEO_TYPE_OMV',
              },
              'streamingData': {
                'expiresInSeconds': '21600',
                'adaptiveFormats': [
                  {
                    'itag': 251,
                    'url': 'https://example.invalid/audio_$vid.webm',
                    'mimeType': 'audio/webm; codecs="opus"',
                    'bitrate': 128000,
                  },
                  {
                    'itag': 136,
                    'url': 'https://example.invalid/video_$vid.mp4',
                    'mimeType': 'video/mp4; codecs="avc1.4d401f"',
                    'bitrate': 1500000,
                    'width': 1280,
                    'height': 720,
                  },
                ],
              },
            }),
            200,
          );
        }
        return http.Response('{}', 200);
      });

      final appState = AppState(
        uiMode: UiMode.real,
        credentialStore: InMemoryCredentialStore(),
        httpClient: mockHttp,
        audioEngine: fakeEngine,
      );
      await tester.runAsync(() => appState.init());
      addTearDown(() => tester.runAsync(appState.dispose));

      await tester.runAsync(() async {
        await appState.queue.loadTracks(const [
          Track(
            videoId: 'trk_1',
            title: 'First Track',
            artists: [ArtistRef(name: 'Band')],
            duration: Duration(seconds: 190),
          ),
          Track(
            videoId: 'trk_2',
            title: 'Second Track',
            artists: [ArtistRef(name: 'Band')],
            duration: Duration(seconds: 190),
          ),
        ]);
      });

      expect(appState.playback.snapshot.track?.videoId, 'trk_1');
      expect(fakeEngine.openedUris, hasLength(1));

      // Advance to 42s mid-track, mount SyncedVideoViewport -> read-only, zero audio mutation
      await tester.runAsync(() async {
        fakeEngine.emitPosition(const Duration(seconds: 42));
        await Future<void>.delayed(Duration.zero);
      });
      await tester.pumpWidget(
        MaterialApp(
          home: SyncedVideoViewport(
            videoUrl: 'https://example.invalid/video_trk_1.mp4',
            httpHeaders: const {},
            playbackState: appState.playback,
          ),
        ),
      );
      await tester.pump();
      expect(appState.playback.snapshot.track?.videoId, 'trk_1');
      expect(appState.playback.snapshot.position, const Duration(seconds: 42));
      expect(fakeEngine.seekPositions, isEmpty);
      expect(fakeEngine.pauseCalls, 0);

      // 1. Premature completed at 42s of 190s -> recovers in-place at 42s (NOT 0:00, NOT trk_2!)
      await tester.runAsync(() async {
        fakeEngine.emitCompleted();
        await Future<void>.delayed(const Duration(milliseconds: 50));
      });
      expect(appState.playback.snapshot.track?.videoId, 'trk_1');
      expect(appState.playback.snapshot.position, const Duration(seconds: 42));
      expect(fakeEngine.openedUris, hasLength(2));
      expect(fakeEngine.openStartPositions.last, const Duration(seconds: 42));

      // 2. Normal end-of-track completed at 188s (>= duration - 3s) -> advances cleanly to trk_2!
      await tester.runAsync(() async {
        fakeEngine.emitPosition(const Duration(seconds: 188));
        await Future<void>.delayed(Duration.zero);
        fakeEngine.emitCompleted();
        await Future<void>.delayed(const Duration(milliseconds: 50));
      });
      expect(appState.playback.snapshot.track?.videoId, 'trk_2');

      // Disposing SyncedVideoViewport must NEVER pause, stop, or rewind audio
      await tester.pumpWidget(const MaterialApp(home: SizedBox.shrink()));
      await tester.pump();
      expect(appState.playback.snapshot.track?.videoId, 'trk_2');
      expect(fakeEngine.pauseCalls, 0);
      expect(fakeEngine.stopCalls, 0);
      expect(tester.takeException(), isNull);
    },
  );

  testWidgets(
    'Phase 8.4f EQ drag performs 0 SQLite writes during preview, coalesces libmpv af updates, commits once on release, resets band on double-tap, and switches presets with zero overflow',
    (WidgetTester tester) async {
      final countingStore = _CountingSettingsStore();
      final fakeEngine = FakeAudioEngine();
      final appState = AppState(
        uiMode: UiMode.real,
        credentialStore: signedInCredentialStore(),
        settingsStore: countingStore,
        httpClient: MockClient((_) async => http.Response('{}', 200)),
        audioEngine: fakeEngine,
      );
      await tester.runAsync(() => appState.init());
      addTearDown(() => tester.runAsync(appState.dispose));

      final initialSaves = countingStore.saveCalls;
      final initialAfCalls = fakeEngine.appliedFilters.length;
      var settingsNotifications = 0;
      void onSettings() => settingsNotifications++;
      appState.settings.addListener(onSettings);
      addTearDown(() => appState.settings.removeListener(onSettings));

      // 1. Rapid previewBandGain ticks -> 0 store writes, 0 SettingsState broadcasts, coalesced af
      for (var step = 1; step <= 20; step++) {
        appState.settings.previewBandGain(0, step * 0.3);
      }
      expect(countingStore.saveCalls, initialSaves);
      expect(settingsNotifications, 0);
      // Only 1 leading-edge af update fired so far (not 20!)
      expect(
        fakeEngine.appliedFilters.length - initialAfCalls,
        lessThanOrEqualTo(2),
      );

      // Commit final bands -> exactly 1 store write + immediate final af apply
      await tester.runAsync(
        () => appState.settings.commitEqualizer(appState.settings.equalizer),
      );
      expect(countingStore.saveCalls, initialSaves + 1);
      expect(fakeEngine.appliedFilters.last, contains('g=6'));

      // 2. Widget test on SettingsScreen (1440x900 desktop)
      tester.view.physicalSize = const Size(1440, 900);
      tester.view.devicePixelRatio = 1.0;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);

      await tester.pumpWidget(buildRootApp(appState));
      await tester.pumpAndSettle();

      // Open Settings tab
      await tester.tap(find.text('Settings'));
      await tester.pumpAndSettle();
      expect(find.byKey(const Key('eq_band_slider_0')), findsOneWidget);

      final savesBeforeDrag = countingStore.saveCalls;
      final sliderCenter = tester.getCenter(
        find.byKey(const Key('eq_band_slider_0')),
      );
      final gesture = await tester.startGesture(sliderCenter);
      await gesture.moveBy(const Offset(0, -30));
      await tester.pump();
      await gesture.moveBy(const Offset(0, -25));
      await tester.pump();
      // During active drag: ZERO store writes!
      expect(countingStore.saveCalls, savesBeforeDrag);

      await gesture.up();
      await tester.pumpAndSettle();
      // On drag release (onChangeEnd): exactly 1 store write!
      expect(countingStore.saveCalls, savesBeforeDrag + 1);

      // Double-tap readout 0 -> snaps band 0 back to 0 dB and commits cleanly
      final readout0 = find.byKey(const Key('eq_band_readout_0'));
      final readoutCenter = tester.getCenter(readout0);
      await tester.tapAt(readoutCenter);
      await tester.pump(const Duration(milliseconds: 50));
      await tester.tapAt(readoutCenter);
      await tester.pumpAndSettle();
      expect(appState.settings.equalizer.bandGainsDb[0], closeTo(0.0, 0.01));
      expect(
        find.descendant(of: readout0, matching: find.text('0')),
        findsNothing,
      );
      expect((tester.widget<Text>(readout0)).data, '0');

      // Tap preset chip ('Bass Boost' in English) -> updates band 0 to +5
      await tester.tap(find.text('Bass Boost'));
      await tester.pumpAndSettle();
      expect(appState.settings.equalizer.presetName, 'Bass Boost');
      expect(appState.settings.equalizer.bandGainsDb[0], closeTo(5.0, 0.01));

      // 3. Mobile 390x844 SettingsScreen EQ layout -> zero overflow
      tester.view.physicalSize = const Size(390, 844);
      await tester.pumpAndSettle();
      expect(tester.takeException(), isNull);
    },
  );

  testWidgets(
    'Phase 8.4h Windows AccessibilityBridge regression: zero showing OverlayPortals at startup/Settings and clean DawnIntro semantics unmount',
    (WidgetTester tester) async {
      final semanticsHandle = tester.ensureSemantics();
      try {
        final appState = AppState(
          uiMode: UiMode.real,
          credentialStore: signedInCredentialStore(),
          httpClient: MockClient((_) async => http.Response('{}', 200)),
          audioEngine: FakeAudioEngine(),
        );
        await tester.runAsync(() => appState.init());
        addTearDown(() => tester.runAsync(appState.dispose));

        tester.view.physicalSize = const Size(1440, 900);
        tester.view.devicePixelRatio = 1.0;
        addTearDown(tester.view.resetPhysicalSize);
        addTearDown(tester.view.resetDevicePixelRatio);

        await tester.pumpWidget(
          ProductionApp(appState: appState, enableStartupSplash: true),
        );
        await tester.pump(const Duration(milliseconds: 50));

        // 1. DawnIntro must isolate its transient overlay with ExcludeSemantics.
        expect(find.byType(DawnIntro), findsOneWidget);
        expect(
          find.descendant(
            of: find.byType(DawnIntro),
            matching: find.byType(ExcludeSemantics),
          ),
          findsWidgets,
        );

        // 2. Zero OverlayPortals may be showing at startup (prevents Flutter 3.50.2
        //    Windows AccessibilityBridge AXTree traversal-graft corruption).
        int countShowingOverlayPortals() {
          var showing = 0;
          for (final el in find.byType(OverlayPortal).evaluate()) {
            final portal = el.widget as OverlayPortal;
            if (portal.controller.isShowing) {
              showing++;
            }
          }
          return showing;
        }

        expect(countShowingOverlayPortals(), 0);
        expect(tester.takeException(), isNull);

        // 3. Complete intro hold + 2000ms radial reveal + post-frame unmount cleanly.
        await tester.pump(const Duration(milliseconds: 1000));
        await tester.pump(const Duration(milliseconds: 2200));
        await tester.pumpAndSettle();
        expect(find.byType(DawnIntro), findsNothing);
        expect(countShowingOverlayPortals(), 0);
        expect(tester.takeException(), isNull);

        // 4. Open Settings (10-band EQ sliders) -> still zero showing OverlayPortals.
        await tester.tap(find.text(AppStrings.en.navSettings).first);
        await tester.pumpAndSettle();
        expect(find.byKey(const Key('eq_band_slider_0')), findsOneWidget);
        expect(countShowingOverlayPortals(), 0);
        expect(tester.takeException(), isNull);
      } finally {
        semanticsHandle.dispose();
      }
    },
  );

  testWidgets(
    'YouTube playlist lifecycle with cancellation and confirmed removal',
    (tester) async {
      tester.view.physicalSize = const Size(1440, 900);
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);
      final operations = <String>[];
      final app = AppState(
        uiMode: UiMode.real,
        credentialStore: InMemoryCredentialStore(),
        settingsStore: InMemorySettingsStore(),
        audioEngine: FakeAudioEngine(),
        httpClient: MockClient((req) async {
          final path = req.url.path;
          if (path.endsWith('playlist/create')) {
            operations.add('create');
            return http.Response('{"playlistId":"PLtest"}', 200);
          }
          if (path.endsWith('edit_playlist') ||
              path.endsWith('playlist/delete')) {
            operations.add(path.endsWith('delete') ? 'delete' : 'edit');
            return http.Response('{"status":"STATUS_SUCCEEDED"}', 200);
          }
          return http.Response('{}', 200);
        }),
      );
      await tester.runAsync(() async {
        await app.init();
        await app.settings.importCookieHeader(
          'SAPISID=test_cookie; SID=test_sid',
        );
        await app.settings.setPerformanceMode(true);
      });
      addTearDown(() => tester.runAsync(app.dispose));
      await tester.pumpWidget(buildRootApp(app));
      await tester.pumpAndSettle();
      await tester.tap(find.text(AppStrings.en.newPlaylist).first);
      await tester.pumpAndSettle();
      Future<void> submit(String title) async {
        await tester.enterText(
          find.byKey(const ValueKey('playlist-edit-title')),
          title,
        );
        await tester.pump();
        await tester.tap(find.byKey(const ValueKey('playlist-edit-submit')));
        await tester.pumpAndSettle();
      }

      await submit('Road');
      expect(app.library.activePlaylist?.title, 'Road');
      await tester.tap(find.byKey(const ValueKey('yt-edit-playlist')));
      await tester.pumpAndSettle();
      await submit('Trip');
      expect(app.library.activePlaylist?.title, 'Trip');
      final remove = find.byKey(const ValueKey('yt-delete-playlist'));
      await tester.tap(remove);
      await tester.pumpAndSettle();
      await tester.tap(find.text(AppStrings.en.cancel).last);
      await tester.pumpAndSettle();
      expect(operations, ['create', 'edit']);
      await tester.tap(remove);
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const ValueKey('playlist-confirm-delete')));
      await tester.pumpAndSettle();
      expect(operations, ['create', 'edit', 'delete']);
      expect(app.library.activePlaylist, isNull);
      expect(app.library.playlists, isEmpty);
    },
  );

  testWidgets(
    'Phase 8.4j Liked Music renders unpinned by default and supports right-click Pin/Unpin in sidebar on 1440x900 & 390x844',
    (WidgetTester tester) async {
      final mockHttp = MockClient((req) async {
        final path = req.url.path;
        if (path.endsWith('/browse')) {
          final body = jsonDecode(req.body) as Map<String, dynamic>;
          if (body['browseId'] == 'FEmusic_liked_playlists') {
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
                                  'gridRenderer': {
                                    'items': [
                                      {
                                        'musicTwoRowItemRenderer': {
                                          'title': {
                                            'runs': [
                                              {'text': '2026 Recap'},
                                            ],
                                          },
                                          'navigationEndpoint': {
                                            'browseEndpoint': {
                                              'browseId': 'VLPL_RECAP',
                                            },
                                          },
                                        },
                                      },
                                      {
                                        'musicTwoRowItemRenderer': {
                                          'title': {
                                            'runs': [
                                              {'text': 'Liked Music'},
                                            ],
                                          },
                                          'navigationEndpoint': {
                                            'browseEndpoint': {
                                              'browseId': 'VLLM',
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
              headers: const {
                'content-type': 'application/json; charset=utf-8',
              },
            );
          }
        }
        return http.Response(
          '{}',
          200,
          headers: const {'content-type': 'application/json; charset=utf-8'},
        );
      });

      final appState = AppState(
        uiMode: UiMode.real,
        credentialStore: signedInCredentialStore(),
        settingsStore: InMemorySettingsStore(),
        httpClient: mockHttp,
        audioEngine: FakeAudioEngine(),
      );
      await tester.runAsync(() async {
        await appState.init();
        await appState.library.refreshPlaylists();
      });
      addTearDown(() => tester.runAsync(appState.dispose));

      tester.view.physicalSize = const Size(1440, 900);
      tester.view.devicePixelRatio = 1.0;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);

      await tester.pumpWidget(buildRootApp(appState));
      await tester.pumpAndSettle();

      // Default: Liked Music is NOT pinned -> 0 push_pin icons
      expect(find.text(AppStrings.en.likedMusicTitle), findsOneWidget);
      expect(find.byIcon(SonaIcons.pinActive), findsNothing);
      expect(appState.library.isPinnedToSidebar('VLLM'), isFalse);

      // Right-click Liked Music -> Pin to sidebar
      await tester.tap(
        find.text(AppStrings.en.likedMusicTitle),
        buttons: kSecondaryMouseButton,
      );
      await tester.pumpAndSettle();
      expect(find.text(AppStrings.en.actionPinToSidebar), findsOneWidget);
      await tester.tap(find.text(AppStrings.en.actionPinToSidebar));
      await tester.pumpAndSettle();

      expect(appState.library.isPinnedToSidebar('VLLM'), isTrue);
      expect(appState.library.orderedSidebarPlaylists.first.browseId, 'VLLM');
      expect(find.byIcon(SonaIcons.pinActive), findsOneWidget);

      // Right-click Liked Music again -> Unpin from sidebar
      await tester.tap(
        find.text(AppStrings.en.likedMusicTitle),
        buttons: kSecondaryMouseButton,
      );
      await tester.pumpAndSettle();
      expect(find.text(AppStrings.en.actionUnpinFromSidebar), findsOneWidget);
      await tester.tap(find.text(AppStrings.en.actionUnpinFromSidebar));
      await tester.pumpAndSettle();

      expect(appState.library.isPinnedToSidebar('VLLM'), isFalse);
      expect(find.byIcon(SonaIcons.pinActive), findsNothing);
      expect(tester.takeException(), isNull);

      // Mobile 390x844 layout check -> zero overflow
      tester.view.physicalSize = const Size(390, 844);
      await tester.pumpAndSettle();
      expect(tester.takeException(), isNull);
    },
  );

  testWidgets(
    'Phase 8.5 applies bundled Inter font family, Phosphor SonaIcons, and refined obsidian surfaces with zero overflow on 1440x900 & 390x844',
    (WidgetTester tester) async {
      final appState = AppState(
        uiMode: UiMode.real,
        credentialStore: signedInCredentialStore(),
        settingsStore: InMemorySettingsStore(),
        httpClient: _playerClient(),
        audioEngine: FakeAudioEngine(),
      );
      await tester.runAsync(() => appState.init());
      addTearDown(() => tester.runAsync(appState.dispose));

      tester.view.physicalSize = const Size(1440, 900);
      tester.view.devicePixelRatio = 1.0;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);

      await tester.pumpWidget(buildRootApp(appState));
      await tester.pumpAndSettle();

      // Bundled Inter font family applied across ThemeData
      final theme = Theme.of(tester.element(find.byType(Scaffold).first));
      expect(theme.textTheme.bodyMedium?.fontFamily, AppTheme.fontFamily);
      expect(theme.textTheme.headlineMedium?.fontFamily, 'Inter');
      expect(AppColors.textPrimary, const Color(0xFFF4F4F6));

      await _startPlayer(tester, appState);
      // Phosphor icons active in sidebar & player bar
      expect(find.byIcon(SonaIcons.homeActive), findsOneWidget);
      expect(find.byIcon(SonaIcons.explore), findsWidgets);
      expect(find.byIcon(SonaIcons.library), findsOneWidget);
      expect(find.byIcon(SonaIcons.search), findsOneWidget);
      expect(find.byIcon(SonaIcons.pause), findsOneWidget);
      expect(tester.takeException(), isNull);

      // Mobile 390x844 layout -> zero overflow
      tester.view.physicalSize = const Size(390, 844);
      await tester.pumpAndSettle();
      expect(find.byIcon(SonaIcons.homeActive), findsOneWidget);
      expect(tester.takeException(), isNull);
    },
  );

  for (final size in [const Size(1440, 900), const Size(390, 844)]) {
    testWidgets(
      'Phase 9.5 Analytics shows per-account listening breakdown ONLY for 2+ accounts at $size',
      (tester) async {
        tester.view.devicePixelRatio = 1;
        tester.view.physicalSize = size;
        addTearDown(tester.view.resetDevicePixelRatio);
        addTearDown(tester.view.resetPhysicalSize);

        final client = MockClient((_) async => http.Response('{}', 200));
        addTearDown(client.close);
        final app = AppState(
          uiMode: UiMode.real,
          config: AppConfig(bootstrapVisitorData: false),
          httpClient: client,
          audioEngine: FakeAudioEngine(),
        );
        await tester.runAsync(app.init);
        addTearDown(() => tester.runAsync(app.dispose));
        await tester.runAsync(() => app.settings.setPerformanceMode(true));

        await tester.pumpWidget(
          MaterialApp(
            theme: AppTheme.buildDarkTheme(TrackPalette.fallback),
            home: Scaffold(
              body: AnalyticsScreen(appState: app, strings: AppStrings.en),
            ),
          ),
        );
        await tester.pump();
        await tester.runAsync(
          () => Future<void>.delayed(const Duration(milliseconds: 50)),
        );
        await tester.pumpAndSettle();

        // 0 accounts (anonymous): section must NOT be rendered at all.
        expect(
          find.byKey(const ValueKey('analytics-per-account-breakdown')),
          findsNothing,
        );
        expect(find.text('Listening by account'), findsNothing);
        expect(tester.takeException(), isNull);

        // 1 account: section must STILL NOT be rendered.
        await tester.runAsync(() async {
          await app.settings.addAccount(
            SavedAccount(
              id: 'acc_primary',
              displayName: 'Sam',
              handleOrEmail: '@sam',
              authCredentials: 'SAPISID=primary',
              addedAt: DateTime.utc(2026),
            ),
          );
          await app.analytics.recordAccountListening(
            'acc_primary',
            const Duration(hours: 12, minutes: 25),
          );
        });
        await tester.pump();
        await tester.pump(const Duration(milliseconds: 200));
        expect(
          find.byKey(const ValueKey('analytics-per-account-breakdown')),
          findsNothing,
        );
        expect(find.text('Listening by account'), findsNothing);
        expect(tester.takeException(), isNull);

        // 2 accounts: section IS rendered with both accounts ordered by duration.
        await tester.runAsync(() async {
          await app.settings.addAccount(
            SavedAccount(
              id: 'acc_work',
              displayName: 'Studio',
              handleOrEmail: '@studio',
              authCredentials: 'SAPISID=work',
              addedAt: DateTime.utc(2026),
            ),
          );
          await app.analytics.recordAccountListening(
            'acc_work',
            const Duration(minutes: 24),
          );
        });
        await tester.pump();
        await tester.pump(const Duration(milliseconds: 200));

        expect(
          find.byKey(const ValueKey('analytics-per-account-breakdown')),
          findsOneWidget,
        );
        expect(find.text('Listening by account'), findsOneWidget);
        expect(find.text('Sam'), findsOneWidget);
        expect(find.text('Studio'), findsOneWidget);
        expect(find.text('12h 25m'), findsOneWidget);
        expect(find.text('24m'), findsOneWidget);
        expect(find.text('Active'), findsOneWidget);

        // Descending duration order: Sam (12h 25m) appears above Studio (24m).
        final samY = tester
            .getTopLeft(
              find.byKey(const ValueKey('analytics-account-row-acc_primary')),
            )
            .dy;
        final studioY = tester
            .getTopLeft(
              find.byKey(const ValueKey('analytics-account-row-acc_work')),
            )
            .dy;
        expect(samY, lessThan(studioY));
        expect(tester.takeException(), isNull);
      },
    );
  }

  for (final size in [const Size(1440, 900), const Size(390, 844)]) {
    testWidgets(
      'Phase 9.6 Search All renders spell correction, Top Result, inline mixed rows, and all category shelves at $size',
      (tester) async {
        tester.view.devicePixelRatio = 1;
        tester.view.physicalSize = size;
        addTearDown(tester.view.resetDevicePixelRatio);
        addTearDown(tester.view.resetPhysicalSize);

        final client = MockClient((request) async {
          if (request.url.path.endsWith('/search')) {
            return http.Response(
              jsonEncode({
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
                                              {'text': 'aurora'},
                                            ],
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
                                        },
                                      },
                                    ],
                                  },
                                },
                                {
                                  'musicCardShelfRenderer': {
                                    'title': {
                                      'runs': [
                                        {
                                          'text': 'River North - Supernova',
                                          'navigationEndpoint': {
                                            'watchEndpoint': {
                                              'videoId': 'hero_aurora',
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
                                    'subtitle': {
                                      'runs': [
                                        {'text': 'Video • River North • 3:45'},
                                      ],
                                    },
                                    'contents': [
                                      {
                                        'musicResponsiveListItemRenderer': {
                                          'playlistItemData': {
                                            'videoId': 'inline_song_1',
                                          },
                                          'flexColumns': [
                                            {
                                              'musicResponsiveListItemFlexColumnRenderer': {
                                                'text': {
                                                  'runs': [
                                                    {
                                                      'text':
                                                          'Supernova (Studio)',
                                                      'navigationEndpoint': {
                                                        'watchEndpoint': {
                                                          'videoId':
                                                              'inline_song_1',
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
                                              'musicResponsiveListItemFlexColumnRenderer':
                                                  {
                                                    'text': {
                                                      'runs': [
                                                        {
                                                          'text': 'Song • River North • 3:42',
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
                                  'itemSectionRenderer': {
                                    'contents': [
                                      {
                                        'musicResponsiveListItemRenderer': {
                                          'playlistItemData': {
                                            'videoId': 'inline_vid_2',
                                          },
                                          'flexColumns': [
                                            {
                                              'musicResponsiveListItemFlexColumnRenderer': {
                                                'text': {
                                                  'runs': [
                                                    {
                                                      'text': 'Aurora Live',
                                                      'navigationEndpoint': {
                                                        'watchEndpoint': {
                                                          'videoId':
                                                              'inline_vid_2',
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
                                              'musicResponsiveListItemFlexColumnRenderer':
                                                  {
                                                    'text': {
                                                      'runs': [
                                                        {
                                                          'text': 'Video • BARISMANCO-TV • 4:02',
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
                                        {'text': 'Songs'},
                                      ],
                                    },
                                    'contents': [
                                      {
                                        'musicResponsiveListItemRenderer': {
                                          'playlistItemData': {
                                            'videoId': 'shelf_song_3',
                                          },
                                          'flexColumns': [
                                            {
                                              'musicResponsiveListItemFlexColumnRenderer':
                                                  {
                                                    'text': {
                                                      'runs': [
                                                        {'text': 'Nightfall'},
                                                      ],
                                                    },
                                                  },
                                            },
                                            {
                                              'musicResponsiveListItemFlexColumnRenderer':
                                                  {
                                                    'text': {
                                                      'runs': [
                                                        {
                                                          'text':
                                                              'Gazapizm • 3:15',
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
              headers: {'content-type': 'application/json; charset=utf-8'},
            );
          }
          return http.Response('{}', 200);
        });
        addTearDown(client.close);

        final app = AppState(
          uiMode: UiMode.real,
          config: AppConfig(bootstrapVisitorData: false),
          httpClient: client,
          audioEngine: FakeAudioEngine(),
        );
        await tester.runAsync(app.init);
        addTearDown(() => tester.runAsync(app.dispose));
        await tester.runAsync(
          () => app.search.search('aurra', filter: SearchFilter.all),
        );

        await tester.pumpWidget(
          MaterialApp(
            theme: AppTheme.buildDarkTheme(TrackPalette.fallback),
            home: Scaffold(
              body: SearchScreen(
                appState: app,
                strings: AppStrings.en,
                onSelectRecentQuery: (_) {},
              ),
            ),
          ),
        );
        await tester.pumpAndSettle();

        expect(
          find.byKey(const ValueKey('search-spell-correction-banner')),
          findsOneWidget,
        );
        expect(find.text('aurora'), findsOneWidget);
        expect(find.text('Top result'), findsOneWidget);
        expect(find.text('River North - Supernova'), findsOneWidget);
        expect(
          find.byKey(const ValueKey('search-inline-mixed-results')),
          findsOneWidget,
        );
        expect(find.text('Supernova (Studio)'), findsOneWidget);
        expect(find.text('Aurora Live'), findsOneWidget);

        // Scroll to verify category shelf below inline mixed items renders cleanly.
        await tester.scrollUntilVisible(
          find.text('Nightfall'),
          200,
          scrollable: find.byType(Scrollable).first,
        );
        expect(find.text('Nightfall'), findsOneWidget);
        expect(tester.takeException(), isNull);
      },
    );
  }

  testWidgets(
    'ExploreScreen opens albums (MPREb_), playlists/mixes, and plays songs cleanly',
    (tester) async {
      tester.view.physicalSize = const Size(1440, 900);
      tester.view.devicePixelRatio = 1.0;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);

      final client = MockClient((request) async {
        final path = request.url.path;
        if (path.endsWith('/browse')) {
          final body = jsonDecode(request.body) as Map<String, dynamic>;
          final bid = body['browseId'];
          if (bid == 'FEmusic_explore') {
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
                                                  "New albums and singles'lar",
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
                                              {'text': 'Across the Bay'},
                                            ],
                                          },
                                          'subtitle': {
                                            'runs': [
                                              {'text': 'Single'},
                                              {'text': ' • '},
                                              {'text': 'Skyline'},
                                            ],
                                          },
                                          'navigationEndpoint': {
                                            'browseEndpoint': {
                                              'browseId': 'MPREb_explore_alb1',
                                              'browseEndpointContextSupportedConfigs': {
                                                'browseEndpointContextMusicConfig':
                                                    {
                                                      'pageType': 'MUSIC_PAGE_TYPE_ALBUM',
                                                    },
                                              },
                                            },
                                          },
                                        },
                                      },
                                      {
                                        'musicTwoRowItemRenderer': {
                                          'title': {
                                            'runs': [
                                              {'text': 'Discovery Mix'},
                                            ],
                                          },
                                          'navigationEndpoint': {
                                            'watchPlaylistEndpoint': {
                                              'playlistId': 'RDCLAK5uy_mix1',
                                            },
                                          },
                                        },
                                      },
                                      {
                                        'musicResponsiveListItemRenderer': {
                                          'playlistItemData': {
                                            'videoId': 'v_trend_song1',
                                          },
                                          'flexColumns': [
                                            {
                                              'musicResponsiveListItemFlexColumnRenderer':
                                                  {
                                                    'text': {
                                                      'runs': [
                                                        {
                                                          'text':
                                                              'Trending Song',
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
              headers: const {
                'content-type': 'application/json; charset=utf-8',
              },
            );
          }
          if (bid == 'MPREb_explore_alb1') {
            return http.Response(
              jsonEncode({
                'contents': {
                  'twoColumnBrowseResultsRenderer': {
                    'secondaryContents': {
                      'sectionListRenderer': {
                        'contents': [
                          {
                            'musicShelfRenderer': {
                              'contents': [
                                {
                                  'musicResponsiveListItemRenderer': {
                                    'playlistItemData': {
                                      'videoId': 'v_album_track1',
                                    },
                                    'flexColumns': [
                                      {
                                        'musicResponsiveListItemFlexColumnRenderer':
                                            {
                                              'text': {
                                                'runs': [
                                                  {'text': 'Album Track 1'},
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
              headers: const {
                'content-type': 'application/json; charset=utf-8',
              },
            );
          }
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
                                      {
                                        'playlistPanelVideoRenderer': {
                                          'videoId': 'v_trend_song1',
                                          'title': {
                                            'runs': [
                                              {'text': 'Trending Song'},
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
        return http.Response('{}', 200);
      });

      final appState = (await tester.runAsync(
        () async => AppState(
          uiMode: UiMode.real,
          httpClient: client,
          audioEngine: FakeAudioEngine(),
          credentialStore: signedInCredentialStore(),
          settingsStore: InMemorySettingsStore(),
        ),
      ))!;
      await tester.runAsync(appState.init);
      addTearDown(() => tester.runAsync(appState.dispose));

      await tester.pumpWidget(
        ProductionApp(appState: appState, enableStartupSplash: false),
      );
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 200));

      // Navigate to Explore
      await tester.tap(find.text('Explore').first);
      await tester.runAsync(
        () => Future<void>.delayed(const Duration(milliseconds: 40)),
      );
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 200));

      expect(find.text('Across the Bay'), findsOneWidget);
      expect(find.text('Discovery Mix'), findsOneWidget);
      expect(find.text('Trending Song'), findsOneWidget);

      // 1. Tap Album (MPREb_) -> opens PlaylistDetailScreen with album track
      // Allow the staggered section entrance to finish before tapping.
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 1200));
      await tester.tap(find.text('Across the Bay'));
      await tester.runAsync(
        () => Future<void>.delayed(const Duration(milliseconds: 40)),
      );
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 200));
      expect(appState.library.activePlaylist?.browseId, 'MPREb_explore_alb1');
      expect(find.text('Album Track 1'), findsOneWidget);

      // Navigate back to Explore and tap Mix (RDCLAK...)
      await tester.tap(find.text('Explore').first);
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 100));
      // Allow the staggered section entrance to finish before tapping.
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 1200));
      await tester.tap(find.text('Discovery Mix'));
      await tester.runAsync(
        () => Future<void>.delayed(const Duration(milliseconds: 40)),
      );
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 200));
      expect(appState.library.activePlaylist?.browseId, 'RDCLAK5uy_mix1');

      // Navigate back to Explore and tap Song -> starts playback/radio
      await tester.tap(find.text('Explore').first);
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 100));
      // Allow the staggered section entrance to finish before tapping.
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 1200));
      await tester.tap(find.text('Trending Song'));
      await tester.runAsync(
        () => Future<void>.delayed(const Duration(milliseconds: 40)),
      );
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 200));
      expect(appState.queue.snapshot.seedTrack?.videoId, 'v_trend_song1');
      expect(tester.takeException(), isNull);
    },
  );

  testWidgets(
    'v1.0.6 YouTube Music PlaylistDetail shows Download All + drag reorder on owned playlists and excludes auto-generated playlists from management & save picker',
    (WidgetTester tester) async {
      tester.view.physicalSize = const Size(1440, 900);
      tester.view.devicePixelRatio = 1.0;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);

      const jsonHeaders = {'content-type': 'application/json; charset=utf-8'};
      final mockHttp = MockClient((req) async {
        final path = req.url.path;
        if (path.endsWith('/browse')) {
          final body = jsonDecode(req.body) as Map<String, dynamic>;
          final bid = body['browseId']?.toString() ?? '';
          if (bid == 'FEmusic_liked_playlists') {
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
                                  'gridRenderer': {
                                    'items': [
                                      {
                                        'musicTwoRowItemRenderer': {
                                          'title': {
                                            'runs': [
                                              {'text': '2026 Recap'},
                                            ],
                                          },
                                          'subtitle': {
                                            'runs': [
                                              {'text': 'YouTube Music'},
                                            ],
                                          },
                                          'navigationEndpoint': {
                                            'browseEndpoint': {
                                              'browseId': 'VLPL_recap_2026',
                                            },
                                          },
                                        },
                                      },
                                      {
                                        'musicTwoRowItemRenderer': {
                                          'title': {
                                            'runs': [
                                              {'text': 'Archive Mix'},
                                            ],
                                          },
                                          'subtitle': {
                                            'runs': [
                                              {'text': 'Auto playlist'},
                                            ],
                                          },
                                          'navigationEndpoint': {
                                            'browseEndpoint': {
                                              'browseId': 'VLPL_archive_auto',
                                            },
                                          },
                                        },
                                      },
                                      {
                                        'musicTwoRowItemRenderer': {
                                          'title': {
                                            'runs': [
                                              {'text': 'Favori Listem'},
                                            ],
                                          },
                                          'subtitle': {
                                            'runs': [
                                              {'text': '2 songs'},
                                            ],
                                          },
                                          'navigationEndpoint': {
                                            'browseEndpoint': {
                                              'browseId': 'VLPL_user_owned',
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
              headers: jsonHeaders,
            );
          }
          if (bid == 'VLPL_user_owned') {
            return http.Response(
              jsonEncode({
                'header': {
                  'musicEditablePlaylistDetailHeaderRenderer': {
                    'header': {
                      'musicResponsiveHeaderRenderer': {
                        'title': {
                          'runs': [
                            {'text': 'Favori Listem'},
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
                                  'musicPlaylistShelfRenderer': {
                                    'contents': [
                                      {
                                        'musicResponsiveListItemRenderer': {
                                          'playlistItemData': {
                                            'videoId': 'yt_v1',
                                            'playlistSetVideoId': 'set_1',
                                          },
                                          'flexColumns': [
                                            {
                                              'musicResponsiveListItemFlexColumnRenderer':
                                                  {
                                                    'text': {
                                                      'runs': [
                                                        {'text': 'Track One'},
                                                      ],
                                                    },
                                                  },
                                            },
                                          ],
                                        },
                                      },
                                      {
                                        'musicResponsiveListItemRenderer': {
                                          'playlistItemData': {
                                            'videoId': 'yt_v2',
                                            'playlistSetVideoId': 'set_2',
                                          },
                                          'flexColumns': [
                                            {
                                              'musicResponsiveListItemFlexColumnRenderer':
                                                  {
                                                    'text': {
                                                      'runs': [
                                                        {'text': 'Track Two'},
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
              }),
              200,
              headers: jsonHeaders,
            );
          }
        }
        return http.Response(jsonEncode({}), 200, headers: jsonHeaders);
      });

      final app = AppState(
        uiMode: UiMode.real,
        config: AppConfig(bootstrapVisitorData: false),
        settingsStore: InMemorySettingsStore(),
        httpClient: mockHttp,
        audioEngine: FakeAudioEngine(),
      );
      await tester.runAsync(() async {
        await app.init();
        await app.settings.importCookieHeader(
          'SAPISID=test_cookie; SID=test_sid',
        );
        await app.settings.setPerformanceMode(true);
        await app.library.refreshPlaylists();
      });
      addTearDown(() => tester.runAsync(app.dispose));

      await tester.pumpWidget(buildRootApp(app));
      await tester.pumpAndSettle();

      // Open auto-generated 2026 Recap -> Edit & Delete MUST NOT be shown, Download All IS shown!
      await tester.tap(find.text('2026 Recap').first);
      await tester.pumpAndSettle();
      expect(find.byKey(const ValueKey('yt-edit-playlist')), findsNothing);
      expect(find.byKey(const ValueKey('yt-delete-playlist')), findsNothing);
      expect(find.byKey(const ValueKey('yt-download-all')), findsOneWidget);

      // Open owned playlist -> Edit, Delete, Download All, AND Drag-and-Drop reorder list all render!
      await tester.tap(find.text('Favori Listem').first);
      await tester.pumpAndSettle();
      expect(find.byKey(const ValueKey('yt-edit-playlist')), findsOneWidget);
      expect(find.byKey(const ValueKey('yt-delete-playlist')), findsOneWidget);
      expect(find.byKey(const ValueKey('yt-download-all')), findsOneWidget);
      expect(
        find.byKey(const ValueKey('yt-playlist-reorder-list')),
        findsOneWidget,
      );
      expect(
        find.descendant(
          of: find.byKey(const ValueKey('yt-playlist-reorder-list')),
          matching: find.byType(TactileLongPressDragListener),
        ),
        findsNWidgets(2),
      );
      expect(find.byIcon(SonaIcons.dragHandle), findsNothing);

      // Verify "Save to playlist" picker excludes 2026 Recap & Archive Mix!
      final ctx = tester.element(find.byKey(const ValueKey('yt-download-all')));
      unawaited(
        showAddToPlaylistPicker(
          context: ctx,
          appState: app,
          strings: AppStrings.en,
          track: const Track(videoId: 'yt_v1', title: 'Track One'),
        ),
      );
      await tester.pumpAndSettle();
      expect(
        find.descendant(
          of: find.byType(AlertDialog),
          matching: find.text('Favori Listem'),
        ),
        findsOneWidget,
      );
      expect(
        find.descendant(
          of: find.byType(AlertDialog),
          matching: find.text('2026 Recap'),
        ),
        findsNothing,
      );
      expect(
        find.descendant(
          of: find.byType(AlertDialog),
          matching: find.text('Archive Mix'),
        ),
        findsNothing,
      );
      await tester.tap(find.text(AppStrings.en.cancel));
      await tester.pumpAndSettle();
      expect(tester.takeException(), isNull);
    },
  );

  testWidgets(
    'NowPlaying UP NEXT removes playing-from & autoplay-on headers and relocates autoplay toggle below active track on YouTube Music',
    (tester) async {
      const jsonHeaders = {'content-type': 'application/json; charset=utf-8'};
      final ytmHttp = MockClient((request) async {
        final path = request.url.path;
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
                                'subHeaderChipCloud': {
                                  'chipCloudRenderer': {
                                    'chips': [
                                      {
                                        'chipCloudChipRenderer': {
                                          'text': {
                                            'runs': [
                                              {'text': 'All'},
                                            ],
                                          },
                                          'isSelected': true,
                                          'navigationEndpoint': {
                                            'queueUpdateCommand': {
                                              'fetchContentsCommand': {
                                                'watchEndpoint': {
                                                  'playlistId': 'RDAMVMnp1',
                                                  'params': 'wAEB',
                                                },
                                              },
                                            },
                                          },
                                        },
                                      },
                                      {
                                        'chipCloudChipRenderer': {
                                          'text': {
                                            'runs': [
                                              {'text': 'Deep cuts'},
                                            ],
                                          },
                                          'isSelected': false,
                                          'navigationEndpoint': {
                                            'queueUpdateCommand': {
                                              'fetchContentsCommand': {
                                                'watchEndpoint': {
                                                  'playlistId': 'RDAMVMnp1',
                                                  'params': 'wAEB8gEC',
                                                },
                                              },
                                            },
                                          },
                                        },
                                      },
                                      {
                                        'chipCloudChipRenderer': {
                                          'text': {
                                            'runs': [
                                              {'text': 'Popular'},
                                            ],
                                          },
                                          'isSelected': false,
                                          'navigationEndpoint': {
                                            'queueUpdateCommand': {
                                              'fetchContentsCommand': {
                                                'watchEndpoint': {
                                                  'playlistId': 'RDAMVMnp1',
                                                  'params': 'wAEB8gED',
                                                },
                                              },
                                            },
                                          },
                                        },
                                      },
                                    ],
                                  },
                                },
                                'content': {
                                  'playlistPanelRenderer': {
                                    'contents': [
                                      {
                                        'playlistPanelVideoRenderer': {
                                          'videoId': 'np_ytm_1',
                                          'title': {
                                            'runs': [
                                              {'text': 'Execution Clap'},
                                            ],
                                          },
                                          'longBylineText': {
                                            'runs': [
                                              {'text': 'TRAP CHICK'},
                                            ],
                                          },
                                          'lengthText': {
                                            'runs': [
                                              {'text': '3:14'},
                                            ],
                                          },
                                        },
                                      },
                                      {
                                        'playlistPanelVideoRenderer': {
                                          'videoId': 'np_ytm_2',
                                          'title': {
                                            'runs': [
                                              {'text': 'BIRDBRAIN'},
                                            ],
                                          },
                                          'longBylineText': {
                                            'runs': [
                                              {'text': 'Jamie Paige'},
                                            ],
                                          },
                                          'lengthText': {
                                            'runs': [
                                              {'text': '4:16'},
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
            headers: jsonHeaders,
          );
        }
        return http.Response(jsonEncode({}), 200, headers: jsonHeaders);
      });

      final app = AppState(
        uiMode: UiMode.real,
        config: AppConfig(bootstrapVisitorData: false),
        settingsStore: InMemorySettingsStore(),
        httpClient: ytmHttp,
        audioEngine: FakeAudioEngine(),
      );
      await tester.runAsync(() async {
        await app.init();
        await app.settings.setPerformanceMode(true);
        await app.queue.startRadio(
          const Track(
            videoId: 'np_ytm_1',
            title: 'Execution Clap',
            artists: [ArtistRef(name: 'TRAP CHICK')],
            duration: Duration(minutes: 3, seconds: 14),
          ),
          autoPlay: false,
        );
      });
      addTearDown(() => tester.runAsync(app.dispose));

      for (final size in const [Size(1440, 900), Size(390, 844)]) {
        tester.view.physicalSize = size;
        tester.view.devicePixelRatio = 1.0;
        addTearDown(tester.view.resetPhysicalSize);
        addTearDown(tester.view.resetDevicePixelRatio);

        await tester.pumpWidget(
          MaterialApp(
            theme: AppTheme.buildDarkTheme(app.palette.palette),
            home: NowPlayingScreen(
              appState: app,
              strings: AppStrings.en,
              onClose: () {},
              initialTab: NowPlayingTab.upNext,
            ),
          ),
        );
        await tester.pumpAndSettle();

        if (size.width < 900) {
          await tester.tap(find.text(AppStrings.en.playerTabUpNext));
          await tester.pumpAndSettle();
        }

        // Deleted headers must NEVER appear on YouTube Music.
        expect(find.text(AppStrings.en.playingFromLabel), findsNothing);
        expect(find.text(AppStrings.en.autoplayOnBanner), findsNothing);

        // Kept YTM elements: + Save, RELATED tab, mood chips, active track, relocated autoplay row.
        expect(find.text(AppStrings.en.saveQueueButton), findsOneWidget);
        expect(find.text(AppStrings.en.playerTabRelated), findsOneWidget);
        expect(find.text('Deep cuts'), findsOneWidget);
        expect(find.text('Popular'), findsOneWidget);

        final currentRect = tester.getRect(
          find.byKey(const ValueKey('ytm-np-current-track')),
        );
        final autoplayRect = tester.getRect(
          find.byKey(const ValueKey('ytm-np-autoplay-row')),
        );
        final chipRect = tester.getRect(find.text('Deep cuts'));
        expect(autoplayRect.top, greaterThan(currentRect.bottom - 1));
        expect(autoplayRect.bottom, lessThan(chipRect.top + 1));

        // Toggling relocated YTM autoplay switch OFF and back ON works cleanly.
        await tester.tap(find.byKey(const ValueKey('ytm-np-autoplay-switch')));
        await tester.pumpAndSettle();
        expect(app.queue.autoplayEnabled, isFalse);
        expect(find.text(AppStrings.en.autoplayOffHint), findsOneWidget);
        await tester.tap(find.byKey(const ValueKey('ytm-np-autoplay-switch')));
        await tester.pumpAndSettle();
        expect(app.queue.autoplayEnabled, isTrue);
        expect(tester.takeException(), isNull);
      }
    },
  );

  testWidgets(
    'NowPlayingScreen static backdrop and open/close glide never bleed tinted pixels over the desktop player bar',
    (tester) async {
      const size = Size(1440, 900);
      tester.view.physicalSize = size;
      tester.view.devicePixelRatio = 1.0;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);

      final app = AppState(
        uiMode: UiMode.real,
        config: AppConfig(bootstrapVisitorData: false),
        settingsStore: InMemorySettingsStore(),
        credentialStore: signedInCredentialStore(),
        httpClient: _playerClient(),
        audioEngine: FakeAudioEngine(),
      );
      await tester.runAsync(() async {
        await app.init();
        await app.settings.setResonanceEnabled(false);
        await app.settings.setPlayerBarLayout(PlayerBarLayout.centered);
        await app.settings.setStaticThemeColor('emerald');
      });
      addTearDown(() => tester.runAsync(app.dispose));

      final captureKey = GlobalKey();
      await tester.pumpWidget(
        RepaintBoundary(
          key: captureKey,
          child: ProductionApp(appState: app, enableStartupSplash: false),
        ),
      );
      await tester.pumpAndSettle();
      await _startPlayer(tester, app);

      // Open NowPlayingScreen.
      await tester.tap(find.byTooltip(AppStrings.en.tooltipExpand));
      await tester.pump();
      // Check mid-transition (FractionalTranslation active) AND fully open.
      for (final step in [
        const Duration(milliseconds: 90),
        const Duration(milliseconds: 400),
      ]) {
        await tester.pump(step);
        expect(find.byType(NowPlayingScreen), findsOneWidget);
        expect(
          find.descendant(
            of: find.byType(NowPlayingScreen),
            matching: find.byType(ImageFiltered),
          ),
          findsNothing,
        );

        final barRect = tester.getRect(
          find.byKey(const ValueKey('ytm-desktop-player-bar-tap')),
        );
        final boundary = tester.renderObject<RenderRepaintBoundary>(
          find.byKey(captureKey),
        );
        await tester.runAsync(() async {
          final image = await boundary.toImage();
          try {
            final bytes = (await image.toByteData())!.buffer.asUint8List();
            final topY = barRect.top.round();
            // Sample the empty top rows of the desktop player bar across x = 400..1260.
            // Previously an unclipped sigma=16 blur leaked a ~26px green strip here.
            for (var dy = 2; dy <= 24; dy += 6) {
              final y = topY + dy;
              for (final x in const [400, 460, 1260]) {
                final idx = (y * size.width.round() + x) * 4;
                expect(bytes[idx], 0, reason: 'Red bleed at ($x,$y)');
                expect(bytes[idx + 1], 0, reason: 'Green bleed at ($x,$y)');
                expect(bytes[idx + 2], 0, reason: 'Blue bleed at ($x,$y)');
              }
            }
          } finally {
            image.dispose();
          }
        });
      }
    },
  );

  testWidgets(
    'Desktop player bar matches YouTube Music layout and Centered layout controls cleanly',
    (tester) async {
      const size = Size(1440, 900);
      tester.view.physicalSize = size;
      tester.view.devicePixelRatio = 1.0;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);

      final app = AppState(
        uiMode: UiMode.real,
        config: AppConfig(bootstrapVisitorData: false),
        settingsStore: InMemorySettingsStore(),
        credentialStore: signedInCredentialStore(),
        httpClient: _playerClient(),
        audioEngine: FakeAudioEngine(),
      );
      await tester.runAsync(app.init);
      addTearDown(() => tester.runAsync(app.dispose));

      await tester.pumpWidget(
        ProductionApp(appState: app, enableStartupSplash: false),
      );
      await tester.pumpAndSettle();
      await _startPlayer(tester, app);

      final centerControls = find.byKey(
        const ValueKey('player-bar-center-controls'),
      );
      final rightControls = find.byKey(
        const ValueKey('player-bar-right-controls'),
      );

      // 1. Default YouTube Music layout: Prev/Play/Next dead-center; Repeat & Shuffle on right; no Lyrics button in right bar.
      expect(
        find.byKey(const ValueKey('player-bar-layout-mode-youtubeMusic')),
        findsOneWidget,
      );
      final ytmCenterNormalX = tester.getCenter(centerControls).dx;
      expect(ytmCenterNormalX, closeTo(size.width / 2.0, 1.0));
      expect(
        find.descendant(
          of: centerControls,
          matching: find.byTooltip(AppStrings.en.tooltipShuffle),
        ),
        findsNothing,
      );
      expect(
        find.descendant(
          of: rightControls,
          matching: find.byTooltip(AppStrings.en.tooltipShuffle),
        ),
        findsOneWidget,
      );
      expect(
        find.descendant(
          of: rightControls,
          matching: find.byTooltip(AppStrings.en.tooltipRepeatOff),
        ),
        findsOneWidget,
      );
      expect(find.byKey(const ValueKey('player-bar-lyrics-btn')), findsNothing);

      // Expanding Now Playing (hiding Queue button) must NOT shift center controls.
      await tester.tap(find.byTooltip(AppStrings.en.tooltipExpand));
      await tester.pumpAndSettle();
      expect(find.byType(NowPlayingScreen), findsOneWidget);
      expect(
        tester.getCenter(centerControls).dx,
        closeTo(size.width / 2.0, 1.0),
      );
      await tester.tap(find.byTooltip(AppStrings.en.close).last);
      await tester.pumpAndSettle();

      // 2. Centered layout: Shuffle & Repeat move to center flanking Prev/Play/Next; center controls stay dead-center.
      await tester.runAsync(
        () => app.settings.setPlayerBarLayout(PlayerBarLayout.centered),
      );
      await tester.pumpAndSettle();

      expect(
        find.byKey(const ValueKey('player-bar-layout-mode-centered')),
        findsOneWidget,
      );
      expect(
        tester.getCenter(centerControls).dx,
        closeTo(size.width / 2.0, 1.0),
      );
      expect(
        find.descendant(
          of: centerControls,
          matching: find.byTooltip(AppStrings.en.tooltipShuffle),
        ),
        findsOneWidget,
      );
      expect(
        find.descendant(
          of: centerControls,
          matching: find.byTooltip(AppStrings.en.tooltipRepeatOff),
        ),
        findsOneWidget,
      );
      expect(
        find.descendant(
          of: rightControls,
          matching: find.byTooltip(AppStrings.en.tooltipShuffle),
        ),
        findsNothing,
      );
      expect(
        find.descendant(
          of: rightControls,
          matching: find.byTooltip(AppStrings.en.tooltipRepeatOff),
        ),
        findsNothing,
      );
      final lyricsBtn = find.byKey(const ValueKey('player-bar-lyrics-btn'));
      expect(lyricsBtn, findsOneWidget);

      // Clicking the Centered layout Lyrics icon opens NowPlayingScreen cleanly with zero center drift.
      await tester.tap(lyricsBtn);
      await tester.pumpAndSettle();
      expect(find.byType(NowPlayingScreen), findsOneWidget);
      expect(
        tester.getCenter(centerControls).dx,
        closeTo(size.width / 2.0, 1.0),
      );

      // 3. Fullscreen 1920x1080 (both Centered and YouTube Music layouts) stays dead-center with zero drift.
      tester.view.physicalSize = const Size(1920, 1080);
      await tester.pumpAndSettle();
      expect(tester.getCenter(centerControls).dx, closeTo(1920 / 2.0, 1.0));
      await tester.runAsync(
        () => app.settings.setPlayerBarLayout(PlayerBarLayout.youtubeMusic),
      );
      await tester.pumpAndSettle();
      expect(tester.getCenter(centerControls).dx, closeTo(1920 / 2.0, 1.0));

      // 4. Narrow desktop 1080x800 (!isWideBar) stays centered cleanly with zero overflow.
      await tester.tap(find.byTooltip(AppStrings.en.close).last);
      await tester.pumpAndSettle();
      tester.view.physicalSize = const Size(1080, 800);
      await tester.pumpAndSettle();
      expect(tester.getCenter(centerControls).dx, closeTo(1080 / 2.0, 1.0));
      expect(tester.takeException(), isNull);
    },
  );

  testWidgets(
    'Home 3-page 3x3 Quick Access grid pages with top-right arrows and pull-to-refresh RefreshIndicator is absent',
    (tester) async {
      const desktopSize = Size(1440, 900);
      tester.view.physicalSize = desktopSize;
      tester.view.devicePixelRatio = 1.0;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);

      // Build a HomeFeed with 30 unique tracks (must paginate into exactly 3 pages of 3x3 = 27 items).
      final feedItems = [
        for (var i = 1; i <= 30; i++)
          {
            'musicTwoRowItemRenderer': {
              'title': {
                'runs': [
                  {'text': 'Quick Track ${i.toString().padLeft(2, '0')}'},
                ],
              },
              'subtitle': {
                'runs': [
                  {'text': 'Artist $i'},
                ],
              },
              'navigationEndpoint': {
                'watchEndpoint': {
                  'videoId': 'qa_vid_${i.toString().padLeft(4, '0')}',
                },
              },
              'thumbnailRenderer': {
                'musicThumbnailRenderer': {
                  'thumbnail': {
                    'thumbnails': [
                      {
                        'url': 'https://i.ytimg.com/vi/qa_$i/hqdefault.jpg',
                        'width': 480,
                        'height': 360,
                      },
                    ],
                  },
                },
              },
            },
          },
      ];
      final homePayload = jsonEncode({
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
                                    {'text': 'Quick picks'},
                                  ],
                                },
                              },
                            },
                            'contents': feedItems,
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

      final client = MockClient((req) async {
        if (req.url.path.endsWith('/browse')) {
          return http.Response(
            homePayload,
            200,
            headers: const {'content-type': 'application/json; charset=utf-8'},
          );
        }
        return http.Response('{}', 200);
      });

      final app = AppState(
        uiMode: UiMode.real,
        config: AppConfig(bootstrapVisitorData: false),
        settingsStore: InMemorySettingsStore(),
        credentialStore: signedInCredentialStore(),
        httpClient: client,
        audioEngine: FakeAudioEngine(),
      );
      await tester.runAsync(app.init);
      addTearDown(() => tester.runAsync(app.dispose));

      await tester.pumpWidget(
        ProductionApp(appState: app, enableStartupSplash: false),
      );
      await tester.pumpAndSettle();

      // Pull-to-refresh must NOT exist on Home.
      expect(find.byType(RefreshIndicator), findsNothing);

      final prevBtn = find.byKey(const ValueKey('quick-access-prev-btn'));
      final nextBtn = find.byKey(const ValueKey('quick-access-next-btn'));
      final pageView = find.byKey(const ValueKey('quick-access-page-view'));
      expect(prevBtn, findsOneWidget);
      expect(nextBtn, findsOneWidget);
      expect(pageView, findsOneWidget);

      // Page 1 shows Quick Track 01..09 inside the Quick Access PageView.
      expect(
        find.descendant(of: pageView, matching: find.text('Quick Track 01')),
        findsOneWidget,
      );
      expect(
        find.descendant(of: pageView, matching: find.text('Quick Track 09')),
        findsOneWidget,
      );
      expect(
        find.descendant(of: pageView, matching: find.text('Quick Track 10')),
        findsNothing,
      );

      // Click '>' -> Page 2 (Quick Track 10..18).
      await tester.tap(nextBtn);
      await tester.pumpAndSettle();
      expect(
        find.descendant(of: pageView, matching: find.text('Quick Track 10')),
        findsOneWidget,
      );
      expect(
        find.descendant(of: pageView, matching: find.text('Quick Track 18')),
        findsOneWidget,
      );

      // Click '>' -> Page 3 (Quick Track 19..27; capped at 3 pages, no track 28).
      await tester.tap(nextBtn);
      await tester.pumpAndSettle();
      expect(
        find.descendant(of: pageView, matching: find.text('Quick Track 19')),
        findsOneWidget,
      );
      expect(
        find.descendant(of: pageView, matching: find.text('Quick Track 27')),
        findsOneWidget,
      );
      expect(
        find.descendant(of: pageView, matching: find.text('Quick Track 28')),
        findsNothing,
      );

      // Click '<' -> back to Page 2.
      await tester.tap(prevBtn);
      await tester.pumpAndSettle();
      expect(
        find.descendant(of: pageView, matching: find.text('Quick Track 10')),
        findsOneWidget,
      );

      // Verify zero RefreshIndicator on Statistics and Downloads tabs too.
      await tester.tap(find.text(AppStrings.en.navAnalytics));
      await tester.pumpAndSettle();
      expect(find.byType(RefreshIndicator), findsNothing);

      await tester.tap(find.text(AppStrings.en.navDownloads));
      await tester.pumpAndSettle();
      expect(find.byType(RefreshIndicator), findsNothing);

      // Mobile 390x844 on Home renders with zero overflow.
      await tester.tap(find.text(AppStrings.en.navHome));
      await tester.pumpAndSettle();
      tester.view.physicalSize = const Size(390, 844);
      await tester.pumpAndSettle();
      expect(find.byType(RefreshIndicator), findsNothing);
      expect(tester.takeException(), isNull);
    },
  );

  testWidgets(
    'SearchScreen Videos tab renders vertical grid and Load more results appends page 2 cleanly at 1440x900 and 390x844',
    (tester) async {
      final jsonHeaders = const {
        'content-type': 'application/json; charset=utf-8',
      };
      Map<String, dynamic> videoRow(String id, String title) => {
        'musicResponsiveListItemRenderer': {
          'playlistItemData': {'videoId': id},
          'thumbnail': {
            'musicThumbnailRenderer': {
              'thumbnail': {
                'thumbnails': [
                  {
                    'url': 'https://img.example/$id.jpg',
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
                          'videoId': id,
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
              },
            },
            {
              'musicResponsiveListItemFlexColumnRenderer': {
                'text': {
                  'runs': [
                    {'text': 'Video • Test Artist • 3:30'},
                  ],
                },
              },
            },
          ],
        },
      };

      final mockHttp = MockClient((req) async {
        if (req.url.path.endsWith('/search')) {
          final body = jsonDecode(req.body) as Map<String, dynamic>;
          final cont = body['continuation'] as String?;
          if (cont == 'videos_page_2') {
            return http.Response(
              jsonEncode({
                'continuationContents': {
                  'musicShelfContinuation': {
                    'contents': [
                      videoRow('vid_p2_1', 'Loaded Page Two Video A'),
                      videoRow('vid_p2_2', 'Loaded Page Two Video B'),
                    ],
                  },
                },
              }),
              200,
              headers: jsonHeaders,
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
                            {'text': 'Videos'},
                          ],
                        },
                        'continuations': [
                          {
                            'nextContinuationData': {
                              'continuation': 'videos_page_2',
                            },
                          },
                        ],
                        'contents': [
                          videoRow('vid_p1_1', 'Initial Video One'),
                          videoRow('vid_p1_2', 'Initial Video Two'),
                        ],
                      },
                    },
                  ],
                },
              },
            }),
            200,
            headers: jsonHeaders,
          );
        }
        return http.Response(jsonEncode({}), 200, headers: jsonHeaders);
      });

      final app = AppState(
        uiMode: UiMode.real,
        config: AppConfig(bootstrapVisitorData: false),
        settingsStore: InMemorySettingsStore(),
        httpClient: mockHttp,
        audioEngine: FakeAudioEngine(),
      );
      await tester.runAsync(() async {
        await app.init();
        await app.search.search('test video', filter: SearchFilter.videos);
      });
      addTearDown(() => tester.runAsync(app.dispose));

      tester.view.devicePixelRatio = 1.0;
      tester.view.physicalSize = const Size(1440, 900);
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);

      await tester.pumpWidget(
        MaterialApp(
          theme: AppTheme.buildDarkTheme(TrackPalette.fallback),
          home: Scaffold(
            body: SearchScreen(
              appState: app,
              strings: AppStrings.en,
              onSelectRecentQuery: (_) {},
            ),
          ),
        ),
      );
      await tester.pumpAndSettle();

      expect(
        find.byKey(const ValueKey('search-videos-vertical-grid')),
        findsOneWidget,
      );
      expect(find.text('Initial Video One'), findsOneWidget);
      expect(find.text('Loaded Page Two Video A'), findsNothing);

      final loadMoreBtn = find.byKey(const ValueKey('search-load-more-button'));
      expect(loadMoreBtn, findsOneWidget);

      await tester.tap(loadMoreBtn);
      await tester.pumpAndSettle();

      expect(find.text('Loaded Page Two Video A'), findsOneWidget);
      expect(find.text('Loaded Page Two Video B'), findsOneWidget);
      expect(loadMoreBtn, findsNothing);
      expect(tester.takeException(), isNull);

      tester.view.physicalSize = const Size(390, 844);
      await tester.pumpAndSettle();
      expect(find.text('Loaded Page Two Video A'), findsOneWidget);
      expect(tester.takeException(), isNull);
    },
  );

  testWidgets('Direct link Playing banner auto-dismisses after 5 seconds', (
    tester,
  ) async {
    final jsonHeaders = const {
      'content-type': 'application/json; charset=utf-8',
    };
    final mockHttp = MockClient((req) async {
      if (req.url.path.endsWith('/player')) {
        return http.Response(
          jsonEncode({
            'playabilityStatus': {'status': 'OK'},
            'videoDetails': {
              'videoId': 'dQw4w9WgXcQ',
              'title': 'Direct Link Track',
              'author': 'Link Artist',
              'lengthSeconds': '180',
            },
            'streamingData': {
              'expiresInSeconds': '21600',
              'adaptiveFormats': [
                {
                  'itag': 251,
                  'mimeType': 'audio/webm; codecs="opus"',
                  'bitrate': 128000,
                  'url': 'https://example.invalid/direct.webm',
                },
              ],
            },
          }),
          200,
          headers: jsonHeaders,
        );
      }
      if (req.url.host == 'example.invalid') {
        return http.Response('', 206);
      }
      return http.Response(jsonEncode({}), 200, headers: jsonHeaders);
    });

    final app = AppState(
      uiMode: UiMode.real,
      config: AppConfig(bootstrapVisitorData: false),
      settingsStore: InMemorySettingsStore(),
      credentialStore: signedInCredentialStore(),
      httpClient: mockHttp,
      audioEngine: FakeAudioEngine(),
    );
    await tester.runAsync(() async {
      await app.init();
      await app.settings.setPerformanceMode(true);
    });

    tester.view.devicePixelRatio = 1.0;
    tester.view.physicalSize = const Size(1440, 900);
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);

    await tester.pumpWidget(
      ProductionApp(appState: app, enableStartupSplash: false),
    );
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 50));

    final searchField = find.byType(TextField).first;
    await tester.enterText(searchField, 'https://youtu.be/dQw4w9WgXcQ');
    await tester.testTextInput.receiveAction(TextInputAction.done);
    for (var i = 0; i < 6; i++) {
      await tester.pump();
      await tester.runAsync(
        () => Future<void>.delayed(const Duration(milliseconds: 30)),
      );
    }
    await tester.pump();

    expect(find.text('Playing: Direct Link Track'), findsOneWidget);

    // Still visible just before 5s, dismissed cleanly once 5s elapses.
    await tester.pump(const Duration(seconds: 4));
    expect(find.text('Playing: Direct Link Track'), findsOneWidget);

    await tester.pump(const Duration(seconds: 1));
    await tester.pump();
    expect(find.text('Playing: Direct Link Track'), findsNothing);
    expect(tester.takeException(), isNull);

    await tester.pumpWidget(const SizedBox.shrink());
    final disposeFut = app.dispose();
    var disposed = false;
    unawaited(disposeFut.whenComplete(() => disposed = true));
    for (var i = 0; i < 40 && !disposed; i++) {
      await tester.pump(const Duration(milliseconds: 20));
      await tester.runAsync(
        () => Future<void>.delayed(const Duration(milliseconds: 10)),
      );
    }
    expect(disposed, isTrue);
  });

  test('trimInAppReleaseNotes strips Verification & Security section and trailing dividers', () {
    const githubNotes = '''
### Added
- Skip this version action in the update banner.

### Fixed
- Direct link notification auto-dismiss timing.

---

## Verification & Security

- **Installer:** `Sona-Setup-1.0.4.exe` (27.4 MiB / 28,700,000 bytes)
- **SHA-256:** `AABBCCDD`
- **VirusTotal:** 0/68 detections

Verify the downloaded installer in PowerShell before running it:
```powershell
Get-FileHash Sona-Setup-1.0.4.exe -Algorithm SHA256
```
''';

    final trimmed = trimInAppReleaseNotes(githubNotes);
    expect(trimmed, contains('Skip this version action in the update banner.'));
    expect(trimmed, contains('Direct link notification auto-dismiss timing.'));
    expect(trimmed, isNot(contains('Verification & Security')));
    expect(trimmed, isNot(contains('SHA-256')));
    expect(trimmed, isNot(contains('VirusTotal')));
    expect(trimmed, isNot(contains('Get-FileHash')));
    expect(trimmed.endsWith('---'), isFalse);

    expect(
      trimInAppReleaseNotes(
        '## Fixed\n- Keep security bullet in changelog.\n\n### verification and security\n- hidden',
      ),
      '## Fixed\n- Keep security bullet in changelog.',
    );
    expect(
      trimInAppReleaseNotes('## Verification & Security\n- **SHA-256:** `123`'),
      isEmpty,
    );
  });

  for (final viewport in [const Size(1440, 900), const Size(390, 844)]) {
    testWidgets(
      'AppUpdateBanner Skip this version suppresses current release, re-notifies on newer version, and trims Verification & Security from What\'s new at ${viewport.width.toInt()}x${viewport.height.toInt()}',
      (tester) async {
        tester.view.physicalSize = viewport;
        tester.view.devicePixelRatio = 1;
        addTearDown(tester.view.resetPhysicalSize);
        addTearDown(tester.view.resetDevicePixelRatio);

        final settingsStore = InMemorySettingsStore();
        final release104 = AppReleaseInfo(
          version: '1.0.4',
          tagName: 'v1.0.4',
          releaseNotes: '### Added\n- Seamless video toggle.\n\n## Verification & Security\n- **SHA-256:** `DEADBEEF`\n- **VirusTotal:** 0/68 detections',
          downloadUrl: fakeUpdateRelease.downloadUrl,
          assetName: 'Sona-Setup-1.0.4.exe',
          assetSizeBytes: 4,
          publishedAt: DateTime.utc(2026, 12, 23),
        );
        final release105 = AppReleaseInfo(
          version: '1.0.5',
          tagName: 'v1.0.5',
          releaseNotes: '### Fixed\n- Minor playback polish.',
          downloadUrl: fakeUpdateRelease.downloadUrl,
          assetName: 'Sona-Setup-1.0.5.exe',
          assetSizeBytes: 4,
          publishedAt: DateTime.utc(2026, 12, 24),
        );

        var activeRelease = release104;
        final updateService = FakeUpdateService()
          ..onCheck = () async => activeRelease;

        final app1 = AppState(
          uiMode: UiMode.real,
          credentialStore: signedInCredentialStore(),
          settingsStore: settingsStore,
          httpClient: MockClient((_) async => http.Response('{}', 200)),
          audioEngine: FakeAudioEngine(),
          updateService: updateService,
        );
        await tester.runAsync(app1.init);
        addTearDown(() => tester.runAsync(app1.dispose));

        await tester.pumpWidget(buildRootApp(app1));
        await tester.pumpAndSettle();

        await tester.runAsync(() => app1.updates.checkForUpdates(silent: true));
        await tester.pumpAndSettle();

        final strings = AppStrings.en;
        final banner = find.byKey(const Key('app_update_banner'));
        expect(banner, findsOneWidget);
        expect(tester.takeException(), isNull);

        // Open What's new and verify Verification & Security is stripped.
        await tester.tap(
          find.descendant(
            of: banner,
            matching: find.text(strings.updateWhatsNew),
          ),
        );
        await tester.pumpAndSettle();
        final dialog = find.byType(AlertDialog);
        expect(dialog, findsOneWidget);
        expect(
          find.descendant(
            of: dialog,
            matching: find.text('Seamless video toggle.', findRichText: true),
          ),
          findsOneWidget,
        );
        expect(
          find.descendant(
            of: dialog,
            matching: find.textContaining(
              'Verification & Security',
              findRichText: true,
            ),
          ),
          findsNothing,
        );
        expect(
          find.descendant(
            of: dialog,
            matching: find.textContaining('DEADBEEF', findRichText: true),
          ),
          findsNothing,
        );
        expect(
          find.descendant(
            of: dialog,
            matching: find.textContaining('VirusTotal', findRichText: true),
          ),
          findsNothing,
        );
        await tester.tap(
          find.descendant(of: dialog, matching: find.text(strings.close)),
        );
        await tester.pumpAndSettle();

        // Tap Skip this version -> hides banner and persists skipped version.
        final skipBtn = find.byKey(const Key('app_update_skip_button'));
        expect(skipBtn, findsOneWidget);
        await tester.tap(skipBtn);
        await tester.pumpAndSettle();
        expect(banner, findsNothing);

        // Restart AppState with the same SettingsStore -> v1.0.4 stays hidden.
        final app2 = AppState(
          uiMode: UiMode.real,
          credentialStore: signedInCredentialStore(),
          settingsStore: settingsStore,
          httpClient: MockClient((_) async => http.Response('{}', 200)),
          audioEngine: FakeAudioEngine(),
          updateService: updateService,
        );
        await tester.runAsync(app2.init);
        addTearDown(() => tester.runAsync(app2.dispose));

        await tester.pumpWidget(buildRootApp(app2));
        await tester.pumpAndSettle();
        await tester.runAsync(() => app2.updates.checkForUpdates(silent: true));
        await tester.pumpAndSettle();
        expect(banner, findsNothing);

        // Newer release v1.0.5 arrives -> banner appears normally again.
        activeRelease = release105;
        await tester.runAsync(() => app2.updates.checkForUpdates(silent: true));
        await tester.pumpAndSettle();
        expect(banner, findsOneWidget);
        expect(
          find.descendant(
            of: banner,
            matching: find.text(strings.updateAvailable('1.0.5')),
          ),
          findsOneWidget,
        );
        expect(tester.takeException(), isNull);
      },
    );
  }

  for (final viewport in [const Size(1440, 900), const Size(390, 844)]) {
    testWidgets(
      'Hybrid patch banner shows fast patch size, handles --update-patch-failed recovery and --updated-to toast at ${viewport.width.toInt()}x${viewport.height.toInt()}',
      (tester) async {
        tester.view.physicalSize = viewport;
        tester.view.devicePixelRatio = 1;
        addTearDown(tester.view.resetPhysicalSize);
        addTearDown(tester.view.resetDevicePixelRatio);

        final validSha = 'c' * 64;
        final patchRelease = AppReleaseInfo(
          version: '1.0.4',
          tagName: 'v1.0.4',
          releaseNotes:
              '### Added\n- Hybrid fast patch.\n\n## Verification & Security\n- **Fast Patch:** `Sona-AppPatch-1.0.4.zip` (6.20 MiB)\n- **Fast Patch SHA-256:** `$validSha`',
          downloadUrl: fakeUpdateRelease.downloadUrl,
          assetName: 'Sona-Setup-1.0.4.exe',
          assetSizeBytes: 38 * 1024 * 1024,
          publishedAt: DateTime.utc(2026, 12, 23),
          patchDownloadUrl: Uri.parse(
            'https://github.com/sona/releases/releases/download/v1.0.4/Sona-AppPatch-1.0.4.zip',
          ),
          patchAssetName: 'Sona-AppPatch-1.0.4.zip',
          patchAssetSizeBytes: 6501171, // ~6.2 MB
          manifest: UpdateManifest(
            schemaVersion: 1,
            version: '1.0.4',
            runtimeFiles: {
              'flutter_windows.dll': UpdateFileEntry(
                sha256: validSha,
                size: 100,
              ),
            },
            patchFiles: {
              'Sona.exe': UpdateFileEntry(sha256: validSha, size: 100),
              'data/app.so': UpdateFileEntry(sha256: validSha, size: 100),
            },
            patchAsset: UpdateAssetRef(
              name: 'Sona-AppPatch-1.0.4.zip',
              sha256: validSha,
              size: 6501171,
            ),
            fullInstallerAsset: UpdateAssetRef(
              name: 'Sona-Setup-1.0.4.exe',
              sha256: validSha,
              size: 38 * 1024 * 1024,
            ),
          ),
          patchEligible: true,
        );

        // 1. Launch with --update-patch-failed shows recovery banner and retries with full installer.
        final failedService = FakeUpdateService()
          ..onCheck = () async => patchRelease;
        final appFailed = AppState(
          uiMode: UiMode.real,
          credentialStore: signedInCredentialStore(),
          settingsStore: InMemorySettingsStore(),
          httpClient: MockClient((_) async => http.Response('{}', 200)),
          audioEngine: FakeAudioEngine(),
          updateService: failedService,
          launchArgs: const ['--update-patch-failed'],
        );
        await tester.runAsync(appFailed.init);
        addTearDown(() => tester.runAsync(appFailed.dispose));

        await tester.pumpWidget(buildRootApp(appFailed));
        await tester.pumpAndSettle();

        final strings = AppStrings.en;
        expect(
          find.byKey(const Key('app_update_patch_failed_banner')),
          findsOneWidget,
        );
        expect(find.text(strings.updatePatchFailedNotice), findsOneWidget);
        expect(tester.takeException(), isNull);

        await tester.tap(find.byKey(const Key('app_update_retry_full_button')));
        await tester.pumpAndSettle();
        expect(failedService.patchDownloads, 0);
        expect(failedService.fullDownloads, 1);
        expect(failedService.launchedInstaller, isNotNull);

        // 2. Eligible fast patch displays ~6.2 MB fast patch label and --updated-to toast works.
        final patchService = FakeUpdateService()
          ..onCheck = () async => patchRelease;
        final appPatch = AppState(
          uiMode: UiMode.real,
          credentialStore: signedInCredentialStore(),
          settingsStore: InMemorySettingsStore(),
          httpClient: MockClient((_) async => http.Response('{}', 200)),
          audioEngine: FakeAudioEngine(),
          updateService: patchService,
          launchArgs: const ['--updated-to=1.0.3'],
        );
        await tester.runAsync(appPatch.init);
        addTearDown(() => tester.runAsync(appPatch.dispose));

        await tester.pumpWidget(buildRootApp(appPatch));
        await tester.pump();
        await tester.pump(const Duration(milliseconds: 200));
        expect(
          find.text(strings.updateCompletedToast('1.0.3')),
          findsOneWidget,
        );

        await tester.runAsync(
          () => appPatch.updates.checkForUpdates(silent: true),
        );
        await tester.pumpAndSettle();
        expect(
          find.text(strings.updateAvailablePatch('1.0.4', '6.2 MB')),
          findsOneWidget,
        );
        expect(tester.takeException(), isNull);
      },
    );
  }
}

final class _CountingSettingsStore implements SettingsStore {
  final InMemorySettingsStore _inner = InMemorySettingsStore();
  int saveCalls = 0;

  @override
  Future<Map<String, dynamic>> readAll() => _inner.readAll();

  @override
  Future<void> writeAll(Map<String, dynamic> data) async {
    saveCalls++;
    await _inner.writeAll(data);
  }
}

final class _QueuedGoogleSignInLauncher implements GoogleSignInLauncher {
  _QueuedGoogleSignInLauncher(this._completers);

  final List<Completer<GoogleSignInResult?>> _completers;
  int calls = 0;

  @override
  Future<GoogleSignInResult?> signIn({String? windowTitle}) {
    calls++;
    if (_completers.isEmpty) {
      return Future<GoogleSignInResult?>.value(null);
    }
    return _completers.removeAt(0).future;
  }
}
