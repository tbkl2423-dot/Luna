/// Two-device offline-first PocketBase sync engine (`SCHEMA.sql` §3).
///
/// Ownership: `lib/core/sync/`. Pure Dart; never throws into playback, downloads, or analytics.
/// - Append-only `play_events` sync via `client_id` idempotent upsert + paginated pull.
/// - LWW `user_settings` sync comparing local vs remote `updated_at_ms`.
/// - Single-flight guard prevents overlapping concurrent sync runs.
/// - PocketBase auth tokens live strictly in [CredentialStore], never SQLite or logs.
library;

import 'dart:async';
import 'dart:collection';

import 'package:ytmusic_client/core/innertube/auth.dart';
import 'package:ytmusic_client/core/storage/sync_dao.dart';
import 'package:ytmusic_client/core/sync/sync_models.dart';
import 'package:ytmusic_client/core/sync/sync_transport.dart';

final class SyncEngine {
  SyncEngine({
    required this._syncDao,
    required this._transport,
    required this._credentialStore,
    required this.deviceId,
    DateTime Function()? now,
    this.onRemotePlayEventsMerged,
    this.onRemoteSettingsApplied,
    this.onLog,
    this.maxLogLines = 20,
  }) : _now = now ?? DateTime.now;

  final SyncDao _syncDao;
  final SyncTransport _transport;
  final CredentialStore _credentialStore;
  final String deviceId;
  final DateTime Function() _now;
  final Future<void> Function(int mergedCount)? onRemotePlayEventsMerged;
  final Future<void> Function()? onRemoteSettingsApplied;
  final void Function(String line)? onLog;
  final int maxLogLines;

  final ListQueue<String> _logs = ListQueue<String>();
  bool _syncInFlight = false;
  Timer? _autoSyncTimer;
  bool _disposed = false;

  bool get isSyncing => _syncInFlight;
  List<String> get recentLogs => List<String>.unmodifiable(_logs);

  Future<SyncConfig> loadConfig() => _syncDao.readConfig();

  Future<bool> hasStoredToken() async {
    final token = await _credentialStore.readPocketBaseToken();
    return token != null && token.trim().isNotEmpty;
  }

  Future<int> countPendingPlayEvents() => _syncDao.countPendingPlayEvents();

  Future<DateTime?> readLastSuccess() async {
    final ms = await _syncDao.readLastSuccessAtMs();
    if (ms == null) {
      return null;
    }
    return DateTime.fromMillisecondsSinceEpoch(ms, isUtc: true);
  }

  Future<void> saveServerUrl(String? rawUrl) async {
    final trimmed = rawUrl?.trim();
    if (trimmed == null || trimmed.isEmpty) {
      await _syncDao.saveServerUrl(null);
      _appendLog('Cleared PocketBase server URL.');
      return;
    }
    final parsed = Uri.tryParse(trimmed);
    if (parsed == null ||
        !(parsed.scheme == 'http' || parsed.scheme == 'https') ||
        parsed.host.isEmpty) {
      throw const FormatException(
        'Server URL must be a valid http:// or https:// address.',
      );
    }
    final normalized = trimmed.endsWith('/')
        ? trimmed.substring(0, trimmed.length - 1)
        : trimmed;
    await _syncDao.saveServerUrl(normalized);
    _appendLog('Saved PocketBase server URL: $normalized');
  }

  Future<void> setAutoSyncEnabled(bool enabled) async {
    await _syncDao.saveAutoSyncEnabled(enabled);
    if (!enabled) {
      _autoSyncTimer?.cancel();
      _autoSyncTimer = null;
    }
    _appendLog('Auto-sync ${enabled ? "enabled" : "disabled"}.');
  }

