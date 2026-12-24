/// Root application state constructed once in `lib/main.dart` outside widget trees (`CONTRACTS.md` §6).
///
/// Ownership: `lib/state/`. Single contract boundary exposed to `lib/ui/` and `lib/ui_debug/`.
/// Allowed imports: `dart:*`, `package:flutter/foundation.dart`, `lib/core/**`, `lib/state/**`.
library;

import 'dart:async';
import 'dart:io';

import 'package:http/http.dart' as http;
import 'package:path/path.dart' as path;
import 'package:ytmusic_client/core/analytics/analytics_tracker.dart';
import 'package:ytmusic_client/core/config/app_config.dart';
import 'package:ytmusic_client/core/config/settings_store.dart';
import 'package:ytmusic_client/core/discord/discord_rpc_transport.dart';
import 'package:ytmusic_client/core/downloads/download_manager.dart';
import 'package:ytmusic_client/core/feedback/feedback_config.dart';
import 'package:ytmusic_client/core/feedback/feedback_models.dart';
import 'package:ytmusic_client/core/feedback/feedback_service.dart';
import 'package:ytmusic_client/core/hotkeys/global_hotkey_models.dart';
import 'package:ytmusic_client/core/hotkeys/global_hotkeys_bridge.dart';
import 'package:ytmusic_client/core/innertube/auth.dart';
import 'package:ytmusic_client/core/innertube/browse_adapter.dart';
import 'package:ytmusic_client/core/innertube/home_adapter.dart';
import 'package:ytmusic_client/core/innertube/innertube_client.dart';
import 'package:ytmusic_client/core/innertube/lyrics_adapter.dart';
import 'package:ytmusic_client/core/innertube/playback_reporter.dart';
import 'package:ytmusic_client/core/innertube/playback_tracker.dart';
import 'package:ytmusic_client/core/innertube/player_adapter.dart';
import 'package:ytmusic_client/core/innertube/radio_adapter.dart';
import 'package:ytmusic_client/core/innertube/search_adapter.dart';
import 'package:ytmusic_client/core/links/link_resolver.dart';
import 'package:ytmusic_client/core/lyrics/lrclib_client.dart';
import 'package:ytmusic_client/core/lyrics/lyrics_service.dart';
import 'package:ytmusic_client/core/palette/palette_service.dart';
import 'package:ytmusic_client/core/playback/audio_engine.dart';
import 'package:ytmusic_client/core/playback/diagnostics_formatter.dart';
import 'package:ytmusic_client/core/playback/mpv_audio_engine.dart';
import 'package:ytmusic_client/core/playback/queue_source.dart';
import 'package:ytmusic_client/core/scrobble/scrobble_secret_store.dart';
import 'package:ytmusic_client/core/storage/analytics_dao.dart';
import 'package:ytmusic_client/core/storage/app_database.dart';
import 'package:ytmusic_client/core/storage/download_dao.dart';
import 'package:ytmusic_client/core/storage/listening_session_dao.dart';
import 'package:ytmusic_client/core/storage/lyrics_cache_dao.dart';
import 'package:ytmusic_client/core/storage/palette_cache_dao.dart';
import 'package:ytmusic_client/core/storage/scrobble_dao.dart';
import 'package:ytmusic_client/core/storage/sqlite_settings_store.dart';
import 'package:ytmusic_client/core/storage/sync_dao.dart';
import 'package:ytmusic_client/core/storage/track_dao.dart';
import 'package:ytmusic_client/core/update/update_config.dart';
import 'package:ytmusic_client/core/update/update_service.dart';
import 'package:ytmusic_client/state/update_state.dart';
import 'package:ytmusic_client/core/sync/pocketbase_sync_transport.dart';
import 'package:ytmusic_client/core/sync/sync_engine.dart';
import 'package:ytmusic_client/core/sync/sync_transport.dart';
import 'package:ytmusic_client/state/analytics_state.dart';
import 'package:ytmusic_client/state/commands.dart';
import 'package:ytmusic_client/state/discord_rpc_state.dart';
import 'package:ytmusic_client/state/downloads_state.dart';
import 'package:ytmusic_client/core/apple/catalogo_apple.dart';
import 'package:ytmusic_client/state/apple_state.dart';
import 'package:ytmusic_client/core/playback/motor_con_apple.dart';
import 'package:ytmusic_client/state/feedback_state.dart';
import 'package:ytmusic_client/state/home_state.dart';
import 'package:ytmusic_client/state/hotkeys_state.dart';
import 'package:ytmusic_client/state/library_state.dart';
import 'package:ytmusic_client/state/links_state.dart';
import 'package:ytmusic_client/state/lyrics_state.dart';
import 'package:ytmusic_client/state/models/models.dart';
import 'package:ytmusic_client/state/palette_state.dart';
import 'package:ytmusic_client/state/playback_state.dart';
import 'package:ytmusic_client/state/queue_state.dart';
import 'package:ytmusic_client/state/scrobble_state.dart';
import 'package:ytmusic_client/state/search_state.dart';
import 'package:ytmusic_client/state/settings_state.dart';
import 'package:ytmusic_client/state/sync_state.dart';

final class _LateBoundSettingsStore implements SettingsStore {
  SettingsStore _delegate = InMemorySettingsStore();

  void bind(SettingsStore target) {
    _delegate = target;
  }

  @override
  Future<Map<String, dynamic>> readAll() => _delegate.readAll();

  @override
  Future<void> writeAll(Map<String, dynamic> values) =>
      _delegate.writeAll(values);
}

