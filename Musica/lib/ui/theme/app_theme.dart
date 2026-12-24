/// Refined Obsidian dark design system, Inter typography & dynamic cover-art accent (`lib/ui/theme/`).
///
/// Ownership: `lib/ui/theme/`. Uses `package:material_ui/material_ui.dart` and `lib/state/` only.
/// NEVER imports `lib/core/`.
library;

import 'package:flutter/gestures.dart';
import 'package:material_ui/material_ui.dart';
import 'package:ytmusic_client/state/models/models.dart';

abstract final class AppColors {
  /// Pitch-black canvas base (keeps `Shore` & `Resonance` vivid and unobstructed).
  static const Color bg = Color(0xFF000000);

  /// Main content canvas (`#030303`).
  static const Color canvas = Color(0xFF030303);

  /// Refined dark obsidian panel / drawer surface (`#0B0B0E`).
  static const Color panel = Color(0xFF0B0B0E);

  /// Subtle translucent obsidian glass for floating panels over live backdrops.
  static const Color panelGlass = Color(0xE60C0C10);

  /// Recessed panel container (`#060608`).
  static const Color panelDeep = Color(0xFF060608);

  /// Resting card / quick-pick tile / input surface (`#121216`).
  static const Color card = Color(0xFF121216);

  /// Smooth hovered / lifted card surface (`#1B1B21`).
  static const Color cardHover = Color(0xFF1B1B21);

  /// Ultra-subtle glass hairline border (`white @ 6%`).
  static const Color border = Color(0x0FFFFFFF);

  /// Hovered / focused hairline border (`white @ 12%`).
  static const Color borderHover = Color(0x1FFFFFFF);

  /// Soft translucent active sidebar nav pill (`white @ 9%`).
  static const Color activeNavPill = Color(0x17FFFFFF);

  /// Refined soft off-white primary text & highlight surface (`#F4F4F6`).
  static const Color textPrimary = Color(0xFFF4F4F6);

  /// Deep obsidian foreground on `#F4F4F6` primary buttons / pills.
  static const Color onOffWhite = Color(0xFF0A0A0C);

  /// Secondary / subtitle text (`white @ 56%`).
  static const Color textMuted = Color(0x8FFFFFFF);

  /// Subtle dimmed metadata (`white @ 40%`).
  static const Color textDim = Color(0x66FFFFFF);

  /// Resting utility icon color (`white @ 58%`).
  static const Color iconMuted = Color(0x94FFFFFF);

  /// Hovered utility icon color (`white @ 94%`).
  static const Color iconHover = Color(0xF0FFFFFF);

  static const Color statusGreen = Color(0xFF3FA37A);
  static const Color warning = Color(0xFFF59E0B);
  static const Color danger = Color(0xFFE5484D);

  /// Neutral fallback accent when no album art is active.
  static const Color defaultAccent = textPrimary;

  static Color onAccent(Color accent) =>
      accent.computeLuminance() >= 0.18 ? onOffWhite : Colors.white;

  /// Ensures a dynamic cover-art accent color maintains at least [minContrast]
  /// (default WCAG AA+ `5.5:1`) against obsidian surfaces (`#121216` / `#000000`).
  ///
  /// Dark covers (e.g. deep crimson, navy, forest green) lift smoothly in HSL
  /// lightness while preserving hue character so active titles, icons, and
  /// controls remain effortlessly legible.
  static Color ensureReadableAccent(
    Color color, {
    Color background = card,
    double minContrast = 5.5,
  }) {
    final bgLum = background.computeLuminance();
    double contrast(Color fg) {
      final fgLum = fg.computeLuminance();
      final hi = fgLum > bgLum ? fgLum : bgLum;
      final lo = fgLum > bgLum ? bgLum : fgLum;
      return (hi + 0.05) / (lo + 0.05);
    }

    if (contrast(color) >= minContrast) {
      return color;
    }

    final hsl = HSLColor.fromColor(color);
    final sat = hsl.saturation > 0.12
        ? hsl.saturation.clamp(0.42, 0.86)
        : hsl.saturation;
    var low = hsl.lightness.clamp(0.0, 0.94);
    var high = 0.94;
    var best = hsl.withSaturation(sat).withLightness(high).toColor();
    for (var i = 0; i < 16; i++) {
      final mid = (low + high) * 0.5;
      final candidate = hsl.withSaturation(sat).withLightness(mid).toColor();
      if (contrast(candidate) >= minContrast) {
        best = candidate;
        high = mid;
      } else {
        low = mid;
      }
    }
    return best;
  }
}

