import 'dart:convert';
import 'dart:io';

import 'package:crypto/crypto.dart';
import 'package:http/http.dart' as http;
import 'package:path/path.dart' as p;

import 'update_models.dart';
import 'zip_extractor.dart';

abstract interface class UpdateService {
  Future<AppReleaseInfo?> checkLatestRelease({required String currentVersion});
  Future<File> downloadInstaller(
    AppReleaseInfo release, {
    required void Function(double progress) onProgress,
  });
  Future<void> launchInstallerAndExit(File installerFile);
  Future<PreparedPatchUpdate> downloadAndStagePatch(
    AppReleaseInfo release, {
    required void Function(double progress) onProgress,
  });
  Future<void> launchPatchUpdaterAndExit(PreparedPatchUpdate patch);
}

final class UpdateCheckException implements Exception {
  const UpdateCheckException(this.message, {this.repositoryMissing = false});

  final String message;
  final bool repositoryMissing;

  @override
  String toString() => message;
}

final class GitHubUpdateService implements UpdateService {
  GitHubUpdateService({
    required this._client,
    required this.repo,
    Directory? tempDirectory,
    Directory? installDirectory,
    String? executablePath,
    int? currentPid,
    this._beforeExit,
    this.minInstallerBytes = defaultMinInstallerBytes,
    this.minUpdaterBytes = defaultMinUpdaterBytes,
    this.postLaunchDelay = defaultPostLaunchDelay,
    Future<bool> Function(Directory installDir)? canWriteInstallDir,
    Future<Process> Function(
      String executable,
      List<String> arguments, {
      ProcessStartMode mode,
    })?
    startProcess,
    void Function(int code)? exitProcess,
  }) : _tempDirectory = tempDirectory ?? Directory.systemTemp,
       _installDirectory =
           installDirectory ?? File(Platform.resolvedExecutable).parent,
       _executablePath = executablePath ?? Platform.resolvedExecutable,
       _currentPid = currentPid ?? pid,
       _canWriteInstallDir = canWriteInstallDir ?? probeDirectoryWritable,
       _startProcess = startProcess ?? _defaultStartProcess,
       _exitProcess = exitProcess ?? exit;

  static const int defaultMinInstallerBytes = 1024 * 1024;
  static const int defaultMinUpdaterBytes = 16 * 1024;
  static const int maxManifestBytes = 2 * 1024 * 1024;
  static const String updaterExeName = 'sona_updater.exe';
  static const Duration defaultPostLaunchDelay = Duration(milliseconds: 250);
  static const List<String> installerLaunchArgs = [
    '--update',
    '/CLOSEAPPLICATIONS',
    '/RESTARTAPPLICATIONS',
    '/SONAUPDATE=1',
  ];

  static const _requestTimeout = Duration(seconds: 8);
  static const _downloadTimeout = Duration(seconds: 30);
  static final _repoPattern = RegExp(r'^[A-Za-z0-9-]+/[A-Za-z0-9_.-]+$');
  static final _exePattern = RegExp(
    r'^[A-Za-z0-9_-][A-Za-z0-9_.+-]*\.exe$',
    caseSensitive: false,
  );
  static final _zipPattern = RegExp(
    r'^[A-Za-z0-9_-][A-Za-z0-9_.+-]*\.zip$',
    caseSensitive: false,
  );
  static final _jsonPattern = RegExp(
    r'^[A-Za-z0-9_-][A-Za-z0-9_.+-]*\.json$',
    caseSensitive: false,
  );
  static final _sha256Pattern = RegExp(
    r'^sha256:([a-f0-9]{64})$',
    caseSensitive: false,
  );

  final http.Client _client;
  final Directory _tempDirectory;
  final Directory _installDirectory;
  final String _executablePath;
  final int _currentPid;
  final Future<void> Function()? _beforeExit;
  final int minInstallerBytes;
  final int minUpdaterBytes;
  final Duration postLaunchDelay;
  final Future<bool> Function(Directory installDir) _canWriteInstallDir;
  final Future<Process> Function(
    String executable,
    List<String> arguments, {
    ProcessStartMode mode,
  })
  _startProcess;
  final void Function(int code) _exitProcess;
  final String repo;

  static Future<Process> _defaultStartProcess(
    String executable,
    List<String> arguments, {
    ProcessStartMode mode = ProcessStartMode.detached,
  }) => Process.start(executable, arguments, mode: mode);