final class AppState {
  factory AppState({
    required UiMode uiMode,
    bool watchtimeBuildFlagEnabled = false,
    AppConfig? config,
    CredentialStore? credentialStore,
    SettingsStore? settingsStore,
    SettingsStore? legacySettingsFallbackStore,
    AppDatabase? database,
    Future<AppDatabase> Function()? openDatabase,
    String? downloadsDirectory,
    http.Client? httpClient,
    GoogleSignInLauncher? googleSignInLauncher,
    UpdateService? updateService,
    FeedbackService? feedbackService,
    DiscordRpcTransport? discordRpcTransport,
    ScrobbleSecretStore? scrobbleSecretStore,
    GlobalHotkeysBridge? globalHotkeysBridge,
    Future<void> Function()? beforeUpdateExit,
    List<String> launchArgs = const [],
    AudioEngine? audioEngine,
    SyncTransport? syncTransport,
    LyricsService? lyricsService,
    PaletteService? paletteService,
    DateTime Function()? now,
  }) {
    final effectiveConfig =
        config ??
        AppConfig(watchtimeBuildFlagEnabled: watchtimeBuildFlagEnabled);
    final effectiveStore = credentialStore ?? InMemoryCredentialStore();
    final ownsHttpClient = httpClient == null;
    final effectiveHttpClient = httpClient ?? http.Client();
    final ownsDatabase = database == null;
    final clock = now ?? DateTime.now;

    _LateBoundSettingsStore? lateSettingsStore;
    final SettingsStore effectiveSettingsStore;
    if (settingsStore != null) {
      effectiveSettingsStore = settingsStore;
    } else if (database != null) {
      effectiveSettingsStore = SqliteSettingsStore(
        database: database,
        legacyFallbackStore: legacySettingsFallbackStore,
        now: clock,
      );
    } else {
      lateSettingsStore = _LateBoundSettingsStore();
      effectiveSettingsStore = lateSettingsStore;
    }

    final auth = SapisidHashAuth(store: effectiveStore);
    final innerTubeClient = InnerTubeClient(
      httpClient: effectiveHttpClient,
      config: effectiveConfig,
      auth: auth,
      credentialStore: effectiveStore,
    );

    final homeAdapter = HomeAdapter(innerTubeClient);
    final radioAdapter = RadioAdapter(innerTubeClient);
    final browseAdapter = BrowseAdapter(innerTubeClient);
    final searchAdapter = SearchAdapter(innerTubeClient);
    final lyricsAdapter = LyricsAdapter(innerTubeClient);
    final playerAdapter = PlayerAdapter(innerTubeClient, now: clock);
    final queueSource = QueueSource(playerAdapter: playerAdapter, now: clock);
    final engine = audioEngine ?? MpvAudioEngine();

    late final SettingsState settings;
    late final PlaybackState playback;
    late final HomeState home;
    late final LibraryState library;
    late final SearchState search;
    late final AnalyticsState analytics;
    late final DiscordRpcState discordRpc;
    late final ScrobbleState scrobble;
    late final HotkeysState hotkeys;
    late final AppState appState;
    final sync = SyncState();
    final palette = PaletteState();
    late final QueueState queue;
    late final AppleMusica apple;
    var turno = 0;

    final reporter = PlaybackReporter(
      httpClient: effectiveHttpClient,
      auth: auth,
      config: effectiveConfig,
      isEnabled: () => settings.watchtimeReportingEnabled,
      onStatusChanged: (_) => playback.notifyReportingStatusChanged(),
    );

    final playbackTracker = PlaybackTracker(
      httpClient: effectiveHttpClient,
      auth: auth,
      config: effectiveConfig,
      isEnabled: () => settings.reportYouTubeHistory,
      fetchAuthenticatedTracking:
          playerAdapter.fetchAuthenticatedPlaybackTracking,
      now: clock,
    );

    playback = PlaybackState(
      onVolumeChanged: (v) => settings.saveLocalPlayback(volume: v),
      engine: engine,
      queueSource: queueSource,
      reporter: reporter,
      config: effectiveConfig,
      playbackTracker: playbackTracker,
      resolveVideoStream:
          (
            videoId, {
            bool isCounterpart = false,
            bool forceRefresh = false,
          }) async => apple.activa
          ? null
          : playerAdapter.resolveVideoStreamUrl(
              videoId,
              isCounterpart: isCounterpart,
              forceRefresh: forceRefresh,
            ),
    );

    settings = SettingsState(
      auth: auth,
      settingsStore: effectiveSettingsStore,
      googleSignInLauncher: googleSignInLauncher,
      fetchAccountProfile: browseAdapter.fetchAccountProfile,
      fetchImportedAccountProfile:
          (header, {String authUser = '0', String? pageId}) async {
            final isolatedStore = InMemoryCredentialStore();
            final isolatedAuth = SapisidHashAuth(store: isolatedStore);
            await isolatedAuth.importCookieHeader(
              header,
              authUser: authUser,
              pageId: pageId,
            );
            final isolatedClient = InnerTubeClient(
              httpClient: effectiveHttpClient,
              config: effectiveConfig,
              auth: isolatedAuth,
              credentialStore: isolatedStore,
            )..setLocale(hl: innerTubeClient.hl, gl: innerTubeClient.gl);
            return BrowseAdapter(isolatedClient)
                .fetchAccountProfile(rejectInvalidCredentials: true);
          },
      onPlayerPreferencesLoaded: () async {
        await appState._bindDownloads?.call();
        await playback.restoreVolume(settings.localVolume);
        await queue.setAutoplayEnabled(settings.localAutoplay, restoring: true);
      },
      onSigningOutLastAccount: () async {
        await playback.resetForProfileChange();
        await queue.clear();
        await discordRpc.clearPresence();
        palette.resetDefault();
      },
      onThemeColorChanged: palette.setStaticOverride,
      onAccountIdAdopted: (fromId, toId) =>
          analytics.adoptAccountId(fromId, toId),
      onAuthChanged: (status) {
        final active = settings.activeAccount;
        final reloadExplore =
            library.exploreFeed != null ||
            library.exploreLoading ||
            library.exploreError != null;
        queueSource.clear();
        home.clearAccountFeed();
        library.clearUserLibrary();
        unawaited(library.restorePinnedSidebarPlaylists(accountId: active?.id));
        appState._analyticsTracker?.onAccountChanged(appState._quienEscucha);
        unawaited(analytics.syncSavedAccounts());
        unawaited(scrobble.reloadActiveProfile());
        search.clearAccountResults();
        unawaited(search.restoreLocalHistory());

        final ytmTrack = playback.snapshot.track;
        if (ytmTrack != null) {
          unawaited(palette.updateFromTrack(ytmTrack));
        } else {
          palette.resetDefault();
        }
        if (settings.accounts.isEmpty) {
          return;
        }

        unawaited(home.refresh());
        if (reloadExplore) unawaited(library.refreshExplore());
        if (status.isAuthenticated) {
          unawaited(library.refreshLibrary(hydrateLikes: false));
          unawaited(library.hydrateLikedTracks());
          unawaited(library.refreshListeningHistory());
        }
      },
      onEqualizerChanged: (eq) async {
        await playback.applyEqualizer(eq);
      },
      onEqualizerPreview: playback.previewEqualizer,
      onLoudnessChanged: (enabled) async {
        await playback.setLoudnessNormalization(enabled);
      },
      onSmoothPauseFadeChanged: playback.setSmoothPauseFadeEnabled,
      onDiscordRpcSettingsChanged: (cfg) => discordRpc.applySettings(cfg),
      onGlobalHotkeysChanged: (cfg) => unawaited(hotkeys.applyConfig(cfg)),
      onWatchtimeGateChanged: (_) {
        reporter.notifyGateChanged();
        playback.notifyReportingStatusChanged();
      },
      onLocaleChanged: (code) async {
        const nextHl = 'en';
        const nextGl = 'US';
        final changed =
            innerTubeClient.hl != nextHl || innerTubeClient.gl != nextGl;
        innerTubeClient.setLocale(hl: nextHl, gl: nextGl);
        if (changed) {
          if (home.snapshot.feed != null && !home.snapshot.loading) {
            unawaited(home.refresh());
          }
          if (library.exploreFeed != null && !library.exploreLoading) {
            unawaited(library.refreshExplore());
          }
          if (library.playlists.isNotEmpty && !library.playlistsLoading) {
            unawaited(library.refreshPlaylists());
          }
        }
      },
      onSettingsPersisted: () {
        sync.notifyLocalDataChanged();
      },
    );

    queue = QueueState(
      onAutoplayChanged: (v) => settings.saveLocalPlayback(autoplay: v),
      radioAdapter: radioAdapter,
      browseAdapter: browseAdapter,
    );
    queue.attachPlaybackCallbacks(
      onPlayQueueItem:
          (item, {bool explicitSkip = false, Duration? startPosition}) async {
            var cancion = item.track;
            final esta = ++turno;
            if (apple.activa || AppleMusica.pendiente(cancion)) {
              final falta = AppleMusica.pendiente(cancion);
              final motor = engine;
              // La app va abriendo el disco mientras Sona arregla lo demas.
              if (falta && apple.conSuApp && motor is MotorConApple) {
                unawaited(
                  apple.enSuApp(cancion).then((p) {
                    if (p != null && esta == turno && motor.enApp) {
                      motor.app.prepara(p);
                    }
                  }),
                );
              }
              Track? lista;
              try {
                lista = await apple
                    .alista(cancion)
                    .timeout(Duration(seconds: falta ? 20 : 2));
              } catch (_) {
                lista = falta ? null : cancion;
              }
              if (esta != turno) {
                return const CommandFailure(
                  InvalidState('Playback request superseded.'),
                );
              }
              if (lista == null &&
                  apple.conSuApp &&
                  !apple.sinApp.contains(cancion.videoId)) {
                lista = cancion; // Sona no la tiene, la app de Apple si
              }
              if (lista == null) {
                // De esa no hay audio: sigue la que viene.
                if (queue.snapshot.nextItem != null) return queue.next();
                return CommandFailure(
                  NotFound('Sona no encontró «${cancion.title}».'),
                );
              }
              if (!identical(lista, cancion)) {
                await queue.cambia(cancion.videoId, lista);
                cancion = lista;
              }
            }
            return playback.play(
              cancion,
              origin: item.origin,
              explicitSkip: explicitSkip,
              startPosition: startPosition,
            );
          },
      onQueueMutated: playback.clearPreloadedNext,
      getCurrentPosition: () => playback.snapshot.position,
      onSeekToStart: () async {
        final res = await playback.seek(Duration.zero);
        if (playback.snapshot.phase == PlaybackPhase.paused ||
            playback.snapshot.phase == PlaybackPhase.stopped) {
          await playback.resume();
        }
        return res;
      },
      isTrackDisliked: (videoId) => library.isDisliked(videoId),
      onQueueEmptyAfterDislike: () async {
        await playback.stop();
      },
    );
    playback.attachQueueHooks(
      peekNextTrack: queue.peekNextTrackForPreload,
      onGaplessAdvance: queue.advanceIndexForGapless,
      onNaturalTrackComplete: queue.handleNaturalTrackComplete,
      peekCurrentTrack: queue.peekCurrentTrack,
      peekUpcomingTracks: queue.peekUpcomingTracksForWarm,
    );

    home = HomeState(homeAdapter: homeAdapter, queueState: queue);
    library = LibraryState(
      browseAdapter: browseAdapter,
      onTrackDisliked: (track) => queue.handleTrackDisliked(track.videoId),
      resolveArtistProfile: searchAdapter.resolveArtistProfile,
      settingsStore: effectiveSettingsStore,
      playOrEnqueueTracks:
          (tracks, {required bool enqueueOnly, String? sourceLabel}) async {
            if (enqueueOnly) {
              for (final t in tracks) {
                queue.addToQueue(t);
              }
              return CommandSuccess<int>(tracks.length);
            }
            return queue.loadTracks(
              tracks,
              origin: QueueOrigin.home,
              autoPlay: true,
              sourceLabel: sourceLabel,
            );
          },
    );
    late final void Function() homeRatingsListener;
    homeRatingsListener = () {
      if (appState._disposed) return;
      final feed = home.snapshot.feed;
      if (feed == null) return;
      final tracks = <Track>[];
      for (final row in feed.rows) {
        for (final item in row.items) {
          if (item is FeedTrack) tracks.add(item.track);
        }
      }
      if (tracks.isNotEmpty) {
        library.mergeTrackRatings(tracks);
      }
    };
    home.addListener(homeRatingsListener);

    late final void Function() queueRatingsListener;
    queueRatingsListener = () {
      if (appState._disposed) return;
      final items = queue.snapshot.items;
      if (items.isNotEmpty) {
        library.mergeTrackRatings(items.map((i) => i.track));
      }
    };
    queue.addListener(queueRatingsListener);
    search = SearchState(
      searchAdapter: searchAdapter,
      profilePrefix: () => settings.profilePrefix,
      settingsStore: effectiveSettingsStore,
    );
    apple = AppleMusica(
      catalogo: CatalogoApple(effectiveHttpClient, ahora: clock),
      busqueda: search,
      fila: queue,
    );
    queueSource.deOtraApp = (t) async {
      final p = await apple.enSuApp(t);
      return p == null ? null : MotorConApple.direccion(p);
    };
    if (engine is MotorConApple) {
      engine
        ..sigueApple = (() => apple.conSuApp)
        ..respaldo = (uri, motivo) async {
          final t = playback.snapshot.track;
          if (t == null) return null;
          apple.sinApp.add(t.videoId);
          if (AppleMusica.pendiente(t)) return null; // Sona tampoco la tiene
          final s = await queueSource.resolveForPlay(t, forceRefresh: true);
          final f = s.preferredFormat;
          if (motivo != 'no esta en el album' && motivo != 'no deja tocarla') {
            // Un tropiezo de la app, no de la cancion: la proxima vez se intenta de nuevo.
            apple.sinApp.remove(t.videoId);
            queueSource.invalidate(t.videoId);
          }
          return f == null
              ? null
              : (uri: Uri.parse(f.url), cabeceras: s.httpHeaders);
        };
    }
    analytics = AnalyticsState(
      now: clock,
      settingsStore: effectiveSettingsStore,
      resolveArtistProfile: searchAdapter.resolveArtistProfile,
      getAccounts: () => settings.accounts,
      getActiveAccount: () => settings.activeAccount,
      getKnownAccountIds: () => settings.knownAccountIds,
      beforeClearData: () async {
        await appState._analyticsTracker?.discardActiveSession();
        await settings.clearLastPlayedTrack();
      },
    );
    late final void Function() playbackTrackHistoryListener;
    discordRpc = DiscordRpcState(
      transport: discordRpcTransport ?? const NoopDiscordRpcTransport(),
      now: clock,
    );
    playbackTrackHistoryListener = () {
      if (appState._disposed) return;
      discordRpc.onPlaybackUpdated(playback.snapshot);
      if (!settings.hasSignedInSession) return;
      final track = playback.snapshot.track;
      if (track == null || track.videoId.trim().isEmpty) return;
      settings.recordLastPlayedTrack(track);
    };
    playback.transport.addListener(playbackTrackHistoryListener);
    var lastAccountSignature = '';
    late final void Function() settingsAccountsListener;
    settingsAccountsListener = () {
      if (appState._disposed) return;
      final sig =
          '${settings.activeAccount?.id ?? ''}|${settings.accounts.map((a) => '${a.id}:${a.displayName}:${a.handleOrEmail ?? ''}').join(',')}';
      if (sig == lastAccountSignature) return;
      lastAccountSignature = sig;
      unawaited(analytics.syncSavedAccounts());
    };
    settings.addListener(settingsAccountsListener);

    final effectiveSyncTransport =
        syncTransport ??
        PocketBaseSyncTransport(sharedHttpClient: effectiveHttpClient);
    final effectiveFeedbackService =
        feedbackService ??
        HttpFeedbackService(
          client: effectiveHttpClient,
          endpoint: kFeedbackEndpoint,
        );
    final feedback = FeedbackState(
      service: effectiveFeedbackService,
      settingsStore: effectiveSettingsStore,
      now: clock,
    );
    scrobble = ScrobbleState(
      httpClient: effectiveHttpClient,
      settingsStore: effectiveSettingsStore,
      secretStore: scrobbleSecretStore ?? InMemoryScrobbleSecretStore(),
      activeProfileId: () => settings.libraryScope,
      now: clock,
    );
    playback.attachScrobbleCoordinator(scrobble.coordinator);
    hotkeys = HotkeysState(
      bridge: globalHotkeysBridge ?? const NoopGlobalHotkeysBridge(),
      persistConfig: settings.setGlobalHotkeysConfig,
      onPlayPause: () async {
        await appState.togglePlayPauseOrResumeLast();
      },
      onNextTrack: () async {
        await queue.next();
      },
      onPreviousTrack: () async {
        await queue.previous();
      },
      onVolumeUp: () async {
        final nextVol = stepVolumeLinear(
          playback.snapshot.volume,
          increase: true,
          keyboard: true,
        );
        await playback.setVolume(nextVol);
      },
      onVolumeDown: () async {
        final nextVol = stepVolumeLinear(
          playback.snapshot.volume,
          increase: false,
          keyboard: true,
        );
        await playback.setVolume(nextVol);
      },
      onMuteToggle: () async {
        await playback.toggleMute();
      },
      onLikeToggle: () async {
        final track = playback.snapshot.track;
        if (track != null) {
          await library.toggleLike(track);
        }
      },
    );

    appState = AppState._(
      uiMode: uiMode,
      config: effectiveConfig,
      credentialStore: effectiveStore,
      httpClient: effectiveHttpClient,
      ownsHttpClient: ownsHttpClient,
      database: database,
      ownsDatabase: ownsDatabase,
      openDatabase: openDatabase,
      downloadsDirectory: downloadsDirectory,
      browseAdapter: browseAdapter,
      radioAdapter: radioAdapter,
      lyricsAdapter: lyricsAdapter,
      playerAdapter: playerAdapter,
      queueSource: queueSource,
      syncTransport: effectiveSyncTransport,
      injectedLyricsService: lyricsService,
      injectedPaletteService: paletteService,
      lateSettingsStore: lateSettingsStore,
      legacySettingsFallbackStore: legacySettingsFallbackStore,
      now: clock,
      playback: playback,
      queue: queue,
      home: home,
      library: library,
      search: search,
      apple: apple,
      lyrics: LyricsState(),
      palette: palette,
      analytics: analytics,
      downloads: DownloadsState(),
      links: LinksState(),
      settings: settings,
      sync: sync,
      feedback: feedback,
      discordRpc: discordRpc,
      scrobble: scrobble,
      hotkeys: hotkeys,
      updates: UpdateState(
        updateService ??
            (Platform.isWindows
                ? GitHubUpdateService(
                    client: effectiveHttpClient,
                    repo: kUpdateRepo,
                    beforeExit: beforeUpdateExit,
                  )
                : null),
        settingsStore: effectiveSettingsStore,
        initialLaunchArgs: launchArgs,
        beforePatchFlush: () => settings.flushPendingPersistence(),
      ),
      homeRatingsListener: homeRatingsListener,
      queueRatingsListener: queueRatingsListener,
      settingsAccountsListener: settingsAccountsListener,
      playbackTrackHistoryListener: playbackTrackHistoryListener,
    );
    settings.addListener(appState._quienSuena);
    return appState;
  }

