/// Local SQLite analytics summaries read state + cached top-artist photos/browseIds (`CONTRACTS.md` §6.6).
///
/// Ownership: `lib/state/`. Foundation-only reactivity (`ChangeNotifier`).
/// Forwards all aggregation queries to `lib/core/storage/` DAOs; UI holds zero SQL.
library;

import 'dart:async';

import 'package:flutter/foundation.dart';
import 'package:ytmusic_client/core/analytics/analytics_models.dart';
import 'package:ytmusic_client/core/config/settings_store.dart';
import 'package:ytmusic_client/core/innertube/browse_adapter.dart';
import 'package:ytmusic_client/core/innertube/models/models.dart';
import 'package:ytmusic_client/core/innertube/saved_account.dart';
import 'package:ytmusic_client/core/storage/analytics_dao.dart';
import 'package:ytmusic_client/core/storage/app_database.dart';
import 'package:ytmusic_client/core/storage/track_dao.dart';
import 'package:ytmusic_client/state/commands.dart';

/// Lo que esa cuenta conto del año en su propia pagina (el Replay de Apple Music): minutos y veces, tal cual.
typedef RepasoAjeno = ({
  String anio,
  String leido,
  List<({String nombre, int minutos})> artistas,
  List<({String titulo, String artista, int veces, Track? track})> canciones,
  List<({String nombre, int minutos})> listas,
  List<String> generos,
});

/// Otra cuenta de musica conectada (Apple Music, Spotify...): lo que oyes con ella tambien cuenta.
typedef CuentaDeMusica = ({String id, String nombre, RepasoAjeno? repaso});

final class AnalyticsState extends ChangeNotifier {
  AnalyticsState({
    DateTime Function()? now,
    SettingsStore? settingsStore,
    Future<ArtistProfileCacheEntry?> Function(String artistName)?
    resolveArtistProfile,
    List<SavedAccount> Function()? getAccounts,
    SavedAccount? Function()? getActiveAccount,
    Set<String> Function()? getKnownAccountIds,
    Future<void> Function()? beforeClearData,
  }) : _now = now ?? DateTime.now {
    _settingsStore = settingsStore;
    _resolveArtistProfile = resolveArtistProfile;
    _getAccounts = getAccounts;
    _getActiveAccount = getActiveAccount;
    _getKnownAccountIds = getKnownAccountIds;
    _beforeClearData = beforeClearData;
  }

  static const int recentSessionsPageSize = 10;
  static const String _artistCacheKey = 'artistProfileCache';
  static const String _accountListeningSecondsKey = 'accountListeningSeconds';

  final DateTime Function() _now;
  late final SettingsStore? _settingsStore;
  late final Future<ArtistProfileCacheEntry?> Function(String artistName)?
  _resolveArtistProfile;
  late final List<SavedAccount> Function()? _getAccounts;
  late final SavedAccount? Function()? _getActiveAccount;
  late final Set<String> Function()? _getKnownAccountIds;
  late final Future<void> Function()? _beforeClearData;

  AppDatabase? _database;
  AnalyticsDao? _analyticsDao;
  TrackDao? _trackDao;
  bool _disposed = false;

  int _refreshId = 0;
  int _sessionsPageRequestId = 0;
  int _recentSessionsPage = 0;
  int _totalRecentSessions = 0;
  bool _loadingSessionsPage = false;
  List<ListeningSessionRecord> _pagedRecentSessions = const [];

  /// Con este nombre se guarda lo que se oye con cada cuenta que no es de YouTube.
  static String idAjena(String plataforma) => 'luna:$plataforma';
  static final Set<String> idsAjenos = {
    for (final p in const ['apple', 'spotify', 'deezer', 'amazon']) idAjena(p),
  };
  List<CuentaDeMusica> _ajenas = const [];
  List<SavedAccount> _cuentasAjenas = const [];
  String? _ajenaActiva;

  /// Las otras cuentas, con su [idAjena].
  List<SavedAccount> get cuentasAjenas => _cuentasAjenas;

