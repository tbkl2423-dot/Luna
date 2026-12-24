/// Pure immutable domain models for listening analytics (`CONTRACTS.md` §4, `SCHEMA.sql`).
///
/// Ownership: `lib/core/analytics/`. Pure Dart; never imports Flutter UI libraries.
library;

import 'package:ytmusic_client/core/innertube/models/models.dart';

enum AnalyticsTimeframe {
  last7Days('7 Days'),
  last30Days('30 Days'),
  allTime('All Time'),
  custom('Custom');

  const AnalyticsTimeframe(this.label);

  final String label;
}

enum AnalyticsSource {
  home,
  radio,
  link,
  search,
  resume,
  download,
  unknown;

  static AnalyticsSource fromQueueOrigin(QueueOrigin origin) {
    return switch (origin) {
      QueueOrigin.home => AnalyticsSource.home,
      QueueOrigin.radio => AnalyticsSource.radio,
      QueueOrigin.link => AnalyticsSource.link,
      QueueOrigin.search => AnalyticsSource.search,
      QueueOrigin.resume => AnalyticsSource.resume,
      QueueOrigin.download => AnalyticsSource.download,
      QueueOrigin.unknown => AnalyticsSource.unknown,
    };
  }

  static AnalyticsSource fromDbValue(String? raw) {
    return switch (raw?.trim().toLowerCase()) {
      'home' => AnalyticsSource.home,
      'radio' => AnalyticsSource.radio,
      'link' => AnalyticsSource.link,
      'search' => AnalyticsSource.search,
      'resume' => AnalyticsSource.resume,
      'download' => AnalyticsSource.download,
      _ => AnalyticsSource.unknown,
    };
  }
}

enum PlayEventOutcome {
  open,
  completed,
  skipped,
  error,
  replaced,
  interrupted;

  static PlayEventOutcome fromDbValue(String? raw) {
    return switch (raw?.trim().toLowerCase()) {
      'open' => PlayEventOutcome.open,
      'completed' => PlayEventOutcome.completed,
      'skipped' => PlayEventOutcome.skipped,
      'error' => PlayEventOutcome.error,
      'replaced' => PlayEventOutcome.replaced,
      'interrupted' => PlayEventOutcome.interrupted,
      _ => PlayEventOutcome.interrupted,
    };
  }
}

enum SegmentEndReason {
  pause('pause'),
  seek('seek'),
  trackEnd('track_end'),
  trackSwitch('track_switch'),
  appBackgroundStop('app_background_stop'),
  error('error'),
  shutdown('shutdown');

  const SegmentEndReason(this.dbValue);

  final String dbValue;
}

final class ListeningSessionRecord {
  const ListeningSessionRecord({
    this.accountId,
    this.provider,
    required this.id,
    required this.videoId,
    required this.title,
    this.artistLabel,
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
  });

  final String? accountId;
  final String? provider;
  final String id;
  final String videoId;
  final String title;
  final String? artistLabel;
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

  int get listenedMs => activeMs;
  bool get completed => outcome == PlayEventOutcome.completed;
  bool get skipped => outcome == PlayEventOutcome.skipped;

  @override
  bool operator ==(Object other) =>
      other is ListeningSessionRecord &&
      other.id == id &&
      other.videoId == videoId &&
      other.title == title &&
      other.artistLabel == artistLabel &&
      other.startedAtMs == startedAtMs &&
      other.endedAtMs == endedAtMs &&
      other.activeMs == activeMs &&
      other.trackDurationMs == trackDurationMs &&
      other.source == source &&
      other.offline == offline &&
      other.outcome == outcome &&
      other.deviceId == deviceId &&
      other.appVersion == appVersion &&
      other.createdAtMs == createdAtMs &&
      other.updatedAtMs == updatedAtMs;

  @override
  int get hashCode => Object.hash(
    id,
    videoId,
    title,
    artistLabel,
    startedAtMs,
    endedAtMs,
    activeMs,
    trackDurationMs,
    source,
    offline,
    outcome,
    deviceId,
    appVersion,
    createdAtMs,
    updatedAtMs,
  );
}

