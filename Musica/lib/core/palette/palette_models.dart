/// Pure-Dart ARGB color palette model (`CONTRACTS.md` §5).
///
/// Ownership: `lib/core/palette/`. Zero `dart:ui` or Flutter imports; colors are
/// represented strictly as 32-bit `0xAARRGGBB` integers.
library;

final class TrackPalette {
  const TrackPalette({
    required this.dominantArgb,
    required this.vibrantArgb,
    required this.mutedArgb,
    required this.darkSurfaceArgb,
    required this.lightAccentArgb,
    required this.onDarkSurfaceArgb,
    required this.onDarkContrastRatio,
    this.sourceUrl,
    this.fromCache = false,
    this.isFallback = false,
    this.extractedAtMs,
  });

  static const TrackPalette fallback = TrackPalette(
    dominantArgb: 0xFF3A4454,
    vibrantArgb: 0xFF5B8DEF,
    mutedArgb: 0xFF535D6B,
    darkSurfaceArgb: 0xFF141820,
    lightAccentArgb: 0xFFA7C4FF,
    onDarkSurfaceArgb: 0xFFF3F6FC,
    onDarkContrastRatio: 16.52,
    fromCache: false,
    isFallback: true,
  );

  final int dominantArgb;
  final int vibrantArgb;
  final int mutedArgb;
  final int darkSurfaceArgb;
  final int lightAccentArgb;
  final int onDarkSurfaceArgb;
  final double onDarkContrastRatio;
  final String? sourceUrl;
  final bool fromCache;
  final bool isFallback;
  final int? extractedAtMs;

  static String toHexRgb(int argb) {
    final rgb = argb & 0x00FFFFFF;
    return '#${rgb.toRadixString(16).padLeft(6, '0').toUpperCase()}';
  }

  TrackPalette copyWith({
    String? sourceUrl,
    bool? fromCache,
    bool? isFallback,
    int? extractedAtMs,
  }) {
    return TrackPalette(
      dominantArgb: dominantArgb,
      vibrantArgb: vibrantArgb,
      mutedArgb: mutedArgb,
      darkSurfaceArgb: darkSurfaceArgb,
      lightAccentArgb: lightAccentArgb,
      onDarkSurfaceArgb: onDarkSurfaceArgb,
      onDarkContrastRatio: onDarkContrastRatio,
      sourceUrl: sourceUrl ?? this.sourceUrl,
      fromCache: fromCache ?? this.fromCache,
      isFallback: isFallback ?? this.isFallback,
      extractedAtMs: extractedAtMs ?? this.extractedAtMs,
    );
  }

  @override
  bool operator ==(Object other) {
    return other is TrackPalette &&
        other.dominantArgb == dominantArgb &&
        other.vibrantArgb == vibrantArgb &&
        other.mutedArgb == mutedArgb &&
        other.darkSurfaceArgb == darkSurfaceArgb &&
        other.lightAccentArgb == lightAccentArgb &&
        other.onDarkSurfaceArgb == onDarkSurfaceArgb &&
        other.sourceUrl == sourceUrl &&
        other.fromCache == fromCache &&
        other.isFallback == isFallback;
  }

  @override
  int get hashCode => Object.hash(
    dominantArgb,
    vibrantArgb,
    mutedArgb,
    darkSurfaceArgb,
    lightAccentArgb,
    onDarkSurfaceArgb,
    sourceUrl,
    fromCache,
    isFallback,
  );
}
