import 'dart:io';

import 'zip_extractor.dart';

enum UpdateDeliveryMode { fullInstaller, fastPatch }

final class UpdateFileEntry {
  const UpdateFileEntry({required this.sha256, required this.size});

  final String sha256;
  final int size;

  Map<String, dynamic> toJson() => {'sha256': sha256, 'size': size};
}

final class UpdateAssetRef {
  const UpdateAssetRef({
    required this.name,
    required this.sha256,
    required this.size,
  });

  final String name;
  final String sha256;
  final int size;

  Map<String, dynamic> toJson() => {
    'name': name,
    'sha256': sha256,
    'size': size,
  };
}

final class UpdateManifest {
  const UpdateManifest({
    required this.schemaVersion,
    required this.version,
    required this.runtimeFiles,
    required this.patchFiles,
    required this.patchAsset,
    required this.fullInstallerAsset,
  });

  static const int supportedSchemaVersion = 1;
  static final _hexSha256 = RegExp(r'^[a-f0-9]{64}$', caseSensitive: false);

  final int schemaVersion;
  final String version;
  final Map<String, UpdateFileEntry> runtimeFiles;
  final Map<String, UpdateFileEntry> patchFiles;
  final UpdateAssetRef patchAsset;
  final UpdateAssetRef fullInstallerAsset;

  Map<String, dynamic> toJson() => {
    'schemaVersion': schemaVersion,
    'version': version,
    'runtimeFiles': {
      for (final e in runtimeFiles.entries) e.key: e.value.toJson(),
    },
    'patchFiles': {for (final e in patchFiles.entries) e.key: e.value.toJson()},
    'patchAsset': patchAsset.toJson(),
    'fullInstallerAsset': fullInstallerAsset.toJson(),
  };

  /// Strictly parses and validates a `Sona-Manifest-<version>.json` payload.
  /// Returns `null` if the schema version is unsupported or any entry is
  /// malformed or unsafe.
  static UpdateManifest? tryParse(Object? decoded) {
    if (decoded is! Map<String, dynamic>) return null;
    final schemaVersion = decoded['schemaVersion'];
    final version = decoded['version'];
    if (schemaVersion is! int || schemaVersion != supportedSchemaVersion) {
      return null;
    }
    if (version is! String || version.trim().isEmpty) return null;

    final runtimeFiles = _parseFileMap(decoded['runtimeFiles']);
    final patchFiles = _parseFileMap(decoded['patchFiles']);
    if (runtimeFiles == null ||
        runtimeFiles.isEmpty ||
        patchFiles == null ||
        patchFiles.isEmpty) {
      return null;
    }

    final lowerPatchKeys = patchFiles.keys.map((k) => k.toLowerCase()).toSet();
    if (!lowerPatchKeys.contains('sona.exe') ||
        !lowerPatchKeys.contains('data/app.so')) {
      return null;
    }

    final patchAsset = _parseAssetRef(decoded['patchAsset']);
    final fullInstallerAsset = _parseAssetRef(decoded['fullInstallerAsset']);
    if (patchAsset == null || fullInstallerAsset == null) return null;

    return UpdateManifest(
      schemaVersion: schemaVersion,
      version: version.trim().replaceFirst(RegExp(r'^[vV]'), ''),
      runtimeFiles: Map.unmodifiable(runtimeFiles),
      patchFiles: Map.unmodifiable(patchFiles),
      patchAsset: patchAsset,
      fullInstallerAsset: fullInstallerAsset,
    );
  }

  static Map<String, UpdateFileEntry>? _parseFileMap(Object? raw) {
    if (raw is! Map) return null;
    final out = <String, UpdateFileEntry>{};
    final seenLower = <String>{};
    for (final entry in raw.entries) {
      final rawKey = entry.key;
      final value = entry.value;
      if (rawKey is! String || value is! Map) return null;
      final normalized = normalizeSafeRelativePath(rawKey);
      if (normalized == null || !seenLower.add(normalized.toLowerCase())) {
        return null;
      }
      final sha = value['sha256'];
      final size = value['size'];
      if (sha is! String ||
          !_hexSha256.hasMatch(sha) ||
          size is! int ||
          size < 0) {
        return null;
      }
      out[normalized] = UpdateFileEntry(sha256: sha.toLowerCase(), size: size);
    }
    return out;
  }

  static UpdateAssetRef? _parseAssetRef(Object? raw) {
    if (raw is! Map) return null;
    final name = raw['name'];
    final sha = raw['sha256'];
    final size = raw['size'];
    if (name is! String ||
        name.trim().isEmpty ||
        name.contains('/') ||
        name.contains('\\') ||
        sha is! String ||
        !_hexSha256.hasMatch(sha) ||
        size is! int ||
        size <= 0) {
      return null;
    }
    return UpdateAssetRef(
      name: name.trim(),
      sha256: sha.toLowerCase(),
      size: size,
    );
  }
}

