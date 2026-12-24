import 'package:material_ui/material_ui.dart';
import 'package:ytmusic_client/ui/theme/app_theme.dart';

/// Uses the interpolated theme colors and redraws when the palette changes.
final class PerformanceBackdrop extends StatelessWidget {
  const PerformanceBackdrop({
    super.key,
    required this.palette,
    required this.child,
  });

  final AppPaletteColors palette;
  final Widget child;

  @override
  Widget build(BuildContext context) {
    return Stack(
      fit: StackFit.expand,
      children: [
        RepaintBoundary(
          child: DecoratedBox(
            decoration: BoxDecoration(
              gradient: RadialGradient(
                center: const Alignment(-0.45, 0.65),
                radius: 1.25,
                colors: [
                  Color.alphaBlend(
                    palette.accent.withValues(alpha: 0.20),
                    palette.darkSurface,
                  ),
                  Color.alphaBlend(
                    palette.dominant.withValues(alpha: 0.25),
                    AppColors.panelDeep,
                  ),
                  AppColors.bg,
                ],
              ),
            ),
          ),
        ),
        child,
      ],
    );
  }
}