  AppState._({
    required this.uiMode,
    required this._config,
    required this._credentialStore,
    required this._httpClient,
    required this._ownsHttpClient,
    required this._database,
    required this._ownsDatabase,
    required this._openDatabase,
    required this._downloadsDirectory,
    required this._browseAdapter,
    required this._radioAdapter,
    required this._lyricsAdapter,
    required this._playerAdapter,
    required this._queueSource,
    required this._syncTransport,
    required this._injectedLyricsService,
    required this._injectedPaletteService,
    required this._lateSettingsStore,
    required this._legacySettingsFallbackStore,
    required this._now,
    required this.playback,
    required this.queue,
    required this.home,
    required this.library,
    required this.search,
    required this.lyrics,
    required this.palette,
    required this.analytics,
    required this.downloads,
    required this.links,
    required this.settings,
    required this.sync,
    required this.feedback,
    required this.discordRpc,
    required this.scrobble,
    required this.hotkeys,
    required this.updates,
    required this.apple,
    required this._homeRatingsListener,
    required this._queueRatingsListener,
    required this._settingsAccountsListener,
    required this._playbackTrackHistoryListener,
  });

  final UiMode uiMode;
  final AppConfig _config;
  final CredentialStore _credentialStore;
  final http.Client _httpClient;
  final bool _ownsHttpClient;
  final bool _ownsDatabase;
  final Future<AppDatabase> Function()? _openDatabase;
  final String? _downloadsDirectory;
  final BrowseAdapter _browseAdapter;
  final RadioAdapter _radioAdapter;
  final LyricsAdapter _lyricsAdapter;
  final PlayerAdapter _playerAdapter;
  final QueueSource _queueSource;
  final SyncTransport _syncTransport;
  final LyricsService? _injectedLyricsService;
  final PaletteService? _injectedPaletteService;
  final _LateBoundSettingsStore? _lateSettingsStore;
  final SettingsStore? _legacySettingsFallbackStore;
  final DateTime Function() _now;
  final void Function() _homeRatingsListener;
  final void Function() _queueRatingsListener;
  final void Function() _settingsAccountsListener;
  final void Function() _playbackTrackHistoryListener;