  /// La que esta puesta ahora, o null si es la de YouTube.
  String? get cuentaAjenaActiva => _ajenaActiva;

  /// Lo que contaron sus cuentas, de la elegida en el filtro o de todas.
  List<({String nombre, RepasoAjeno repaso})> get repasos => [
    for (final c in _ajenas)
      if (c.repaso case final r?
          when allAccounts || _selectedAccountId == idAjena(c.id))
        (nombre: c.nombre, repaso: r),
  ];

  void ponerCuentasAjenas(List<CuentaDeMusica> cuentas, String? activa) {
    if (_disposed) return;
    _ajenas = cuentas;
    _ajenaActiva = activa == null ? null : idAjena(activa);
    _cuentasAjenas = List.unmodifiable([
      for (final c in cuentas)
        SavedAccount(
          id: idAjena(c.id),
          displayName: c.nombre,
          addedAt: DateTime.fromMillisecondsSinceEpoch(0, isUtc: true),
        ),
    ]);
    unawaited(syncSavedAccounts());
    if (cuentas.any((c) => c.repaso != null)) {
      unawaited(hydrateTopArtistProfiles());
    }
  }

  List<SavedAccount> get _todas => [
    ...?_getAccounts?.call(),
    ..._cuentasAjenas,
  ];

  String? _selectedAccountId;
  String? get selectedAccountId => _selectedAccountId;
  bool get allAccounts => _selectedAccountId == null;
  bool get hasActiveAccount => _getActiveAccount?.call() != null;
  int get recentSessionsPage => _recentSessionsPage;
  int get totalRecentSessions => _totalRecentSessions;
  int get totalRecentSessionPages => _totalRecentSessions <= 0
      ? 1
      : ((_totalRecentSessions - 1) ~/ recentSessionsPageSize) + 1;
  bool get hasPreviousSessionsPage => _recentSessionsPage > 0;
  bool get hasNextSessionsPage =>
      _recentSessionsPage + 1 < totalRecentSessionPages;
  bool get loadingSessionsPage => _loadingSessionsPage;
  List<ListeningSessionRecord> get pagedRecentSessions => _pagedRecentSessions;
  String? _lastScope;
  Set<String>? _lastRefreshedAccountIds;
  String? _homeOwner;
  List<ListeningSessionRecord> _homeSessions = const [];
  List<ListeningSessionRecord> get homeSessions {
    final active = _getActiveAccount?.call();
    return active != null && _homeOwner == active.id ? _homeSessions : const [];
  }

  Future<void> selectAccount(String? id) async {
    if (id == _selectedAccountId ||
        (id != null && !_todas.any((a) => a.id == id))) {
      return;
    }
    _selectedAccountId = id;
    _recentSessionsPage = 0;
    // Keep the previous snapshot visible while the scoped SQLite query runs
    // (~5ms) so switching accounts never flashes an intermediate all-zero frame.
    if (!(_database?.isOpen ?? false)) {
      _totalRecentSessions = 0;
      _pagedRecentSessions = const [];
      _current = AnalyticsSummary.empty(timeframe: _timeframe);
    }
    await refresh();
  }

  AnalyticsSummary _current = AnalyticsSummary.empty();
  AnalyticsTimeframe _timeframe = AnalyticsTimeframe.allTime;
  int? _customFromMs;
  int? _customToMs;
  bool _loading = false;
  int _cachedTrackCount = 0;
  CommandResult? _lastResult;

  final Map<String, ArtistProfileCacheEntry> _artistProfiles = {};
  final Set<String> _artistLookupInFlight = <String>{};
  final Map<String, int> _accountListeningSeconds = {};
  final Map<String, int> _accountListeningRemainderMs = {};
  bool _accountListeningRestoredFromStore = false;
  bool _hadPersistedAccountListeningKey = false;
  Future<void>? _accountPersistChain;

