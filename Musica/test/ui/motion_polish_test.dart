import 'dart:ui' as ui;

import 'package:flutter/rendering.dart' show RenderRepaintBoundary;
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:ytmusic_client/state/models/models.dart' show TrackPalette;
import 'package:ytmusic_client/ui/widgets/dawn_intro.dart';
import 'package:ytmusic_client/ui/widgets/motion/notice_stack.dart';
import 'package:ytmusic_client/ui/widgets/motion/sliding_tabs.dart';
import 'package:ytmusic_client/ui/widgets/motion/remove_gesture.dart';
import 'package:ytmusic_client/ui/widgets/resonance_backdrop.dart';
import 'package:ytmusic_client/ui/widgets/queue_motion.dart';
import 'package:ytmusic_client/ui/widgets/shore_backdrop.dart';

Future<List<int>> _pixels(ui.FragmentShader shader, List<double> values) async {
  for (final (index, value) in values.indexed) {
    shader.setFloat(index, value);
  }
  final recorder = ui.PictureRecorder();
  ui.Canvas(recorder).drawRect(
    const ui.Rect.fromLTWH(0, 0, 192, 108),
    ui.Paint()..shader = shader,
  );
  final picture = recorder.endRecording();
  try {
    final image = await picture.toImage(192, 108);
    try {
      final data = (await image.toByteData())!;
      return data.buffer.asUint8List().toList();
    } finally {
      image.dispose();
    }
  } finally {
    picture.dispose();
  }
}

