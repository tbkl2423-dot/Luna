import 'dart:ui';

import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:material_ui/material_ui.dart';
import 'package:ytmusic_client/core/config/app_config.dart';
import 'package:ytmusic_client/core/config/settings_store.dart';
import 'package:ytmusic_client/core/storage/app_database.dart';
import 'package:ytmusic_client/core/storage/listening_session_dao.dart';
import 'package:ytmusic_client/core/util/util.dart';
import 'package:ytmusic_client/state/app_state.dart';
import 'package:ytmusic_client/state/models/models.dart';
import 'package:ytmusic_client/ui/i18n/app_strings.dart';
import 'package:ytmusic_client/ui/screens/analytics_screen.dart';
import 'package:ytmusic_client/ui/theme/app_theme.dart';

import '../helpers/fake_audio_engine.dart';
import '../helpers/signed_in_credential_store.dart';

void main() {
  test('AppStrings uses proper English singular and plural forms', () {
    const s = AppStrings.en;
    expect(s.playsCount(0), '0 plays');
    expect(s.playsCount(1), '1 play');
    expect(s.playsCount(5), '5 plays');
    expect(s.streakValue(1), '1 day');
    expect(s.streakValue(3), '3 days');
    expect(s.kpiUniqueTracks(1), '1 unique track');
    expect(s.kpiUniqueTracks(4), '4 unique tracks');
    expect(s.kpiUniqueArtists(1), '1 artist');
    expect(s.kpiUniqueArtists(2), '2 artists');
    expect(s.listeningByAccountSubtitle(1), '1 saved account');
    expect(s.listeningByAccountSubtitle(2), '2 saved accounts');
    expect(s.trackCountLabel(1), '1 track');
    expect(s.trackCountLabel(2), '2 tracks');

    expect(
      s.trackListeningStats(const Duration(minutes: 18, seconds: 20), 5),
      '18m · 5 plays',
    );
    expect(
      s.trackListeningStats(const Duration(hours: 1, minutes: 2), 1),
      '1h 2m · 1 play',
    );
    expect(
      s.trackListeningStats(const Duration(seconds: 45), 1, playsFirst: true),
      '1 play · 45s',
    );
    expect(
      s.formatDurationDetailed(const Duration(minutes: 3, seconds: 42)),
      '3m 42s',
    );
    expect(
      s.formatAccountListeningDuration(const Duration(seconds: 45)),
      '45s',
    );
    expect(s.formatAccountListeningDuration(Duration.zero), '0m');
    expect(s.outcomeLabel('completed'), 'Completed');
    expect(s.outcomeLabel('open'), 'In progress');
  });

  for (final size in [const Size(1440, 900), const Size(390, 844)]) {
    testWidgets(
      'Statistics filters saved profiles without changing playback at $size',
      (tester) async {
        tester.view.devicePixelRatio = 1;
        tester.view.physicalSize = size;
        addTearDown(tester.view.resetDevicePixelRatio);
        addTearDown(tester.view.resetPhysicalSize);
        final db = (await tester.runAsync(AppDatabase.openInMemory))!;
        final app = AppState(
          uiMode: UiMode.real,
          config: AppConfig(maxRetries: 0, bootstrapVisitorData: false),
          credentialStore: signedInCredentialStore(
            id: 'main',
            displayName: 'Sam',
          ),
          settingsStore: InMemorySettingsStore(),
          httpClient: MockClient((_) async => http.Response('{}', 200)),
          audioEngine: FakeAudioEngine(),
          database: db,
        );
        await tester.runAsync(app.init);
        addTearDown(() => tester.runAsync(app.dispose));
        await tester.runAsync(() async {
          await app.settings.addAccount(
            SavedAccount(
              id: 'other',
              displayName: 'Studio',
              authCredentials: 'SAPISID=other',
              addedAt: DateTime.utc(2026),
            ),
          );
          final dao = ListeningSessionDao(db);
          for (final (id, minutes) in [('main', 2), ('other', 4)]) {
            final start = DateTime.now().toUtc().subtract(
              Duration(minutes: minutes + 1),
            );
            final ms = start.millisecondsSinceEpoch;
            await dao.insertCompletedSession(
              ListeningSessionRecord(
                id: generateUuidV7Hex32(now: start),
                accountId: id,
                provider: 'youtubeMusic',
                videoId: 'track-$id',
                title: 'Song $id',
                artistLabel: 'Artist $id',
                startedAtMs: ms,
                endedAtMs: ms + minutes * 60000,
                activeMs: minutes * 60000,
                source: AnalyticsSource.home,
                offline: false,
                outcome: PlayEventOutcome.completed,
                deviceId: db.deviceId,
                appVersion: '1.1.0',
                createdAtMs: ms,
                updatedAtMs: ms,
              ),
            );
          }
          await app.analytics.refresh();
        });
        await tester.pumpWidget(
          MaterialApp(
            theme: AppTheme.buildDarkTheme(TrackPalette.fallback),
            home: Scaffold(
              body: AnalyticsScreen(appState: app, strings: AppStrings.en),
            ),
          ),
        );
        await tester.pumpAndSettle();
        // Luna: el año que cuenta Apple sale en su tarjeta y se quita con la cuenta.
        app.ponerCuentasDeMusica([
          (
            id: 'apple',
            nombre: 'Apple Music',
            repaso: (
              anio: '2026',
              leido: '23/12/2026',
              artistas: [(nombre: 'Lacrimosa', minutos: 2097)],
              canciones: [
                (titulo: 'Locos', artista: 'Leon', veces: 27, track: null),
              ],
              listas: [(nombre: 'Gym', minutos: 1050)],
              generos: ['Metal'],
            ),
          ),
        ], 'apple');
        await tester.pumpAndSettle();
        expect(find.text('Tu 2026 en Apple Music'), findsOneWidget);
        expect(find.text('2,097 min'), findsOneWidget);
        expect(find.text('27 plays'), findsOneWidget);
        expect(find.text('1,050 min'), findsOneWidget);
        app.ponerCuentasDeMusica(const [], null);
        await tester.pumpAndSettle();
        expect(find.text('Tu 2026 en Apple Music'), findsNothing);
        final trigger = find.byKey(const Key('analytics-account-scope'));
        final tabs = find.byKey(const Key('analytics_timeframe_sliding_tabs'));
        final menu = find.byKey(const Key('analytics-filter-menu'));
        if (size.width > 800) {
          expect(
            tester.getCenter(trigger).dy,
            closeTo(tester.getCenter(tabs).dy, 1),
          );
          expect(
            tester.getTopLeft(tabs).dx - tester.getTopRight(trigger).dx,
            closeTo(10, 1),
          );
        }
        expect(app.analytics.current.activeListening.inMinutes, 6);
        await tester.tap(trigger);
        await tester.pumpAndSettle();
        expect(tester.getBottomRight(menu).dx, lessThan(size.width));
        expect(
          tester.getTopLeft(menu).dy - tester.getBottomLeft(trigger).dy,
          closeTo(6, 1),
        );
        final highlight = find.byKey(const Key('analytics-filter-highlight'));
        final first = find.byKey(const Key('analytics-filter-all'));
        final sam = find.byKey(const Key('analytics-filter-main'));
        expect(
          find.descendant(of: menu, matching: find.text('Active')),
          findsOneWidget,
        );
        final mouse = await tester.createGesture(kind: PointerDeviceKind.mouse);
        await mouse.addPointer(location: Offset.zero);
        addTearDown(mouse.removePointer);
        await mouse.down(tester.getCenter(first));
        await mouse.moveTo(tester.getCenter(sam));
        await tester.pump();
        await tester.pump(const Duration(milliseconds: 80));
        expect(
          tester.getCenter(highlight).dy,
          inExclusiveRange(
            tester.getCenter(first).dy,
            tester.getCenter(sam).dy,
          ),
        );
        await mouse.up();
        await tester.pumpAndSettle();
        expect(menu, findsNothing);
        expect(app.analytics.selectedAccountId, 'main');
        expect(app.settings.activeAccount?.id, 'other');
        expect(app.analytics.current.activeListening.inMinutes, 2);
        expect(app.analytics.homeSessions.single.accountId, 'other');
        await tester.tap(find.text('7 Days'));
        await tester.pumpAndSettle();
        expect(app.analytics.selectedAccountId, 'main');
        await tester.tap(trigger);
        await tester.pumpAndSettle();
        await tester.sendKeyEvent(LogicalKeyboardKey.end);
        await tester.sendKeyEvent(LogicalKeyboardKey.enter);
        await tester.pumpAndSettle();
        expect(app.analytics.selectedAccountId, 'other');
        expect(app.analytics.timeframe, AnalyticsTimeframe.last7Days);
        expect(app.analytics.current.activeListening.inMinutes, 4);
        await tester.tap(trigger);
        await tester.pumpAndSettle();
        await tester.sendKeyEvent(LogicalKeyboardKey.home);
        await tester.sendKeyEvent(LogicalKeyboardKey.escape);
        await tester.pumpAndSettle();
        expect(menu, findsNothing);
        expect(app.analytics.selectedAccountId, 'other');
        await tester.tap(trigger);
        await tester.pumpAndSettle();
        await tester.tap(first);
        await tester.pumpAndSettle();
        expect(app.analytics.current.activeListening.inMinutes, 6);
        expect(app.analytics.allAccounts, isTrue);
        await tester.tap(trigger);
        await tester.pumpAndSettle();
        await tester.tap(sam);
        await tester.pumpAndSettle();
        await tester.runAsync(() => app.settings.removeAccount('main'));
        await tester.pumpAndSettle();
        expect(app.analytics.allAccounts, isTrue);
        expect(app.settings.activeAccount?.id, 'other');
        expect(tester.takeException(), isNull);
      },
    );

    testWidgets(
      'AnalyticsScreen shows track duration + plays, sorts by Time or Plays, keeps stats visible on hover, and orders Daily Listening chronologically at $size',
      (tester) async {
        tester.view.devicePixelRatio = 1;
        tester.view.physicalSize = size;
        addTearDown(tester.view.resetDevicePixelRatio);
        addTearDown(tester.view.resetPhysicalSize);

        final client = MockClient((_) async => http.Response('{}', 200));
        addTearDown(client.close);

        final db = await tester.runAsync(AppDatabase.openInMemory);
        expect(db, isNotNull);

        final app = AppState(
          uiMode: UiMode.real,
          config: AppConfig(maxRetries: 0, bootstrapVisitorData: false),
          credentialStore: signedInCredentialStore(),
          settingsStore: InMemorySettingsStore(),
          httpClient: client,
          audioEngine: FakeAudioEngine(),
          database: db,
        );
        await tester.runAsync(app.init);
        addTearDown(() => tester.runAsync(app.dispose));
        await tester.runAsync(() => app.settings.setPerformanceMode(true));

        final sessionDao = ListeningSessionDao(db!);

        final todayUtc = DateTime.now().toUtc();
        final baseDay = DateTime.utc(
          todayUtc.year,
          todayUtc.month,
          todayUtc.day,
          12,
        );

        Future<void> seedSession({
          required String videoId,
          required String title,
          required String artist,
          required DateTime startedUtc,
          required int activeMs,
          PlayEventOutcome outcome = PlayEventOutcome.completed,
        }) {
          final startedMs = startedUtc.millisecondsSinceEpoch;
          return sessionDao.insertCompletedSession(
            ListeningSessionRecord(
              id: generateUuidV7Hex32(now: startedUtc),
              videoId: videoId,
              title: title,
              artistLabel: artist,
              startedAtMs: startedMs,
              endedAtMs: startedMs + activeMs,
              activeMs: activeMs,
              trackDurationMs: 200000,
              source: AnalyticsSource.home,
              offline: false,
              outcome: outcome,
              deviceId: db.deviceId,
              appVersion: '1.1.0',
              createdAtMs: startedMs,
              updatedAtMs: startedMs + activeMs,
            ),
          );
        }

        await tester.runAsync(() async {
          // Track 1: 1 long play (1h 2m) -> #1 by time, #2 by plays.
          await seedSession(
            videoId: 'vid_long_0001',
            title: 'Extended Mix',
            artist: 'Katsura',
            startedUtc: baseDay,
            activeMs: const Duration(hours: 1, minutes: 2).inMilliseconds,
          );
          // Track 2: 3 shorter plays (3 x 4m = 12m) -> #2 by time, #1 by plays.
          for (var i = 0; i < 3; i++) {
            await seedSession(
              videoId: 'vid_many_0002',
              title: 'Radio Hit',
              artist: 'Bershy',
              startedUtc: baseDay.subtract(Duration(days: i + 1)),
              activeMs: const Duration(minutes: 4).inMilliseconds,
            );
          }
          // Sub-minute play 16 days ago (verifies newest-window slicing on narrow screens
          // and non-zero-min tooltip formatting on active bars).
          await seedSession(
            videoId: 'vid_short_003',
            title: 'Quick Intro',
            artist: '',
            startedUtc: baseDay.subtract(const Duration(days: 4)),
            activeMs: const Duration(seconds: 25).inMilliseconds,
            outcome: PlayEventOutcome.skipped,
          );
          // Seed 16 extra days across the last 20 days so 30-day window has > 14 days.
          for (var d = 5; d <= 20; d++) {
            await seedSession(
              videoId: 'vid_many_0002',
              title: 'Radio Hit',
              artist: 'Bershy',
              startedUtc: baseDay.subtract(Duration(days: d)),
              activeMs: const Duration(minutes: 2).inMilliseconds,
            );
          }
          await app.analytics.refresh();
        });

        await tester.pumpWidget(
          MaterialApp(
            theme: AppTheme.buildDarkTheme(TrackPalette.fallback),
            home: Scaffold(
              body: AnalyticsScreen(appState: app, strings: AppStrings.en),
            ),
          ),
        );
        await tester.pumpAndSettle();

        // Even one saved profile can be isolated from older unassigned plays.
        expect(
          find.byKey(const Key('analytics-account-scope')),
          findsOneWidget,
        );

        // Daily Listening bars must be chronological (oldest left -> newest right)
        // and include today's bucket (newest), NEVER slicing away today!
        final todayKey =
            '${baseDay.year.toString().padLeft(4, '0')}-'
            '${baseDay.month.toString().padLeft(2, '0')}-'
            '${baseDay.day.toString().padLeft(2, '0')}';
        final fourDaysAgo = baseDay.subtract(const Duration(days: 4));
        final olderKey =
            '${fourDaysAgo.year.toString().padLeft(4, '0')}-'
            '${fourDaysAgo.month.toString().padLeft(2, '0')}-'
            '${fourDaysAgo.day.toString().padLeft(2, '0')}';

        final todayTooltip = find.byWidgetPredicate(
          (w) => w is Tooltip && (w.message?.startsWith(todayKey) ?? false),
        );
        final olderTooltip = find.byWidgetPredicate(
          (w) => w is Tooltip && (w.message?.startsWith(olderKey) ?? false),
        );
        expect(todayTooltip, findsOneWidget);
        expect(olderTooltip, findsOneWidget);

        // Older day must appear to the LEFT of today (chronological left-to-right).
        expect(
          tester.getCenter(olderTooltip).dx,
          lessThan(tester.getCenter(todayTooltip).dx),
        );

        // Sub-minute day tooltip must show exact seconds ("25s · 1 play"), never "0 min" or "1 plays".
        final subMinTooltip = tester.widget<Tooltip>(olderTooltip);
        expect(subMinTooltip.message, contains('25s'));
        expect(subMinTooltip.message, contains('1 play'));
        expect(subMinTooltip.message, isNot(contains('0 min')));
        expect(subMinTooltip.message, isNot(contains('1 plays')));

        // Scroll to Top Tracks card.
        final scrollable = find.byType(Scrollable).first;
        await tester.scrollUntilVisible(
          find.byKey(const ValueKey('analytics_top_track_vid_long_0001')),
          200,
          scrollable: scrollable,
        );
        await tester.pumpAndSettle();

        // Top Tracks displays BOTH listening duration AND properly pluralized play count!
        final longKey = find.byKey(
          const ValueKey('analytics_top_track_vid_long_0001'),
        );
        final manyKey = find.byKey(
          const ValueKey('analytics_top_track_vid_many_0002'),
        );
        expect(
          find.descendant(of: longKey, matching: find.text('1h 2m · 1 play')),
          findsOneWidget,
        );
        expect(
          find.descendant(of: manyKey, matching: find.text('44m · 19 plays')),
          findsOneWidget,
        );
        expect(find.textContaining('1 plays'), findsNothing);

        // Default sort is by Time: Extended Mix (1h 2m) above Radio Hit (44m).
        expect(
          tester.getTopLeft(longKey).dy,
          lessThan(tester.getTopLeft(manyKey).dy),
        );

        // Hovering a Top Track row must NOT hide its stats or cause layout jump.
        final beforeRect = tester.getRect(
          find.descendant(of: longKey, matching: find.text('Extended Mix')),
        );
        final mouse = await tester.createGesture(kind: PointerDeviceKind.mouse);
        addTearDown(mouse.removePointer);
        await mouse.addPointer(location: Offset.zero);
        await mouse.moveTo(tester.getCenter(longKey));
        await tester.pumpAndSettle();
        expect(
          find.descendant(of: longKey, matching: find.text('1h 2m · 1 play')),
          findsOneWidget,
        );
        final afterRect = tester.getRect(
          find.descendant(of: longKey, matching: find.text('Extended Mix')),
        );
        expect(afterRect.width, closeTo(beforeRect.width, 0.5));

        // Switching sort toggle to Plays puts Radio Hit (19 plays) above Extended Mix (1 play).
        await tester.ensureVisible(
          find.byKey(const Key('analytics_top_tracks_sort')),
        );
        await tester.pumpAndSettle();
        await tester.tap(
          find.descendant(
            of: find.byKey(const Key('analytics_top_tracks_sort')),
            matching: find.text('Plays'),
          ),
        );
        await tester.pumpAndSettle();
        expect(
          find.descendant(of: manyKey, matching: find.text('19 plays · 44m')),
          findsOneWidget,
        );
        expect(
          find.descendant(of: longKey, matching: find.text('1 play · 1h 2m')),
          findsOneWidget,
        );
        expect(
          tester.getTopLeft(manyKey).dy,
          lessThan(tester.getTopLeft(longKey).dy),
        );

        // Scroll to Recent Sessions: empty artist falls back to 'Unknown artist', never raw videoId.
        await tester.scrollUntilVisible(
          find.text('Recent Sessions'),
          200,
          scrollable: scrollable,
        );
        await tester.scrollUntilVisible(
          find.textContaining('Unknown artist · 25s ·'),
          200,
          scrollable: scrollable,
        );
        await tester.pumpAndSettle();
        expect(find.textContaining('vid_short_003'), findsNothing);
        expect(find.text('Skipped'), findsWidgets);

        expect(tester.takeException(), isNull);
      },
    );

    testWidgets(
      'Recent Sessions paginates all history via circular left/right arrows and Clear All Data confirms before wiping at $size',
      (tester) async {
        tester.view.devicePixelRatio = 1;
        tester.view.physicalSize = size;
        addTearDown(tester.view.resetDevicePixelRatio);
        addTearDown(tester.view.resetPhysicalSize);

        final client = MockClient((_) async => http.Response('{}', 200));
        addTearDown(client.close);

        final db = (await tester.runAsync(AppDatabase.openInMemory))!;
        final app = AppState(
          uiMode: UiMode.real,
          config: AppConfig(maxRetries: 0, bootstrapVisitorData: false),
          credentialStore: signedInCredentialStore(),
          settingsStore: InMemorySettingsStore(),
          httpClient: client,
          audioEngine: FakeAudioEngine(),
          database: db,
        );
        await tester.runAsync(app.init);
        addTearDown(() => tester.runAsync(app.dispose));
        await tester.runAsync(() => app.settings.setPerformanceMode(true));

        final dao = ListeningSessionDao(db);
        final baseUtc = DateTime.now().toUtc();
        await tester.runAsync(() async {
          // Seed 23 sessions spanning 3 pages (10 + 10 + 3).
          for (var i = 1; i <= 23; i++) {
            final started = baseUtc.subtract(Duration(minutes: i * 5));
            final ms = started.millisecondsSinceEpoch;
            await dao.insertCompletedSession(
              ListeningSessionRecord(
                id: generateUuidV7Hex32(now: started),
                accountId: app.settings.activeAccount?.id,
                provider: 'youtubeMusic',
                videoId: 'paged_vid_${i.toString().padLeft(2, '0')}',
                title: 'Paged Track $i',
                artistLabel: 'Artist $i',
                startedAtMs: ms,
                endedAtMs: ms + 60000,
                activeMs: 60000,
                trackDurationMs: 180000,
                source: AnalyticsSource.home,
                offline: false,
                outcome: PlayEventOutcome.completed,
                deviceId: db.deviceId,
                appVersion: '1.1.0',
                createdAtMs: ms,
                updatedAtMs: ms + 60000,
              ),
            );
          }
          await app.analytics.refresh();
        });

        await tester.pumpWidget(
          MaterialApp(
            theme: AppTheme.buildDarkTheme(TrackPalette.fallback),
            home: Scaffold(
              body: AnalyticsScreen(appState: app, strings: AppStrings.en),
            ),
          ),
        );
        await tester.pumpAndSettle();

        final scrollable = find.byType(Scrollable).first;
        final recentCard = find.byKey(const Key('recent_sessions_card'));
        final prevBtn = find.byKey(const Key('recent_sessions_prev_page'));
        final nextBtn = find.byKey(const Key('recent_sessions_next_page'));
        final indicator = find.byKey(
          const Key('recent_sessions_page_indicator'),
        );

        await tester.scrollUntilVisible(nextBtn, 220, scrollable: scrollable);
        await tester.pumpAndSettle();

        // Page 1 of 3 shows newest 10 sessions (Paged Track 1..10).
        expect(find.text('1 / 3'), findsOneWidget);
        expect(
          find.descendant(of: recentCard, matching: find.text('Paged Track 1')),
          findsOneWidget,
        );
        expect(
          find.descendant(
            of: recentCard,
            matching: find.text('Paged Track 11'),
          ),
          findsNothing,
        );

        // Next page -> Page 2 of 3 (Paged Track 11..20).
        await tester.tap(nextBtn);
        await tester.runAsync(
          () => Future<void>.delayed(const Duration(milliseconds: 30)),
        );
        await tester.pumpAndSettle();
        expect(find.text('2 / 3'), findsOneWidget);
        expect(
          find.descendant(
            of: recentCard,
            matching: find.text('Paged Track 11'),
          ),
          findsOneWidget,
        );
        expect(
          find.descendant(of: recentCard, matching: find.text('Paged Track 1')),
          findsNothing,
        );

        // Next page -> Page 3 of 3 (oldest 3: Paged Track 21..23).
        await tester.tap(nextBtn);
        await tester.runAsync(
          () => Future<void>.delayed(const Duration(milliseconds: 30)),
        );
        await tester.pumpAndSettle();
        expect(find.text('3 / 3'), findsOneWidget);
        expect(
          find.descendant(
            of: recentCard,
            matching: find.text('Paged Track 23'),
          ),
          findsOneWidget,
        );
        expect(
          find.descendant(
            of: recentCard,
            matching: find.text('Paged Track 11'),
          ),
          findsNothing,
        );

        // Previous page -> back to Page 2 of 3.
        await tester.tap(prevBtn);
        await tester.runAsync(
          () => Future<void>.delayed(const Duration(milliseconds: 30)),
        );
        await tester.pumpAndSettle();
        expect(indicator, findsOneWidget);
        expect(find.text('2 / 3'), findsOneWidget);
        expect(
          find.descendant(
            of: recentCard,
            matching: find.text('Paged Track 11'),
          ),
          findsOneWidget,
        );

        // Scroll to Clear All Data card at the very bottom.
        final clearBtn = find.byKey(
          const Key('analytics_clear_all_data_button'),
        );
        await tester.scrollUntilVisible(clearBtn, 200, scrollable: scrollable);
        await tester.pumpAndSettle();

        // 1. Tap Clear All Data -> dialog opens; Cancel keeps all 23 sessions intact.
        await tester.tap(clearBtn);
        await tester.pumpAndSettle();
        expect(
          find.text(AppStrings.en.clearAllDataDialogTitle),
          findsOneWidget,
        );
        expect(
          find.text(AppStrings.en.clearAllDataDialogMessage),
          findsOneWidget,
        );
        await tester.tap(
          find.byKey(const Key('analytics_cancel_clear_all_data')),
        );
        await tester.pumpAndSettle();
        expect(app.analytics.totalRecentSessions, 23);

        // 2. Tap Clear All Data -> confirm Delete All wipes SQLite + state cleanly.
        await tester.tap(clearBtn);
        await tester.pumpAndSettle();
        await tester.tap(
          find.byKey(const Key('analytics_confirm_clear_all_data')),
        );
        await tester.pump();
        await tester.runAsync(
          () => Future<void>.delayed(const Duration(milliseconds: 60)),
        );
        await tester.pumpAndSettle();
        expect(app.analytics.totalRecentSessions, 0);
        expect(app.analytics.current.activeListening, Duration.zero);
        expect(app.analytics.pagedRecentSessions, isEmpty);
        expect(find.text(AppStrings.en.noSessionsYet), findsOneWidget);
        expect(tester.takeException(), isNull);
      },
    );
  }
}
