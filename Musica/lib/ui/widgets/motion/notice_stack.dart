import 'dart:math' as math;

import 'package:flutter/gestures.dart';
import 'package:flutter/physics.dart';
import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';

/// Shared exponential-out curve used for lift, fade, and slot collapse motion.
const Cubic kToastEaseOutCurve = Cubic(0.23, 1.0, 0.32, 1.0);

/// Default toast display lifetime before the bottom countdown fuse finishes.
const Duration kToastDefaultDuration = Duration(milliseconds: 2500);

/// Entrance horizontal glide duration (right-to-left).
const Duration kToastEnterSlideDuration = Duration(milliseconds: 400);

/// Exit horizontal glide duration (left-to-right, 70% of entrance duration).
const Duration kToastExitSlideDuration = Duration(milliseconds: 280);

/// Slot height collapse duration after a stacked notice fades out.
const Duration kToastCollapseDuration = Duration(milliseconds: 200);

/// Minimum horizontal travel before a pointer drag begins moving the card.
const double kToastDragDeadZonePx = 3.0;

/// Asymptotic travel cap for leftward pull resistance.
const double kToastPullResistPx = 24.0;

/// Stiffness factor for leftward rubberband resistance.
const double kToastPullResistFactor = 0.55;

/// Minimum rightward displacement for distance-based swipe dismissal.
const double kToastSwipeDismissDistancePx = 40.0;

/// Minimum rightward release velocity (px/ms) for flick dismissal.
const double kToastFlickVelocityPxPerMs = 0.11;

/// Perceptual duration of the snap-back spring on cancelled drags.
const Duration kToastSettleSpringDuration = Duration(milliseconds: 500);

/// Bounce factor of the snap-back spring on cancelled drags.
const double kToastSettleSpringBounce = 0.2;

/// Perceptual duration of the critically damped rightward swipe-out spring.
const Duration kToastSwipeOutSpringDuration = Duration(milliseconds: 300);

/// Opacity fade duration during a rightward swipe-out dismissal.
const Duration kToastSwipeOutFadeDuration = Duration(milliseconds: 200);

/// Reduced-motion fallback settle duration.
const Duration kToastReducedMotionSettleDuration = Duration(milliseconds: 200);

/// Computes asymptotic rubberband resistance for leftward drags (`offset < 0`).
///
/// Positive (rightward) offsets pass through 1:1. Negative offsets asymptotically
/// approach `-maxTravel` without ever exceeding it.
double computeToastPullResistance(
  double offset, {
  double maxTravel = kToastPullResistPx,
  double stiffness = kToastPullResistFactor,
}) {
  if (offset >= 0.0 || maxTravel <= 0.0 || stiffness <= 0.0) {
    return offset;
  }
  return (offset * maxTravel * stiffness) /
      (maxTravel + stiffness * offset.abs());
}

/// A timestamped horizontal drag position sample used for velocity estimation.
typedef ToastDragSample = ({int timestampMicros, double offsetX});

/// Estimates horizontal release velocity in logical pixels per millisecond from
/// a short sliding window of pointer samples.
///
/// Returns `0.0` if fewer than two samples were recorded, if the pointer paused
/// for longer than [staleThresholdMs] before release, or if samples share an
/// identical synthetic timestamp.
double estimateToastDragVelocityPxPerMs(
  List<ToastDragSample> samples,
  int releaseTimeMicros, {
  int staleThresholdMs = 100,
}) {
  if (samples.length < 2) return 0.0;
  final oldest = samples.first;
  final newest = samples.last;
  if (releaseTimeMicros - newest.timestampMicros > staleThresholdMs * 1000) {
    return 0.0;
  }
  final elapsedMicros = newest.timestampMicros - oldest.timestampMicros;
  if (elapsedMicros <= 0) return 0.0;
  final dtMs = math.max(1.0, elapsedMicros / 1000.0);
  return (newest.offsetX - oldest.offsetX) / dtMs;
}