  /// Verifies the downloaded executable exists, meets the minimum binary size,
  /// and starts with the Windows PE `MZ` magic bytes (rejecting HTML error pages).
  static Future<void> validateInstallerFile(
    File file, {
    int minBytes = defaultMinInstallerBytes,
  }) async {
    if (!await file.exists()) {
      throw const HttpException('Installer file does not exist.');
    }
    final length = await file.length();
    if (length < minBytes) {
      throw HttpException(
        'Installer file is unexpectedly small ($length bytes; expected at least $minBytes bytes).',
      );
    }
    final raf = await file.open(mode: FileMode.read);
    try {
      final header = await raf.read(2);
      if (header.length < 2 || header[0] != 0x4D || header[1] != 0x5A) {
        throw const HttpException(
          'Downloaded installer is not a valid Windows executable (missing MZ header).',
        );
      }
    } finally {
      await raf.close();
    }
  }

  /// Non-destructive write-permission probe for [installDir] (and `data/` if
  /// present). Rejects protected directories such as `Program Files` when
  /// running without elevation.
  static Future<bool> probeDirectoryWritable(Directory installDir) async {
    if (!await installDir.exists()) return false;
    final targets = <Directory>[installDir];
    final dataDir = Directory(p.join(installDir.path, 'data'));
    if (await dataDir.exists()) {
      targets.add(dataDir);
    }
    for (final dir in targets) {
      final probe = File(
        p.join(
          dir.path,
          '.sona_write_probe_${pid}_${DateTime.now().microsecondsSinceEpoch}.tmp',
        ),
      );
      try {
        await probe.writeAsBytes(const [0x53], flush: true);
      } on FileSystemException {
        return false;
      } finally {
        try {
          if (await probe.exists()) await probe.delete();
        } on FileSystemException {
          // Best-effort cleanup.
        }
      }
    }
    return true;
  }

  /// Evaluates whether [manifest] can be safely applied as a fast patch to
  /// [installDir], verifying schema version, release asset consistency, helper
  /// updater presence, write permissions, and exact SHA-256 hashes of every
  /// declared runtime file.
  static Future<PatchEligibilityResult> evaluatePatchEligibility({
    required UpdateManifest manifest,
    required String releaseVersion,
    required String? fullInstallerAssetName,
    required String? patchAssetName,
    required int? patchAssetSizeBytes,
    required Directory installDir,
    int minUpdaterBytes = defaultMinUpdaterBytes,
    Future<bool> Function(Directory)? canWriteInstallDir,
  }) async {
    if (manifest.schemaVersion != UpdateManifest.supportedSchemaVersion) {
      return const PatchEligibilityResult.ineligible(
        'unsupported_schema_version',
      );
    }
    final normalizedRelease = releaseVersion.trim().replaceFirst(
      RegExp(r'^[vV]'),
      '',
    );
    if (manifest.version.toLowerCase() != normalizedRelease.toLowerCase()) {
      return const PatchEligibilityResult.ineligible(
        'manifest_version_mismatch',
      );
    }
    if (patchAssetName == null ||
        manifest.patchAsset.name.toLowerCase() !=
            patchAssetName.toLowerCase() ||
        (patchAssetSizeBytes != null &&
            manifest.patchAsset.size != patchAssetSizeBytes)) {
      return const PatchEligibilityResult.ineligible('patch_asset_mismatch');
    }
    if (fullInstallerAssetName == null ||
        manifest.fullInstallerAsset.name.toLowerCase() !=
            fullInstallerAssetName.toLowerCase()) {
      return const PatchEligibilityResult.ineligible(
        'full_installer_asset_mismatch',
      );
    }

    final updaterFile = File(p.join(installDir.path, updaterExeName));
    try {
      await validateInstallerFile(updaterFile, minBytes: minUpdaterBytes);
    } on Object {
      return const PatchEligibilityResult.ineligible('updater_helper_missing');
    }

    final writeCheck = canWriteInstallDir ?? probeDirectoryWritable;
    if (!await writeCheck(installDir)) {
      return const PatchEligibilityResult.ineligible(
        'install_dir_not_writable',
      );
    }

    for (final entry in manifest.runtimeFiles.entries) {
      final relPath = entry.key;
      final expected = entry.value;
      final localFile = File(
        p.joinAll([installDir.path, ...relPath.split('/')]),
      );
      if (!await localFile.exists()) {
        return PatchEligibilityResult.ineligible(
          'runtime_file_missing:$relPath',
        );
      }
      final localSize = await localFile.length();
      if (localSize != expected.size) {
        return PatchEligibilityResult.ineligible(
          'runtime_file_size_mismatch:$relPath',
        );
      }
      final digest = (await sha256.bind(localFile.openRead()).first)
          .toString()
          .toLowerCase();
      if (digest != expected.sha256) {
        return PatchEligibilityResult.ineligible(
          'runtime_file_hash_mismatch:$relPath',
        );
      }
    }

    return const PatchEligibilityResult.eligible();
  }

