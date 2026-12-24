import 'dart:math';

import 'package:flutter/gestures.dart';
import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';
import 'package:ytmusic_client/state/models/models.dart';

final class SonaTrackDragData {
  const SonaTrackDragData(this.scope, {required this.track});
  final String scope;
  final Track track;
}

class DragCover extends StatefulWidget {
  const DragCover({
    super.key,
    required this.child,
    required this.data,
    this.random,
    this.size = 56,
    this.onLift,
    this.duration = const Duration(milliseconds: 1400),
  });
  final Widget child;
  final SonaTrackDragData? data;
  final double size;
  final VoidCallback? onLift;
  final Random? random;
  final Duration duration;
  @override
  State<DragCover> createState() => _CoverState();
}

class _CoverState extends State<DragCover> with SingleTickerProviderStateMixin {
  late final _fade = AnimationController(vsync: this, value: 1);
  bool web = false;
  @override
  void dispose() {
    _fade.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final reduced = MediaQuery.disableAnimationsOf(context);
    if (widget.data == null) return widget.child;
    return Draggable<SonaTrackDragData>(
      data: widget.data,
      maxSimultaneousDrags: 1,
      onDragStarted: () {
        setState(() => web = (widget.random ?? Random()).nextDouble() < .30);
        widget.onLift?.call();
      },
      onDragEnd: (details) {
        if (mounted) {
          if (reduced || !details.wasAccepted) {
            _fade.value = 1;
          } else {
            _fade.duration = widget.duration;
            _fade.forward(from: 0);
          }
        }
      },
      feedback: ExcludeSemantics(
        child: Material(
          type: MaterialType.transparency,
          child: reduced ? widget.child : _Swing(child: widget.child),
        ),
      ),
      childWhenDragging: Container(
        key: const Key('empty-frame'),
        width: widget.size,
        height: widget.size,
        decoration: BoxDecoration(
          gradient: const LinearGradient(
            begin: Alignment.topCenter,
            end: Alignment.bottomCenter,
            colors: [Colors.black, Color(0xff09090b), Color(0xff111115)],
            stops: [0, .15, 1],
          ),
          borderRadius: BorderRadius.circular(6),
          border: Border.all(color: Colors.white12),
          boxShadow: const [
            BoxShadow(
              color: Colors.black87,
              blurRadius: 5,
              spreadRadius: -2,
              offset: Offset(0, 2),
            ),
          ],
        ),
        child: web && !reduced
            ? const FittedBox(
                child: SizedBox.square(
                  dimension: 54,
                  child: _Swing(key: Key('web')),
                ),
              )
            : null,
      ),
      child: reduced
          ? widget.child
          : FadeTransition(
              key: const Key('cover-return'),
              opacity: Tween(
                begin: .05,
                end: 1.0,
              ).chain(CurveTween(curve: Curves.easeOut)).animate(_fade),
              child: widget.child,
            ),
    );
  }
}

class _Swing extends StatefulWidget {
  const _Swing({super.key, this.child});
  final Widget? child;
  @override
  State<_Swing> createState() => _SwingState();
}

class _SwingState extends State<_Swing> with SingleTickerProviderStateMixin {
  late final ctrl = AnimationController(
    vsync: this,
    duration: const Duration(milliseconds: 1650),
  )..repeat();
  @override
  void dispose() {
    ctrl.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => AnimatedBuilder(
    animation: ctrl,
    child: widget.child,
    builder: (_, child) {
      final t = sin(ctrl.value * 2 * pi);
      return child == null
          ? CustomPaint(painter: _Web(t))
          : Transform.rotate(
              angle: t * pi / 60,
              alignment: Alignment.topCenter,
              child: Transform.scale(
                scale: 1.06 + .01 * t,
                child: DecoratedBox(
                  decoration: const BoxDecoration(
                    boxShadow: [
                      BoxShadow(
                        blurRadius: 15,
                        color: Colors.black54,
                        offset: Offset(0, 6),
                      ),
                    ],
                  ),
                  child: child,
                ),
              ),
            );
    },
  );
}

class _Web extends CustomPainter {
  _Web(this.t);
  final double t;
  @override
  void paint(Canvas c, Size size) {
    final p = Paint()
      ..color = const Color(0x709994ac)
      ..strokeWidth = .65
      ..style = PaintingStyle.stroke;
    for (int i = 0; i <= 4; i++) {
      final a = i * pi / 8;
      c.drawLine(Offset.zero, Offset.fromDirection(a, 24), p);
      if (i > 0) {
        for (final r in [7.0, 14.0, 21.0]) {
          final mid = Offset.fromDirection(a - pi / 16, r * .82);
          c.drawPath(
            Path()
              ..addPolygon([Offset.fromDirection(a - pi / 8, r)], false)
              ..quadraticBezierTo(mid.dx, mid.dy, r * cos(a), r * sin(a)),
            p,
          );
        }
      }
    }
    final end = Offset(15 + 2 * t, 32 + 3 * t);
    c.drawLine(const Offset(15, 7), end, p);
    c.translate(end.dx, end.dy);
    for (final side in [-1, 1]) {
      for (int j = -2; j < 2; j++) {
        c.drawPath(
          Path()
            ..moveTo(0, 0)
            ..lineTo(4.0 * side, j * 2)
            ..relativeLineTo(1.5 * side, 2),
          p,
        );
      }
    }
    c.drawOval(
      Rect.fromCenter(center: Offset.zero, width: 5, height: 7),
      p
        ..style = PaintingStyle.fill
        ..color = const Color(0xff767286),
    );
  }

