import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:path/path.dart' as p;

void main() {
  test('Custom .NET installer supports unattended WinGet silent switches and QuietUninstallString', () {
    final programCs = File(p.join('installer', 'sona_installer', 'Program.cs'))
        .readAsStringSync();
    final engineCs = File(
      p.join('installer', 'sona_installer', 'InstallerEngine.cs'),
    ).readAsStringSync();

    // Unattended silent switches recognized.
    expect(programCs, contains('"--silent"'));
    expect(programCs, contains('"/S"'));
    expect(programCs, contains('"/SILENT"'));
    expect(programCs, contains('"/VERYSILENT"'));
    // Silent mode suppresses blocking error MessageBox and avoids unrequested relaunch.
    expect(programCs, contains('if (!finishUninstall && !silent)'));
    expect(programCs, contains('var shouldRelaunch = restartApps;'));
    // QuietUninstallString registered for silent `winget uninstall`.
    expect(engineCs, contains('"QuietUninstallString"'));
    expect(engineCs, contains('--uninstall --silent'));
  });

  test('release.ps1 -DryRun generates valid WinGet multi-file manifests matching schema 1.9.0', () async {
    if (!Platform.isWindows) return;

    const testVersion = '1.0.99';
    final result = await Process.run('powershell', [
      '-NoProfile',
      '-ExecutionPolicy',
      'Bypass',
      '-File',
      p.join('scripts', 'release.ps1'),
      '-Version',
      testVersion,
      '-DryRun',
    ]);
    expect(
      result.exitCode,
      0,
      reason: 'release.ps1 -DryRun failed:\n${result.stdout}\n${result.stderr}',
    );

    final manifestDir = Directory(
      p.join(
        'dist',
        'winget',
        'manifests',
        'i',
        'icbelle',
        'Sona',
        testVersion,
      ),
    );
    addTearDown(() {
      if (manifestDir.existsSync()) {
        manifestDir.deleteSync(recursive: true);
      }
      final patchZip = File(p.join('dist', 'Sona-AppPatch-$testVersion.zip'));
      final patchSha = File(
        p.join('dist', 'Sona-AppPatch-$testVersion.zip.sha256'),
      );
      final manifestJson = File(
        p.join('dist', 'Sona-Manifest-$testVersion.json'),
      );
      for (final f in [patchZip, patchSha, manifestJson]) {
        if (f.existsSync()) f.deleteSync();
      }
    });

    expect(manifestDir.existsSync(), isTrue);
    final versionYaml = File(p.join(manifestDir.path, 'icbelle.Sona.yaml'))
        .readAsStringSync();
    final installerYaml = File(
      p.join(manifestDir.path, 'icbelle.Sona.installer.yaml'),
    ).readAsStringSync();
    final localeYaml = File(
      p.join(manifestDir.path, 'icbelle.Sona.locale.en-US.yaml'),
    ).readAsStringSync();

    // Version manifest checks
    expect(versionYaml, contains('PackageIdentifier: icbelle.Sona'));
    expect(versionYaml, contains('PackageVersion: $testVersion'));
    expect(versionYaml, contains('DefaultLocale: en-US'));
    expect(versionYaml, contains('ManifestType: version'));
    expect(versionYaml, contains('ManifestVersion: 1.9.0'));

    // Installer manifest checks
    expect(installerYaml, contains('PackageIdentifier: icbelle.Sona'));
    expect(installerYaml, contains('PackageVersion: $testVersion'));
    expect(installerYaml, contains('InstallerType: exe'));
    expect(installerYaml, contains('Scope: user'));
    expect(installerYaml, contains('UpgradeBehavior: install'));
    expect(installerYaml, contains('Silent: /VERYSILENT /CLOSEAPPLICATIONS'));
    expect(
      installerYaml,
      contains(
        'InstallerUrl: https://github.com/icbelle/sona/releases/download/v$testVersion/Sona-Setup-$testVersion.exe',
      ),
    );
    expect(
      RegExp(r'InstallerSha256:\s+[0-9A-F]{64}').hasMatch(installerYaml),
      isTrue,
    );
    expect(installerYaml, contains('ManifestType: installer'));

    // Locale manifest checks
    expect(localeYaml, contains('PackageIdentifier: icbelle.Sona'));
    expect(localeYaml, contains('Publisher: icbelle'));
    expect(localeYaml, contains('PackageName: Sona'));
    expect(localeYaml, contains('License: GPL-3.0-only'));
    expect(
      localeYaml,
      contains(
        'ReleaseNotesUrl: https://github.com/icbelle/sona/releases/tag/v$testVersion',
      ),
    );
    expect(localeYaml, contains('ManifestType: defaultLocale'));
  });
}
