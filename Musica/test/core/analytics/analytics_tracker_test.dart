import 'package:flutter_test/flutter_test.dart';
import 'package:ytmusic_client/core/analytics/analytics_models.dart';
import 'package:ytmusic_client/core/analytics/analytics_tracker.dart';
import 'package:ytmusic_client/core/innertube/models/models.dart';
import 'package:ytmusic_client/core/storage/app_database.dart';
import 'package:ytmusic_client/core/storage/listening_session_dao.dart';
import 'package:ytmusic_client/core/storage/track_dao.dart';

void main() {
  group('AnalyticsTracker', () {
    test('accumulates active ms, freezes during pause and buffering, and ignores seeks', () async {
      var fakeNow = DateTime.utc(2026, 12, 10, 10, 0, 0, 0);
      final db = await AppDatabase.openInMemory(now: () => fakeNow);
      addTearDown(db.close);

      final trackDao = TrackDao(db, now: () => fakeNow);
      final sessionDao = ListeningSessionDao(db);
      var commitCallbacks = 0;
      final tracker = AnalyticsTracker(
        sessionDao: sessionDao,
        trackDao: trackDao,
        deviceId: db.deviceId,
        now: () => fakeNow,
        checkpointIntervalMs: 15000,
        onSessionCommitted: () => commitCallbacks++,
      );

      const track = Track(
        videoId: 'vid_precise',
        title: 'Stopwatch Track',
        artists: [ArtistRef(name: 'Artist Exact')],
        duration: Duration(minutes: 3),
      );

      // Start playing at t=0s.
      await tracker.onTrackStart(track, origin: QueueOrigin.home);
      // Listen actively for 10,500 ms.
      fakeNow = fakeNow.add(const Duration(milliseconds: 10500));
      await tracker.onPositionUpdate(const Duration(milliseconds: 10500));
      expect(tracker.currentActiveMs, 10500);

      // Pause for 5,000 ms -> adds 0 ms!
      await tracker.onPlaybackStateChanged(
        playing: false,
        buffering: false,
        position: const Duration(milliseconds: 10500),
      );
      fakeNow = fakeNow.add(const Duration(milliseconds: 5000));
      expect(tracker.currentActiveMs, 10500);

      // Resume and listen actively for 20,250 ms (crosses 15s checkpoint cleanly).
      await tracker.onPlaybackStateChanged(
        playing: true,
        buffering: false,
        position: const Duration(milliseconds: 10500),
      );
      fakeNow = fakeNow.add(const Duration(milliseconds: 20250));
      await tracker.onPositionUpdate(const Duration(milliseconds: 30750));
      expect(tracker.currentActiveMs, 30750);

      // Forward seek from 30.75s -> 120s must NOT add 89,250 ms!
      await tracker.onSeek(
        const Duration(milliseconds: 30750),
        const Duration(seconds: 120),
      );
      expect(tracker.currentActiveMs, 30750);

      // Stall/buffering for 4,000 ms -> adds 0 ms!
      await tracker.onPlaybackStateChanged(
        playing: true,
        buffering: true,
        position: const Duration(seconds: 120),
      );
      fakeNow = fakeNow.add(const Duration(milliseconds: 4000));
      expect(tracker.currentActiveMs, 30750);

      // Recover from buffering, listen 5,000 ms, then backward seek 125s -> 10s.
      await tracker.onPlaybackStateChanged(
        playing: true,
        buffering: false,
        position: const Duration(seconds: 120),
      );
      fakeNow = fakeNow.add(const Duration(milliseconds: 5000));
      await tracker.onSeek(
        const Duration(seconds: 125),
        const Duration(seconds: 10),
      );
      expect(tracker.currentActiveMs, 35750);

      // Stop -> exact active total = 10,500 + 20,250 + 5,000 = 35,750 ms!
      await tracker.onStop();
      await tracker.idle;

      expect(commitCallbacks, 1);
      final sessions = await sessionDao.findRecentSessions();
      expect(sessions, hasLength(1));
      final saved = sessions.single;
      expect(saved.activeMs, 35750);
      expect(saved.outcome, PlayEventOutcome.replaced);
      expect(saved.source, AnalyticsSource.home);

      final segments = await sessionDao.findSegmentsForEvent(saved.id);
      expect(segments.fold<int>(0, (s, seg) => s + seg.activeMs), 35750);
      expect(segments.any((s) => s.endReason == SegmentEndReason.seek), isTrue);
      expect(await trackDao.findByVideoId('vid_precise'), isNotNull);
    });

    test(
      'Local downloads retain provider and account across gapless handoff',
      () async {
        var now = DateTime.utc(2026, 12, 13);
        final db = await AppDatabase.openInMemory(now: () => now);
        addTearDown(db.close);
        final dao = ListeningSessionDao(db);
        final tracker = AnalyticsTracker(
          sessionDao: dao,
          trackDao: TrackDao(db),
          deviceId: db.deviceId,
          now: () => now,
          activeAccountId: () => 'local-account',
        );
        await tracker.onTrackStart(
          const Track(videoId: 'firstTrack1', title: 'First'),
          origin: QueueOrigin.download,
          offline: true,
        );
        now = now.add(const Duration(seconds: 31));
        await tracker.onGaplessTransition(
          const Track(videoId: 'youtube1234', title: 'Next'),
          origin: QueueOrigin.download,
          offline: true,
        );
        now = now.add(const Duration(seconds: 31));
        await tracker.flush(isShutdown: true);
        final sessions = await dao.findRecentSessions();
        expect(sessions.map((s) => s.provider), [
          'youtubeMusic',
          'youtubeMusic',
        ]);
        expect(sessions.last.accountId, 'local-account');
        expect(sessions.last.offline, isTrue);
      },
    );
    test('flushes completed Track 1 on gapless transition and immediately tracks Track 2', () async {
      var fakeNow = DateTime.utc(2026, 12, 10, 12, 0, 0);
      final db = await AppDatabase.openInMemory(now: () => fakeNow);
      addTearDown(db.close);

      final trackDao = TrackDao(db, now: () => fakeNow);
      final sessionDao = ListeningSessionDao(db);
      final tracker = AnalyticsTracker(
        sessionDao: sessionDao,
        trackDao: trackDao,
        deviceId: db.deviceId,
        now: () => fakeNow,
      );

      const t1 = Track(
        videoId: 't1',
        title: 'First Song',
        duration: Duration(seconds: 120),
      );
      const t2 = Track(
        videoId: 't2',
        title: 'Second Song',
        duration: Duration(seconds: 150),
      );

      await tracker.onTrackStart(t1, origin: QueueOrigin.radio);
      fakeNow = fakeNow.add(const Duration(seconds: 120));

      await tracker.onGaplessTransition(t2, origin: QueueOrigin.radio);
      fakeNow = fakeNow.add(const Duration(seconds: 130));
      await tracker.flush(isShutdown: true);

      final sessions = await sessionDao.findRecentSessions();
      expect(sessions, hasLength(2));

      final s1 = sessions.firstWhere((s) => s.videoId == 't1');
      final s2 = sessions.firstWhere((s) => s.videoId == 't2');
      expect(s1.activeMs, 120000);
      expect(s1.outcome, PlayEventOutcome.completed);
      // t2 hit 130s / 150s = 86.7% >= 80% completion threshold even on shutdown!
      expect(s2.activeMs, 130000);
      expect(s2.outcome, PlayEventOutcome.completed);
    });

    test('filters sub-threshold taps (<2000ms) and classifies skipped vs interrupted vs completed', () async {
      var fakeNow = DateTime.utc(2026, 12, 10, 14, 0, 0);
      final db = await AppDatabase.openInMemory(now: () => fakeNow);
      addTearDown(db.close);

      final trackDao = TrackDao(db, now: () => fakeNow);
      final sessionDao = ListeningSessionDao(db);
      final tracker = AnalyticsTracker(
        sessionDao: sessionDao,
        trackDao: trackDao,
        deviceId: db.deviceId,
        now: () => fakeNow,
        minSessionThresholdMs: 2000,
      );

      // 1. Sub-threshold accidental tap (1,500 ms < 2,000 ms) -> NOT persisted!
      await tracker.onTrackStart(
        const Track(
          videoId: 't_tap',
          title: 'Tap',
          duration: Duration(minutes: 3),
        ),
        origin: QueueOrigin.home,
      );
      fakeNow = fakeNow.add(const Duration(milliseconds: 1500));

      // 2. Explicit skip after 12,000 ms (< 30s) -> persisted as PlayEventOutcome.skipped!
      await tracker.onTrackStart(
        const Track(
          videoId: 't_skip',
          title: 'Skip',
          duration: Duration(minutes: 4),
        ),
        origin: QueueOrigin.radio,
        explicitPreviousSkip: true,
      );
      fakeNow = fakeNow.add(const Duration(seconds: 12));

      // 3. Partial track interrupted on shutdown (45s / 240s < 80%) -> interrupted!
      await tracker.onTrackStart(
        const Track(
          videoId: 't_int',
          title: 'Interrupted',
          duration: Duration(minutes: 4),
        ),
        origin: QueueOrigin.search,
        explicitPreviousSkip: true,
      );
      fakeNow = fakeNow.add(const Duration(seconds: 45));
      await tracker.flush(isShutdown: true);

      final sessions = await sessionDao.findRecentSessions();
      expect(sessions, hasLength(2));
      expect(sessions.any((s) => s.videoId == 't_tap'), isFalse);

      final skipped = sessions.firstWhere((s) => s.videoId == 't_skip');
      expect(skipped.activeMs, 12000);
      expect(skipped.outcome, PlayEventOutcome.skipped);

      final interrupted = sessions.firstWhere((s) => s.videoId == 't_int');
      expect(interrupted.activeMs, 45000);
      expect(interrupted.outcome, PlayEventOutcome.interrupted);
    });
  });
}
