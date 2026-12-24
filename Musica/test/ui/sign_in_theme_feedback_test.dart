import 'dart:async';
import 'dart:convert';

import 'package:flutter/gestures.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:material_ui/material_ui.dart';
import 'package:ytmusic_client/core/config/app_config.dart';
import 'package:ytmusic_client/core/config/settings_store.dart';
import 'package:ytmusic_client/core/innertube/auth.dart';
import 'package:ytmusic_client/core/storage/app_database.dart';
import 'package:ytmusic_client/core/storage/sqlite_settings_store.dart';
import 'package:ytmusic_client/main.dart';
import 'package:ytmusic_client/state/app_state.dart';
import 'package:ytmusic_client/state/models/models.dart';
import 'package:ytmusic_client/ui/screens/settings_screen.dart';
import 'package:ytmusic_client/ui/screens/sign_in_screen.dart';
import 'package:ytmusic_client/ui/i18n/app_strings.dart';
import 'package:ytmusic_client/ui/widgets/app_controls.dart';
import 'package:ytmusic_client/ui/widgets/feedback_dialog.dart';
import 'package:ytmusic_client/ui/widgets/motion/notice_stack.dart';
import 'package:ytmusic_client/ui/widgets/motion/tactile_reorder_list.dart';
import 'package:ytmusic_client/ui/widgets/player_motion.dart';
import 'package:ytmusic_client/ui/widgets/shore_backdrop.dart';

import '../helpers/fake_audio_engine.dart';

final class _FakeSignInLauncher implements GoogleSignInLauncher {
  _FakeSignInLauncher(this._result);

  final GoogleSignInResult? _result;
  int calls = 0;

  @override
  Future<GoogleSignInResult?> signIn({String? windowTitle}) async {
    calls++;
    return _result;
  }
}

final class _FakeFeedbackService implements FeedbackService {
  _FakeFeedbackService({this.failWith});

  FeedbackException? failWith;
  final List<FeedbackPayload> submitted = <FeedbackPayload>[];

  @override
  bool get isConfigured => true;

  @override
  Future<void> submit(FeedbackPayload payload) async {
    final err = failWith;
    if (err != null) throw err;
    submitted.add(payload);
  }
}

