import 'dart:async';
import 'dart:convert';
import 'dart:io';
import 'dart:typed_data';

import 'package:crypto/crypto.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:path/path.dart' as p;
import 'package:ytmusic_client/core/config/settings_store.dart';
import 'package:ytmusic_client/core/update/update_config.dart';
import 'package:ytmusic_client/core/update/update_models.dart';
import 'package:ytmusic_client/core/update/update_service.dart';
import 'package:ytmusic_client/core/update/zip_extractor.dart';
import 'package:ytmusic_client/state/update_state.dart';

import '../../helpers/fake_update_service.dart';

void main() {
  test('Luna: el actualizador viene apagado (las versiones las integra Luna)', () {
    expect(kUpdateRepo, isEmpty);
    expect(kAppVersion, '1.1.1');
  });

  test('SemVer precedence supports tags, build metadata, and prereleases', () {
    expect(isNewerVersion('0.8.1', '0.8.0'), isTrue);
    expect(isNewerVersion('v1.0.0', '0.9.9'), isTrue);
    expect(isNewerVersion('v1.0.1', '1.0.0'), isTrue);
    expect(isNewerVersion('v1.0.2', '1.0.1'), isTrue);
    expect(isNewerVersion('v1.0.6', '1.0.5+6'), isTrue);
    expect(isNewerVersion('1.0.6+7', '1.0.5+6'), isTrue);
    expect(isNewerVersion('1.0.6', '1.0.5+1'), isTrue);
    expect(isNewerVersion('0.8.0', '0.8.0'), isFalse);
    expect(isNewerVersion('0.7.9', '0.8.0'), isFalse);
    expect(isNewerVersion('v0.8.1+1', '0.8.0+2'), isTrue);
    expect(isNewerVersion('0.8.1+9', '0.8.1+1'), isFalse);
    expect(isNewerVersion('1.0.0-rc.10', '1.0.0-rc.2'), isTrue);
    expect(isNewerVersion('1.0.0', '1.0.0-rc.10'), isTrue);
    expect(isNewerVersion('1.0.0-rc.10', '1.0.0'), isFalse);
    expect(isNewerVersion('latest', '0.8.1'), isFalse);
  });

  Map<String, dynamic> asset(String name, {String repo = 'sona/releases'}) => {
    'name': name,
    'size': 4,
    'browser_download_url':
        'https://github.com/$repo/releases/download/v1.0.1/$name',
  };

  test(
    'GitHub release check supplies headers and prefers the Sona installer',
    () async {
      final client = MockClient((request) async {
        expect(
          request.url.toString(),
          'https://api.github.com/repos/sona/releases/releases/latest',
        );
        expect(request.headers['user-agent'], 'Sona-Desktop/1.0.0+1');
        expect(request.headers['accept'], 'application/vnd.github+json');
        return http.Response(
          jsonEncode({
            'tag_name': 'v1.0.1',
            'body': 'New release',
            'published_at': '2026-12-11T00:00:00Z',
            'assets': [
              asset('portable.zip'),
              asset('Sona-Setup-other.exe', repo: 'another/repo'),
              asset('setup.exe'),
              asset('Sona-Setup-1.0.1.exe'),
            ],
          }),
          200,
        );
      });
      addTearDown(client.close);
      final service = GitHubUpdateService(
        client: client,
        repo: 'sona/releases',
      );
      final release = (await service.checkLatestRelease(
        currentVersion: '1.0.0+1',
      ))!;
      expect(release.version, '1.0.1');
      expect(release.tagName, 'v1.0.1');
      expect(release.releaseNotes, 'New release');
      expect(release.assetName, 'Sona-Setup-1.0.1.exe');
      expect(release.assetSizeBytes, 4);
      expect(release.publishedAt, DateTime.utc(2026, 12, 11));
    },
  );

  test(
    'No latest release is benign and rate limiting is a recoverable error',
    () async {
      var status = 404;
      final client = MockClient((_) async => http.Response('', status));
      addTearDown(client.close);
      final service = GitHubUpdateService(
        client: client,
        repo: 'sona/releases',
      );
      expect(await service.checkLatestRelease(currentVersion: '1.0.0'), isNull);
      status = 429;
      await expectLater(
        service.checkLatestRelease(currentVersion: '1.0.0'),
        throwsA(isA<UpdateCheckException>()),
      );
    },
  );

  test('Downloads stream through an approved redirect and only publish verified files', () async {
    final temp = await Directory.systemTemp.createTemp('sona-update-test-');
    addTearDown(() => temp.delete(recursive: true));
    const bytes = [0x4D, 0x5A, 0x90, 0x00];
    var truncated = false;
    final client = MockClient.streaming((request, _) async {
      if (request.url.host == 'github.com') {
        expect(request.followRedirects, isFalse);
        return http.StreamedResponse(
          const Stream.empty(),
          302,
          headers: {
            'location': 'https://release-assets.githubusercontent.com/test',
          },
        );
      }
      expect(request.url.host, 'release-assets.githubusercontent.com');
      return http.StreamedResponse(
        Stream.fromIterable([
          bytes.sublist(0, 2),
          if (!truncated) bytes.sublist(2),
        ]),
        200,
      );
    });
    addTearDown(client.close);
    final service = GitHubUpdateService(
      client: client,
      repo: 'sona/releases',
      tempDirectory: temp,
      minInstallerBytes: 4,
    );
    final release = AppReleaseInfo(
      version: fakeUpdateRelease.version,
      tagName: fakeUpdateRelease.tagName,
      releaseNotes: '',
      downloadUrl: fakeUpdateRelease.downloadUrl,
      assetName: fakeUpdateRelease.assetName,
      assetSizeBytes: 4,
      publishedAt: null,
      sha256Digest: sha256.convert(bytes).toString(),
    );
    final progress = <double>[];
    final file = await service.downloadInstaller(
      release,
      onProgress: progress.add,
    );
    expect(await file.readAsBytes(), bytes);
    expect(progress, [0, 0.5, 1]);
    expect(await File('${file.path}.part').exists(), isFalse);

    truncated = true;
    await expectLater(
      service.downloadInstaller(release, onProgress: (_) {}),
      throwsA(isA<HttpException>()),
    );
    expect(await file.parent.parent.list().length, 1);
  });

  test(
    'Update state recovers from errors and publishes download progress',
    () async {
      final service = FakeUpdateService();
      final state = UpdateState(service);
      addTearDown(state.dispose);
      final statuses = <UpdateStatus>[state.status];
      state.addListener(() {
        if (statuses.last != state.status) statuses.add(state.status);
      });
      service.onCheck = () async => throw const SocketException('offline');
      await state.checkForUpdates(silent: true);
      expect(state.status, UpdateStatus.idle);
      await state.checkForUpdates();
      expect(state.status, UpdateStatus.error);
      expect(state.failure, UpdateFailure.check);
      expect(state.errorMessage, contains('offline'));

      service.onCheck = null;
      await state.checkForUpdates();
      expect(state.availableRelease, fakeUpdateRelease);
      state.dismissBanner();
      await state.checkForUpdates();
      expect(state.dismissedBanner, isTrue);

      final download = Completer<File>();
      service.onDownload = (progress) {
        progress(0.42);
        return download.future;
      };
      final installation = state.downloadAndInstall();
      expect(state.downloadProgress, 0.42);
      download.complete(File(fakeUpdateRelease.assetName));
      await installation;
      expect(statuses, [
        UpdateStatus.idle,
        UpdateStatus.checking,
        UpdateStatus.idle,
        UpdateStatus.checking,
        UpdateStatus.error,
        UpdateStatus.checking,
        UpdateStatus.available,
        UpdateStatus.checking,
        UpdateStatus.available,
        UpdateStatus.downloading,
        UpdateStatus.installing,
      ]);
      expect(state.errorMessage, isNull);
      expect(service.launchedInstaller?.path, fakeUpdateRelease.assetName);
    },
  );

  test('validateInstallerFile rejects HTML/non-MZ and sub-1MB files, and launchInstallerAndExit passes --update flags detached', () async {
    final temp = await Directory.systemTemp.createTemp('sona-validate-test-');
    addTearDown(() => temp.delete(recursive: true));

    final htmlFile = File('${temp.path}${Platform.pathSeparator}bad.exe')
      ..writeAsBytesSync(
        List<int>.filled(GitHubUpdateService.defaultMinInstallerBytes, 0x3C),
      );
    await expectLater(
      GitHubUpdateService.validateInstallerFile(htmlFile),
      throwsA(isA<HttpException>()),
    );

    final tinyMz = File('${temp.path}${Platform.pathSeparator}tiny.exe')
      ..writeAsBytesSync([0x4D, 0x5A, 0x00, 0x00]);
    await expectLater(
      GitHubUpdateService.validateInstallerFile(tinyMz),
      throwsA(isA<HttpException>()),
    );

    final validExe =
        File(
          '${temp.path}${Platform.pathSeparator}Sona Setup 1.0.3.exe',
        )..writeAsBytesSync([
          0x4D,
          0x5A,
          ...List<int>.filled(GitHubUpdateService.defaultMinInstallerBytes, 0),
        ]);
    await GitHubUpdateService.validateInstallerFile(validExe);

    if (Platform.isWindows) {
      String? startedPath;
      List<String>? startedArgs;
      ProcessStartMode? startedMode;
      var beforeExitCalled = false;
      int? exitCode;

      final service = GitHubUpdateService(
        client: MockClient((_) async => http.Response('', 404)),
        repo: 'sona/releases',
        postLaunchDelay: const Duration(milliseconds: 20),
        beforeExit: () async {
          expect(startedPath, validExe.path);
          beforeExitCalled = true;
        },
        startProcess: (exe, args, {mode = ProcessStartMode.detached}) async {
          startedPath = exe;
          startedArgs = args;
          startedMode = mode;
          return _FakeProcess();
        },
        exitProcess: (code) => exitCode = code,
      );

      await service.launchInstallerAndExit(validExe);
      expect(startedPath, validExe.path);
      expect(startedArgs, GitHubUpdateService.installerLaunchArgs);
      expect(startedMode, ProcessStartMode.detached);
      expect(beforeExitCalled, isTrue);
      expect(exitCode, 0);
    }
  });

  test('UpdateState skipCurrentVersion persists across restarts and re-notifies for newer versions', () async {
    final store = InMemorySettingsStore();
    final release104 = AppReleaseInfo(
      version: '1.0.4',
      tagName: 'v1.0.4',
      releaseNotes: '### Added\n- New skip action.',
      downloadUrl: fakeUpdateRelease.downloadUrl,
      assetName: 'Sona-Setup-1.0.4.exe',
      assetSizeBytes: 4,
      publishedAt: DateTime.utc(2026, 12, 23),
    );
    final release105 = AppReleaseInfo(
      version: '1.0.5',
      tagName: 'v1.0.5',
      releaseNotes: '### Added\n- Next release.',
      downloadUrl: fakeUpdateRelease.downloadUrl,
      assetName: 'Sona-Setup-1.0.5.exe',
      assetSizeBytes: 4,
      publishedAt: DateTime.utc(2026, 12, 24),
    );

    var serverRelease = release104;
    final service = FakeUpdateService()..onCheck = () async => serverRelease;

    final firstRun = UpdateState(
      service,
      currentVersion: '1.0.3',
      settingsStore: store,
    );
    addTearDown(firstRun.dispose);

    await firstRun.checkForUpdates(silent: true);
    expect(firstRun.status, UpdateStatus.available);
    expect(firstRun.isSkippedVersion, isFalse);
    expect(firstRun.dismissedBanner, isFalse);

    await firstRun.skipCurrentVersion();
    expect(firstRun.skippedVersion, '1.0.4');
    expect(firstRun.isSkippedVersion, isTrue);
    expect(firstRun.dismissedBanner, isTrue);
    final persisted = await store.readAll();
    expect(persisted[UpdateState.skippedVersionStorageKey], '1.0.4');

    // Simulated app restart while server still advertises v1.0.4.
    final restarted = UpdateState(
      service,
      currentVersion: '1.0.3',
      settingsStore: store,
    );
    addTearDown(restarted.dispose);
    await restarted.checkForUpdates(silent: true);
    expect(restarted.status, UpdateStatus.available);
    expect(restarted.skippedVersion, '1.0.4');
    expect(restarted.isSkippedVersion, isTrue);
    expect(restarted.dismissedBanner, isTrue);

    // Next release v1.0.5 must notify again normally.
    serverRelease = release105;
    await restarted.checkForUpdates(silent: true);
    expect(restarted.status, UpdateStatus.available);
    expect(restarted.availableRelease?.version, '1.0.5');
    expect(restarted.isSkippedVersion, isFalse);
    expect(restarted.dismissedBanner, isFalse);
  });

  test('UpdateManifest.tryParse validates schema, hashes, and safe paths', () {
    final validSha = 'a' * 64;
    final validJson = {
      'schemaVersion': 1,
      'version': '1.0.4',
      'runtimeFiles': {
        'flutter_windows.dll': {'sha256': validSha, 'size': 1024},
      },
      'patchFiles': {
        'Sona.exe': {'sha256': validSha, 'size': 512},
        'data/app.so': {'sha256': validSha, 'size': 2048},
      },
      'patchAsset': {
        'name': 'Sona-AppPatch-1.0.4.zip',
        'sha256': validSha,
        'size': 256,
      },
      'fullInstallerAsset': {
        'name': 'Sona-Setup-1.0.4.exe',
        'sha256': validSha,
        'size': 4096,
      },
    };

    final parsed = UpdateManifest.tryParse(validJson);
    expect(parsed, isNotNull);
    expect(parsed!.schemaVersion, 1);
    expect(parsed.version, '1.0.4');
    expect(parsed.runtimeFiles.keys, ['flutter_windows.dll']);
    expect(parsed.patchFiles.keys, containsAll(['Sona.exe', 'data/app.so']));

    expect(UpdateManifest.tryParse({...validJson, 'schemaVersion': 2}), isNull);
    expect(
      UpdateManifest.tryParse({
        ...validJson,
        'patchFiles': {
          'Sona.exe': {'sha256': validSha, 'size': 512},
        },
      }),
      isNull,
    );
    expect(
      UpdateManifest.tryParse({
        ...validJson,
        'runtimeFiles': {
          '../escape.dll': {'sha256': validSha, 'size': 1024},
        },
      }),
      isNull,
    );
    expect(
      UpdateManifest.tryParse({
        ...validJson,
        'runtimeFiles': {
          'flutter_windows.dll': {'sha256': 'not-a-hash', 'size': 1024},
        },
      }),
      isNull,
    );
  });

  test('extractZipBytesSecure extracts Store and Deflate entries and rejects Zip-Slip & bad CRC', () async {
    final temp = await Directory.systemTemp.createTemp('sona-zip-test-');
    addTearDown(() => temp.delete(recursive: true));

    final helloBytes = utf8.encode('hello from store');
    final deflateBytes = utf8.encode('repeated payload ' * 64);
    final archive = _buildTestZip({
      'Sona.exe': (bytes: helloBytes, deflate: false),
      'data/flutter_assets/test.txt': (bytes: deflateBytes, deflate: true),
    });

    final outDir = Directory(p.join(temp.path, 'ok'));
    final extracted = await extractZipBytesSecure(archive, outDir);
    expect(extracted, ['Sona.exe', 'data/flutter_assets/test.txt']);
    expect(
      await File(p.join(outDir.path, 'Sona.exe')).readAsBytes(),
      helloBytes,
    );
    expect(
      await File(p.join(outDir.path, 'data', 'flutter_assets', 'test.txt'))
          .readAsBytes(),
      deflateBytes,
    );

    final evilZip = _buildTestZip({
      '../evil.txt': (bytes: utf8.encode('bad'), deflate: false),
    });
    await expectLater(
      extractZipBytesSecure(evilZip, Directory(p.join(temp.path, 'evil'))),
      throwsA(isA<ZipExtractException>()),
    );

    final badCrc = Uint8List.fromList(archive);
    final marker = utf8.encode('hello from store');
    for (var i = 0; i <= badCrc.length - marker.length; i++) {
      var match = true;
      for (var j = 0; j < marker.length; j++) {
        if (badCrc[i + j] != marker[j]) {
          match = false;
          break;
        }
      }
      if (match) {
        badCrc[i] ^= 0xFF;
        break;
      }
    }
    await expectLater(
      extractZipBytesSecure(badCrc, Directory(p.join(temp.path, 'badcrc'))),
      throwsA(isA<ZipExtractException>()),
    );
  });

  test('Hybrid patch eligibility enables fast patch when runtimes match and falls back on DLL change, read-only dir, or missing updater', () async {
    final temp = await Directory.systemTemp.createTemp('sona-hybrid-elig-');
    addTearDown(() => temp.delete(recursive: true));

    final installDir = await Directory(p.join(temp.path, 'install'))
        .create(recursive: true);
    final dataDir = await Directory(p.join(installDir.path, 'data'))
        .create(recursive: true);

    final fakeExe = Uint8List.fromList([0x4D, 0x5A, ...List.filled(64, 1)]);
    final fakeUpdater = Uint8List.fromList([0x4D, 0x5A, ...List.filled(64, 2)]);
    final flutterDll = Uint8List.fromList(utf8.encode('flutter-dll-v1'));
    final mpvDll = Uint8List.fromList(utf8.encode('libmpv-dll-v1'));
    final icuDat = Uint8List.fromList(utf8.encode('icudtl-v1'));
    final oldAppSo = Uint8List.fromList(utf8.encode('app-so-v1'));

    await File(p.join(installDir.path, 'Sona.exe')).writeAsBytes(fakeExe);
    await File(p.join(installDir.path, 'sona_updater.exe'))
        .writeAsBytes(fakeUpdater);
    await File(p.join(installDir.path, 'flutter_windows.dll'))
        .writeAsBytes(flutterDll);
    await File(p.join(installDir.path, 'libmpv-2.dll')).writeAsBytes(mpvDll);
    await File(p.join(dataDir.path, 'icudtl.dat')).writeAsBytes(icuDat);
    await File(p.join(dataDir.path, 'app.so')).writeAsBytes(oldAppSo);

    final newExe = Uint8List.fromList([0x4D, 0x5A, ...List.filled(64, 9)]);
    final newAppSo = Uint8List.fromList(utf8.encode('app-so-v2-faster'));
    final newAsset = Uint8List.fromList(utf8.encode('asset-v2'));
    final patchZipBytes = _buildTestZip({
      'Sona.exe': (bytes: newExe, deflate: true),
      'data/app.so': (bytes: newAppSo, deflate: true),
      'data/flutter_assets/asset.txt': (bytes: newAsset, deflate: true),
    });
    final patchZipSha = sha256.convert(patchZipBytes).toString();
    final fullSetupSha = sha256.convert(fakeExe).toString();

    final manifestJson = jsonEncode({
      'schemaVersion': 1,
      'version': '1.0.4',
      'runtimeFiles': {
        'flutter_windows.dll': {
          'sha256': sha256.convert(flutterDll).toString(),
          'size': flutterDll.length,
        },
        'libmpv-2.dll': {
          'sha256': sha256.convert(mpvDll).toString(),
          'size': mpvDll.length,
        },
        'data/icudtl.dat': {
          'sha256': sha256.convert(icuDat).toString(),
          'size': icuDat.length,
        },
      },
      'patchFiles': {
        'Sona.exe': {
          'sha256': sha256.convert(newExe).toString(),
          'size': newExe.length,
        },
        'data/app.so': {
          'sha256': sha256.convert(newAppSo).toString(),
          'size': newAppSo.length,
        },
        'data/flutter_assets/asset.txt': {
          'sha256': sha256.convert(newAsset).toString(),
          'size': newAsset.length,
        },
      },
      'patchAsset': {
        'name': 'Sona-AppPatch-1.0.4.zip',
        'sha256': patchZipSha,
        'size': patchZipBytes.length,
      },
      'fullInstallerAsset': {
        'name': 'Sona-Setup-1.0.4.exe',
        'sha256': fullSetupSha,
        'size': fakeExe.length,
      },
    });
    final manifestBytes = utf8.encode(manifestJson);

    MockClient makeClient() => MockClient.streaming((request, _) async {
      if (request.url.host == 'api.github.com') {
        final payload = utf8.encode(
          jsonEncode({
            'tag_name': 'v1.0.4',
            'body': '### Added\n- Fast patch.',
            'published_at': '2026-12-23T12:00:00Z',
            'assets': [
              {
                'name': 'Sona-Setup-1.0.4.exe',
                'size': fakeExe.length,
                'digest': 'sha256:$fullSetupSha',
                'browser_download_url': 'https://github.com/sona/releases/releases/download/v1.0.4/Sona-Setup-1.0.4.exe',
              },
              {
                'name': 'Sona-AppPatch-1.0.4.zip',
                'size': patchZipBytes.length,
                'digest': 'sha256:$patchZipSha',
                'browser_download_url': 'https://github.com/sona/releases/releases/download/v1.0.4/Sona-AppPatch-1.0.4.zip',
              },
              {
                'name': 'Sona-Manifest-1.0.4.json',
                'size': manifestBytes.length,
                'browser_download_url': 'https://github.com/sona/releases/releases/download/v1.0.4/Sona-Manifest-1.0.4.json',
              },
            ],
          }),
        );
        return http.StreamedResponse(Stream.value(payload), 200);
      }
      if (request.url.path.endsWith('Sona-Manifest-1.0.4.json')) {
        return http.StreamedResponse(Stream.value(manifestBytes), 200);
      }
      if (request.url.path.endsWith('Sona-AppPatch-1.0.4.zip')) {
        return http.StreamedResponse(Stream.value(patchZipBytes), 200);
      }
      return http.StreamedResponse(const Stream.empty(), 404);
    });

    final client1 = makeClient();
    addTearDown(client1.close);
    String? spawnedExe;
    List<String>? spawnedArgs;
    int? exitCode;
    final stagingTemp = await Directory(p.join(temp.path, 'temp'))
        .create(recursive: true);

    final service1 = GitHubUpdateService(
      client: client1,
      repo: 'sona/releases',
      tempDirectory: stagingTemp,
      installDirectory: installDir,
      executablePath: p.join(installDir.path, 'Sona.exe'),
      currentPid: 4242,
      minInstallerBytes: 4,
      minUpdaterBytes: 16,
      postLaunchDelay: Duration.zero,
      startProcess: (exe, args, {mode = ProcessStartMode.detached}) async {
        spawnedExe = exe;
        spawnedArgs = args;
        return _FakeProcess();
      },
      exitProcess: (code) => exitCode = code,
    );

    final eligibleRelease = (await service1.checkLatestRelease(
      currentVersion: '1.0.3',
    ))!;
    expect(eligibleRelease.patchEligible, isTrue);
    expect(eligibleRelease.preferredMode, UpdateDeliveryMode.fastPatch);
    expect(eligibleRelease.effectiveDownloadBytes, patchZipBytes.length);

    final progressEvents = <double>[];
    final prepared = await service1.downloadAndStagePatch(
      eligibleRelease,
      onProgress: progressEvents.add,
    );
    expect(progressEvents.first, 0);
    expect(progressEvents.last, 1);
    expect(await prepared.manifestFile.exists(), isTrue);
    expect(
      await File(p.join(prepared.stagingDir.path, 'Sona.exe')).readAsBytes(),
      newExe,
    );
    if (Platform.isWindows) {
      await service1.launchPatchUpdaterAndExit(prepared);
      expect(spawnedExe, isNotNull);
      expect(p.basename(spawnedExe!), 'sona_updater_1.0.4.exe');
      expect(p.isWithin(stagingTemp.path, spawnedExe!), isTrue);
      expect(spawnedArgs, [
        '--pid',
        '4242',
        '--install-dir',
        installDir.path,
        '--staging-dir',
        prepared.stagingDir.path,
        '--manifest',
        prepared.manifestFile.path,
        '--relaunch',
        p.join(installDir.path, 'Sona.exe'),
        '--version',
        '1.0.4',
      ]);
      expect(exitCode, 0);
    }

    // Non-writable install dir (e.g. Program Files) -> full installer fallback.
    final serviceReadOnly = GitHubUpdateService(
      client: client1,
      repo: 'sona/releases',
      tempDirectory: stagingTemp,
      installDirectory: installDir,
      minUpdaterBytes: 16,
      canWriteInstallDir: (_) async => false,
    );
    final readOnlyRelease = (await serviceReadOnly.checkLatestRelease(
      currentVersion: '1.0.3',
    ))!;
    expect(readOnlyRelease.patchEligible, isFalse);
    expect(readOnlyRelease.preferredMode, UpdateDeliveryMode.fullInstaller);
    expect(readOnlyRelease.patchIneligibleReason, 'install_dir_not_writable');

    // Native DLL hash changed -> full installer fallback.
    await File(p.join(installDir.path, 'libmpv-2.dll'))
        .writeAsBytes(utf8.encode('libmpv-dll-v2'));
    final dllChangedRelease = (await service1.checkLatestRelease(
      currentVersion: '1.0.3',
    ))!;
    expect(dllChangedRelease.patchEligible, isFalse);
    expect(dllChangedRelease.preferredMode, UpdateDeliveryMode.fullInstaller);
    expect(
      dllChangedRelease.patchIneligibleReason,
      'runtime_file_hash_mismatch:libmpv-2.dll',
    );

    // Missing sona_updater.exe -> full installer fallback.
    await File(p.join(installDir.path, 'libmpv-2.dll')).writeAsBytes(mpvDll);
    await File(p.join(installDir.path, 'sona_updater.exe')).delete();
    final noUpdaterRelease = (await service1.checkLatestRelease(
      currentVersion: '1.0.3',
    ))!;
    expect(noUpdaterRelease.patchEligible, isFalse);
    expect(noUpdaterRelease.patchIneligibleReason, 'updater_helper_missing');
  });

  test('UpdateState uses fast patch when eligible, falls back cleanly on patch failure, and handles launch flags', () async {
    final validSha = 'b' * 64;
    final manifest = UpdateManifest(
      schemaVersion: 1,
      version: '1.0.4',
      runtimeFiles: {
        'flutter_windows.dll': UpdateFileEntry(sha256: validSha, size: 100),
      },
      patchFiles: {
        'Sona.exe': UpdateFileEntry(sha256: validSha, size: 100),
        'data/app.so': UpdateFileEntry(sha256: validSha, size: 100),
      },
      patchAsset: UpdateAssetRef(
        name: 'Sona-AppPatch-1.0.4.zip',
        sha256: validSha,
        size: 6 * 1024 * 1024,
      ),
      fullInstallerAsset: UpdateAssetRef(
        name: 'Sona-Setup-1.0.4.exe',
        sha256: validSha,
        size: 40 * 1024 * 1024,
      ),
    );
    final patchRelease = AppReleaseInfo(
      version: '1.0.4',
      tagName: 'v1.0.4',
      releaseNotes: '### Added\n- Fast patch.',
      downloadUrl: fakeUpdateRelease.downloadUrl,
      assetName: 'Sona-Setup-1.0.4.exe',
      assetSizeBytes: 40 * 1024 * 1024,
      publishedAt: DateTime.utc(2026, 12, 23),
      patchDownloadUrl: Uri.parse(
        'https://github.com/sona/releases/releases/download/v1.0.4/Sona-AppPatch-1.0.4.zip',
      ),
      patchAssetName: 'Sona-AppPatch-1.0.4.zip',
      patchAssetSizeBytes: 6 * 1024 * 1024,
      manifest: manifest,
      patchEligible: true,
    );

    final service = FakeUpdateService()..onCheck = () async => patchRelease;
    var flushed = false;
    final state1 = UpdateState(
      service,
      currentVersion: '1.0.3',
      beforePatchFlush: () async => flushed = true,
    );
    addTearDown(state1.dispose);
    await state1.checkForUpdates();
    expect(state1.isPatchEligible, isTrue);
    await state1.downloadAndInstall();
    expect(flushed, isTrue);
    expect(service.patchDownloads, 1);
    expect(service.fullDownloads, 0);
    expect(service.launchedPatch, isNotNull);
    expect(service.launchedInstaller, isNull);

    final fallbackService = FakeUpdateService();
    fallbackService.onCheck = () async => patchRelease;
    fallbackService.onDownloadPatch = (_) async =>
        throw const HttpException('patch checksum failed');
    final state2 = UpdateState(fallbackService, currentVersion: '1.0.3');
    addTearDown(state2.dispose);
    await state2.checkForUpdates();
    await state2.downloadAndInstall();
    expect(fallbackService.patchDownloads, 1);
    expect(fallbackService.fullDownloads, 1);
    expect(fallbackService.launchedInstaller, isNotNull);
    expect(state2.status, UpdateStatus.installing);
    expect(state2.isUsingFastPatch, isFalse);

    final retryService = FakeUpdateService()
      ..onCheck = () async => patchRelease;
    final state3 = UpdateState(
      retryService,
      currentVersion: '1.0.3',
      initialLaunchArgs: const ['--update-patch-failed'],
    );
    addTearDown(state3.dispose);
    expect(state3.patchFailedNotice, isTrue);
    await state3.retryWithFullInstaller();
    expect(state3.patchFailedNotice, isFalse);
    expect(retryService.patchDownloads, 0);
    expect(retryService.fullDownloads, 1);
    expect(retryService.launchedInstaller, isNotNull);

    final state4 = UpdateState(
      retryService,
      currentVersion: '1.0.4',
      initialLaunchArgs: const ['--updated-to=1.0.4'],
    );
    addTearDown(state4.dispose);
    expect(state4.consumeUpdatedToVersionNotice(), '1.0.4');
    expect(state4.consumeUpdatedToVersionNotice(), isNull);
  });
}

