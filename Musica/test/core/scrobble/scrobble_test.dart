import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:ytmusic_client/core/config/settings_store.dart';
import 'package:ytmusic_client/core/innertube/models/models.dart';
import 'package:ytmusic_client/core/scrobble/listenbrainz_client.dart';
import 'package:ytmusic_client/core/scrobble/scrobble_coordinator.dart';
import 'package:ytmusic_client/core/scrobble/scrobble_models.dart';
import 'package:ytmusic_client/core/scrobble/scrobble_secret_store.dart';
import 'package:ytmusic_client/core/storage/app_database.dart';
import 'package:ytmusic_client/core/storage/scrobble_dao.dart';
import 'package:ytmusic_client/state/commands.dart';
import 'package:ytmusic_client/state/scrobble_state.dart';

void main() {
  test('cleanScrobbleArtist strips YouTube Music Topic suffixes and threshold enforces >=30s & min(50%, 4m)', () {
    expect(cleanScrobbleArtist('Natori - Topic'), 'Natori');
    expect(cleanScrobbleArtist('Mitski — topic'), 'Mitski');
    expect(
      cleanScrobbleArtist('TV Girl - Topic, George Clanton - Topic'),
      'TV Girl, George Clanton',
    );

    // < 30s track is never scrobble-eligible.
    expect(computeScrobbleThresholdMs(29000), isNull);
    // 30s track -> 15s (50%).
    expect(computeScrobbleThresholdMs(30000), 15000);
    // 3m track -> 90s (50%).
    expect(computeScrobbleThresholdMs(180000), 90000);
    // 10m track -> 4m cap (240s, not 300s).
    expect(computeScrobbleThresholdMs(600000), 240000);
  });

  test('buildListenBrainzPayload builds valid playing_now and single JSON payloads', () {
    const scrobble = ScrobbleTrack(
      artist: 'Natori',
      title: 'Overdose',
      album: 'Theater',
      durationSeconds: 197,
      startedAtSeconds: 1700000000,
      videoId: 'H08YWE4CIFQ',
    );

    final nowPlaying = buildListenBrainzPayload(
      track: scrobble,
      playingNow: true,
    );
    expect(nowPlaying['listen_type'], 'playing_now');
    final npEntry =
        (nowPlaying['payload'] as List).single as Map<String, dynamic>;
    expect(npEntry.containsKey('listened_at'), isFalse);
    final npMeta = npEntry['track_metadata'] as Map<String, dynamic>;
    expect(npMeta['artist_name'], 'Natori');
    expect(npMeta['track_name'], 'Overdose');
    expect(npMeta['release_name'], 'Theater');

    final single = buildListenBrainzPayload(track: scrobble, playingNow: false);
    expect(single['listen_type'], 'single');
    final sEntry = (single['payload'] as List).single as Map<String, dynamic>;
    expect(sEntry['listened_at'], 1700000000);
  });

  test('ScrobbleCoordinator enforces threshold, resists seek abuse, deduplicates once per play, and flushes SQLite offline queue per profile', () async {
    var fakeNow = DateTime.utc(2026, 12, 23, 18, 0, 0);
    final db = await AppDatabase.openInMemory(now: () => fakeNow);
    addTearDown(db.close);
    final dao = ScrobbleDao(db, now: () => fakeNow);

    var activeProfile = 'profile_A';
    var failNetwork = false;
    final nowPlayingSent = <String>[];
    final scrobblesSent =
        <
          ({
            String profile,
            ScrobbleProvider provider,
            String title,
            String artist,
            int ts,
          })
        >[];

    final coordinator = ScrobbleCoordinator(
      activeProfileId: () => activeProfile,
      enabledProvidersForProfile: (_) => const [ScrobbleProvider.listenBrainz],
      sendNowPlaying: (profile, track) async {
        nowPlayingSent.add('$profile:${track.artist}-${track.title}');
      },
      submitScrobble: (profile, provider, track) async {
        if (failNetwork) {
          throw const ScrobbleApiException('offline');
        }
        scrobblesSent.add((
          profile: profile,
          provider: provider,
          title: track.title,
          artist: track.artist,
          ts: track.startedAtSeconds,
        ));
      },
      dao: dao,
      now: () => fakeNow,
    );
    addTearDown(coordinator.dispose);

    // 1. Short track (< 30s) -> Now Playing fires, NEVER scrobbles.
    coordinator.onTrackStart(
      const Track(
        videoId: 'short_1',
        title: 'Intro Skit',
        artists: [ArtistRef(name: 'Artist - Topic')],
        duration: Duration(seconds: 25),
      ),
    );
    fakeNow = fakeNow.add(const Duration(seconds: 25));
    coordinator.onTrackCompleted();
    await coordinator.idle;
    expect(nowPlayingSent, ['profile_A:Artist-Intro Skit']);
    expect(scrobblesSent, isEmpty);

    // 2. Normal 3m track: seeking forward repeatedly after 10s must NOT trigger scrobble!
    coordinator.onTrackStart(
      const Track(
        videoId: 'track_1',
        title: 'Real Song',
        artists: [ArtistRef(name: 'Natori - Topic')],
        duration: Duration(minutes: 3),
      ),
    );
    fakeNow = fakeNow.add(const Duration(seconds: 10));
    coordinator.onSeek();
    coordinator.onSeek();
    coordinator.onPositionUpdate();
    await coordinator.idle;
    expect(scrobblesSent, isEmpty);

    // Pause for 5 minutes -> paused time must NOT count.
    coordinator.onPlaybackStateChanged(playing: false, buffering: false);
    fakeNow = fakeNow.add(const Duration(minutes: 5));
    coordinator.onPlaybackStateChanged(playing: true, buffering: false);
    coordinator.onPositionUpdate();
    await coordinator.idle;
    expect(scrobblesSent, isEmpty);

    // Listen 80 more active seconds (total 90s == 50% of 180s) -> scrobbles ONCE!
    fakeNow = fakeNow.add(const Duration(seconds: 80));
    coordinator.onPositionUpdate();
    await coordinator.idle;
    expect(scrobblesSent, hasLength(1));
    expect(scrobblesSent.first.artist, 'Natori');
    expect(scrobblesSent.first.title, 'Real Song');

    // Further ticks + track completion must NOT duplicate scrobble!
    fakeNow = fakeNow.add(const Duration(seconds: 90));
    coordinator.onPositionUpdate();
    coordinator.onTrackCompleted();
    await coordinator.idle;
    expect(scrobblesSent, hasLength(1));

    // 3. Offline failure -> persisted to SQLite under profile_A, isolated from profile_B!
    failNetwork = true;
    coordinator.onTrackStart(
      const Track(
        videoId: 'track_off_1',
        title: 'Offline Song 1',
        artists: [ArtistRef(name: 'Artist Off')],
        duration: Duration(minutes: 2),
      ),
    );
    fakeNow = fakeNow.add(const Duration(seconds: 65));
    coordinator.onPositionUpdate();
    await coordinator.idle;

    expect(await dao.pendingCount(profileId: 'profile_A'), 1);
    expect(await dao.pendingCount(profileId: 'profile_B'), 0);

    // Switching to profile_B must NOT flush profile_A's queue.
    activeProfile = 'profile_B';
    failNetwork = false;
    final flushedB = await coordinator.flushPending(ignoreBackoff: true);
    expect(flushedB, 0);
    expect(await dao.pendingCount(profileId: 'profile_A'), 1);

    // Switching back to profile_A & advancing past retry backoff flushes chronologically!
    activeProfile = 'profile_A';
    fakeNow = fakeNow.add(const Duration(minutes: 2));
    final flushedA = await coordinator.flushPending(ignoreBackoff: false);
    expect(flushedA, 1);
    expect(await dao.pendingCount(profileId: 'profile_A'), 0);
    expect(scrobblesSent, hasLength(2));
  });

  test('ScrobbleState handles ListenBrainz token validation and strict profile isolation', () async {
    final settingsStore = InMemorySettingsStore();
    final secretStore = InMemoryScrobbleSecretStore();
    var currentProfile = 'prof_1';

    final mockHttp = MockClient((req) async {
      if (req.url.path.endsWith('/1/validate-token')) {
        if (req.headers['Authorization'] == 'Token valid_lb_tok') {
          return http.Response(
            jsonEncode({'valid': true, 'user_name': 'lb_alice'}),
            200,
          );
        }
        return http.Response(jsonEncode({'valid': false}), 401);
      }
      return http.Response('{}', 200);
    });
    addTearDown(mockHttp.close);

    final state = ScrobbleState(
      httpClient: mockHttp,
      settingsStore: settingsStore,
      secretStore: secretStore,
      activeProfileId: () => currentProfile,
    );
    addTearDown(state.dispose);
    await state.reloadActiveProfile();

    // ListenBrainz invalid token rejected; valid token saved securely.
    final badLb = await state.connectListenBrainz(token: 'wrong_tok');
    expect(badLb, isA<CommandFailure>());
    final okLb = await state.connectListenBrainz(token: 'valid_lb_tok');
    expect(okLb, isA<CommandSuccess<String>>());
    expect(state.status.listenBrainzConnected, isTrue);
    expect(state.status.listenBrainzUsername, 'lb_alice');

    // Secrets must NEVER appear in SettingsStore JSON!
    final rawSettings = jsonEncode(await settingsStore.readAll());
    expect(rawSettings, isNot(contains('valid_lb_tok')));

    // Switch to prof_2 -> completely isolated (not connected).
    currentProfile = 'prof_2';
    await state.reloadActiveProfile();
    expect(state.status.listenBrainzConnected, isFalse);

    // Switch back to prof_1 -> restored cleanly!
    currentProfile = 'prof_1';
    await state.reloadActiveProfile();
    expect(state.status.listenBrainzConnected, isTrue);
    expect(state.status.listenBrainzUsername, 'lb_alice');
  });
}
