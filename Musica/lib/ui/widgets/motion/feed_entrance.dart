import 'dart:math' as math;

import 'package:flutter/rendering.dart' show RenderAbstractViewport;
import 'package:material_ui/material_ui.dart';

/// The first feed is laid out beneath the splash. Wait for its reveal before
/// starting the entrance, even when the list was already built offstage.
class ContentRevealGate extends InheritedWidget {
  const ContentRevealGate({
    super.key,
    required this.ready,
    required super.child,
  });
  final bool ready;
  @override
  bool updateShouldNotify(ContentRevealGate oldWidget) =>
      ready != oldWidget.ready;
}

class FeedEntrance extends StatefulWidget {
  const FeedEntrance({
    super.key,
    required this.padding,
    required this.children,
  });
  final EdgeInsetsGeometry padding;
  final List<Widget> children;

  @override
  State<FeedEntrance> createState() => _ContentListState();
}

class _ContentListState extends State<FeedEntrance> {
  final seen = <Object>{};
  final waiting = <_EntranceState>{};
  bool scheduled = false;
  bool ready = false;

  void checkVisibility() {
    if (scheduled || !ready || waiting.isEmpty) return;
    scheduled = true;
    WidgetsBinding.instance.addPostFrameCallback((_) {
      scheduled = false;
      if (!mounted || !ready) return;
      final visible = waiting.where((item) => item.visible).toList()
        ..sort((a, b) => a.widget.index.compareTo(b.widget.index));
      for (final (order, item) in visible.indexed) {
        waiting.remove(item);
        seen.add(item.widget.id);
        item.start(order);
      }
    });
  }

  @override
  Widget build(BuildContext context) {
    final reduced = MediaQuery.disableAnimationsOf(context);
    final gate = context
        .dependOnInheritedWidgetOfExactType<ContentRevealGate>();
    ready = (gate?.ready ?? true) && TickerMode.valuesOf(context).enabled;
    checkVisibility();
    return NotificationListener<Notification>(
      onNotification: (notice) {
        if (notice is ScrollMetricsNotification ||
            notice is ScrollNotification) {
          checkVisibility();
        }
        return false;
      },
      child: ListView(
        padding: widget.padding,
        children: [
          for (final (index, child) in widget.children.indexed)
            if (child is SizedBox && child.child == null)
              child
            else
              _Entrance(
                key: ValueKey(child.key ?? (index, child.runtimeType)),
                owner: this,
                id: child.key ?? (index, child.runtimeType),
                index: index,
                reduced: reduced,
                child: child,
              ),
        ],
      ),
    );
  }
}

class _Entrance extends StatefulWidget {
  const _Entrance({
    super.key,
    required this.owner,
    required this.id,
    required this.index,
    required this.reduced,
    required this.child,
  });
  final _ContentListState owner;
  final Object id;
  final int index;
  final bool reduced;
  final Widget child;

  @override
  State<_Entrance> createState() => _EntranceState();
}

class _EntranceState extends State<_Entrance>
    with SingleTickerProviderStateMixin {
  late final _progress = AnimationController(vsync: this);
  Animation<double>? _motion;
  late bool done;

  @override
  void initState() {
    super.initState();
    done = widget.reduced || widget.owner.seen.contains(widget.id);
    if (done) {
      widget.owner.seen.add(widget.id);
    } else {
      widget.owner.waiting.add(this);
      widget.owner.checkVisibility();
    }
  }

  @override
  void didUpdateWidget(_Entrance oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (!done && widget.reduced) {
      widget.owner.waiting.remove(this);
      widget.owner.seen.add(widget.id);
      _progress.stop();
      done = true;
    }
  }

  // Measure the layout box, not the translated artwork. Tall sections
  // use the viewport height so that their threshold is always reachable.
  bool get visible {
    if (!mounted) return false;
    final box = context.findRenderObject();
    if (box is! RenderBox ||
        !box.attached ||
        !box.hasSize ||
        box.size.isEmpty) {
      return false;
    }
    final RenderObject? viewport = RenderAbstractViewport.maybeOf(box);
    if (viewport is! RenderBox || !viewport.hasSize) return false;
    final top = box.localToGlobal(Offset.zero, ancestor: viewport).dy;
    final height = box.size.height;
    final limit = viewport.size.height;
    final overlap = math.min(top + height, limit) - math.max(top, 0.0);
    return limit > 0 && overlap >= math.min(height, limit) * .12;
  }

  void start(int order) {
    // Bound the tail on tall windows and after a page-sized scroll.
    final delay = math.min(order, 4) * 68;
    final total = 740 + delay;
    _progress.duration = Duration(milliseconds: total);
    _motion = _progress.drive(
      CurveTween(curve: Interval(delay / total, 1, curve: Curves.easeOutQuart)),
    );
    setState(() {});
    _progress.forward().whenComplete(() {
      if (mounted) setState(() => done = true);
    });
  }

  @override
  void dispose() {
    widget.owner.waiting.remove(this);
    _progress.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    return AnimatedBuilder(
      animation: _progress,
      child: widget.child,
      builder: (context, child) {
        final value = done ? 1.0 : _motion?.value ?? 0.0;
        return IgnorePointer(
          ignoring: value == 0,
          child: Opacity(
            opacity: Curves.easeOut.transform(value),
            child: Transform.translate(
              offset: Offset(0, 76 * (1 - value)),
              child: child,
            ),
          ),
        );
      },
    );
  }
}
