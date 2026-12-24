/// Curated 16-color static theme catalog and mode enum.
///
/// Ownership: `lib/core/palette/`. Pure Dart, zero `dart:ui` or Flutter imports.
library;

import 'package:ytmusic_client/core/palette/palette_extractor.dart';
import 'package:ytmusic_client/core/palette/palette_models.dart';

/// Controls whether the application derives theme colors dynamically from the
/// active track's album artwork or locks to a user-selected static preset.
enum ThemeColorMode {
  dynamicAlbumArt,
  staticColor;

  String get storageValue => switch (this) {
    ThemeColorMode.dynamicAlbumArt => 'dynamic',
    ThemeColorMode.staticColor => 'static',
  };

  static ThemeColorMode fromStorage(Object? raw) {
    final normalized = raw?.toString().trim().toLowerCase() ?? '';
    return normalized == 'static'
        ? ThemeColorMode.staticColor
        : ThemeColorMode.dynamicAlbumArt;
  }
}

/// A single preset entry in the 16-color static theme picker.
final class StaticThemeColor {
  const StaticThemeColor({
    required this.id,
    required this.label,
    required this.seedArgb,
  });

  final String id;
  final String label;
  final int seedArgb;
}

/// Default static preset identifier used when switching to static color mode
/// before the user chooses another swatch.
const String kDefaultStaticThemeColorId = 'crimson';

/// Curated 16-color obsidian-calibrated static theme presets spanning the spectrum.
const List<StaticThemeColor> kStaticThemeColors = [
  StaticThemeColor(id: 'crimson', label: 'Crimson', seedArgb: 0xFFE5484D),
  StaticThemeColor(id: 'coral', label: 'Coral', seedArgb: 0xFFF97316),
  StaticThemeColor(id: 'amber', label: 'Amber', seedArgb: 0xFFF59E0B),
  StaticThemeColor(id: 'gold', label: 'Gold', seedArgb: 0xFFEAB308),
  StaticThemeColor(id: 'lime', label: 'Lime', seedArgb: 0xFF84CC16),
  StaticThemeColor(id: 'emerald', label: 'Emerald', seedArgb: 0xFF10B981),
  StaticThemeColor(id: 'teal', label: 'Teal', seedArgb: 0xFF14B8A6),
  StaticThemeColor(id: 'cyan', label: 'Cyan', seedArgb: 0xFF06B6D4),
  StaticThemeColor(id: 'sky', label: 'Sky', seedArgb: 0xFF38BDF8),
  StaticThemeColor(id: 'cobalt', label: 'Cobalt', seedArgb: 0xFF3B82F6),
  StaticThemeColor(id: 'indigo', label: 'Indigo', seedArgb: 0xFF6366F1),
  StaticThemeColor(id: 'violet', label: 'Violet', seedArgb: 0xFF8B5CF6),
  StaticThemeColor(id: 'orchid', label: 'Orchid', seedArgb: 0xFFA855F7),
  StaticThemeColor(id: 'magenta', label: 'Magenta', seedArgb: 0xFFD946EF),
  StaticThemeColor(id: 'rose', label: 'Rose', seedArgb: 0xFFEC4899),
  StaticThemeColor(id: 'silver', label: 'Silver', seedArgb: 0xFFE4E4EA),
];

/// Resolves a [StaticThemeColor] by persistent [id], falling back cleanly to
/// the default preset when unknown or null.
StaticThemeColor staticThemeColorById(String? id) {
  final normalized = id?.trim().toLowerCase() ?? '';
  for (final preset in kStaticThemeColors) {
    if (preset.id == normalized) {
      return preset;
    }
  }
  return kStaticThemeColors.first;
}

/// Builds a WCAG-verified [TrackPalette] for [preset].
TrackPalette buildStaticThemePalette(StaticThemeColor preset) {
  return buildPaletteFromSeedArgb(
    preset.seedArgb,
    sourceUrl: 'static:${preset.id}',
  );
}
