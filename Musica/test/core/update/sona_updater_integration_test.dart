import 'dart:convert';
import 'dart:io';

import 'package:crypto/crypto.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:path/path.dart' as p;
import 'package:ytmusic_client/core/update/zip_extractor.dart';

String _sha256File(File file) =>
    sha256.convert(file.readAsBytesSync()).toString().toLowerCase();

void main() {
  final releaseDir = Directory(
    p.join(
      Directory.current.path,
      'build',
      'windows',
      'x64',
      'runner',
      'Release',
    ),
  );
  final builtUpdater = File(p.join(releaseDir.path, 'sona_updater.exe'));
  final builtMeter = File(p.join(releaseDir.path, 'SonaAudioMeter.exe'));
  final canRunNative =
      Platform.isWindows &&
      builtUpdater.existsSync() &&
      builtMeter.existsSync();

  test(
    'sona_updater.exe applies staged patch, removes stale flutter_assets, verifies CNG hashes, and relaunches cleanly',
    () async {
      final root = await Directory.systemTemp.createTemp(
        'sona-updater-int-ok-',
      );
      addTearDown(() async {
        // Give any detached benign stub process a moment to exit before cleanup.
        await Future<void>.delayed(const Duration(milliseconds: 200));
        if (await root.exists()) {
          await root.delete(recursive: true);
        }
      });

      final installDir = await Directory(p.join(root.path, 'install'))
          .create(recursive: true);
      final dataDir = await Directory(p.join(installDir.path, 'data'))
          .create(recursive: true);
      final assetsDir = await Directory(p.join(dataDir.path, 'flutter_assets'))
          .create(recursive: true);

      // Seed v1 install using SonaAudioMeter.exe as a benign fast-exiting stub for Sona.exe.
      final meterBytes = await builtMeter.readAsBytes();
      final v1ExeBytes = <int>[...meterBytes, ...utf8.encode('SONA_V1_MARKER')];
      final v2ExeBytes = <int>[...meterBytes, ...utf8.encode('SONA_V2_MARKER')];
      final v1AppSo = utf8.encode('APP_SO_V1_PAYLOAD');
      final v2AppSo = utf8.encode('APP_SO_V2_UPDATED_PAYLOAD');
      final v1Keep = utf8.encode('KEEP_V1');
      final v2Keep = utf8.encode('KEEP_V2');
      final v2NewAsset = utf8.encode('NEW_ASSET_V2');
      final runtimeDll = utf8.encode('UNTOUCHED_RUNTIME_DLL');

      await File(p.join(installDir.path, 'Sona.exe')).writeAsBytes(v1ExeBytes);
      await builtUpdater.copy(p.join(installDir.path, 'sona_updater.exe'));
      await File(p.join(installDir.path, 'flutter_windows.dll'))
          .writeAsBytes(runtimeDll);
      await File(p.join(dataDir.path, 'app.so')).writeAsBytes(v1AppSo);
      await File(p.join(assetsDir.path, 'keep.txt')).writeAsBytes(v1Keep);
      await File(p.join(assetsDir.path, 'stale_old.txt'))
          .writeAsString('STALE_ASSET_SHOULD_BE_REMOVED');
      await File(p.join(installDir.path, 'Sona-InstalledFiles.txt'))
          .writeAsString(
            'Sona.exe\r\nflutter_windows.dll\r\ndata\\app.so\r\n'
            'data\\flutter_assets\\keep.txt\r\n'
            'data\\flutter_assets\\stale_old.txt\r\n',
          );

      // Prepare staged v2 payload + manifest.
      final stageParent = await Directory(p.join(root.path, 'stage_parent'))
          .create(recursive: true);
      final stagingDir = await Directory(p.join(stageParent.path, 'payload'))
          .create(recursive: true);
      await Directory(p.join(stagingDir.path, 'data', 'flutter_assets'))
          .create(recursive: true);

      final stagedExe = File(p.join(stagingDir.path, 'Sona.exe'))
        ..writeAsBytesSync(v2ExeBytes);
      final stagedAppSo = File(p.join(stagingDir.path, 'data', 'app.so'))
        ..writeAsBytesSync(v2AppSo);
      final stagedKeep = File(
        p.join(stagingDir.path, 'data', 'flutter_assets', 'keep.txt'),
      )..writeAsBytesSync(v2Keep);
      final stagedNew = File(
        p.join(stagingDir.path, 'data', 'flutter_assets', 'new_asset.txt'),
      )..writeAsBytesSync(v2NewAsset);

      final manifestFile = File(p.join(stageParent.path, 'manifest.json'));
      await manifestFile.writeAsString(
        jsonEncode({
          'schemaVersion': 1,
          'version': '1.0.4',
          'runtimeFiles': {
            'flutter_windows.dll': {
              'sha256': sha256.convert(runtimeDll).toString(),
              'size': runtimeDll.length,
            },
          },
          'patchFiles': {
            'Sona.exe': {
              'sha256': _sha256File(stagedExe),
              'size': v2ExeBytes.length,
            },
            'data/app.so': {
              'sha256': _sha256File(stagedAppSo),
              'size': v2AppSo.length,
            },
            'data/flutter_assets/keep.txt': {
              'sha256': _sha256File(stagedKeep),
              'size': v2Keep.length,
            },
            'data/flutter_assets/new_asset.txt': {
              'sha256': _sha256File(stagedNew),
              'size': v2NewAsset.length,
            },
          },
        }),
      );

      final tempUpdater = await builtUpdater.copy(
        p.join(root.path, 'sona_updater_1.0.4.exe'),
      );
      final logFile = File(p.join(root.path, 'updater.log'));

      final result = await Process.run(tempUpdater.path, [
        '--pid',
        '0',
        '--install-dir',
        installDir.path,
        '--staging-dir',
        stagingDir.path,
        '--manifest',
        manifestFile.path,
        '--relaunch',
        p.join(installDir.path, 'Sona.exe'),
        '--version',
        '1.0.4',
        '--log-file',
        logFile.path,
        '--skip-registry',
      ]);

      expect(
        result.exitCode,
        0,
        reason: await logFile.exists() ? await logFile.readAsString() : '',
      );
      expect(
        await File(p.join(installDir.path, 'Sona.exe')).readAsBytes(),
        v2ExeBytes,
      );
      expect(await File(p.join(dataDir.path, 'app.so')).readAsBytes(), v2AppSo);
      expect(
        await File(p.join(assetsDir.path, 'keep.txt')).readAsBytes(),
        v2Keep,
      );
      expect(
        await File(p.join(assetsDir.path, 'new_asset.txt')).readAsBytes(),
        v2NewAsset,
      );
      expect(
        await File(p.join(assetsDir.path, 'stale_old.txt')).exists(),
        isFalse,
      );
      expect(
        await File(p.join(installDir.path, 'flutter_windows.dll'))
            .readAsBytes(),
        runtimeDll,
      );
      expect(
        await Directory(p.join(installDir.path, '.update_backup')).exists(),
        isFalse,
      );
      expect(await stagingDir.exists(), isFalse);

      final installedList = await File(
        p.join(installDir.path, 'Sona-InstalledFiles.txt'),
      ).readAsString();
      expect(installedList, contains('flutter_windows.dll'));
      expect(installedList, contains(r'data\flutter_assets\new_asset.txt'));
      expect(installedList, isNot(contains('stale_old.txt')));

      final logText = await logFile.readAsString();
      expect(logText, contains('Fast patch applied cleanly -> v1.0.4'));
      expect(logText, contains('--updated-to=1.0.4'));
    },
    skip: !canRunNative
        ? 'Requires compiled Release build of sona_updater.exe on Windows.'
        : false,
  );

  test(
    'sona_updater.exe rolls back completely on corrupted staged hash and on locked file',
    () async {
      final root = await Directory.systemTemp.createTemp(
        'sona-updater-int-rb-',
      );
      addTearDown(() async {
        await Future<void>.delayed(const Duration(milliseconds: 200));
        if (await root.exists()) {
          await root.delete(recursive: true);
        }
      });

      final installDir = await Directory(p.join(root.path, 'install'))
          .create(recursive: true);
      final dataDir = await Directory(p.join(installDir.path, 'data'))
          .create(recursive: true);
      final assetsDir = await Directory(p.join(dataDir.path, 'flutter_assets'))
          .create(recursive: true);

      final meterBytes = await builtMeter.readAsBytes();
      final v1ExeBytes = <int>[...meterBytes, ...utf8.encode('ORIGINAL_V1')];
      final v2ExeBytes = <int>[...meterBytes, ...utf8.encode('PATCHED_V2')];
      final v1AppSo = utf8.encode('ORIGINAL_APP_SO');
      final v2AppSo = utf8.encode('CORRUPTED_APP_SO');
      final v1Stale = utf8.encode('MUST_SURVIVE_ROLLBACK');

      await File(p.join(installDir.path, 'Sona.exe')).writeAsBytes(v1ExeBytes);
      await File(p.join(dataDir.path, 'app.so')).writeAsBytes(v1AppSo);
      await File(p.join(assetsDir.path, 'stale_old.txt')).writeAsBytes(v1Stale);

      // Case 1: Staged data/app.so hash mismatches manifest -> full rollback!
      final stagingBadHash = await Directory(
        p.join(root.path, 'stage_bad_hash'),
      ).create(recursive: true);
      await Directory(p.join(stagingBadHash.path, 'data', 'flutter_assets'))
          .create(recursive: true);

      final stagedExe = File(p.join(stagingBadHash.path, 'Sona.exe'))
        ..writeAsBytesSync(v2ExeBytes);
      File(p.join(stagingBadHash.path, 'data', 'app.so'))
          .writeAsBytesSync(v2AppSo);
      final stagedNew = File(
        p.join(stagingBadHash.path, 'data', 'flutter_assets', 'only_v2.txt'),
      )..writeAsStringSync('SHOULD_BE_ROLLED_BACK');

      final badManifest = File(p.join(root.path, 'manifest_bad.json'));
      await badManifest.writeAsString(
        jsonEncode({
          'schemaVersion': 1,
          'version': '1.0.4',
          'patchFiles': {
            'Sona.exe': {
              'sha256': _sha256File(stagedExe),
              'size': v2ExeBytes.length,
            },
            'data/app.so': {
              // Deliberately wrong SHA-256 to trigger CNG verification failure.
              'sha256': '0' * 64,
              'size': v2AppSo.length,
            },
            'data/flutter_assets/only_v2.txt': {
              'sha256': _sha256File(stagedNew),
              'size': stagedNew.lengthSync(),
            },
          },
        }),
      );

      final tempUpdater = await builtUpdater.copy(
        p.join(root.path, 'sona_updater_rb.exe'),
      );
      final logBadHash = File(p.join(root.path, 'updater_bad_hash.log'));

      final resBadHash = await Process.run(tempUpdater.path, [
        '--pid',
        '0',
        '--install-dir',
        installDir.path,
        '--staging-dir',
        stagingBadHash.path,
        '--manifest',
        badManifest.path,
        '--relaunch',
        p.join(installDir.path, 'Sona.exe'),
        '--version',
        '1.0.4',
        '--log-file',
        logBadHash.path,
        '--skip-registry',
      ]);

      expect(resBadHash.exitCode, 1);
      // Every original v1 file must be restored bit-for-bit!
      expect(
        await File(p.join(installDir.path, 'Sona.exe')).readAsBytes(),
        v1ExeBytes,
      );
      expect(await File(p.join(dataDir.path, 'app.so')).readAsBytes(), v1AppSo);
      expect(
        await File(p.join(assetsDir.path, 'stale_old.txt')).readAsBytes(),
        v1Stale,
      );
      expect(
        await File(p.join(assetsDir.path, 'only_v2.txt')).exists(),
        isFalse,
      );
      expect(
        await Directory(p.join(installDir.path, '.update_backup')).exists(),
        isFalse,
      );

      final logBadHashText = await logBadHash.readAsString();
      expect(logBadHashText, contains('Integrity mismatch'));
      expect(logBadHashText, contains('Rollback completed cleanly'));
      expect(logBadHashText, contains('--update-patch-failed'));

      // Case 2: Locked file (data/app.so held exclusively) aborts safely leaving v1 intact.
      final validManifest = File(p.join(root.path, 'manifest_valid.json'));
      await validManifest.writeAsString(
        jsonEncode({
          'schemaVersion': 1,
          'version': '1.0.4',
          'patchFiles': {
            'Sona.exe': {
              'sha256': _sha256File(stagedExe),
              'size': v2ExeBytes.length,
            },
            'data/app.so': {
              'sha256': sha256.convert(v2AppSo).toString(),
              'size': v2AppSo.length,
            },
          },
        }),
      );

      final logLocked = File(p.join(root.path, 'updater_locked.log'));
      final lockedHandle = await File(p.join(dataDir.path, 'app.so'))
          .open(mode: FileMode.append);
      try {
        await lockedHandle.lock(FileLock.exclusive);
        final resLocked = await Process.run(tempUpdater.path, [
          '--pid',
          '0',
          '--install-dir',
          installDir.path,
          '--staging-dir',
          stagingBadHash.path,
          '--manifest',
          validManifest.path,
          '--relaunch',
          p.join(installDir.path, 'Sona.exe'),
          '--version',
          '1.0.4',
          '--lock-timeout-ms',
          '400',
          '--log-file',
          logLocked.path,
          '--skip-registry',
          '--no-relaunch',
        ]);
        expect(resLocked.exitCode, 1);
      } finally {
        await lockedHandle.unlock();
        await lockedHandle.close();
      }

      expect(
        await File(p.join(installDir.path, 'Sona.exe')).readAsBytes(),
        v1ExeBytes,
      );
      expect(await File(p.join(dataDir.path, 'app.so')).readAsBytes(), v1AppSo);
      expect(
        await File(p.join(assetsDir.path, 'stale_old.txt')).readAsBytes(),
        v1Stale,
      );
      final logLockedText = await logLocked.readAsString();
      expect(logLockedText, contains('Write lock remained held'));
    },
    skip: !canRunNative
        ? 'Requires compiled Release build of sona_updater.exe on Windows.'
        : false,
  );

  final dryPatchZip = File(
    p.join(Directory.current.path, 'dist', 'Sona-AppPatch-1.0.4.zip'),
  );
  final dryManifest = File(
    p.join(Directory.current.path, 'dist', 'Sona-Manifest-1.0.4.json'),
  );
  test(
    'extractZipSecure cleanly extracts real PowerShell-built Sona-AppPatch zip and matches every manifest hash',
    () async {
      final out = await Directory.systemTemp.createTemp('sona-real-zip-');
      addTearDown(() => out.delete(recursive: true));

      final extracted = await extractZipSecure(dryPatchZip, out);
      final manifest =
          jsonDecode(await dryManifest.readAsString()) as Map<String, dynamic>;
      final patchFiles = manifest['patchFiles'] as Map<String, dynamic>;

      expect(extracted.length, patchFiles.length);
      for (final entry in patchFiles.entries) {
        final meta = entry.value as Map<String, dynamic>;
        final file = File(p.joinAll([out.path, ...entry.key.split('/')]));
        expect(await file.exists(), isTrue, reason: 'Missing ${entry.key}');
        expect(await file.length(), meta['size']);
        expect(_sha256File(file), meta['sha256']);
      }
    },
    skip: !(dryPatchZip.existsSync() && dryManifest.existsSync())
        ? 'No prebuilt dist/Sona-AppPatch-1.0.4.zip dry-run artifact present.'
        : false,
  );
}