  AppDatabase? _database;
  AnalyticsTracker? _analyticsTracker;
  DownloadManager? _downloadManager;
  Future<void> Function()? _bindDownloads;
  SyncEngine? _syncEngine;
  Directory? _ephemeralDownloadsDir;
  bool _initialized = false;
  bool _disposed = false;
  bool _resumingLastTrack = false;
  Future<void> Function()? _pendingDeferredWarmup;
  Timer? _deferredWarmupFallbackTimer;

  /// Luna: donde se puede ver un video, para el fondo del escritorio.
  Future<({String url, Map<String, String> headers})?> direccionDeVideo(
    String videoId,
  ) => _playerAdapter.resolveVideoStreamUrl(videoId, isCounterpart: true);

  final PlaybackState playback;
  final QueueState queue;
  final HomeState home;
  final LibraryState library;
  final SearchState search;
  final LyricsState lyrics;
  final PaletteState palette;
  final AnalyticsState analytics;
  final DownloadsState downloads;
  final LinksState links;
  final SettingsState settings;
  final SyncState sync;
  final FeedbackState feedback;
  final DiscordRpcState discordRpc;
  final ScrobbleState scrobble;
  final HotkeysState hotkeys;
  final UpdateState updates;

  /// Luna: lo de Apple Music, cuando es la cuenta puesta.
  final AppleMusica apple;