final class PlaySegmentRecord {
  const PlaySegmentRecord({
    required this.id,
    required this.eventId,
    required this.wallStartMs,
    required this.wallEndMs,
    required this.positionStartMs,
    required this.positionEndMs,
    required this.activeMs,
    required this.endReason,
  });

  final String id;
  final String eventId;
  final int wallStartMs;
  final int wallEndMs;
  final int positionStartMs;
  final int positionEndMs;
  final int activeMs;
  final SegmentEndReason endReason;

  @override
  bool operator ==(Object other) =>
      other is PlaySegmentRecord &&
      other.id == id &&
      other.eventId == eventId &&
      other.wallStartMs == wallStartMs &&
      other.wallEndMs == wallEndMs &&
      other.positionStartMs == positionStartMs &&
      other.positionEndMs == positionEndMs &&
      other.activeMs == activeMs &&
      other.endReason == endReason;

  @override
  int get hashCode => Object.hash(
    id,
    eventId,
    wallStartMs,
    wallEndMs,
    positionStartMs,
    positionEndMs,
    activeMs,
    endReason,
  );
}

final class TopTrack {
  const TopTrack({
    required this.videoId,
    required this.title,
    required this.artistLabel,
    required this.activeListening,
    required this.plays,
  });

  final String videoId;
  final String title;
  final String artistLabel;
  final Duration activeListening;
  final int plays;

  int get totalListenedMs => activeListening.inMilliseconds;

  @override
  bool operator ==(Object other) =>
      other is TopTrack &&
      other.videoId == videoId &&
      other.title == title &&
      other.artistLabel == artistLabel &&
      other.activeListening == activeListening &&
      other.plays == plays;

  @override
  int get hashCode =>
      Object.hash(videoId, title, artistLabel, activeListening, plays);
}

final class TopArtist {
  const TopArtist({
    required this.artistName,
    required this.activeListening,
    required this.plays,
    required this.uniqueTracks,
  });

  final String artistName;
  final Duration activeListening;
  final int plays;
  final int uniqueTracks;

  int get totalListenedMs => activeListening.inMilliseconds;

  @override
  bool operator ==(Object other) =>
      other is TopArtist &&
      other.artistName == artistName &&
      other.activeListening == activeListening &&
      other.plays == plays &&
      other.uniqueTracks == uniqueTracks;

  @override
  int get hashCode =>
      Object.hash(artistName, activeListening, plays, uniqueTracks);
}

final class SourceBreakdown {
  const SourceBreakdown({
    required this.source,
    required this.activeListening,
    required this.plays,
  });

  final AnalyticsSource source;
  final Duration activeListening;
  final int plays;

  @override
  bool operator ==(Object other) =>
      other is SourceBreakdown &&
      other.source == source &&
      other.activeListening == activeListening &&
      other.plays == plays;

  @override
  int get hashCode => Object.hash(source, activeListening, plays);
}

final class DailyListeningBucket {
  const DailyListeningBucket({
    required this.dayKey,
    required this.dayStartUtc,
    required this.activeListening,
    required this.sessions,
  });

  final String dayKey;
  final DateTime dayStartUtc;
  final Duration activeListening;
  final int sessions;

  int get totalListenedMs => activeListening.inMilliseconds;

  @override
  bool operator ==(Object other) =>
      other is DailyListeningBucket &&
      other.dayKey == dayKey &&
      other.dayStartUtc == dayStartUtc &&
      other.activeListening == activeListening &&
      other.sessions == sessions;

  @override
  int get hashCode =>
      Object.hash(dayKey, dayStartUtc, activeListening, sessions);
}

final class PeriodMonth {
  const PeriodMonth({required this.year, required this.month})
    : assert(month >= 1 && month <= 12);

  final int year;
  final int month;

