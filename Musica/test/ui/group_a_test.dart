import 'dart:async';
import 'dart:io';
import 'dart:math';

import 'package:flutter/gestures.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:ytmusic_client/core/innertube/auth.dart';
import 'package:ytmusic_client/core/storage/app_database.dart';
import 'package:ytmusic_client/core/storage/sqlite_settings_store.dart';
import 'package:ytmusic_client/state/settings_state.dart';
import 'package:ytmusic_client/state/models/models.dart';
import 'package:ytmusic_client/ui/widgets/provider_badge.dart';
import 'package:ytmusic_client/ui/i18n/app_strings.dart';
import 'package:ytmusic_client/ui/theme/sona_icons.dart';
import 'package:ytmusic_client/ui/widgets/beat_indicator.dart';
import 'package:ytmusic_client/ui/widgets/library_motion.dart';
import 'package:ytmusic_client/ui/widgets/player_motion.dart';
import 'package:ytmusic_client/ui/widgets/queue_motion.dart';
import 'package:ytmusic_client/ui/widgets/startup_gate.dart';
import 'package:ytmusic_client/ui/widgets/motion/remove_gesture.dart';
import 'package:ytmusic_client/ui/widgets/motion/tactile_reorder_list.dart';

class _Roll implements Random {
  _Roll(this.value);
  final double value;
  @override
  double nextDouble() => value;
  @override
  bool nextBool() => value < .5;
  @override
  int nextInt(int max) => (value * max).floor();
}

Widget shell(Widget child, {bool simple = false}) => MaterialApp(
  home: MediaQuery(
    data: MediaQueryData(disableAnimations: simple),
    child: Material(child: Center(child: child)),
  ),
);