  bool get appleInstalada => switch (playback.motor) {
    final MotorConApple m => m.app.instalada,
    _ => false,
  };

  /// La app de Apple o Sona, segun la cuenta y lo elegido en Ajustes. Vale desde la siguiente cancion.
  void _quienSuena() {
    final suya = apple.activa && settings.sonidoDeApple && appleInstalada;
    if (suya == apple.conSuApp) return;
    apple.conSuApp = suya;
    final motor = playback.motor;
    // Si no esta sonando, la app ya no hace falta; si suena, se cierra con la cancion que sigue.
    if (!suya && motor is MotorConApple && !motor.enApp) motor.app.suelta();
    apple.sinApp.clear();
    _queueSource.clear();
    unawaited(playback.clearPreloadedNext());
  }

  void ponerApple({
    required bool activa,
    List<ListaDeApple> listas = const [],
    List<Track> repaso = const [],
    List<SeccionDeApple> secciones = const [],
    String? pais,
  }) {
    if (_disposed) return;
    final a = apple, cambio = apple.activa != activa;
    if (cambio) a.sinApp.clear();
    // Las canciones se van sumando de a poco: Inicio solo se rehace cuando llega algo nuevo que enseñar.
    final trae =
        a.listas.length != listas.length ||
        a.repaso.length != repaso.length ||
        a.secciones.length != secciones.length;
    a
      ..activa = activa
      ..listas = listas
      ..repaso = repaso
      ..secciones = secciones;
    if (pais != null) a.catalogo.pais = pais;
    _quienSuena();
    if (cambio) {
      home.ajeno = activa ? a.inicio : null;
      search
        ..ajena = activa ? a.buscar : null
        ..sugerenciasAjenas = activa ? a.sugerencias : null
        ..clear();
      queue
        ..radioAjena = activa ? a.radio : null
        ..masAjena = activa ? a.mas : null
        ..relacionadoAjeno = activa ? a.relacionado : null;
      library
        ..explorarAjeno = activa ? a.explorar : null
        ..artistaAjeno = activa ? a.artista : null
        ..albumAjeno = a.album
        ..alista = a.alista
        ..guardaAjena = activa
            ? (gusta: a.esFavorita, favorita: a.favorita, agrega: a.agregaA)
            : null;
      a.app = switch (playback.motor) {
        final MotorConApple m when appleInstalada => m.app,
        _ => null,
      };
      downloads.alista = a.alista;
      links.ponerDeOtra = (id) => library.playPlaylistDirect(
        LibraryPlaylist(
          browseId: id,
          title:
              a.listas
                  .where((l) => l.lista.browseId == id)
                  .firstOrNull
                  ?.lista
                  .title ??
              '',
        ),
      );
      home.clearAccountFeed();
      unawaited(library.refreshExplore());
      unawaited(queue.otraCuenta());
    }
    if (cambio || (activa && trae)) unawaited(home.refresh());
  }