  AnalyticsSummary get current => _current;
  AnalyticsTimeframe get timeframe => _timeframe;
  bool get loading => _loading;
  String? get databasePath => _database?.path;
  int get schemaVersion => _database?.version ?? 0;
  String? get deviceId => _database?.deviceId;
  int get cachedTrackCount => _cachedTrackCount;
  String get phaseLabel =>
      'Phase 3 (SQLite active-listening log, DAO aggregations & summaries)';
  CommandResult? get lastResult => _lastResult;

  /// The comparison card needs at least two saved accounts.
  bool get showPerAccountAnalytics => _todas.length > 1;

  /// Persisted per-account listening seconds (`accountId -> totalListenedSeconds`).
  Map<String, int> get accountListeningSeconds =>
      Map<String, int>.unmodifiable(_accountListeningSeconds);

  /// UI-ready per-account listening breakdown sorted descending by listened duration.
  /// Contains only currently saved accounts; removed accounts are excluded.
  List<AccountListeningBreakdown> get accountBreakdowns {
    final accounts = _todas;
    if (accounts.isEmpty) return const [];
    final activeId = _ajenaActiva ?? _getActiveAccount?.call()?.id;

    var totalMs = 0;
    final perAccountMs = <String, int>{};
    for (final account in accounts) {
      final raw =
          _current.plays == 0 && _timeframe == AnalyticsTimeframe.allTime
          ? (_accountListeningSeconds[account.id] ?? 0) * 1000
          : _current
                    .accountDurations[(account.id, 'youtubeMusic')]
                    ?.inMilliseconds ??
                0;
      final clamped = raw < 0 ? 0 : raw;
      perAccountMs[account.id] = clamped;
      totalMs += clamped;
    }

    final remaining = _current.totalListenedMs - totalMs;
    if (remaining > 0) totalMs += remaining;
    final indexed = accounts.indexed.toList();
    indexed.sort((a, b) {
      final secA = perAccountMs[a.$2.id] ?? 0;
      final secB = perAccountMs[b.$2.id] ?? 0;
      final cmp = secB.compareTo(secA);
      if (cmp != 0) return cmp;
      final activeA = a.$2.id == activeId ? 0 : 1;
      final activeB = b.$2.id == activeId ? 0 : 1;
      if (activeA != activeB) return activeA.compareTo(activeB);
      return a.$1.compareTo(b.$1);
    });

    return List<AccountListeningBreakdown>.unmodifiable([
      for (final entry in indexed)
        () {
          final account = entry.$2;
          final ms = perAccountMs[account.id] ?? 0;
          final ratio = totalMs > 0 ? (ms / totalMs).clamp(0.0, 1.0) : 0.0;
          final name = account.displayName.trim().isNotEmpty
              ? account.displayName.trim()
              : (account.handleOrEmail?.trim() ?? '');
          return AccountListeningBreakdown(
            accountId: account.id,
            displayName: name,
            handleOrEmail: account.handleOrEmail,
            avatarUrl: account.avatarUrl,
            listenedDuration: Duration(milliseconds: ms),
            shareRatio: ratio.isFinite ? ratio : 0.0,
            isActive: account.id == activeId,
          );
        }(),
      if (remaining > 0)
        AccountListeningBreakdown(
          accountId: '__unassigned__',
          displayName: '',
          handleOrEmail: null,
          avatarUrl: null,
          listenedDuration: Duration(milliseconds: remaining),
          shareRatio: remaining / totalMs,
          isActive: false,
        ),
    ]);
  }

  /// Restores persisted `accountId -> totalListenedSeconds` from `SettingsStore`
  /// (zero SQLite schema bump, 100% backwards-compatible).
  Future<void> restoreAccountListening() async {
    final store = _settingsStore;
    if (store == null || _disposed) return;
    try {
      final stored = await store.readAll();
      final raw = stored[_accountListeningSecondsKey];
      _accountListeningRestoredFromStore = true;
      if (raw is Map) {
        _hadPersistedAccountListeningKey = true;
        var changed = false;
        for (final entry in raw.entries) {
          final id = entry.key.toString().trim();
          final value = entry.value;
          if (id.isEmpty || value is! num) continue;
          final seconds = value.toInt();
          if (seconds < 0) continue;
          if (_accountListeningSeconds[id] != seconds) {
            _accountListeningSeconds[id] = seconds;
            changed = true;
          }
        }
        if (changed && !_disposed) {
          notifyListeners();
        }
      }
    } catch (_) {
      // Best-effort restore; never blocks startup.
    }
  }

