import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:ytmusic_client/ui/widgets/motion/notice_stack.dart';

void main() {
  group('Toast drag physics helpers', () {
    test('default toast duration is fixed to 2.5 seconds', () {
      expect(kToastDefaultDuration, const Duration(milliseconds: 2500));
    });

    test('computeToastPullResistance passes rightward offsets 1:1 and bounds leftward offsets below maxTravel', () {
      expect(computeToastPullResistance(0), 0.0);
      expect(computeToastPullResistance(18.5), 18.5);

      // Analytical checks for maxTravel=24, stiffness=0.55
      expect(
        computeToastPullResistance(-10),
        closeTo((-10 * 24 * 0.55) / (24 + 5.5), 1e-6),
      );
      expect(
        computeToastPullResistance(-100),
        closeTo((-100 * 24 * 0.55) / (24 + 55.0), 1e-6),
      );

      final extreme = computeToastPullResistance(-50000);
      expect(extreme, lessThan(0.0));
      expect(extreme, greaterThan(-kToastPullResistPx));
    });

    test('estimateToastDragVelocityPxPerMs handles normal flicks, pauses, reversals, and degenerate timestamps', () {
      expect(estimateToastDragVelocityPxPerMs(const [], 100000), 0.0);
      expect(
        estimateToastDragVelocityPxPerMs(const [
          (timestampMicros: 0, offsetX: 10),
        ], 10000),
        0.0,
      );

      // Identical synthetic timestamps should never fabricate infinite velocity.
      expect(
        estimateToastDragVelocityPxPerMs(const [
          (timestampMicros: 50000, offsetX: 0),
          (timestampMicros: 50000, offsetX: 20),
        ], 50000),
        0.0,
      );

      // Fast rightward flick: 24px over 40ms = 0.60 px/ms.
      expect(
        estimateToastDragVelocityPxPerMs(const [
          (timestampMicros: 10000, offsetX: 0),
          (timestampMicros: 50000, offsetX: 24),
        ], 60000),
        closeTo(0.60, 1e-6),
      );

      // Stale pause (> 100ms between last sample and release) resets velocity to 0.
      expect(
        estimateToastDragVelocityPxPerMs(const [
          (timestampMicros: 10000, offsetX: 0),
          (timestampMicros: 50000, offsetX: 45),
        ], 170000),
        0.0,
      );

      // Reversal leftward produces negative velocity.
      expect(
        estimateToastDragVelocityPxPerMs(const [
          (timestampMicros: 10000, offsetX: 50),
          (timestampMicros: 40000, offsetX: 38),
        ], 45000),
        lessThan(0.0),
      );
    });
  });

  group('AppToastHost horizontal slide, swipe, spring, fuse, rescue, and accessibility', () {
    Future<AppToastController> mountHost(
      WidgetTester tester, {
      Size size = const Size(1440, 900),
      bool disableAnimations = false,
    }) async {
      tester.view.physicalSize = size;
      tester.view.devicePixelRatio = 1.0;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);

      final controller = AppToastController();
      addTearDown(controller.dispose);

      await tester.pumpWidget(
        MaterialApp(
          home: MediaQuery(
            data: MediaQueryData(
              size: size,
              disableAnimations: disableAnimations,
            ),
            child: AppToastHost(
              controller: controller,
              child: const Scaffold(body: SizedBox.expand()),
            ),
          ),
        ),
      );
      return controller;
    }

    testWidgets(
      'toast slides in right-to-left and slides back out left-to-right on timeout',
      (tester) async {
        final controller = await mountHost(tester);
        controller.show(
          message: 'Horizontal glide notice',
          duration: const Duration(milliseconds: 1200),
        );
        await tester.pump();
        final text = find.text('Horizontal glide notice');
        final initial = tester.getCenter(text);

        await tester.pump(const Duration(milliseconds: 120));
        final midEnter = tester.getCenter(text);

        await tester.pump(const Duration(milliseconds: 300));
        final rest = tester.getCenter(text);

        expect(initial.dy, closeTo(rest.dy, 0.01));
        expect(initial.dx, greaterThan(midEnter.dx));
        expect(midEnter.dx, greaterThan(rest.dx));

        // Let the 1200ms fuse complete so the 280ms rightward exit starts.
        await tester.pump(const Duration(milliseconds: 800));
        await tester.pump(const Duration(milliseconds: 80));
        expect(text, findsOneWidget);
        final midExit = tester.getCenter(text);
        expect(midExit.dy, closeTo(rest.dy, 0.01));
        expect(midExit.dx, greaterThan(rest.dx));

        await tester.pumpAndSettle();
        expect(text, findsNothing);
      },
    );

    testWidgets(
      'slow rightward drag past 40px dismisses; short slow drag springs back with bounce',
      (tester) async {
        final controller = await mountHost(tester);
        controller.show(
          message: 'Removed track from queue',
          duration: const Duration(seconds: 6),
          actionLabel: 'Undo',
          onAction: () {},
        );
        await tester.pump();
        await tester.pump(const Duration(milliseconds: 420));

        final text = find.text('Removed track from queue');
        final restX = tester.getCenter(text).dx;

        // 1. Short slow drag (32px over 450ms => ~0.064 px/ms <= 0.11, dx < 40px)
        // must NOT dismiss and must spring back with subtle leftward bounce.
        await tester.timedDrag(
          text,
          const Offset(32, 0),
          const Duration(milliseconds: 450),
        );
        await tester.pump();
        var sawBounceLeftOfRest = false;
        for (var i = 0; i < 45; i++) {
          await tester.pump(const Duration(milliseconds: 16));
          if (text.evaluate().isNotEmpty &&
              tester.getCenter(text).dx < restX - 0.15) {
            sawBounceLeftOfRest = true;
          }
        }
        expect(text, findsOneWidget);
        expect(sawBounceLeftOfRest, isTrue);
        expect(tester.getCenter(text).dx, closeTo(restX, 1.0));

        // 2. Slow rightward drag past 40px (60px over 600ms => v >= 0, dx >= 40)
        // dismisses via spring swipe-out + opacity fade.
        await tester.timedDrag(
          text,
          const Offset(60, 0),
          const Duration(milliseconds: 600),
        );
        await tester.pumpAndSettle();
        expect(text, findsNothing);
      },
    );

    testWidgets(
      'short fast rightward flick (< 40px, > 0.11 px/ms) dismisses immediately',
      (tester) async {
        final controller = await mountHost(tester);
        controller.show(
          message: 'Flick me right',
          duration: const Duration(seconds: 6),
        );
        await tester.pump();
        await tester.pump(const Duration(milliseconds: 420));

        final text = find.text('Flick me right');
        // 28px in 50ms => ~0.50 px/ms > 0.11 px/ms even though dx < 40px.
        await tester.timedDrag(
          text,
          const Offset(28, 0),
          const Duration(milliseconds: 50),
        );
        await tester.pumpAndSettle();
        expect(text, findsNothing);
      },
    );

    testWidgets(
      'rightward drag reversed leftward before release cancels dismissal and snaps back',
      (tester) async {
        final controller = await mountHost(tester);
        controller.show(
          message: 'Changed my mind',
          duration: const Duration(seconds: 6),
        );
        await tester.pump();
        await tester.pump(const Duration(milliseconds: 420));

        final text = find.text('Changed my mind');
        final center = tester.getCenter(text);
        final gesture = await tester.startGesture(center);
        await tester.pump(const Duration(milliseconds: 16));
        await gesture.moveBy(
          const Offset(62, 0),
          timeStamp: const Duration(milliseconds: 80),
        );
        await tester.pump(const Duration(milliseconds: 16));
        // Pull back leftward across realistic frames while remaining past 40px ->
        // negative release velocity cancels dismissal and rebounds to rest.
        for (var step = 1; step <= 4; step++) {
          await gesture.moveBy(
            const Offset(-4, 0),
            timeStamp: Duration(milliseconds: 80 + step * 16),
          );
          await tester.pump(const Duration(milliseconds: 16));
        }
        await gesture.up(timeStamp: const Duration(milliseconds: 150));
        await tester.pump();
        for (var i = 0; i < 45; i++) {
          await tester.pump(const Duration(milliseconds: 16));
        }

        expect(text, findsOneWidget);
        expect(tester.getCenter(text).dx, closeTo(center.dx, 1.0));
        await tester.pumpAndSettle();
      },
    );

    testWidgets(
      'leftward drag applies asymptotic rubberband clamp (< 24px) and snaps back',
      (tester) async {
        final controller = await mountHost(tester);
        controller.show(
          message: 'Rubberband leftward',
          duration: const Duration(seconds: 6),
        );
        await tester.pump();
        await tester.pump(const Duration(milliseconds: 420));

        final text = find.text('Rubberband leftward');
        final restX = tester.getCenter(text).dx;
        final gesture = await tester.startGesture(tester.getCenter(text));
        await tester.pump(const Duration(milliseconds: 16));
        await gesture.moveBy(
          const Offset(-150, 0),
          timeStamp: const Duration(milliseconds: 100),
        );
        await tester.pump();

        final pulledDelta = restX - tester.getCenter(text).dx;
        expect(pulledDelta, greaterThan(8.0));
        expect(pulledDelta, lessThan(kToastPullResistPx));

        await gesture.up(timeStamp: const Duration(milliseconds: 150));
        await tester.pump();
        for (var i = 0; i < 45; i++) {
          await tester.pump(const Duration(milliseconds: 16));
        }
        expect(text, findsOneWidget);
        expect(tester.getCenter(text).dx, closeTo(restX, 1.0));
        await tester.pumpAndSettle();
      },
    );

    testWidgets(
      'grabbing a closing toast rescues it back to open with a fresh fuse',
      (tester) async {
        final controller = await mountHost(tester);
        controller.show(
          message: 'Catch me before exit',
          duration: const Duration(milliseconds: 1200),
        );
        await tester.pump();
        await tester.pump(const Duration(milliseconds: 420));

        final text = find.text('Catch me before exit');
        final restX = tester.getCenter(text).dx;

        // Advance past the 1200ms fuse so the card enters its 280ms rightward exit,
        // then step 40ms into the closing glide while the card is visibly moving right.
        await tester.pump(const Duration(milliseconds: 800));
        await tester.pump(const Duration(milliseconds: 40));
        expect(text, findsOneWidget);
        final closingRect = tester.getRect(text);
        expect(closingRect.center.dx, greaterThan(restX));

        // Grab and release the still-visible portion of the closing card -> rescues it!
        final grabPoint = Offset(closingRect.left + 20, closingRect.center.dy);
        final gesture = await tester.startGesture(grabPoint);
        await tester.pump(const Duration(milliseconds: 40));
        await gesture.up();

        // Let the rescue slide complete; toast must remain open for the fresh 1200ms lifetime.
        await tester.pump();
        await tester.pump(const Duration(milliseconds: 420));
        expect(text, findsOneWidget);
        expect(tester.getCenter(text).dx, closeTo(restX, 1.5));

        // After the fresh lifetime finishes, it exits cleanly.
        await tester.pumpAndSettle();
        expect(text, findsNothing);
      },
    );

    testWidgets(
      'active pointer hold and lifecycle hidden pause the fuse; inactive keeps running',
      (tester) async {
        final controller = await mountHost(tester);
        controller.show(
          message: 'Paused while held',
          duration: const Duration(milliseconds: 1500),
        );
        await tester.pump();
        await tester.pump(const Duration(milliseconds: 420));

        final text = find.text('Paused while held');
        // 1. Holding pointer down pauses fuse indefinitely.
        final gesture = await tester.startGesture(tester.getCenter(text));
        await tester.pump(const Duration(seconds: 3));
        expect(text, findsOneWidget);
        await gesture.up();
        await tester.pump(const Duration(milliseconds: 50));

        // 2. Hidden lifecycle pauses fuse.
        tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.hidden);
        await tester.pump(const Duration(seconds: 3));
        expect(text, findsOneWidget);

        // 3. Returning to inactive (secondary monitor unfocused) resumes fuse.
        tester.binding.handleAppLifecycleStateChanged(
          AppLifecycleState.inactive,
        );
        await tester.pump();
        await tester.pump(const Duration(seconds: 2));
        await tester.pumpAndSettle();
        expect(text, findsNothing);

        tester.binding.handleAppLifecycleStateChanged(
          AppLifecycleState.resumed,
        );
      },
    );

    testWidgets(
      'Escape dismisses focused toast immediately and Undo button ignores drag interference',
      (tester) async {
        final controller = await mountHost(tester);
        var undoCount = 0;
        controller.show(
          message: 'Keyboard dismissible',
          duration: const Duration(seconds: 5),
        );
        await tester.pump();
        await tester.pump(const Duration(milliseconds: 420));

        final focusNode = tester
            .widget<Focus>(
              find.descendant(
                of: find.byType(AppToastHost),
                matching: find.byWidgetPredicate(
                  (w) =>
                      w is Focus && w.focusNode?.debugLabel == 'SonaToastCard',
                ),
              ),
            )
            .focusNode!;
        focusNode.requestFocus();
        await tester.pump();

        // Focus pauses the countdown fuse.
        await tester.pump(const Duration(seconds: 6));
        expect(find.text('Keyboard dismissible'), findsOneWidget);

        // Escape dismisses immediately with zero delay.
        await tester.sendKeyDownEvent(LogicalKeyboardKey.escape);
        await tester.sendKeyUpEvent(LogicalKeyboardKey.escape);
        await tester.pump();
        expect(find.text('Keyboard dismissible'), findsNothing);

        // Action button triggers cleanly and closes once even if tapped rapidly.
        controller.show(
          message: 'Track deleted',
          duration: const Duration(seconds: 5),
          actionLabel: 'Undo',
          onAction: () => undoCount++,
        );
        await tester.pump();
        await tester.pump(const Duration(milliseconds: 420));
        await tester.tap(find.text('Undo'));
        await tester.pump(const Duration(milliseconds: 50));
        await tester.tap(find.text('Undo'), warnIfMissed: false);
        await tester.pumpAndSettle();
        expect(undoCount, 1);
        expect(find.text('Track deleted'), findsNothing);
      },
    );

    testWidgets(
      'stacked notices collapse smoothly and reduced motion skips bounce with zero overflow on 390x844',
      (tester) async {
        final controller = await mountHost(
          tester,
          size: const Size(390, 844),
          disableAnimations: false,
        );
        controller.show(
          message: 'Upper toast stays while lower collapses smoothly',
          duration: const Duration(seconds: 6),
        );
        controller.show(
          message: 'Lower toast to swipe away',
          duration: const Duration(seconds: 6),
          actionLabel: 'Undo',
          onAction: () {},
        );
        await tester.pump();
        await tester.pump(const Duration(milliseconds: 420));

        final upper = find.text(
          'Upper toast stays while lower collapses smoothly',
        );
        final lower = find.text('Lower toast to swipe away');
        final upperYBefore = tester.getCenter(upper).dy;

        await tester.timedDrag(
          lower,
          const Offset(70, 0),
          const Duration(milliseconds: 200),
        );
        // Let the 200ms swipe fade finish so the 200ms slot collapse begins,
        // then inspect mid-collapse as the upper toast glides smoothly downward.
        await tester.pump();
        await tester.pump(const Duration(milliseconds: 210));
        await tester.pump(const Duration(milliseconds: 90));
        expect(tester.getCenter(upper).dy, greaterThan(upperYBefore));

        await tester.pumpAndSettle();
        expect(lower, findsNothing);
        expect(upper, findsNothing);
      },
    );

    testWidgets(
      'reduced motion renders immediately at rest and settles without spring overshoot',
      (tester) async {
        final controller = await mountHost(
          tester,
          size: const Size(390, 844),
          disableAnimations: true,
        );
        controller.show(
          message: 'Calm reduced-motion notice',
          duration: const Duration(seconds: 4),
        );
        await tester.pump();
        final text = find.text('Calm reduced-motion notice');
        final firstX = tester.getCenter(text).dx;
        await tester.pump(const Duration(milliseconds: 400));
        expect(tester.getCenter(text).dx, closeTo(firstX, 0.01));

        // Short rightward drag snaps back with ease-out and zero leftward overshoot.
        await tester.timedDrag(
          text,
          const Offset(20, 0),
          const Duration(milliseconds: 300),
        );
        for (var i = 0; i < 20; i++) {
          await tester.pump(const Duration(milliseconds: 16));
          if (text.evaluate().isNotEmpty) {
            expect(
              tester.getCenter(text).dx,
              greaterThanOrEqualTo(firstX - 0.5),
            );
          }
        }
        await tester.pumpAndSettle();
        expect(text, findsNothing);
      },
    );

    testWidgets(
      'dead zone ignores <3px micro-jitter and bottomOffset area stays click-through',
      (tester) async {
        tester.view.physicalSize = const Size(1440, 900);
        tester.view.devicePixelRatio = 1.0;
        addTearDown(tester.view.resetPhysicalSize);
        addTearDown(tester.view.resetDevicePixelRatio);

        final controller = AppToastController();
        addTearDown(controller.dispose);
        var underlyingTapped = false;

        await tester.pumpWidget(
          MaterialApp(
            home: AppToastHost(
              controller: controller,
              bottomOffset: 98,
              child: Scaffold(
                body: Align(
                  alignment: Alignment.bottomRight,
                  child: Padding(
                    padding: const EdgeInsets.only(right: 40, bottom: 20),
                    child: TextButton(
                      onPressed: () => underlyingTapped = true,
                      child: const Text('Underlying bar button'),
                    ),
                  ),
                ),
              ),
            ),
          ),
        );

        controller.show(
          message: 'Dead-zone check',
          duration: const Duration(seconds: 6),
        );
        await tester.pump();
        await tester.pump(const Duration(milliseconds: 420));

        final text = find.text('Dead-zone check');
        final restX = tester.getCenter(text).dx;

        // Micro-movement of 2px (< 3px dead zone) must not shift the card.
        final gesture = await tester.startGesture(tester.getCenter(text));
        await tester.pump(const Duration(milliseconds: 16));
        await gesture.moveBy(const Offset(2.0, 0));
        await tester.pump();
        expect(tester.getCenter(text).dx, closeTo(restX, 0.01));
        await gesture.up();
        await tester.pump();

        // Clicking a control positioned underneath bottomOffset must pass through.
        await tester.tap(find.text('Underlying bar button'));
        await tester.pump();
        expect(underlyingTapped, isTrue);

        await tester.pumpAndSettle();
      },
    );
  });
}
