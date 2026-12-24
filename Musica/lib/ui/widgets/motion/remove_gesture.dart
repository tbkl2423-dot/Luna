/// Short pulls expose the trash button. A long pull or a quick left flick
/// removes the row on release, with a spring return for aborted gestures.
///
/// Works cleanly alongside 2D press-and-hold reordering (`TactileReorderList`).
///
library;

import 'dart:async';
import 'dart:math' as math;

import 'package:flutter/gestures.dart';
import 'package:flutter/physics.dart';
import 'package:material_ui/material_ui.dart';
import 'package:ytmusic_client/ui/theme/sona_icons.dart';

import '../visual_effects_preferences.dart';

final class RemoveGesture extends StatefulWidget {
  const RemoveGesture({
    super.key,
    required this.child,
    this.onDelete,
    this.confirmDelete,
    this.deleteLabel = 'Remove',
    this.actionWidth = 80.0,
    this.radius = 12.0,
    this.fullSwipeRatio = 0.45,
    this.autoCommitOnFullSwipe = true,
    this.dragResistance = 0.55,
    this.enabled = true,
  }) : assert((onDelete == null) != (confirmDelete == null));

  final Widget child;
  final FutureOr<void> Function()? onDelete;
  final Future<bool> Function()? confirmDelete;
  final String deleteLabel;
  final double actionWidth;
  final double radius;
  final double fullSwipeRatio;
  final bool autoCommitOnFullSwipe;
  final double dragResistance;
  final bool enabled;

  @override
  State<RemoveGesture> createState() => _RemoveGestureState();
}

