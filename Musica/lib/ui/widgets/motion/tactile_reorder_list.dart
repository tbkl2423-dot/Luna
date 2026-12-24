/// Tactile 2D press-and-hold drag-to-reorder list (YouTube Music style, zero 6-dot handles).
///
/// Every item can be grabbed directly by pressing and holding anywhere on the
/// row (`TactileLongPressDragListener`). Once lifted, the floating card moves
/// freely in 2D (`X` and `Y`) across the window and glides back smoothly in a
/// 2D arc into its target slot on release. Short clicks still trigger `onTap`,
/// left swipes before the hold threshold reach `RemoveGesture`, and
/// right-clicks still open context menus.
///
/// Ownership: `lib/ui/widgets/motion/`. Uses `package:material_ui/material_ui.dart` only.
library;

import 'dart:async';
import 'dart:math' as math;
import 'dart:ui';

import 'package:flutter/gestures.dart';
import 'package:material_ui/material_ui.dart';
import 'package:ytmusic_client/ui/theme/app_theme.dart';

/// Crisp desktop/touch hold duration before a press lifts the row for 2D dragging.
const Duration kTactileReorderHoldDelay = Duration(milliseconds: 190);

/// Minimum pointer jitter tolerance (logical px) while holding before drag starts.
/// Prevents Windows high-DPI mouse micro-movements from canceling the hold.
const double kTactileReorderMinSlop = 10.0;

final class TactileReorderList extends StatefulWidget {
  const TactileReorderList({
    super.key,
    required this.itemCount,
    required this.itemBuilder,
    required this.onReorder,
    required this.accentColor,
    this.dragEnabled = true,
    this.holdDelay = kTactileReorderHoldDelay,
    this.shrinkWrap = false,
    this.physics,
    this.padding,
  });

  final int itemCount;
  final IndexedWidgetBuilder itemBuilder;
  final void Function(int oldIndex, int newIndex) onReorder;
  final Color accentColor;
  final bool dragEnabled;
  final Duration holdDelay;
  final bool shrinkWrap;
  final ScrollPhysics? physics;
  final EdgeInsets? padding;

  @override
  State<TactileReorderList> createState() => _TactileReorderListState();
}

final class _TactileReorderListState extends State<TactileReorderList> {
  final ValueNotifier<double> _dragDeltaX = ValueNotifier<double>(0.0);
  int? _pendingPointer;
  double _pendingAnchorX = 0.0;
  int? _activePointer;
  double _anchorX = 0.0;
  double _releaseDeltaX = 0.0;
  bool _dragging = false;
  bool _routeAttached = false;

  void _recordPointerDown(PointerDownEvent event) {
    if (event.buttons != kPrimaryButton) return;
    _pendingPointer = event.pointer;
    _pendingAnchorX = event.position.dx;
  }

  void _attachPointerRoute() {
    if (_routeAttached) return;
    _routeAttached = true;
    GestureBinding.instance.pointerRouter.addGlobalRoute(
      _handleGlobalPointerEvent,
    );
  }

  void _detachPointerRoute() {
    if (!_routeAttached) return;
    _routeAttached = false;
    GestureBinding.instance.pointerRouter.removeGlobalRoute(
      _handleGlobalPointerEvent,
    );
  }

  void _handleGlobalPointerEvent(PointerEvent event) {
    if (!_dragging || event.pointer != _activePointer) return;
    if (event is PointerMoveEvent) {
      _dragDeltaX.value = event.position.dx - _anchorX;
    } else if (event is PointerUpEvent || event is PointerCancelEvent) {
      _releaseDeltaX = _dragDeltaX.value;
      _activePointer = null;
      _detachPointerRoute();
    }
  }

  void _handleReorderStart(int index) {
    _dragging = true;
    _activePointer = _pendingPointer;
    _anchorX = _pendingAnchorX;
    _releaseDeltaX = 0.0;
    _dragDeltaX.value = 0.0;
    if (_activePointer != null) {
      _attachPointerRoute();
    }
  }

  void _handleReorderEnd(int index) {
    _releaseDeltaX = _dragDeltaX.value;
    _dragging = false;
    _activePointer = null;
    _detachPointerRoute();
  }

  @override
  void dispose() {
    _detachPointerRoute();
    _dragDeltaX.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    return ScrollConfiguration(
      behavior: const NoMouseDragScrollBehavior(),
      child: ReorderableListView.builder(
        itemCount: widget.itemCount,
        buildDefaultDragHandles: false,
        shrinkWrap: widget.shrinkWrap,
        physics: widget.physics,
        padding: widget.padding,
        onReorderItem: widget.onReorder,
        onReorderStart: _handleReorderStart,
        onReorderEnd: _handleReorderEnd,
        proxyDecorator: (child, index, animation) {
          return AnimatedBuilder(
            animation: Listenable.merge([animation, _dragDeltaX]),
            child: child,
            builder: (context, staticChild) {
              final t = Curves.easeOutCubic.transform(animation.value);
              final dx = _dragging ? _dragDeltaX.value : _releaseDeltaX * t;
              return Transform.translate(
                offset: Offset(dx, 0),
                child: MouseRegion(
                  cursor: _dragging
                      ? SystemMouseCursors.grabbing
                      : SystemMouseCursors.basic,
                  child: tactileProxySurface(
                    staticChild!,
                    t,
                    widget.accentColor,
                  ),
                ),
              );
            },
          );
        },
        itemBuilder: (context, index) {
          final built = widget.itemBuilder(context, index);
          final itemKey = built.key != null
              ? ValueKey<Object?>(('tactile-drag', built.key))
              : ValueKey<String>('tactile-reorder-$index');
          return TactileLongPressDragListener(
            key: itemKey,
            index: index,
            enabled: widget.dragEnabled,
            delay: widget.holdDelay,
            onPointerDownCallback: _recordPointerDown,
            child: built,
          );
        },
      ),
    );
  }
}