  /// Attributes active listening milliseconds to [accountId], carrying sub-second
  /// remainders cleanly into whole seconds and persisting `Map<String, int>`.
  Future<void> recordAccountListeningMs(String accountId, int deltaMs) {
    final id = accountId.trim();
    if (_disposed || id.isEmpty || deltaMs <= 0) {
      return Future<void>.value();
    }
    final combinedMs = (_accountListeningRemainderMs[id] ?? 0) + deltaMs;
    final wholeSeconds = combinedMs ~/ 1000;
    _accountListeningRemainderMs[id] = combinedMs % 1000;
    if (wholeSeconds <= 0) {
      return Future<void>.value();
    }
    return recordAccountListening(id, Duration(seconds: wholeSeconds));
  }

  /// Attributes active listening [delta] to [accountId] and persists to `SettingsStore`.
  Future<void> recordAccountListening(String accountId, Duration delta) {
    final id = accountId.trim();
    final seconds = delta.inSeconds;
    if (_disposed || id.isEmpty || seconds <= 0) {
      return Future<void>.value();
    }
    _accountListeningSeconds[id] =
        (_accountListeningSeconds[id] ?? 0) + seconds;
    _hadPersistedAccountListeningKey = true;
    notifyListeners();
    return _enqueueAccountListeningPersist();
  }

  /// Synchronizes saved-account changes (e.g., account added, switched, or signed out).
  /// Preserves persisted per-account listening buckets so signing back into the
  /// same account restores its listening duration cleanly (only explicit
  /// [clearAllData] wipes persisted history).
  Future<void> syncSavedAccounts() {
    if (_disposed) return Future<void>.value();
    final scope = _getActiveAccount?.call()?.id;
    if (_lastScope != scope) {
      _lastScope = scope;
      if (_homeOwner != scope) {
        _homeOwner = null;
        _homeSessions = const [];
      }
    }
    final savedIds = _todas.map((a) => a.id).toSet();
    final lostSelected = !allAccounts && !savedIds.contains(_selectedAccountId);
    final savedSetChanged =
        allAccounts &&
        savedIds.isNotEmpty &&
        _lastRefreshedAccountIds != null &&
        (_lastRefreshedAccountIds!.length != savedIds.length ||
            !_lastRefreshedAccountIds!.containsAll(savedIds));
    // The profile loader already refreshes Home on account switches. Refresh
    // statistics when the active filter disappears or the visible saved-account
    // set changes after an initial refresh has completed.
    if (lostSelected) {
      _selectedAccountId = null;
      _recentSessionsPage = 0;
      if (_database?.isOpen ?? false) {
        unawaited(refresh());
      } else {
        _current = AnalyticsSummary.empty(timeframe: _timeframe);
      }
    } else if (savedSetChanged && (_database?.isOpen ?? false)) {
      unawaited(refresh());
    }
    notifyListeners();
    return Future<void>.value();
  }

