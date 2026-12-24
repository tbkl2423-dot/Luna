import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:material_ui/material_ui.dart';
import 'package:ytmusic_client/core/config/settings_store.dart';
import 'package:ytmusic_client/core/playback/motor_con_apple.dart';
import 'package:ytmusic_client/core/storage/app_database.dart';
import 'package:ytmusic_client/state/app_state.dart';
import 'package:ytmusic_client/state/models/models.dart';
import 'package:ytmusic_client/ui/escritorio.dart';
import 'package:ytmusic_client/ui/i18n/app_strings.dart';
import 'package:ytmusic_client/ui/screens/settings_screen.dart';
import 'package:ytmusic_client/ui/theme/app_theme.dart';
import 'package:ytmusic_client/ui/widgets/app_controls.dart';

import '../helpers/app_de_apple_falsa.dart';
import '../helpers/fake_audio_engine.dart';

/// Usuario (2026-12-23): «el boton de ajustes, algunos ajustes no funcionan».
void main() {
  testWidgets('en el escritorio, cada interruptor que se ve cambia algo', (
    tester,
  ) async {
    Escritorio.activo = true;
    final db = await tester.runAsync(AppDatabase.openInMemory);
    final app = AppState(
      uiMode: UiMode.real,
      database: db,
      audioEngine: FakeAudioEngine(),
      httpClient: MockClient((_) async => http.Response('{}', 200)),
      settingsStore: InMemorySettingsStore(),
    );
    await tester.runAsync(() => app.init());
    tester.view.physicalSize = const Size(960, 6000);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    try {
      await tester.pumpWidget(
        MaterialApp(
          theme: AppTheme.buildDarkTheme(app.palette.palette),
          home: Scaffold(
            body: ListenableBuilder(
              listenable: Listenable.merge([app.settings, app.playback]),
              builder: (_, _) =>
                  SettingsScreen(appState: app, strings: AppStrings.es),
            ),
          ),
        ),
      );
      // Al abrir, la pagina termina de acomodarse antes de recibir clics.
      for (var k = 0; k < 6; k++) {
        await tester.pump(const Duration(milliseconds: 500));
      }
      for (final no in ['Idioma', 'English', 'Playlists del menú']) {
        expect(find.text(no), findsNothing, reason: no);
      }
      bool vale(int i) => tester
          .widgetList<AppToggle>(find.byType(AppToggle))
          .elementAt(i)
          .value;
      final muertos = <String>[];
      final n = find.byType(AppToggle).evaluate().length;
      expect(n, greaterThan(6));
      for (var i = 0; i < n; i++) {
        final w = tester
            .widgetList<AppToggle>(find.byType(AppToggle))
            .elementAt(i);
        if (w.onChanged == null) continue; // se ve apagado: depende de otro
        final antes = vale(i);
        for (var vez = 0; vez < 2; vez++) {
          await tester.tap(
            find
                .descendant(
                  of: find.byType(AppToggle).at(i),
                  matching: find.byType(GestureDetector),
                )
                .first,
            warnIfMissed: false,
          );
          for (var k = 0; k < 6; k++) {
            await tester.runAsync(
              () => Future<void>.delayed(const Duration(milliseconds: 5)),
            );
            await tester.pump(const Duration(milliseconds: 120));
          }
          if (find.byType(AppToggle).evaluate().length != n) break;
          if (vez == 0 && vale(i) == antes)
            muertos.add('$i ${w.semanticLabel}');
          if (vez == 0 && vale(i) == antes) break;
        }
      }
      expect(muertos, isEmpty);
      expect(tester.takeException(), isNull);
    } finally {
      Escritorio.activo = false;
      await tester.pumpWidget(const SizedBox());
      await tester.runAsync(() async {
        app.dispose();
        await db?.close();
      });
    }
  });

  testWidgets('con Apple se elige si suena su app o Sona', (tester) async {
    Escritorio.activo = true;
    final db = await tester.runAsync(AppDatabase.openInMemory);
    final deApple = AppFalsa();
    final app = AppState(
      uiMode: UiMode.real,
      database: db,
      audioEngine: MotorConApple(FakeAudioEngine(), deApple),
      httpClient: MockClient((_) async => http.Response('{}', 200)),
      settingsStore: InMemorySettingsStore(),
    );
    await tester.runAsync(() => app.init());
    tester.view.physicalSize = const Size(960, 6000);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    try {
      await tester.pumpWidget(
        MaterialApp(
          theme: AppTheme.buildDarkTheme(app.palette.palette),
          home: Scaffold(
            body: ListenableBuilder(
              listenable: Listenable.merge([app.settings, app.playback]),
              builder: (_, _) =>
                  SettingsScreen(appState: app, strings: AppStrings.es),
            ),
          ),
        ),
      );
      final cual = find.byKey(const Key('settings_sonido_apple'));
      await tester.pump(const Duration(seconds: 1));
      expect(cual, findsNothing);
      app.ponerApple(activa: true);
      await tester.runAsync(
        () => app.settings.setPauseAnimationsWhenUnfocused(true),
      );
      await tester.pump(const Duration(seconds: 1));
      expect(app.apple.conSuApp, isTrue);
      await tester.tap(cual);
      await tester.pump(const Duration(seconds: 1));
      expect(app.settings.sonidoDeApple, isFalse);
      expect((app.apple.conSuApp, deApple.dicho.last), (false, 'suelta'));
      app.ponerApple(activa: false);
    } finally {
      Escritorio.activo = false;
      await tester.pumpWidget(const SizedBox());
      await tester.runAsync(app.dispose);
    }
  });
}