Widget tactileProxySurface(Widget child, double t, Color accentColor) {
  final radius = BorderRadius.circular(10);
  return Material(
    color: Colors.transparent,
    borderRadius: radius,
    elevation: lerpDouble(0.0, 14.0, t) ?? 0.0,
    shadowColor: Colors.black.withValues(alpha: 0.72),
    child: DecoratedBox(
      position: DecorationPosition.foreground,
      decoration: BoxDecoration(
        borderRadius: radius,
        border: Border.all(
          color: accentColor.withValues(alpha: 0.72 * t),
          width: 1.3,
        ),
      ),
      child: ClipRRect(
        borderRadius: radius,
        child: ColoredBox(
          color: AppColors.cardHover,
          child: ExcludeSemantics(child: child),
        ),
      ),
    ),
  );
}

Widget tactileProxy(
  Widget child,
  Animation<double> animation,
  Color accentColor,
) {
  return AnimatedBuilder(
    animation: animation,
    child: child,
    builder: (context, staticChild) {
      final t = Curves.easeOutCubic.transform(animation.value);
      return tactileProxySurface(staticChild!, t, accentColor);
    },
  );
}

/// Press-and-hold reorder listener wrapping an entire row (no 6-dot handle).
final class TactileLongPressDragListener
    extends ReorderableDelayedDragStartListener {
  const TactileLongPressDragListener({
    super.key,
    required super.child,
    required super.index,
    super.enabled = true,
    this.delay = kTactileReorderHoldDelay,
    this.onPointerDownCallback,
  });

  final Duration delay;
  final void Function(PointerDownEvent event)? onPointerDownCallback;

  @override
  Widget build(BuildContext context) {
    final listener = super.build(context);
    if (!enabled || onPointerDownCallback == null) {
      return listener;
    }
    return Listener(onPointerDown: onPointerDownCallback, child: listener);
  }

  @override
  MultiDragGestureRecognizer createRecognizer() {
    return ForgivingDelayedMultiDragGestureRecognizer(
      delay: delay,
      debugOwner: this,
      allowedButtonsFilter: (int buttons) => buttons == kPrimaryButton,
    );
  }
}

/// Delayed multi-drag recognizer with desktop-friendly mouse jitter tolerance.
final class ForgivingDelayedMultiDragGestureRecognizer
    extends DelayedMultiDragGestureRecognizer {
  ForgivingDelayedMultiDragGestureRecognizer({
    super.delay = kTactileReorderHoldDelay,
    this.minSlop = kTactileReorderMinSlop,
    super.debugOwner,
    super.supportedDevices,
    super.allowedButtonsFilter,
  });

  final double minSlop;

  @override
  MultiDragPointerState createNewPointerState(PointerDownEvent event) {
    final baseSlop = computeHitSlop(event.kind, gestureSettings);
    return _ForgivingDelayedPointerState(
      event.position,
      delay,
      math.max(minSlop, baseSlop),
      event.kind,
      gestureSettings,
    );
  }
}

final class _ForgivingDelayedPointerState extends MultiDragPointerState {
  _ForgivingDelayedPointerState(
    super.initialPosition,
    Duration delay,
    this.slop,
    super.kind,
    super.gestureSettings,
  ) {
    _timer = Timer(delay, _delayPassed);
  }

  final double slop;
  Timer? _timer;
  GestureMultiDragStartCallback? _starter;

  void _delayPassed() {
    _timer = null;
    if (_starter != null) {
      _starter!(initialPosition);
      _starter = null;
    } else {
      resolve(GestureDisposition.accepted);
    }
  }

  void _ensureTimerStopped() {
    _timer?.cancel();
    _timer = null;
  }

  @override
  void accepted(GestureMultiDragStartCallback starter) {
    if (_timer == null) {
      starter(initialPosition);
    } else {
      _starter = starter;
    }
  }

  @override
  void checkForResolutionAfterMove() {
    if (_timer == null) {
      return;
    }
    if ((pendingDelta?.distance ?? 0.0) > slop) {
      resolve(GestureDisposition.rejected);
      _ensureTimerStopped();
    }
  }

  @override
  void dispose() {
    _ensureTimerStopped();
    super.dispose();
  }
}