final class PatchEligibilityResult {
  const PatchEligibilityResult({required this.eligible, this.fallbackReason});

  const PatchEligibilityResult.eligible()
    : eligible = true,
      fallbackReason = null;

  const PatchEligibilityResult.ineligible(String reason)
    : eligible = false,
      fallbackReason = reason;

  final bool eligible;
  final String? fallbackReason;
}

final class PreparedPatchUpdate {
  const PreparedPatchUpdate({
    required this.stagingDir,
    required this.manifestFile,
    required this.installDir,
    required this.updaterBinary,
    required this.relaunchExePath,
    required this.version,
  });

  final Directory stagingDir;
  final File manifestFile;
  final Directory installDir;
  final File updaterBinary;
  final String relaunchExePath;
  final String version;
}

final class UpdateLaunchArgs {
  const UpdateLaunchArgs({this.patchFailed = false, this.updatedToVersion});

  final bool patchFailed;
  final String? updatedToVersion;

  static UpdateLaunchArgs parse(List<String> args) {
    var patchFailed = false;
    String? updatedToVersion;
    for (final raw in args) {
      final arg = raw.trim();
      if (arg == '--update-patch-failed') {
        patchFailed = true;
      } else if (arg.startsWith('--updated-to=')) {
        final value = arg.substring('--updated-to='.length).trim();
        if (value.isNotEmpty) {
          updatedToVersion = value.replaceFirst(RegExp(r'^[vV]'), '');
        }
      }
    }
    return UpdateLaunchArgs(
      patchFailed: patchFailed,
      updatedToVersion: updatedToVersion,
    );
  }
}

final class AppReleaseInfo {
  const AppReleaseInfo({
    required this.version,
    required this.tagName,
    required this.releaseNotes,
    required this.downloadUrl,
    required this.assetName,
    required this.assetSizeBytes,
    required this.publishedAt,
    this.sha256Digest,
    this.patchDownloadUrl,
    this.patchAssetName,
    this.patchAssetSizeBytes,
    this.patchSha256Digest,
    this.manifestDownloadUrl,
    this.manifestAssetName,
    this.manifestAssetSizeBytes,
    this.manifest,
    this.patchEligible = false,
    this.patchIneligibleReason,
  });

  final String version;
  final String tagName;
  final String releaseNotes;
  final Uri downloadUrl;
  final String assetName;
  final int assetSizeBytes;
  final DateTime? publishedAt;
  final String? sha256Digest;

  final Uri? patchDownloadUrl;
  final String? patchAssetName;
  final int? patchAssetSizeBytes;
  final String? patchSha256Digest;
  final Uri? manifestDownloadUrl;
  final String? manifestAssetName;
  final int? manifestAssetSizeBytes;
  final UpdateManifest? manifest;
  final bool patchEligible;
  final String? patchIneligibleReason;

  UpdateDeliveryMode get preferredMode =>
      patchEligible && patchDownloadUrl != null && manifest != null
      ? UpdateDeliveryMode.fastPatch
      : UpdateDeliveryMode.fullInstaller;

  int get effectiveDownloadBytes =>
      preferredMode == UpdateDeliveryMode.fastPatch
      ? (patchAssetSizeBytes ?? manifest?.patchAsset.size ?? assetSizeBytes)
      : assetSizeBytes;
}

final _semver = RegExp(
  r'^[vV]?(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)'
  r'(?:-([0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*))?'
  r'(?:\+[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*)?$',
);
final _digits = RegExp(r'^\d+$');

/// Compares SemVer precedence, ignoring a leading v and build metadata.
/// Invalid versions are never considered newer.
bool isNewerVersion(String latest, String current) {
  final left = _semver.firstMatch(latest.trim());
  final right = _semver.firstMatch(current.trim());
  if (left == null || right == null) return false;

  final leftPre = left[4]?.split('.');
  final rightPre = right[4]?.split('.');
  if ([
    ...?leftPre,
    ...?rightPre,
  ].any((id) => id.length > 1 && id.startsWith('0') && _digits.hasMatch(id))) {
    return false;
  }
  for (var index = 1; index <= 3; index++) {
    final comparison = _compareNumeric(left[index]!, right[index]!);
    if (comparison != 0) return comparison > 0;
  }
  if (leftPre == null || rightPre == null) {
    return leftPre == null && rightPre != null;
  }
  for (
    var index = 0;
    index < leftPre.length && index < rightPre.length;
    index++
  ) {
    final a = leftPre[index];
    final b = rightPre[index];
    if (a == b) continue;
    final aNumeric = _digits.hasMatch(a);
    final bNumeric = _digits.hasMatch(b);
    if (aNumeric != bNumeric) return bNumeric;
    return (aNumeric ? _compareNumeric(a, b) : a.compareTo(b)) > 0;
  }
  return leftPre.length > rightPre.length;
}

int _compareNumeric(String a, String b) =>
    a.length == b.length ? a.compareTo(b) : a.length.compareTo(b.length);