  @override
  bool shouldRepaint(_Web old) => old.t != t;
}

class VolumeRail extends StatefulWidget {
  const VolumeRail({
    super.key,
    required this.volume,
    required this.width,
    required this.accentColor,
    required this.onChanged,
    this.maxStretch = 15,
  });
  final double volume, width, maxStretch;
  final Color accentColor;
  final ValueChanged<double> onChanged;

  static const _ticks = 200; // Each tick is half a percentage point.
  static int _toTicks(double volume) => (volume * _ticks).round();

  // Keep the same fine steps for wheel, keyboard and accessibility actions.
  static double nudge(
    double volume, {
    required bool increase,
    bool fine = false,
    bool keyboard = false,
  }) {
    const lowEnd = _ticks * 30 ~/ 100;
    final ticks = _toTicks(volume);
    final low = increase ? ticks < lowEnd : ticks <= lowEnd;
    final step = switch ((fine, low, keyboard)) {
      (true, _, _) => 1,
      (_, true, _) => 2,
      (_, _, true) => 10,
      _ => 4,
    };
    final next = ticks + (increase ? step : -step);
    if ((ticks < lowEnd && next > lowEnd) ||
        (ticks > lowEnd && next < lowEnd)) {
      return lowEnd / _ticks;
    }
    return next.clamp(0, _ticks) / _ticks;
  }

  static String _label(double volume) {
    final ticks = _toTicks(volume);
    return ticks.isEven ? '${ticks ~/ 2}%' : '${ticks / 2}%';
  }

  @override
  State<VolumeRail> createState() => _VolumeState();
}

class _VolumeState extends State<VolumeRail>
    with SingleTickerProviderStateMixin {
  late final extension = AnimationController.unbounded(vsync: this);
  bool hover = false, drag = false;
  bool _stretchLeft = false;
  bool _fineDrag = false;
  double? _lastDragX;
  double _dragVolume = 0;

  @override
  void dispose() {
    extension.dispose();
    super.dispose();
  }

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (MediaQuery.disableAnimationsOf(context)) extension.value = 0;
  }

  bool get _shiftHeld => HardwareKeyboard.instance.isShiftPressed;

  void update(double x, {bool allowFineDrag = false}) {
    if (allowFineDrag && (_fineDrag || _shiftHeld) && _lastDragX != null) {
      _fineDrag = true;
      final dx = x - _lastDragX!;
      _lastDragX = x;
      _dragVolume = (_dragVolume + (dx / widget.width) * 0.25).clamp(0.0, 1.0);
      widget.onChanged(VolumeRail._toTicks(_dragVolume) / VolumeRail._ticks);
      return;
    }
    _lastDragX = x;
    final clamped = x.clamp(0.0, widget.width);
    _dragVolume = clamped / widget.width;
    widget.onChanged(VolumeRail._toTicks(_dragVolume) / VolumeRail._ticks);
    if (!MediaQuery.disableAnimationsOf(context)) {
      _stretchLeft = x < 0;
      extension.value =
          widget.maxStretch * (1 - exp(-(x - clamped).abs() / 42));
    }
  }

  void _handlePointerSignal(PointerSignalEvent event) {
    if (event is! PointerScrollEvent) return;
    final delta = _shiftHeld && event.scrollDelta.dy == 0
        ? event.scrollDelta.dx
        : event.scrollDelta.dy;
    if (delta == 0) return;
    widget.onChanged(
      VolumeRail.nudge(widget.volume, increase: delta < 0, fine: _shiftHeld),
    );
  }

  void release() {
    _lastDragX = null;
    _fineDrag = false;
    setState(() => drag = false);
    if (extension.value != 0) {
      extension.animateWith(
        ScrollSpringSimulation(
          const SpringDescription(mass: .86, stiffness: 315, damping: 21),
          extension.value,
          0,
          0,
        ),
      );
    }
  }

