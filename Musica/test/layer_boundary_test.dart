import 'dart:io';

import 'package:flutter_test/flutter_test.dart';

import '../tool/check_layers.dart' as checker;

void main() {
  late Directory tempRoot;

  setUp(() {
    tempRoot = Directory.systemTemp.createTempSync('ytmusic_layer_test_');
  });

  tearDown(() {
    if (tempRoot.existsSync()) {
      tempRoot.deleteSync(recursive: true);
    }
  });

  void writeFixture(String relativePath, String content) {
    final normalized = relativePath.replaceAll('/', Platform.pathSeparator);
    final file = File('${tempRoot.path}${Platform.pathSeparator}$normalized');
    file.parent.createSync(recursive: true);
    file.writeAsStringSync(content);
  }

  test('passes on clean one-way architecture imports and comments', () {
    writeFixture('lib/core/config/app_config.dart', '''
// import 'package:flutter/material.dart';
/* export 'package:flutter/widgets.dart'; */
import 'dart:async';

const appName = 'ytmusic_client';
''');
    writeFixture('lib/state/app_state.dart', '''
import 'package:flutter/foundation.dart';
import 'package:ytmusic_client/core/config/app_config.dart';

class DummyState extends ChangeNotifier {}
''');
    writeFixture('lib/ui_debug/debug_app.dart', '''
import 'package:material_ui/material_ui.dart';
import 'package:ytmusic_client/state/app_state.dart';
''');
    writeFixture('lib/ui/real_app.dart', '''
import 'package:material_ui/material_ui.dart';
import '../state/app_state.dart';
''');

    final result = checker.checkProjectLayers(tempRoot);
    expect(result.scannedFiles, 4);
    expect(result.violations, isEmpty);
  });

  test(
    'flags forbidden Flutter UI imports in lib/core/** and lib/state/**',
    () {
      writeFixture('lib/core/playback/bad_core.dart', '''
import 'dart:io';
import 'package:flutter/material.dart';
export 'package:flutter/widgets.dart';
import 'package:material_ui/material_ui.dart';
import 'dart:ui';
''');
      writeFixture('lib/state/bad_state.dart', '''
import 'package:flutter/foundation.dart';
import 'package:flutter/cupertino.dart';
import 'package:flutter/widgets.dart';
import 'package:flutter/painting.dart';
''');

      final result = checker.checkProjectLayers(tempRoot);
      expect(result.violations, hasLength(7));
      expect(
        result.violations.map((v) => v.toString()),
        containsAll([
          contains('lib/core/playback/bad_core.dart:2:'),
          contains('lib/core/playback/bad_core.dart:3:'),
          contains('lib/core/playback/bad_core.dart:4:'),
          contains('lib/core/playback/bad_core.dart:5:'),
          contains('lib/state/bad_state.dart:2:'),
          contains('lib/state/bad_state.dart:3:'),
          contains('lib/state/bad_state.dart:4:'),
        ]),
      );
    },
  );

  test('flags package and relative lib/core/ imports in lib/ui/** and lib/ui_debug/**', () {
    writeFixture('lib/ui/shell/bad_ui.dart', '''
import 'package:material_ui/material_ui.dart';
import 'package:ytmusic_client/core/config/app_config.dart';
export '../../core/playback/loudness.dart';
''');
    writeFixture('lib/ui_debug/bad_debug.dart', '''
import '../core/innertube/innertube_client.dart';
''');

    final result = checker.checkProjectLayers(tempRoot);
    expect(result.violations, hasLength(3));
    expect(
      result.violations.map((v) => v.toString()),
      containsAll([
        contains('lib/ui/shell/bad_ui.dart:2:'),
        contains('lib/ui/shell/bad_ui.dart:3:'),
        contains('lib/ui_debug/bad_debug.dart:1:'),
      ]),
    );
  });

  test('CLI exits 0 when clean and exits 1 with diagnostics on violation', () {
    writeFixture('lib/core/ok.dart', "import 'dart:math';\n");

    final dartExe = _resolveDartExecutable();
    final cleanRun = Process.runSync(dartExe, [
      'run',
      'tool/check_layers.dart',
      tempRoot.path,
    ], runInShell: Platform.isWindows);
    expect(
      cleanRun.exitCode,
      0,
      reason: '${cleanRun.stdout}\n${cleanRun.stderr}',
    );
    expect(cleanRun.stdout.toString(), contains('check_layers: OK'));

    writeFixture(
      'lib/ui_debug/screens/leak.dart',
      "import '../../core/config/app_config.dart';\n",
    );

    final failRun = Process.runSync(dartExe, [
      'run',
      'tool/check_layers.dart',
      tempRoot.path,
    ], runInShell: Platform.isWindows);
    expect(failRun.exitCode, 1);
    expect(
      failRun.stdout.toString(),
      contains('lib/ui_debug/screens/leak.dart:1:'),
    );
  });
}

String _resolveDartExecutable() => Platform.isWindows ? 'dart.bat' : 'dart';