  @override
  Future<AppReleaseInfo?> checkLatestRelease({
    required String currentVersion,
  }) async {
    if (!_repoPattern.hasMatch(repo)) {
      throw const UpdateCheckException(
        'No GitHub releases repository configured.',
        repositoryMissing: true,
      );
    }
    final response = await _client
        .get(
          Uri.https('api.github.com', '/repos/$repo/releases/latest'),
          headers: {
            'User-Agent': 'Sona-Desktop/$currentVersion',
            'Accept': 'application/vnd.github+json',
          },
        )
        .timeout(_requestTimeout);
    if (response.statusCode == 404) return null;
    if (response.statusCode != 200) {
      throw UpdateCheckException(
        'GitHub returned HTTP ${response.statusCode}.',
      );
    }

    final data = jsonDecode(utf8.decode(response.bodyBytes));
    if (data is! Map<String, dynamic>) {
      throw const UpdateCheckException('Invalid GitHub release response.');
    }
    final tag = data['tag_name'];
    final assets = data['assets'];
    if (tag is! String ||
        !isNewerVersion(tag, currentVersion) ||
        assets is! List) {
      return null;
    }
    final version = tag.trim().replaceFirst(RegExp(r'^[vV]'), '');
    final notes = data['body'];
    final published = data['published_at'];

    _ParsedAsset? preferredInstaller;
    _ParsedAsset? fallbackInstaller;
    _ParsedAsset? patchAsset;
    _ParsedAsset? manifestAsset;

    final expectedPatchName = 'sona-apppatch-$version.zip'.toLowerCase();
    final expectedManifestName = 'sona-manifest-$version.json'.toLowerCase();

    for (final asset in assets.whereType<Map<String, dynamic>>()) {
      final name = asset['name'];
      final size = asset['size'];
      final rawUrl = asset['browser_download_url'];
      if (name is! String || size is! int || size <= 0 || rawUrl is! String) {
        continue;
      }
      final url = Uri.tryParse(rawUrl);
      if (url == null || !_matchesReleaseUrl(url, tag, name)) continue;
      final digest = asset['digest'];
      final sha = digest is String
          ? _sha256Pattern.firstMatch(digest)?.group(1)?.toLowerCase()
          : null;
      final lower = name.toLowerCase();

      if (_exePattern.hasMatch(name)) {
        final parsed = _ParsedAsset(
          name: name,
          size: size,
          url: url,
          sha256: sha,
        );
        if (lower.startsWith('sona-setup-')) {
          preferredInstaller ??= parsed;
        } else {
          fallbackInstaller ??= parsed;
        }
      } else if (_zipPattern.hasMatch(name) && lower == expectedPatchName) {
        patchAsset ??= _ParsedAsset(
          name: name,
          size: size,
          url: url,
          sha256: sha,
        );
      } else if (_jsonPattern.hasMatch(name) && lower == expectedManifestName) {
        manifestAsset ??= _ParsedAsset(
          name: name,
          size: size,
          url: url,
          sha256: sha,
        );
      }
    }

    final installer = preferredInstaller ?? fallbackInstaller;
    if (installer == null) return null;

    UpdateManifest? manifest;
    var patchEligible = false;
    String? ineligibleReason;

    if (patchAsset != null && manifestAsset != null) {
      try {
        manifest = await _downloadManifest(manifestAsset);
        if (manifest == null) {
          ineligibleReason = 'manifest_invalid';
        } else {
          final eligibility = await evaluatePatchEligibility(
            manifest: manifest,
            releaseVersion: version,
            fullInstallerAssetName: installer.name,
            patchAssetName: patchAsset.name,
            patchAssetSizeBytes: patchAsset.size,
            installDir: _installDirectory,
            minUpdaterBytes: minUpdaterBytes,
            canWriteInstallDir: _canWriteInstallDir,
          );
          patchEligible = eligibility.eligible;
          ineligibleReason = eligibility.fallbackReason;
        }
      } on Object {
        // Any manifest fetch/parse/check error falls back silently to the full
        // installer without breaking update discovery.
        manifest = null;
        patchEligible = false;
        ineligibleReason = 'manifest_fetch_failed';
      }
    } else {
      ineligibleReason = 'patch_assets_missing';
    }

    return AppReleaseInfo(
      version: version,
      tagName: tag,
      releaseNotes: notes is String ? notes : '',
      downloadUrl: installer.url,
      assetName: installer.name,
      assetSizeBytes: installer.size,
      publishedAt: published is String ? DateTime.tryParse(published) : null,
      sha256Digest: installer.sha256,
      patchDownloadUrl: patchAsset?.url,
      patchAssetName: patchAsset?.name,
      patchAssetSizeBytes: patchAsset?.size,
      patchSha256Digest: patchAsset?.sha256,
      manifestDownloadUrl: manifestAsset?.url,
      manifestAssetName: manifestAsset?.name,
      manifestAssetSizeBytes: manifestAsset?.size,
      manifest: manifest,
      patchEligible: patchEligible,
      patchIneligibleReason: ineligibleReason,
    );
  }

