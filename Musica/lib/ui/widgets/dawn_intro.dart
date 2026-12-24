import 'dart:ui' as ui;

import 'package:material_ui/material_ui.dart';

import 'sona_logo_mark.dart';

class DawnIntro extends StatefulWidget {
  const DawnIntro({
    super.key,
    required this.isReady,
    required this.reducedMotion,
    this.onContentVisible,
    this.waitForStartup = false,
    this.minShowcaseDuration = const Duration(milliseconds: 920),
    this.revealDuration = const Duration(milliseconds: 1740),
    required this.onFinished,
  });
  final bool isReady, reducedMotion;
  final VoidCallback onFinished;
  final VoidCallback? onContentVisible;
  final bool waitForStartup;
  final Duration minShowcaseDuration, revealDuration;
  @override
  State<DawnIntro> createState() => _IntroState();
}

class _IntroState extends State<DawnIntro> with SingleTickerProviderStateMixin {
  late final clock = AnimationController.unbounded(vsync: this);
  ui.FragmentShader? effect;
  Offset pointer = const Offset(-1024, -1024);
  Offset tap = Offset.zero;
  double tappedAt = -10;
  bool finished = false, revealing = false;
  @override
  void initState() {
    super.initState();
    if (!widget.reducedMotion &&
        WidgetsBinding.instance is WidgetsFlutterBinding) {
      load();
    }
    clock.addStatusListener((status) {
      if (!mounted || finished || status != AnimationStatus.completed) return;
      if (widget.waitForStartup && !widget.isReady) {
        clock.animateTo(clock.value + 1, duration: const Duration(seconds: 1));
      } else if (widget.reducedMotion || revealing) {
        finish();
      } else if (widget.isReady || clock.value >= 2.34) {
        release();
      } else {
        clock.animateTo(2.35, duration: const Duration(milliseconds: 1430));
      }
    });
    clock.animateTo(
      .92,
      duration: widget.reducedMotion
          ? const Duration(milliseconds: 125)
          : widget.minShowcaseDuration,
    );
  }

  Future<void> load() async {
    try {
      final program = await ui.FragmentProgram.fromAsset('shaders/dawn.frag');
      if (mounted) setState(() => effect = program.fragmentShader());
    } on Exception {
      /* Keep the solid backdrop. */
    }
  }

  double begin = 0;
  void release() {
    if (revealing) return;
    revealing = true;
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (mounted) widget.onContentVisible?.call();
    });
    begin = clock.value;
    clock.animateTo(begin + 1.74, duration: widget.revealDuration);
  }

  void finish() {
    if (finished) return;
    finished = true;
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (mounted) {
        if (!revealing) widget.onContentVisible?.call();
        widget.onFinished();
      }
    });
  }

  @override
  void didUpdateWidget(DawnIntro old) {
    super.didUpdateWidget(old);
    if (widget.reducedMotion &&
        !finished &&
        (!widget.waitForStartup || widget.isReady)) {
      clock.stop();
      finish();
    } else if (!revealing &&
        !finished &&
        widget.isReady &&
        clock.value >= .92) {
      release();
    }
  }

  @override
  void dispose() {
    clock.dispose();
    effect?.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => ExcludeSemantics(
    child: Listener(
      behavior: HitTestBehavior.opaque,
      onPointerDown: (event) {
        if (event.buttons != 1 || widget.reducedMotion || finished) return;
        tap = event.localPosition;
        tappedAt = clock.value;
      },
      child: MouseRegion(
        onHover: (e) => pointer = e.localPosition,
        onExit: (_) => pointer = const Offset(-1024, -1024),
        child: AnimatedBuilder(
          animation: clock,
          builder: (_, mark) {
            final v = revealing
                ? Curves.easeInOutSine.transform(
                    ((clock.value - begin) / 1.74).clamp(0, 1),
                  )
                : 0.0;
            return Stack(
              fit: StackFit.expand,
              children: [
                if (effect != null)
                  CustomPaint(
                    painter: _DawnPainter(
                      effect!,
                      clock.value,
                      v,
                      pointer,
                      tap,
                      clock.value - tappedAt,
                    ),
                  )
                else
                  ColoredBox(
                    color: const Color(0xff110e16).withValues(alpha: 1 - v),
                  ),
                Center(
                  child: Opacity(
                    opacity: 1 - (v / .16).clamp(0, 1),
                    child: Transform.translate(
                      offset: Offset(0, -10 * (v / .16).clamp(0, 1)),
                      child: mark,
                    ),
                  ),
                ),
              ],
            );
          },
          child: const Row(
            mainAxisSize: MainAxisSize.min,
            children: [
              SonaLogoMark(size: 52),
              SizedBox(width: 14),
              Text(
                'Sona',
                style: TextStyle(
                  color: Colors.white,
                  fontWeight: FontWeight.w700,
                  fontSize: 34,
                  fontFamily: 'Inter',
                  letterSpacing: -1.4,
                  shadows: [Shadow(color: Color(0xcc070611), blurRadius: 14)],
                  decoration: TextDecoration.none,
                ),
              ),
            ],
          ),
        ),
      ),
    ),
  );
}

class _DawnPainter extends CustomPainter {
  const _DawnPainter(
    this.program,
    this.time,
    this.reveal,
    this.pointer,
    this.tap,
    this.age,
  );
  final ui.FragmentShader program;
  final double time, reveal;
  final Offset pointer, tap;
  final double age;
  @override
  void paint(Canvas canvas, Size size) {
    if (size.isEmpty) return;
    var i = 0;
    for (final v in [
      size.width,
      size.height,
      time,
      reveal,
      pointer.dx / size.width,
      pointer.dy / size.height,
      tap.dx - size.width / 2,
      tap.dy - size.height / 2,
      age,
    ]) {
      program.setFloat(i++, v);
    }
    canvas.drawRect(Offset.zero & size, Paint()..shader = program);
  }

  @override
  bool shouldRepaint(_DawnPainter old) => true;
}