  Future<SyncHealthResult> testConnection(Uri baseUrl) async {
    _appendLog('Testing connection to ${baseUrl.origin}...');
    try {
      final result = await _transport.healthCheck(baseUrl);
      _appendLog(
        'Health check ${result.ok ? "OK" : "FAILED"} (HTTP ${result.code}): ${result.message}',
      );
      return result;
    } catch (e) {
      final message = _sanitizeError(e);
      _appendLog('Health check error: $message');
      rethrow;
    }
  }

  Future<SyncAuthSession> signIn({
    required Uri baseUrl,
    required String email,
    required String password,
  }) async {
    final cleanEmail = email.trim();
    if (cleanEmail.isEmpty || password.isEmpty) {
      throw const FormatException('Email and password are required.');
    }
    _appendLog('Signing in to ${baseUrl.origin} as $cleanEmail...');
    try {
      final session = await _transport.signInWithPassword(
        baseUrl,
        cleanEmail,
        password,
      );
      await _credentialStore.writePocketBaseToken(session.token);
      await _syncDao.saveServerUrl(_stripTrailingSlash(baseUrl.toString()));
      await _syncDao.saveAuthProfile(
        userId: session.userId,
        email: session.email,
      );
      _appendLog('Signed in as ${session.email} (user=${session.userId}).');
      return session;
    } catch (e) {
      final message = _sanitizeError(e);
      _appendLog('Sign-in failed: $message');
      rethrow;
    }
  }

  Future<void> signOut() async {
    _autoSyncTimer?.cancel();
    _autoSyncTimer = null;
    await _credentialStore.deletePocketBaseToken();
    await _syncDao.clearAuthProfile();
    _appendLog('Signed out of PocketBase (token cleared from secure storage).');
  }

  /// Schedules a debounced background sync when `autoSyncEnabled` is true.
  void scheduleAutoSync({
    Duration debounce = const Duration(seconds: 5),
    Future<void> Function(SyncRunResult result)? onComplete,
  }) {
    if (_disposed) {
      return;
    }
    _autoSyncTimer?.cancel();
    _autoSyncTimer = Timer(debounce, () {
      if (_disposed) {
        return;
      }
      unawaited(() async {
        final cfg = await _syncDao.readConfig();
        if (!cfg.autoSyncEnabled || !cfg.hasValidServerUrl) {
          return;
        }
        if (!await hasStoredToken()) {
          return;
        }
        final result = await syncNow();
        if (onComplete != null) {
          await onComplete(result);
        }
      }());
    });
  }

