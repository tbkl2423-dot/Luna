/// Fixed 10-band equalizer model (31..16k Hz), built-in presets, and pure mpv `af` composition.
///
/// Ownership: `lib/core/playback/`. Pure Dart, no I/O or Flutter UI imports.
/// Renders the FFmpeg peaking-biquad `equalizer` chain prefixed with mpv's `format=floatp`
/// into a single deterministic mpv `af` string per `ARCHITECTURE.md` §5.
library;

const double kEqMinGainDb = -12.0;
const double kEqMaxGainDb = 12.0;
const double kZeroDbEpsilon = 0.01;

/// Standard 10-band ISO octave center frequencies (Hz).
const List<int> kEqualizerBandFrequenciesHz = [
  31,
  62,
  125,
  250,
  500,
  1000,
  2000,
  4000,
  8000,
  16000,
];

/// Human-readable short labels matching [kEqualizerBandFrequenciesHz].
const List<String> kEqualizerBandLabels = [
  '31',
  '62',
  '125',
  '250',
  '500',
  '1k',
  '2k',
  '4k',
  '8k',
  '16k',
];

final class EqualizerSettings {
  EqualizerSettings({
    this.enabled = false,
    List<double>? bandGainsDb,
    this.presetName = 'Flat',
  }) : bandGainsDb = _normalizeBands(bandGainsDb);

  const EqualizerSettings._raw({
    required this.enabled,
    required this.bandGainsDb,
    required this.presetName,
  });

  static const EqualizerSettings flat = EqualizerSettings._raw(
    enabled: false,
    bandGainsDb: [0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0],
    presetName: 'Flat',
  );

  final bool enabled;
  final List<double> bandGainsDb;
  final String? presetName;

  EqualizerSettings copyWith({
    bool? enabled,
    List<double>? bandGainsDb,
    String? presetName,
    bool clearPresetName = false,
  }) {
    return EqualizerSettings(
      enabled: enabled ?? this.enabled,
      bandGainsDb: bandGainsDb ?? this.bandGainsDb,
      presetName: clearPresetName ? null : (presetName ?? this.presetName),
    );
  }

  EqualizerSettings withBandGain(int bandIndex, double gainDb) {
    if (bandIndex < 0 || bandIndex >= kEqualizerBandFrequenciesHz.length) {
      throw RangeError.index(
        bandIndex,
        kEqualizerBandFrequenciesHz,
        'bandIndex',
      );
    }
    final next = List<double>.from(bandGainsDb);
    next[bandIndex] = clampEqGainDb(gainDb);
    return EqualizerSettings(
      enabled: enabled,
      bandGainsDb: next,
      presetName: null,
    );
  }

  Map<String, dynamic> toJson() => {
    'enabled': enabled,
    'bandGainsDb': bandGainsDb,
    'presetName': presetName,
  };

  factory EqualizerSettings.fromJson(Map<String, dynamic>? json) {
    if (json == null) return EqualizerSettings.flat;
    final rawBands = json['bandGainsDb'];
    final parsedBands = rawBands is List
        ? rawBands.map((v) => v is num ? v.toDouble() : 0.0).toList()
        : null;
    final rawPreset = json['presetName'];
    return EqualizerSettings(
      enabled: json['enabled'] == true,
      bandGainsDb: parsedBands,
      presetName: rawPreset is String && rawPreset.isNotEmpty
          ? rawPreset
          : null,
    );
  }

  static List<double> _normalizeBands(List<double>? raw) {
    final result = List<double>.filled(
      kEqualizerBandFrequenciesHz.length,
      0.0,
      growable: false,
    );
    if (raw != null) {
      final limit = raw.length < result.length ? raw.length : result.length;
      for (var i = 0; i < limit; i++) {
        result[i] = clampEqGainDb(raw[i]);
      }
    }
    return List<double>.unmodifiable(result);
  }

  @override
  bool operator ==(Object other) {
    if (identical(this, other)) return true;
    if (other is! EqualizerSettings) return false;
    if (other.enabled != enabled || other.presetName != presetName) {
      return false;
    }
    if (other.bandGainsDb.length != bandGainsDb.length) return false;
    for (var i = 0; i < bandGainsDb.length; i++) {
      if (other.bandGainsDb[i] != bandGainsDb[i]) return false;
    }
    return true;
  }

  @override
  int get hashCode =>
      Object.hash(enabled, presetName, Object.hashAll(bandGainsDb));

  @override
  String toString() =>
      'EqualizerSettings(enabled: $enabled, preset: $presetName, bands: $bandGainsDb)';
}

final class EqualizerPreset {
  const EqualizerPreset({required this.name, required this.bandGainsDb});

  final String name;
  final List<double> bandGainsDb;

