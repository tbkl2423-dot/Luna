/// Profile-isolated ListenBrainz scrobbling state (`lib/state/`).
///
/// Ownership: `lib/state/`. Foundation-only reactivity (`ChangeNotifier`).
/// User tokens live exclusively in [ScrobbleSecretStore] (OS secure storage /
/// Windows DPAPI) — never in SQLite settings JSON or logs.
library;

import 'dart:async';

import 'package:flutter/foundation.dart';
import 'package:http/http.dart' as http;
import 'package:ytmusic_client/core/config/settings_store.dart';
import 'package:ytmusic_client/core/scrobble/listenbrainz_client.dart';
import 'package:ytmusic_client/core/scrobble/scrobble_config.dart';
import 'package:ytmusic_client/core/scrobble/scrobble_coordinator.dart';
import 'package:ytmusic_client/core/scrobble/scrobble_models.dart';
import 'package:ytmusic_client/core/scrobble/scrobble_secret_store.dart';
import 'package:ytmusic_client/core/storage/scrobble_dao.dart';
import 'package:ytmusic_client/state/commands.dart';

final class _ProfileScrobbleData {
  bool listenBrainzEnabled = false;
  String? listenBrainzUsername;
  String? listenBrainzToken;
  String listenBrainzBaseUrl = kDefaultListenBrainzBaseUrl;
}

final class ScrobbleState extends ChangeNotifier {
  ScrobbleState({
    required http.Client httpClient,
    required this._settingsStore,
    required this._secretStore,
    required this._activeProfileId,
    DateTime Function()? now,
  }) : _listenBrainz = ListenBrainzClient(httpClient: httpClient),
       _now = now ?? DateTime.now {
    _coordinator = ScrobbleCoordinator(
      activeProfileId: _activeProfileId,
      enabledProvidersForProfile: _enabledProvidersForProfile,
      sendNowPlaying: _deliverNowPlaying,
      submitScrobble: _deliverScrobble,
      onQueueChanged: () => unawaited(refreshPendingCount()),
      now: _now,
    );
  }

  final SettingsStore _settingsStore;
  final ScrobbleSecretStore _secretStore;
  final String Function() _activeProfileId;
  final ListenBrainzClient _listenBrainz;
  final DateTime Function() _now;

  late final ScrobbleCoordinator _coordinator;
  ScrobbleDao? _dao;

  final Map<String, _ProfileScrobbleData> _profiles = {};
  int _pendingQueueCount = 0;
  bool _busy = false;
  bool _disposed = false;

  ScrobbleCoordinator get coordinator => _coordinator;

  ScrobbleProfileStatus get status {
    final profileId = _activeProfileId();
    final data = _profiles[profileId];
    return ScrobbleProfileStatus(
      listenBrainzEnabled: data?.listenBrainzEnabled ?? false,
      listenBrainzConnected: data?.listenBrainzToken?.isNotEmpty ?? false,
      listenBrainzUsername: data?.listenBrainzUsername,
      listenBrainzBaseUrl:
          data?.listenBrainzBaseUrl ?? kDefaultListenBrainzBaseUrl,
      pendingQueueCount: _pendingQueueCount,
      busy: _busy,
    );
  }

  void attachDao(ScrobbleDao dao) {
    _dao = dao;
    _coordinator.attachDao(dao);
  }

  static String _settingsPrefix(String profileId) => 'scrobble.$profileId.';
  static String _secretKey(String profileId, String name) =>
      'sona_scrobble_${profileId}_$name';

  Future<void> reloadActiveProfile() async {
    if (_disposed) return;
    final profileId = _activeProfileId().trim();
    if (profileId.isEmpty) return;
    _coordinator.onProfileChanged();

    final data = _ProfileScrobbleData();
    try {
      final stored = await _settingsStore.readAll();
      if (_disposed) return;
      final prefix = _settingsPrefix(profileId);

      data.listenBrainzEnabled = stored['${prefix}listenBrainzEnabled'] == true;
      final lbUser = stored['${prefix}listenBrainzUsername']?.toString().trim();
      data.listenBrainzUsername = (lbUser != null && lbUser.isNotEmpty)
          ? lbUser
          : null;
      final lbBase = stored['${prefix}listenBrainzBaseUrl']?.toString().trim();
      data.listenBrainzBaseUrl = (lbBase != null && lbBase.isNotEmpty)
          ? lbBase
          : kDefaultListenBrainzBaseUrl;

      data.listenBrainzToken = await _secretStore.readSecret(
        _secretKey(profileId, 'lb_token'),
      );
    } catch (_) {
      // Non-fatal; leave profile disconnected if secure storage is unavailable.
    }

    if (_disposed) return;
    _profiles[profileId] = data;
    await refreshPendingCount();
    if (!_disposed) notifyListeners();
    if (_enabledProvidersForProfile(profileId).isNotEmpty) {
      unawaited(_coordinator.flushPending(profileId: profileId));
    }
  }

  Future<void> refreshPendingCount() async {
    final dao = _dao;
    final profileId = _activeProfileId().trim();
    if (_disposed || dao == null || profileId.isEmpty) {
      _pendingQueueCount = 0;
      if (!_disposed) notifyListeners();
      return;
    }
    try {
      final next = await dao.pendingCount(profileId: profileId);
      if (!_disposed && next != _pendingQueueCount) {
        _pendingQueueCount = next;
        notifyListeners();
      }
    } catch (_) {
      // Ignore transient DB read errors.
    }
  }

