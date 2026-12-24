import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:material_ui/material_ui.dart';
import 'package:ytmusic_client/core/innertube/auth.dart';
import 'package:ytmusic_client/main.dart';
import 'package:ytmusic_client/state/app_state.dart';
import 'package:ytmusic_client/state/models/models.dart';

import 'helpers/fake_audio_engine.dart';
import 'helpers/signed_in_credential_store.dart';

void main() {
  testWidgets(
    'DebugApp renders bootstrap info, Phase 2 playback controls, and navigation slots',
    (WidgetTester tester) async {
      tester.view.physicalSize = const Size(1280, 1200);
      tester.view.devicePixelRatio = 1.0;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);

      final appState = AppState(
        uiMode: UiMode.debug,
        credentialStore: InMemoryCredentialStore(),
        httpClient: MockClient((_) async => http.Response('{}', 200)),
        audioEngine: FakeAudioEngine(),
      );
      await tester.runAsync(() => appState.init());
      addTearDown(() => tester.runAsync(appState.dispose));

      await tester.pumpWidget(buildRootApp(appState));

      expect(find.text('Mode: UI=debug'), findsOneWidget);
      expect(find.text('AppState.init: true'), findsOneWidget);
      expect(find.text('Auth: anonymous (cookies=0)'), findsOneWidget);
      expect(
        find.text('Watchtime gate: setting=false, define=false'),
        findsOneWidget,
      );
      expect(find.text('Playback'), findsWidgets);
      expect(find.text('HomeFeed'), findsOneWidget);
      expect(find.text('Queue'), findsOneWidget);
      expect(find.text('Recreate Engine'), findsOneWidget);

      await tester.tap(find.text('Recreate Engine'));
      await tester.pump();
      expect(find.textContaining('Engine instance #2'), findsOneWidget);
      expect(
        find.textContaining('Gate: OFF (zero pings emitted)'),
        findsOneWidget,
      );

      // Verify Lyrics tab renders real Phase 6 LyricsDebugScreen.
      await tester.tap(find.text('Lyrics'));
      await tester.pumpAndSettle();
      expect(find.text('Lyrics Waterfall'), findsOneWidget);

      // Verify Palette tab renders real Phase 6 PaletteDebugScreen.
      await tester.tap(find.text('Palette'));
      await tester.pumpAndSettle();
      expect(find.text('Pure-Dart Cover-Art Palette'), findsOneWidget);
      expect(find.text('dominant'), findsOneWidget);

      // Verify Analytics tab renders live SQLite AnalyticsState summary.
      await tester.tap(find.text('Analytics'));
      await tester.pumpAndSettle();
      expect(find.text('Summary (All Time)'), findsOneWidget);
      expect(find.text('7 Days'), findsOneWidget);
      expect(find.text('30 Days'), findsOneWidget);
      expect(find.text('All Time'), findsOneWidget);
      expect(find.textContaining('Total Listened: 0s (0ms)'), findsOneWidget);

      // Verify Downloads tab renders real Phase 4 DownloadsDebugScreen.
      await tester.tap(find.text('Downloads'));
      await tester.pumpAndSettle();
      expect(find.text('Clear All'), findsOneWidget);
      expect(find.textContaining('Total Storage:'), findsOneWidget);

      // Verify Links tab renders real Phase 6 LinksDebugScreen.
      await tester.dragUntilVisible(
        find.text('Links'),
        find.byType(ListView).first,
        const Offset(-250, 0),
      );
      await tester.tap(find.text('Links'));
      await tester.pumpAndSettle();
      expect(find.text('YouTube / YT Music Link Bridge'), findsOneWidget);
      expect(find.text('Play Now'), findsOneWidget);

      // Verify Sync tab renders real Phase 5 SyncDebugScreen.
      await tester.dragUntilVisible(
        find.text('Sync'),
        find.byType(ListView).first,
        const Offset(-250, 0),
      );
      await tester.tap(find.text('Sync'));
      await tester.pumpAndSettle();
      expect(find.text('PocketBase Cross-Device Sync'), findsOneWidget);
      expect(find.text('Save URL'), findsOneWidget);
      expect(find.text('Test Connection'), findsOneWidget);
      expect(find.text('Sync Now'), findsOneWidget);
    },
  );

  testWidgets('ProductionApp renders cleanly when UI=real/production', (
    WidgetTester tester,
  ) async {
    tester.view.physicalSize = const Size(1280, 800);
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

    await tester.pumpWidget(buildRootApp(appState));
    await tester.pumpAndSettle();

    expect(find.text('Sona'), findsOneWidget);
    expect(find.text('Home'), findsOneWidget);
    expect(find.text('Settings'), findsOneWidget);
  });
}
