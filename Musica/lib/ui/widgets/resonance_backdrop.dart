import 'package:material_ui/material_ui.dart';

import 'sound_canvas.dart';

class ResonanceBackdrop extends SoundCanvas {
  const ResonanceBackdrop({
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
  SoundScene get scene => SoundScene.resonance;
  static double get persistedSimTime => SoundScene.resonance.seconds;
  static void resetPersistedStateForTest() => SoundScene.resonance.reset();
  static void seedPersistedStateForTest({
    required double simTime,
    Color? horizonColor,
    Color? waveColor,
    Color? crestColor,
  }) {
    final scene = SoundScene.resonance..seconds = simTime;
    if (horizonColor != null && waveColor != null && crestColor != null) {
      scene.memory = [horizonColor, waveColor, crestColor];
    }
  }
}