  AppBootstrapInfo get bootstrapInfo => AppBootstrapInfo(
    uiMode: uiMode,
    watchtimeBuildFlagEnabled: _config.watchtimeBuildFlagEnabled,
    initialized: _initialized,
  );

  bool get initialized => _initialized;
  AppDatabase? get database => _database;

  /// A quien se le anota lo que se oye: la otra cuenta, si esta puesta, o la de YouTube.
  String? get _quienEscucha =>
      analytics.cuentaAjenaActiva ?? settings.activeAccount?.id;

  /// Las otras cuentas de musica (Apple Music, Spotify...) y cual esta puesta.
  void ponerCuentasDeMusica(List<CuentaDeMusica> cuentas, String? activa) {
    analytics.ponerCuentasAjenas(cuentas, activa);
    _analyticsTracker?.onAccountChanged(_quienEscucha);
  }

  /// Resolves the active account's most recently listened track using:
  /// 1. Persisted per-account `lastPlayedTrack`
  /// 2. Local SQLite recent sessions (`analytics.homeSessions`)
  /// 3. Remote YouTube Music listening history (`library.listeningHistory`)
  Track? resolveLastListenedTrack() {
    final stored = settings.lastPlayedTrack;
    if (stored != null && stored.videoId.trim().isNotEmpty) {
      return stored;
    }

    for (final session in analytics.homeSessions) {
      final videoId = session.videoId.trim();
      if (videoId.isEmpty) continue;
      final artist = session.artistLabel?.trim() ?? '';
      return Track(
        videoId: videoId,
        title: session.title.trim().isNotEmpty ? session.title.trim() : videoId,
        artists: artist.isNotEmpty ? [ArtistRef(name: artist)] : const [],
        duration: Duration(
          milliseconds: session.trackDurationMs > 0
              ? session.trackDurationMs
              : 0,
        ),
        thumbnails: [
          Thumbnail(
            url: 'https://i.ytimg.com/vi/$videoId/hqdefault.jpg',
            width: 480,
            height: 360,
          ),
        ],
      );
    }

    final history = library.listeningHistory;
    if (history != null) {
      for (final row in history.rows) {
        for (final item in row.items) {
          if (item is FeedTrack && item.track.videoId.trim().isNotEmpty) {
            return item.track;
          }
        }
      }
    }

    return null;
  }

  /// Toggles play/pause when a track is loaded, or starts the user's last
  /// listened track when idle right after launch or sign-in.
  Future<CommandResult> togglePlayPauseOrResumeLast() async {
    if (_disposed) {
      return const CommandFailure(InvalidState('Application is disposed.'));
    }
    final snap = playback.snapshot;
    if (snap.phase == PlaybackPhase.playing ||
        snap.phase == PlaybackPhase.buffering) {
      return playback.pause();
    }
    if (snap.phase == PlaybackPhase.resolving) {
      return const CommandSuccess<void>();
    }
    if (snap.track != null) {
      return playback.resume();
    }
    final queuedItem = queue.snapshot.currentItem;
    if (queuedItem != null && queue.snapshot.currentIndex >= 0) {
      return queue.jumpTo(queue.snapshot.currentIndex, explicitSkip: false);
    }
    if (!settings.hasSignedInSession) {
      return playback.togglePlayPause();
    }
    if (_resumingLastTrack) {
      return const CommandSuccess<void>();
    }
    _resumingLastTrack = true;
    try {
      var lastTrack = resolveLastListenedTrack();
      if (lastTrack == null &&
          settings.authStatus.isAuthenticated &&
          library.listeningHistory == null) {
        await library.refreshListeningHistory();
        if (_disposed) {
          return const CommandFailure(InvalidState('Application is disposed.'));
        }
        lastTrack = resolveLastListenedTrack();
      }
      if (lastTrack == null) {
        return const CommandFailure(
          InvalidState('No recently listened track is available.'),
        );
      }
      final radioRes = await queue.startRadio(lastTrack, autoPlay: true);
      if (radioRes.ok || _disposed || playback.snapshot.track != null) {
        return radioRes;
      }
      // Fall back to direct playback (e.g. offline downloaded track) if radio failed.
      return await queue.loadTracks(
        [lastTrack],
        origin: QueueOrigin.resume,
        autoPlay: true,
        sourceLabel: lastTrack.title,
      );
    } finally {
      _resumingLastTrack = false;
    }
  }