void main() {
  testWidgets('Provider badges use logos and retain their accessible names', (
    tester,
  ) async {
    await tester.pumpWidget(
      shell(ProviderBadge(strings: AppStrings.en, compact: true)),
    );
    final badge = find.byType(ProviderBadge);
    expect(
      find.descendant(of: badge, matching: find.byType(Text)),
      findsNothing,
    );
    expect(find.byType(ProviderLogo), findsOneWidget);
    expect(tester.getSize(find.byType(ProviderLogo)), const Size.square(20));
    const name = 'YouTube Music';
    expect(
      tester
          .widget<Tooltip>(
            find.descendant(of: badge, matching: find.byType(Tooltip)),
          )
          .message,
      name,
    );
    expect(find.bySemanticsLabel(name), findsOneWidget);
  });
  testWidgets('Startup reveals a ready session immediately by default', (
    tester,
  ) async {
    await tester.pumpWidget(
      StartupGate(
        startup: Future.value(const Text('already-ready')),
        reducedMotion: () => true,
      ),
    );
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 200));
    expect(find.text('already-ready'), findsOneWidget);
    await tester.pumpAndSettle();
  });
  testWidgets(
    'Grid cards reorder via press-and-hold within each pin group with zero 6-dot handles',
    (tester) async {
      final moves = <(int, int)>[];
      await tester.pumpWidget(
        shell(
          SizedBox(
            width: 560,
            child: LibraryGrid(
              ids: const ['a', 'b', 'c'],
              pinned: (id) => id == 'a',
              accent: Colors.pink,
              onMove: (from, to) => moves.add((from, to)),
              cards: const [
                Center(child: Text('a')),
                Center(child: Text('b')),
                Center(child: Text('c')),
              ],
            ),
          ),
        ),
      );
      expect(find.byIcon(SonaIcons.dragHandle), findsNothing);

      Future<void> holdAndDrag(Finder target, Offset delta) async {
        final gesture = await tester.startGesture(
          tester.getCenter(target),
          kind: PointerDeviceKind.mouse,
        );
        await tester.pump(const Duration(milliseconds: 260));
        await gesture.moveBy(delta);
        await tester.pump();
        await gesture.up();
        await tester.pumpAndSettle();
      }

      await holdAndDrag(find.text('a'), const Offset(188, 0));
      expect(moves, isEmpty);
      await holdAndDrag(find.text('b'), const Offset(188, 0));
      expect(moves, [(1, 2)]);
    },
  );

  testWidgets(
    'TactileReorderList supports press-and-hold mouse reorder (even with jitter), tap, and left-swipe remove without 6-dot icons',
    (tester) async {
      final items = ['Track A', 'Track B', 'Track C'];
      final tapped = <String>[];
      final removed = <String>[];

      await tester.pumpWidget(
        shell(
          SizedBox(
            width: 360,
            height: 300,
            child: StatefulBuilder(
              builder: (context, setState) => TactileReorderList(
                itemCount: items.length,
                accentColor: Colors.pink,
                onReorder: (oldIndex, newIndex) {
                  setState(() {
                    final moved = items.removeAt(oldIndex);
                    items.insert(newIndex, moved);
                  });
                },
                itemBuilder: (context, i) {
                  final label = items[i];
                  return RemoveGesture(
                    key: ValueKey(label),
                    onDelete: () => setState(() {
                      removed.add(label);
                      items.remove(label);
                    }),
                    child: InkWell(
                      onTap: () => tapped.add(label),
                      child: SizedBox(
                        height: 56,
                        child: Align(
                          alignment: Alignment.centerLeft,
                          child: Text(label),
                        ),
                      ),
                    ),
                  );
                },
              ),
            ),
          ),
        ),
      );

      expect(find.byIcon(SonaIcons.dragHandle), findsNothing);

      // 1. Short click still triggers onTap immediately.
      await tester.tap(find.text('Track A'));
      await tester.pumpAndSettle();
      expect(tapped, ['Track A']);

      // 2. Press and hold with mouse + 4px jitter lifts into free 2D drag (moves left in X AND down in Y)
      //    without triggering RemoveGesture, and glides back to reorder Track A below Track C.
      final startCenter = tester.getCenter(find.text('Track A'));
      final hold = await tester.startGesture(
        startCenter,
        kind: PointerDeviceKind.mouse,
      );
      await tester.pump(const Duration(milliseconds: 90));
      await hold.moveBy(const Offset(3, 2));
      await tester.pump(const Duration(milliseconds: 140));
      await hold.moveBy(const Offset(-160, 85));
      await tester.pump(const Duration(milliseconds: 100));
      // Verify the floating proxy moved freely left in 2D (X axis is unconstrained).
      final liftedCenter = tester.getCenter(find.text('Track A'));
      expect(liftedCenter.dx, lessThan(startCenter.dx - 120));
      await hold.moveBy(const Offset(160, 85));
      await tester.pump(const Duration(milliseconds: 100));
      await hold.up();
      await tester.pumpAndSettle();
      expect(items, ['Track B', 'Track C', 'Track A']);
      expect(tapped, ['Track A']);
      expect(removed, isEmpty);

      // A long pull removes directly. A short pull leaves the manual action.
      await tester.drag(find.text('Track B'), const Offset(-260, 0));
      await tester.pumpAndSettle();
      expect(removed, ['Track B']);
      expect(items, ['Track C', 'Track A']);
      await tester.drag(find.text('Track C'), const Offset(-82, 0));
      await tester.pumpAndSettle();
      expect(find.text('Remove'), findsOneWidget);
      await tester.tap(find.text('Remove'));
      await tester.pumpAndSettle();
      expect(removed, ['Track B', 'Track C']);
      expect(items, ['Track A']);
    },
  );

  test('Lyrics preview, pinned and custom order survive reload', () async {
    final db = await AppDatabase.openInMemory();
    addTearDown(db.close);
    SettingsState create() => SettingsState(
      auth: SapisidHashAuth(store: InMemoryCredentialStore()),
      settingsStore: SqliteSettingsStore(database: db),
    );
    final a = create();
    addTearDown(a.dispose);
    expect(a.ytmLyricsPreviewEnabled, isFalse);
    await a.setPreference('hasSeenAccountOnboarding', true);
    await a.setPreference('hasSeenSettingsOnboarding', true);
    await a.setPreference('ytmLyricsPreviewEnabled', true);
    await a.reorderLibrary(['b', 'a', 'c'], 2, 1);
    List<String> order(SettingsState s) =>
        s.ordered(['a', 'b', 'c'], (e) => e, (value) => value == 'b');
    expect(order(a), ['b', 'c', 'a']);
    final other = create();
    addTearDown(other.dispose);
    await other.reloadFromStore();
    expect(order(other), order(a));
    expect(other.hasSeenAccountOnboarding, isTrue);
    expect(other.hasSeenSettingsOnboarding, isTrue);
    expect(other.ytmLyricsPreviewEnabled, isTrue);
  });
  test('Native setup timing, emblem mask and keyboard focus', () {
    final html = File('installer/sona_installer/installer.html')
        .readAsStringSync();
    final cs = File('installer/sona_installer/InstallerWindow.cs')
        .readAsStringSync();
    expect(cs, contains('minimumInstallMs = 7000'));
    final progress = File('installer/sona_installer/InstallProgress.cs')
        .readAsStringSync();
    expect(cs, contains('await InstallProgress.RunAsync(_minimumInstallMs'));
    expect(
      cs.indexOf('await InstallProgress.RunAsync'),
      lessThan(cs.indexOf('kind = "done"')),
    );
    expect(progress, contains('clock.ElapsedMilliseconds < minimumMs'));
    expect(progress, contains('await worker;'));
    expect(
      progress.indexOf('await worker;'),
      lessThan(progress.indexOf('display(100,')),
    );
    expect(cs, contains('ApplyDpiBounds'));
    expect(cs, contains('CalculateNativeWinOcclusion'));
    expect(html, contains('paintProgress(data.value, data.status)'));
    for (final token in [
      '--rise-time:2s',
      'translateY(var(--start-y))',
      'animation:rise var(--rise-time)',
      'animation:fadeDetails var(--rise-time)',
      'animation:fadeBackdrop var(--rise-time)',
      'animation:sweep 950ms linear var(--rise-time) 1 both',
      'from { background-position:100% 0 } to { background-position:0% 0 }',
      'class="details reveal" inert',
      'mask:url(data:image/svg+xml',
      '#install:is(:hover,:focus-visible)::before',
      '@keyframes drift',
      'ResizeObserver',
      'wakeBackdrop()',
    ]) {
      expect(html, contains(token));
    }
    expect(html, isNot(contains('prefers-reduced-motion')));
  });
  testWidgets('Startup waits for both explicit minimum and readiness', (
    tester,
  ) async {
    final done = Completer<Widget>();
    await tester.pumpWidget(
      StartupGate(
        startup: done.future,
        minimum: const Duration(milliseconds: 400),
      ),
    );
    await tester.pump(const Duration(milliseconds: 399));
    expect(find.text('ready'), findsNothing);
    await tester.pump(const Duration(milliseconds: 50));
    expect(find.text('ready'), findsNothing);
    done.complete(const Text('ready'));
    await tester.pump();
    await tester.pump();
    expect(find.text('ready'), findsOneWidget);
    await tester.pumpAndSettle();
  });
  for (final click in [true, false]) {
    testWidgets('Guide 8s and shortened 3s, click=$click', (tester) async {
      final link = LayerLink();
      int taps = 0, shown = 0;
      await tester.pumpWidget(
        shell(
          GuideHost(
            link: link,
            text: 'tip',
            onShown: () => shown++,
            child: CompositedTransformTarget(
              link: link,
              child: GestureDetector(
                onTap: () => taps++,
                child: const SizedBox(
                  width: 260,
                  height: 40,
                  child: Text('target'),
                ),
              ),
            ),
          ),
        ),
      );
      await tester.pump(const Duration(seconds: 1));
      if (click) {
        await tester.tap(find.text('target'));
        expect(taps, 1);
      }
      await tester.pump(Duration(milliseconds: click ? 2999 : 6999));
      expect(find.text('tip'), findsOneWidget);
      expect(shown, 1);
      await tester.pump(const Duration(milliseconds: 2));
      await tester.pump(const Duration(milliseconds: 200));
      expect(find.text('tip'), findsNothing);
    });
  }
  for (final roll in [.29, .30]) {
    testWidgets('Cover web roll $roll, accepted cover fades for 1400ms', (
      tester,
    ) async {
      bool accepted = false;
      await tester.pumpWidget(
        shell(
          Row(
            children: [
              DragCover(
                random: _Roll(roll),
                data: const SonaTrackDragData(
                  's',
                  track: Track(videoId: 'test_track', title: 'Song'),
                ),
                child: const SizedBox.square(dimension: 56, child: Text('art')),
              ),
              const Text('title'),
              const Spacer(),
              DragTarget<SonaTrackDragData>(
                onAcceptWithDetails: (_) => accepted = true,
                builder: (_, _, _) => const SizedBox.square(
                  dimension: 100,
                  child: Text('target'),
                ),
              ),
            ],
          ),
        ),
      );
      expect(
        find.ancestor(
          of: find.text('title'),
          matching: find.byType(Draggable<SonaTrackDragData>),
        ),
        findsNothing,
      );
      final drag = await tester.startGesture(
        tester.getCenter(find.text('art')),
      );
      await drag.moveBy(const Offset(60, 0));
      await tester.pump();
      expect(find.byKey(const Key('empty-frame')), findsOneWidget);
      expect(
        find.byKey(const Key('web')),
        roll < .3 ? findsOneWidget : findsNothing,
      );
      await drag.moveTo(tester.getCenter(find.text('target')));
      await tester.pump();
      await drag.up();
      await tester.pump();
      expect(accepted, isTrue);
      double alpha() => tester
          .widget<FadeTransition>(find.byKey(const Key('cover-return')))
          .opacity
          .value;
      expect(alpha(), closeTo(.05, .001));
      await tester.pump(const Duration(milliseconds: 700));
      expect(alpha(), closeTo(.05 + .95 * Curves.easeOut.transform(.5), .002));
      await tester.pump(const Duration(milliseconds: 700));
      expect(alpha(), 1);
    });
  }
  testWidgets('Rejected swipe restores row, disabled row never writes', (
    tester,
  ) async {
    int hits = 0;
    for (final enabled in [true, false]) {
      await tester.pumpWidget(
        shell(
          SizedBox(
            width: 300,
            child: RemoveGesture(
              enabled: enabled,

              confirmDelete: () async {
                hits++;
                return false;
              },
              child: const SizedBox(height: 50, child: Text('track')),
            ),
          ),
        ),
      );
      final before = tester.getCenter(find.text('track'));
      await tester.drag(find.text('track'), const Offset(-260, 0));
      await tester.pumpAndSettle();
      expect(find.text('Remove'), findsNothing);
      expect(tester.getCenter(find.text('track')).dx, closeTo(before.dx, 1));
      expect(hits, 1);
    }
  });
  testWidgets(
    'Mouse flicks remove once and cancelled or reversed pulls stay safe',
    (tester) async {
      var hits = 0;
      await tester.pumpWidget(
        shell(
          SizedBox(
            width: 740,
            child: RemoveGesture(
              onDelete: () => hits++,
              child: const SizedBox(height: 56, child: Text('Row')),
            ),
          ),
        ),
      );
      final row = find.byType(RemoveGesture);
      final center = tester.getCenter(row);
      Future<TestGesture> pull(double length) async {
        final mouse = await tester.startGesture(
          center,
          kind: PointerDeviceKind.mouse,
        );
        await mouse.moveBy(
          Offset(-length, 0),
          timeStamp: const Duration(milliseconds: 56),
        );
        await tester.pump();
        return mouse;
      }

      final cancelled = await pull(230);
      await cancelled.cancel();
      await tester.pumpAndSettle();
      final reversed = await pull(220);
      await reversed.moveBy(const Offset(215, 0));
      await reversed.up();
      await tester.pumpAndSettle();
      final diagonal = await pull(205);
      await diagonal.moveBy(const Offset(0, 190));
      await diagonal.up();
      await tester.pumpAndSettle();
      expect(hits, 0);
      expect(find.text('Remove'), findsNothing);
      final fast = await pull(92);
      expect(hits, 0);
      await fast.up(timeStamp: const Duration(milliseconds: 75));
      await tester.pumpAndSettle();
      expect(hits, 1);
      await tester.fling(row, const Offset(-100, 0), 1550);
      await tester.pumpAndSettle();
      expect(hits, 2);
      final long = await pull(185);
      await long.up(timeStamp: const Duration(milliseconds: 550));
      await tester.pumpAndSettle();
      expect(hits, 3);
    },
  );
  for (final right in [true, false]) {
    testWidgets(
      'Volume indicators follow the stretched end and rebound, right=$right',
      (tester) async {
        double volume = .5;
        await tester.pumpWidget(
          shell(
            StatefulBuilder(
              builder: (context, setState) => VolumeRail(
                width: 124,
                maxStretch: 8,
                volume: volume,
                accentColor: Colors.pink,
                onChanged: (v) => setState(() => volume = v),
              ),
            ),
          ),
        );
        final rail = tester.getRect(find.byType(VolumeRail));
        final direction = right ? 1.0 : -1.0;
        final gesture = await tester.startGesture(rail.center);
        await gesture.moveBy(Offset(direction * 25, 0));
        await gesture.moveBy(Offset(direction * 280, 0));
        await tester.pump();

        Rect verifyIndicators() {
          Rect rect(String key) => tester.getRect(find.byKey(Key(key)));
          final track = rect('volume-track');
          final thumb = rect('volume-thumb');
          final label = rect('volume-percent-label');
          double end(Rect r) => right ? r.right : r.left;
          expect(thumb.size, const Size.square(11));
          expect(thumb.center.dy, closeTo(track.center.dy, .01));
          expect(end(thumb), closeTo(end(track), .01));
          expect(end(label), closeTo(end(track), .01));
          expect(
            right ? track.left : track.right,
            closeTo(right ? rail.left : rail.right, .01),
          );
          expect(find.text(right ? '100%' : '0%'), findsOneWidget);
          return track;
        }

        expect(verifyIndicators().width, closeTo(132, .05));
        await gesture.up();
        await tester.pump();
        await tester.pump(const Duration(milliseconds: 70));
        expect(verifyIndicators().width, inExclusiveRange(124, 132));
        await tester.pump(const Duration(milliseconds: 140));
        verifyIndicators();
        await tester.pumpAndSettle();
        expect(
          tester.getRect(find.byKey(const Key('volume-track'))).width,
          closeTo(124, .01),
        );
        expect(find.byKey(const Key('volume-thumb')), findsNothing);
      },
    );
  }
  for (final simple in [false, true]) {
    testWidgets('Elastic volume cap, release and performance=$simple', (
      tester,
    ) async {
      double value = .5;
      await tester.pumpWidget(
        shell(
          VolumeRail(
            volume: value,
            width: 100,
            accentColor: Colors.pink,
            onChanged: (v) => value = v,
          ),
          simple: simple,
        ),
      );
      final trackRect = tester.getRect(find.byKey(const Key('volume-track')));
      final fillRect = tester.getRect(
        find.descendant(
          of: find.byKey(const Key('volume-fill')),
          matching: find.byType(DecoratedBox),
        ),
      );
      expect(trackRect.width, closeTo(100, .01));
      expect(fillRect.left, closeTo(trackRect.left, .01));
      expect(fillRect.width, closeTo(50, .01));
      final gesture = await tester.startGesture(
        tester.getCenter(find.byType(VolumeRail)),
      );
      await gesture.moveBy(const Offset(25, 0));
      await gesture.moveBy(const Offset(290, 0));
      await tester.pump();
      double scale() => tester
          .widget<Transform>(find.byKey(const Key('volume-stretch')))
          .transform
          .storage
          .first;
      expect(value, 1);
      expect(scale(), closeTo(simple ? 1 : 1.15, .002));
      await gesture.up();
      await tester.pumpAndSettle();
      expect(scale(), closeTo(1, .001));
    });
    testWidgets('Queue prelayers, cascade and performance=$simple', (
      tester,
    ) async {
      Widget panel(bool open) => shell(
        QueueCurtain(
          open: open,
          accent: Colors.pink,
          child: const Cascade(2, child: Text('queue')),
        ),
        simple: simple,
      );
      await tester.pumpWidget(panel(false));
      await tester.pumpWidget(panel(true));
      await tester.pump(const Duration(milliseconds: 90));
      final first = find.byKey(const ValueKey('queue-layer-0'));
      if (simple) {
        expect(first, findsNothing);
      } else {
        expect(
          tester.widget<FractionalTranslation>(first).translation.dx,
          lessThan(
            tester
                .widget<FractionalTranslation>(
                  find.byKey(const ValueKey('queue-layer-1')),
                )
                .translation
                .dx,
          ),
        );
        expect(
          tester
              .widget<FadeTransition>(
                find.descendant(
                  of: find.byType(Cascade),
                  matching: find.byType(FadeTransition),
                ),
              )
              .opacity
              .value,
          0,
        );
      }
      await tester.pumpAndSettle();
      await tester.pumpWidget(panel(false));
      if (simple) {
        expect(find.text('queue'), findsNothing);
      }
      await tester.pumpAndSettle();
      expect(find.text('queue'), findsNothing);
    });
    testWidgets('Grid reflows and rail moves, performance=$simple', (
      tester,
    ) async {
      Widget grid(double width, bool selected) => shell(
        SizedBox(
          width: width,
          height: 560,
          child: SelectionRail(
            child: ListView(
              children: [
                RailItem(
                  active: !selected,
                  child: const SizedBox(
                    width: 180,
                    height: 36,
                    child: Text('first'),
                  ),
                ),
                RailItem(
                  active: selected,
                  child: const SizedBox(
                    width: 180,
                    height: 56,
                    child: Text('second'),
                  ),
                ),
                LibraryGrid(
                  ids: const ['a', 'b'],
                  pinned: (_) => false,
                  accent: Colors.pink,
                  cards: const [Text('a'), Text('b')],
                ),
              ],
            ),
          ),
        ),
        simple: simple,
      );
      await tester.pumpWidget(grid(400, false));
      await tester.pumpAndSettle();
      final before = tester.getCenter(find.text('b')).dy;
      await tester.pumpWidget(grid(185, true));
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 80));
      final during = tester.getCenter(find.text('b')).dy;
      expect(find.byKey(const Key('rail-pill')), findsOneWidget);
      await tester.pumpAndSettle();
      final end = tester.getCenter(find.text('b')).dy;
      expect(end, greaterThan(before));
      expect(during, simple ? equals(end) : lessThan(end));
    });
  }
  testWidgets(
    'BeatIndicator renders 3x3 orbit grid, timer, done/error states and settles in reduced motion',
    (tester) async {
      await tester.pumpWidget(
        shell(
          const BeatIndicator(
            status: BeatIndicatorStatus.working,
            label: 'Thinking',
            doneLabel: 'Done in',
            errorLabel: 'Failed after',
            showTimer: true,
          ),
          simple: true,
        ),
      );
      await tester.pumpAndSettle();
      expect(find.text('Thinking'), findsOneWidget);
      expect(
        tester.widget<BeatIndicator>(find.byType(BeatIndicator)).gridExtent,
        closeTo(22.0, 0.01),
      );

      await tester.pumpWidget(
        shell(
          const BeatIndicator(
            status: BeatIndicatorStatus.done,
            doneLabel: 'Done in',
            showTimer: true,
          ),
        ),
      );
      await tester.pumpAndSettle();
      expect(find.text('Done in'), findsOneWidget);

      await tester.pumpWidget(
        shell(
          const BeatIndicator(
            status: BeatIndicatorStatus.error,
            errorLabel: 'Failed after',
            showTimer: true,
          ),
        ),
      );
      await tester.pumpAndSettle();
      expect(find.text('Failed after'), findsOneWidget);

      await tester.pumpWidget(shell(const BeatIndicator.compact(size: 14)));
      expect(
        tester.widget<BeatIndicator>(find.byType(BeatIndicator)).gridExtent,
        closeTo(14.0, 0.01),
      );
      expect(tester.takeException(), isNull);
    },
  );
}