  Future<UpdateManifest?> _downloadManifest(_ParsedAsset asset) async {
    if (asset.size > maxManifestBytes) return null;
    final response = await _getReleaseAsset(asset.url);
    final chunks = <int>[];
    await for (final chunk in response.stream.timeout(_downloadTimeout)) {
      chunks.addAll(chunk);
      if (chunks.length > maxManifestBytes) {
        throw const HttpException('Manifest exceeded maximum allowed size.');
      }
    }
    if (chunks.length != asset.size) {
      throw const HttpException('Manifest download was incomplete.');
    }
    if (asset.sha256 != null &&
        sha256.convert(chunks).toString().toLowerCase() != asset.sha256) {
      throw const HttpException('Manifest checksum mismatch.');
    }
    final decoded = jsonDecode(utf8.decode(chunks));
    return UpdateManifest.tryParse(decoded);
  }

  bool _matchesReleaseUrl(Uri url, String tag, String name) {
    if (!_repoPattern.hasMatch(repo) ||
        !_isHttps(url) ||
        url.host != 'github.com') {
      return false;
    }
    final segments = url.pathSegments;
    return segments.length == 6 &&
        '${segments[0]}/${segments[1]}'.toLowerCase() == repo.toLowerCase() &&
        segments[2] == 'releases' &&
        segments[3] == 'download' &&
        segments[4] == tag &&
        segments[5] == name;
  }

  static bool _isHttps(Uri url) =>
      url.scheme == 'https' && url.port == 443 && url.userInfo.isEmpty;

  Future<http.StreamedResponse> _getReleaseAsset(Uri initialUrl) async {
    var url = initialUrl;
    for (var hop = 0; hop < 5; hop++) {
      final request = http.Request('GET', url)..followRedirects = false;
      final response = await _client.send(request).timeout(_requestTimeout);
      if (response.statusCode == 200) return response;
      final location = response.headers['location'];
      await response.stream.listen(null).cancel();
      if (response.statusCode < 300 ||
          response.statusCode >= 400 ||
          location == null) {
        throw HttpException(
          'Release asset download returned HTTP ${response.statusCode}.',
        );
      }
      final next = url.resolve(location);
      if (!_isHttps(next) ||
          (next.host != 'release-assets.githubusercontent.com' &&
              next.host != 'objects.githubusercontent.com')) {
        throw const HttpException('Untrusted release asset redirect.');
      }
      url = next;
    }
    throw const HttpException('Too many release asset redirects.');
  }

