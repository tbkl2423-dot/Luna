import 'dart:io';

import 'package:ytmusic_client/core/update/update_models.dart';
import 'package:ytmusic_client/core/update/update_service.dart';

final fakeUpdateRelease = AppReleaseInfo(
  version: '1.0.1',
  tagName: 'v1.0.1',
  releaseNotes: '## Improvements\n- **Performance** settings are now unified.',
  downloadUrl: Uri.parse(
    'https://github.com/sona/releases/releases/download/v1.0.1/Sona-Setup-1.0.1.exe',
  ),
  assetName: 'Sona-Setup-1.0.1.exe',
  assetSizeBytes: 4,
  publishedAt: DateTime.utc(2026, 12, 11),
);

final class FakeUpdateService implements UpdateService {
  Future<AppReleaseInfo?> Function()? onCheck;
  Future<File> Function(void Function(double))? onDownload;
  Future<PreparedPatchUpdate> Function(void Function(double))? onDownloadPatch;
  Future<void> Function(PreparedPatchUpdate)? onLaunchPatch;
  File? launchedInstaller;
  PreparedPatchUpdate? launchedPatch;
  int checks = 0;
  int fullDownloads = 0;
  int patchDownloads = 0;

  @override
  Future<AppReleaseInfo?> checkLatestRelease({
    required String currentVersion,
  }) async {
    checks++;
    return onCheck == null ? fakeUpdateRelease : await onCheck!();
  }

  @override
  Future<File> downloadInstaller(
    AppReleaseInfo release, {
    required void Function(double progress) onProgress,
  }) async {
    fullDownloads++;
    return onDownload == null
        ? File(release.assetName)
        : await onDownload!(onProgress);
  }

  @override
  Future<void> launchInstallerAndExit(File installerFile) async {
    launchedInstaller = installerFile;
  }

  @override
  Future<PreparedPatchUpdate> downloadAndStagePatch(
    AppReleaseInfo release, {
    required void Function(double progress) onProgress,
  }) async {
    patchDownloads++;
    if (onDownloadPatch != null) {
      return await onDownloadPatch!(onProgress);
    }
    return PreparedPatchUpdate(
      stagingDir: Directory.systemTemp,
      manifestFile: File('manifest.json'),
      installDir: Directory.systemTemp,
      updaterBinary: File('sona_updater.exe'),
      relaunchExePath: 'Sona.exe',
      version: release.version,
    );
  }

  @override
  Future<void> launchPatchUpdaterAndExit(PreparedPatchUpdate patch) async {
    launchedPatch = patch;
    if (onLaunchPatch != null) {
      await onLaunchPatch!(patch);
    }
  }
}
