/// Immutable domain models for PocketBase cross-device sync (`SCHEMA.sql` §2-§3, `CONTRACTS.md` §5).
///
/// Ownership: `lib/core/sync/`. Pure Dart; never imports Flutter UI libraries.
library;

import 'dart:convert';

import 'package:ytmusic_client/core/analytics/analytics_models.dart';

enum SyncPhase { unconfigured, idle, syncing, ok, error, disabled }

enum SettingsSyncAction { unchanged, pushed, pulled, skipped }

/// Non-secret local sync configuration stored in SQLite `meta`.
final class SyncConfig {
  const SyncConfig({
    this.serverUrl,
    this.userId,
    this.email,
    this.autoSyncEnabled = false,
  });

  static const SyncConfig empty = SyncConfig();

  final String? serverUrl;
  final String? userId;
  final String? email;
  final bool autoSyncEnabled;

  Uri? get parsedServerUri {
    final raw = serverUrl?.trim();
    if (raw == null || raw.isEmpty) {
      return null;
    }
    final uri = Uri.tryParse(raw);
    if (uri == null ||
        !(uri.scheme == 'http' || uri.scheme == 'https') ||
        uri.host.isEmpty) {
      return null;
    }
    return uri;
  }

  bool get hasValidServerUrl => parsedServerUri != null;

  SyncConfig copyWith({
    String? serverUrl,
    bool clearServerUrl = false,
    String? userId,
    bool clearUserId = false,
    String? email,
    bool clearEmail = false,
    bool? autoSyncEnabled,
  }) {
    return SyncConfig(
      serverUrl: clearServerUrl ? null : (serverUrl ?? this.serverUrl),
      userId: clearUserId ? null : (userId ?? this.userId),
      email: clearEmail ? null : (email ?? this.email),
      autoSyncEnabled: autoSyncEnabled ?? this.autoSyncEnabled,
    );
  }
}

/// Authenticated PocketBase session returned by sign-in or token refresh.
///
/// [token] MUST ONLY be stored in `CredentialStore` (never SQLite or logs).
final class SyncAuthSession {
  const SyncAuthSession({
    required this.token,
    required this.userId,
    required this.email,
  });

  final String token;
  final String userId;
  final String email;
}

final class SyncHealthResult {
  const SyncHealthResult({
    required this.ok,
    required this.code,
    required this.message,
  });

  final bool ok;
  final int code;
  final String message;
}

/// Per-collection sync cursor persisted in SQLite `sync_state`.
final class CollectionSyncCursor {
  const CollectionSyncCursor({
    required this.collection,
    this.lastPushedSeq,
    this.lastPulledSeq,
    this.lastOkAtMs,
    this.lastError,
  });

  final String collection;
  final String? lastPushedSeq;
  final String? lastPulledSeq;
  final int? lastOkAtMs;
  final String? lastError;
}

/// Wire representation of a `play_events` record exchanged with PocketBase.
final class RemotePlayEvent {
  const RemotePlayEvent({
    required this.clientId,
    required this.videoId,
    required this.titleSnapshot,
    this.artistSnapshot,
    required this.startedAtMs,
    this.endedAtMs,
    required this.activeMs,
    this.trackDurationMs = 0,
    required this.source,
    required this.offline,
    required this.outcome,
    required this.deviceId,
    required this.appVersion,
    required this.createdAtMs,
    required this.updatedAtMs,
    this.recordId,
    this.userId,
    this.serverUpdatedIso,
  });

  factory RemotePlayEvent.fromLocalRow(Map<String, Object?> row) {
    return RemotePlayEvent(
      clientId: row['id'] as String,
      videoId: row['video_id'] as String,
      titleSnapshot: row['title_snapshot'] as String,
      artistSnapshot: row['artist_snapshot'] as String?,
      startedAtMs: (row['started_at_ms'] as num).toInt(),
      endedAtMs: (row['ended_at_ms'] as num?)?.toInt(),
      activeMs: (row['active_ms'] as num?)?.toInt() ?? 0,
      trackDurationMs: (row['track_duration_ms'] as num?)?.toInt() ?? 0,
      source: AnalyticsSource.fromDbValue(row['source'] as String?),
      offline: ((row['offline'] as num?)?.toInt() ?? 0) != 0,
      outcome: PlayEventOutcome.fromDbValue(row['outcome'] as String?),
      deviceId: row['device_id'] as String,
      appVersion: (row['app_version'] as String?) ?? '1.0.0',
      createdAtMs: (row['created_at_ms'] as num).toInt(),
      updatedAtMs: (row['updated_at_ms'] as num).toInt(),
    );
  }

