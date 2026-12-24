import 'dart:async';
import 'dart:math' as math;
import 'dart:ui' as ui;

import 'package:flutter/foundation.dart' show listEquals;
import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';
import 'package:ytmusic_client/state/models/models.dart';

import 'visual_effects_preferences.dart';
import 'visual_frame_clock.dart';

/// Persisted phase, cursor position, and palette memory for a backdrop scene.
class SoundScene {
  SoundScene._(this.name);
  final String name;
  static final shore = SoundScene._('shore');
  static final resonance = SoundScene._('resonance');
  double seconds = 0;
  Offset pointer = const Offset(.5, .68);
  List<Color>? memory;
  void reset() {
    seconds = 0;
    pointer = const Offset(.5, .68);
    memory = null;
  }
}

abstract class SoundCanvas extends StatefulWidget {
  /// Luna: que tan fuerte suena otra app, cuando la musica sale de ella; null si sale de Sona.
  static double? Function()? nivelAjeno;

  SoundScene get scene;
  const SoundCanvas({
    super.key,
    this.palette = TrackPalette.fallback,
    required this.child,
    required this.isPlaying,
    this.enabled = true,
    this.fallback = const SizedBox.shrink(),
    this.hasTrack = true,
    this.reducedMotion = false,
    this.isTransitioning = false,
  });

  final TrackPalette palette;
  final Widget child;
  final bool enabled;
  final Widget fallback;
  final bool isPlaying, hasTrack, reducedMotion, isTransitioning;

  /// Calm, heavily damped audio envelope constants for fullscreen Now Playing
  /// so rhythm subtly lifts speed (~1.00x .. 1.20x) with zero beat trembling.
  static const double playerAttackRate = 2.4;
  static const double playerReleaseRate = 1.3;
  static const double playerSpeedBoost = 0.20;
  static const double playerBreathScale = 0.45;

  @override
  State<SoundCanvas> createState() => _CanvasState();
}

class _CanvasState extends State<SoundCanvas> with WidgetsBindingObserver {
  static const channel = MethodChannel('ytmusic_client/audio_meter');
  static final _programs = <SoundScene, ui.FragmentProgram>{};
  late final _clock = VisualFrameClock(
    _player ? _advancePlayer : _advanceShore,
  );
  final frame = ValueNotifier<int>(0);
  ui.FragmentShader? shader;
  bool _loading = false;
  bool _pause = true, _enabled = true, _polling = false;
  bool _meter = false;
  AppLifecycleState? _life;
  double _progress = 0, _nextSample = 0, _pulse = 0, _peak = 0, _age = 10;
  Offset focus = const Offset(.5, .5), origin = Offset.zero;
  Offset _destination = const Offset(.5, .5);
  bool get _player => widget.scene == SoundScene.resonance;
  bool _inside = false;
  int _session = 0;
  double _presence = 0;
  double _initialLift = 0, _initialTravel = 0;
  Offset _initialOrigin = Offset.zero;
  Offset _trail = const Offset(.5, .5);
  late List<Color> start, end, inks;

  List<Color> readPalette() {
    final p = widget.palette;
    if (!_player) {
      final accent = Color(p.lightAccentArgb);
      return [
        Color.lerp(Color(p.darkSurfaceArgb), Color(p.dominantArgb), .62)!,
        Color.lerp(Color(p.vibrantArgb), accent, .30)!,
        Color.lerp(Colors.white, accent, .28)!,
      ];
    }
    return [
      Color(p.dominantArgb),
      Color(p.vibrantArgb),
      Color(p.lightAccentArgb),
    ];
  }

