import 'dart:math' as math;

import 'package:material_ui/material_ui.dart';

enum BeatIndicatorStatus { working, done, error }

/// A rotating accent on the perimeter of a nine-dot beat display.
class BeatIndicator extends StatefulWidget {
  const BeatIndicator({
    super.key,
    this.color = Colors.white,
    this.gridExtent = 22,
    this.label,
    this.status = BeatIndicatorStatus.working,
    this.doneLabel = 'Completed in',
    this.errorLabel = 'Stopped after',
    this.showTimer = false,
  });
  const BeatIndicator.compact({
    Key? key,
    double size = 16,
    Color color = Colors.white,
  }) : this(key: key, gridExtent: size, color: color);
  final Color color;
  final double gridExtent;
  final String? label;
  final String doneLabel, errorLabel;
  final BeatIndicatorStatus status;
  final bool showTimer;
  @override
  State<BeatIndicator> createState() => _BeatDisplay();
}

class _BeatDisplay extends State<BeatIndicator>
    with SingleTickerProviderStateMixin {
  late final clock = AnimationController(
    vsync: this,
    duration: const Duration(milliseconds: 846),
  );
  final elapsed = Stopwatch();
  bool get running => widget.status == BeatIndicatorStatus.working;
  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    sync();
  }

  @override
  void didUpdateWidget(BeatIndicator old) {
    super.didUpdateWidget(old);
    if (running && old.status != widget.status) elapsed.reset();
    sync();
  }

  void sync() {
    if (running) {
      elapsed.start();
    } else {
      elapsed.stop();
    }
    if (running &&
        !MediaQuery.disableAnimationsOf(context) &&
        TickerMode.valuesOf(context).enabled) {
      if (!clock.isAnimating) clock.repeat();
    } else {
      clock.stop();
    }
  }

  @override
  void dispose() {
    clock.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final caption = switch (widget.status) {
      BeatIndicatorStatus.done => widget.doneLabel,
      BeatIndicatorStatus.error => widget.errorLabel,
      _ => widget.label,
    };
    final mark = SizedBox.square(
      dimension: widget.gridExtent,
      child: running
          ? RepaintBoundary(
              child: CustomPaint(painter: _Orbit(clock, widget.color)),
            )
          : Icon(
              widget.status == BeatIndicatorStatus.done
                  ? Icons.check_rounded
                  : Icons.error_outline_rounded,
              color: widget.status == BeatIndicatorStatus.done
                  ? const Color(0xff65d4a3)
                  : const Color(0xffff826c),
              size: widget.gridExtent,
            ),
    );
    return Semantics(
      label: caption == null ? 'Loading' : null,
      child: caption == null && !widget.showTimer
          ? mark
          : Column(
              mainAxisSize: MainAxisSize.min,
              children: [
                mark,
                const SizedBox(height: 9),
                if (caption != null)
                  Text(
                    caption,
                    style: const TextStyle(fontSize: 13),
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                  ),
                if (widget.showTimer)
                  AnimatedBuilder(
                    animation: clock,
                    builder: (_, _) => Text(
                      '${elapsed.elapsed.inSeconds}s',
                      style: const TextStyle(
                        fontSize: 11,
                        color: Colors.white60,
                      ),
                    ),
                  ),
              ],
            ),
    );
  }
}

class _Orbit extends CustomPainter {
  _Orbit(this.phase, this.ink) : super(repaint: phase);
  final Animation<double> phase;
  final Color ink;
  @override
  void paint(Canvas canvas, Size size) {
    const trail = [
      Offset(0, -1),
      Offset(1, -1),
      Offset(1, 0),
      Offset(1, 1),
      Offset(0, 1),
      Offset(-1, 1),
      Offset(-1, 0),
      Offset(-1, -1),
    ];
    final spacing = size.shortestSide / 3;
    final head = phase.value * trail.length;
    final center = size.center(Offset.zero);
    final brush = Paint();
    void dot(Offset point, double power) {
      brush.color = ink.withValues(alpha: ink.a * (.17 + .83 * power));
      canvas.drawCircle(point, spacing * (.32 + .13 * power), brush);
    }

    // A concentrated head eases into the next lamp before the tail fades.
    for (final (i, offset) in trail.indexed) {
      final age = (head - i + .8) % trail.length - .8;
      final width = age < 0 ? .72 : 3.15;
      final fade = (age.abs() / width).clamp(0.0, 1.0);
      dot(center + offset * spacing, 1 - fade * fade * (3 - 2 * fade));
    }
    dot(center, .08 + .065 * math.sin(phase.value * math.pi * 4));
  }

  @override
  bool shouldRepaint(_Orbit old) => old.ink != ink || old.phase != phase;
}