  /// Reassigns provisional listening records from [fromAccountId] to
  /// [toAccountId] when a sign-in adopts a previously remembered account ID.
  Future<void> adoptAccountId(String fromAccountId, String toAccountId) async {
    final from = fromAccountId.trim();
    final to = toAccountId.trim();
    if (_disposed || from.isEmpty || to.isEmpty || from == to) return;
    final dao = _analyticsDao;
    if (dao != null && (_database?.isOpen ?? false)) {
      try {
        await dao.reassignAccountId(fromAccountId: from, toAccountId: to);
      } catch (_) {
        // Non-fatal migration.
      }
    }
    final movedSec = _accountListeningSeconds.remove(from) ?? 0;
    final movedRem = _accountListeningRemainderMs.remove(from) ?? 0;
    if (movedSec > 0 || movedRem > 0) {
      _accountListeningSeconds[to] =
          (_accountListeningSeconds[to] ?? 0) + movedSec;
      _accountListeningRemainderMs[to] =
          (_accountListeningRemainderMs[to] ?? 0) + movedRem;
      if (_accountListeningRemainderMs[to]! >= 1000) {
        _accountListeningSeconds[to] =
            (_accountListeningSeconds[to] ?? 0) +
            (_accountListeningRemainderMs[to]! ~/ 1000);
        _accountListeningRemainderMs[to] =
            _accountListeningRemainderMs[to]! % 1000;
      }
      await _enqueueAccountListeningPersist();
    }
    if (!_disposed && (_database?.isOpen ?? false)) {
      unawaited(refresh());
    }
  }

  AnalyticsDao _scopedDao(AnalyticsDao dao) {
    final filter = _selectedAccountId;
    if (filter != null) return dao.forAccount(filter);
    final accounts = _todas;
    if (accounts.isEmpty) return dao;
    return dao.forVisibleAccounts(accounts.map((a) => a.id));
  }

  Future<void> _reconcileOrphanedSingleAccount(AnalyticsDao dao) async {
    final accounts = _getAccounts?.call() ?? const <SavedAccount>[];
    if (accounts.length != 1) return;
    final activeId = accounts.single.id.trim();
    if (activeId.isEmpty) return;
    final knownIds = _getKnownAccountIds?.call() ?? {activeId};
    // Only merge orphaned pre-registry account IDs when no second distinct
    // account has ever been registered on this device.
    if (knownIds.length != 1 || !knownIds.contains(activeId)) return;
    try {
      await dao.reassignOrphanedAccountsTo(
        targetAccountId: activeId,
        protectedAccountIds: {...knownIds, ...idsAjenos},
      );
    } catch (_) {
      // Non-fatal reconciliation.
    }
    var mergedSeconds = 0;
    final orphanedKeys = _accountListeningSeconds.keys
        .where((id) => !knownIds.contains(id) && !idsAjenos.contains(id))
        .toList(growable: false);
    for (final key in orphanedKeys) {
      mergedSeconds += _accountListeningSeconds.remove(key) ?? 0;
      _accountListeningRemainderMs.remove(key);
    }
    if (mergedSeconds > 0) {
      _accountListeningSeconds[activeId] =
          (_accountListeningSeconds[activeId] ?? 0) + mergedSeconds;
      _hadPersistedAccountListeningKey = true;
      await _enqueueAccountListeningPersist();
    }
  }

  Future<void> _maybeSeedLegacyAccountListening(
    AnalyticsSummary summary,
  ) async {
    if (_disposed ||
        !_accountListeningRestoredFromStore ||
        _hadPersistedAccountListeningKey ||
        _accountListeningSeconds.isNotEmpty) {
      return;
    }
    final accounts = _getAccounts?.call() ?? const <SavedAccount>[];
    if (accounts.length != 1) return;
    final legacySeconds = summary.activeListening.inSeconds;
    if (legacySeconds <= 0) return;

    _accountListeningSeconds[accounts.single.id] = legacySeconds;
    _hadPersistedAccountListeningKey = true;
    await _enqueueAccountListeningPersist();
  }

  Future<void> _enqueueAccountListeningPersist() {
    final snapshot = Map<String, int>.from(_accountListeningSeconds);
    Future<void> run() async {
      final store = _settingsStore;
      if (store == null) return;
      try {
        await store.writeAll({_accountListeningSecondsKey: snapshot});
      } catch (_) {
        // Non-fatal persistence error; keep in-memory totals intact.
      }
    }

    final previous = _accountPersistChain;
    final next = previous == null ? run() : previous.then((_) => run());
    late final Future<void> tail;
    tail = next.catchError((_) {}).whenComplete(() {
      if (identical(_accountPersistChain, tail)) {
        _accountPersistChain = null;
      }
    });
    _accountPersistChain = tail;
    return next;
  }