  /// Runs a full single-flight push/pull sync pass (append-only `play_events` +
  /// LWW `user_settings`). Never throws into callers.
  Future<SyncRunResult> syncNow({
    int batchSize = 100,
    int perPage = 100,
  }) async {
    final startedUtc = _now().toUtc();
    if (_disposed) {
      return SyncRunResult(
        ok: false,
        skipped: true,
        errorMessage: 'SyncEngine has been disposed.',
        completedAtUtc: startedUtc,
      );
    }
    if (_syncInFlight) {
      _appendLog('Sync skipped: another sync run is already in progress.');
      return SyncRunResult(
        ok: false,
        skipped: true,
        errorMessage: 'Sync already in progress.',
        completedAtUtc: startedUtc,
      );
    }

    _syncInFlight = true;
    try {
      final config = await _syncDao.readConfig();
      final baseUrl = config.parsedServerUri;
      if (baseUrl == null) {
        return SyncRunResult(
          ok: false,
          skipped: true,
          errorMessage: 'PocketBase server URL is not configured.',
          completedAtUtc: _now().toUtc(),
        );
      }

      var token = (await _credentialStore.readPocketBaseToken())?.trim() ?? '';
      var userId = config.userId?.trim() ?? '';
      if (token.isEmpty || userId.isEmpty) {
        return SyncRunResult(
          ok: false,
          skipped: true,
          errorMessage: 'Not signed in to PocketBase.',
          completedAtUtc: _now().toUtc(),
        );
      }

      // 1. Health check before mutating cursors.
      final health = await _transport.healthCheck(baseUrl);
      if (!health.ok) {
        final msg =
            'PocketBase health check failed (HTTP ${health.code}): ${health.message}';
        await _syncDao.recordCollectionError(SyncDao.collectionPlayEvents, msg);
        _appendLog(msg);
        return SyncRunResult(
          ok: false,
          errorMessage: msg,
          completedAtUtc: _now().toUtc(),
        );
      }

      // 2. Push unsynced local `play_events` in bounded batches.
      var totalPushed = 0;
      var maxPushedUpdatedMs = 0;
      final existingEventsCursor = await _syncDao.readCursor(
        SyncDao.collectionPlayEvents,
      );
      var pushedCursorSeq = existingEventsCursor?.lastPushedSeq;
      var pulledCursorSeq = existingEventsCursor?.lastPulledSeq;

      while (true) {
        final pending = await _syncDao.listPendingPlayEvents(limit: batchSize);
        if (pending.isEmpty) {
          break;
        }
        final ackIds = await _transport.pushPlayEvents(
          baseUrl: baseUrl,
          token: token,
          userId: userId,
          events: pending,
        );
        if (ackIds.isEmpty) {
          break;
        }
        final syncedAtMs = _now().toUtc().millisecondsSinceEpoch;
        await _syncDao.markPlayEventsSynced(ackIds, syncedAtMs: syncedAtMs);
        totalPushed += ackIds.length;

        final ackSet = ackIds.toSet();
        for (final event in pending) {
          if (ackSet.contains(event.clientId) &&
              event.updatedAtMs > maxPushedUpdatedMs) {
            maxPushedUpdatedMs = event.updatedAtMs;
          }
        }
        if (pending.length < batchSize) {
          break;
        }
      }

      if (maxPushedUpdatedMs > 0) {
        pushedCursorSeq = maxPushedUpdatedMs.toString();
      }

      // 3. Pull remote `play_events` newer than or equal to stored server cursor.
      var totalPulled = 0;
      var page = 1;
      String? latestServerUpdated = pulledCursorSeq;

      while (true) {
        final remotePage = await _transport.pullPlayEvents(
          baseUrl: baseUrl,
          token: token,
          updatedAfterIso: pulledCursorSeq,
          page: page,
          perPage: perPage,
        );
        if (remotePage.items.isNotEmpty) {
          final syncedAtMs = _now().toUtc().millisecondsSinceEpoch;
          final merged = await _syncDao.upsertRemotePlayEvents(
            remotePage.items,
            syncedAtMs: syncedAtMs,
          );
          totalPulled += merged;

          for (final item in remotePage.items) {
            final serverUpd = item.serverUpdatedIso;
            if (serverUpd != null &&
                (latestServerUpdated == null ||
                    serverUpd.compareTo(latestServerUpdated) > 0)) {
              latestServerUpdated = serverUpd;
            }
          }
        }
        if (!remotePage.hasMore || remotePage.items.isEmpty) {
          break;
        }
        page++;
      }

      final eventsOkMs = _now().toUtc().millisecondsSinceEpoch;
      await _syncDao.upsertCursor(
        CollectionSyncCursor(
          collection: SyncDao.collectionPlayEvents,
          lastPushedSeq: pushedCursorSeq,
          lastPulledSeq: latestServerUpdated,
          lastOkAtMs: eventsOkMs,
          lastError: null,
        ),
      );

      if (totalPulled > 0 && onRemotePlayEventsMerged != null) {
        await onRemotePlayEventsMerged!(totalPulled);
      }

      // 4. LWW `user_settings` sync.
      final settingsAction = await _syncSettings(
        baseUrl: baseUrl,
        token: token,
        userId: userId,
      );

      final doneUtc = _now().toUtc();
      _appendLog(
        'Sync OK: pushed=$totalPushed, pulled=$totalPulled, '
        'settings=${settingsAction.name}.',
      );
      return SyncRunResult(
        ok: true,
        pushedPlayEvents: totalPushed,
        pulledPlayEvents: totalPulled,
        settingsAction: settingsAction,
        completedAtUtc: doneUtc,
      );
    } on SyncTransportException catch (e) {
      final msg = e.message;
      await _syncDao.recordCollectionError(SyncDao.collectionPlayEvents, msg);
      _appendLog('Sync failed: $msg');
      return SyncRunResult(
        ok: false,
        errorMessage: msg,
        authExpired: e.isAuthError,
        completedAtUtc: _now().toUtc(),
      );
    } catch (e) {
      final msg = _sanitizeError(e);
      await _syncDao.recordCollectionError(SyncDao.collectionPlayEvents, msg);
      _appendLog('Sync failed: $msg');
      return SyncRunResult(
        ok: false,
        errorMessage: msg,
        completedAtUtc: _now().toUtc(),
      );
    } finally {
      _syncInFlight = false;
    }
  }

