/// PocketBase cross-device sync state (`CONTRACTS.md` §6.9).
///
/// Ownership: `lib/state/`. Foundation-only reactivity (`ChangeNotifier`).
/// Exposes non-secret sync configuration, auth status, pending `play_events` count,
/// last sync result, and sanitized diagnostic logs.
library;

import 'dart:async';

import 'package:flutter/foundation.dart';
import 'package:ytmusic_client/core/sync/sync_engine.dart';
import 'package:ytmusic_client/core/sync/sync_models.dart';
import 'package:ytmusic_client/core/sync/sync_transport.dart';
import 'package:ytmusic_client/state/commands.dart';

final class SyncState extends ChangeNotifier {
  SyncEngine? _engine;
  bool _disposed = false;

  SyncConfig _config = SyncConfig.empty;
  bool _hasToken = false;
  SyncStatus _status = SyncStatus.initial;
  CommandResult? _lastResult;

  SyncStatus get status => _status;
  SyncPhase get phase => _status.phase;
  String? get serverUrl => _config.serverUrl;
  String? get signedInEmail => _config.email;
  String? get signedInUserId => _config.userId;
  bool get isAuthenticated =>
      _hasToken &&
      (_config.userId != null && _config.userId!.isNotEmpty) &&
      _config.hasValidServerUrl;
  bool get autoSyncEnabled => _config.autoSyncEnabled;
  String? get deviceId => _engine?.deviceId;
  int get pendingPlayEventsCount => _status.pendingPushRows;
  DateTime? get lastSyncAt => _status.lastSuccess;
  SyncRunResult? get lastSyncResult => _status.lastRunResult;
  List<String> get recentLogs => _engine?.recentLogs ?? const [];

  String get phaseLabel =>
      'Phase 5 (PocketBase append-only play_events + LWW settings sync)';
  CommandResult? get lastResult => _lastResult;

  void attachEngine(SyncEngine engine) {
    _engine = engine;
  }

  /// Restores non-secret config from SQLite and token presence from `CredentialStore`.
  Future<void> restore() async {
    final engine = _engine;
    if (engine == null || _disposed) {
      return;
    }
    try {
      _config = await engine.loadConfig();
      _hasToken = await engine.hasStoredToken();
      final pending = await engine.countPendingPlayEvents();
      final lastOk = await engine.readLastSuccess();
      final nextPhase = !_config.hasValidServerUrl
          ? SyncPhase.unconfigured
          : SyncPhase.idle;
      _status = SyncStatus(
        phase: nextPhase,
        lastSuccess: lastOk,
        pendingPushRows: pending,
        lastRunResult: _status.lastRunResult,
      );
      _notify();
    } catch (e) {
      _lastResult = CommandFailure(
        StorageFailure('Failed to restore sync state: $e'),
      );
      _notify();
    }
  }

  Future<CommandResult> configure({required Uri baseUrl}) =>
      setServerUrl(baseUrl.toString());

  Future<CommandResult> setServerUrl(String rawUrl) async {
    final engine = _engine;
    if (engine == null || _disposed) {
      return _fail(const InvalidState('Sync engine is not initialized.'));
    }
    try {
      await engine.saveServerUrl(rawUrl);
      _config = await engine.loadConfig();
      final pending = await engine.countPendingPlayEvents();
      _status = _status.copyWith(
        phase: _config.hasValidServerUrl
            ? SyncPhase.idle
            : SyncPhase.unconfigured,
        pendingPushRows: pending,
        clearError: true,
      );
      final result = CommandSuccess<String?>(_config.serverUrl);
      _lastResult = result;
      _notify();
      return result;
    } on FormatException catch (e) {
      return _fail(InvalidState(e.message));
    } catch (e) {
      return _fail(StorageFailure('Failed to save PocketBase URL: $e'));
    }
  }

  Future<CommandResult> testConnection() async {
    final engine = _engine;
    if (engine == null || _disposed) {
      return _fail(const InvalidState('Sync engine is not initialized.'));
    }
    final uri = _config.parsedServerUri;
    if (uri == null) {
      return _fail(
        const InvalidState('Configure a valid PocketBase server URL first.'),
      );
    }
    try {
      final health = await engine.testConnection(uri);
      if (!health.ok) {
        return _fail(
          SyncUnavailable(
            'Server unhealthy (HTTP ${health.code}): ${health.message}',
          ),
        );
      }
      final result = CommandSuccess<SyncHealthResult>(health);
      _lastResult = result;
      _notify();
      return result;
    } on SyncTransportException catch (e) {
      return _fail(SyncUnavailable(e.message));
    } catch (e) {
      return _fail(SyncUnavailable('Connection test failed: $e'));
    }
  }

