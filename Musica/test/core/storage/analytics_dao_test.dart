import 'package:flutter_test/flutter_test.dart';
import 'package:ytmusic_client/core/analytics/analytics_models.dart';
import 'package:ytmusic_client/core/innertube/models/models.dart';
import 'package:ytmusic_client/core/storage/analytics_dao.dart';
import 'package:ytmusic_client/core/storage/app_database.dart';
import 'package:ytmusic_client/core/storage/listening_session_dao.dart';
import 'package:ytmusic_client/core/storage/sync_dao.dart';
import 'package:ytmusic_client/core/storage/track_dao.dart';
import 'package:ytmusic_client/core/util/util.dart';

void main() {
  group('TrackDao & AnalyticsDao', () {
    test(
      'upserts tracks preserving first_seen_ms and non-null loudnessDb',
      () async {
        final db = await AppDatabase.openInMemory();
        addTearDown(db.close);
        final trackDao = TrackDao(db);

        const initialTrack = Track(
          videoId: 'v1',
          title: 'First Title',
          artists: [ArtistRef(id: 'ar1', name: 'Metric')],
          album: AlbumRef(id: 'al1', name: 'Fantasies', year: 2009),
          duration: Duration(minutes: 4, seconds: 54),
        );
        await trackDao.upsertTrack(
          initialTrack,
          loudnessDb: -2.4,
          loudnessPerFormat: true,
          now: DateTime.utc(2026, 12, 10, 10, 0),
        );

        // Second upsert from VISIONOS where loudnessDb is null must preserve -2.4 dB and first_seen_ms.
        await trackDao.upsertTrack(
          const Track(
            videoId: 'v1',
            title: 'Black Sheep',
            artists: [ArtistRef(id: 'ar1', name: 'Metric')],
            duration: Duration.zero,
          ),
          loudnessDb: null,
          now: DateTime.utc(2026, 12, 10, 11, 0),
        );

        final entry = await trackDao.findByVideoId('v1');
        expect(entry, isNotNull);
        expect(entry!.track.title, 'Black Sheep');
        expect(entry.track.duration, const Duration(minutes: 4, seconds: 54));
        expect(entry.loudnessDb, closeTo(-2.4, 1e-6));
        expect(entry.loudnessPerFormat, isTrue);
        expect(
          entry.firstSeenMs,
          DateTime.utc(2026, 12, 10, 10, 0).millisecondsSinceEpoch,
        );
        expect(await trackDao.countTracks(), 1);
      },
    );

    test('computes topTracks, topArtists, dailyListening, timeframes, and preserves cross-device rows without local tracks cache', () async {
      final anchorNow = DateTime.utc(2026, 12, 10, 18, 0, 0);
      final db = await AppDatabase.openInMemory(
        deviceId: '01900000000070008000000000000001',
        now: () => anchorNow,
      );
      addTearDown(db.close);

      final trackDao = TrackDao(db);
      final sessionDao = ListeningSessionDao(db);
      final analyticsDao = AnalyticsDao(db, now: () => anchorNow);

      // Cache only vid_a locally; vid_b (same artist) and vid_cross_device (remote device)
      // intentionally have NO row in local `tracks` table to prove cross-device resilience!
      await trackDao.upsertTrack(
        const Track(
          videoId: 'vid_a',
          title: 'Track A',
          artists: [ArtistRef(name: 'Artist Alpha')],
          duration: Duration(minutes: 3),
        ),
      );

      Future<void> addSession({
        required String videoId,
        required String title,
        required String artist,
        required DateTime startedUtc,
        required int activeMs,
        int durationMs = 180000,
        AnalyticsSource source = AnalyticsSource.radio,
        PlayEventOutcome outcome = PlayEventOutcome.completed,
        bool offline = false,
        String? owner,
        String deviceId = '01900000000070008000000000000001',
      }) {
        final startedMs = startedUtc.millisecondsSinceEpoch;
        return sessionDao.insertCompletedSession(
          ListeningSessionRecord(
            id: generateUuidV7Hex32(now: startedUtc),
            accountId: videoId == 'vid_a' || owner != null ? 'profile' : null,
            provider: owner ?? (videoId == 'vid_a' ? 'youtubeMusic' : null),
            videoId: videoId,
            title: title,
            artistLabel: artist,
            startedAtMs: startedMs,
            endedAtMs: startedMs + activeMs,
            activeMs: activeMs,
            trackDurationMs: durationMs,
            source: source,
            offline: offline,
            outcome: outcome,
            deviceId: deviceId,
            appVersion: '1.0.0',
            createdAtMs: startedMs,
            updatedAtMs: startedMs + activeMs,
          ),
        );
      }

      // Day 0 (Dec 10, within 7d): vid_a (120s completed) + vid_b (40s completed).
      await addSession(
        videoId: 'vid_a',
        title: 'Track A',
        artist: 'Artist Alpha',
        startedUtc: DateTime.utc(2026, 12, 10, 12, 0),
        activeMs: 120000,
        source: AnalyticsSource.home,
      );
      await addSession(
        videoId: 'vid_b',
        title: 'Track B',
        artist: 'Artist Alpha',
        startedUtc: DateTime.utc(2026, 12, 10, 14, 0),
        activeMs: 40000,
        source: AnalyticsSource.radio,
      );
      // Day -1 (Dec 9, within 7d): skipped vid_c.
      await addSession(
        videoId: 'vid_c',
        title: 'Track C',
        artist: 'Artist Beta',
        startedUtc: DateTime.utc(2026, 12, 9, 10, 0),
        activeMs: 15000,
        source: AnalyticsSource.search,
        outcome: PlayEventOutcome.skipped,
      );
      // Day -2 (Dec 8, within 7d): remote-device session WITHOUT local `tracks` entry!
      await addSession(
        videoId: 'vid_cross_device',
        title: 'Phone Song',
        artist: 'Remote Artist',
        startedUtc: DateTime.utc(2026, 12, 8, 9, 0),
        activeMs: 200000,
        source: AnalyticsSource.download,
        offline: true,
        deviceId: '01900000000070008000ffffffffffff',
      );
      // Day -15 (Nov 25, outside 7d, inside 30d): vid_a again.
      await addSession(
        videoId: 'vid_a',
        title: 'Track A',
        artist: 'Artist Alpha',
        startedUtc: DateTime.utc(2026, 11, 25, 16, 0),
        activeMs: 90000,
        source: AnalyticsSource.home,
      );
      // Day -45 (Oct 26, outside 30d, inside allTime): vid_old.
      await addSession(
        videoId: 'vid_old',
        title: 'Old Song',
        artist: 'Vintage Band',
        startedUtc: DateTime.utc(2026, 10, 26, 8, 0),
        activeMs: 300000,
        source: AnalyticsSource.link,
      );

      // Mixed legacy data must not appear in totals, recent tracks or sync.
      for (final id in ['external:track:one', 'foreignItem']) {
        await addSession(
          videoId: id,
          title: 'Legacy',
          artist: 'Other',
          startedUtc: anchorNow,
          activeMs: 60000,
          owner: id.contains(':') ? null : 'external',
        );
      }
      final sync = SyncDao(db);
      expect(await sync.countPendingPlayEvents(), 6);
      expect(await sync.listPendingPlayEvents(), hasLength(6));

      final allTime = await analyticsDao.loadSummary(
        timeframe: AnalyticsTimeframe.allTime,
      );
      final scoped = await analyticsDao.forAccount('profile').loadSummary();
      expect(scoped.totalListenedMs, greaterThan(0));
      expect(
        allTime.accountDurations[('profile', 'youtubeMusic')]?.inMilliseconds,
        scoped.totalListenedMs,
      );
      expect(allTime.recentSessions, hasLength(6));
      expect(allTime.totalListenedMs, 765000);
      expect(allTime.sessionCount, 6);
      expect(allTime.completedCount, 5);
      expect(allTime.skippedCount, 1);
      expect(allTime.completionRate, closeTo(5 / 6, 1e-6));
      expect(allTime.uniqueTracksCount, 5);
      expect(allTime.uniqueArtistsCount, 4);
      expect(allTime.offlinePlays, 1);
      // Consecutive days: Dec 10, Dec 9, Dec 8 = 3 days (gap before Nov 25).
      expect(allTime.currentStreakDays, 3);

      // Cross-device track must appear in topTracks despite absent local `tracks` row.
      expect(
        allTime.topTracks.any((t) => t.videoId == 'vid_cross_device'),
        isTrue,
      );
      expect(allTime.topTracks.first.videoId, 'vid_old');
      expect(allTime.topTracks.first.totalListenedMs, 300000);

      expect(allTime.topArtists.first.artistName, 'Vintage Band');
      expect(allTime.topArtists[1].artistName, 'Artist Alpha');
      expect(allTime.topArtists[1].totalListenedMs, 250000);
      expect(allTime.topArtists[1].plays, 3);
      expect(allTime.topArtists[1].uniqueTracks, 2);

      // 2. Last 7 Days summary excludes Nov 25 and Oct 26 sessions.
      final last7 = await analyticsDao.loadSummary(
        timeframe: AnalyticsTimeframe.last7Days,
      );
      expect(last7.totalListenedMs, 375000);
      expect(last7.sessionCount, 4);
      expect(last7.dailyBuckets.map((b) => b.dayKey).toList(), [
        '2026-12-10',
        '2026-12-09',
        '2026-12-08',
      ]);
      expect(last7.dailyBuckets.first.totalListenedMs, 160000);
      expect(last7.dailyBuckets.first.sessions, 2);

      // 3. Last 30 Days summary includes Nov 25, excludes Oct 26.
      final last30 = await analyticsDao.loadSummary(
        timeframe: AnalyticsTimeframe.last30Days,
      );
      expect(last30.totalListenedMs, 465000);
      expect(last30.sessionCount, 5);

      // 4. Recent sessions preserve cross-device duration + order descending.
      expect(allTime.recentSessions.first.videoId, 'vid_b');
      final crossSession = allTime.recentSessions.firstWhere(
        (s) => s.videoId == 'vid_cross_device',
      );
      expect(crossSession.trackDurationMs, 180000);
      expect(crossSession.listenedMs, 200000);
    });

    test('merges artists case-insensitively, keeps latest non-empty track title, and ignores open sessions in completionRate', () async {
      final anchorNow = DateTime.utc(2026, 12, 20, 18, 0, 0);
      final db = await AppDatabase.openInMemory(now: () => anchorNow);
      addTearDown(db.close);

      final sessionDao = ListeningSessionDao(db);
      final analyticsDao = AnalyticsDao(db, now: () => anchorNow);

      Future<void> addRow({
        required String videoId,
        required String title,
        required String artist,
        required DateTime startedUtc,
        required int activeMs,
        PlayEventOutcome outcome = PlayEventOutcome.completed,
      }) {
        final startedMs = startedUtc.millisecondsSinceEpoch;
        return sessionDao.insertCompletedSession(
          ListeningSessionRecord(
            id: generateUuidV7Hex32(now: startedUtc),
            videoId: videoId,
            title: title,
            artistLabel: artist,
            startedAtMs: startedMs,
            endedAtMs: outcome == PlayEventOutcome.open
                ? null
                : startedMs + activeMs,
            activeMs: activeMs,
            trackDurationMs: 180000,
            source: AnalyticsSource.home,
            offline: false,
            outcome: outcome,
            deviceId: db.deviceId,
            appVersion: '1.1.0',
            createdAtMs: startedMs,
            updatedAtMs: startedMs + activeMs,
          ),
        );
      }

      // Same video with older alphabetically-larger title and newer clean title.
      await addRow(
        videoId: 'vid_case_01',
        title: 'Zeta Old Name',
        artist: 'tv girl',
        startedUtc: DateTime.utc(2026, 12, 19, 10, 0),
        activeMs: 120000,
      );
      await addRow(
        videoId: 'vid_case_01',
        title: 'Alpha Latest Name',
        artist: 'TV Girl',
        startedUtc: DateTime.utc(2026, 12, 20, 10, 0),
        activeMs: 180000,
      );
      // Empty title snapshot falls back to videoId without crashing.
      await addRow(
        videoId: 'vid_empty_title',
        title: '   ',
        artist: '',
        startedUtc: DateTime.utc(2026, 12, 20, 11, 0),
        activeMs: 60000,
      );
      // Live in-progress open session must not penalize completionRate.
      await addRow(
        videoId: 'vid_live_now',
        title: 'Currently Playing',
        artist: 'TV Girl',
        startedUtc: DateTime.utc(2026, 12, 20, 17, 59),
        activeMs: 25000,
        outcome: PlayEventOutcome.open,
      );

      final summary = await analyticsDao.loadSummary(
        timeframe: AnalyticsTimeframe.allTime,
      );

      // 3 finalized completed sessions + 1 open -> 100% completion rate.
      expect(summary.sessionCount, 4);
      expect(summary.completedCount, 3);
      expect(summary.completionRate, closeTo(1.0, 1e-6));

      // Case-insensitive artist merge: 'tv girl' + 'TV Girl' -> 1 artist ('TV Girl'), plus 'Unknown artist'.
      expect(summary.uniqueArtistsCount, 2);
      expect(summary.topArtists, hasLength(2));
      expect(summary.topArtists.first.artistName, 'TV Girl');
      expect(summary.topArtists.first.plays, 3);
      expect(summary.topArtists.first.totalListenedMs, 325000);
      expect(summary.topArtists.first.uniqueTracks, 2);

      // Latest non-empty title snapshot wins over alphabetical MAX.
      expect(summary.topTracks.first.videoId, 'vid_case_01');
      expect(summary.topTracks.first.title, 'Alpha Latest Name');
      expect(summary.topTracks.first.artistLabel, 'TV Girl');

      // Empty title snapshot falls back to videoId cleanly.
      final emptyTitleTrack = summary.topTracks.firstWhere(
        (t) => t.videoId == 'vid_empty_title',
      );
      expect(emptyTitleTrack.title, 'vid_empty_title');
      expect(emptyTitleTrack.artistLabel, 'Unknown artist');
    });
  });
}