Uint8List _buildTestZip(
  Map<String, ({List<int> bytes, bool deflate})> entries,
) {
  final out = BytesBuilder();
  final central = BytesBuilder();
  var entryCount = 0;

  void writeU16(BytesBuilder b, int v) => b.add([v & 0xFF, (v >> 8) & 0xFF]);
  void writeU32(BytesBuilder b, int v) =>
      b.add([v & 0xFF, (v >> 8) & 0xFF, (v >> 16) & 0xFF, (v >> 24) & 0xFF]);

  for (final e in entries.entries) {
    final nameBytes = utf8.encode(e.key);
    final raw = e.value.bytes;
    final method = e.value.deflate ? 8 : 0;
    final payload = e.value.deflate ? ZLibEncoder(raw: true).convert(raw) : raw;
    final crc = computeCrc32(raw);
    final localOffset = out.length;

    writeU32(out, 0x04034b50);
    writeU16(out, 20);
    writeU16(out, 0);
    writeU16(out, method);
    writeU16(out, 0);
    writeU16(out, 0);
    writeU32(out, crc);
    writeU32(out, payload.length);
    writeU32(out, raw.length);
    writeU16(out, nameBytes.length);
    writeU16(out, 0);
    out.add(nameBytes);
    out.add(payload);

    writeU32(central, 0x02014b50);
    writeU16(central, 20);
    writeU16(central, 20);
    writeU16(central, 0);
    writeU16(central, method);
    writeU16(central, 0);
    writeU16(central, 0);
    writeU32(central, crc);
    writeU32(central, payload.length);
    writeU32(central, raw.length);
    writeU16(central, nameBytes.length);
    writeU16(central, 0);
    writeU16(central, 0);
    writeU16(central, 0);
    writeU16(central, 0);
    writeU32(central, 0);
    writeU32(central, localOffset);
    central.add(nameBytes);
    entryCount++;
  }

  final cdOffset = out.length;
  final cdBytes = central.toBytes();
  out.add(cdBytes);

  writeU32(out, 0x06054b50);
  writeU16(out, 0);
  writeU16(out, 0);
  writeU16(out, entryCount);
  writeU16(out, entryCount);
  writeU32(out, cdBytes.length);
  writeU32(out, cdOffset);
  writeU16(out, 0);
  return out.toBytes();
}

final class _FakeProcess implements Process {
  @override
  Future<int> get exitCode => Future<int>.value(0);
  @override
  bool kill([ProcessSignal signal = ProcessSignal.sigterm]) => true;
  @override
  int get pid => 12345;
  @override
  Stream<List<int>> get stderr => const Stream.empty();
  @override
  IOSink get stdin => throw UnimplementedError();
  @override
  Stream<List<int>> get stdout => const Stream.empty();
}