class _ToastEntry {
  const _ToastEntry({
    required this.text,
    required this.lifetime,
    required this.icon,
    required this.tint,
    required this.actionLabel,
    required this.onAction,
    required this.preview,
    required this.dismissible,
    required this.pauseOnHover,
  });

  final String text;
  final Duration lifetime;
  final IconData? icon;
  final Color? tint;
  final String? actionLabel;
  final VoidCallback? onAction;
  final bool preview;
  final bool dismissible;
  final bool pauseOnHover;
}

class AppToastController extends ChangeNotifier {
  final List<_ToastEntry> _entries = <_ToastEntry>[];

  bool get hayAvisos => _entries.isNotEmpty;

  void show({
    required String message,
    bool preview = false,
    Duration duration = kToastDefaultDuration,
    IconData? icon,
    Color? stripeColor,
    String? actionLabel,
    VoidCallback? onAction,
    bool dismissible = true,
    bool pauseOnHover = true,
  }) {
    if (message.trim().isEmpty) return;
    _entries.removeWhere((item) => item.preview);
    if (preview && _entries.length >= 3) return;
    if (_entries.length >= 3) _entries.removeAt(0);
    _entries.add(
      _ToastEntry(
        text: message,
        lifetime: duration,
        icon: icon,
        tint: stripeColor,
        actionLabel: actionLabel,
        onAction: onAction,
        preview: preview,
        dismissible: dismissible,
        pauseOnHover: pauseOnHover,
      ),
    );
    notifyListeners();
  }

  void dismissAll() {
    if (_entries.isEmpty) return;
    _entries.clear();
    notifyListeners();
  }

  void _remove(_ToastEntry item) {
    if (_entries.remove(item)) notifyListeners();
  }
}

class AppToastHost extends StatelessWidget {
  const AppToastHost({
    super.key,
    required this.controller,
    required this.child,
    this.bottomOffset = 28,
    this.defaultStripeColor = const Color(0xffc6acf8),
  });

  final AppToastController controller;
  final Widget child;
  final double bottomOffset;
  final Color defaultStripeColor;

  static void show(
    BuildContext context, {
    required String message,
    bool preview = false,
    Duration duration = kToastDefaultDuration,
    IconData? icon,
    Color? stripeColor,
    String? actionLabel,
    VoidCallback? onAction,
    bool dismissible = true,
    bool pauseOnHover = true,
  }) {
    final host = context.findAncestorWidgetOfExactType<AppToastHost>();
    if (host != null) {
      host.controller.show(
        message: message,
        preview: preview,
        icon: icon,
        stripeColor: stripeColor,
        actionLabel: actionLabel,
        onAction: onAction,
        duration: duration,
        dismissible: dismissible,
        pauseOnHover: pauseOnHover,
      );
    } else {
      ScaffoldMessenger.maybeOf(context)?.showSnackBar(
        SnackBar(
          content: Text(message),
          duration: duration,
          action: onAction != null && actionLabel != null
              ? SnackBarAction(label: actionLabel, onPressed: onAction)
              : null,
        ),
      );
    }
  }

  @override
  Widget build(BuildContext context) {
    return Stack(
      fit: StackFit.expand,
      children: [
        child,
        Positioned(
          right: 0,
          left: 14,
          bottom: 0,
          child: Align(
            alignment: Alignment.bottomRight,
            child: ConstrainedBox(
              constraints: const BoxConstraints(maxWidth: 392),
              child: ListenableBuilder(
                listenable: controller,
                builder: (_, _) {
                  final entries = controller._entries;
                  final stacked = entries.length > 1;
                  return Column(
                    mainAxisSize: MainAxisSize.min,
                    children: [
                      for (final item in entries)
                        _ToastBanner(
                          key: ObjectKey(item),
                          item: item,
                          accent: item.tint ?? defaultStripeColor,
                          collapseSlotOnExit: stacked,
                          onRemoved: () => controller._remove(item),
                        ),
                      if (bottomOffset > 0) SizedBox(height: bottomOffset),
                    ],
                  );
                },
              ),
            ),
          ),
        ),
      ],
    );
  }
}