  /// Opens/migrates SQLite DB, closes lingering crash-interrupted analytics rows,
  /// binds `SqliteSettingsStore` + `AnalyticsTracker`, initializes audio engine,
  /// restores settings, and loads initial analytics summary.
  ///
  /// When [deferBackgroundWarmup] is true (live desktop startup), returns as soon
  /// as auth, settings, and pinned sidebar items are ready so the UI renders
  /// immediately while libmpv, analytics, downloads, and sync warm up concurrently.
  Future<void> init({bool deferBackgroundWarmup = false}) async {
    if (_initialized || _disposed) {
      return;
    }

    final db =
        _database ??
        await (_openDatabase?.call() ?? AppDatabase.openInMemory(now: _now));
    _database = db;

    if (_lateSettingsStore != null) {
      _lateSettingsStore.bind(
        SqliteSettingsStore(
          database: db,
          legacyFallbackStore: _legacySettingsFallbackStore,
          now: _now,
        ),
      );
    }

    final trackDao = TrackDao(db, now: _now);
    final sessionDao = ListeningSessionDao(db);
    final analyticsDao = AnalyticsDao(db, now: _now);
    String effectiveDownloadsDir;
    if (_downloadsDirectory != null && _downloadsDirectory.trim().isNotEmpty) {
      effectiveDownloadsDir = _downloadsDirectory.trim();
    } else {
      _ephemeralDownloadsDir = Directory.systemTemp.createTempSync(
        'ytm_downloads_',
      );
      effectiveDownloadsDir = _ephemeralDownloadsDir!.path;
    }

    late DownloadDao downloadDao;
    String? currentScope;
    Future<void> bindProfileDownloads() async {
      if (_disposed) return;
      final scope = settings.activeAccount == null
          ? null
          : settings.libraryScope;
      if (_downloadManager != null && currentScope == scope) return;
      currentScope = scope;
      final old = _downloadManager;
      final stopOffline =
          old != null &&
          (playback.lastResolvedStream?.resolvedByClient ==
                  QueueSource.localCacheClientName ||
              queue.snapshot.items.any(
                (item) => item.origin == QueueOrigin.download,
              ));
      downloadDao = DownloadDao(db, now: _now, profileScope: scope);
      _queueSource.attachLocalStores(
        downloadDao: downloadDao,
        trackDao: trackDao,
      );
      final downloadManager = DownloadManager(
        downloadDao: downloadDao,
        trackDao: trackDao,
        playerAdapter: _playerAdapter,
        httpClient: _httpClient,
        downloadsDirectory: scope == null
            ? effectiveDownloadsDir
            : path.join(effectiveDownloadsDir, 'profiles', scope),
        onDiagnosticLog: playback.recordDiagnosticLog,
        now: _now,
      );
      _downloadManager = downloadManager;
      downloads.attachManager(
        downloadDao: downloadDao,
        manager: downloadManager,
      );
      if (old != null) {
        if (stopOffline) {
          await Future.wait([playback.resetForProfileChange(), queue.clear()]);
        }
        await old.dispose();
        if (_disposed || _downloadManager != downloadManager) return;
        if (_initialized) {
          await downloadDao.reconcileOnStartup();
          await downloads.refresh();
          await analytics.refresh();
        }
      }
    }

    _bindDownloads = bindProfileDownloads;
    await bindProfileDownloads();

    analytics.attachDatabase(
      database: db,
      analyticsDao: analyticsDao,
      trackDao: trackDao,
    );
    scrobble.attachDao(ScrobbleDao(db, now: _now));

    final tracker = AnalyticsTracker(
      sessionDao: sessionDao,
      trackDao: trackDao,
      deviceId: db.deviceId,
      appVersion: kAppVersion,
      now: _now,
      activeAccountId: () => _quienEscucha,
      onAccountListeningRecorded: (accountId, deltaMs) {
        if (!_disposed) {
          unawaited(analytics.recordAccountListeningMs(accountId, deltaMs));
        }
      },
      onSessionCommitted: () {
        if (!_disposed) {
          unawaited(analytics.refresh());
          sync.notifyLocalDataChanged();
        }
      },
    );
    _analyticsTracker = tracker;
    playback.attachAnalyticsTracker(tracker);

    final syncDao = SyncDao(db);
    final syncEngine = SyncEngine(
      syncDao: syncDao,
      transport: _syncTransport,
      credentialStore: _credentialStore,
      deviceId: db.deviceId,
      now: _now,
      onRemotePlayEventsMerged: (_) async {
        if (!_disposed) {
          await analytics.refresh();
        }
      },
      onRemoteSettingsApplied: () async {
        if (!_disposed) {
          await settings.reloadFromStore();
        }
      },
    );
    _syncEngine = syncEngine;
    sync.attachEngine(syncEngine);

    final lyricsCacheDao = LyricsCacheDao(db, now: _now);
    final effectiveLyricsService =
        _injectedLyricsService ??
        LyricsService(
          cacheDao: lyricsCacheDao,
          lrclibClient: LrclibClient(httpClient: _httpClient),
          innerTubeLyricsAdapter: _lyricsAdapter,
          now: _now,
        );
    lyrics.attach(
      service: effectiveLyricsService,
      playback: playback,
      queue: queue,
    );

    final paletteCacheDao = PaletteCacheDao(db, now: _now);
    final effectivePaletteService =
        _injectedPaletteService ??
        PaletteService(
          cacheDao: paletteCacheDao,
          httpClient: _httpClient,
          now: _now,
        );
    palette.attach(service: effectivePaletteService, playback: playback);

    final linkResolver = LinkResolver(
      browseAdapter: _browseAdapter,
      trackDao: trackDao,
      radioAdapter: _radioAdapter,
      playerAdapter: _playerAdapter,
      httpClient: _httpClient,
    );
    links.attach(
      resolver: linkResolver,
      playback: playback,
      queue: queue,
      downloads: downloads,
    );

    Future<void> runBackgroundWarmup() async {
      if (_disposed) return;
      await Future.wait<void>([
        db.closeInterruptedPlayEvents(now: _now()),
        downloadDao.reconcileOnStartup(),
        playback.initEngine(),
        search.restoreLocalHistory(),
        analytics.restoreArtistCache(),
        analytics.restoreAccountListening(),
        feedback.restore(),
        scrobble.reloadActiveProfile(),
        updates.restore(),
        sync.restore(),
      ]);
      if (_disposed) return;
      await Future.wait<void>([analytics.refresh(), downloads.refresh()]);
      if (!_disposed && sync.autoSyncEnabled && sync.isAuthenticated) {
        unawaited(sync.syncNow());
      }
    }

    if (deferBackgroundWarmup) {
      await settings.restoreAll();
      if (_disposed) return;
      if (settings.authStatus.isAuthenticated) {
        unawaited(library.refreshPlaylists());
        unawaited(library.hydrateLikedTracks());
        unawaited(library.refreshListeningHistory());
      }
      await library.restorePinnedSidebarPlaylists(
        accountId: settings.activeAccount?.id,
        migrateLegacy: true,
      );
      _initialized = true;
      // Trigger heavy background warm-up (libmpv, analytics aggregation, sync)
      // right after the startup splash reveal completes so the animation stays
      // completely uncontested; fall back after 3.5s if no splash host signals.
      _pendingDeferredWarmup = runBackgroundWarmup;
      _deferredWarmupFallbackTimer?.cancel();
      _deferredWarmupFallbackTimer = Timer(
        const Duration(milliseconds: 3500),
        triggerDeferredWarmup,
      );
      return;
    }

    await Future.wait<void>([
      db.closeInterruptedPlayEvents(now: _now()),
      playback.initEngine(),
      settings.restoreAll(),
    ]);
    if (_disposed) return;
    await downloadDao.reconcileOnStartup();
    if (settings.authStatus.isAuthenticated) {
      unawaited(library.refreshPlaylists());
      unawaited(library.hydrateLikedTracks());
      unawaited(library.refreshListeningHistory());
    }
    await Future.wait<void>([
      library.restorePinnedSidebarPlaylists(
        accountId: settings.activeAccount?.id,
        migrateLegacy: true,
      ),
      search.restoreLocalHistory(),
      analytics.restoreArtistCache(),
      analytics.restoreAccountListening(),
      feedback.restore(),
      scrobble.reloadActiveProfile(),
      sync.restore(),
    ]);
    if (_disposed) return;
    await Future.wait<void>([analytics.refresh(), downloads.refresh()]);
    if (sync.autoSyncEnabled && sync.isAuthenticated) {
      unawaited(sync.syncNow());
    }
    _initialized = true;
  }