  @override
  Future<File> downloadInstaller(
    AppReleaseInfo release, {
    required void Function(double progress) onProgress,
  }) async {
    if (!_exePattern.hasMatch(release.assetName) ||
        release.assetSizeBytes <= 0 ||
        !_matchesReleaseUrl(
          release.downloadUrl,
          release.tagName,
          release.assetName,
        )) {
      throw const HttpException('Invalid release installer.');
    }
    final root = await Directory(p.join(_tempDirectory.path, 'SonaUpdate'))
        .create(recursive: true);
    final staging = await root.createTemp('release-');
    final target = p.join(staging.path, release.assetName);
    final part = File('$target.part');
    try {
      onProgress(0);
      final response = await _getReleaseAsset(release.downloadUrl);
      final size = release.assetSizeBytes;
      var received = 0;
      final output = part.openWrite();
      try {
        await output.addStream(
          response.stream.timeout(_downloadTimeout).map((bytes) {
            received += bytes.length;
            if (received > size) {
              throw const HttpException('Installer exceeded its release size.');
            }
            if (received < size) onProgress(received / size);
            return bytes;
          }),
        );
      } finally {
        await output.close();
      }
      if (received != size) {
        throw const HttpException('Installer download was incomplete.');
      }
      await validateInstallerFile(part, minBytes: minInstallerBytes);
      final expectedDigest = release.sha256Digest;
      if (expectedDigest != null &&
          (await sha256.bind(part.openRead()).first).toString() !=
              expectedDigest) {
        throw const HttpException(
          'Installer checksum did not match the release.',
        );
      }
      final installer = await part.rename(target);
      onProgress(1);
      return installer;
    } catch (_) {
      try {
        if (await part.exists()) await part.delete();
        await staging.delete();
      } on FileSystemException {
        // Preserve the original download error.
      }
      rethrow;
    }
  }

  @override
  Future<PreparedPatchUpdate> downloadAndStagePatch(
    AppReleaseInfo release, {
    required void Function(double progress) onProgress,
  }) async {
    final manifest = release.manifest;
    final patchUrl = release.patchDownloadUrl;
    final patchName = release.patchAssetName;
    if (!release.patchEligible ||
        manifest == null ||
        patchUrl == null ||
        patchName == null ||
        !_zipPattern.hasMatch(patchName) ||
        !_matchesReleaseUrl(patchUrl, release.tagName, patchName)) {
      throw const HttpException('Release is not eligible for fast patching.');
    }

    final updaterBinary = File(p.join(_installDirectory.path, updaterExeName));
    await validateInstallerFile(updaterBinary, minBytes: minUpdaterBytes);

    final root = await Directory(p.join(_tempDirectory.path, 'SonaUpdate'))
        .create(recursive: true);
    final workDir = await root.createTemp('patch-');
    final zipPart = File(p.join(workDir.path, '$patchName.part'));
    final zipFile = File(p.join(workDir.path, patchName));
    final payloadDir = Directory(p.join(workDir.path, 'payload'));
    final manifestFile = File(p.join(workDir.path, 'manifest.json'));

    try {
      onProgress(0);
      final response = await _getReleaseAsset(patchUrl);
      final expectedSize = manifest.patchAsset.size;
      var received = 0;
      final output = zipPart.openWrite();
      try {
        await output.addStream(
          response.stream.timeout(_downloadTimeout).map((bytes) {
            received += bytes.length;
            if (received > expectedSize) {
              throw const HttpException(
                'Patch archive exceeded its manifest size.',
              );
            }
            if (received < expectedSize) {
              // Reserve 0.85..1.0 for checksum verification & extraction.
              onProgress((received / expectedSize) * 0.85);
            }
            return bytes;
          }),
        );
      } finally {
        await output.close();
      }
      if (received != expectedSize) {
        throw const HttpException('Patch archive download was incomplete.');
      }

      onProgress(0.88);
      final actualZipSha = (await sha256.bind(zipPart.openRead()).first)
          .toString()
          .toLowerCase();
      if (actualZipSha != manifest.patchAsset.sha256) {
        throw const HttpException(
          'Patch archive SHA-256 did not match manifest.',
        );
      }
      final githubDigest = release.patchSha256Digest;
      if (githubDigest != null && actualZipSha != githubDigest) {
        throw const HttpException(
          'Patch archive SHA-256 did not match release metadata.',
        );
      }
      await zipPart.rename(zipFile.path);

      onProgress(0.92);
      final extracted = await extractZipSecure(zipFile, payloadDir);
      final extractedLower = extracted.map((e) => e.toLowerCase()).toSet();
      final expectedLower = manifest.patchFiles.keys
          .map((e) => e.toLowerCase())
          .toSet();
      if (extractedLower.length != expectedLower.length ||
          !extractedLower.containsAll(expectedLower)) {
        throw const HttpException(
          'Extracted patch contents do not match manifest patchFiles.',
        );
      }

      onProgress(0.95);
      for (final entry in manifest.patchFiles.entries) {
        final stagedFile = File(
          p.joinAll([payloadDir.path, ...entry.key.split('/')]),
        );
        if (!await stagedFile.exists()) {
          throw HttpException('Missing extracted patch file: ${entry.key}');
        }
        final actualSize = await stagedFile.length();
        if (actualSize != entry.value.size) {
          throw HttpException('Size mismatch for staged file: ${entry.key}');
        }
        final actualHash = (await sha256.bind(stagedFile.openRead()).first)
            .toString()
            .toLowerCase();
        if (actualHash != entry.value.sha256) {
          throw HttpException('SHA-256 mismatch for staged file: ${entry.key}');
        }
      }

      await manifestFile.writeAsString(
        '${jsonEncode(manifest.toJson())}\n',
        flush: true,
      );
      try {
        if (await zipFile.exists()) await zipFile.delete();
      } on FileSystemException {
        // Best-effort cleanup of archive after verified extraction.
      }
      onProgress(1);

      return PreparedPatchUpdate(
        stagingDir: payloadDir,
        manifestFile: manifestFile,
        installDir: _installDirectory,
        updaterBinary: updaterBinary,
        relaunchExePath: _executablePath,
        version: release.version,
      );
    } catch (_) {
      try {
        if (await workDir.exists()) {
          await workDir.delete(recursive: true);
        }
      } on FileSystemException {
        // Preserve the original staging error.
      }
      rethrow;
    }
  }