  Future<void> _persistProfileMeta(
    String profileId,
    _ProfileScrobbleData data,
  ) async {
    final prefix = _settingsPrefix(profileId);
    await _settingsStore.writeAll({
      '${prefix}listenBrainzEnabled': data.listenBrainzEnabled,
      '${prefix}listenBrainzUsername': data.listenBrainzUsername ?? '',
      '${prefix}listenBrainzBaseUrl': data.listenBrainzBaseUrl,
    });
  }

  _ProfileScrobbleData _ensureProfile(String profileId) =>
      _profiles.putIfAbsent(profileId, _ProfileScrobbleData.new);

  Future<CommandResult> connectListenBrainz({
    required String token,
    String? baseUrl,
  }) async {
    final profileId = _activeProfileId().trim();
    if (profileId.isEmpty) {
      return const CommandFailure(InvalidState('No active profile.'));
    }
    final cleanToken = token.trim();
    final cleanBase = (baseUrl ?? '').trim().isEmpty
        ? kDefaultListenBrainzBaseUrl
        : baseUrl!.trim();
    _setBusy(true);
    try {
      final username = await _listenBrainz.validateToken(
        token: cleanToken,
        baseUrl: cleanBase,
      );
      if (_disposed) return const CommandFailure(InvalidState('Disposed.'));
      final data = _ensureProfile(profileId);
      data.listenBrainzToken = cleanToken;
      data.listenBrainzUsername = username;
      data.listenBrainzBaseUrl = cleanBase;
      data.listenBrainzEnabled = true;
      await _secretStore.writeSecret(
        _secretKey(profileId, 'lb_token'),
        cleanToken,
      );
      await _persistProfileMeta(profileId, data);
      notifyListeners();
      unawaited(_coordinator.flushPending(profileId: profileId));
      return CommandSuccess<String>(username);
    } on ScrobbleApiException catch (e) {
      return CommandFailure(AuthRequired(e.message));
    } catch (e) {
      return CommandFailure(
        NetworkFailure('Could not verify ListenBrainz token: $e'),
      );
    } finally {
      _setBusy(false);
    }
  }

  Future<CommandResult> setListenBrainzEnabled(bool enabled) async {
    final profileId = _activeProfileId().trim();
    if (profileId.isEmpty) {
      return const CommandFailure(InvalidState('No active profile.'));
    }
    final data = _ensureProfile(profileId);
    data.listenBrainzEnabled = enabled;
    await _persistProfileMeta(profileId, data);
    if (!_disposed) notifyListeners();
    if (enabled) {
      unawaited(_coordinator.flushPending(profileId: profileId));
    }
    return CommandSuccess<bool>(enabled);
  }

  Future<CommandResult> disconnectListenBrainz() async {
    final profileId = _activeProfileId().trim();
    if (profileId.isEmpty) return const CommandSuccess<void>();
    final data = _ensureProfile(profileId);
    data.listenBrainzEnabled = false;
    data.listenBrainzToken = null;
    data.listenBrainzUsername = null;
    await _secretStore.deleteSecret(_secretKey(profileId, 'lb_token'));
    await _persistProfileMeta(profileId, data);
    await _dao?.clearProfile(
      profileId: profileId,
      provider: ScrobbleProvider.listenBrainz,
    );
    await refreshPendingCount();
    if (!_disposed) notifyListeners();
    return const CommandSuccess<void>();
  }

  Future<int> flushPendingQueue({bool ignoreBackoff = true}) async {
    final flushed = await _coordinator.flushPending(
      profileId: _activeProfileId(),
      ignoreBackoff: ignoreBackoff,
    );
    await refreshPendingCount();
    return flushed;
  }

  List<ScrobbleProvider> _enabledProvidersForProfile(String profileId) {
    final data = _profiles[profileId];
    if (data == null) return const [];
    if (data.listenBrainzEnabled &&
        (data.listenBrainzToken?.isNotEmpty ?? false)) {
      return const [ScrobbleProvider.listenBrainz];
    }
    return const [];
  }

  Future<void> _deliverNowPlaying(String profileId, ScrobbleTrack track) async {
    final data = _profiles[profileId];
    if (data == null) return;
    if (data.listenBrainzEnabled &&
        (data.listenBrainzToken?.isNotEmpty ?? false)) {
      await _listenBrainz
          .submitPlayingNow(
            token: data.listenBrainzToken!,
            track: track,
            baseUrl: data.listenBrainzBaseUrl,
          )
          .catchError((_) {});
    }
  }

  Future<void> _deliverScrobble(
    String profileId,
    ScrobbleProvider provider,
    ScrobbleTrack track,
  ) async {
    final data = _profiles[profileId];
    if (data == null) return;
    switch (provider) {
      case ScrobbleProvider.listenBrainz:
        final token = data.listenBrainzToken;
        if (token == null || token.isEmpty) return;
        await _listenBrainz.submitSingle(
          token: token,
          track: track,
          baseUrl: data.listenBrainzBaseUrl,
        );
    }
  }

  void _setBusy(bool value) {
    if (_disposed || _busy == value) return;
    _busy = value;
    notifyListeners();
  }

  @override
  void dispose() {
    if (_disposed) return;
    _disposed = true;
    unawaited(_coordinator.dispose());
    super.dispose();
  }
}
