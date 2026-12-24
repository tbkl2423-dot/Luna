import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:ytmusic_client/state/downloads_state.dart';
import 'package:ytmusic_client/ui/i18n/app_strings.dart';
import 'package:ytmusic_client/ui/widgets/download_progress.dart';

class _Downloads extends Fake implements DownloadBatch {
  final listeners = ChangeNotifier();
  @override
  void addListener(VoidCallback listener) => listeners.addListener(listener);
  @override
  void removeListener(VoidCallback listener) =>
      listeners.removeListener(listener);
  @override
  int get batchTotal => 8;
  @override
  int get batchDone => 3;
  @override
  int get batchFailed => 2;
  @override
  int get batchSkipped => 1;
  @override
  bool batchBusy = true;
  @override
  bool batchPaused = false;
  @override
  Future<void> pauseBatch() async {
    batchPaused = true;
    listeners.notifyListeners();
  }

  @override
  void resumeBatch() {
    batchPaused = false;
    listeners.notifyListeners();
  }

  @override
  Future<void> cancelBatch() async {
    batchBusy = false;
    listeners.notifyListeners();
  }

  @override
  void dismissBatch() {}
}

void main() {
  testWidgets(
    'Batch progress reports skips and errors and exposes transport controls',
    (tester) async {
      final state = _Downloads();
      await tester.pumpWidget(
        MaterialApp(
          home: Scaffold(
            body: SizedBox(
              width: 300,
              child: DownloadProgress(
                downloads: state,
                strings: AppStrings.en,
                accent: Colors.green,
              ),
            ),
          ),
        ),
      );
      expect(find.text('3 / 8 downloaded'), findsOneWidget);
      expect(find.textContaining('2 failed'), findsOneWidget);
      await tester.tap(find.byTooltip('Pause'));
      await tester.pump();
      await tester.tap(find.byTooltip('Resume'));
      await tester.pump();
      await tester.tap(find.byTooltip('Cancel'));
      await tester.pump();
      expect(find.byTooltip('Close'), findsOneWidget);
    },
  );
}