  EqualizerSettings toSettings({bool enabled = true}) {
    return EqualizerSettings(
      enabled: enabled,
      bandGainsDb: bandGainsDb,
      presetName: name,
    );
  }
}

abstract final class EqualizerPresets {
  static const EqualizerPreset flat = EqualizerPreset(
    name: 'Flat',
    bandGainsDb: [0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0],
  );

  static const EqualizerPreset bassBoost = EqualizerPreset(
    name: 'Bass Boost',
    bandGainsDb: [5.0, 4.5, 3.0, 1.5, 0.0, 0.0, 0.0, 0.5, 1.0, 1.0],
  );

  static const EqualizerPreset vocal = EqualizerPreset(
    name: 'Vocal',
    bandGainsDb: [-2.0, -1.5, -0.5, 1.0, 2.5, 3.5, 3.0, 1.5, 0.0, -1.0],
  );

  static const EqualizerPreset acoustic = EqualizerPreset(
    name: 'Acoustic',
    bandGainsDb: [1.5, 1.0, 0.5, 0.0, 1.0, 1.5, 2.0, 2.5, 2.0, 1.0],
  );

  static const EqualizerPreset electronic = EqualizerPreset(
    name: 'Electronic',
    bandGainsDb: [4.5, 3.5, 1.5, 0.0, -1.5, 0.5, 1.5, 3.0, 4.0, 4.5],
  );

  static const EqualizerPreset lateNight = EqualizerPreset(
    name: 'Late Night',
    bandGainsDb: [-3.0, -2.0, -1.0, 0.5, 1.5, 1.5, 1.0, -0.5, -1.5, -2.5],
  );

  static const List<EqualizerPreset> all = [
    flat,
    bassBoost,
    vocal,
    acoustic,
    electronic,
    lateNight,
  ];

  static EqualizerPreset? byName(String? name) {
    if (name == null) return null;
    for (final preset in all) {
      if (preset.name == name) return preset;
    }
    return null;
  }
}

double clampEqGainDb(double gainDb) {
  if (!gainDb.isFinite) return 0.0;
  final clamped = gainDb.clamp(kEqMinGainDb, kEqMaxGainDb).toDouble();
  return clamped == 0.0 ? 0.0 : clamped;
}

/// Composes the 10-band FFmpeg peaking-biquad equalizer chain into a single
/// valid mpv `af` filtergraph string.
///
/// Empirically verified against bundled `media_kit_libs_audio` `libmpv-2.dll`
/// (`mpv v0.36.0`, `FFmpeg n6.0`) via live Opus decoding and `ao=pcm` measurements:
/// - FFmpeg's `volume` and `aresample` filters are NOT compiled into `media_kit_libs_audio`'s
///   `libavfilter` (`AVFilterGraph: No such filter: 'volume'`), so loudness normalization
///   is applied via native mpv `volume` (`effectiveMpvVolume` with `volume-max=300`) instead
///   of inside `af`. The optional [loudnessTrimDb] parameter is retained for caller parity.
/// - Prefixing mpv's native `format=floatp,` guarantees planar float input to FFmpeg's
///   `equalizer` on both `s16` and `floatp` streams without requiring `aresample`, producing
///   exact measured `±6.00 dB` response with zero warnings.
///
/// Format:
/// - `format=floatp,lavfi=[equalizer=f=<freq>:t=q:w=1:g=<gain>,...]` when EQ has non-zero bands
/// - `""` when EQ is disabled or all bands are ~0 dB (clears mpv `af` cleanly)
String bandsToAf(EqualizerSettings eq, {double loudnessTrimDb = 0.0}) {
  final filters = <String>[];

  if (eq.enabled) {
    for (var i = 0; i < kEqualizerBandFrequenciesHz.length; i++) {
      final gain = i < eq.bandGainsDb.length
          ? clampEqGainDb(eq.bandGainsDb[i])
          : 0.0;
      if (gain.abs() < kZeroDbEpsilon) {
        continue;
      }
      final freq = kEqualizerBandFrequenciesHz[i];
      filters.add('equalizer=f=$freq:t=q:w=1:g=${_formatDb(gain)}');
    }
  }

  if (filters.isEmpty) {
    return '';
  }
  return 'format=floatp,lavfi=[${filters.join(",")}]';
}

/// Deterministic dot-decimal formatting (never locale-dependent commas, never `-0`).
String _formatDb(double value) {
  final normalized = value.abs() < kZeroDbEpsilon ? 0.0 : value;
  final fixed = normalized.toStringAsFixed(2);
  if (!fixed.contains('.')) {
    return fixed;
  }
  var trimmed = fixed.replaceFirst(RegExp(r'0+$'), '');
  if (trimmed.endsWith('.')) {
    trimmed = trimmed.substring(0, trimmed.length - 1);
  }
  return trimmed == '-0' ? '0' : trimmed;
}
