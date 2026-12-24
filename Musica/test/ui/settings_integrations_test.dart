import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:material_ui/material_ui.dart';
import 'package:ytmusic_client/core/config/settings_store.dart';
import 'package:ytmusic_client/core/hotkeys/global_hotkeys_bridge.dart';
import 'package:ytmusic_client/core/storage/app_database.dart';
import 'package:ytmusic_client/state/app_state.dart';
import 'package:ytmusic_client/state/models/models.dart';
import 'package:ytmusic_client/ui/i18n/app_strings.dart';
import 'package:ytmusic_client/ui/screens/settings_screen.dart';
import 'package:ytmusic_client/ui/theme/app_theme.dart';

import '../helpers/fake_audio_engine.dart';

final class _RecordingHotkeysBridge implements GlobalHotkeysBridge {
  Set<GlobalHotkeyAction> nextRejected = const {};
  void Function(GlobalHotkeyAction action)? handler;

  @override
  bool get isSupported => true;

  @override
  void setActionHandler(void Function(GlobalHotkeyAction action)? handler) {
    this.handler = handler;
  }

  @override
  Future<GlobalHotkeysSyncResult> applyConfig(
    HotkeyBindingsConfig config,
  ) async => GlobalHotkeysSyncResult(rejectedActions: nextRejected);

  @override
  Future<void> unregisterAll() async {}

  @override
  Future<void> toggleWindowVisibility() async {}
}

void main() {
  testWidgets(
    'SettingsScreen renders fade toggle, Discord RPC, Scrobbling, and Global Hotkeys with conflict warnings and zero overflow at 1440x900 and 390x844',
    (WidgetTester tester) async {
      final db = await tester.runAsync(AppDatabase.openInMemory);
      final httpClient = MockClient((_) async => http.Response('{}', 200));
      final hotkeysBridge = _RecordingHotkeysBridge()
        ..nextRejected = {GlobalHotkeyAction.toggleWindow};
      final app = AppState(
        uiMode: UiMode.real,
        database: db,
        audioEngine: FakeAudioEngine(),
        httpClient: httpClient,
        settingsStore: InMemorySettingsStore(),
        globalHotkeysBridge: hotkeysBridge,
      );
      await tester.runAsync(() => app.init());

      try {
        // Enable hotkeys with an OS conflict AND a duplicate shortcut conflict.
        await tester.runAsync(() async {
          await app.hotkeys.setEnabled(true);
          await app.hotkeys.setBinding(
            GlobalHotkeyAction.nextTrack,
            kDefaultGlobalHotkeyBindings[GlobalHotkeyAction.playPause],
          );
        });

        for (final size in const [Size(1440, 900), Size(390, 844)]) {
          tester.view.physicalSize = size;
          tester.view.devicePixelRatio = 1.0;

          await tester.pumpWidget(
            MaterialApp(
              key: ValueKey(size),
              theme: AppTheme.buildDarkTheme(app.palette.palette),
              home: Scaffold(
                body: SettingsScreen(appState: app, strings: AppStrings.en),
              ),
            ),
          );
          await tester.pumpAndSettle();

          final scrollable = find.byType(Scrollable).first;
          Future<double> scrollToKey(Key key) async {
            await tester.scrollUntilVisible(
              find.byKey(key),
              300,
              scrollable: scrollable,
            );
            await tester.pumpAndSettle();
            expect(find.byKey(key), findsOneWidget);
            return Scrollable.of(tester.element(find.byKey(key)))
                    .position
                    .pixels +
                tester.getTopLeft(find.byKey(key)).dy;
          }

          final generalY = await scrollToKey(
            const Key('settings_smooth_pause_fade_toggle'),
          );
          await scrollToKey(const Key('settings_copy_diagnostics_button'));
          expect(app.buildDiagnosticsReport(), contains('Sona Diagnostics'));
          final hotkeysY = await scrollToKey(
            const Key('settings_global_hotkeys_card'),
          );
          await scrollToKey(const Key('hotkey_duplicate_warning_playPause'));
          await scrollToKey(const Key('hotkey_os_conflict_toggleWindow'));
          final discordY = await scrollToKey(
            const Key('settings_discord_rpc_card'),
          );
          expect(
            find.byKey(const Key('settings_discord_app_id_field')),
            findsNothing,
          );
          final scrobblingY = await scrollToKey(
            const Key('settings_scrobbling_card'),
          );
          expect(hotkeysY, greaterThan(generalY));
          expect(discordY, greaterThan(hotkeysY));
          expect(scrobblingY, greaterThan(discordY));
          expect(tester.takeException(), isNull);
        }

        // Interactive recorder starts on tap and cancels cleanly on Escape.
        final recorderBtn = find.byKey(const Key('hotkey_recorder_muteToggle'));
        await tester.scrollUntilVisible(
          recorderBtn,
          -200,
          scrollable: find.byType(Scrollable).first,
        );
        await tester.pumpAndSettle();
        await tester.tap(recorderBtn);
        await tester.pumpAndSettle();
        expect(app.hotkeys.isRecordingSuspended, isTrue);
        expect(
          find.text(AppStrings.en.globalHotkeysPressPrompt),
          findsOneWidget,
        );

        await tester.sendKeyEvent(LogicalKeyboardKey.escape);
        await tester.pumpAndSettle();
        expect(app.hotkeys.isRecordingSuspended, isFalse);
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
