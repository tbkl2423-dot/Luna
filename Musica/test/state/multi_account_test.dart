import 'dart:async';
import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:ytmusic_client/core/analytics/analytics_tracker.dart';
import 'package:ytmusic_client/core/config/app_config.dart';
import 'package:ytmusic_client/core/config/settings_store.dart';
import 'package:ytmusic_client/core/innertube/auth.dart';
import 'package:ytmusic_client/core/storage/analytics_dao.dart';
import 'package:ytmusic_client/core/storage/app_database.dart';
import 'package:ytmusic_client/core/storage/listening_session_dao.dart';
import 'package:ytmusic_client/core/storage/sqlite_settings_store.dart';
import 'package:ytmusic_client/core/storage/track_dao.dart';
import 'package:ytmusic_client/state/analytics_state.dart';
import 'package:ytmusic_client/state/app_state.dart';
import 'package:ytmusic_client/state/models/models.dart';
import 'package:ytmusic_client/state/settings_state.dart';

import '../helpers/fake_audio_engine.dart';

void main() {
  test(
    'Identity, audio and UI survive account changes and SQLite restart',
    () async {
      final credentials = InMemoryCredentialStore();
      final db = await AppDatabase.openInMemory();
      addTearDown(db.close);
      final store = SqliteSettingsStore(database: db);
      SettingsState make() => SettingsState(
        auth: SapisidHashAuth(store: credentials),
        settingsStore: store,
      );
      final first = make();
      addTearDown(first.dispose);
      await first.restoreAll();
      final a = _account('ytOne', '@ytOne', 'one');
      final b = _account('ytTwo', '@ytTwo', 'two');
      await first.addAccount(a);
      await first.setPlaylistCover('list', 'file:///art.jpg');
      await first.setPreference('ytmLyricsPreviewEnabled', true);
      await first.setCustomProfile(displayName: 'Mine', avatarPath: 'mine.jpg');
      await first.setLocaleCode('en');
      await first.setEqualizer(EqualizerSettings(enabled: true));
      await first.setPerformanceMode(true);
      await first.setReportYouTubeHistory(false);
      await first.setLoudnessNormalization(false);
      await first.togglePinTrack(
        const Track(videoId: 'first', title: 'My pin'),
      );
      await first.addAccount(b);
      expect(first.playlistCover('list'), isNull);
      expect(first.hasCustomProfile, isFalse);
      expect(first.profileName(a), 'Mine');
      expect(first.profileAvatar(a), 'mine.jpg');
      expect(first.lyricsPreview, isFalse);
      expect(first.equalizer.enabled, isFalse);
      expect(first.localeCode, 'en');
      expect(first.performanceMode, isFalse);
      expect(first.loudnessNormalizationEnabled, isTrue);
      expect(first.reportYouTubeHistory, isTrue);
      expect(first.pinnedTracks, isEmpty);
      final next = make();
      addTearDown(next.dispose);
      await next.restoreAll();
      expect(next.activeAccount?.id, b.id);
      expect(next.lyricsPreview, isFalse);
      await next.switchAccount(a.id);
      expect(next.playlistCover('list'), 'file:///art.jpg');
      expect(next.lyricsPreview, isTrue);
      expect(next.effectiveDisplayName, 'Mine');
      expect(next.effectiveAvatarSource, 'mine.jpg');
      expect(next.localeCode, 'en');
      expect(next.performanceMode, isTrue);
      expect(next.equalizer.enabled, isTrue);
      expect(next.pinnedTracks.single.videoId, 'first');
      expect(next.loudnessNormalizationEnabled, isFalse);
      expect(next.reportYouTubeHistory, isFalse);
      await next.resetCustomProfile();
      await next.switchAccount(b.id);
      await next.switchAccount(a.id);
      expect(next.effectiveDisplayName, a.displayName);
    },
  );

  test(
    'Legacy global preferences migrate only to the original account',
    () async {
      final store = InMemorySettingsStore();
      final auth = SapisidHashAuth(store: InMemoryCredentialStore());
      final a = _account('legacy', '@one', 'secret1');
      final b = _account('new', '@two', 'secret2');
      await auth.saveAccounts([a, b], a);
      await store.writeAll({
        'customDisplayName': 'Old',
        'performanceMode': true,
        'hasSeenSettingsOnboarding': true,
        'localSearchHistory': ['Old query'],
      });
      final state = SettingsState(auth: auth, settingsStore: store);
      addTearDown(state.dispose);
      await state.restoreAll();
      expect(state.effectiveDisplayName, 'Old');
      expect(state.performanceMode, isTrue);
      expect(
        (await store.readAll())['${state.profilePrefix}localSearchHistory'],
        ['Old query'],
      );
      await state.switchAccount(b.id);
      await state.reloadFromStore();
      expect(state.hasCustomProfile, isFalse);
      expect(state.performanceMode, isFalse);
      expect(state.hasSeenSettingsOnboarding, isTrue);
      await state.switchAccount(a.id);
      expect(state.effectiveDisplayName, 'Old');
      await state.removeAccount(b.id);
      await state.removeAccount(a.id);
      expect(state.hasCustomProfile, isFalse);
      expect(state.performanceMode, isFalse);
    },
  );

  test(
    'Volume, autoplay and local history follow the active player profile',
    () async {
      final app = AppState(
        uiMode: UiMode.real,
        config: AppConfig(maxRetries: 0, bootstrapVisitorData: false),
        credentialStore: InMemoryCredentialStore(),
        settingsStore: InMemorySettingsStore(),
        audioEngine: FakeAudioEngine(),
        httpClient: MockClient((_) async => http.Response('{}', 200)),
      );
      await app.init();
      addTearDown(app.dispose);
      final settings = app.settings;
      await settings.addAccount(_account('music1', '@music1', '1'));
      await app.playback.setVolume(.34);
      await app.queue.setAutoplayEnabled(false);
      await app.search.search('One');
      await settings.addAccount(_account('music2', '@music2', '2'));
      expect(app.playback.snapshot.volume, 1);
      expect(app.queue.autoplayEnabled, isTrue);
      expect(app.search.recentQueries, isEmpty);
      await settings.switchAccount('music1');
      await Future<void>.delayed(Duration.zero);
      expect(app.playback.snapshot.volume, .34);
      expect(app.queue.autoplayEnabled, isFalse);
      expect(app.search.recentQueries, ['One']);
    },
  );
  test(
    'migrates a legacy session once and does not resurrect a removed account',
    () async {
      final store = InMemoryCredentialStore();
      await store.writeCookieHeader('SAPISID=legacy; SID=legacy_session');
      await store.writeVisitorData('legacy_visitor');
      final auth = SapisidHashAuth(store: store);
      final settings = SettingsState(
        auth: auth,
        fetchAccountProfile: () async => const AccountProfile(
          displayName: 'Legacy Profile',
          accountHandle: '@legacy',
        ),
      );
      addTearDown(settings.dispose);
      await settings.restoreAuth();
      await settings.refreshAccountProfile();

      final legacy = settings.accounts.single;
      expect(legacy.displayName, 'Legacy Profile');
      expect(legacy.visitorData, 'legacy_visitor');
      expect(legacy.id, settings.activeAccount?.id);
      expect(await store.readCookieHeader(), isNull);

      final restoredAuth = SapisidHashAuth(store: store);
      await restoredAuth.restoreAccounts();
      expect(restoredAuth.activeAccount?.toJson(), legacy.toJson());

      expect((await settings.removeAccount(legacy.id)).ok, isTrue);
      await restoredAuth.restoreAccounts();
      expect(restoredAuth.accounts, isEmpty);
      expect(restoredAuth.status.isAuthenticated, isFalse);
    },
  );

  test('switching reloads scopes under the selected account and drops stale responses', () async {
    final requests = <(String?, String)>[];
    final firstHome = Completer<http.Response>();
    final settingsStore = InMemorySettingsStore();
    final credentialStore = InMemoryCredentialStore();
    final httpClient = MockClient((request) async {
      if (!request.url.path.endsWith('/browse')) {
        return http.Response('{}', 200);
      }
      final body = jsonDecode(request.body) as Map<String, dynamic>;
      final browseId = body['browseId'] as String;
      final cookie = request.headers['cookie'];
      requests.add((cookie, browseId));
      if (cookie == 'SAPISID=first' && browseId == 'FEmusic_home') {
        return firstHome.future;
      }
      final title = cookie ?? 'guest';
      if (browseId != 'FEmusic_home') return http.Response('{}', 200);
      return http.Response(_feed(title), 200);
    });
    addTearDown(httpClient.close);
    final app = AppState(
      uiMode: UiMode.real,
      credentialStore: credentialStore,
      settingsStore: settingsStore,
      config: AppConfig(maxRetries: 0, bootstrapVisitorData: false),
      httpClient: httpClient,
      audioEngine: FakeAudioEngine(),
    );
    await app.init();
    addTearDown(app.dispose);
    await app.settings.setPerformanceMode(true);

    final first = _account('first', '@first', 'first');
    final second = _account('second', '@second', 'second');
    final settings = app.settings;
    expect((await settings.addAccount(first)).ok, isTrue);
    expect((await settings.addAccount(second)).ok, isTrue);
    await Future<void>.delayed(Duration.zero);
    expect(settings.activeAccount?.id, second.id);
    expect(app.home.snapshot.feed?.rows.single.title, 'SAPISID=second');
    expect(
      requests
          .where((request) => request.$1 == 'SAPISID=second')
          .map((request) => request.$2),
      containsAll([
        'FEmusic_home',
        'FEmusic_library_landing',
        'FEmusic_liked_playlists',
        'VLLM',
        'FEmusic_history',
      ]),
    );

    firstHome.complete(http.Response(_feed('Stale first profile'), 200));
    await Future<void>.delayed(Duration.zero);
    expect(app.home.snapshot.feed?.rows.single.title, 'SAPISID=second');

    final renewed = _account('new-id', '@SECOND', 'renewed');
    expect((await settings.addAccount(renewed)).ok, isTrue);
    expect(settings.accounts, hasLength(2));
    expect(settings.activeAccount?.id, second.id);
    expect(settings.activeAccount?.authCredentials, 'SAPISID=renewed');
    expect((await settings.switchAccount(first.id)).ok, isTrue);
    expect(settings.activeAccount?.id, first.id);
    expect((await settings.removeAccount(first.id)).ok, isTrue);
    expect(settings.activeAccount?.id, second.id);
    expect(
      settings.performanceMode,
      isFalse,
      reason: 'The guest performance preference stays with the guest profile.',
    );
    expect((await settingsStore.readAll())['performanceMode'], isTrue);

    final restoredAuth = SapisidHashAuth(store: credentialStore);
    await restoredAuth.restoreAccounts();
    expect(restoredAuth.accounts.single.id, second.id);
    expect(restoredAuth.activeAccount?.authCredentials, 'SAPISID=renewed');
  });

  test('Google Sign-In keeps multi-login accounts distinct via authUser/pageId and respects cancellation', () async {
    final seenHeaders =
        <(String path, String? authUser, String? pageId, String? onBehalfOf)>[];
    final queue = <GoogleSignInResult?>[
      const GoogleSignInResult(
        cookieHeader: 'SAPISID=shared_jar; SID=shared_sid',
        authUser: '0',
      ),
      null, // Cancelled attempt must leave active account unchanged.
      const GoogleSignInResult(
        cookieHeader: 'SAPISID=shared_jar; SID=shared_sid',
        authUser: '1',
        pageId: '10987654321',
      ),
    ];
    final launcher = _FakeGoogleSignInLauncher(queue);
    final credentialStore = InMemoryCredentialStore();
    final httpClient = MockClient((request) async {
      final authUser =
          request.headers['X-Goog-AuthUser'] ??
          request.headers['x-goog-authuser'];
      final pageId =
          request.headers['X-Goog-PageId'] ?? request.headers['x-goog-pageid'];
      final body = request.body.isEmpty
          ? const <String, dynamic>{}
          : jsonDecode(request.body) as Map<String, dynamic>;
      final ctxUser =
          (body['context'] as Map<String, dynamic>?)?['user']
              as Map<String, dynamic>?;
      final onBehalfOf = ctxUser?['onBehalfOfUser'] as String?;
      seenHeaders.add((request.url.path, authUser, pageId, onBehalfOf));

      if (request.url.path.endsWith('/account/account_menu')) {
        if (authUser == '1') {
          return http.Response(
            jsonEncode({
              'activeAccountHeaderRenderer': {
                'accountName': {'simpleText': 'Work Account'},
                'channelHandle': {'simpleText': '@work'},
              },
            }),
            200,
          );
        }
        return http.Response(
          jsonEncode({
            'activeAccountHeaderRenderer': {
              'accountName': {'simpleText': 'Personal Account'},
              'channelHandle': {'simpleText': '@personal'},
            },
          }),
          200,
        );
      }
      if (request.url.path.endsWith('/browse') &&
          body['browseId'] == 'FEmusic_home') {
        return http.Response(_feed('Home for user $authUser'), 200);
      }
      return http.Response('{}', 200);
    });
    addTearDown(httpClient.close);

    final app = AppState(
      uiMode: UiMode.real,
      credentialStore: credentialStore,
      googleSignInLauncher: launcher,
      config: AppConfig(maxRetries: 0, bootstrapVisitorData: false),
      httpClient: httpClient,
      audioEngine: FakeAudioEngine(),
    );
    await app.init();
    addTearDown(app.dispose);

    // 1. Sign in as Account A (authUser=0)
    final firstRes = await app.settings.signInWithGoogle();
    expect(firstRes.ok, isTrue);
    await Future<void>.delayed(Duration.zero);
    expect(app.settings.accounts, hasLength(1));
    expect(app.settings.activeAccount?.handleOrEmail, '@personal');
    expect(app.settings.activeAccount?.authUser, '0');
    expect(app.settings.activeAccount?.pageId, isNull);
    expect(app.home.snapshot.feed?.rows.single.title, 'Home for user 0');

    // 2. Cancel second sign-in -> must keep Account A active untouched
    final cancelRes = await app.settings.signInWithGoogle();
    expect(cancelRes.ok, isTrue);
    expect(app.settings.accounts, hasLength(1));
    expect(app.settings.activeAccount?.handleOrEmail, '@personal');

    // 3. Sign in as Account B (same SAPISID jar, authUser=1 + pageId)
    final secondRes = await app.settings.signInWithGoogle();
    expect(secondRes.ok, isTrue);
    await Future<void>.delayed(Duration.zero);
    expect(app.settings.accounts, hasLength(2));
    expect(app.settings.activeAccount?.handleOrEmail, '@work');
    expect(app.settings.activeAccount?.authUser, '1');
    expect(app.settings.activeAccount?.pageId, '10987654321');
    expect(app.home.snapshot.feed?.rows.single.title, 'Home for user 1');
    expect(
      seenHeaders.any(
        (entry) =>
            entry.$1.endsWith('/account/account_menu') &&
            entry.$2 == '1' &&
            entry.$3 == '10987654321' &&
            entry.$4 == '10987654321',
      ),
      isTrue,
    );

    // 4. Switch back to Account A and verify headers flip back to authUser=0
    final personalId = app.settings.accounts
        .firstWhere((a) => a.handleOrEmail == '@personal')
        .id;
    seenHeaders.clear();
    expect((await app.settings.switchAccount(personalId)).ok, isTrue);
    await Future<void>.delayed(Duration.zero);
    expect(app.home.snapshot.feed?.rows.single.title, 'Home for user 0');
    expect(
      seenHeaders.any(
        (entry) =>
            entry.$1.endsWith('/browse') &&
            entry.$2 == '0' &&
            entry.$3 == null &&
            entry.$4 == null,
      ),
      isTrue,
    );

    // 5. Persistence round-trip preserves authUser & pageId
    final restoredAuth = SapisidHashAuth(store: credentialStore);
    await restoredAuth.restoreAccounts();
    expect(restoredAuth.accounts, hasLength(2));
    final restoredWork = restoredAuth.accounts.firstWhere(
      (a) => a.handleOrEmail == '@work',
    );
    expect(restoredWork.authUser, '1');
    expect(restoredWork.pageId, '10987654321');
  });

  test('Per-account listening seconds accumulate across account switches, persist across reload, and toggle showPerAccountAnalytics', () async {
    var now = DateTime.utc(2026, 6, 1, 12, 0, 0);
    final db = await AppDatabase.openInMemory(now: () => now);
    addTearDown(db.close);
    final settingsStore = SqliteSettingsStore(database: db, now: () => now);

    final saved = <SavedAccount>[];
    SavedAccount? active;
    final analytics = AnalyticsState(
      now: () => now,
      settingsStore: settingsStore,
      getAccounts: () => saved,
      getActiveAccount: () => active,
    );
    addTearDown(analytics.dispose);

    // 0 accounts -> hidden
    expect(analytics.showPerAccountAnalytics, isFalse);

    final accountA = _account('acc_a', '@alice', 'a');
    final accountB = _account('acc_b', '@bob', 'b');
    saved.add(accountA);
    active = accountA;
    await analytics.syncSavedAccounts();
    // 1 account -> still hidden
    expect(analytics.showPerAccountAnalytics, isFalse);

    final tracker = AnalyticsTracker(
      sessionDao: ListeningSessionDao(db),
      trackDao: TrackDao(db, now: () => now),
      deviceId: db.deviceId,
      now: () => now,
      activeAccountId: () => active?.id,
      onAccountListeningRecorded: (accountId, deltaMs) {
        unawaited(analytics.recordAccountListeningMs(accountId, deltaMs));
      },
    );

    const track = Track(
      videoId: 'vid_phase95',
      title: 'Phase 9.5 Track',
      artists: [ArtistRef(name: 'Test Artist')],
      duration: Duration(minutes: 5),
    );

    // Listen 90s on Account A
    await tracker.onTrackStart(track, origin: QueueOrigin.home);
    now = now.add(const Duration(seconds: 90));
    await tracker.onTrackCompleted();
    await tracker.idle;

    // Add Account B and switch -> showPerAccountAnalytics flips true
    saved.add(accountB);
    active = accountB;
    tracker.onAccountChanged(active.id);
    await analytics.syncSavedAccounts();
    expect(analytics.showPerAccountAnalytics, isTrue);

    // Listen 30s on Account B
    await tracker.onTrackStart(track, origin: QueueOrigin.home);
    now = now.add(const Duration(seconds: 30));
    await tracker.onTrackCompleted();
    await tracker.idle;
    await Future<void>.delayed(Duration.zero);

    expect(analytics.accountListeningSeconds['acc_a'], 90);
    expect(analytics.accountListeningSeconds['acc_b'], 30);

    final breakdowns = analytics.accountBreakdowns;
    expect(breakdowns, hasLength(2));
    expect(breakdowns[0].accountId, 'acc_a');
    expect(breakdowns[0].listenedDuration, const Duration(seconds: 90));
    expect(breakdowns[0].shareRatio, closeTo(0.75, 0.001));
    expect(breakdowns[0].isActive, isFalse);
    expect(breakdowns[1].accountId, 'acc_b');
    expect(breakdowns[1].listenedDuration, const Duration(seconds: 30));
    expect(breakdowns[1].shareRatio, closeTo(0.25, 0.001));
    expect(breakdowns[1].isActive, isTrue);

    // Reload into a fresh AnalyticsState backed by the same SqliteSettingsStore
    final reloaded = AnalyticsState(
      now: () => now,
      settingsStore: settingsStore,
      getAccounts: () => saved,
      getActiveAccount: () => active,
    );
    addTearDown(reloaded.dispose);
    await reloaded.restoreAccountListening();
    expect(reloaded.showPerAccountAnalytics, isTrue);
    expect(reloaded.accountListeningSeconds['acc_a'], 90);
    expect(reloaded.accountListeningSeconds['acc_b'], 30);

    // Removing Account B hides the breakdown section and excludes Account B
    // from visible breakdowns, while preserving its listening duration on disk
    // so signing back into Account B restores its exact listening time.
    saved.removeWhere((a) => a.id == 'acc_b');
    active = accountA;
    await reloaded.syncSavedAccounts();
    expect(reloaded.showPerAccountAnalytics, isFalse);
    expect(reloaded.accountBreakdowns.map((b) => b.accountId), ['acc_a']);
    expect(reloaded.accountListeningSeconds['acc_b'], 30);

    // Signing back into Account B restores its breakdown entry immediately.
    saved.add(accountB);
    active = accountB;
    await reloaded.syncSavedAccounts();
    expect(reloaded.showPerAccountAnalytics, isTrue);
    expect(
      reloaded.accountBreakdowns
          .firstWhere((b) => b.accountId == 'acc_b')
          .listenedDuration,
      const Duration(seconds: 30),
    );
  });

  test(
    'Luna: lo oido con Apple cuenta aparte y no se reparte a otra',
    () async {
      var now = DateTime.utc(2026, 6, 1, 12);
      final db = await AppDatabase.openInMemory(now: () => now);
      addTearDown(db.close);
      final google = _account('acc_a', '@alice', 'a');
      final analytics = AnalyticsState(
        now: () => now,
        getAccounts: () => [google],
        getActiveAccount: () => google,
        getKnownAccountIds: () => {google.id},
      );
      addTearDown(analytics.dispose);
      final tracks = TrackDao(db, now: () => now);
      analytics.attachDatabase(
        database: db,
        analyticsDao: AnalyticsDao(db, now: () => now),
        trackDao: tracks,
      );
      String? quien() => analytics.cuentaAjenaActiva ?? google.id;
      final tracker = AnalyticsTracker(
        sessionDao: ListeningSessionDao(db),
        trackDao: tracks,
        deviceId: db.deviceId,
        now: () => now,
        activeAccountId: quien,
      );
      const track = Track(
        videoId: 'v',
        title: 'T',
        duration: Duration(hours: 1),
      );
      analytics.ponerCuentasAjenas([
        (id: 'apple', nombre: 'Apple Music', repaso: null),
      ], 'apple');
      tracker.onAccountChanged(quien());
      await tracker.onTrackStart(track, origin: QueueOrigin.home);
      now = now.add(const Duration(seconds: 90));
      await tracker.onTrackCompleted();
      analytics.ponerCuentasAjenas([
        (id: 'apple', nombre: 'Apple Music', repaso: null),
      ], null);
      tracker.onAccountChanged(quien());
      await tracker.onTrackStart(track, origin: QueueOrigin.home);
      now = now.add(const Duration(seconds: 30));
      await tracker.onTrackCompleted();
      await tracker.idle;
      await analytics.refresh();
      await analytics.refresh();
      expect(
        {
          for (final b in analytics.accountBreakdowns)
            b.displayName: b.listenedDuration.inSeconds,
        },
        {'Apple Music': 90, google.displayName: 30},
      );
      await analytics.selectAccount('luna:apple');
      expect(analytics.current.activeListening.inSeconds, 90);
      expect(analytics.homeSessions, hasLength(2));
    },
  );

  test('Signing out and signing back into the same account preserves custom profile, playlist covers, pins, preferences, and per-account statistics', () async {
    final db = await AppDatabase.openInMemory();
    addTearDown(db.close);
    final settingsStore = SqliteSettingsStore(database: db);
    final credentialStore = InMemoryCredentialStore();
    var now = DateTime.utc(2026, 12, 21, 14, 0);

    http.Client makeHttpClient() => MockClient((req) async {
      if (req.url.path.endsWith('/account/account_menu')) {
        return http.Response(
          jsonEncode({
            'activeAccountHeaderRenderer': {
              'accountName': {'simpleText': 'Returning Listener'},
              'channelHandle': {'simpleText': '@ReturningUser'},
              'accountPhoto': {
                'thumbnails': [
                  {'url': 'https://example.invalid/google_avatar.png'},
                ],
              },
            },
          }),
          200,
          headers: const {'content-type': 'application/json; charset=utf-8'},
        );
      }
      return http.Response('{}', 200);
    });

    final http1 = makeHttpClient();
    addTearDown(http1.close);
    final app1 = AppState(
      uiMode: UiMode.real,
      database: db,
      settingsStore: settingsStore,
      credentialStore: credentialStore,
      config: AppConfig(maxRetries: 0, bootstrapVisitorData: false),
      httpClient: http1,
      audioEngine: FakeAudioEngine(),
      now: () => now,
    );
    await app1.init();

    // 1. Sign in via cookie/Google flow (generates a random account ID).
    expect(
      (await app1.settings.importCookieHeader('SAPISID=session_one')).ok,
      isTrue,
    );
    final originalId = app1.settings.activeAccount!.id;
    expect(app1.settings.activeAccount?.handleOrEmail, '@ReturningUser');

    // 2. Customize profile name, avatar, playlist cover, pinned playlist,
    //    static theme, equalizer, and record a 3-minute listening session.
    await app1.settings.setCustomProfile(
      displayName: 'Custom Nickname',
      avatarPath: 'C:/custom/avatar.png',
    );
    await app1.settings.setPlaylistCover('PL_MY_LIST', 'file:///cover.gif');
    await app1.settings.setStaticThemeColor('cobalt');
    await app1.settings.setEqualizer(EqualizerSettings(enabled: true));
    await app1.library.togglePinSidebarPlaylist(
      const LibraryPlaylist(browseId: 'VLPL_MY_LIST', title: 'My Favorite Mix'),
    );

    final tracker = AnalyticsTracker(
      sessionDao: ListeningSessionDao(db),
      trackDao: TrackDao(db, now: () => now),
      deviceId: db.deviceId,
      now: () => now,
      activeAccountId: () => originalId,
      onAccountListeningRecorded: (accountId, deltaMs) {
        unawaited(app1.analytics.recordAccountListeningMs(accountId, deltaMs));
      },
    );
    const track = Track(
      videoId: 'vid_persist_1',
      title: 'Persistent Song',
      artists: [ArtistRef(name: 'Persistent Artist')],
      duration: Duration(minutes: 3),
    );
    await tracker.onTrackStart(track, origin: QueueOrigin.home);
    now = now.add(const Duration(minutes: 3));
    await tracker.onTrackCompleted();
    await tracker.idle;
    await Future<void>.delayed(Duration.zero);

    // 3. Sign out completely and dispose (simulating full app restart).
    expect((await app1.settings.removeAccount(originalId)).ok, isTrue);
    expect(app1.settings.accounts, isEmpty);
    expect(app1.settings.hasCustomProfile, isFalse);
    await app1.dispose();

    // 4. Restart app and sign back into the same Google account with a brand
    //    new session cookie.
    now = now.add(const Duration(minutes: 5));
    final http2 = makeHttpClient();
    addTearDown(http2.close);
    final app2 = AppState(
      uiMode: UiMode.real,
      database: db,
      settingsStore: settingsStore,
      credentialStore: credentialStore,
      config: AppConfig(maxRetries: 0, bootstrapVisitorData: false),
      httpClient: http2,
      audioEngine: FakeAudioEngine(),
      now: () => now,
    );
    await app2.init();
    addTearDown(app2.dispose);
    expect(app2.settings.accounts, isEmpty);

    expect(
      (await app2.settings.importCookieHeader('SAPISID=session_two_new')).ok,
      isTrue,
    );
    await Future<void>.delayed(Duration.zero);

    // 5. Same canonical account ID is restored along with ALL local data!
    expect(app2.settings.activeAccount?.id, originalId);
    expect(app2.settings.effectiveDisplayName, 'Custom Nickname');
    expect(app2.settings.effectiveAvatarSource, 'C:/custom/avatar.png');
    expect(app2.settings.playlistCover('PL_MY_LIST'), 'file:///cover.gif');
    expect(app2.settings.staticThemeColorId, 'cobalt');
    expect(app2.settings.equalizer.enabled, isTrue);
    expect(app2.library.pinnedSidebarPlaylists.map((p) => p.browseId), [
      'VLPL_MY_LIST',
    ]);

    // 6. Per-account Statistics filter shows the full 3m / 1 session history.
    await app2.analytics.selectAccount(originalId);
    expect(app2.analytics.current.activeListening.inSeconds, 180);
    expect(app2.analytics.current.plays, 1);
    expect(app2.analytics.accountListeningSeconds[originalId], 180);
  });

  test('Restore skips unsupported accounts before parsing and keeps legacy Google profiles', () async {
    final store = InMemoryCredentialStore();
    final legacy = _account('first', '@first', 'one').toJson()
      ..remove('provider');
    final current = _account('second', '@second', 'two').toJson();
    final unrelated = {
      'id': 'old',
      'provider': 'other',
      'authCredentials': 'SAPISID=ignored',
    };
    final auth = SapisidHashAuth(store: store);
    await store.writeAccounts(
      jsonEncode({
        'activeAccountId': 'old',
        'accounts': [unrelated, legacy, current],
      }),
    );
    await auth.restoreAccounts();
    expect(auth.accounts.map((a) => a.id), ['first', 'second']);
    expect(auth.activeAccount?.id, 'first');
    await auth.saveAccounts(auth.accounts, auth.accounts.last);
    await auth.restoreAccounts();
    expect(auth.activeAccount?.id, 'second');
    await store.writeAccounts(
      jsonEncode({
        'activeAccountId': 'old',
        'accounts': [unrelated],
      }),
    );
    await auth.restoreAccounts();
    expect(auth.accounts, isEmpty);
    expect(auth.activeAccount, isNull);
    expect(auth.status.isAuthenticated, isFalse);
  });

  test('Single-account orphaned legacy rows reconcile into active account so All accounts and account filter match', () async {
    final db = await AppDatabase.openInMemory();
    addTearDown(db.close);
    final settingsStore = SqliteSettingsStore(database: db);
    final credStore = InMemoryCredentialStore();
    final httpClient = MockClient((_) async => http.Response('{}', 200));
    addTearDown(httpClient.close);

    final app = AppState(
      uiMode: UiMode.real,
      database: db,
      settingsStore: settingsStore,
      credentialStore: credStore,
      config: AppConfig(maxRetries: 0, bootstrapVisitorData: false),
      httpClient: httpClient,
      audioEngine: FakeAudioEngine(),
    );
    await app.init();
    addTearDown(app.dispose);

    await app.settings.addAccount(
      SavedAccount(
        id: 'active_solo',
        displayName: 'Solo User',
        handleOrEmail: '@solo_user',
        authCredentials: 'SAPISID=solo_cookie',
        addedAt: DateTime.utc(2026),
      ),
    );

    final sessionDao = ListeningSessionDao(db);
    final nowMs = DateTime.utc(2026, 12, 21, 14).millisecondsSinceEpoch;
    // 16m under an orphaned pre-registry account ID + 40m under active_solo.
    await sessionDao.insertCompletedSession(
      ListeningSessionRecord(
        id: 'evt_orphan_1',
        accountId: 'legacy_orphan_9966',
        provider: 'youtubeMusic',
        videoId: 'vid_orphan',
        title: 'Orphan Track',
        artistLabel: 'Artist A',
        startedAtMs: nowMs - 3600000,
        endedAtMs: nowMs - 3600000 + 16 * 60000,
        activeMs: 16 * 60000,
        source: AnalyticsSource.home,
        offline: false,
        outcome: PlayEventOutcome.completed,
        deviceId: db.deviceId,
        appVersion: '1.0.0',
        createdAtMs: nowMs - 3600000,
        updatedAtMs: nowMs - 3600000,
      ),
    );
    await sessionDao.insertCompletedSession(
      ListeningSessionRecord(
        id: 'evt_active_1',
        accountId: 'active_solo',
        provider: 'youtubeMusic',
        videoId: 'vid_active',
        title: 'Active Track',
        artistLabel: 'Artist B',
        startedAtMs: nowMs,
        endedAtMs: nowMs + 40 * 60000,
        activeMs: 40 * 60000,
        source: AnalyticsSource.home,
        offline: false,
        outcome: PlayEventOutcome.completed,
        deviceId: db.deviceId,
        appVersion: '1.0.0',
        createdAtMs: nowMs,
        updatedAtMs: nowMs,
      ),
    );

    await app.analytics.refresh();
    expect(app.analytics.current.activeListening.inMinutes, 56);
    expect(app.analytics.current.plays, 2);

    await app.analytics.selectAccount('active_solo');
    expect(app.analytics.current.activeListening.inMinutes, 56);
    expect(app.analytics.current.plays, 2);
  });

  test('Signing out of a second account hides its rows from All accounts without merging them into the remaining account', () async {
    final db = await AppDatabase.openInMemory();
    addTearDown(db.close);
    final settingsStore = SqliteSettingsStore(database: db);
    final credStore = InMemoryCredentialStore();
    final httpClient = MockClient((_) async => http.Response('{}', 200));
    addTearDown(httpClient.close);

    final app = AppState(
      uiMode: UiMode.real,
      database: db,
      settingsStore: settingsStore,
      credentialStore: credStore,
      config: AppConfig(maxRetries: 0, bootstrapVisitorData: false),
      httpClient: httpClient,
      audioEngine: FakeAudioEngine(),
    );
    await app.init();
    addTearDown(app.dispose);

    await app.settings.addAccount(_account('acc_one', '@one', 'cookie_one'));
    await app.settings.addAccount(_account('acc_two', '@two', 'cookie_two'));
    await app.settings.flushPendingPersistence();

    final sessionDao = ListeningSessionDao(db);
    final nowMs = DateTime.utc(2026, 12, 21, 16).millisecondsSinceEpoch;
    await sessionDao.insertCompletedSession(
      ListeningSessionRecord(
        id: 'evt_one',
        accountId: 'acc_one',
        provider: 'youtubeMusic',
        videoId: 'vid_one',
        title: 'Song One',
        artistLabel: 'Artist One',
        startedAtMs: nowMs,
        endedAtMs: nowMs + 40 * 60000,
        activeMs: 40 * 60000,
        source: AnalyticsSource.home,
        offline: false,
        outcome: PlayEventOutcome.completed,
        deviceId: db.deviceId,
        appVersion: '1.0.0',
        createdAtMs: nowMs,
        updatedAtMs: nowMs,
      ),
    );
    await sessionDao.insertCompletedSession(
      ListeningSessionRecord(
        id: 'evt_two',
        accountId: 'acc_two',
        provider: 'youtubeMusic',
        videoId: 'vid_two',
        title: 'Song Two',
        artistLabel: 'Artist Two',
        startedAtMs: nowMs + 1000,
        endedAtMs: nowMs + 1000 + 16 * 60000,
        activeMs: 16 * 60000,
        source: AnalyticsSource.home,
        offline: false,
        outcome: PlayEventOutcome.completed,
        deviceId: db.deviceId,
        appVersion: '1.0.0',
        createdAtMs: nowMs + 1000,
        updatedAtMs: nowMs + 1000,
      ),
    );

    await app.analytics.refresh();
    expect(app.analytics.current.activeListening.inMinutes, 56);

    // Sign out Account Two -> All accounts now matches Account One (40m)
    // and never merges Account Two's 16m into Account One.
    await app.settings.removeAccount('acc_two');
    await app.analytics.refresh();
    expect(app.analytics.current.activeListening.inMinutes, 40);
    await app.analytics.selectAccount('acc_one');
    expect(app.analytics.current.activeListening.inMinutes, 40);

    // Sign back into Account Two -> canonical ID & 16m return intact.
    await app.settings.addAccount(
      SavedAccount(
        id: 'acc_two_fresh_random',
        displayName: 'Account acc_two',
        handleOrEmail: '@two',
        authCredentials: 'SAPISID=cookie_two_new',
        addedAt: DateTime.utc(2026),
      ),
    );
    expect(app.settings.activeAccount?.id, 'acc_two');
    await app.analytics.selectAccount(null);
    expect(app.analytics.current.activeListening.inMinutes, 56);

    // Switching from All accounts -> single account -> All accounts must NEVER
    // emit an intermediate all-zero snapshot to UI listeners.
    final observedMinutes = <int>[];
    final observedPlays = <int>[];
    void listener() {
      observedMinutes.add(app.analytics.current.activeListening.inMinutes);
      observedPlays.add(app.analytics.current.plays);
    }

    app.analytics.addListener(listener);
    await app.analytics.selectAccount('acc_one');
    await app.analytics.selectAccount(null);
    app.analytics.removeListener(listener);

    expect(observedMinutes, isNotEmpty);
    expect(observedMinutes.every((m) => m > 0), isTrue);
    expect(observedPlays.every((p) => p > 0), isTrue);
  });

  test('Handle-less Google account restores canonical ID via normalized name + avatar photo across sign-out and re-login', () async {
    final db = await AppDatabase.openInMemory();
    addTearDown(db.close);
    final settingsStore = SqliteSettingsStore(database: db);
    final credStore = InMemoryCredentialStore();

    var avatarSize = 's96-c';
    final mockHttp = MockClient((req) async {
      if (req.url.path.endsWith('/account/account_menu')) {
        return http.Response(
          jsonEncode({
            'activeAccountHeaderRenderer': {
              'accountName': {'simpleText': 'No Handle Listener'},
              'accountPhoto': {
                'thumbnails': [
                  {
                    'url':
                        'https://lh3.googleusercontent.com/a/stable_photo_hash=$avatarSize',
                    'width': 96,
                    'height': 96,
                  },
                ],
              },
            },
          }),
          200,
          headers: const {'content-type': 'application/json; charset=utf-8'},
        );
      }
      return http.Response('{}', 200);
    });
    addTearDown(mockHttp.close);

    final app = AppState(
      uiMode: UiMode.real,
      database: db,
      settingsStore: settingsStore,
      credentialStore: credStore,
      config: AppConfig(maxRetries: 0, bootstrapVisitorData: false),
      httpClient: mockHttp,
      audioEngine: FakeAudioEngine(),
    );
    await app.init();
    addTearDown(app.dispose);

    expect(
      (await app.settings.importCookieHeader('SAPISID=first_cookie')).ok,
      isTrue,
    );
    final originalId = app.settings.activeAccount!.id;
    expect(app.settings.activeAccount!.handleOrEmail, isNull);

    await app.settings.removeAccount(originalId);
    await app.settings.flushPendingPersistence();

    // Re-login returns the same Google photo with a different `=s...` size suffix.
    avatarSize = 's128-c';
    expect(
      (await app.settings.importCookieHeader('SAPISID=second_cookie')).ok,
      isTrue,
    );
    expect(app.settings.activeAccount?.id, originalId);
  });
}

final class _FakeGoogleSignInLauncher implements GoogleSignInLauncher {
  _FakeGoogleSignInLauncher(this._responses);

  final List<GoogleSignInResult?> _responses;
  int calls = 0;

  @override
  Future<GoogleSignInResult?> signIn({String? windowTitle}) async {
    calls++;
    if (_responses.isEmpty) return null;
    return _responses.removeAt(0);
  }
}

SavedAccount _account(String id, String handle, String secret) => SavedAccount(
  id: id,
  displayName: 'Account $id',
  handleOrEmail: handle,
  authCredentials: 'SAPISID=$secret',
  addedAt: DateTime.utc(2026),
);

String _feed(String title) => jsonEncode({
  'contents': {
    'sectionListRenderer': {
      'contents': [
        {
          'musicShelfRenderer': {
            'title': {'simpleText': title},
            'contents': [
              {
                'musicResponsiveListItemRenderer': {
                  'playlistItemData': {'videoId': 'test_track'},
                  'flexColumns': [
                    {
                      'musicResponsiveListItemFlexColumnRenderer': {
                        'text': {
                          'runs': [
                            {'text': 'Test track'},
                          ],
                        },
                      },
                    },
                  ],
                },
              },
            ],
          },
        },
      ],
    },
  },
});
