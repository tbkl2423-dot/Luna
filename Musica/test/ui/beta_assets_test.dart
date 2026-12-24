import 'dart:ui' as ui;

import 'package:flutter_test/flutter_test.dart';
import 'package:ytmusic_client/core/innertube/auth.dart';
import 'package:ytmusic_client/core/config/settings_store.dart';
import 'package:ytmusic_client/state/settings_state.dart';
import 'package:ytmusic_client/ui/i18n/app_strings.dart';

void main() {
  test(
    'Existing language preferences fall back to the English catalog',
    () async {
      final store = InMemorySettingsStore();
      await store.writeAll({'localeCode': 'fr', 'performanceMode': true});
      final settings = SettingsState(
        auth: SapisidHashAuth(store: InMemoryCredentialStore()),
        settingsStore: store,
      );
      addTearDown(settings.dispose);
      await settings.reloadFromStore();
      expect(settings.localeCode, 'en');
      expect(settings.performanceMode, isTrue);
      await settings.setLocaleCode('es');
      expect(settings.localeCode, 'en');
      expect(AppStrings.ofCode('fr'), same(AppStrings.en));
      expect(AppStrings.ofCode('en').navSettings, 'Settings');
    },
  );

  for (final name in ['dawn', 'shore', 'resonance']) {
    testWidgets('Bundled $name shader produces visible pixels', (tester) async {
      final result = await tester.runAsync(() async {
        final fx = await ui.FragmentProgram.fromAsset('shaders/$name.frag');
        final shader = fx.fragmentShader();
        final values = name == 'dawn'
            ? <double>[48, 24, .3, 0, .5, .5]
            : <double>[
                48,
                24,
                2.0,
                .25,
                .4,
                .1,
                .2,
                .85,
                .25,
                .22,
                .95,
                .75,
                .68,
                .5,
                .5,
                0,
                0,
                if (name == 'resonance') ...[0, 0, 0, 0] else 5,
                0,
              ];
        try {
          for (final (index, value) in values.indexed) {
            shader.setFloat(index, value);
          }
          final recorder = ui.PictureRecorder();
          ui.Canvas(recorder).drawRect(
            const ui.Rect.fromLTWH(0, 0, 48, 24),
            ui.Paint()..shader = shader,
          );
          final picture = recorder.endRecording();
          try {
            final image = await picture.toImage(48, 24);
            try {
              final data = await image.toByteData();
              if (data == null) return false;
              final colors = <int>{};
              for (var i = 0; i < data.lengthInBytes; i += 4) {
                if (data.getUint8(i + 3) > 0) colors.add(data.getUint32(i));
              }
              return colors.length > 1;
            } finally {
              image.dispose();
            }
          } finally {
            picture.dispose();
          }
        } finally {
          shader.dispose();
        }
      });
      expect(result, isTrue);
    });
  }
}
