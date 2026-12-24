import 'dart:convert';
import 'dart:ui';

import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:material_ui/material_ui.dart';
import 'package:ytmusic_client/core/config/settings_store.dart';
import 'package:ytmusic_client/core/innertube/auth.dart';
import 'package:ytmusic_client/core/storage/app_database.dart';
import 'package:ytmusic_client/core/storage/lyrics_cache_dao.dart';
import 'package:ytmusic_client/state/app_state.dart';
import 'package:ytmusic_client/state/models/models.dart';
import 'package:ytmusic_client/ui/i18n/app_strings.dart';
import 'package:ytmusic_client/ui/production_app.dart';
import 'package:ytmusic_client/ui/screens/home_screen.dart';
import 'package:ytmusic_client/ui/shell/queue_drawer.dart';
import 'package:ytmusic_client/ui/theme/app_theme.dart';
import 'package:ytmusic_client/ui/widgets/performance_backdrop.dart';
import 'package:ytmusic_client/ui/widgets/shore_backdrop.dart';

import '../helpers/fake_audio_engine.dart';

void main() {
  testWidgets(
    'Right sidebar Lyrics preview is frameless/transparent at rest, shows subtle hover wash, masks edges, and opens full lyrics at 1440x900',
    (WidgetTester tester) async {
      tester.view.physicalSize = const Size(1440, 900);
      tester.view.devicePixelRatio = 1.0;

      final db = await tester.runAsync(AppDatabase.openInMemory);
      await tester.runAsync(() async {
        await LyricsCacheDao(db!).upsert(
          LyricsDocument(
            videoId: 'preview_vid_01',
            source: LyricsSource.lrclib,
            originProvider: LyricsSource.lrclib,
            synced: true,
            lines: const [
              LyricLine(timestampMs: 0, text: 'First drifting line in space'),
              LyricLine(timestampMs: 4000, text: 'Second active synced line'),
              LyricLine(timestampMs: 9000, text: 'Third upcoming verse line'),
              LyricLine(timestampMs: 14000, text: 'Fourth fading bottom line'),
            ],
            rawLrc:
                '[00:00.00]First drifting line in space\n'
                '[00:04.00]Second active synced line\n'
                '[00:09.00]Third upcoming verse line\n'
                '[00:14.00]Fourth fading bottom line',
          ),
        );
      });

      final httpClient = MockClient((req) async {
        if (req.url.path.contains('/youtubei/v1/player')) {
          return http.Response(
            jsonEncode({
              'playabilityStatus': {'status': 'OK'},
              'streamingData': {
                'expiresInSeconds': '3600',
                'adaptiveFormats': [
                  {
                    'itag': 251,
                    'url': 'https://example.invalid/audio.webm',
                    'mimeType': 'audio/webm; codecs="opus"',
                    'bitrate': 128000,
                  },
                ],
              },
              'videoDetails': {
                'videoId': 'preview_vid_01',
                'title': 'Drifting Lines',
                'author': 'Sample Artist',
                'lengthSeconds': '180',
              },
            }),
            200,
            headers: const {'content-type': 'application/json; charset=utf-8'},
          );
        }
        return http.Response('{}', 200);
      });

      final app = AppState(
        uiMode: UiMode.real,
        database: db,
        audioEngine: FakeAudioEngine(),
        httpClient: httpClient,
        settingsStore: InMemorySettingsStore(),
      );
      await tester.runAsync(() async {
        await app.init();
        await app.settings.setPreference('ytmLyricsPreviewEnabled', true);
        await app.playback.play(
          const Track(
            videoId: 'preview_vid_01',
            title: 'Drifting Lines',
            artists: [ArtistRef(name: 'Sample Artist')],
            duration: Duration(minutes: 3),
          ),
          origin: QueueOrigin.home,
        );
        await app.lyrics.fetchForCurrentTrack();
      });

      var openedFullLyrics = 0;
      try {
        await tester.pumpWidget(
          MaterialApp(
            theme: AppTheme.buildDarkTheme(app.palette.palette),
            home: Scaffold(
              body: Align(
                alignment: Alignment.centerRight,
                child: SizedBox(
                  width: 340,
                  height: 900,
                  child: QueueDrawerContent(
                    appState: app,
                    strings: AppStrings.en,
                    accentColor: const Color(0xFF7B9CFF),
                    onClose: () {},
                    onLyrics: () => openedFullLyrics++,
                    onOpenNowPlaying: () {},
                  ),
                ),
              ),
            ),
          ),
        );
        await tester.pumpAndSettle();

        final surfaceFinder = find.byKey(
          const ValueKey('queue-lyrics-preview-surface'),
        );
        expect(surfaceFinder, findsOneWidget);

        // Resting state: completely frameless, transparent, zero border, zero BackdropFilter.
        final restingBox = tester.widget<AnimatedContainer>(surfaceFinder);
        final restingDeco = restingBox.decoration! as BoxDecoration;
        expect(restingDeco.color, Colors.transparent);
        expect(restingDeco.border, isNull);
        expect(restingDeco.boxShadow, isNull);
        expect(find.byType(BackdropFilter), findsNothing);

        // Soft vertical edge dissolve via ShaderMask (BlendMode.dstIn).
        final mask = tester.widget<ShaderMask>(
          find.byKey(const ValueKey('queue-lyrics-preview-mask')),
        );
        expect(mask.blendMode, BlendMode.dstIn);

        // Pointer hover reveals only a gentle ~4% white translucent wash.
        final gesture = await tester.createGesture(
          kind: PointerDeviceKind.mouse,
        );
        await gesture.addPointer(location: Offset.zero);
        addTearDown(gesture.removePointer);
        await gesture.moveTo(tester.getCenter(surfaceFinder));
        await tester.pumpAndSettle();

        final hoveredBox = tester.widget<AnimatedContainer>(surfaceFinder);
        final hoveredDeco = hoveredBox.decoration! as BoxDecoration;
        expect(hoveredDeco.color, Colors.white.withValues(alpha: 0.04));
        expect(hoveredDeco.border, isNull);

        // Moving pointer away returns cleanly to 100% transparent.
        await gesture.moveTo(Offset.zero);
        await tester.pumpAndSettle();
        final unhoveredDeco =
            tester.widget<AnimatedContainer>(surfaceFinder).decoration!
                as BoxDecoration;
        expect(unhoveredDeco.color, Colors.transparent);

        // Clicking opens full lyrics view.
        await tester.tap(surfaceFinder);
        await tester.pumpAndSettle();
        expect(openedFullLyrics, 1);
        expect(tester.takeException(), isNull);
      } finally {
        tester.view.resetPhysicalSize();
        tester.view.resetDevicePixelRatio();
        await tester.pumpWidget(const SizedBox.shrink());
        await tester.runAsync(() async {
          await app.dispose();
          await db?.close();
          httpClient.close();
        });
      }
    },
  );

  testWidgets(
    'Desktop shell extends ShoreBackdrop / PerformanceBackdrop / ambient gradient behind transparent right sidebar at 1440x900',
    (WidgetTester tester) async {
      tester.view.physicalSize = const Size(1440, 900);
      tester.view.devicePixelRatio = 1.0;

      final db = await tester.runAsync(AppDatabase.openInMemory);
      final credStore = InMemoryCredentialStore();
      final httpClient = MockClient((_) async => http.Response('{}', 200));
      final app = AppState(
        uiMode: UiMode.real,
        database: db,
        credentialStore: credStore,
        audioEngine: FakeAudioEngine(),
        httpClient: httpClient,
        settingsStore: InMemorySettingsStore(),
      );
      await tester.runAsync(() async {
        await app.init();
        await app.settings.addAccount(
          SavedAccount(
            id: 'acct_bg_test',
            displayName: 'Backdrop Tester',
            authCredentials: 'SAPISID=test_bg_cookie',
            addedAt: DateTime.utc(2026),
          ),
        );
        await app.home.refresh();
      });

      try {
        await tester.pumpWidget(
          ProductionApp(appState: app, enableStartupSplash: false),
        );
        await tester.pump();
        await tester.pump(const Duration(milliseconds: 800));

        // 1. On Home, ShoreBackdrop spans behind BOTH HomeScreen and QueueDrawerContent.
        final shoreFinder = find.byType(ShoreBackdrop);
        expect(shoreFinder, findsOneWidget);
        expect(
          find.descendant(of: shoreFinder, matching: find.byType(HomeScreen)),
          findsOneWidget,
        );
        expect(
          find.descendant(
            of: shoreFinder,
            matching: find.byType(QueueDrawerContent),
          ),
          findsOneWidget,
        );

        // Right sidebar container is transparent and QueueCurtain prelayers are cleared at rest.
        final queuePanel = find.byKey(const ValueKey('desktop-queue-panel'));
        expect(queuePanel, findsOneWidget);
        final panelContainer = tester.widget<Container>(
          find
              .descendant(of: queuePanel, matching: find.byType(Container))
              .first,
        );
        final panelDeco = panelContainer.decoration! as BoxDecoration;
        expect(panelDeco.color, Colors.transparent);
        expect(find.byKey(const ValueKey('queue-layer-0')), findsNothing);
        expect(find.byKey(const ValueKey('queue-layer-1')), findsNothing);

        // 2. Switching to Explore unmounts ShoreBackdrop and shows dynamic ambient backdrop behind right sidebar.
        await tester.tap(find.text(AppStrings.en.navExplore));
        await tester.pump();
        await tester.pump(const Duration(milliseconds: 400));
        expect(find.byType(ShoreBackdrop), findsNothing);
        final ambientFinder = find.byKey(
          const ValueKey('desktop-ambient-backdrop'),
        );
        expect(ambientFinder, findsOneWidget);
        expect(
          find.descendant(
            of: ambientFinder,
            matching: find.byType(QueueDrawerContent),
          ),
          findsOneWidget,
        );

        // 3. Performance Mode on Home extends PerformanceBackdrop behind right sidebar with zero BackdropFilter.
        await tester.tap(find.text(AppStrings.en.navHome));
        await tester.pump();
        await tester.pump(const Duration(milliseconds: 400));
        await tester.runAsync(() => app.settings.setPerformanceMode(true));
        await tester.pump();
        await tester.pump(const Duration(milliseconds: 400));
        final perfFinder = find.byType(PerformanceBackdrop);
        expect(perfFinder, findsOneWidget);
        expect(
          find.descendant(
            of: perfFinder,
            matching: find.byType(QueueDrawerContent),
          ),
          findsOneWidget,
        );
        expect(find.byType(BackdropFilter), findsNothing);
        expect(tester.takeException(), isNull);
      } finally {
        tester.view.resetPhysicalSize();
        tester.view.resetDevicePixelRatio();
        await tester.pumpWidget(const SizedBox.shrink());
        await tester.runAsync(() async {
          await app.dispose();
          await db?.close();
          httpClient.close();
        });
      }
    },
  );
}