  @override
  bool operator ==(Object other) =>
      other is PeriodMonth && other.year == year && other.month == month;

  @override
  int get hashCode => Object.hash(year, month);
}

final class PeriodBucket {
  const PeriodBucket({
    required this.key,
    required this.from,
    required this.to,
    required this.activeListening,
    required this.plays,
    required this.skips,
  });

  final String key;
  final DateTime from;
  final DateTime to;
  final Duration activeListening;
  final int plays;
  final int skips;
}

final class AnalyticsSummary {
  const AnalyticsSummary({
    required this.from,
    required this.to,
    this.timeframe = AnalyticsTimeframe.allTime,
    required this.activeListening,
    required this.plays,
    this.completedCount = 0,
    required this.skips,
    this.completionRate = 0.0,
    this.uniqueTracksCount = 0,
    this.uniqueArtistsCount = 0,
    this.currentStreakDays = 0,
    this.offlinePlays = 0,
    this.playsBySource = const {},
    this.topTracks = const [],
    this.topArtists = const [],
    this.sources = const [],
    this.dailyBuckets = const [],
    this.hourlyBuckets = const [],
    this.accountDurations = const {},
    this.recentSessions = const [],
  });

  static AnalyticsSummary empty({
    AnalyticsTimeframe timeframe = AnalyticsTimeframe.allTime,
    DateTime? from,
    DateTime? to,
  }) {
    final epoch = DateTime.fromMillisecondsSinceEpoch(0, isUtc: true);
    return AnalyticsSummary(
      from: from ?? epoch,
      to: to ?? epoch,
      timeframe: timeframe,
      activeListening: Duration.zero,
      plays: 0,
      completedCount: 0,
      skips: 0,
      completionRate: 0.0,
      uniqueTracksCount: 0,
      uniqueArtistsCount: 0,
      currentStreakDays: 0,
      offlinePlays: 0,
    );
  }

  final DateTime from;
  final DateTime to;
  final AnalyticsTimeframe timeframe;
  final Duration activeListening;
  final int plays;
  final int completedCount;
  final int skips;
  final double completionRate;
  final int uniqueTracksCount;
  final int uniqueArtistsCount;
  final int currentStreakDays;
  final int offlinePlays;
  final Map<AnalyticsSource, int> playsBySource;
  final List<TopTrack> topTracks;
  final List<TopArtist> topArtists;
  final List<SourceBreakdown> sources;
  final List<DailyListeningBucket> dailyBuckets;
  final List<DailyListeningBucket> hourlyBuckets;
  final Map<(String, String), Duration> accountDurations;
  final List<ListeningSessionRecord> recentSessions;

  int get totalListenedMs => activeListening.inMilliseconds;
  int get sessionCount => plays;
  int get skippedCount => skips;
}

/// UI-ready per-account listening time summary (rendered only when 2+ accounts exist).
final class AccountListeningBreakdown {
  const AccountListeningBreakdown({
    required this.accountId,
    required this.displayName,
    required this.listenedDuration,
    required this.shareRatio,
    required this.isActive,
    this.handleOrEmail,
    this.avatarUrl,
  });

  final String accountId;
  final String displayName;
  final String? handleOrEmail;
  final String? avatarUrl;
  final Duration listenedDuration;
  final double shareRatio;
  final bool isActive;

  int get listenedSeconds =>
      listenedDuration.inSeconds < 0 ? 0 : listenedDuration.inSeconds;

  @override
  bool operator ==(Object other) =>
      other is AccountListeningBreakdown &&
      other.accountId == accountId &&
      other.displayName == displayName &&
      other.handleOrEmail == handleOrEmail &&
      other.avatarUrl == avatarUrl &&
      other.listenedDuration == listenedDuration &&
      other.shareRatio == shareRatio &&
      other.isActive == isActive;

  @override
  int get hashCode => Object.hash(
    accountId,
    displayName,
    handleOrEmail,
    avatarUrl,
    listenedDuration,
    shareRatio,
    isActive,
  );
}
