/// Compact animated 3-bar equalizer indicator shown on actively playing items.
///
/// Ownership: `lib/ui/widgets/`. NEVER imports `lib/core/`.
library;

import 'dart:math' as math;

import 'package:material_ui/material_ui.dart';
import 'package:ytmusic_client/ui/widgets/visual_effects_preferences.dart';
import 'package:ytmusic_client/ui/widgets/visual_frame_clock.dart';

final class PlayingBarsIndicator extends StatefulWidget {
  const PlayingBarsIndicator({
    super.key,
    required this.color,
    this.playing = true,
    this.size = 14,
  });

  final Color color;
  final bool playing;
  final double size;

  @override
  State<PlayingBarsIndicator> createState() => _PlayingBarsIndicatorState();
}

final class _PlayingBarsIndicatorState extends State<PlayingBarsIndicator>
    with WidgetsBindingObserver {
  final ValueNotifier<double> _phase = ValueNotifier(0);
  late final _frameClock = VisualFrameClock((delta) {
    _phase.value = (_phase.value + delta.inMicroseconds / 900000) % 1.0;
  });
  bool _reducedMotion = false;
  bool _pauseWhenUnfocused = true;
  bool _tickerModeEnabled = true;

  @visibleForTesting
  bool get debugIsAnimating => _frameClock.isRunning;

  @visibleForTesting
  double get debugPhase => _phase.value;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
  }

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    final preferences = VisualEffectsPreferences.maybeOf(context);
    _reducedMotion =
        (preferences?.performanceMode ?? false) ||
        MediaQuery.disableAnimationsOf(context);
    _pauseWhenUnfocused = preferences?.pauseAnimationsWhenUnfocused ?? true;
    _tickerModeEnabled = TickerMode.valuesOf(context).enabled;
    _syncFrameClock(WidgetsBinding.instance.lifecycleState);
  }

  @override
  void didUpdateWidget(PlayingBarsIndicator oldWidget) {
    super.didUpdateWidget(oldWidget);
    _syncFrameClock(WidgetsBinding.instance.lifecycleState);
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) =>
      _syncFrameClock(state);

  void _syncFrameClock(AppLifecycleState? state) {
    final animate =
        widget.playing &&
        !_reducedMotion &&
        _tickerModeEnabled &&
        lifecycleAllowsAnimation(
          state,
          pauseWhenUnfocused: _pauseWhenUnfocused,
        );
    _frameClock.setInterval(
      animate ? VisualFrameClock.intervalFor(hasTrack: true) : null,
    );
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    _frameClock.setInterval(null);
    _phase.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    return RepaintBoundary(
      child: SizedBox(
        width: widget.size,
        height: widget.size,
        child: ValueListenableBuilder<double>(
          valueListenable: _phase,
          builder: (context, phase, _) {
            final animate = widget.playing && !_reducedMotion;
            final t = phase * 2 * math.pi;
            final h0 = animate ? (0.3 + 0.7 * (0.5 + 0.5 * math.sin(t))) : 0.35;
            final h1 = animate
                ? (0.3 + 0.7 * (0.5 + 0.5 * math.sin(t + 2.1)))
                : 0.60;
            final h2 = animate
                ? (0.3 + 0.7 * (0.5 + 0.5 * math.sin(t + 4.2)))
                : 0.25;

            return Row(
              mainAxisAlignment: MainAxisAlignment.spaceBetween,
              crossAxisAlignment: CrossAxisAlignment.end,
              children: [_bar(h0), _bar(h1), _bar(h2)],
            );
          },
        ),
      ),
    );
  }

  Widget _bar(double factor) {
    return Container(
      width: (widget.size * 0.22).clamp(2.0, 4.0),
      height: widget.size * factor,
      decoration: BoxDecoration(
        color: widget.color,
        borderRadius: BorderRadius.circular(1.5),
      ),
    );
  }
}
