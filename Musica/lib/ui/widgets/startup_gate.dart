import 'dart:async';
import 'dart:math';

import 'package:ytmusic_client/ui/widgets/motion/feed_entrance.dart';
import 'package:material_ui/material_ui.dart';
import 'package:ytmusic_client/ui/widgets/dawn_intro.dart';

class StartupGate extends StatefulWidget {
  const StartupGate({
    super.key,
    this.reducedMotion,
    required this.startup,
    this.minimum = Duration.zero,
    this.onRevealComplete,
  });
  final bool Function()? reducedMotion;
  final Future<Widget> startup;
  final Duration minimum;
  final VoidCallback? onRevealComplete;
  @override
  State<StartupGate> createState() => _Startup();
}

class _Startup extends State<StartupGate> {
  late final Future<Widget> ready = widget.minimum <= Duration.zero
      ? widget.startup
      : Future.wait<Object?>([
          widget.startup,
          Future<void>.delayed(widget.minimum),
        ]).then((results) => results.first as Widget);

  bool shown = true;
  bool _visible = false;
  bool _rootPainted = false;
  bool _settleScheduled = false;

  void _scheduleRevealAfterFirstRootFrames() {
    if (_settleScheduled || _rootPainted) return;
    _settleScheduled = true;
    // Let the newly mounted ProductionApp complete its heavy first layout,
    // font-atlas rasterization, and shader warm-up hidden behind the splash
    // before driving the reveal animation so every reveal frame stays smooth.
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (!mounted) return;
      WidgetsBinding.instance.addPostFrameCallback((_) {
        if (mounted && !_rootPainted) {
          setState(() => _rootPainted = true);
        }
      });
    });
  }

  @override
  Widget build(BuildContext context) => Directionality(
    textDirection: TextDirection.ltr,
    child: FutureBuilder<Widget>(
      future: ready,
      builder: (context, snapshot) {
        final root = snapshot.data;
        final startupDone = snapshot.connectionState == ConnectionState.done;
        if (startupDone && root != null && !_rootPainted) {
          _scheduleRevealAfterFirstRootFrames();
        }
        return Stack(
          fit: StackFit.expand,
          children: [
            if (root != null)
              ContentRevealGate(ready: _visible || !shown, child: root)
            else
              const ColoredBox(color: Color(0xff08080a)),
            if (shown)
              DawnIntro(
                isReady: startupDone && (root == null || _rootPainted),
                waitForStartup: true,
                minShowcaseDuration: const Duration(milliseconds: 420),
                revealDuration: const Duration(milliseconds: 1150),
                reducedMotion: widget.reducedMotion?.call() ?? false,
                onContentVisible: () => setState(() => _visible = true),
                onFinished: () {
                  setState(() => shown = false);
                  widget.onRevealComplete?.call();
                },
              ),
            if (snapshot.hasError)
              const Center(
                child: Icon(Icons.error_outline, color: Colors.white),
              ),
          ],
        );
      },
    ),
  );
}

class GuideHost extends StatefulWidget {
  const GuideHost({
    super.key,
    required this.child,
    required this.link,
    required this.text,
    required this.onShown,
    this.timeout = const Duration(seconds: 8),
    this.shortened = const Duration(seconds: 3),
  });
  final Widget child;
  final LayerLink link;
  final String? text;
  final VoidCallback onShown;
  final Duration timeout, shortened;
  @override
  State<GuideHost> createState() => _Guide();
}

class _Guide extends State<GuideHost> {
  Timer? expiry, click;
  String? message;
  @override
  void initState() {
    super.initState();
    start();
  }

  @override
  void didUpdateWidget(GuideHost old) {
    super.didUpdateWidget(old);
    if (old.link != widget.link) start();
  }

  void start() {
    expiry?.cancel();
    click?.cancel();
    click = null;
    message = widget.text;
    if (message == null) return;
    final link = widget.link;
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (!mounted || widget.link != link || link.leaderSize == null) return;
      expiry = Timer(widget.timeout, hide);
      widget.onShown();
    });
  }

  void hide() {
    expiry?.cancel();
    click?.cancel();
    if (mounted) setState(() => message = null);
  }

  @override
  void dispose() {
    expiry?.cancel();
    click?.cancel();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final simple = MediaQuery.disableAnimationsOf(context);
    return Listener(
      behavior: HitTestBehavior.translucent,
      onPointerDown: (_) {
        if (message != null) click ??= Timer(widget.shortened, hide);
      },
      child: Stack(
        children: [
          widget.child,
          Positioned(
            left: 0,
            top: 0,
            child: IgnorePointer(
              child: CompositedTransformFollower(
                link: widget.link,
                showWhenUnlinked: false,
                targetAnchor: Alignment.bottomRight,
                followerAnchor: Alignment.topRight,
                child: AnimatedSwitcher(
                  duration: simple
                      ? Duration.zero
                      : const Duration(milliseconds: 180),
                  child: message == null
                      ? const SizedBox.shrink()
                      : TweenAnimationBuilder<double>(
                          key: ValueKey(message),
                          duration: simple ? Duration.zero : widget.timeout,
                          tween: Tween(begin: 0, end: 1),
                          builder: (_, v, child) => Transform.translate(
                            offset: Offset(0, 3 + 2 * sin(v * 8 * pi)),
                            child: Opacity(
                              opacity: simple ? 1 : (v * 6).clamp(0, 1),
                              child: child,
                            ),
                          ),
                          child: Column(
                            crossAxisAlignment: CrossAxisAlignment.end,
                            children: [
                              const Padding(
                                padding: EdgeInsets.only(right: 14),
                                child: Icon(
                                  Icons.arrow_upward_rounded,
                                  color: Colors.white,
                                  size: 21,
                                ),
                              ),
                              Container(
                                width: 248,
                                padding: const EdgeInsets.all(14),
                                decoration: BoxDecoration(
                                  color: const Color(0xff202025),
                                  border: Border.all(color: Colors.white24),
                                  borderRadius: BorderRadius.circular(16),
                                ),
                                child: Text(
                                  message!,
                                  style: const TextStyle(
                                    inherit: false,
                                    fontFamily: 'Inter',
                                    fontSize: 13,
                                    height: 1.45,
                                    color: Colors.white,
                                  ),
                                ),
                              ),
                            ],
                          ),
                        ),
                ),
              ),
            ),
          ),
        ],
      ),
    );
  }
}