  ArtistProfileCacheEntry? artistProfileFor(String artistName) {
    final key = BrowseAdapter.extractPrimaryArtistName(artistName)
        .toLowerCase();
    if (key.isEmpty) return null;
    return _artistProfiles[key];
  }

  /// Restores cached `{artistName -> {browseId, avatarUrl}}` from `SettingsStore`
  /// (zero SQLite schema bump).
  Future<void> restoreArtistCache() async {
    final store = _settingsStore;
    if (store == null || _disposed) return;
    try {
      final stored = await store.readAll();
      final raw = stored[_artistCacheKey];
      if (raw is Map) {
        var changed = false;
        for (final entry in raw.entries) {
          final k = entry.key.toString().trim().toLowerCase();
          if (k.isEmpty || entry.value is! Map) continue;
          final parsed = ArtistProfileCacheEntry.fromJson(
            Map<String, dynamic>.from(entry.value as Map),
          );
          if (parsed.browseId != null || parsed.avatarUrl != null) {
            _artistProfiles[k] = parsed;
            changed = true;
          }
        }
        if (changed && !_disposed) {
          notifyListeners();
        }
      }
    } catch (_) {
      // Best-effort cache restore; never blocks startup.
    }
  }

  /// Lazily resolves & caches circular artist avatars + `browseId`s for the current
  /// `topArtists` list without blocking analytics UI rendering.
  Future<void> hydrateTopArtistProfiles() async {
    final resolver = _resolveArtistProfile;
    if (resolver == null || _disposed) {
      return;
    }

    var persistedAny = false;
    for (final nombre in [
      for (final a in _current.topArtists.take(10)) a.artistName,
      for (final c in _ajenas)
        if (c.repaso case final r?)
          for (final a in r.artistas.take(10)) a.nombre,
    ]) {
      if (_disposed) break;
      final primary = BrowseAdapter.extractPrimaryArtistName(nombre);
      final key = primary.toLowerCase();
      if (key.isEmpty) continue;
      if (_artistProfiles.containsKey(key) || !_artistLookupInFlight.add(key)) {
        continue;
      }
      try {
        final resolved = await resolver(primary);
        if (_disposed) break;
        if (resolved != null &&
            (resolved.avatarUrl != null || resolved.browseId != null)) {
          _artistProfiles[key] = resolved;
          persistedAny = true;
          notifyListeners();
        }
      } catch (_) {
        // Best-effort lookup; keep fallback artwork cleanly.
      } finally {
        _artistLookupInFlight.remove(key);
      }
    }

    if (persistedAny && !_disposed) {
      await _persistArtistCache();
    }
  }

  Future<void> _persistArtistCache() async {
    final store = _settingsStore;
    if (store == null) return;
    try {
      final encoded = <String, dynamic>{
        for (final e in _artistProfiles.entries) e.key: e.value.toJson(),
      };
      await store.writeAll({_artistCacheKey: encoded});
    } catch (_) {
      // Non-fatal cache write error.
    }
  }

  void attachDatabase({
    required AppDatabase database,
    required AnalyticsDao analyticsDao,
    required TrackDao trackDao,
  }) {
    _database = database;
    _analyticsDao = analyticsDao;
    _trackDao = trackDao;
  }

  Future<CommandResult> setTimeframe(AnalyticsTimeframe timeframe) async {
    _timeframe = timeframe;
    _recentSessionsPage = 0;
    if (timeframe != AnalyticsTimeframe.custom) {
      _customFromMs = null;
      _customToMs = null;
    }
    return refresh();
  }

  (int? fromMs, int? toMs) _effectiveRangeBounds() {
    final (_, _, effFromMs, effToMs) = AnalyticsDao.resolveRange(
      timeframe: _timeframe,
      nowUtc: _now().toUtc(),
      customFromMs: _customFromMs,
      customToMs: _customToMs,
    );
    return (effFromMs, effToMs);
  }