  @override
  Future<void> launchPatchUpdaterAndExit(PreparedPatchUpdate patch) async {
    if (!Platform.isWindows) throw UnsupportedError('Updates require Windows.');
    await validateInstallerFile(patch.updaterBinary, minBytes: minUpdaterBytes);

    final safeVersion = patch.version.replaceAll(
      RegExp(r'[^0-9A-Za-z._-]'),
      '_',
    );
    var tempUpdater = File(
      p.join(_tempDirectory.path, 'sona_updater_$safeVersion.exe'),
    );
    try {
      await patch.updaterBinary.copy(tempUpdater.path);
    } on FileSystemException {
      tempUpdater = File(
        p.join(
          _tempDirectory.path,
          'sona_updater_${safeVersion}_${DateTime.now().millisecondsSinceEpoch}.exe',
        ),
      );
      await patch.updaterBinary.copy(tempUpdater.path);
    }
    await validateInstallerFile(tempUpdater, minBytes: minUpdaterBytes);

    await _startProcess(tempUpdater.path, [
      '--pid',
      '$_currentPid',
      '--install-dir',
      patch.installDir.path,
      '--staging-dir',
      patch.stagingDir.path,
      '--manifest',
      patch.manifestFile.path,
      '--relaunch',
      patch.relaunchExePath,
      '--version',
      patch.version,
    ], mode: ProcessStartMode.detached);

    if (postLaunchDelay > Duration.zero) {
      await Future<void>.delayed(postLaunchDelay);
    }
    try {
      await _beforeExit?.call();
    } finally {
      _exitProcess(0);
    }
  }

  @override
  Future<void> launchInstallerAndExit(File installerFile) async {
    if (!Platform.isWindows) throw UnsupportedError('Updates require Windows.');
    await validateInstallerFile(installerFile, minBytes: minInstallerBytes);
    await _startProcess(
      installerFile.path,
      installerLaunchArgs,
      mode: ProcessStartMode.detached,
    );
    if (postLaunchDelay > Duration.zero) {
      await Future<void>.delayed(postLaunchDelay);
    }
    try {
      await _beforeExit?.call();
    } finally {
      _exitProcess(0);
    }
  }
}

final class _ParsedAsset {
  const _ParsedAsset({
    required this.name,
    required this.size,
    required this.url,
    required this.sha256,
  });

  final String name;
  final int size;
  final Uri url;
  final String? sha256;
}