enum _ToastPhase { open, closing, gone }

enum _DismissCause { timeout, action, escape }

class _ActivePointerDrag {
  _ActivePointerDrag({
    required this.pointerId,
    required this.startGlobalX,
    required ToastDragSample initialSample,
  }) : samples = <ToastDragSample>[initialSample];

  final int pointerId;
  final double startGlobalX;
  double? grabOffset;
  bool moved = false;
  final List<ToastDragSample> samples;

  void recordSample(ToastDragSample sample) {
    samples.add(sample);
    if (samples.length > 4) {
      samples.removeAt(0);
    }
  }
}

class _ToastBanner extends StatefulWidget {
  const _ToastBanner({
    super.key,
    required this.item,
    required this.accent,
    required this.collapseSlotOnExit,
    required this.onRemoved,
  });

  final _ToastEntry item;
  final Color accent;
  final bool collapseSlotOnExit;
  final VoidCallback onRemoved;

  @override
  State<_ToastBanner> createState() => _ToastBannerState();
}

class _ToastBannerState extends State<_ToastBanner>
    with TickerProviderStateMixin, WidgetsBindingObserver {
  final GlobalKey _cardKey = GlobalKey();
  final GlobalKey _actionKey = GlobalKey();
  late final FocusNode _focusNode = FocusNode(debugLabel: 'SonaToastCard');

  late final AnimationController _fuseController;
  late final AnimationController _slideController;
  late final CurvedAnimation _slideCurve;
  late final AnimationController _dragXController;
  late final AnimationController _fadeController;
  late final CurvedAnimation _fadeCurve;
  late final AnimationController _collapseController;
  late final CurvedAnimation _collapseCurve;
  late final Listenable _cardMotion;
  late final Listenable _slotMotion;

  _ToastPhase _phase = _ToastPhase.open;
  bool _isSwipingOut = false;
  bool _instantClose = false;
  bool _notifiedRemoved = false;
  bool _actionTriggered = false;
  bool _startedEntrance = false;
  bool _reducedMotion = false;

  bool _hovered = false;
  bool _interacting = false;
  bool _focused = false;
  bool _appHidden = false;
  bool _lastInputWasKeyboard = false;

  _ActivePointerDrag? _activeDrag;
  _DismissCause? _deferredClose;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);

    final lifetime = widget.item.lifetime;
    _fuseController = AnimationController(
      vsync: this,
      duration: lifetime > Duration.zero
          ? lifetime
          : const Duration(milliseconds: 1),
      animationBehavior: AnimationBehavior.preserve,
    )..addStatusListener(_onFuseStatus);

    _slideController = AnimationController(
      vsync: this,
      duration: kToastEnterSlideDuration,
      reverseDuration: kToastExitSlideDuration,
      animationBehavior: AnimationBehavior.preserve,
    )..addStatusListener(_onSlideStatus);
    _slideCurve = CurvedAnimation(
      parent: _slideController,
      curve: kToastEaseOutCurve,
      reverseCurve: kToastEaseOutCurve.flipped,
    );

    _dragXController = AnimationController.unbounded(
      vsync: this,
      value: 0.0,
      animationBehavior: AnimationBehavior.preserve,
    );

    _fadeController = AnimationController(
      vsync: this,
      value: 1.0,
      duration: kToastSwipeOutFadeDuration,
      animationBehavior: AnimationBehavior.preserve,
    )..addStatusListener(_onFadeStatus);
    _fadeCurve = CurvedAnimation(
      parent: _fadeController,
      curve: Curves.linear,
      reverseCurve: kToastEaseOutCurve.flipped,
    );

    _collapseController = AnimationController(
      vsync: this,
      value: 1.0,
      duration: kToastCollapseDuration,
      animationBehavior: AnimationBehavior.preserve,
    )..addStatusListener(_onCollapseStatus);
    _collapseCurve = CurvedAnimation(
      parent: _collapseController,
      curve: Curves.linear,
      reverseCurve: kToastEaseOutCurve.flipped,
    );

    _cardMotion = Listenable.merge([_dragXController, _fadeCurve]);
    _slotMotion = Listenable.merge([_collapseCurve, _slideCurve]);
  }

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    _reducedMotion = MediaQuery.disableAnimationsOf(context);
    if (!_startedEntrance) {
      _startedEntrance = true;
      if (_reducedMotion) {
        _slideController.value = 1.0;
      } else {
        _slideController.forward(from: 0.0);
      }
      if (widget.item.lifetime > Duration.zero) {
        _fuseController.value = 0.0;
        _syncFuse();
      }
    }
  }

  @override
  void didUpdateWidget(covariant _ToastBanner oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (!widget.item.pauseOnHover && _hovered) {
      _hovered = false;
      _syncFuse();
    }
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    // Pause countdown only when hidden/minimized; keep running when unfocused
    // on a secondary monitor (AppLifecycleState.inactive).
    final hidden =
        state == AppLifecycleState.hidden ||
        state == AppLifecycleState.paused ||
        state == AppLifecycleState.detached;
    if (hidden != _appHidden) {
      _appHidden = hidden;
      _syncFuse();
    }
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    _focusNode.dispose();
    _slideCurve.dispose();
    _fadeCurve.dispose();
    _collapseCurve.dispose();
    _fuseController.dispose();
    _slideController.dispose();
    _dragXController.dispose();
    _fadeController.dispose();
    _collapseController.dispose();
    super.dispose();
  }

  bool get _shouldPauseFuse =>
      _hovered || _interacting || _focused || _appHidden;

  void _syncFuse() {
    if (!mounted || widget.item.lifetime <= Duration.zero) return;
    if (_phase != _ToastPhase.open || _isSwipingOut) {
      _fuseController.stop();
      return;
    }
    if (_shouldPauseFuse) {
      _fuseController.stop();
    } else if (!_fuseController.isCompleted && !_fuseController.isAnimating) {
      _fuseController.forward();
    }
  }

  void _onFuseStatus(AnimationStatus status) {
    if (status == AnimationStatus.completed && mounted) {
      _beginClose(_DismissCause.timeout);
    }
  }

  void _onSlideStatus(AnimationStatus status) {
    if (status == AnimationStatus.dismissed &&
        mounted &&
        _phase == _ToastPhase.closing) {
      _enterGone();
    }
  }

  void _onFadeStatus(AnimationStatus status) {
    if (status == AnimationStatus.dismissed && mounted && _isSwipingOut) {
      _enterGone();
    }
  }

  void _onCollapseStatus(AnimationStatus status) {
    if (status == AnimationStatus.dismissed &&
        mounted &&
        _phase == _ToastPhase.gone) {
      _notifyRemoved();
    }
  }

  void _beginClose(_DismissCause cause) {
    if (_phase != _ToastPhase.open || _isSwipingOut) return;
    if (_activeDrag != null) {
      _deferredClose = cause;
      return;
    }

    _fuseController.stop();
    final immediate =
        cause == _DismissCause.escape ||
        (cause == _DismissCause.action && _lastInputWasKeyboard) ||
        _reducedMotion;
    _instantClose = immediate;

    if (immediate) {
      _phase = _ToastPhase.gone;
      _notifyRemoved();
      return;
    }

    setState(() {
      _phase = _ToastPhase.closing;
    });
    _slideController.reverse();
  }

  void _rescueFromClosing() {
    if (_phase != _ToastPhase.closing || _isSwipingOut) return;
    setState(() {
      _phase = _ToastPhase.open;
      _instantClose = false;
    });
    _fadeController.value = 1.0;
    _dragXController.stop();
    _slideController.forward();
    if (widget.item.lifetime > Duration.zero) {
      _fuseController.value = 0.0;
    }
  }

  void _enterGone() {
    if (_phase == _ToastPhase.gone || !mounted) return;
    _dragXController.stop();
    _isSwipingOut = false;
    _phase = _ToastPhase.gone;

    if (_instantClose || _reducedMotion || !widget.collapseSlotOnExit) {
      _notifyRemoved();
      return;
    }

    setState(() {});
    _collapseController.reverse(from: _collapseController.value);
  }

  void _notifyRemoved() {
    if (_notifiedRemoved || !mounted) return;
    _notifiedRemoved = true;
    widget.onRemoved();
  }

  void _launchSwipeOut(double currentX, double velocityPxPerMs) {
    if (_isSwipingOut || _phase == _ToastPhase.gone) return;
    _fuseController.stop();
    _deferredClose = null;
    setState(() {
      _isSwipingOut = true;
    });

    if (!_reducedMotion) {
      final cardWidth = _cardKey.currentContext?.size?.width ?? 356.0;
      final exitSpring = SpringDescription.withDurationAndBounce(
        duration: kToastSwipeOutSpringDuration,
        bounce: 0.0,
      );
      _dragXController.animateWith(
        SpringSimulation(
          exitSpring,
          currentX,
          currentX + cardWidth,
          velocityPxPerMs * 1000.0,
          tolerance: const Tolerance(distance: 0.1, velocity: 0.5),
        ),
      );
    }

    _fadeController.reverse(from: _fadeController.value);
  }

  bool _isPointInsideActionButton(Offset globalPosition) {
    final actionContext = _actionKey.currentContext;
    if (actionContext == null) return false;
    final renderObj = actionContext.findRenderObject();
    if (renderObj is! RenderBox || !renderObj.hasSize) return false;
    final local = renderObj.globalToLocal(globalPosition);
    return renderObj.paintBounds.contains(local);
  }

  void _handlePointerDown(PointerDownEvent event) {
    _lastInputWasKeyboard = false;
    if (event.kind == PointerDeviceKind.mouse &&
        event.buttons != kPrimaryMouseButton) {
      return;
    }
    if (!widget.item.dismissible ||
        _activeDrag != null ||
        _isSwipingOut ||
        _phase == _ToastPhase.gone) {
      return;
    }
    if (_isPointInsideActionButton(event.position)) {
      return;
    }
    if (_phase == _ToastPhase.closing) {
      _rescueFromClosing();
    }

    _dragXController.stop();
    _activeDrag = _ActivePointerDrag(
      pointerId: event.pointer,
      startGlobalX: event.position.dx,
      initialSample: (
        timestampMicros: event.timeStamp.inMicroseconds,
        offsetX: _dragXController.value,
      ),
    );
    _interacting = true;
    _syncFuse();
  }

  void _handlePointerMove(PointerMoveEvent event) {
    final drag = _activeDrag;
    if (drag == null || drag.pointerId != event.pointer) return;

    if (drag.grabOffset == null) {
      final deltaFromStart = event.position.dx - drag.startGlobalX;
      if (deltaFromStart.abs() < kToastDragDeadZonePx) return;
      final anchor =
          drag.startGlobalX + deltaFromStart.sign * kToastDragDeadZonePx;
      drag.grabOffset = anchor - _dragXController.value;
      setState(() {});
    }

    final rawOffset = event.position.dx - drag.grabOffset!;
    final nextOffset = rawOffset >= 0.0
        ? rawOffset
        : computeToastPullResistance(rawOffset);
    _dragXController.value = nextOffset;
    drag.moved = true;
    drag.recordSample((
      timestampMicros: event.timeStamp.inMicroseconds,
      offsetX: nextOffset,
    ));
  }

  void _finishPointerInteraction(
    PointerEvent event, {
    required bool allowDismiss,
  }) {
    final drag = _activeDrag;
    if (drag == null || drag.pointerId != event.pointer) return;

    final hadGrab = drag.grabOffset != null;
    _activeDrag = null;
    _interacting = false;
    if (hadGrab && mounted) {
      setState(() {});
    }

    final currentX = _dragXController.value;
    final velocityPxPerMs = estimateToastDragVelocityPxPerMs(
      drag.samples,
      event.timeStamp.inMicroseconds,
    );

    final shouldDismiss =
        allowDismiss &&
        currentX > 0.0 &&
        (velocityPxPerMs > kToastFlickVelocityPxPerMs ||
            (currentX >= kToastSwipeDismissDistancePx &&
                velocityPxPerMs >= 0.0));

    if (shouldDismiss) {
      _launchSwipeOut(currentX, velocityPxPerMs);
      return;
    }

    if (drag.moved && currentX != 0.0) {
      if (_reducedMotion) {
        _dragXController.animateTo(
          0.0,
          duration: kToastReducedMotionSettleDuration,
          curve: kToastEaseOutCurve,
        );
      } else {
        final settleSpring = SpringDescription.withDurationAndBounce(
          duration: kToastSettleSpringDuration,
          bounce: kToastSettleSpringBounce,
        );
        _dragXController.animateWith(
          SpringSimulation(
            settleSpring,
            currentX,
            0.0,
            velocityPxPerMs * 1000.0,
            tolerance: const Tolerance(distance: 0.05, velocity: 0.5),
          ),
        );
      }
    }

    final queuedClose = _deferredClose;
    _deferredClose = null;
    if (queuedClose != null) {
      _beginClose(queuedClose);
    } else {
      _syncFuse();
    }
  }

  KeyEventResult _handleKeyEvent(FocusNode node, KeyEvent event) {
    if (event is! KeyDownEvent) return KeyEventResult.ignored;
    if (event.logicalKey == LogicalKeyboardKey.enter ||
        event.logicalKey == LogicalKeyboardKey.space) {
      _lastInputWasKeyboard = true;
    }
    if (event.logicalKey == LogicalKeyboardKey.escape &&
        widget.item.dismissible) {
      _beginClose(_DismissCause.escape);
      return KeyEventResult.handled;
    }
    return KeyEventResult.ignored;
  }

  void _handleActionPressed() {
    if (_actionTriggered || _phase == _ToastPhase.gone || _isSwipingOut) return;
    _actionTriggered = true;
    widget.item.onAction?.call();
    if (_phase == _ToastPhase.open) {
      _beginClose(_DismissCause.action);
    } else if (_lastInputWasKeyboard || _reducedMotion) {
      _instantClose = true;
      _enterGone();
    }
  }

  @override
  Widget build(BuildContext context) {
    final item = widget.item;
    final isSwiping = _activeDrag?.grabOffset != null;
    final ignoreHitTests = _phase == _ToastPhase.gone || _isSwipingOut;

    final cardContent = Semantics(
      liveRegion: true,
      child: Material(
        key: _cardKey,
        elevation: 8,
        shadowColor: Colors.black.withValues(alpha: 0.55),
        color: Color.lerp(const Color(0xff16161c), widget.accent, 0.064),
        clipBehavior: Clip.antiAlias,
        shape: RoundedRectangleBorder(
          borderRadius: BorderRadius.circular(14),
          side: BorderSide(
            color: Colors.white.withValues(alpha: 0.08),
            width: 1,
          ),
        ),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            Padding(
              padding: const EdgeInsets.fromLTRB(15, 11, 12, 11),
              child: Row(
                children: [
                  if (item.icon != null) ...[
                    Icon(item.icon, color: widget.accent, size: 19),
                    const SizedBox(width: 10),
                  ],
                  Expanded(
                    child: Text(
                      item.text,
                      maxLines: 3,
                      overflow: TextOverflow.ellipsis,
                      style: const TextStyle(
                        fontSize: 13,
                        height: 1.35,
                        color: Colors.white,
                      ),
                    ),
                  ),
                  if (item.actionLabel != null && item.onAction != null)
                    Flexible(
                      fit: FlexFit.loose,
                      child: TextButton(
                        key: _actionKey,
                        onPressed: _handleActionPressed,
                        child: Text(
                          item.actionLabel!,
                          maxLines: 1,
                          overflow: TextOverflow.ellipsis,
                          style: TextStyle(
                            color: widget.accent,
                            fontWeight: FontWeight.w600,
                          ),
                        ),
                      ),
                    ),
                ],
              ),
            ),
            if (item.lifetime > Duration.zero)
              AnimatedBuilder(
                animation: _fuseController,
                builder: (_, child) {
                  final remaining = (1.0 - _fuseController.value).clamp(
                    0.0,
                    1.0,
                  );
                  return Transform(
                    alignment: Alignment.centerLeft,
                    transform: Matrix4.diagonal3Values(remaining, 1.0, 1.0),
                    child: child,
                  );
                },
                child: SizedBox(
                  width: double.infinity,
                  height: 2.5,
                  child: ColoredBox(color: widget.accent),
                ),
              ),
          ],
        ),
      ),
    );

    final interactiveCard = AnimatedBuilder(
      animation: _cardMotion,
      builder: (_, child) => Transform.translate(
        offset: Offset(_dragXController.value, 0),
        child: Opacity(opacity: _fadeCurve.value.clamp(0.0, 1.0), child: child),
      ),
      child: IgnorePointer(
        ignoring: ignoreHitTests,
        child: Focus(
          focusNode: _focusNode,
          onFocusChange: (hasFocus) {
            if (_focused != hasFocus) {
              _focused = hasFocus;
              _syncFuse();
            }
          },
          onKeyEvent: _handleKeyEvent,
          child: MouseRegion(
            cursor: isSwiping
                ? SystemMouseCursors.grabbing
                : (item.dismissible
                      ? SystemMouseCursors.grab
                      : MouseCursor.defer),
            onEnter: (event) {
              if (item.pauseOnHover && event.kind == PointerDeviceKind.mouse) {
                _hovered = true;
                _syncFuse();
              }
            },
            onExit: (event) {
              if (event.kind == PointerDeviceKind.mouse) {
                _hovered = false;
                _syncFuse();
              }
            },
            child: Listener(
              behavior: HitTestBehavior.translucent,
              onPointerDown: _handlePointerDown,
              onPointerMove: _handlePointerMove,
              onPointerUp: (event) =>
                  _finishPointerInteraction(event, allowDismiss: true),
              onPointerCancel: (event) =>
                  _finishPointerInteraction(event, allowDismiss: false),
              child: cardContent,
            ),
          ),
        ),
      ),
    );

    return AnimatedBuilder(
      animation: _slotMotion,
      builder: (_, child) {
        final heightFactor = _collapseCurve.value.clamp(0.0, 1.0);
        final slideProgress = _slideCurve.value.clamp(0.0, 1.0);
        final slideOutX = 1.0 - slideProgress;

        Widget content = FractionalTranslation(
          translation: Offset(slideOutX, 0),
          child: Opacity(opacity: slideProgress, child: child),
        );

        if (heightFactor < 1.0) {
          content = ClipRect(
            child: Align(
              alignment: Alignment.bottomRight,
              heightFactor: heightFactor,
              child: content,
            ),
          );
        }
        return content;
      },
      child: Padding(
        padding: const EdgeInsets.only(top: 10, right: 14),
        child: interactiveCard,
      ),
    );
  }
}
