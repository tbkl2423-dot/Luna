import 'dart:async';

import 'package:flutter/foundation.dart';
import 'package:ytmusic_client/core/config/settings_store.dart';
import 'package:ytmusic_client/core/update/update_config.dart';
import 'package:ytmusic_client/core/update/update_models.dart';
import 'package:ytmusic_client/core/update/update_service.dart';

enum UpdateStatus {
  idle,
  checking,
  upToDate,
  available,
  downloading,
  installing,
  error,
}

enum UpdateFailure { repositoryMissing, check, download, install }

final class UpdateState extends ChangeNotifier {
  UpdateState(
    this._service, {
    this.currentVersion = kAppVersion,
    this._settingsStore,
    List<String> initialLaunchArgs = const [],
    this._beforePatchFlush,
  }) {
    final parsed = UpdateLaunchArgs.parse(initialLaunchArgs);
    _patchFailedNotice = parsed.patchFailed;
    _updatedToVersionNotice = parsed.updatedToVersion;
  }

  static const String skippedVersionStorageKey = 'skippedUpdateVersion';

  final UpdateService? _service;
  final SettingsStore? _settingsStore;
  final Future<void> Function()? _beforePatchFlush;
  final String currentVersion;
  Timer? _startupCheck;
  bool _startupScheduled = false;
  bool _restored = false;
  Future<void>? _restoreFuture;
  bool _disposed = false;
  UpdateStatus _status = UpdateStatus.idle;
  UpdateDeliveryMode _activeDeliveryMode = UpdateDeliveryMode.fullInstaller;
  AppReleaseInfo? _availableRelease;
  double _downloadProgress = 0;
  UpdateFailure? _failure;
  String? _errorMessage;
  String? _dismissedVersion;
  String? _skippedVersion;
  bool _patchFailedNotice = false;
  String? _updatedToVersionNotice;

  bool get isSupported => _service != null;
  UpdateStatus get status => _status;
  AppReleaseInfo? get availableRelease => _availableRelease;
  double get downloadProgress => _downloadProgress;
  UpdateFailure? get failure => _failure;
  String? get errorMessage => _errorMessage;
  String? get skippedVersion => _skippedVersion;
  bool get isPatchEligible =>
      _availableRelease?.preferredMode == UpdateDeliveryMode.fastPatch;
  int? get effectiveDownloadBytes => _availableRelease?.effectiveDownloadBytes;
  bool get isUsingFastPatch =>
      _activeDeliveryMode == UpdateDeliveryMode.fastPatch;
  bool get patchFailedNotice => _patchFailedNotice;
  String? get updatedToVersionNotice => _updatedToVersionNotice;

  bool get isSkippedVersion {
    final skipped = _skippedVersion;
    final release = _availableRelease;
    if (skipped == null || release == null) return false;
    final normalizedSkipped = _normalizeVersion(skipped);
    final normalizedRelease = _normalizeVersion(release.version);
    if (normalizedSkipped.isEmpty || normalizedRelease.isEmpty) return false;
    if (normalizedSkipped == normalizedRelease) return true;
    return !isNewerVersion(normalizedRelease, normalizedSkipped);
  }

  bool get dismissedBanner =>
      isSkippedVersion ||
      (_dismissedVersion != null &&
          _dismissedVersion == _availableRelease?.version);
  bool get isBusy => switch (_status) {
    UpdateStatus.checking ||
    UpdateStatus.downloading ||
    UpdateStatus.installing => true,
    _ => false,
  };

  static String _normalizeVersion(String raw) =>
      raw.trim().replaceFirst(RegExp(r'^[vV]'), '');

  void dismissPatchFailedNotice() {
    if (_disposed || !_patchFailedNotice) return;
    _patchFailedNotice = false;
    notifyListeners();
  }

  String? consumeUpdatedToVersionNotice() {
    final version = _updatedToVersionNotice;
    _updatedToVersionNotice = null;
    return version;
  }

  Future<void> restore() {
    if (_restored) return Future<void>.value();
    return _restoreFuture ??= _runRestore();
  }

  Future<void> _runRestore() async {
    final store = _settingsStore;
    if (store == null) {
      _restored = true;
      return;
    }
    try {
      final stored = await store.readAll();
      if (_disposed) return;
      final raw = stored[skippedVersionStorageKey];
      if (raw is String && raw.trim().isNotEmpty) {
        _skippedVersion = _normalizeVersion(raw);
      }
      _restored = true;
      notifyListeners();
    } catch (_) {
      _restored = true;
    } finally {
      _restoreFuture = null;
    }
  }

  void scheduleStartupCheck() {
    if (_disposed || _service == null || _startupScheduled) return;
    _startupScheduled = true;
    _startupCheck = Timer(const Duration(milliseconds: 3500), () {
      if (_status == UpdateStatus.idle) {
        unawaited(checkForUpdates(silent: true));
      }
    });
  }

