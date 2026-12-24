import 'package:material_ui/material_ui.dart';

class QueueCurtain extends StatefulWidget {
  const QueueCurtain({
    super.key,
    required this.open,
    required this.child,
    required this.accent,
  });
  final bool open;
  final Color accent;
  final Widget child;
  @override
  State<QueueCurtain> createState() => _Curtain();
}

class _Curtain extends State<QueueCurtain> with SingleTickerProviderStateMixin {
  late final controller = AnimationController(
    vsync: this,
    duration: const Duration(milliseconds: 720),
    reverseDuration: const Duration(milliseconds: 365),
    value: widget.open ? 1 : 0,
  );
  @override
  void didUpdateWidget(QueueCurtain old) {
    super.didUpdateWidget(old);
    if (old.open != widget.open) sync();
  }

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    sync();
  }

  void sync() {
    if (MediaQuery.disableAnimationsOf(context)) {
      controller.value = widget.open ? 1 : 0;
    } else if (widget.open) {
      controller.forward();
    } else {
      controller.reverse();
    }
  }

  @override
  void dispose() {
    controller.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    if (MediaQuery.disableAnimationsOf(context)) {
      return widget.open
          ? SizedBox(width: 348, child: widget.child)
          : const SizedBox.shrink();
    }
    const bg = Color(0xff08080a);
    return AnimatedBuilder(
      animation: controller,
      child: _Timeline(animation: controller, child: widget.child),
      builder: (_, child) {
        final t = controller.value;
        if (t == 0 && !widget.open) return const SizedBox.shrink();
        // The panel can be reversed at any point. Use the same geometry on
        // both passes so the leading edge stays under the pointer.
        final width = const Interval(
          0,
          .62,
          curve: Curves.easeOutCubic,
        ).transform(t);
        Widget layer(int n, Widget panel) {
          final v = Interval(
            n * .082,
            .47 + n * .082,
            curve: const Cubic(.14, .69, .17, 1),
          ).transform(t);
          return FractionalTranslation(
            key: ValueKey('queue-layer-$n'),
            translation: Offset(1 - v, 0),
            child: panel,
          );
        }

        final prelayerOpacity =
            1.0 - const Interval(.65, 1.0, curve: Curves.easeOut).transform(t);

        return SizedBox(
          width: 348 * width,
          child: ClipRect(
            child: OverflowBox(
              alignment: Alignment.centerRight,
              minWidth: 348,
              maxWidth: 348,
              child: Stack(
                fit: StackFit.expand,
                children: [
                  if (prelayerOpacity > 0.001) ...[
                    layer(
                      0,
                      ColoredBox(
                        color: Color.lerp(
                          bg,
                          widget.accent,
                          .38,
                        )!.withValues(alpha: prelayerOpacity),
                      ),
                    ),
                    layer(
                      1,
                      ColoredBox(
                        color: Color.lerp(
                          bg,
                          widget.accent,
                          .17,
                        )!.withValues(alpha: prelayerOpacity),
                      ),
                    ),
                  ],
                  layer(2, child!),
                ],
              ),
            ),
          ),
        );
      },
    );
  }
}

class _Timeline extends InheritedWidget {
  const _Timeline({required this.animation, required super.child});
  final Animation<double> animation;
  @override
  bool updateShouldNotify(_Timeline old) => old.animation != animation;
}

class Cascade extends StatelessWidget {
  const Cascade(this.index, {super.key, required this.child});
  final int index;
  final Widget child;
  @override
  Widget build(BuildContext context) {
    final clock = context
        .dependOnInheritedWidgetOfExactType<_Timeline>()
        ?.animation;
    if (clock == null || index > 8) return child;
    final v = clock.drive(
      CurveTween(
        curve: Interval(
          (164 + index * 37) / 720,
          (424 + index * 37) / 720,
          curve: Curves.easeOutCubic,
        ),
      ),
    );
    return FadeTransition(
      opacity: v,
      child: SlideTransition(
        position: Tween(
          begin: const Offset(.078, .08),
          end: Offset.zero,
        ).animate(v),
        child: child,
      ),
    );
  }
}