  factory RemotePlayEvent.fromRecordMap(Map<String, dynamic> map) {
    final rawEnded = map['ended_at_ms'];
    final endedInt = rawEnded is num ? rawEnded.toInt() : null;
    final rawArtist = map['artist_snapshot'];
    final artistStr = rawArtist is String && rawArtist.isNotEmpty
        ? rawArtist
        : null;
    final rawOffline = map['offline'];
    final offlineBool = rawOffline is bool
        ? rawOffline
        : (rawOffline is num ? rawOffline != 0 : false);

    return RemotePlayEvent(
      recordId: map['id'] is String ? map['id'] as String : null,
      userId: map['user'] is String ? map['user'] as String : null,
      clientId: (map['client_id'] as String?) ?? '',
      videoId: (map['video_id'] as String?) ?? '',
      titleSnapshot: (map['title_snapshot'] as String?) ?? '',
      artistSnapshot: artistStr,
      startedAtMs: (map['started_at_ms'] as num?)?.toInt() ?? 0,
      endedAtMs: (endedInt != null && endedInt > 0) ? endedInt : null,
      activeMs: (map['active_ms'] as num?)?.toInt() ?? 0,
      trackDurationMs: (map['track_duration_ms'] as num?)?.toInt() ?? 0,
      source: AnalyticsSource.fromDbValue(map['source'] as String?),
      offline: offlineBool,
      outcome: PlayEventOutcome.fromDbValue(map['outcome'] as String?),
      deviceId: (map['device_id'] as String?) ?? '',
      appVersion: (map['app_version'] as String?) ?? '1.0.0',
      createdAtMs: (map['created_at_ms'] as num?)?.toInt() ?? 0,
      updatedAtMs: (map['updated_at_ms'] as num?)?.toInt() ?? 0,
      serverUpdatedIso:
          map['updated'] is String && (map['updated'] as String).isNotEmpty
          ? map['updated'] as String
          : null,
    );
  }

  final String? recordId;
  final String? userId;
  final String clientId;
  final String videoId;
  final String titleSnapshot;
  final String? artistSnapshot;
  final int startedAtMs;
  final int? endedAtMs;
  final int activeMs;
  final int trackDurationMs;
  final AnalyticsSource source;
  final bool offline;
  final PlayEventOutcome outcome;
  final String deviceId;
  final String appVersion;
  final int createdAtMs;
  final int updatedAtMs;
  final String? serverUpdatedIso;

  Map<String, dynamic> toRecordBody({String? userId}) {
    final effectiveUser = userId ?? this.userId;
    return {
      if (effectiveUser != null && effectiveUser.isNotEmpty)
        'user': effectiveUser,
      'client_id': clientId,
      'video_id': videoId,
      'title_snapshot': titleSnapshot,
      'artist_snapshot': artistSnapshot ?? '',
      'started_at_ms': startedAtMs,
      'ended_at_ms': endedAtMs ?? 0,
      'active_ms': activeMs,
      'track_duration_ms': trackDurationMs,
      'source': source.name,
      'offline': offline,
      'outcome': outcome.name,
      'device_id': deviceId,
      'app_version': appVersion,
      'created_at_ms': createdAtMs,
      'updated_at_ms': updatedAtMs,
    };
  }
}

final class RemotePlayEventsPage {
  const RemotePlayEventsPage({
    required this.page,
    required this.perPage,
    required this.totalItems,
    required this.totalPages,
    required this.items,
  });

  final int page;
  final int perPage;
  final int totalItems;
  final int totalPages;
  final List<RemotePlayEvent> items;

  bool get hasMore => page < totalPages;
}

/// Wire representation of the user's LWW settings document (`user_settings` collection).
final class RemoteSettingsRecord {
  const RemoteSettingsRecord({
    this.recordId,
    this.userId,
    required this.deviceId,
    required this.updatedAtMs,
    required this.settingsJson,
    this.serverUpdatedIso,
  });