final class AppPaletteColors extends ThemeExtension<AppPaletteColors> {
  const AppPaletteColors({
    required this.accent,
    required this.dominant,
    required this.muted,
    required this.darkSurface,
    required this.onDarkSurface,
    this.lightAccent = AppColors.textPrimary,
  });

  factory AppPaletteColors.fromTrackPalette(TrackPalette palette) {
    final activeAccent = palette.isFallback
        ? AppColors.defaultAccent
        : AppColors.ensureReadableAccent(Color(palette.vibrantArgb));
    final readableLightAccent = palette.isFallback
        ? AppColors.textPrimary
        : AppColors.ensureReadableAccent(
            Color(palette.lightAccentArgb),
            minContrast: 6.5,
          );
    return AppPaletteColors(
      accent: activeAccent,
      dominant: palette.isFallback
          ? AppColors.defaultAccent
          : Color(palette.dominantArgb),
      muted: Color(palette.mutedArgb),
      darkSurface: palette.isFallback
          ? AppColors.panel
          : Color(palette.darkSurfaceArgb),
      onDarkSurface: palette.isFallback
          ? AppColors.textPrimary
          : Color(palette.onDarkSurfaceArgb),
      lightAccent: readableLightAccent,
    );
  }

  /// Reads the live `AnimatedTheme`-interpolated [AppPaletteColors] extension,
  /// falling back to [fallback] when mounted outside [AppTheme.buildDarkTheme].
  static AppPaletteColors of(BuildContext context, [TrackPalette? fallback]) {
    final ext = Theme.of(context).extension<AppPaletteColors>();
    if (ext != null) return ext;
    return AppPaletteColors.fromTrackPalette(fallback ?? TrackPalette.fallback);
  }

  final Color accent;
  final Color dominant;
  final Color muted;
  final Color darkSurface;
  final Color onDarkSurface;
  final Color lightAccent;

  @override
  AppPaletteColors copyWith({
    Color? accent,
    Color? dominant,
    Color? muted,
    Color? darkSurface,
    Color? onDarkSurface,
    Color? lightAccent,
  }) {
    return AppPaletteColors(
      accent: accent ?? this.accent,
      dominant: dominant ?? this.dominant,
      muted: muted ?? this.muted,
      darkSurface: darkSurface ?? this.darkSurface,
      onDarkSurface: onDarkSurface ?? this.onDarkSurface,
      lightAccent: lightAccent ?? this.lightAccent,
    );
  }

  @override
  AppPaletteColors lerp(ThemeExtension<AppPaletteColors>? other, double t) {
    if (other is! AppPaletteColors) return this;
    return AppPaletteColors(
      accent: Color.lerp(accent, other.accent, t) ?? other.accent,
      dominant: Color.lerp(dominant, other.dominant, t) ?? other.dominant,
      muted: Color.lerp(muted, other.muted, t) ?? other.muted,
      darkSurface:
          Color.lerp(darkSurface, other.darkSurface, t) ?? other.darkSurface,
      onDarkSurface:
          Color.lerp(onDarkSurface, other.onDarkSurface, t) ??
          other.onDarkSurface,
      lightAccent:
          Color.lerp(lightAccent, other.lightAccent, t) ?? other.lightAccent,
    );
  }
}

/// Enables mouse-drag, touch, trackpad, and stylus horizontal scrolling across desktop shelves.
final class DesktopFriendlyScrollBehavior extends MaterialScrollBehavior {
  const DesktopFriendlyScrollBehavior();

  @override
  Set<PointerDeviceKind> get dragDevices => const {
    PointerDeviceKind.mouse,
    PointerDeviceKind.touch,
    PointerDeviceKind.trackpad,
    PointerDeviceKind.stylus,
    PointerDeviceKind.unknown,
  };
}

