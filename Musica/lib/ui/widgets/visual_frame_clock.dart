import 'dart:async';

/// Schedules only the frames an effect will paint, independently of vsync.
final class VisualFrameClock {
  VisualFrameClock(this.onFrame);

  final void Function(Duration delta) onFrame;
  Timer? _timer;
  Duration? _interval;

  bool get isRunning => _timer?.isActive ?? false;

  static Duration intervalFor({required bool hasTrack}) =>
      Duration(milliseconds: hasTrack ? 34 : 60);

  void setInterval(Duration? interval) {
    if (_interval == interval) return;
    _timer?.cancel();
    _timer = null;
    _interval = interval;
    if (interval == null) return;

    var previousTick = 0;
    _timer = Timer.periodic(interval, (timer) {
      final elapsedTicks = timer.tick - previousTick;
      previousTick = timer.tick;
      onFrame(interval * elapsedTicks);
    });
  }
}
