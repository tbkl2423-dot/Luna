/// Elastic horizontal segmented control with rubber stretch/squash and spring physics.
///
/// Supports both tap switching and horizontal drag scrubbing across slots.
///
/// Ownership: `lib/ui/widgets/motion/`. Uses `package:material_ui/material_ui.dart` only.
library;

import 'dart:math' as math;

import 'package:flutter/physics.dart';
import 'package:material_ui/material_ui.dart';

final class SlidingTabsOption<T> {
  const SlidingTabsOption({
    required this.value,
    required this.label,
    this.icon,
    this.key,
  });

  final T value;
  final String label;
  final IconData? icon;
  final Key? key;
}

final class SlidingTabs<T> extends StatefulWidget {
  const SlidingTabs({
    super.key,
    required this.options,
    required this.selected,
    required this.onSelected,
    this.equalSlots = true,
    this.expand = false,
    this.compact = false,
    this.trackColor = const Color(0xFF18181C),
    this.trackBorderColor = const Color(0xFF30303C),
    this.thumbColor = const Color(0xFFF4F2FB),
    this.activeTextColor = const Color(0xFF101017),
    this.inactiveTextColor = const Color(0xFFA1A1AA),
    this.radius = 11.5,
    this.inset = 3.5,
  });

  final List<SlidingTabsOption<T>> options;
  final T selected;
  final ValueChanged<T> onSelected;
  final bool equalSlots;
  final bool expand;
  final bool compact;
  final Color trackColor;
  final Color trackBorderColor;
  final Color thumbColor;
  final Color activeTextColor;
  final Color inactiveTextColor;
  final double radius;
  final double inset;

  @override
  State<SlidingTabs<T>> createState() => _SlidingTabsState<T>();
}