  String get debugShaderAsset => 'shaders/${widget.scene.name}.frag';
  double get debugPulse => _pulse;
  double get debugSpeedMultiplier =>
      _player ? 1.0 + SoundCanvas.playerSpeedBoost * _pulse : 1.0;
  double get debugRippleAge => _age;
  double get debugLift => _lift;
  Offset get debugLiftOrigin => _liftOrigin;
  Offset get debugFocus => focus;
  Offset get debugOrigin => origin;
  bool get debugIsAppVisible =>
      lifecycleAllowsAnimation(_life, pauseWhenUnfocused: _pause);
  bool get debugCanTick =>
      widget.enabled &&
      (!_player || widget.isPlaying) &&
      debugIsAppVisible &&
      _enabled &&
      !widget.reducedMotion &&
      !widget.isTransitioning;
  Duration get debugColorLerpDuration => const Duration(seconds: 2);
  Color get debugCurrentHorizonColor => inks[0];
  Color get debugFromHorizonColor => start[0];
  Color get debugCurrentVibrantColor => inks[1];
  Color get debugFromVibrantColor => start[1];
  Color get debugTargetVibrantColor => end[1];
  void debugStepColorLerpForTest(double seconds) => _blend(seconds);

  void debugStepRhythmForTest(double peak, double dtSeconds) {
    final dt = dtSeconds.clamp(0.0, 0.08);
    if (_player) {
      _peak = peak.clamp(0.0, 1.0);
      _stepPlayerEnvelope(dt);
    } else {
      // Home Shore ignores audio completely — only palette colors change.
      _peak = 0;
      _pulse = 0;
      widget.scene.seconds += dt;
    }
  }

  @override
  void initState() {
    super.initState();
    _life = WidgetsBinding.instance.lifecycleState;
    WidgetsBinding.instance.addObserver(this);
    if (!_player) focus = widget.scene.pointer;
    end = readPalette();
    start = widget.scene.memory ?? end;
    inks = List.of(start);
    if (widget.enabled && WidgetsBinding.instance is WidgetsFlutterBinding) {
      unawaited(prepareShader());
    }
  }