/// Vertical scroll behavior for reorderable screens that keeps mouse-wheel,
/// scrollbar, touch, and trackpad scrolling while preventing 1px mouse jitter
/// from hijacking press-and-hold reorder gestures.
final class NoMouseDragScrollBehavior extends MaterialScrollBehavior {
  const NoMouseDragScrollBehavior();

  @override
  Set<PointerDeviceKind> get dragDevices => const {
    PointerDeviceKind.touch,
    PointerDeviceKind.trackpad,
    PointerDeviceKind.stylus,
    PointerDeviceKind.unknown,
  };
}

abstract final class AppTheme {
  static const String fontFamily = 'Inter';
  static const List<FontFeature> tabularNums = [FontFeature.tabularFigures()];

  static const Duration accentDuration = Duration(milliseconds: 2000);
  static const Duration reducedAccentDuration = Duration(milliseconds: 250);
  static const Curve accentCurve = Curves.easeInOutCubic;

  static Duration effectiveAccentDuration({required bool reducedMotion}) =>
      reducedMotion ? reducedAccentDuration : accentDuration;

  static ThemeData buildDarkTheme(TrackPalette palette) {
    final p = AppPaletteColors.fromTrackPalette(palette);
    final accent = p.accent;
    final onAccent = AppColors.onAccent(accent);

    final scheme = ColorScheme.dark(
      brightness: Brightness.dark,
      primary: accent,
      onPrimary: onAccent,
      primaryContainer: AppColors.card,
      onPrimaryContainer: AppColors.textPrimary,
      secondary: accent,
      onSecondary: onAccent,
      surface: AppColors.panel,
      onSurface: AppColors.textPrimary,
      surfaceContainerHighest: AppColors.card,
      onSurfaceVariant: AppColors.textMuted,
      outline: AppColors.border,
      outlineVariant: AppColors.border,
      error: AppColors.danger,
      onError: AppColors.textPrimary,
    );

    return ThemeData(
      useMaterial3: true,
      brightness: Brightness.dark,
      fontFamily: fontFamily,
      colorScheme: scheme,
      extensions: [p],
      scaffoldBackgroundColor: AppColors.bg,
      canvasColor: AppColors.bg,
      dividerColor: AppColors.border,
      cardTheme: CardThemeData(
        color: AppColors.card,
        elevation: 0,
        margin: EdgeInsets.zero,
        shape: RoundedRectangleBorder(
          borderRadius: BorderRadius.circular(12),
          side: const BorderSide(color: AppColors.border, width: 1),
        ),
      ),
      dialogTheme: DialogThemeData(
        backgroundColor: AppColors.panel,
        shape: RoundedRectangleBorder(
          borderRadius: BorderRadius.circular(14),
          side: const BorderSide(color: AppColors.borderHover, width: 1),
        ),
      ),
      inputDecorationTheme: InputDecorationTheme(
        filled: true,
        fillColor: AppColors.card,
        hintStyle: const TextStyle(
          fontFamily: fontFamily,
          color: AppColors.textDim,
          fontSize: 13.5,
        ),
        labelStyle: const TextStyle(
          fontFamily: fontFamily,
          color: AppColors.textMuted,
          fontSize: 13,
        ),
        contentPadding: const EdgeInsets.symmetric(
          horizontal: 14,
          vertical: 11,
        ),
        border: OutlineInputBorder(
          borderRadius: BorderRadius.circular(10),
          borderSide: const BorderSide(color: AppColors.border),
        ),
        enabledBorder: OutlineInputBorder(
          borderRadius: BorderRadius.circular(10),
          borderSide: const BorderSide(color: AppColors.border),
        ),
        focusedBorder: OutlineInputBorder(
          borderRadius: BorderRadius.circular(10),
          borderSide: BorderSide(color: accent, width: 1.3),
        ),
      ),
      filledButtonTheme: FilledButtonThemeData(
        style: FilledButton.styleFrom(
          backgroundColor: AppColors.textPrimary,
          foregroundColor: AppColors.onOffWhite,
          padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 11),
          shape: RoundedRectangleBorder(
            borderRadius: BorderRadius.circular(999),
          ),
          textStyle: const TextStyle(
            fontFamily: fontFamily,
            fontWeight: FontWeight.w600,
            fontSize: 13,
          ),
        ),
      ),
      outlinedButtonTheme: OutlinedButtonThemeData(
        style: OutlinedButton.styleFrom(
          foregroundColor: AppColors.textPrimary,
          side: const BorderSide(color: AppColors.borderHover),
          padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 10),
          shape: RoundedRectangleBorder(
            borderRadius: BorderRadius.circular(999),
          ),
          textStyle: const TextStyle(
            fontFamily: fontFamily,
            fontWeight: FontWeight.w500,
            fontSize: 13,
          ),
        ),
      ),
      sliderTheme: SliderThemeData(
        activeTrackColor: accent,
        inactiveTrackColor: AppColors.border,
        thumbColor: AppColors.textPrimary,
        overlayColor: accent.withValues(alpha: 0.18),
        trackHeight: 4,
        thumbShape: const RoundSliderThumbShape(enabledThumbRadius: 6),
      ),
      navigationBarTheme: NavigationBarThemeData(
        backgroundColor: AppColors.panel,
        indicatorColor: accent.withValues(alpha: 0.16),
        surfaceTintColor: Colors.transparent,
        labelTextStyle: WidgetStateProperty.resolveWith((states) {
          final selected = states.contains(WidgetState.selected);
          return TextStyle(
            fontFamily: fontFamily,
            fontSize: 11.5,
            fontWeight: selected ? FontWeight.w600 : FontWeight.w500,
            color: selected ? accent : AppColors.textMuted,
          );
        }),
        iconTheme: WidgetStateProperty.resolveWith((states) {
          final selected = states.contains(WidgetState.selected);
          return IconThemeData(
            size: 20,
            color: selected ? accent : AppColors.iconMuted,
          );
        }),
      ),
      textTheme: const TextTheme(
        headlineMedium: TextStyle(
          fontFamily: fontFamily,
          fontSize: 28,
          fontWeight: FontWeight.w700,
          letterSpacing: -0.6,
          color: AppColors.textPrimary,
        ),
        headlineSmall: TextStyle(
          fontFamily: fontFamily,
          fontSize: 22,
          fontWeight: FontWeight.w700,
          letterSpacing: -0.35,
          color: AppColors.textPrimary,
        ),
        titleLarge: TextStyle(
          fontFamily: fontFamily,
          fontSize: 18,
          fontWeight: FontWeight.w700,
          letterSpacing: -0.35,
          color: AppColors.textPrimary,
        ),
        titleMedium: TextStyle(
          fontFamily: fontFamily,
          fontSize: 15,
          fontWeight: FontWeight.w600,
          color: AppColors.textPrimary,
        ),
        titleSmall: TextStyle(
          fontFamily: fontFamily,
          fontSize: 13,
          fontWeight: FontWeight.w600,
          color: AppColors.textPrimary,
        ),
        bodyLarge: TextStyle(
          fontFamily: fontFamily,
          fontSize: 15,
          color: AppColors.textPrimary,
        ),
        bodyMedium: TextStyle(
          fontFamily: fontFamily,
          fontSize: 13.5,
          color: AppColors.textPrimary,
        ),
        bodySmall: TextStyle(
          fontFamily: fontFamily,
          fontSize: 12,
          color: AppColors.textMuted,
        ),
        labelMedium: TextStyle(
          fontFamily: fontFamily,
          fontSize: 11.5,
          fontWeight: FontWeight.w600,
          letterSpacing: 0.3,
          color: AppColors.textMuted,
        ),
      ),
    );
  }
}

/// Returns `true` when the app window may still be visible on screen (including
/// unfocused multi-monitor windows in [AppLifecycleState.inactive]).
///
/// Only [AppLifecycleState.hidden], [AppLifecycleState.paused], and
/// [AppLifecycleState.detached] indicate the window is actually minimized or closed.
bool isAppLifecycleVisible(AppLifecycleState state) =>
    state == AppLifecycleState.resumed || state == AppLifecycleState.inactive;