  Future<SettingsSyncAction> _syncSettings({
    required Uri baseUrl,
    required String token,
    required String userId,
  }) async {
    final local = await _syncDao.readLocalSyncableSettings();
    final remote = await _transport.getSettingsRecord(
      baseUrl: baseUrl,
      token: token,
      userId: userId,
    );

    SettingsSyncAction action;
    String? pushedSeq;
    String? pulledSeq = remote?.serverUpdatedIso;

    if (remote == null && local == null) {
      action = SettingsSyncAction.unchanged;
    } else if (remote != null &&
        (local == null || remote.updatedAtMs > local.updatedAtMs)) {
      await _syncDao.applyRemoteSettings(remote);
      action = SettingsSyncAction.pulled;
      if (onRemoteSettingsApplied != null) {
        await onRemoteSettingsApplied!();
      }
    } else if (local != null &&
        (remote == null || local.updatedAtMs > remote.updatedAtMs)) {
      final uploaded = await _transport.upsertSettingsRecord(
        baseUrl: baseUrl,
        token: token,
        userId: userId,
        record: RemoteSettingsRecord(
          recordId: remote?.recordId,
          userId: userId,
          deviceId: local.deviceId,
          updatedAtMs: local.updatedAtMs,
          settingsJson: local.values,
        ),
      );
      pushedSeq = local.updatedAtMs.toString();
      pulledSeq = uploaded.serverUpdatedIso ?? pulledSeq;
      action = SettingsSyncAction.pushed;
    } else {
      action = SettingsSyncAction.unchanged;
    }

    final existing = await _syncDao.readCursor(SyncDao.collectionUserSettings);
    await _syncDao.upsertCursor(
      CollectionSyncCursor(
        collection: SyncDao.collectionUserSettings,
        lastPushedSeq: pushedSeq ?? existing?.lastPushedSeq,
        lastPulledSeq: pulledSeq ?? existing?.lastPulledSeq,
        lastOkAtMs: _now().toUtc().millisecondsSinceEpoch,
        lastError: null,
      ),
    );
    return action;
  }

  void _appendLog(String message) {
    final ts = _now().toUtc().toIso8601String().substring(11, 19);
    final line = '[$ts] $message';
    _logs.addLast(line);
    while (_logs.length > maxLogLines) {
      _logs.removeFirst();
    }
    onLog?.call(line);
  }

  static String _stripTrailingSlash(String raw) {
    final trimmed = raw.trim();
    return trimmed.endsWith('/')
        ? trimmed.substring(0, trimmed.length - 1)
        : trimmed;
  }

  static String _sanitizeError(Object error) {
    if (error is SyncTransportException) {
      return error.message;
    }
    if (error is FormatException) {
      return error.message;
    }
    return error.toString();
  }

  void dispose() {
    _disposed = true;
    _autoSyncTimer?.cancel();
    _autoSyncTimer = null;
  }
}