final class _RemoveGestureState extends State<RemoveGesture>
    with TickerProviderStateMixin {
  static const Color _deleteColor = Color(0xFFE5484D);
  static const SpringDescription _snapSpring = SpringDescription(
    mass: 1.0,
    stiffness: 320.0,
    damping: 22.0,
  );

  late final AnimationController _offsetCtrl;
  late final AnimationController _collapseCtrl;
  double _rawSwipeLeft = 0.0;
  double _startOffset = 0.0;
  bool _committing = false;

  @override
  void initState() {
    super.initState();
    _offsetCtrl = AnimationController.unbounded(vsync: this, value: 0.0);
    _collapseCtrl = AnimationController(
      vsync: this,
      duration: const Duration(milliseconds: 200),
      value: 1.0,
    );
  }

  bool get _reduced =>
      MediaQuery.disableAnimationsOf(context) ||
      (VisualEffectsPreferences.maybeOf(context)?.performanceMode ?? false);

  void _animateOffsetTo(double target, {double velocity = 0.0}) {
    final reduced = _reduced;
    if (reduced) {
      _offsetCtrl.animateTo(
        target,
        duration: Duration.zero,
        curve: Curves.easeOut,
      );
      return;
    }
    final sim = SpringSimulation(
      _snapSpring,
      _offsetCtrl.value,
      target,
      velocity.clamp(-1800.0, 1800.0),
      tolerance: const Tolerance(distance: 0.5, velocity: 1.0),
    );
    _offsetCtrl.animateWith(sim);
  }

  Future<void> _commitDelete(double rowWidth, {bool swipe = false}) async {
    if (_committing || !widget.enabled) return;
    _committing = true;
    _offsetCtrl.stop();
    try {
      final confirm = widget.confirmDelete;
      if (confirm != null) {
        await confirm();
        return;
      }
      if (!_reduced) {
        final duration = Duration(milliseconds: swipe ? 130 : 200);
        _collapseCtrl.duration = duration;
        _offsetCtrl.animateTo(
          -rowWidth,
          duration: duration,
          curve: Curves.easeInOutCubic,
        );
        await _collapseCtrl.reverse().orCancel;
      }
      if (mounted && widget.enabled) await widget.onDelete!();
    } on TickerCanceled {
      // The item left the queue or was disabled during the gesture.
    } finally {
      if (mounted) {
        _committing = false;
        _rawSwipeLeft = 0;
        if (widget.confirmDelete != null && widget.enabled) {
          _animateOffsetTo(0);
        } else {
          _offsetCtrl.value = 0;
          _collapseCtrl.value = 1;
        }
      }
    }
  }

  @override
  void didUpdateWidget(RemoveGesture oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (!widget.enabled) {
      _offsetCtrl.value = 0;
      _collapseCtrl.value = 1;
    }
  }

  @override
  void dispose() {
    _offsetCtrl.dispose();
    _collapseCtrl.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    if (!widget.enabled) return widget.child;

    return RepaintBoundary(
      child: SizeTransition(
        sizeFactor: _collapseCtrl.drive(
          CurveTween(curve: Curves.easeInOutCubic),
        ),
        alignment: Alignment.topCenter,
        child: FadeTransition(
          opacity: _collapseCtrl,
          child: LayoutBuilder(
            builder: (context, constraints) {
              final rowWidth = constraints.maxWidth.isFinite
                  ? constraints.maxWidth
                  : 320.0;
              // Wide playlist rows should not require crossing the window.
              final fullSwipePx = math.min(
                180.0,
                rowWidth * widget.fullSwipeRatio,
              );

              return ClipRRect(
                borderRadius: BorderRadius.circular(widget.radius),
                child: RawGestureDetector(
                  behavior: HitTestBehavior.opaque,
                  gestures: <Type, GestureRecognizerFactory>{
                    _SwipeHorizontalDragRecognizer:
                        GestureRecognizerFactoryWithHandlers<
                          _SwipeHorizontalDragRecognizer
                        >(
                          () =>
                              _SwipeHorizontalDragRecognizer(debugOwner: this),
                          (instance) {
                            instance
                              // Count the first motion even on a single-event flick.
                              ..dragStartBehavior = DragStartBehavior.down
                              ..onlyAcceptDragOnThreshold = true
                              ..onStart = (_) {
                                if (_committing) return;
                                _startOffset = _offsetCtrl.value;
                                _rawSwipeLeft = 0;
                                _offsetCtrl.stop();
                              }
                              ..onUpdate = (details) {
                                if (_committing) return;
                                _rawSwipeLeft -= details.delta.dx;
                                // Apply resistance to the total displacement so
                                // backing out follows the same path at any frame rate.
                                final pull = _rawSwipeLeft - _startOffset;
                                final maxPullLeft = widget.autoCommitOnFullSwipe
                                    ? rowWidth
                                    : math.min(
                                        rowWidth,
                                        widget.actionWidth * 1.45,
                                      );
                                final resistance = widget.autoCommitOnFullSwipe
                                    ? widget.dragResistance
                                    : 0.25;
                                final next = pull < 0
                                    ? -pull * 0.18
                                    : -math.min(pull, widget.actionWidth) -
                                          math.max(
                                                0.0,
                                                pull - widget.actionWidth,
                                              ) *
                                              resistance;
                                _offsetCtrl.value = next.clamp(
                                  -maxPullLeft,
                                  14.0,
                                );
                              }
                              ..onEnd = (details) {
                                if (_committing) return;
                                final offset = _offsetCtrl.value;
                                final vx = details.velocity.pixelsPerSecond.dx;
                                final flick = instance.isFlick(
                                  _rawSwipeLeft,
                                  vx,
                                );
                                if (instance.cancelled || vx > 450) {
                                  _animateOffsetTo(0.0, velocity: vx);
                                } else if (widget.autoCommitOnFullSwipe &&
                                    (_rawSwipeLeft >= fullSwipePx || flick)) {
                                  _commitDelete(rowWidth, swipe: true);
                                } else if (-offset >=
                                        widget.actionWidth * 0.45 ||
                                    (vx < -450 && -offset >= 18.0)) {
                                  _animateOffsetTo(
                                    -widget.actionWidth,
                                    velocity: vx,
                                  );
                                } else {
                                  _animateOffsetTo(0.0, velocity: vx);
                                }
                              }
                              ..onCancel = () {
                                if (!_committing) {
                                  _animateOffsetTo(0.0);
                                }
                              };
                          },
                        ),
                  },
                  child: AnimatedBuilder(
                    animation: _offsetCtrl,
                    builder: (context, child) {
                      final dx = _offsetCtrl.value;
                      final revealWidth = math.max(0.0, -dx);
                      final isFullArmed =
                          widget.autoCommitOnFullSwipe &&
                          _rawSwipeLeft >= fullSwipePx;

                      return Stack(
                        alignment: Alignment.centerRight,
                        children: [
                          if (revealWidth > 1.0)
                            Positioned.fill(
                              child: Align(
                                alignment: Alignment.centerRight,
                                child: GestureDetector(
                                  onTap: () => _commitDelete(rowWidth),
                                  child: Container(
                                    width: math.max(
                                      widget.actionWidth,
                                      revealWidth + 12,
                                    ),
                                    decoration: BoxDecoration(
                                      color: isFullArmed
                                          ? const Color(0xFFFF3B42)
                                          : _deleteColor,
                                      borderRadius: BorderRadius.circular(
                                        widget.radius,
                                      ),
                                    ),
                                    alignment: Alignment.centerRight,
                                    padding: const EdgeInsets.symmetric(
                                      horizontal: 16,
                                    ),
                                    child: Column(
                                      mainAxisSize: MainAxisSize.min,
                                      children: [
                                        Icon(
                                          SonaIcons.trash,
                                          size: isFullArmed ? 20 : 18,
                                          color: Colors.white,
                                        ),
                                        const SizedBox(height: 2),
                                        Text(
                                          widget.deleteLabel,
                                          maxLines: 1,
                                          overflow: TextOverflow.clip,
                                          style: const TextStyle(
                                            fontSize: 11,
                                            fontWeight: FontWeight.w700,
                                            color: Colors.white,
                                          ),
                                        ),
                                      ],
                                    ),
                                  ),
                                ),
                              ),
                            ),
                          Transform.translate(
                            offset: Offset(dx, 0),
                            child: revealWidth > 8.0
                                ? GestureDetector(
                                    behavior: HitTestBehavior.opaque,
                                    onTap: () => _animateOffsetTo(0.0),
                                    child: AbsorbPointer(child: child),
                                  )
                                : child,
                          ),
                        ],
                      );
                    },
                    child: widget.child,
                  ),
                ),
              );
            },
          ),
        ),
      ),
    );
  }
}

