import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:ytmusic_client/ui/widgets/motion/feed_entrance.dart';

void main() {
  Widget list({bool ready = true, bool reduced = false}) => Directionality(
    textDirection: TextDirection.ltr,
    child: MediaQuery(
      data: MediaQueryData(disableAnimations: reduced),
      child: ContentRevealGate(
        ready: ready,
        child: Center(
          child: SizedBox(
            height: 200,
            width: 240,
            child: FeedEntrance(
              padding: EdgeInsets.zero,
              children: [
                for (var i = 0; i < 12; i++)
                  SizedBox(height: 100, child: Text('item $i')),
              ],
            ),
          ),
        ),
      ),
    ),
  );

  testWidgets('Splash release staggers quartic entrances by 68ms', (
    tester,
  ) async {
    await tester.pumpWidget(list(ready: false));
    final first = find.text('item 0');
    final second = find.text('item 1');
    final y = tester.getTopLeft(first).dy;
    await tester.pump(const Duration(seconds: 2));
    expect(tester.getTopLeft(first).dy, y);
    await tester.pumpWidget(list());
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 68));
    expect(tester.getTopLeft(second).dy, y + 100);
    await tester.pump(const Duration(milliseconds: 302));
    expect(
      tester.getTopLeft(first).dy,
      closeTo(y - 76 * Curves.easeOutQuart.transform(.5), .01),
    );
    await tester.pump(const Duration(milliseconds: 400));
    expect(tester.getTopLeft(first).dy, y - 76);
    await tester.pumpAndSettle();
    expect(tester.getTopLeft(second).dy, y + 24);
  });

  testWidgets(
    'Scroll triggers at twelve percent only once, including after recycling',
    (tester) async {
      await tester.pumpWidget(list());
      await tester.pumpAndSettle();
      final pos = tester
          .state<ScrollableState>(find.byType(Scrollable))
          .position;
      final third = find.text('item 2', skipOffstage: false);
      final y = tester.getTopLeft(third).dy;
      pos.jumpTo(11);
      await tester.pumpAndSettle();
      expect(tester.getTopLeft(third).dy, y - 11);
      pos.jumpTo(12);
      await tester.pumpAndSettle();
      expect(tester.getTopLeft(third).dy, y - 88);
      pos.jumpTo(890);
      await tester.pumpAndSettle();
      pos.jumpTo(12);
      await tester.pump();
      expect(tester.getTopLeft(third).dy, y - 88);
    },
  );

  testWidgets('Reduced motion shows content immediately', (tester) async {
    await tester.pumpWidget(list(reduced: true));
    expect(
      tester.getTopLeft(find.text('item 0')).dy,
      tester.getTopLeft(find.byType(ListView)).dy,
    );
    await tester.pumpAndSettle();
  });
}