void main() {
  group('Sign-in gate, sign-out teardown, static theme, feedback, and volume', () {
    testWidgets(
      'First launch without accounts displays only full-screen Shore and Sign In actions, then transitions smoothly into main UI after sign-in',
      (tester) async {
        tester.view.physicalSize = const Size(1440, 900);
        tester.view.devicePixelRatio = 1.0;
        addTearDown(tester.view.resetPhysicalSize);
        addTearDown(tester.view.resetDevicePixelRatio);
        ShoreBackdrop.resetPersistedStateForTest();
        addTearDown(ShoreBackdrop.resetPersistedStateForTest);

        final googleLauncher = _FakeSignInLauncher(
          const GoogleSignInResult(cookieHeader: 'SAPISID=first_launch_token'),
        );
        final mockHttp = MockClient((req) async {
          if (req.url.path.endsWith('/account/account_menu')) {
            return http.Response(
              jsonEncode({
                'activeAccountHeaderRenderer': {
                  'accountName': {'simpleText': 'Alex Listener'},
                  'channelHandle': {'simpleText': '@alex'},
                },
              }),
              200,
              headers: const {
                'content-type': 'application/json; charset=utf-8',
              },
            );
          }
          return http.Response('{}', 200);
        });
        addTearDown(mockHttp.close);

        final app = AppState(
          uiMode: UiMode.real,
          config: AppConfig(bootstrapVisitorData: false),
          credentialStore: InMemoryCredentialStore(),
          settingsStore: InMemorySettingsStore(),
          googleSignInLauncher: googleLauncher,
          httpClient: mockHttp,
          audioEngine: FakeAudioEngine(),
        );
        await tester.runAsync(app.init);
        addTearDown(() => tester.runAsync(app.dispose));

        await tester.pumpWidget(buildRootApp(app));
        await tester.pumpAndSettle();

        // Only full-screen Shore + centered Sign In menu exist; no sidebar or player bar.
        expect(find.byType(SignInScreen), findsOneWidget);
        expect(
          find.byKey(const ValueKey('auth-shore-backdrop')),
          findsOneWidget,
        );
        expect(find.text('Sign In'), findsOneWidget);
        expect(find.text('Continue with Google'), findsOneWidget);
        expect(find.text('Continue with YouTube Music'), findsNothing);
        expect(find.textContaining('Continue with '), findsOneWidget);
        expect(find.byKey(const ValueKey('desktop-sidebar')), findsNothing);
        expect(find.byKey(const Key('global-search')), findsNothing);
        expect(find.byType(VolumeRail), findsNothing);

        // Sign in with Google -> smoothly transitions into main shell.
        await tester.tap(find.byKey(const ValueKey('sign-in-google')));
        await tester.pump();
        await tester.pump(const Duration(milliseconds: 250));
        expect(googleLauncher.calls, 1);
        expect(app.settings.accounts, hasLength(1));

        await tester.pumpAndSettle();
        expect(find.byType(SignInScreen), findsNothing);
        expect(find.byKey(const ValueKey('desktop-sidebar')), findsOneWidget);
        expect(find.byKey(const Key('global-search')), findsOneWidget);
        expect(tester.takeException(), isNull);
      },
    );

    testWidgets(
      'Signing out of the last account stops playback at 0ms and jumps directly to Sign In over Shore with zero intermediate anonymous shell',
      (tester) async {
        tester.view.physicalSize = const Size(1440, 900);
        tester.view.devicePixelRatio = 1.0;
        addTearDown(tester.view.resetPhysicalSize);
        addTearDown(tester.view.resetDevicePixelRatio);
        ShoreBackdrop.resetPersistedStateForTest();
        addTearDown(ShoreBackdrop.resetPersistedStateForTest);

        final fakeEngine = FakeAudioEngine();

        final mockHttp = MockClient((req) async {
          if (req.url.path.endsWith('/player')) {
            return http.Response(
              jsonEncode({
                'playabilityStatus': {'status': 'OK'},
                'videoDetails': {
                  'videoId': 'v_playing',
                  'title': 'Active Track',
                },
                'streamingData': {
                  'expiresInSeconds': '21600',
                  'adaptiveFormats': [
                    {
                      'itag': 251,
                      'url': 'https://rr1.googlevideo.com/videoplayback?id=v_playing',
                      'mimeType': 'audio/webm; codecs="opus"',
                      'bitrate': 142000,
                      'audioSampleRate': '48000',
                      'audioChannels': 2,
                    },
                  ],
                },
              }),
              200,
              headers: const {
                'content-type': 'application/json; charset=utf-8',
              },
            );
          }
          if (req.url.host.endsWith('googlevideo.com')) {
            return http.Response('', 206);
          }
          return http.Response('{}', 200);
        });
        addTearDown(mockHttp.close);

        final app = AppState(
          uiMode: UiMode.real,
          config: AppConfig(
            bootstrapVisitorData: false,
            verifyStreamReachability: false,
          ),
          credentialStore: InMemoryCredentialStore(),
          settingsStore: InMemorySettingsStore(),
          httpClient: mockHttp,
          audioEngine: fakeEngine,
        );
        await tester.runAsync(app.init);
        addTearDown(() => tester.runAsync(app.dispose));

        await tester.runAsync(() async {
          await app.settings.addAccount(
            SavedAccount(
              id: 'only_account',
              displayName: 'Solo Listener',
              handleOrEmail: '@solo',
              authCredentials: 'SAPISID=solo_token',
              addedAt: DateTime.utc(2026),
            ),
          );
          await app.playback.play(
            const Track(
              videoId: 'v_playing',
              title: 'Active Track',
              artists: [ArtistRef(name: 'Artist')],
              duration: Duration(minutes: 3),
            ),
            origin: QueueOrigin.home,
          );
        });
        expect(app.playback.snapshot.phase, PlaybackPhase.playing);

        await tester.pumpWidget(buildRootApp(app));
        await tester.pumpAndSettle();
        expect(find.byKey(const ValueKey('desktop-sidebar')), findsOneWidget);

        final slot = find.byKey(const ValueKey('bottom-player-slot'));
        expect(tester.getSize(slot).height, 92);
        // Open account switcher and sign out of the last account.
        await tester.tap(
          find.byKey(const ValueKey('profile-account-switcher')),
        );
        await tester.pumpAndSettle();
        await tester.tap(find.byKey(const ValueKey('remove-active-account')));
        await tester.pump();

        // At 0ms (first frame after tapping Sign Out): playback is stopped,
        // AppShell is immediately unmounted (no anonymous/empty-feed flash),
        // and SignInScreen appears directly over Shore.
        expect(app.settings.accounts, isEmpty);
        expect(app.playback.snapshot.phase, isNot(PlaybackPhase.playing));
        expect(app.playback.snapshot.track, isNull);
        expect(fakeEngine.stopCalls, greaterThanOrEqualTo(1));

        for (final stepMs in [0, 100, 200, 450]) {
          if (stepMs > 0) {
            await tester.pump(Duration(milliseconds: stepMs));
          }
          expect(find.byKey(const ValueKey('desktop-sidebar')), findsNothing);
          expect(slot, findsNothing);
          expect(find.text('Your discovery feed is empty'), findsNothing);
          expect(find.text('Anonymous'), findsNothing);
          expect(find.text('Sign in to load your playlists'), findsNothing);
          expect(
            find.byKey(const ValueKey('auth-shore-backdrop')),
            findsOneWidget,
          );
          expect(find.byType(SignInScreen), findsOneWidget);
        }

        await tester.pumpAndSettle();
        expect(find.byKey(const ValueKey('desktop-sidebar')), findsNothing);
        expect(find.byType(SignInScreen), findsOneWidget);
        expect(find.text('Sign In'), findsOneWidget);
        expect(find.text('Continue with Google'), findsOneWidget);
        expect(find.text('Continue with YouTube Music'), findsNothing);
        expect(find.textContaining('Continue with '), findsOneWidget);
        expect(tester.takeException(), isNull);
      },
    );

    testWidgets(
      'Settings renders 16-color animated Static Color theme picker, persists selection, and opens live Feedback modal with cooldown & toast',
      (tester) async {
        tester.view.physicalSize = const Size(1440, 900);
        tester.view.devicePixelRatio = 1.0;
        addTearDown(tester.view.resetPhysicalSize);
        addTearDown(tester.view.resetDevicePixelRatio);

        final db = await AppDatabase.openInMemory();
        addTearDown(db.close);
        final store = SqliteSettingsStore(database: db);
        final fakeFeedback = _FakeFeedbackService();
        final toastController = AppToastController();
        addTearDown(toastController.dispose);

        final app = AppState(
          uiMode: UiMode.real,
          database: db,
          settingsStore: store,
          credentialStore: InMemoryCredentialStore(),
          httpClient: MockClient((_) async => http.Response('{}', 200)),
          audioEngine: FakeAudioEngine(),
          feedbackService: fakeFeedback,
        );
        await tester.runAsync(app.init);
        addTearDown(() => tester.runAsync(app.dispose));
        await tester.runAsync(() async {
          await app.settings.addAccount(
            SavedAccount(
              id: 'theme_user',
              displayName: 'Theme Tester',
              authCredentials: 'SAPISID=theme_user',
              addedAt: DateTime.utc(2026),
            ),
          );
        });

        await tester.pumpWidget(
          MaterialApp(
            home: AppToastHost(
              controller: toastController,
              child: Scaffold(
                body: SettingsScreen(appState: app, strings: AppStrings.en),
              ),
            ),
          ),
        );
        await tester.pumpAndSettle();

        // No stray floating Performance Mode toggle in the Settings header.
        expect(
          find.descendant(
            of: find.byType(SettingsScreen),
            matching: find.byWidgetPredicate(
              (w) =>
                  w is AppToggle &&
                  w.semanticLabel == AppStrings.en.performanceModeTitle &&
                  w.key != const Key('settings_performance_mode_toggle'),
            ),
          ),
          findsNothing,
        );

        Future<void> scrollToCenter(Finder target) async {
          if (target.evaluate().isEmpty) {
            await tester.scrollUntilVisible(
              target,
              250,
              scrollable: find.byType(Scrollable).first,
            );
          }
          unawaited(
            Scrollable.ensureVisible(
              tester.element(target),
              alignment: 0.5,
              duration: Duration.zero,
            ),
          );
          await tester.pumpAndSettle();
        }

        // Starts in Dynamic (Album Art) mode with the 16-color palette collapsed.
        await scrollToCenter(find.byKey(const Key('theme-mode-static')));
        expect(find.text('Dynamic (Album Art)'), findsOneWidget);
        expect(find.text('Static Color'), findsOneWidget);
        expect(
          find.byKey(const Key('static-theme-palette-grid')),
          findsNothing,
        );

        // Tap Static Color -> animates open all 16 curated swatches.
        final staticBtn = find.byKey(const Key('theme-mode-static'));
        await scrollToCenter(staticBtn);
        await tester.tap(staticBtn);
        await tester.pumpAndSettle();
        expect(
          find.byKey(const Key('static-theme-palette-grid')),
          findsOneWidget,
        );
        expect(kStaticThemeColors, hasLength(16));
        for (final preset in kStaticThemeColors) {
          expect(
            find.byKey(Key('static-theme-color-${preset.id}')),
            findsOneWidget,
          );
        }

        // Choose Cobalt -> palette locks immediately and persists across reload.
        final cobaltSwatch = find.byKey(const Key('static-theme-color-cobalt'));
        await scrollToCenter(cobaltSwatch);
        await tester.tap(cobaltSwatch);
        await tester.pumpAndSettle();
        expect(app.settings.themeColorMode, ThemeColorMode.staticColor);
        expect(app.settings.staticThemeColorId, 'cobalt');
        expect(app.palette.isStaticOverrideActive, isTrue);
        expect(app.palette.palette.sourceUrl, 'static:cobalt');

        // Dynamic palette reset does NOT break static lock.
        app.palette.resetDefault();
        expect(app.palette.palette.sourceUrl, 'static:cobalt');

        // Reload from SQLite settings store preserves static color choice.
        await tester.runAsync(app.settings.reloadFromStore);
        expect(app.settings.themeColorMode, ThemeColorMode.staticColor);
        expect(app.settings.staticThemeColorId, 'cobalt');

        // Switch back to Dynamic (Album Art) -> collapses swatches and releases lock.
        final dynamicBtn = find.byKey(const Key('theme-mode-dynamic'));
        await scrollToCenter(dynamicBtn);
        await tester.tap(dynamicBtn);
        await tester.pumpAndSettle();
        expect(app.settings.themeColorMode, ThemeColorMode.dynamicAlbumArt);
        expect(app.palette.isStaticOverrideActive, isFalse);
        expect(
          find.byKey(const Key('static-theme-palette-grid')),
          findsNothing,
        );

        // Feedback button opens the live Feedback modal (placeholder text is gone).
        final feedbackBtn = find.byKey(const Key('settings_feedback_button'));
        await scrollToCenter(feedbackBtn);
        expect(feedbackBtn, findsOneWidget);
        await tester.tap(feedbackBtn);
        await tester.pumpAndSettle();
        expect(find.byKey(const Key('feedback_dialog')), findsOneWidget);
        expect(
          find.text('Feedback submission will be available soon.'),
          findsNothing,
        );
        expect(find.text('Bug Report'), findsOneWidget);
        expect(find.text('Feature Request'), findsOneWidget);
        expect(find.text('Suggestion'), findsOneWidget);
        expect(find.text('Other'), findsOneWidget);
        expect(
          find.text(
            'Only your message, app version, and OS version are sent. No account data, tokens, or listening history are included.',
          ),
          findsOneWidget,
        );
        expect(find.text('Prefer GitHub Issues?'), findsOneWidget);

        // Select Feature Request, enter a valid message + optional contact, and submit.
        await tester.tap(
          find.byKey(const ValueKey('feedback-category-feature')),
        );
        await tester.pump();
        await tester.enterText(
          find.byKey(const Key('feedback_message_field')),
          'Please add custom equalizer import and export.',
        );
        await tester.enterText(
          find.byKey(const Key('feedback_contact_field')),
          '@tester',
        );
        await tester.pump();
        expect(find.text('46 / 1500'), findsOneWidget);

        await tester.tap(find.byKey(const Key('feedback_submit_button')));
        await tester.pump();
        await tester.pump(const Duration(milliseconds: 250));

        expect(find.byKey(const Key('feedback_dialog')), findsNothing);
        expect(fakeFeedback.submitted, hasLength(1));
        expect(fakeFeedback.submitted.single.type, FeedbackType.feature);
        expect(
          fakeFeedback.submitted.single.message,
          'Please add custom equalizer import and export.',
        );
        expect(fakeFeedback.submitted.single.contact, '@tester');
        expect(find.text(AppStrings.en.feedbackSentToast), findsOneWidget);
        await tester.pumpAndSettle();

        // Re-opening Feedback immediately enforces the 30-minute cooldown.
        await tester.tap(feedbackBtn);
        await tester.pumpAndSettle();
        expect(
          find.byKey(const Key('feedback_cooldown_banner')),
          findsOneWidget,
        );
        expect(find.textContaining('30 minutes'), findsWidgets);
        await tester.tap(find.byKey(const Key('feedback_close_button')));
        await tester.pumpAndSettle();

        // GPL-3.0 legal notice & Open-source licenses button exist in About and updates.
        final licensesBtn = find.byKey(const Key('settings_licenses_button'));
        await scrollToCenter(licensesBtn);
        expect(licensesBtn, findsOneWidget);
        expect(find.textContaining('GNU GPL v3.0 only'), findsOneWidget);

        // Switching accounts while SettingsScreen stays mounted must resync
        // profile controllers instead of keeping the previous account's fields.
        await tester.runAsync(() async {
          await app.settings.setCustomProfile(
            displayName: 'Alpha Custom',
            avatarPath: 'https://example.invalid/alpha.png',
          );
          await app.settings.addAccount(
            SavedAccount(
              id: 'second_user',
              displayName: 'Second Account',
              authCredentials: 'SAPISID=second_user',
              addedAt: DateTime.utc(2026),
            ),
          );
        });
        await tester.pumpAndSettle();
        await tester.scrollUntilVisible(
          find.text('Profile'),
          -250,
          scrollable: find.byType(Scrollable).first,
        );
        await tester.pumpAndSettle();
        final fields = tester
            .widgetList<TextField>(find.byType(TextField))
            .toList();
        expect(fields[0].controller?.text, isEmpty);
        expect(fields[1].controller?.text, isEmpty);

        await tester.runAsync(() => app.settings.switchAccount('theme_user'));
        await tester.pumpAndSettle();
        expect(fields[0].controller?.text, 'Alpha Custom');
        expect(fields[1].controller?.text, 'https://example.invalid/alpha.png');
        expect(tester.takeException(), isNull);
      },
    );

    testWidgets(
      'Drag proxy paints foreground accent border over opaque queue rows and VolumeRail supports wheel fine-tuning',
      (tester) async {
        // 1. Verify tactileProxySurface renders its accent border on foreground.
        await tester.pumpWidget(
          MaterialApp(
            home: Scaffold(
              body: Center(
                child: SizedBox(
                  width: 300,
                  height: 60,
                  child: tactileProxySurface(
                    Container(color: const Color(0xFF1C1C22)),
                    1.0,
                    const Color(0xFFE5484D),
                  ),
                ),
              ),
            ),
          ),
        );
        final decorated = tester.widget<DecoratedBox>(
          find.byType(DecoratedBox).first,
        );
        expect(decorated.position, DecorationPosition.foreground);

        // Low volume uses one percent steps and half steps with Shift.
        double volume = 0.15;
        await tester.pumpWidget(
          MaterialApp(
            home: Scaffold(
              body: Center(
                child: StatefulBuilder(
                  builder: (context, setState) => VolumeRail(
                    volume: volume,
                    width: 124,
                    accentColor: Colors.pink,
                    onChanged: (next) => setState(() => volume = next),
                  ),
                ),
              ),
            ),
          ),
        );
        final center = tester.getCenter(find.byType(VolumeRail));
        final testPointer = TestPointer(1, PointerDeviceKind.mouse);
        await tester.sendEventToBinding(testPointer.hover(center));
        await tester.pump();
        expect(find.byKey(const Key('volume-percent-label')), findsOneWidget);
        expect(find.text('15%'), findsOneWidget);

        await tester.sendEventToBinding(
          testPointer.scroll(const Offset(0, -120)),
        );
        await tester.pump();
        expect(volume, closeTo(0.16, 1e-6));

        await tester.sendEventToBinding(
          testPointer.scroll(const Offset(0, 120)),
        );
        await tester.pump();
        expect(volume, closeTo(0.15, 1e-6));
        await tester.sendKeyDownEvent(LogicalKeyboardKey.shiftLeft);
        try {
          await tester.sendEventToBinding(
            testPointer.scroll(const Offset(0, -120)),
          );
          await tester.pump();
          expect(volume, .155);
          expect(find.text('15.5%'), findsOneWidget);

          // Starting a fine drag away from the thumb must not jump to 50%.
          final drag = await tester.startGesture(center);
          await drag.moveBy(const Offset(24.8, 0));
          await tester.pump();
          expect(volume, .205);
          await drag.up();
        } finally {
          await tester.sendKeyUpEvent(LogicalKeyboardKey.shiftLeft);
        }
      },
    );
    test('Volume nudges retain coarse steps above the low range', () {
      double up(double v, {bool fine = false}) =>
          VolumeRail.nudge(v, increase: true, keyboard: true, fine: fine);
      expect(up(.15), .16);
      expect(up(.15, fine: true), .155);
      expect(up(.30), .35);
      expect(up(1), 1);
      expect(VolumeRail.nudge(.5, increase: false), .48);
      expect(VolumeRail.nudge(.31, increase: false), .30);
      expect(VolumeRail.nudge(.30, increase: false), .29);
      expect(VolumeRail.nudge(0, increase: false), 0);
    });

    testWidgets(
      'Feedback modal renders cleanly at 390x844, preserves text on error, and opens GitHub Issues link',
      (tester) async {
        tester.view.physicalSize = const Size(390, 844);
        tester.view.devicePixelRatio = 1.0;
        addTearDown(tester.view.resetPhysicalSize);
        addTearDown(tester.view.resetDevicePixelRatio);

        final fakeFeedback = _FakeFeedbackService(
          failWith: const FeedbackException(
            FeedbackErrorCode.network,
            'Could not reach the feedback service. Check your connection and try again.',
          ),
        );
        final openedUrls = <String>[];
        final toastController = AppToastController();
        addTearDown(toastController.dispose);

        final app = AppState(
          uiMode: UiMode.real,
          settingsStore: InMemorySettingsStore(),
          credentialStore: InMemoryCredentialStore(),
          httpClient: MockClient((_) async => http.Response('{}', 200)),
          audioEngine: FakeAudioEngine(),
          feedbackService: fakeFeedback,
        );
        await tester.runAsync(app.init);
        addTearDown(() => tester.runAsync(app.dispose));

        await tester.pumpWidget(
          MaterialApp(
            home: AppToastHost(
              controller: toastController,
              child: Scaffold(
                body: Builder(
                  builder: (ctx) => Center(
                    child: OutlinedButton(
                      key: const Key('open-feedback-trigger'),
                      onPressed: () => showFeedbackDialog(
                        ctx,
                        appState: app,
                        strings: AppStrings.en,
                        openExternalUrl: (url) async {
                          openedUrls.add(url);
                          return true;
                        },
                      ),
                      child: const Text('Open'),
                    ),
                  ),
                ),
              ),
            ),
          ),
        );

        await tester.tap(find.byKey(const Key('open-feedback-trigger')));
        await tester.pumpAndSettle();
        expect(find.byKey(const Key('feedback_dialog')), findsOneWidget);

        await tester.enterText(
          find.byKey(const Key('feedback_message_field')),
          'Network failure should keep this text intact.',
        );
        await tester.pump();
        await tester.tap(find.byKey(const Key('feedback_submit_button')));
        await tester.pumpAndSettle();

        expect(find.byKey(const Key('feedback_error_banner')), findsOneWidget);
        expect(find.byKey(const Key('feedback_dialog')), findsOneWidget);
        expect(
          find.text('Network failure should keep this text intact.'),
          findsOneWidget,
        );
        expect(app.feedback.isOnCooldown, isFalse);

        final githubLink = find.byKey(const Key('feedback_github_issues_link'));
        await tester.ensureVisible(githubLink);
        await tester.pumpAndSettle();
        await tester.tap(githubLink);
        await tester.pumpAndSettle();
        expect(openedUrls, [kFeedbackGitHubIssuesUrl]);
        expect(tester.takeException(), isNull);
      },
    );

    testWidgets(
      'Pressing Space when idle after launch plays the last listened track, and ignores Space while a modal is open',
      (tester) async {
        tester.view.physicalSize = const Size(1440, 900);
        tester.view.devicePixelRatio = 1.0;
        addTearDown(tester.view.resetPhysicalSize);
        addTearDown(tester.view.resetDevicePixelRatio);
        ShoreBackdrop.resetPersistedStateForTest();
        addTearDown(ShoreBackdrop.resetPersistedStateForTest);

        final sharedSettingsStore = InMemorySettingsStore();
        final credStore = InMemoryCredentialStore();

        http.Client createMockClient() => MockClient((req) async {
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
                                            'videoId': 'v_last_song',
                                            'title': {
                                              'runs': [
                                                {'text': 'Midnight Echo'},
                                              ],
                                            },
                                            'longBylineText': {
                                              'runs': [
                                                {'text': 'Luna Waves'},
                                              ],
                                            },
                                            'lengthText': {
                                              'runs': [
                                                {'text': '3:20'},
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
              headers: const {
                'content-type': 'application/json; charset=utf-8',
              },
            );
          }
          if (req.url.path.endsWith('/player')) {
            return http.Response(
              jsonEncode({
                'playabilityStatus': {'status': 'OK'},
                'videoDetails': {
                  'videoId': 'v_last_song',
                  'title': 'Midnight Echo',
                },
                'streamingData': {
                  'expiresInSeconds': '21600',
                  'adaptiveFormats': [
                    {
                      'itag': 251,
                      'url': 'https://rr1.googlevideo.com/videoplayback?id=v_last_song',
                      'mimeType': 'audio/webm; codecs="opus"',
                      'bitrate': 142000,
                      'audioSampleRate': '48000',
                      'audioChannels': 2,
                    },
                  ],
                },
              }),
              200,
              headers: const {
                'content-type': 'application/json; charset=utf-8',
              },
            );
          }
          return http.Response('{}', 200);
        });

        // Session 1: Sign in and play a track so it is saved as lastPlayedTrack.
        final http1 = createMockClient();
        addTearDown(http1.close);
        final app1 = AppState(
          uiMode: UiMode.real,
          config: AppConfig(
            bootstrapVisitorData: false,
            verifyStreamReachability: false,
          ),
          settingsStore: sharedSettingsStore,
          credentialStore: credStore,
          httpClient: http1,
          audioEngine: FakeAudioEngine(),
        );
        await tester.runAsync(app1.init);
        await tester.runAsync(() async {
          await app1.settings.addAccount(
            SavedAccount(
              id: 'space_user',
              displayName: 'Space Listener',
              handleOrEmail: '@space',
              authCredentials: 'SAPISID=space_token',
              addedAt: DateTime.utc(2026),
            ),
          );
          await app1.playback.play(
            const Track(
              videoId: 'v_last_song',
              title: 'Midnight Echo',
              artists: [ArtistRef(name: 'Luna Waves')],
              duration: Duration(minutes: 3, seconds: 20),
            ),
            origin: QueueOrigin.home,
          );
          await app1.dispose();
        });

        // Session 2: Fresh app launch into AppShell while idle (nothing playing yet).
        final http2 = createMockClient();
        addTearDown(http2.close);
        final app2 = AppState(
          uiMode: UiMode.real,
          config: AppConfig(
            bootstrapVisitorData: false,
            verifyStreamReachability: false,
          ),
          settingsStore: sharedSettingsStore,
          credentialStore: credStore,
          httpClient: http2,
          audioEngine: FakeAudioEngine(),
        );
        await tester.runAsync(app2.init);
        addTearDown(() => tester.runAsync(app2.dispose));
        expect(app2.playback.snapshot.track, isNull);
        expect(app2.settings.lastPlayedTrack?.videoId, 'v_last_song');

        await tester.pumpWidget(buildRootApp(app2));
        await tester.pumpAndSettle();

        // Press Space on the main shell -> starts playing the last listened track!
        await tester.runAsync(() async {
          await tester.sendKeyDownEvent(LogicalKeyboardKey.space);
          await tester.sendKeyUpEvent(LogicalKeyboardKey.space);
          await Future<void>.delayed(const Duration(milliseconds: 120));
        });
        await tester.pumpAndSettle();

        expect(app2.playback.snapshot.track?.videoId, 'v_last_song');
        expect(app2.playback.snapshot.phase, PlaybackPhase.playing);

        // Press Space again -> pauses playback.
        await tester.runAsync(() async {
          await tester.sendKeyDownEvent(LogicalKeyboardKey.space);
          await tester.sendKeyUpEvent(LogicalKeyboardKey.space);
          await Future<void>.delayed(const Duration(milliseconds: 120));
        });
        await tester.pumpAndSettle();
        expect(app2.playback.snapshot.phase, PlaybackPhase.paused);

        // Open a modal dialog (Switch account) -> Space must NOT resume playback.
        await tester.tap(
          find.byKey(const ValueKey('profile-account-switcher')),
        );
        await tester.pumpAndSettle();
        await tester.runAsync(() async {
          await tester.sendKeyDownEvent(LogicalKeyboardKey.space);
          await tester.sendKeyUpEvent(LogicalKeyboardKey.space);
          await Future<void>.delayed(const Duration(milliseconds: 80));
        });
        await tester.pumpAndSettle();
        expect(app2.playback.snapshot.phase, PlaybackPhase.paused);
        await tester.pumpWidget(const SizedBox.shrink());
        expect(tester.takeException(), isNull);
      },
    );

    test('togglePlayPauseOrResumeLast falls back to remote listeningHistory on fresh sign-in', () async {
      final mockHttp = MockClient((req) async {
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
                                'musicShelfRenderer': {
                                  'title': {
                                    'runs': [
                                      {'text': 'Today'},
                                    ],
                                  },
                                  'contents': [
                                    {
                                      'musicResponsiveListItemRenderer': {
                                        'playlistItemData': {
                                          'videoId': 'v_history_1',
                                        },
                                        'flexColumns': [
                                          {
                                            'musicResponsiveListItemFlexColumnRenderer':
                                                {
                                                  'text': {
                                                    'runs': [
                                                      {
                                                        'text': 'Remote History Track',
                                                        'navigationEndpoint': {
                                                          'watchEndpoint': {
                                                            'videoId':
                                                                'v_history_1',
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
                                                        'text':
                                                            'History Artist',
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
            headers: const {'content-type': 'application/json; charset=utf-8'},
          );
        }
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
                                          'videoId': 'v_history_1',
                                          'title': {
                                            'runs': [
                                              {'text': 'Remote History Track'},
                                            ],
                                          },
                                          'longBylineText': {
                                            'runs': [
                                              {'text': 'History Artist'},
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
          return http.Response(
            jsonEncode({
              'playabilityStatus': {'status': 'OK'},
              'videoDetails': {
                'videoId': 'v_history_1',
                'title': 'Remote History Track',
              },
              'streamingData': {
                'expiresInSeconds': '21600',
                'adaptiveFormats': [
                  {
                    'itag': 251,
                    'url': 'https://rr1.googlevideo.com/videoplayback?id=v_history_1',
                    'mimeType': 'audio/webm; codecs="opus"',
                    'bitrate': 142000,
                    'audioSampleRate': '48000',
                    'audioChannels': 2,
                  },
                ],
              },
            }),
            200,
            headers: const {'content-type': 'application/json; charset=utf-8'},
          );
        }
        return http.Response('{}', 200);
      });
      addTearDown(mockHttp.close);

      final app = AppState(
        uiMode: UiMode.real,
        config: AppConfig(
          bootstrapVisitorData: false,
          verifyStreamReachability: false,
        ),
        credentialStore: InMemoryCredentialStore(),
        settingsStore: InMemorySettingsStore(),
        httpClient: mockHttp,
        audioEngine: FakeAudioEngine(),
      );
      await app.init();
      addTearDown(app.dispose);

      await app.settings.addAccount(
        SavedAccount(
          id: 'fresh_user',
          displayName: 'Fresh Listener',
          handleOrEmail: '@fresh',
          authCredentials: 'SAPISID=fresh_token',
          addedAt: DateTime.utc(2026),
        ),
      );
      expect(app.settings.lastPlayedTrack, isNull);
      expect(app.playback.snapshot.track, isNull);

      final res = await app.togglePlayPauseOrResumeLast();
      expect(res.ok, isTrue);
      expect(app.playback.snapshot.track?.videoId, 'v_history_1');
      expect(app.playback.snapshot.phase, PlaybackPhase.playing);
      expect(app.settings.lastPlayedTrack?.videoId, 'v_history_1');
    });
  });
}