  Future<void> prepareShader() async {
    if (shader != null || _loading) return;
    _loading = true;
    final scene = widget.scene;
    try {
      final program = _programs[scene] ??= await ui.FragmentProgram.fromAsset(
        'shaders/${scene.name}.frag',
      );
      if (!mounted) return;
      setState(() => shader = program.fragmentShader());
      _sync();
    } on Exception {
      _programs.remove(scene);
    } finally {
      _loading = false;
    }
  }

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    final prefs = VisualEffectsPreferences.maybeOf(context);
    _pause = prefs?.pauseAnimationsWhenUnfocused ?? true;
    _enabled =
        TickerMode.valuesOf(context).enabled &&
        !MediaQuery.disableAnimationsOf(context) &&
        !(prefs?.performanceMode ?? false);
    _sync();
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    _life = state;
    _sync();
  }

  @override
  void didUpdateWidget(SoundCanvas old) {
    super.didUpdateWidget(old);
    if (!old.enabled &&
        widget.enabled &&
        WidgetsBinding.instance is WidgetsFlutterBinding) {
      unawaited(prepareShader());
    }
    final next = readPalette();
    if (!listEquals(next, end)) {
      start = List.of(inks);
      end = next;
      _progress = 0;
      if (widget.reducedMotion || (_player && !widget.isPlaying)) {
        _blend(2);
        frame.value++;
      }
    }
    _sync();
  }

  Future<void> _control(String method) async {
    try {
      await channel.invokeMethod<void>(method);
    } on PlatformException {
      // The visualizer can run without process loopback.
    } on MissingPluginException {
      // No capture backend on this platform.
    }
  }

  Future<void> _sample(int session) async {
    double level = -1;
    final ajeno = SoundCanvas.nivelAjeno?.call();
    if (ajeno != null) {
      if (mounted && session == _session && _meter) _peak = ajeno;
      return;
    }
    try {
      level =
          (await channel.invokeMethod<num>('getAudioPeak'))?.toDouble() ?? -1;
    } on PlatformException {
      level = -1;
    } on MissingPluginException {
      level = -1;
    }
    if (!mounted || session != _session || !_meter) return;
    _peak = level.clamp(0.0, 1.0);
    if (level < 0) _nextSample = 3;
  }

  void _sync() {
    final active = debugCanTick && shader != null;
    // Schedule only useful frames, including on 144/240 Hz displays.
    _clock.setInterval(
      !active
          ? null
          : VisualFrameClock.intervalFor(
              hasTrack: _player || widget.hasTrack || widget.isPlaying,
            ),
    );
    final listen = active && _player;
    if (_meter != listen) {
      _session++;
      _meter = listen;
      if (!listen) unawaited(_control('stopAudioMeter'));
      _peak = 0;
      _nextSample = 0;
      if (listen) {
        unawaited(_control('startAudioMeter'));
      }
    }
  }

  void _blend(double elapsed) {
    if (_progress >= 1) return;
    _progress = (_progress + elapsed / 2).clamp(0, 1);
    final curve = _player ? Curves.easeInOut : Curves.easeInOutCubic;
    final v = curve.transform(_progress);
    for (var i = 0; i < 3; i++) {
      inks[i] = Color.lerp(start[i], end[i], v)!;
    }
  }

  void _poll(double dt) {
    _nextSample -= dt;
    if (!_meter || _polling || _nextSample > 0) return;
    _nextSample = 0;
    _polling = true;
    unawaited(_sample(_session).whenComplete(() => _polling = false));
  }

  void _stepPlayerEnvelope(double dt) {
    if (dt <= 0 || !widget.isPlaying) return;
    final targetPeak = _peak;
    final rate = targetPeak > _pulse
        ? SoundCanvas.playerAttackRate
        : SoundCanvas.playerReleaseRate;
    _pulse += (targetPeak - _pulse) * (1.0 - math.exp(-dt * rate));
    widget.scene.seconds += dt * (1.0 + SoundCanvas.playerSpeedBoost * _pulse);
  }

  void _advanceShore(Duration elapsed) {
    final seconds = elapsed.inMicroseconds / Duration.microsecondsPerSecond;
    final dt = math.min(.08, seconds);
    // Home Shore never reacts to audio peaks — only palette color transitions.
    _pulse = 0;
    _presence += ((_inside ? 1.0 : 0.0) - _presence) * (6 * dt);
    _age += dt;
    widget.scene.seconds += dt;
    _blend(seconds);
    frame.value++;
  }

  // A second press redirects the highlight without moving the arches.
  // Pausing freezes both the highlight and the arches at the same frame.
  static const _riseSeconds = 0.62;
  static const _settleSeconds = 2.6;

  double get _rise =>
      Curves.easeInOut.transform((_age / _riseSeconds).clamp(0.0, 1.0));

  double get _lift {
    if (_age >= _settleSeconds) return 0;
    if (_age < _riseSeconds) return _initialLift + (1 - _initialLift) * _rise;
    return 1 -
        Curves.easeInOut.transform(
          (_age - _riseSeconds) / (_settleSeconds - _riseSeconds),
        );
  }

  double get _travel => _age + _initialTravel * (1 - _rise);
  Offset get _liftOrigin => Offset.lerp(_initialOrigin, origin, _rise)!;

  void _advancePlayer(Duration elapsed) {
    final seconds = elapsed.inMicroseconds / Duration.microsecondsPerSecond;
    final dt = math.min(.072, seconds);
    _poll(dt);
    focus = Offset.lerp(focus, _destination, 1 - math.exp(-dt * 9))!;
    _blend(seconds);
    _age += dt;
    _presence +=
        ((_inside ? 1.0 : 0.0) - _presence) *
        (1 - math.exp(-dt * (_inside ? 7 : 4)));
    _trail = Offset.lerp(_trail, focus, 1 - math.exp(-dt * 5))!;
    _stepPlayerEnvelope(dt);
    frame.value++;
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    widget.scene.memory = List.of(inks);
    _session++;
    if (_meter) unawaited(_control('stopAudioMeter'));
    _clock.setInterval(null);
    frame.dispose();
    shader?.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => LayoutBuilder(
    builder: (context, box) {
      Offset point(Offset o) => box.biggest.isEmpty
          ? const Offset(.5, .5)
          : Offset(
              (o.dx / box.maxWidth).clamp(0, 1),
              (o.dy / box.maxHeight).clamp(0, 1),
            );
      void moveShore(Offset local) {
        if (!debugCanTick) return;
        focus = widget.scene.pointer = point(local);
        _inside = true;
      }

      void movePlayer(Offset local) {
        if (!debugCanTick) return;
        _destination = point(local);
        if (!_inside && _presence < .01) {
          focus = _trail = _destination;
        }
        _inside = true;
      }

      return MouseRegion(
        opaque: false,
        onExit: (_) => _inside = false,
        onHover: (e) {
          if (_player) {
            movePlayer(e.localPosition);
          } else {
            moveShore(e.localPosition);
          }
        },
        child: Listener(
          behavior: HitTestBehavior.translucent,
          onPointerMove: (e) {
            if (_player) {
              movePlayer(e.localPosition);
            } else {
              moveShore(e.localPosition);
            }
          },
          onPointerDown: (e) {
            if (!debugCanTick) return;
            if (_player) {
              if (e.buttons != 1 && e.buttons != 0) return;
              final lift = _lift;
              _initialOrigin = lift > 0 ? _liftOrigin : point(e.localPosition);
              _initialTravel = lift > 0 ? _travel : 0;
              _initialLift = lift;
            } else {
              moveShore(e.localPosition);
            }
            origin = point(e.localPosition);
            _age = 0;
          },
          child: Stack(
            fit: StackFit.expand,
            children: [
              if (!widget.enabled)
                RepaintBoundary(child: widget.fallback)
              else
                RepaintBoundary(
                  child: shader == null || widget.reducedMotion
                      ? DecoratedBox(
                          decoration: BoxDecoration(
                            gradient: LinearGradient(
                              begin: Alignment.bottomLeft,
                              end: Alignment.topCenter,
                              colors: [
                                Color(widget.palette.darkSurfaceArgb),
                                Colors.black,
                              ],
                            ),
                          ),
                        )
                      : CustomPaint(painter: _ScenePainter(this)),
                ),
              if (!_player && widget.enabled)
                IgnorePointer(
                  child: DecoratedBox(
                    decoration: BoxDecoration(
                      gradient: LinearGradient(
                        begin: Alignment.topCenter,
                        end: Alignment.bottomCenter,
                        stops: const [0, .34, .72, 1],
                        colors: [
                          for (final opacity in const [.72, .44, .36, .56])
                            Colors.black.withValues(alpha: opacity),
                        ],
                      ),
                    ),
                  ),
                ),
              Positioned.fill(child: widget.child),
            ],
          ),
        ),
      );
    },
  );
}

