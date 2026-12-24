/// Pure loudness normalization math mapping InnerTube `loudnessDb` to bounded mpv volume trim (dB).
///
/// Ownership: `lib/core/playback/`. Pure Dart, no I/O.
///
/// Note: This is a bounded initial trim mapping based on YouTube's reported
/// `playerConfig.audioConfig.loudnessDb` offset relative to target loudness,
/// NOT an ITU-R BS.1770 loudness measurement or EBU R128 processor.
library;

import 'dart:math' as math;

/// Default lower/upper clamp bounds (in dB) applied to volume trim output.
const double kDefaultLoudnessTrimMinDb = -24.0;
const double kDefaultLoudnessTrimMaxDb = 24.0;

/// Maximum native mpv `volume` value configured via `volume-max=300`.
/// At `userVolume01 = 1.0`, `10^(+24 / 60) * 100 = 251.19 <= 300.0`.
const double kMaxMpvVolume = 300.0;

/// Maps an InnerTube `loudnessDb` value to a bounded volume trim offset in dB.
///
/// - `null` or non-finite values return `0.0` (no trim).
/// - Positive `loudnessDb` (louder than target) maps to negative attenuation.
/// - Negative `loudnessDb` (quieter than target) maps to positive boost.
/// - Strictly monotonically non-increasing in `loudnessDb` and clamped to
///   `[minDb, maxDb]`.
double volumeTrimDbFromLoudness(
  double? loudnessDb, {
  double minDb = kDefaultLoudnessTrimMinDb,
  double maxDb = kDefaultLoudnessTrimMaxDb,
}) {
  if (minDb > maxDb) {
    throw ArgumentError.value(minDb, 'minDb', 'Must be <= maxDb ($maxDb).');
  }
  if (loudnessDb == null || !loudnessDb.isFinite) {
    return 0.0;
  }

  final rawTrim = -loudnessDb;
  final clamped = rawTrim.clamp(minDb, maxDb).toDouble();
  // Avoid returning IEEE-754 negative zero (-0.0).
  return clamped == 0.0 ? 0.0 : clamped;
}

/// Converts the slider position to mpv's cubic software volume control.
///
/// The low-end lift adds 5.88 dB at 15% and tapers to zero with a flat
/// slope at 50%. The original upper range and hard mute stay unchanged.
double uiVolumeToMpvVolume(double uiVolume) {
  if (!uiVolume.isFinite || uiVolume <= 0.0) {
    return 0.0;
  }
  final position = math.min(uiVolume, 1.0);
  final base = 100.0 * math.pow(position, 0.40);
  if (position >= 0.5) return base;
  final distance = 1.0 - 2.0 * position;
  final liftDb = 12.0 * distance * distance;
  return base * math.pow(10.0, liftDb / 60.0);
}

/// Computes the native mpv `volume` property value (`0..maxMpvVolume`) combining
/// calibrated UI volume (`0..1` via [uiVolumeToMpvVolume]) with [loudnessTrimDb]
/// under mpv's cubic amplitude curve.
///
/// Verified against bundled `libmpv-2.dll` (`mpv v0.36.0`) PCM output:
/// `linearGain = (mpvVolume / 100)^3`, so `deltaDb = 60 * log10(scale)` ->
/// `scale = 10^(trimDb / 60)` (`79.43` = `-6.0 dB`, `125.89` = `+6.0 dB`).
/// Used instead of FFmpeg's `lavfi=[volume=...]` filter because `media_kit_libs_audio`
/// omits FFmpeg's `volume` filter from `libavfilter`.
double effectiveMpvVolume({
  required double userVolume01,
  required double loudnessTrimDb,
  double maxMpvVolume = kMaxMpvVolume,
}) {
  final baseMpv = uiVolumeToMpvVolume(userVolume01);
  if (baseMpv <= 0.0) {
    return 0.0;
  }
  final safeTrimDb = loudnessTrimDb.isFinite
      ? loudnessTrimDb
            .clamp(kDefaultLoudnessTrimMinDb, kDefaultLoudnessTrimMaxDb)
            .toDouble()
      : 0.0;
  final trimScale = math.pow(10.0, safeTrimDb / 60.0).toDouble();
  final scaled = baseMpv * trimScale;
  return scaled.clamp(0.0, maxMpvVolume).toDouble();
}