  Future<CommandResult> signIn(String email, String password) async {
    final engine = _engine;
    if (engine == null || _disposed) {
      return _fail(const InvalidState('Sync engine is not initialized.'));
    }
    final uri = _config.parsedServerUri;
    if (uri == null) {
      return _fail(
        const InvalidState('Save a valid PocketBase server URL first.'),
      );
    }
    try {
      final session = await engine.signIn(
        baseUrl: uri,
        email: email,
        password: password,
      );
      _config = await engine.loadConfig();
      _hasToken = true;
      final pending = await engine.countPendingPlayEvents();
      _status = _status.copyWith(
        phase: SyncPhase.idle,
        pendingPushRows: pending,
        clearError: true,
      );
      final result = CommandSuccess<String>(session.email);
      _lastResult = result;
      _notify();
      return result;
    } on FormatException catch (e) {
      return _fail(InvalidState(e.message));
    } on SyncTransportException catch (e) {
      if (e.isAuthError || e.statusCode == 400) {
        return _fail(AuthRequired(e.message));
      }
      return _fail(SyncUnavailable(e.message));
    } catch (e) {
      return _fail(SyncUnavailable('Sign-in failed: $e'));
    }
  }

  Future<CommandResult> signOut() async {
    final engine = _engine;
    if (engine == null || _disposed) {
      return _fail(const InvalidState('Sync engine is not initialized.'));
    }
    try {
      await engine.signOut();
      _config = await engine.loadConfig();
      _hasToken = false;
      _status = _status.copyWith(
        phase: _config.hasValidServerUrl
            ? SyncPhase.idle
            : SyncPhase.unconfigured,
        clearError: true,
      );
      const result = CommandSuccess<void>();
      _lastResult = result;
      _notify();
      return result;
    } catch (e) {
      return _fail(StorageFailure('Sign-out failed: $e'));
    }
  }

  Future<CommandResult> setAutoSync(bool enabled) async {
    final engine = _engine;
    if (engine == null || _disposed) {
      return _fail(const InvalidState('Sync engine is not initialized.'));
    }
    try {
      await engine.setAutoSyncEnabled(enabled);
      _config = await engine.loadConfig();
      final result = CommandSuccess<bool>(enabled);
      _lastResult = result;
      _notify();
      return result;
    } catch (e) {
      return _fail(StorageFailure('Failed to update auto-sync setting: $e'));
    }
  }

  Future<CommandResult> syncNow() async {
    final engine = _engine;
    if (engine == null || _disposed) {
      return _fail(const InvalidState('Sync engine is not initialized.'));
    }
    if (!_config.hasValidServerUrl) {
      _status = _status.copyWith(phase: SyncPhase.unconfigured);
      return _fail(
        const InvalidState('PocketBase server URL is not configured.'),
      );
    }
    if (!isAuthenticated) {
      return _fail(const AuthRequired('Sign in to PocketBase before syncing.'));
    }

    _status = _status.copyWith(phase: SyncPhase.syncing, clearError: true);
    _notify();

    final run = await engine.syncNow();
    return _applyRunResult(run);
  }

  Future<void> refreshPendingCount() async {
    final engine = _engine;
    if (engine == null || _disposed) {
      return;
    }
    try {
      final pending = await engine.countPendingPlayEvents();
      if (_disposed) return;
      if (pending != _status.pendingPushRows) {
        _status = _status.copyWith(pendingPushRows: pending);
        _notify();
      }
    } catch (_) {
      // Ignore transient DB errors during background refresh.
    }
  }

  /// Called when local analytics sessions or settings change.
  void notifyLocalDataChanged({
    Duration debounce = const Duration(seconds: 5),
  }) {
    if (_disposed) return;
    unawaited(refreshPendingCount());
    final engine = _engine;
    if (engine != null && autoSyncEnabled && isAuthenticated) {
      engine.scheduleAutoSync(
        debounce: debounce,
        onComplete: (run) async {
          if (!_disposed) {
            await _applyRunResult(run);
          }
        },
      );
    }
  }

  Future<CommandResult> _applyRunResult(SyncRunResult run) async {
    final engine = _engine;
    final pending = engine != null
        ? await engine.countPendingPlayEvents()
        : _status.pendingPushRows;
    if (_disposed) {
      return CommandSuccess<SyncRunResult>(run);
    }

    if (run.ok) {
      _status = SyncStatus(
        phase: SyncPhase.ok,
        lastSuccess: run.completedAtUtc,
        lastError: null,
        pendingPushRows: pending,
        lastRunResult: run,
      );
      final result = CommandSuccess<SyncRunResult>(run);
      _lastResult = result;
      _notify();
      return result;
    }

    if (run.skipped) {
      _status = _status.copyWith(
        phase: _config.hasValidServerUrl
            ? SyncPhase.idle
            : SyncPhase.unconfigured,
        pendingPushRows: pending,
        lastRunResult: run,
      );
      final result = CommandFailure(
        InvalidState(run.errorMessage ?? 'Sync skipped.'),
      );
      _lastResult = result;
      _notify();
      return result;
    }

    final failure = run.authExpired
        ? AuthRequired(run.errorMessage ?? 'PocketBase authentication expired.')
        : SyncUnavailable(run.errorMessage ?? 'PocketBase sync failed.');
    _status = _status.copyWith(
      phase: SyncPhase.error,
      lastError: failure.userMessage,
      pendingPushRows: pending,
      lastRunResult: run,
    );
    final result = CommandFailure(failure);
    _lastResult = result;
    _notify();
    return result;
  }

  CommandResult _fail(AppFailure failure) {
    final result = CommandFailure(failure);
    _lastResult = result;
    _notify();
    return result;
  }

  void _notify() {
    if (!_disposed) {
      notifyListeners();
    }
  }

  @override
  void dispose() {
    _disposed = true;
    super.dispose();
  }
}