class _ScenePainter extends CustomPainter {
  _ScenePainter(this.s) : super(repaint: s.frame);
  final _CanvasState s;

  @override
  void paint(Canvas canvas, Size size) {
    if (size.isEmpty) return;
    final shader = s.shader!;
    var n = 0;
    void put(double value) => shader.setFloat(n++, value);
    put(size.width);
    put(size.height);
    put(s.widget.scene.seconds);
    put(
      s._player
          ? (s._pulse * SoundCanvas.playerBreathScale).clamp(0.0, 1.0)
          : 0.0,
    );
    for (final ink in s.inks) {
      put(ink.r);
      put(ink.g);
      put(ink.b);
    }
    put(s.focus.dx);
    put(s.focus.dy);
    if (s._player) {
      final anchor = s._liftOrigin;
      put(anchor.dx);
      put(anchor.dy);
      put(s._lift);
      put(s._travel);
      final drag = (s.focus - s._trail) * .38;
      put(drag.dx.clamp(-.044, .044));
      put(drag.dy.clamp(-.044, .044));
    } else {
      put(s.origin.dx);
      put(s.origin.dy);
      put(s._age);
    }
    put(s._presence);
    canvas.drawRect(Offset.zero & size, Paint()..shader = shader);
  }

  @override
  bool shouldRepaint(_ScenePainter old) => !identical(old.s, s);
}