  factory RemoteSettingsRecord.fromRecordMap(Map<String, dynamic> map) {
    final rawPayload = map['settings_json'];
    Map<String, dynamic> parsedSettings = const {};
    if (rawPayload is Map<String, dynamic>) {
      parsedSettings = Map<String, dynamic>.from(rawPayload);
    } else if (rawPayload is Map) {
      parsedSettings = Map<String, dynamic>.from(rawPayload);
    } else if (rawPayload is String && rawPayload.trim().isNotEmpty) {
      final decoded = jsonDecode(rawPayload);
      if (decoded is Map) {
        parsedSettings = Map<String, dynamic>.from(decoded);
      }
    }

    return RemoteSettingsRecord(
      recordId: map['id'] is String ? map['id'] as String : null,
      userId: map['user'] is String ? map['user'] as String : null,
      deviceId: (map['device_id'] as String?) ?? '',
      updatedAtMs: (map['updated_at_ms'] as num?)?.toInt() ?? 0,
      settingsJson: Map.unmodifiable(parsedSettings),
      serverUpdatedIso:
          map['updated'] is String && (map['updated'] as String).isNotEmpty
          ? map['updated'] as String
          : null,
    );
  }

  final String? recordId;
  final String? userId;
  final String deviceId;
  final int updatedAtMs;
  final Map<String, dynamic> settingsJson;
  final String? serverUpdatedIso;

  Map<String, dynamic> toRecordBody({String? userId}) {
    final effectiveUser = userId ?? this.userId;
    return {
      if (effectiveUser != null && effectiveUser.isNotEmpty)
        'user': effectiveUser,
      'device_id': deviceId,
      'updated_at_ms': updatedAtMs,
      'settings_json': settingsJson,
    };
  }
}

/// Local snapshot of syncable LWW settings in SQLite `settings`.
final class LocalSettingsSnapshot {
  const LocalSettingsSnapshot({
    required this.values,
    required this.updatedAtMs,
    required this.deviceId,
  });

  final Map<String, dynamic> values;
  final int updatedAtMs;
  final String deviceId;
}

/// Result of one `SyncEngine.syncNow()` pass.
final class SyncRunResult {
  const SyncRunResult({
    required this.ok,
    this.pushedPlayEvents = 0,
    this.pulledPlayEvents = 0,
    this.settingsAction = SettingsSyncAction.unchanged,
    this.errorMessage,
    this.skipped = false,
    this.authExpired = false,
    required this.completedAtUtc,
  });

  final bool ok;
  final int pushedPlayEvents;
  final int pulledPlayEvents;
  final SettingsSyncAction settingsAction;
  final String? errorMessage;
  final bool skipped;
  final bool authExpired;
  final DateTime completedAtUtc;

  @override
  String toString() {
    if (skipped) {
      return 'SyncRunResult(skipped: ${errorMessage ?? "not ready"})';
    }
    if (!ok) {
      return 'SyncRunResult(error: $errorMessage)';
    }
    return 'SyncRunResult(ok, pushed: $pushedPlayEvents, pulled: $pulledPlayEvents, '
        'settings: ${settingsAction.name})';
  }
}

/// High-level sync status snapshot (`CONTRACTS.md` §5).
final class SyncStatus {
  const SyncStatus({
    this.phase = SyncPhase.unconfigured,
    this.lastSuccess,
    this.lastError,
    this.pendingPushRows = 0,
    this.lastRunResult,
  });

  static const SyncStatus initial = SyncStatus();

  final SyncPhase phase;
  final DateTime? lastSuccess;
  final String? lastError;
  final int pendingPushRows;
  final SyncRunResult? lastRunResult;

  SyncStatus copyWith({
    SyncPhase? phase,
    DateTime? lastSuccess,
    String? lastError,
    bool clearError = false,
    int? pendingPushRows,
    SyncRunResult? lastRunResult,
  }) {
    return SyncStatus(
      phase: phase ?? this.phase,
      lastSuccess: lastSuccess ?? this.lastSuccess,
      lastError: clearError ? null : (lastError ?? this.lastError),
      pendingPushRows: pendingPushRows ?? this.pendingPushRows,
      lastRunResult: lastRunResult ?? this.lastRunResult,
    );
  }
}