  /// Builds a privacy-safe plain-text diagnostic snapshot covering playback
  /// state, stream resolution/probe logs, mpv errors, and failed downloads.
  /// Never includes cookies, tokens, account identities, or user file paths.
  String buildDiagnosticsReport() {
    final pb = playback.snapshot;
    final failedDownloads = downloads.items
        .where((item) => item.status == DownloadStatus.failed)
        .map(
          (item) =>
              '${item.videoId}: ${summarizeDownloadFailure(item.errorMessage)} '
              '(${sanitizeDiagnosticLine(item.errorMessage ?? '')})',
        )
        .toList(growable: false);

    return buildDiagnosticReport(
      timestampUtc: _now().toUtc(),
      appVersion: kAppVersion,
      osVersion: detectFeedbackOsVersion(),
      isAuthenticated: settings.authStatus.isAuthenticated,
      accountCount: settings.accounts.length,
      audioDeviceId: pb.audioDeviceId ?? 'auto',
      audioDeviceCount: playback.currentAudioDevices.length,
      engineInstanceId: pb.engineInstanceId,
      playbackPhase: pb.phase.name,
      resolvedByClient: pb.resolvedByClient,
      activeVideoId: pb.track?.videoId,
      position: pb.position,
      duration: pb.duration,
      bufferedPosition: pb.bufferedPosition,
      lastError: pb.lastFailure?.userMessage,
      failedDownloads: failedDownloads,
      recentLogs: pb.diagnosticLogs,
    );
  }

  /// Runs the deferred background warm-up (libmpv, analytics, downloads, sync)
  /// once after the startup splash reveal finishes. Safe to call multiple times.
  void triggerDeferredWarmup() {
    _deferredWarmupFallbackTimer?.cancel();
    _deferredWarmupFallbackTimer = null;
    final fn = _pendingDeferredWarmup;
    if (fn == null || _disposed) return;
    _pendingDeferredWarmup = null;
    unawaited(fn());
  }

  /// Flushes any active listening session, pauses active downloads, disposes controllers,
  /// and closes SQLite cleanly.
  Future<void> dispose() async {
    if (_disposed) return;
    _disposed = true;
    home.removeListener(_homeRatingsListener);
    queue.removeListener(_queueRatingsListener);
    settings.removeListener(_settingsAccountsListener);
    settings.removeListener(_quienSuena);
    playback.transport.removeListener(_playbackTrackHistoryListener);
    _deferredWarmupFallbackTimer?.cancel();
    _deferredWarmupFallbackTimer = null;
    _pendingDeferredWarmup = null;
    updates.dispose();
    _syncEngine?.dispose();
    await _downloadManager?.dispose();
    _bindDownloads = null;
    await playback.flushAnalytics(isShutdown: true);
    await _analyticsTracker?.dispose();
    await settings.flushPendingPersistence();
    if (_ownsHttpClient) {
      _httpClient.close();
    }
    apple.dispose();
    playback.dispose();
    queue.dispose();
    home.dispose();
    library.dispose();
    search.dispose();
    lyrics.dispose();
    palette.dispose();
    analytics.dispose();
    downloads.dispose();
    links.dispose();
    settings.dispose();
    sync.dispose();
    feedback.dispose();
    discordRpc.dispose();
    scrobble.dispose();
    hotkeys.dispose();
    if (_ownsDatabase) {
      await _database?.close();
    }
    if (_ephemeralDownloadsDir != null) {
      try {
        if (_ephemeralDownloadsDir!.existsSync()) {
          _ephemeralDownloadsDir!.deleteSync(recursive: true);
        }
      } catch (_) {}
    }
  }
}