  Future<void> goToRecentSessionsPage(int page) async {
    final dao = _analyticsDao;
    if (dao == null || _disposed || !(_database?.isOpen ?? false)) return;
    final maxPage = totalRecentSessionPages - 1;
    final target = page.clamp(0, maxPage);
    if (target == _recentSessionsPage && _pagedRecentSessions.isNotEmpty) {
      return;
    }

    final req = ++_sessionsPageRequestId;
    _recentSessionsPage = target;
    _loadingSessionsPage = true;
    notifyListeners();

    try {
      final scoped = _scopedDao(dao);
      final (effFromMs, effToMs) = _effectiveRangeBounds();
      final total = await scoped.countRecentSessions(
        fromMs: effFromMs,
        toMs: effToMs,
      );
      final effectiveMaxPage = total <= 0
          ? 0
          : ((total - 1) ~/ recentSessionsPageSize);
      final clampedPage = target.clamp(0, effectiveMaxPage);
      final rows = await scoped.recentSessions(
        limit: recentSessionsPageSize,
        offset: clampedPage * recentSessionsPageSize,
        fromMs: effFromMs,
        toMs: effToMs,
      );
      if (_disposed || req != _sessionsPageRequestId) return;
      _totalRecentSessions = total;
      _recentSessionsPage = clampedPage;
      _pagedRecentSessions = rows;
      _loadingSessionsPage = false;
      notifyListeners();
    } catch (_) {
      if (_disposed || req != _sessionsPageRequestId) return;
      _loadingSessionsPage = false;
      notifyListeners();
    }
  }

  Future<void> nextRecentSessionsPage() =>
      goToRecentSessionsPage(_recentSessionsPage + 1);

  Future<void> previousRecentSessionsPage() =>
      goToRecentSessionsPage(_recentSessionsPage - 1);

  Future<CommandResult> clearAllData() async {
    final dao = _analyticsDao;
    if (dao == null || _disposed || !(_database?.isOpen ?? false)) {
      const result = CommandFailure(
        StorageFailure('Analytics database is not open.'),
      );
      _lastResult = result;
      if (!_disposed) notifyListeners();
      return result;
    }

    final request = ++_refreshId;
    ++_sessionsPageRequestId;
    _loading = true;
    _loadingSessionsPage = false;
    if (!_disposed) notifyListeners();

    try {
      await _beforeClearData?.call();
      await dao.clearAllData();
      _accountListeningSeconds.clear();
      _accountListeningRemainderMs.clear();
      _hadPersistedAccountListeningKey = true;
      await _enqueueAccountListeningPersist();
      if (_disposed || request != _refreshId) {
        return const CommandSuccess<void>();
      }
      _recentSessionsPage = 0;
      _totalRecentSessions = 0;
      _pagedRecentSessions = const [];
      _homeSessions = const [];
      _current = AnalyticsSummary.empty(timeframe: _timeframe);
      _loading = false;
      const result = CommandSuccess<void>();
      _lastResult = result;
      notifyListeners();
      return result;
    } catch (e) {
      if (_disposed || request != _refreshId) {
        return CommandFailure(StorageFailure('$e'));
      }
      _loading = false;
      final result = CommandFailure(
        StorageFailure('Failed to clear analytics data: $e'),
      );
      _lastResult = result;
      notifyListeners();
      return result;
    }
  }