final class _SlidingTabsState<T> extends State<SlidingTabs<T>>
    with SingleTickerProviderStateMixin {
  static const SpringDescription _spring = SpringDescription(
    mass: 1.0,
    stiffness: 385.0,
    damping: 29.0,
  );

  late final AnimationController _posCtrl;
  bool _dragging = false;
  double _dragVelocity = 0.0;
  int _hoveredIndex = -1;

  int get _selectedIndex {
    final idx = widget.options.indexWhere((o) => o.value == widget.selected);
    return idx < 0 ? 0 : idx;
  }

  @override
  void initState() {
    super.initState();
    _posCtrl = AnimationController.unbounded(
      vsync: this,
      value: _selectedIndex.toDouble(),
    );
  }

  @override
  void didUpdateWidget(covariant SlidingTabs<T> oldWidget) {
    super.didUpdateWidget(oldWidget);
    final target = _selectedIndex.toDouble();
    if (!_dragging &&
        (oldWidget.selected != widget.selected ||
            oldWidget.options.length != widget.options.length ||
            oldWidget.options.indexWhere(
                  (o) => o.value == oldWidget.selected,
                ) !=
                _selectedIndex) &&
        (_posCtrl.value - target).abs() > 0.001) {
      _animateTo(target, velocity: _posCtrl.velocity);
    }
  }

  void _animateTo(double target, {double velocity = 0.0}) {
    final reduced = mounted && MediaQuery.disableAnimationsOf(context);
    if (reduced) {
      _posCtrl.value = target;
      return;
    }
    final sim = SpringSimulation(
      _spring,
      _posCtrl.value,
      target,
      velocity.clamp(-14.0, 14.0),
      tolerance: const Tolerance(distance: 0.002, velocity: 0.002),
    );
    _posCtrl.animateWith(sim);
  }

  @override
  void dispose() {
    _posCtrl.dispose();
    super.dispose();
  }

  List<double> _computeSlotWidths(double availableWidth, TextStyle labelStyle) {
    final n = widget.options.length;
    if (n == 0) return const [];
    if (widget.expand &&
        widget.equalSlots &&
        availableWidth.isFinite &&
        availableWidth > 0) {
      final w = availableWidth / n;
      return List<double>.filled(n, w);
    }
    final horizontalPad = widget.compact ? 18.0 : 24.0;
    final iconExtra = widget.compact ? 18.0 : 20.0;
    final natural = <double>[];
    for (final opt in widget.options) {
      final tp = TextPainter(
        text: TextSpan(text: opt.label, style: labelStyle),
        maxLines: 1,
        textDirection: TextDirection.ltr,
      )..layout();
      natural.add(
        tp.width + horizontalPad + (opt.icon != null ? iconExtra : 0.0),
      );
    }
    if (widget.equalSlots) {
      var slot = natural.reduce(math.max);
      if (availableWidth.isFinite &&
          availableWidth > 0 &&
          slot * n > availableWidth) {
        slot = availableWidth / n;
      }
      return List<double>.filled(n, slot);
    }
    final sum = natural.fold<double>(0.0, (a, b) => a + b);
    if (availableWidth.isFinite &&
        availableWidth > 0 &&
        sum > availableWidth &&
        sum > 0) {
      final scale = availableWidth / sum;
      return natural.map((w) => w * scale).toList(growable: false);
    }
    return natural;
  }

  List<double> _prefixOffsets(List<double> widths) {
    final offsets = <double>[];
    var acc = 0.0;
    for (final w in widths) {
      offsets.add(acc);
      acc += w;
    }
    return offsets;
  }

  double _slotIndexAtX(double localX, List<double> widths) {
    var acc = 0.0;
    for (var i = 0; i < widths.length; i++) {
      final end = acc + widths[i];
      if (localX <= end || i == widths.length - 1) {
        final frac = widths[i] > 0
            ? ((localX - acc) / widths[i]).clamp(0.0, 1.0)
            : 0.0;
        return i + (frac - 0.5);
      }
      acc = end;
    }
    return 0.0;
  }

  void _selectIndex(int index, {double velocity = 0.0}) {
    if (index < 0 || index >= widget.options.length) return;
    _animateTo(index.toDouble(), velocity: velocity);
    final chosen = widget.options[index].value;
    if (chosen != widget.selected) {
      widget.onSelected(chosen);
    }
  }

  @override
  Widget build(BuildContext context) {
    if (widget.options.isEmpty) return const SizedBox.shrink();

    final height = widget.compact ? 30.0 : 38.0;
    final fontSize = widget.compact ? 11.5 : 13.0;
    final labelStyle = TextStyle(
      fontSize: fontSize,
      fontWeight: FontWeight.w600,
      letterSpacing: widget.compact ? 0.2 : -0.1,
    );

    return LayoutBuilder(
      builder: (context, constraints) {
        final innerAvailable = constraints.hasBoundedWidth
            ? math.max(0.0, constraints.maxWidth - widget.inset * 2 - 2)
            : double.infinity;
        final slotWidths = _computeSlotWidths(innerAvailable, labelStyle);
        final offsets = _prefixOffsets(slotWidths);
        final innerTotalWidth = slotWidths.fold<double>(0.0, (a, b) => a + b);
        final thumbRadius = math.max(4.0, widget.radius - widget.inset * 0.6);

        return GestureDetector(
          behavior: HitTestBehavior.opaque,
          onHorizontalDragStart: (details) {
            _dragging = true;
            _dragVelocity = 0.0;
            _posCtrl.stop();
          },
          onHorizontalDragUpdate: (details) {
            final maxIdx = (widget.options.length - 1).toDouble();
            final rawIdx = _slotIndexAtX(
              details.localPosition.dx - widget.inset,
              slotWidths,
            );
            // Rubbery resistance past the track ends.
            double next;
            if (rawIdx < 0.0) {
              next = rawIdx * 0.22;
            } else if (rawIdx > maxIdx) {
              next = maxIdx + (rawIdx - maxIdx) * 0.22;
            } else {
              next = rawIdx;
            }
            _dragVelocity = details.delta.dx * 0.16;
            _posCtrl.value = next;
          },
          onHorizontalDragEnd: (details) {
            _dragging = false;
            final target = _posCtrl.value.round().clamp(
              0,
              widget.options.length - 1,
            );
            final avgSlot = innerTotalWidth / widget.options.length;
            final v = avgSlot > 0
                ? details.velocity.pixelsPerSecond.dx / avgSlot
                : 0.0;
            _dragVelocity = 0.0;
            _selectIndex(target, velocity: v);
          },
          onHorizontalDragCancel: () {
            _dragging = false;
            _dragVelocity = 0.0;
            _animateTo(_selectedIndex.toDouble());
          },
          child: Container(
            width: innerTotalWidth + widget.inset * 2 + 2,
            height: height,
            padding: EdgeInsets.all(widget.inset),
            decoration: BoxDecoration(
              color: widget.trackColor,
              borderRadius: BorderRadius.circular(widget.radius),
              border: Border.all(color: widget.trackBorderColor, width: 1),
            ),
            child: AnimatedBuilder(
              animation: _posCtrl,
              builder: (context, _) {
                final maxIdx = (widget.options.length - 1).toDouble();
                final pos = _posCtrl.value;
                final clampedPos = pos.clamp(0.0, maxIdx);
                final lo = clampedPos.floor();
                final hi = clampedPos.ceil();
                final frac = clampedPos - lo;

                final baseLeft =
                    offsets[lo] + (offsets[hi] - offsets[lo]) * frac;
                final baseWidth =
                    slotWidths[lo] + (slotWidths[hi] - slotWidths[lo]) * frac;

                // Velocity-driven elastic stretch + vertical squash (disabled in reduced motion).
                final reduced = MediaQuery.disableAnimationsOf(context);
                final activeSpeed = reduced
                    ? 0.0
                    : (_dragging
                          ? _dragVelocity.abs()
                          : _posCtrl.velocity.abs());
                final edgeOvershoot = reduced
                    ? 0.0
                    : (pos < 0.0 ? -pos : (pos > maxIdx ? pos - maxIdx : 0.0));
                final stretchFactor =
                    (activeSpeed * 0.032 + edgeOvershoot * 0.35).clamp(
                      0.0,
                      0.22,
                    );
                final squashFactor = (stretchFactor * 0.24).clamp(0.0, 0.08);

                final extraW = baseWidth * stretchFactor;
                final thumbW = (baseWidth + extraW).clamp(
                  baseWidth,
                  innerTotalWidth,
                );
                final dir = _dragging
                    ? _dragVelocity.sign
                    : _posCtrl.velocity.sign;
                final shiftLeft = dir > 0
                    ? baseLeft - extraW * 0.3
                    : (dir < 0
                          ? baseLeft - extraW * 0.7
                          : baseLeft - extraW * 0.5);
                final thumbLeft = shiftLeft
                    .clamp(0.0, math.max(0.0, innerTotalWidth - thumbW))
                    .toDouble();
                final innerH = height - widget.inset * 2 - 2;
                final thumbH = innerH * (1.0 - squashFactor);

                return Stack(
                  alignment: Alignment.centerLeft,
                  children: [
                    // Let the leading edge catch a little light during travel.
                    Positioned(
                      left: thumbLeft,
                      top: (innerH - thumbH) / 2,
                      width: thumbW,
                      height: thumbH,
                      child: DecoratedBox(
                        decoration: BoxDecoration(
                          color: widget.thumbColor,
                          gradient: stretchFactor == 0
                              ? null
                              : LinearGradient(
                                  begin: dir < 0
                                      ? Alignment.centerRight
                                      : Alignment.centerLeft,
                                  end: dir < 0
                                      ? Alignment.centerLeft
                                      : Alignment.centerRight,
                                  colors: [
                                    widget.thumbColor,
                                    Color.lerp(
                                      widget.thumbColor,
                                      Colors.white,
                                      stretchFactor * .82,
                                    )!,
                                  ],
                                ),
                          borderRadius: BorderRadius.circular(thumbRadius),
                          boxShadow: [
                            BoxShadow(
                              color: Colors.black.withValues(alpha: 0.35),
                              blurRadius: 8,
                              offset: const Offset(0, 2),
                            ),
                          ],
                        ),
                      ),
                    ),

                    // Interactive labels
                    Row(
                      mainAxisSize: MainAxisSize.min,
                      children: [
                        for (var i = 0; i < widget.options.length; i++)
                          _buildSlot(
                            index: i,
                            option: widget.options[i],
                            width: slotWidths[i],
                            height: innerH,
                            activeStrength: (1.0 - (pos - i).abs()).clamp(
                              0.0,
                              1.0,
                            ),
                            labelStyle: labelStyle,
                            thumbRadius: thumbRadius,
                          ),
                      ],
                    ),
                  ],
                );
              },
            ),
          ),
        );
      },
    );
  }

  Widget _buildSlot({
    required int index,
    required SlidingTabsOption<T> option,
    required double width,
    required double height,
    required double activeStrength,
    required TextStyle labelStyle,
    required double thumbRadius,
  }) {
    final hovered = _hoveredIndex == index;
    final inactiveColor = hovered
        ? const Color(0xFFF4F2FB)
        : widget.inactiveTextColor;
    final fg = Color.lerp(
      inactiveColor,
      widget.activeTextColor,
      activeStrength,
    )!;

    return MouseRegion(
      cursor: SystemMouseCursors.click,
      onEnter: (_) => setState(() => _hoveredIndex = index),
      onExit: (_) {
        if (_hoveredIndex == index) setState(() => _hoveredIndex = -1);
      },
      child: GestureDetector(
        key: option.key,
        behavior: HitTestBehavior.opaque,
        onTap: () => _selectIndex(index),
        child: SizedBox(
          width: width,
          height: height,
          child: Center(
            child: Row(
              mainAxisSize: MainAxisSize.min,
              children: [
                if (option.icon != null) ...[
                  Icon(option.icon, size: widget.compact ? 13 : 15, color: fg),
                  const SizedBox(width: 5),
                ],
                Flexible(
                  child: Text(
                    option.label,
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                    style: labelStyle.copyWith(color: fg),
                  ),
                ),
              ],
            ),
          ),
        ),
      ),
    );
  }
}