void main() {
  testWidgets(
    'Player schedules only the frames it paints and stops when hidden',
    (tester) async {
      await tester.runAsync(
        () => ui.FragmentProgram.fromAsset('shaders/resonance.frag'),
      );
      Future<void> show(
        bool active, {
        bool playing = true,
        bool enabled = true,
      }) => tester.pumpWidget(
        MediaQuery(
          data: const MediaQueryData(),
          child: Directionality(
            textDirection: TextDirection.ltr,
            child: TickerMode(
              enabled: active,
              child: ResonanceBackdrop(
                isPlaying: playing,
                enabled: enabled,
                child: const SizedBox.expand(),
              ),
            ),
          ),
        ),
      );
      await show(true);
      final dynamic state = tester.state(find.byType(ResonanceBackdrop));
      await state.prepareShader();
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 1000));
      expect(state.frame.value, 29);
      await show(false);
      await tester.pump(const Duration(seconds: 1));
      expect(state.frame.value, 29);
      await show(true);
      await tester.pump(const Duration(milliseconds: 34));
      expect(state.frame.value, 30);
      final shader = state.shader;
      await tester.tapAt(const Offset(320, 240));
      await tester.pump(const Duration(milliseconds: 102));
      final phase = ResonanceBackdrop.persistedSimTime;
      final age = state.debugRippleAge;
      final frame = state.frame.value;
      await show(true, playing: false);
      await tester.tapAt(const Offset(400, 180));
      await tester.pump(const Duration(seconds: 5));
      expect(state.debugCanTick, isFalse);
      expect(ResonanceBackdrop.persistedSimTime, phase);
      expect(state.debugRippleAge, age);
      expect(state.frame.value, frame);
      await show(true, enabled: false);
      await tester.pump(const Duration(seconds: 2));
      expect(state.frame.value, frame);
      await show(true);
      await tester.pump(const Duration(milliseconds: 34));
      expect(state.shader, same(shader));
      expect(state.frame.value, frame + 1);
      expect(ResonanceBackdrop.persistedSimTime - phase, closeTo(.034, .007));
      await tester.pumpWidget(const SizedBox.shrink());
      ResonanceBackdrop.resetPersistedStateForTest();
    },
  );

  testWidgets(
    'Queue swipe reveals Remove and collapses before committing exactly once',
    (tester) async {
      int calls = 0;
      await tester.pumpWidget(
        MaterialApp(
          home: Scaffold(
            body: SizedBox(
              width: 320,
              child: RemoveGesture(
                onDelete: () {
                  calls++;
                },
                child: const SizedBox(
                  width: 320,
                  height: 60,
                  child: Text('Upcoming song'),
                ),
              ),
            ),
          ),
        ),
      );
      final row = find.byType(RemoveGesture);
      await tester.drag(row, const Offset(-106, 0));
      await tester.pumpAndSettle();
      expect(calls, 0);
      await tester.tap(find.text('Remove'));
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 100));
      expect(tester.getSize(row).height, inExclusiveRange(0, 60));
      expect(calls, 0);
      await tester.pumpAndSettle();
      expect(calls, 1);
    },
  );

  testWidgets(
    'Now Playing concentric ring shader stays jitter-free with calm bounded speed and responds to hover, click, and full album palette',
    (tester) async {
      ResonanceBackdrop.resetPersistedStateForTest();
      addTearDown(ResonanceBackdrop.resetPersistedStateForTest);

      const amberPalette = TrackPalette(
        dominantArgb: 0xff6e4408,
        vibrantArgb: 0xffe89c18,
        lightAccentArgb: 0xffffe094,
        mutedArgb: 0xff7a5a26,
        darkSurfaceArgb: 0xff1c1204,
        onDarkSurfaceArgb: 0xffffffff,
        onDarkContrastRatio: 11,
      );
      const size = Size(320, 180);
      tester.view.physicalSize = size;
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);

      await tester.runAsync(
        () => ui.FragmentProgram.fromAsset('shaders/resonance.frag'),
      );

      await tester.pumpWidget(
        const MaterialApp(
          home: ResonanceBackdrop(
            palette: amberPalette,
            isPlaying: true,
            child: SizedBox.expand(),
          ),
        ),
      );

      final dynamic playerState = tester.state(find.byType(ResonanceBackdrop));
      await playerState.prepareShader();
      await tester.pump();

      // Now Playing strictly uses its own concentric resonance shader (NOT Shore).
      expect(playerState.debugShaderAsset, 'shaders/resonance.frag');
      expect(
        playerState.debugCurrentVibrantColor,
        equals(Color(amberPalette.vibrantArgb)),
      );

      // A press redirects the light independently of the hover lens.
      final mouse = await tester.createGesture(
        kind: ui.PointerDeviceKind.mouse,
      );
      await mouse.addPointer(location: Offset.zero);
      addTearDown(mouse.removePointer);
      await mouse.moveTo(const Offset(160, 108));
      await tester.pump(const Duration(milliseconds: 240));
      expect((playerState.debugFocus as Offset).dx, closeTo(0.5, 0.08));
      expect((playerState.debugFocus as Offset).dy, closeTo(0.6, 0.08));

      final hoverFocus = playerState.debugFocus as Offset;
      await tester.tapAt(const Offset(128, 126));
      await tester.pump();
      expect(playerState.debugRippleAge as double, closeTo(0.0, 0.01));
      expect((playerState.debugOrigin as Offset).dx, closeTo(0.4, 0.01));
      expect((playerState.debugOrigin as Offset).dy, closeTo(0.7, 0.01));
      await tester.pump(const Duration(milliseconds: 340));
      final firstLift = playerState.debugLift as double;
      final firstAnchor = playerState.debugLiftOrigin as Offset;
      expect(firstLift, inExclusiveRange(0.3, 0.8));
      await tester.tapAt(const Offset(256, 72));
      expect(playerState.debugLift, firstLift);
      expect(playerState.debugLiftOrigin, firstAnchor);
      await tester.pump(const Duration(milliseconds: 646));
      expect(playerState.debugLift as double, closeTo(1, .01));
      expect((playerState.debugLiftOrigin as Offset).dx, closeTo(.8, .01));
      expect(playerState.debugFocus, hoverFocus);
      await tester.pump(const Duration(seconds: 2));
      expect(playerState.debugLift, 0);

      // Sustained max audio peaks lift speed gently inside 1.00x .. 1.20x with zero spikes.
      expect(playerState.debugSpeedMultiplier as double, closeTo(1.0, 0.001));
      for (var i = 0; i < 60; i++) {
        playerState.debugStepRhythmForTest(1.0, 1 / 30);
        final speed = playerState.debugSpeedMultiplier as double;
        expect(speed, greaterThanOrEqualTo(1.0));
        expect(speed, lessThanOrEqualTo(1.205));
      }
      final loudSpeed = playerState.debugSpeedMultiplier as double;
      expect(loudSpeed, greaterThan(1.13));
      expect(loudSpeed, lessThanOrEqualTo(1.205));

      // Quiet tail eases smoothly back toward 1.00x.
      for (var i = 0; i < 120; i++) {
        playerState.debugStepRhythmForTest(0.0, 1 / 30);
      }
      expect(playerState.debugSpeedMultiplier as double, closeTo(1.0, 0.01));
      await tester.pumpWidget(const SizedBox.shrink());
    },
  );

  testWidgets(
    'Home Shore waves never react to audio peaks or start the audio meter and only update palette color',
    (tester) async {
      ShoreBackdrop.resetPersistedStateForTest();
      addTearDown(ShoreBackdrop.resetPersistedStateForTest);

      const meterChannel = MethodChannel('ytmusic_client/audio_meter');
      final meterCalls = <String>[];
      tester.binding.defaultBinaryMessenger.setMockMethodCallHandler(
        meterChannel,
        (call) async {
          meterCalls.add(call.method);
          return 1.0;
        },
      );
      addTearDown(
        () => tester.binding.defaultBinaryMessenger.setMockMethodCallHandler(
          meterChannel,
          null,
        ),
      );

      const bluePalette = TrackPalette(
        dominantArgb: 0xff16325b,
        vibrantArgb: 0xff2563eb,
        lightAccentArgb: 0xff93c5fd,
        mutedArgb: 0xff3b4f70,
        darkSurfaceArgb: 0xff091326,
        onDarkSurfaceArgb: 0xffffffff,
        onDarkContrastRatio: 11,
      );
      const emeraldPalette = TrackPalette(
        dominantArgb: 0xff0c4a3c,
        vibrantArgb: 0xff10b981,
        lightAccentArgb: 0xff6ee7b7,
        mutedArgb: 0xff2d6b5e,
        darkSurfaceArgb: 0xff05231c,
        onDarkSurfaceArgb: 0xffffffff,
        onDarkContrastRatio: 11,
      );

      await tester.runAsync(
        () => ui.FragmentProgram.fromAsset('shaders/shore.frag'),
      );
      await tester.pumpWidget(
        const MaterialApp(
          home: ShoreBackdrop(
            palette: bluePalette,
            isPlaying: true,
            child: SizedBox.expand(),
          ),
        ),
      );
      final dynamic shoreState = tester.state(find.byType(ShoreBackdrop));
      await shoreState.prepareShader();
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 340));

      // Home Shore must NEVER invoke startAudioMeter or getAudioPeak.
      expect(meterCalls, isEmpty);
      expect(shoreState.debugPulse as double, 0.0);
      expect(shoreState.debugSpeedMultiplier as double, 1.0);

      // Even if max peaks are injected, Home Shore remains completely unaffected.
      final beforeSim = ShoreBackdrop.persistedSimTime;
      for (var i = 0; i < 30; i++) {
        shoreState.debugStepRhythmForTest(1.0, 1 / 30);
      }
      expect(shoreState.debugPulse as double, 0.0);
      expect(shoreState.debugSpeedMultiplier as double, 1.0);
      expect(ShoreBackdrop.persistedSimTime - beforeSim, closeTo(1.0, 0.001));

      // Palette color transitions still animate cleanly on track change.
      final startColor = shoreState.debugCurrentVibrantColor as Color;
      await tester.pumpWidget(
        const MaterialApp(
          home: ShoreBackdrop(
            palette: emeraldPalette,
            isPlaying: true,
            child: SizedBox.expand(),
          ),
        ),
      );
      shoreState.debugStepColorLerpForTest(2.0);
      expect(
        shoreState.debugCurrentVibrantColor as Color,
        isNot(equals(startColor)),
      );
      expect(meterCalls, isEmpty);
      await tester.pumpWidget(const SizedBox.shrink());
    },
  );

  testWidgets(
    'Opening tiles clear the center first and then the whole screen',
    (tester) async {
      await tester.runAsync(() async {
        final program = await ui.FragmentProgram.fromAsset('shaders/dawn.frag');
        final shader = program.fragmentShader();
        try {
          Future<List<int>> at(double v, {double time = .7, double age = 10}) =>
              _pixels(shader, [192, 108, time, v, .5, .5, 58, 29, age]);
          final start = await at(0);
          final opening = await at(0, time: 0);
          final turning = await at(0, age: .28);
          final settled = await at(0, age: 1);
          expect(opening, isNot(equals(start)));
          expect(turning, isNot(equals(start)));
          expect(settled, equals(start));
          for (var channel = 3; channel < turning.length; channel += 4) {
            expect(turning[channel], 255);
          }
          final halfway = await at(.45);
          final end = await at(1);
          int alpha(List<int> frame, int x, int y) =>
              frame[(192 * y + x) * 4 + 3];
          expect(alpha(start, 96, 54), 255);
          expect(alpha(halfway, 96, 54), 0);
          expect(alpha(halfway, 4, 4), 255);
          expect(end.every((channel) => channel == 0), isTrue);
        } finally {
          shader.dispose();
        }
      });
    },
  );

  testWidgets('A tile press does not reset the startup deadline', (
    tester,
  ) async {
    var done = 0;
    await tester.pumpWidget(
      MaterialApp(
        home: DawnIntro(
          isReady: true,
          reducedMotion: false,
          minShowcaseDuration: const Duration(milliseconds: 420),
          revealDuration: const Duration(milliseconds: 1150),
          onFinished: () {
            done++;
          },
        ),
      ),
    );
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 380));
    await tester.tapAt(const Offset(150, 180));
    await tester.pump(const Duration(milliseconds: 41));
    await tester.pump();
    expect(done, 0);
    await tester.pump(const Duration(milliseconds: 1151));
    expect(done, 1);
  });

  testWidgets(
    'Home matches the red reference after 750 ms and resumes its phase',
    (tester) async {
      const size = Size(672, 378);
      tester.view.physicalSize = size;
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);
      ShoreBackdrop.resetPersistedStateForTest();
      addTearDown(ShoreBackdrop.resetPersistedStateForTest);
      const red = TrackPalette(
        dominantArgb: 0xff613143,
        vibrantArgb: 0xffe54643,
        lightAccentArgb: 0xffffb58f,
        mutedArgb: 0xff885566,
        darkSurfaceArgb: 0xff23131a,
        onDarkSurfaceArgb: 0xffffffff,
        onDarkContrastRatio: 11,
      );
      final key = GlobalKey();
      Future<void> showHome(bool active) => tester.pumpWidget(
        MediaQuery(
          data: const MediaQueryData(size: size),
          child: Directionality(
            textDirection: TextDirection.ltr,
            child: TickerMode(
              enabled: active,
              child: RepaintBoundary(
                key: key,
                child: const ShoreBackdrop(
                  palette: red,
                  isPlaying: true,
                  child: SizedBox.expand(),
                ),
              ),
            ),
          ),
        ),
      );
      await tester.runAsync(
        () => ui.FragmentProgram.fromAsset('shaders/shore.frag'),
      );
      await showHome(true);
      final dynamic state = tester.state(find.byType(ShoreBackdrop));
      await state.prepareShader();
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 750));
      expect(ShoreBackdrop.persistedSimTime, closeTo(.748, 1e-8));
      await expectLater(
        find.byKey(key),
        matchesGoldenFile('goldens/shore_home.png'),
      );
      await showHome(false);
      await tester.pump(const Duration(seconds: 1));
      expect(ShoreBackdrop.persistedSimTime, closeTo(.748, 1e-8));
      await showHome(true);
      await tester.pump(const Duration(milliseconds: 34));
      expect(ShoreBackdrop.persistedSimTime, closeTo(.782, 1e-8));
      await tester.pumpWidget(const SizedBox.shrink());
    },
  );

  testWidgets(
    'Home keeps the greeting dark and the waves visible at both palette extremes',
    (tester) async {
      const size = Size(192, 108);
      tester.view.physicalSize = size;
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);
      addTearDown(ShoreBackdrop.resetPersistedStateForTest);
      await tester.runAsync(
        () => ui.FragmentProgram.fromAsset('shaders/shore.frag'),
      );
      for (final color in [0xff000000, 0xffffffff]) {
        ShoreBackdrop.resetPersistedStateForTest();
        final key = GlobalKey();
        await tester.pumpWidget(
          MediaQuery(
            data: const MediaQueryData(size: size),
            child: Directionality(
              textDirection: TextDirection.ltr,
              child: RepaintBoundary(
                key: key,
                child: ShoreBackdrop(
                  isPlaying: true,
                  palette: TrackPalette(
                    dominantArgb: color,
                    vibrantArgb: color,
                    lightAccentArgb: color,
                    mutedArgb: color,
                    darkSurfaceArgb: color,
                    onDarkSurfaceArgb: 0xffffffff,
                    onDarkContrastRatio: 11,
                  ),
                  child: const SizedBox.expand(),
                ),
              ),
            ),
          ),
        );
        final dynamic state = tester.state(find.byType(ShoreBackdrop));
        await state.prepareShader();
        await tester.pump();
        for (var i = 0; i <= 180; i++) {
          if (i > 0) await tester.pump(const Duration(milliseconds: 34));
          if (i != 0 && i != 74 && i != 180) continue;
          final view = tester.renderObject<RenderRepaintBoundary>(
            find.byKey(key),
          );
          await tester.runAsync(() async {
            final image = await view.toImage();
            try {
              final pixels = (await image.toByteData())!.buffer.asUint8List();
              var peak = 0;
              var titlePeak = 0;
              var lit = 0;
              for (var i = 0; i < pixels.length; i += 4) {
                final light = pixels[i + 2];
                final pixel = i ~/ 4;
                if (light > peak) peak = light;
                if (pixel ~/ 192 < 16 &&
                    pixel % 192 < 96 &&
                    light > titlePeak) {
                  titlePeak = light;
                }
                if (pixel ~/ 192 >= 54 && light > 8) lit++;
              }
              // The light tint on a fully black sleeve comes only from
              // reflected light, after the same scrim as the real feed.
              expect(
                peak,
                color == 0xff000000
                    ? inInclusiveRange(12, 23)
                    : inInclusiveRange(70, 93),
              );
              expect(titlePeak, lessThan(8));
              expect(lit, greaterThan(125));
            } finally {
              image.dispose();
            }
          });
        }
        await tester.pumpWidget(const SizedBox.shrink());
      }
    },
  );

  testWidgets(
    'Player lights the existing arches without bending them on press',
    (tester) async {
      await tester.runAsync(() async {
        final program = await ui.FragmentProgram.fromAsset(
          'shaders/resonance.frag',
        );
        final shader = program.fragmentShader();
        try {
          Future<List<int>> render({
            double time = 2.15,
            double lift = 0,
            double x = .62,
            double travel = .62,
            double y = .5,
            double breath = 0,
          }) => _pixels(shader, [
            192,
            108,
            time,
            breath,
            232 / 255,
            233 / 255,
            236 / 255,
            241 / 255,
            155 / 255,
            63 / 255,
            245 / 255,
            186 / 255,
            122 / 255,
            x,
            y,
            x,
            y,
            lift,
            travel,
            0,
            0,
            0,
          ]);

          // Average a small patch so that individual grain samples do not
          // determine where the luminous front starts.
          double mean(List<int> pixels, int x, int y, [int channel = 0]) {
            var sum = 0;
            for (var row = y - 1; row <= y + 1; row++) {
              for (var col = x - 3; col <= x + 3; col++) {
                sum += pixels[(row * 192 + col) * 4 + channel];
              }
            }
            return sum / 21;
          }

          int front(List<int> pixels, int x) {
            for (var y = 1; y < 107; y++) {
              if (mean(pixels, x, y) > 55) return y;
            }
            return 108;
          }

          final normal = await render();
          expect(front(normal, 105), inInclusiveRange(45, 53));
          expect(mean(normal, 105, 53, 2), greaterThan(95));
          expect(
            mean(normal, 105, 70) - mean(normal, 105, 70, 2),
            greaterThan(50),
          );
          final loud = await render(breath: .45);
          for (final x in [40, 68, 96, 120, 152]) {
            expect(front(loud, x), closeTo(front(normal, x), 1));
          }
          final later = await render(time: 4.89);
          expect(mean(later, 96, 28), greaterThan(65));
          expect(mean(later, 96, 56), lessThan(15));
          expect(mean(later, 96, 96), greaterThan(100));
          final right = await render(lift: 1);
          final left = await render(lift: 1, x: .38);
          for (final x in [40, 68, 96, 119, 152]) {
            expect(front(right, x), closeTo(front(normal, x), 2));
            expect(front(left, x), closeTo(front(normal, x), 2));
          }
          expect(mean(right, 119, 70), greaterThan(mean(left, 119, 70) + 12));
          expect(mean(left, 73, 70), greaterThan(mean(right, 73, 70) + 12));

          // At the handoff between arches a press must never fill the gap,
          // replace a front or darken the opposite side of the frame.
          for (final time in [.89, 2.15, 3.99, 4.01, 4.89, 7.99]) {
            final idle = await render(time: time);
            for (final (x, y, age, strength) in [
              (.03, .12, .32, .5),
              (.5, .5, .62, 1.0),
              (.94, .9, 1.4, .65),
            ]) {
              final pressed = await render(
                time: time,
                x: x,
                y: y,
                travel: age,
                lift: strength,
              );
              var violations = 0;
              for (var i = 0; i < idle.length; i++) {
                if (pressed[i] < idle[i] - 1 ||
                    pressed[i] > idle[i] * 1.34 + 2) {
                  violations++;
                }
              }
              expect(violations, 0, reason: 'time=$time, x=$x, age=$age');
            }
          }
        } finally {
          shader.dispose();
        }
      });
    },
  );

  for (final scene in ['shore', 'resonance']) {
    testWidgets(
      '$scene changes smoothly with time, audio breath, hover, and pointer ripple',
      (tester) async {
        await tester.runAsync(() async {
          final program = await ui.FragmentProgram.fromAsset(
            'shaders/$scene.frag',
          );
          final shader = program.fragmentShader();
          try {
            Future<List<int>> at(
              double time,
              double peak,
              double age, {
              double presence = 0,
            }) => _pixels(shader, [
              192,
              108,
              time,
              peak,
              .28,
              .12,
              .22,
              .95,
              .42,
              .38,
              1,
              .71,
              .6,
              .51,
              .6,
              .5,
              .65,
              if (scene == 'resonance') ...[
                age < 2.6 ? .25 : 0,
                age,
                0,
                0,
              ] else
                age,
              presence,
            ]);
            final start = await at(1.4, 0, 6);
            final next = await at(3.8, 0, 6);
            if (scene == 'shore') {
              int shifting(int top, int bottom) {
                var count = 0;
                for (var i = top * 192 * 4; i < bottom * 192 * 4; i += 4) {
                  if ((start[i] - next[i]).abs() > 2) count++;
                }
                return count;
              }

              // Only the fine dither changes above the horizon.
              expect(shifting(0, 28), lessThan(5));
              expect(shifting(48, 67), greaterThan(200));
              expect(shifting(76, 106), greaterThan(500));
            }

            final beat = await at(1.4, .85, 6);
            final tap = await at(1.4, 0, .20);
            final hovered = await at(1.4, 0, 6, presence: 1);
            int changed(List<int> frame) {
              var count = 0;
              for (var i = 0; i < frame.length; i += 4) {
                if ((frame[i] - start[i]).abs() > 1) count++;
                expect(frame[i + 3], 255);
              }
              return count;
            }

            expect(changed(next), greaterThan(1000));
            expect(changed(beat), greaterThan(400));
            expect(changed(tap), greaterThan(60));
            expect(changed(hovered), greaterThan(400));
          } finally {
            shader.dispose();
          }
        });
      },
    );
  }
  testWidgets('Reversing the queue during entry keeps the same layer offsets', (
    tester,
  ) async {
    Widget queue(bool open) => MaterialApp(
      home: Center(
        child: QueueCurtain(
          open: open,
          accent: Colors.teal,
          child: const Text('Queue'),
        ),
      ),
    );
    await tester.pumpWidget(queue(false));
    await tester.pumpWidget(queue(true));
    await tester.pump(const Duration(milliseconds: 196));
    final layer = find.byKey(const ValueKey('queue-layer-2'));
    Offset position() => tester.getTopLeft(layer);
    final before = position();
    await tester.pumpWidget(queue(false));
    expect(position(), before);
    await tester.pumpAndSettle();
    expect(layer, findsNothing);
  });
  testWidgets(
    'Queue notices enter right-to-left, exit left-to-right, and honor all timeouts',
    (tester) async {
      final notices = AppToastController();
      addTearDown(notices.dispose);
      await tester.pumpWidget(
        MaterialApp(
          home: AppToastHost(
            controller: notices,
            child: const SizedBox.expand(),
          ),
        ),
      );
      final text = find.text('Removed');
      for (final ms in [2000, 2500, 3000]) {
        notices.show(
          message: 'Removed',
          duration: Duration(milliseconds: ms),
        );
        await tester.pump();
        final first = tester.getCenter(text);
        await tester.pump(const Duration(milliseconds: 120));
        final entering = tester.getCenter(text);
        await tester.pump(const Duration(milliseconds: 280));
        final rest = tester.getCenter(text);
        expect(first.dy, closeTo(rest.dy, 0.01));
        expect(first.dx, greaterThan(entering.dx));
        expect(entering.dx, greaterThan(rest.dx));
        // Still open right before the countdown fuse finishes.
        await tester.pump(Duration(milliseconds: ms - 405));
        expect(text, findsOneWidget);
        // Starts sliding right (left-to-right) on exit before unmounting.
        await tester.pump(const Duration(milliseconds: 10));
        await tester.pump(const Duration(milliseconds: 80));
        expect(text, findsOneWidget);
        expect(tester.getCenter(text).dx, greaterThan(rest.dx));
        await tester.pump(const Duration(milliseconds: 240));
        expect(text, findsNothing);
      }
    },
  );
  testWidgets(
    'A notice stays available during hover and leaves after the pointer exits',
    (tester) async {
      final notices = AppToastController();
      addTearDown(notices.dispose);
      await tester.pumpWidget(
        MaterialApp(
          home: AppToastHost(
            controller: notices,
            child: const SizedBox.expand(),
          ),
        ),
      );
      notices.show(message: 'Saved', duration: const Duration(seconds: 2));
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 540));
      final mouse = await tester.createGesture(
        kind: ui.PointerDeviceKind.mouse,
      );
      await mouse.addPointer(location: Offset.zero);
      addTearDown(mouse.removePointer);
      await mouse.moveTo(tester.getCenter(find.text('Saved')));
      await tester.pump(const Duration(seconds: 3));
      expect(find.text('Saved'), findsOneWidget);
      await mouse.moveTo(Offset.zero);
      await tester.pump();
      await tester.pump(const Duration(seconds: 3));
      await tester.pumpAndSettle();
      expect(find.text('Saved'), findsNothing);
    },
  );
  testWidgets('Reduced motion snaps tabs directly to the selected slot', (
    tester,
  ) async {
    Widget tabs(int selected) => MaterialApp(
      home: MediaQuery(
        data: const MediaQueryData(disableAnimations: true),
        child: Center(
          child: SlidingTabs<int>(
            options: const [
              SlidingTabsOption(value: 0, label: 'Song'),
              SlidingTabsOption(value: 1, label: 'Video'),
            ],
            selected: selected,
            onSelected: (_) {},
          ),
        ),
      ),
    );
    await tester.pumpWidget(tabs(0));
    final thumb = find
        .descendant(
          of: find.byType(SlidingTabs<int>),
          matching: find.byType(Positioned),
        )
        .first;
    double x() => tester.getCenter(thumb).dx;
    final initial = x();
    await tester.pumpWidget(tabs(1));
    final switched = x();
    expect(switched, greaterThan(initial));
    await tester.pumpAndSettle();
    expect(x(), switched);
  });
}
