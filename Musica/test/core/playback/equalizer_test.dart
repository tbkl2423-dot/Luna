import 'package:flutter_test/flutter_test.dart';
import 'package:ytmusic_client/core/playback/equalizer.dart';

void main() {
  group('bandsToAf', () {
    test('returns empty string when EQ is off regardless of loudness trim (applied via native mpv volume)', () {
      expect(bandsToAf(EqualizerSettings.flat, loudnessTrimDb: 0.0), '');
      expect(bandsToAf(EqualizerSettings.flat, loudnessTrimDb: -3.5), '');
      expect(bandsToAf(EqualizerSettings.flat, loudnessTrimDb: 2.0), '');
    });

    test('elides 0 dB bands and returns empty when EQ is enabled but flat', () {
      final flatEnabled = EqualizerPresets.flat.toSettings(enabled: true);
      expect(bandsToAf(flatEnabled, loudnessTrimDb: 0.0), '');
      expect(bandsToAf(flatEnabled, loudnessTrimDb: -1.25), '');
    });

    test('emits format=floatp,lavfi=[equalizer=...] without unavailable FFmpeg volume filter', () {
      final eq = EqualizerSettings(
        enabled: true,
        bandGainsDb: const [4.0, 0.0, -2.5, 0.0, 0.0, 1.25, 0.0, 0.0, 0.0, 3.0],
        presetName: null,
      );

      final af = bandsToAf(eq, loudnessTrimDb: -2.4);
      expect(
        af,
        'format=floatp,lavfi=['
        'equalizer=f=31:t=q:w=1:g=4,'
        'equalizer=f=125:t=q:w=1:g=-2.5,'
        'equalizer=f=1000:t=q:w=1:g=1.25,'
        'equalizer=f=16000:t=q:w=1:g=3]',
      );
      expect(af, isNot(contains('volume=')));
      expect(af, isNot(contains('lavfi-anb')));
    });

    test('clamps band gains strictly to [-12, +12] dB and handles non-finite values', () {
      final eq = EqualizerSettings(
        enabled: true,
        bandGainsDb: const [
          25.0,
          -30.0,
          double.nan,
          double.infinity,
          0.0,
          0.0,
          0.0,
          0.0,
          0.0,
          0.0,
        ],
      );

      expect(eq.bandGainsDb[0], 12.0);
      expect(eq.bandGainsDb[1], -12.0);
      expect(eq.bandGainsDb[2], 0.0);
      expect(eq.bandGainsDb[3], 0.0);
      expect(
        bandsToAf(eq),
        'format=floatp,lavfi=[equalizer=f=31:t=q:w=1:g=12,equalizer=f=62:t=q:w=1:g=-12]',
      );
    });
  });

  group('EqualizerPresets & serialization', () {
    test('provides 6 immutable 10-band presets and round-trips JSON', () {
      expect(EqualizerPresets.all.map((p) => p.name).toList(), [
        'Flat',
        'Bass Boost',
        'Vocal',
        'Acoustic',
        'Electronic',
        'Late Night',
      ]);
      for (final preset in EqualizerPresets.all) {
        expect(preset.bandGainsDb, hasLength(10));
        final settings = preset.toSettings(enabled: true);
        expect(() => settings.bandGainsDb[0] = 9.0, throwsUnsupportedError);
        final roundTripped = EqualizerSettings.fromJson(settings.toJson());
        expect(roundTripped, settings);
      }
    });
  });
}