  Future<void> checkForUpdates({bool silent = false}) async {
    final service = _service;
    if (_disposed || service == null || isBusy) return;
    if (!_restored) {
      await restore();
      if (_disposed || isBusy) return;
    }
    _failure = null;
    _errorMessage = null;
    final previous = _status;
    _setStatus(UpdateStatus.checking);
    try {
      final release = await service.checkLatestRelease(
        currentVersion: currentVersion,
      );
      if (_disposed) return;
      _availableRelease = release;
      _setStatus(
        release == null ? UpdateStatus.upToDate : UpdateStatus.available,
      );
    } catch (error) {
      if (_disposed) return;
      if (silent) {
        _setStatus(
          previous == UpdateStatus.error ? UpdateStatus.idle : previous,
        );
        return;
      }
      _setError(
        error is UpdateCheckException && error.repositoryMissing
            ? UpdateFailure.repositoryMissing
            : UpdateFailure.check,
        error,
      );
    }
  }

  void _handleDownloadProgress(double value) {
    if (_disposed || _status != UpdateStatus.downloading || !value.isFinite) {
      return;
    }
    final progress = value.clamp(0.0, 1.0);
    if (progress <= _downloadProgress) return;
    _downloadProgress = progress;
    notifyListeners();
  }

  Future<void> downloadAndInstall({bool forceFullInstaller = false}) async {
    final service = _service;
    final release = _availableRelease;
    if (_disposed || service == null || release == null || isBusy) return;
    _patchFailedNotice = false;
    _failure = null;
    _errorMessage = null;
    _downloadProgress = 0;

    final useFastPatch =
        !forceFullInstaller &&
        release.preferredMode == UpdateDeliveryMode.fastPatch;

    if (useFastPatch) {
      _activeDeliveryMode = UpdateDeliveryMode.fastPatch;
      _setStatus(UpdateStatus.downloading);
      try {
        final prepared = await service.downloadAndStagePatch(
          release,
          onProgress: _handleDownloadProgress,
        );
        if (_disposed) return;
        await _beforePatchFlush?.call();
        if (_disposed) return;
        _downloadProgress = 1;
        _setStatus(UpdateStatus.installing);
        await service.launchPatchUpdaterAndExit(prepared);
        return;
      } catch (_) {
        if (_disposed) return;
        // Transparent zero-breakage fallback to the full installer whenever
        // patch download, verification, extraction, or updater launch fails.
        _activeDeliveryMode = UpdateDeliveryMode.fullInstaller;
        _downloadProgress = 0;
        _setStatus(UpdateStatus.downloading);
      }
    } else {
      _activeDeliveryMode = UpdateDeliveryMode.fullInstaller;
      _setStatus(UpdateStatus.downloading);
    }

    try {
      final installer = await service.downloadInstaller(
        release,
        onProgress: _handleDownloadProgress,
      );
      if (_disposed) return;
      _downloadProgress = 1;
      _setStatus(UpdateStatus.installing);
      await service.launchInstallerAndExit(installer);
    } catch (error) {
      if (_disposed) return;
      _setError(
        _status == UpdateStatus.installing
            ? UpdateFailure.install
            : UpdateFailure.download,
        error,
      );
    }
  }

  /// Clears a patch-failure recovery banner and starts a full installer update.
  Future<void> retryWithFullInstaller() async {
    if (_disposed || _service == null || isBusy) return;
    _patchFailedNotice = false;
    notifyListeners();
    if (_availableRelease == null) {
      await checkForUpdates();
      if (_disposed) return;
    }
    if (_availableRelease != null && _status == UpdateStatus.available) {
      await downloadAndInstall(forceFullInstaller: true);
    }
  }

  void dismissBanner() {
    if (_disposed || _status != UpdateStatus.available || dismissedBanner) {
      return;
    }
    _dismissedVersion = _availableRelease?.version;
    notifyListeners();
  }

  /// Persists the currently available release version as skipped so update
  /// notifications stay hidden for this release across restarts, while future
  /// newer versions notify normally.
  Future<void> skipCurrentVersion() async {
    final version = _availableRelease?.version;
    if (_disposed ||
        _status != UpdateStatus.available ||
        version == null ||
        version.trim().isEmpty) {
      return;
    }
    final normalized = _normalizeVersion(version);
    _skippedVersion = normalized;
    _dismissedVersion = version;
    _restored = true;
    notifyListeners();
    final store = _settingsStore;
    if (store == null) return;
    try {
      await store.writeAll({skippedVersionStorageKey: normalized});
    } catch (_) {
      // Keep in-memory skip active even if local persistence fails.
    }
  }

  void _setError(UpdateFailure failure, Object error) {
    _failure = failure;
    _errorMessage = error.toString();
    _setStatus(UpdateStatus.error);
  }

  void _setStatus(UpdateStatus status) {
    _status = status;
    notifyListeners();
  }

  @override
  void dispose() {
    _disposed = true;
    _startupCheck?.cancel();
    super.dispose();
  }
}
