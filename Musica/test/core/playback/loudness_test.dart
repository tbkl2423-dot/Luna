import 'dart:math' as math;

import 'package:flutter_test/flutter_test.dart';
import 'package:ytmusic_client/core/playback/loudness.dart';

void main() {
  group('volumeTrimDbFromLoudness', () {
    test('returns 0.0 for null and non-finite inputs', () {
      expect(volumeTrimDbFromLoudness(null), 0.0);
      expect(volumeTrimDbFromLoudness(double.nan), 0.0);
      expect(volumeTrimDbFromLoudness(double.infinity), 0.0);
      expect(volumeTrimDbFromLoudness(double.negativeInfinity), 0.0);
    });

    test('normalizes 0.0 without negative zero', () {
      final result = volumeTrimDbFromLoudness(0.0);
      expect(result, 0.0);
      expect(result.isNegative, isFalse);
    });

    test('maps loud positive values to attenuation and quiet negative values to boost', () {
      expect(volumeTrimDbFromLoudness(4.5), closeTo(-4.5, 1e-9));
      expect(volumeTrimDbFromLoudness(-3.2), closeTo(3.2, 1e-9));
    });

    test('clamps strictly to default and custom bounds', () {
      expect(volumeTrimDbFromLoudness(50.0), -24.0);
      expect(volumeTrimDbFromLoudness(-50.0), 24.0);
      expect(volumeTrimDbFromLoudness(10.0, minDb: -6.0, maxDb: 6.0), -6.0);
      expect(volumeTrimDbFromLoudness(-10.0, minDb: -6.0, maxDb: 6.0), 6.0);
    });

    test('is monotonically non-increasing across loudnessDb range', () {
      var previous = volumeTrimDbFromLoudness(-40.0);
      for (var db = -39.5; db <= 40.0; db += 0.5) {
        final current = volumeTrimDbFromLoudness(db);
        expect(current, lessThanOrEqualTo(previous));
        previous = current;
      }
    });

    test('throws ArgumentError when minDb > maxDb', () {
      expect(
        () => volumeTrimDbFromLoudness(0.0, minDb: 5.0, maxDb: -5.0),
        throwsArgumentError,
      );
    });
  });

  group('effectiveMpvVolume', () {
    test('scales user volume accurately under mpv cubic dB curve', () {
      expect(
        effectiveMpvVolume(userVolume01: 1.0, loudnessTrimDb: 0.0),
        closeTo(100.0, 1e-6),
      );
      expect(
        effectiveMpvVolume(userVolume01: 1.0, loudnessTrimDb: -6.0),
        closeTo(79.432823, 1e-4),
      );
      expect(
        effectiveMpvVolume(userVolume01: 1.0, loudnessTrimDb: 6.0),
        closeTo(125.892541, 1e-4),
      );
      expect(
        effectiveMpvVolume(userVolume01: 1.0, loudnessTrimDb: 24.0),
        closeTo(251.188643, 1e-4),
      );
    });

    test(
      'respects mute (0 volume) and clamps non-finite/out-of-range inputs',
      () {
        expect(
          effectiveMpvVolume(userVolume01: 0.0, loudnessTrimDb: 12.0),
          0.0,
        );
        expect(
          effectiveMpvVolume(userVolume01: double.nan, loudnessTrimDb: 6.0),
          0.0,
        );
        expect(
          effectiveMpvVolume(
            userVolume01: 1.0,
            loudnessTrimDb: double.infinity,
          ),
          closeTo(100.0, 1e-6),
        );
        expect(
          effectiveMpvVolume(userVolume01: 1.0, loudnessTrimDb: 50.0),
          lessThanOrEqualTo(kMaxMpvVolume),
        );
      },
    );
  });

  group('uiVolumeToMpvVolume', () {
    test(
      'maps 0->0, 1->100, and preserves audible low-end curve across 0..1',
      () {
        expect(uiVolumeToMpvVolume(0.0), 0.0);
        expect(uiVolumeToMpvVolume(-0.4), 0.0);
        expect(uiVolumeToMpvVolume(double.nan), 0.0);
        expect(uiVolumeToMpvVolume(1.0), closeTo(100.0, 1e-6));
        expect(uiVolumeToMpvVolume(1.5), closeTo(100.0, 1e-6));

        // Check every half-percent step, including the midpoint transition.
        var prev = uiVolumeToMpvVolume(0.0);
        for (var i = 1; i <= 200; i++) {
          final position = i / 200.0;
          final v = uiVolumeToMpvVolume(position);
          expect(v, greaterThan(prev));
          if (position >= .5) {
            expect(v, closeTo(100 * math.pow(position, .40), 1e-8));
          }
          prev = v;
        }
      },
    );
    test('Low volume remains adjustable after track normalization', () {
      double gainDb(double position, {double trim = 0}) {
        final native = effectiveMpvVolume(
          userVolume01: position,
          loudnessTrimDb: trim,
        );
        return 60 * math.log(native / 100) / math.ln10;
      }

      expect(gainDb(.05), closeTo(-21.5, .1));
      expect(gainDb(.10), closeTo(-16.32, .01));
      expect(gainDb(.15), closeTo(-13.89, .02));
      expect(gainDb(.15, trim: -6), closeTo(gainDb(.15) - 6, .001));
      expect(gainDb(.155) - gainDb(.15), inExclusiveRange(.1, .25));
      expect(gainDb(.5), closeTo(-7.225, .01));
    });
  });
}
