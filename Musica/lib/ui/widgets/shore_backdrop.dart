import 'package:material_ui/material_ui.dart';

import 'sound_canvas.dart';

/// Signals nested screens (such as Home) that a full-screen [ShoreBackdrop] is
/// already mounted above them during sign-in / sign-out transitions so only one
/// wave canvas ticks at any time.
final class SharedShoreScope extends InheritedWidget {
  const SharedShoreScope({
    super.key,
    required this.outerShoreActive,
    required super.child,
  });

  final bool outerShoreActive;

  static bool isOuterShoreActive(BuildContext context) {
    return context
            .dependOnInheritedWidgetOfExactType<SharedShoreScope>()
            ?.outerShoreActive ??
        false;
  }

  @override
  bool updateShouldNotify(SharedShoreScope oldWidget) =>
      outerShoreActive != oldWidget.outerShoreActive;
}

class ShoreBackdrop extends SoundCanvas {
  const ShoreBackdrop({
    super.key,
    super.palette,
    super.enabled,
    super.fallback,
    required super.child,
    required super.isPlaying,
    super.hasTrack,
    super.isTransitioning,
    super.reducedMotion,
  });
  @override
  SoundScene get scene => SoundScene.shore;
  static double get persistedSimTime => SoundScene.shore.seconds;
  static void resetPersistedStateForTest() => SoundScene.shore.reset();
  static void seedPersistedStateForTest({
    required double simTime,
    Color? horizonColor,
    Color? waveColor,
    Color? crestColor,
  }) {
    final scene = SoundScene.shore..seconds = simTime;
    if (horizonColor != null && waveColor != null && crestColor != null) {
      scene.memory = [horizonColor, waveColor, crestColor];
    }
  }
}