  @override
  Widget build(BuildContext context) {
    final simple = MediaQuery.disableAnimationsOf(context);
    final active = hover || drag;
    final clampedVol = widget.volume.clamp(0.0, 1.0);
    final label = VolumeRail._label(clampedVol);
    final labelWidth = label.length > 4 ? 38.0 : 32.0;
    final increased = VolumeRail.nudge(clampedVol, increase: true);
    final decreased = VolumeRail.nudge(clampedVol, increase: false);
    return Semantics(
      value: label,
      increasedValue: VolumeRail._label(increased),
      decreasedValue: VolumeRail._label(decreased),
      onIncrease: () => widget.onChanged(increased),
      onDecrease: () => widget.onChanged(decreased),
      child: Listener(
        onPointerSignal: _handlePointerSignal,
        child: MouseRegion(
          cursor: SystemMouseCursors.click,
          onEnter: (_) => setState(() => hover = true),
          onExit: (_) => setState(() => hover = false),
          child: GestureDetector(
            behavior: HitTestBehavior.opaque,
            dragStartBehavior: DragStartBehavior.down,
            onTapUp: (d) => update(d.localPosition.dx),
            onHorizontalDragStart: (d) {
              _dragVolume = clampedVol;
              _lastDragX = d.localPosition.dx;
              _fineDrag = _shiftHeld;
              setState(() => drag = true);
              if (!_fineDrag) update(d.localPosition.dx);
            },
            onHorizontalDragUpdate: (d) =>
                update(d.localPosition.dx, allowFineDrag: true),
            onHorizontalDragEnd: (_) => release(),
            onHorizontalDragCancel: release,
            child: SizedBox(
              width: widget.width,
              height: 36,
              child: AnimatedBuilder(
                animation: extension,
                builder: (context, track) {
                  // Keep the spring anchored to the dragged end through rebound.
                  final extra = extension.value;
                  final showIndicator = active || extension.isAnimating;
                  final width = widget.width + extra;
                  final scale = width / widget.width;
                  final left = _stretchLeft ? -extra : 0.0;
                  double indicatorLeft(double size) =>
                      left +
                      (clampedVol * width - size / 2).clamp(
                        0.0,
                        max(0.0, width - size),
                      );

                  return Stack(
                    clipBehavior: Clip.none,
                    alignment: Alignment.centerLeft,
                    children: [
                      Center(
                        child: Transform.scale(
                          key: const Key('volume-stretch'),
                          alignment: _stretchLeft
                              ? Alignment.centerRight
                              : Alignment.centerLeft,
                          scaleX: scale,
                          scaleY: 1 / scale,
                          child: track,
                        ),
                      ),
                      if (showIndicator)
                        Positioned(
                          left: indicatorLeft(11),
                          child: IgnorePointer(
                            child: Container(
                              key: const Key('volume-thumb'),
                              width: 11,
                              height: 11,
                              decoration: BoxDecoration(
                                color: Colors.white,
                                shape: BoxShape.circle,
                                boxShadow: [
                                  BoxShadow(
                                    color: Colors.black.withValues(alpha: 0.45),
                                    blurRadius: 4,
                                  ),
                                ],
                              ),
                            ),
                          ),
                        ),
                      if (showIndicator)
                        Positioned(
                          top: -1,
                          left: indicatorLeft(labelWidth),
                          child: IgnorePointer(
                            child: SizedBox(
                              width: labelWidth,
                              child: Text(
                                label,
                                maxLines: 1,
                                key: const Key('volume-percent-label'),
                                textAlign: TextAlign.center,
                                style: const TextStyle(
                                  fontSize: 10,
                                  fontWeight: FontWeight.w600,
                                  color: Colors.white70,
                                  fontFeatures: [FontFeature.tabularFigures()],
                                ),
                              ),
                            ),
                          ),
                        ),
                    ],
                  );
                },
                child: AnimatedContainer(
                  key: const Key('volume-track'),
                  duration: simple
                      ? Duration.zero
                      : const Duration(milliseconds: 150),
                  width: widget.width,
                  height: active && !simple ? 7 : 4,
                  decoration: BoxDecoration(
                    color: Colors.white24,
                    borderRadius: BorderRadius.circular(8),
                  ),
                  child: Align(
                    alignment: Alignment.centerLeft,
                    child: FractionallySizedBox(
                      key: const Key('volume-fill'),
                      alignment: Alignment.centerLeft,
                      widthFactor: clampedVol,
                      heightFactor: 1.0,
                      child: DecoratedBox(
                        decoration: BoxDecoration(
                          color: active && !simple
                              ? widget.accentColor
                              : Colors.white,
                          borderRadius: BorderRadius.circular(8),
                        ),
                      ),
                    ),
                  ),
                ),
              ),
            ),
          ),
        ),
      ),
    );
  }
}