/// Horizontal drag recognizer with desktop mouse jitter tolerance and strict
/// horizontal dominance so holding a row or dragging diagonally never
/// accidentally opens the swipe-to-remove action.
final class _SwipeHorizontalDragRecognizer
    extends HorizontalDragGestureRecognizer {
  _SwipeHorizontalDragRecognizer({super.debugOwner});

  final Map<int, Offset> _startPositions = <int, Offset>{};
  final Map<int, Offset> _latestPositions = <int, Offset>{};
  bool cancelled = false;
  Duration _downAt = Duration.zero;
  Duration _elapsed = Duration.zero;

  bool isFlick(double distance, double velocity) {
    const speed = 950.0;
    if (distance < 64) return false;
    if (velocity != 0) return velocity <= -speed;
    // A mouse flick can end before the velocity tracker has enough samples.
    return _elapsed > Duration.zero &&
        _elapsed <= const Duration(milliseconds: 160) &&
        distance * Duration.microsecondsPerSecond >=
            speed * _elapsed.inMicroseconds;
  }

  @override
  void addAllowedPointer(PointerDownEvent event) {
    if (_startPositions.isEmpty) {
      cancelled = false;
      _downAt = event.timeStamp;
      _elapsed = Duration.zero;
    }
    _startPositions[event.pointer] = event.position;
    _latestPositions[event.pointer] = event.position;
    super.addAllowedPointer(event);
  }

  @override
  void handleEvent(PointerEvent event) {
    // An accepted drag can receive onEnd even for a cancelled pointer.
    if (event is PointerCancelEvent) cancelled = true;
    if (event is PointerUpEvent) {
      _elapsed = event.timeStamp - _downAt;
      final start = _startPositions[event.pointer];
      if (start != null) {
        final delta = event.position - start;
        if (delta.dx.abs() < 1.5 * delta.dy.abs()) cancelled = true;
      }
    }
    if (event is PointerMoveEvent) {
      _latestPositions[event.pointer] = event.position;
    }
    super.handleEvent(event);
    if (event is PointerUpEvent || event is PointerCancelEvent) {
      _startPositions.remove(event.pointer);
      _latestPositions.remove(event.pointer);
    }
  }

  @override
  void rejectGesture(int pointer) {
    _startPositions.remove(pointer);
    _latestPositions.remove(pointer);
    super.rejectGesture(pointer);
  }

  @override
  bool hasSufficientGlobalDistanceToAccept(
    PointerDeviceKind pointerDeviceKind,
    double? deviceTouchSlop,
  ) {
    final slop = math.max(
      14.0,
      computeHitSlop(pointerDeviceKind, gestureSettings),
    );
    if (globalDistanceMoved.abs() <= slop) {
      return false;
    }
    for (final entry in _startPositions.entries) {
      final latest = _latestPositions[entry.key];
      if (latest == null) continue;
      final delta = latest - entry.value;
      if (delta.dx.abs() > slop && delta.dx.abs() >= delta.dy.abs() * 1.5) {
        return true;
      }
    }
    return false;
  }

  @override
  void dispose() {
    _startPositions.clear();
    _latestPositions.clear();
    super.dispose();
  }
}