  Future<CommandResult> refresh() async {
    final dao = _analyticsDao;
    final trackDao = _trackDao;
    if (dao == null || _disposed || !(_database?.isOpen ?? false)) {
      const result = CommandFailure(
        StorageFailure('Analytics database is not open.'),
      );
      _lastResult = result;
      if (!_disposed) notifyListeners();
      return result;
    }

    final request = ++_refreshId;
    final pageRequest = ++_sessionsPageRequestId;
    _loading = true;
    if (!_disposed) notifyListeners();

    try {
      await _reconcileOrphanedSingleAccount(dao);
      if (_disposed || request != _refreshId) {
        return const CommandSuccess<void>();
      }
      final active = _getActiveAccount?.call();
      final savedIds = _todas.map((a) => a.id).toSet();
      final scoped = _scopedDao(dao);
      final (effFromMs, effToMs) = _effectiveRangeBounds();
      final summary = await scoped.loadSummary(
        timeframe: _timeframe,
        fromMs: _customFromMs,
        toMs: _customToMs,
      );
      final totalCount = await scoped.countRecentSessions(
        fromMs: effFromMs,
        toMs: effToMs,
      );
      final maxPage = totalCount <= 0
          ? 0
          : ((totalCount - 1) ~/ recentSessionsPageSize);
      final safePage = _recentSessionsPage.clamp(0, maxPage);
      final pagedRows = await scoped.recentSessions(
        limit: recentSessionsPageSize,
        offset: safePage * recentSessionsPageSize,
        fromMs: effFromMs,
        toMs: effToMs,
      );
      final homeSessions = active == null
          ? const <ListeningSessionRecord>[]
          // Lo oido con la otra cuenta tambien sale en Inicio.
          : await (_cuentasAjenas.isEmpty
                    ? dao.forAccount(active.id)
                    : dao.forVisibleAccounts([
                        active.id,
                        for (final c in _cuentasAjenas) c.id,
                      ]))
                .recentSessions();
      final trackCount = await trackDao?.countTracks() ?? 0;
      if (_disposed || request != _refreshId) {
        return const CommandSuccess<void>();
      }
      _lastRefreshedAccountIds = savedIds;
      _homeOwner = active?.id;
      _homeSessions = homeSessions;
      _current = summary;
      if (pageRequest == _sessionsPageRequestId) {
        _totalRecentSessions = totalCount;
        _recentSessionsPage = safePage;
        _pagedRecentSessions = pagedRows;
        _loadingSessionsPage = false;
      }
      _cachedTrackCount = trackCount;
      _loading = false;
      if (allAccounts && _timeframe == AnalyticsTimeframe.allTime) {
        await _maybeSeedLegacyAccountListening(summary);
        if (_disposed || request != _refreshId) {
          return const CommandSuccess<void>();
        }
      }
      final result = CommandSuccess<AnalyticsSummary>(summary);
      _lastResult = result;
      notifyListeners();
      unawaited(hydrateTopArtistProfiles());
      return result;
    } catch (e) {
      if (_disposed || request != _refreshId) {
        return CommandFailure(StorageFailure('$e'));
      }
      _loading = false;
      final result = CommandFailure(
        StorageFailure('Failed to query analytics summary: $e'),
      );
      _lastResult = result;
      notifyListeners();
      return result;
    }
  }

  Future<CommandResult> loadSummary({
    required DateTime from,
    required DateTime to,
  }) async {
    _timeframe = AnalyticsTimeframe.custom;
    _recentSessionsPage = 0;
    _customFromMs = from.toUtc().millisecondsSinceEpoch;
    _customToMs = to.toUtc().millisecondsSinceEpoch;
    return refresh();
  }

  Future<CommandResult> loadPeriod(PeriodMonth month) {
    final from = DateTime.utc(month.year, month.month, 1);
    final to = month.month == 12
        ? DateTime.utc(month.year + 1, 1, 1)
        : DateTime.utc(month.year, month.month + 1, 1);
    return loadSummary(from: from, to: to);
  }

  Future<CommandResult> loadYear(int year) {
    return loadSummary(
      from: DateTime.utc(year, 1, 1),
      to: DateTime.utc(year + 1, 1, 1),
    );
  }

  Future<CommandResult> loadAllTime() {
    _customFromMs = null;
    _customToMs = null;
    return setTimeframe(AnalyticsTimeframe.allTime);
  }

  DateTime currentUtc() => _now().toUtc();

  @override
  void dispose() {
    _disposed = true;
    super.dispose();
  }
}
