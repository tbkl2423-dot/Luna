/// SQLite analytics summary queries over `play_events` (`SCHEMA.sql` §3, `CONTRACTS.md` §4).
///
/// Ownership: `lib/core/storage/`. Aggregates run directly against `play_events`
/// (`title_snapshot` / `artist_snapshot`), never `INNER JOIN tracks`, so cross-device
/// synced events without a local `tracks` cache entry are always preserved.
library;

import 'package:ytmusic_client/core/analytics/analytics_models.dart';
import 'package:ytmusic_client/core/storage/app_database.dart';
import 'package:ytmusic_client/core/storage/listening_session_dao.dart';

final class AnalyticsDao {
  AnalyticsDao(
    this._db, {
    DateTime Function()? now,
    this.accountId,
    this.visibleAccountIds,
  }) : _now = now ?? DateTime.now;

  final AppDatabase _db;
  final String? accountId;
  final Set<String>? visibleAccountIds;

  AnalyticsDao forAccount(String id) =>
      AnalyticsDao(_db, now: _now, accountId: id);

  AnalyticsDao forVisibleAccounts(Iterable<String> ids) => AnalyticsDao(
    _db,
    now: _now,
    visibleAccountIds: Set<String>.unmodifiable(
      ids.where((id) => id.trim().isNotEmpty),
    ),
  );
  final DateTime Function() _now;

  static (DateTime from, DateTime to, int? fromMs, int? toMs) resolveRange({
    required AnalyticsTimeframe timeframe,
    required DateTime nowUtc,
    int? customFromMs,
    int? customToMs,
  }) {
    switch (timeframe) {
      case AnalyticsTimeframe.last7Days:
        final todayEndUtc = DateTime.utc(
          nowUtc.year,
          nowUtc.month,
          nowUtc.day,
        ).add(const Duration(days: 1));
        final startUtc = todayEndUtc.subtract(const Duration(days: 7));
        return (
          startUtc,
          todayEndUtc,
          startUtc.millisecondsSinceEpoch,
          todayEndUtc.millisecondsSinceEpoch,
        );
      case AnalyticsTimeframe.last30Days:
        final todayEndUtc = DateTime.utc(
          nowUtc.year,
          nowUtc.month,
          nowUtc.day,
        ).add(const Duration(days: 1));
        final startUtc = todayEndUtc.subtract(const Duration(days: 30));
        return (
          startUtc,
          todayEndUtc,
          startUtc.millisecondsSinceEpoch,
          todayEndUtc.millisecondsSinceEpoch,
        );
      case AnalyticsTimeframe.allTime:
        return (
          DateTime.fromMillisecondsSinceEpoch(0, isUtc: true),
          nowUtc,
          null,
          null,
        );
      case AnalyticsTimeframe.custom:
        final from = DateTime.fromMillisecondsSinceEpoch(
          customFromMs ?? 0,
          isUtc: true,
        );
        final to = customToMs != null
            ? DateTime.fromMillisecondsSinceEpoch(customToMs, isUtc: true)
            : nowUtc;
        return (from, to, customFromMs, customToMs);
    }
  }

  Future<AnalyticsSummary> loadSummary({
    int? fromMs,
    int? toMs,
    AnalyticsTimeframe timeframe = AnalyticsTimeframe.allTime,
    int topLimit = 20,
    int dailyDays = 14,
    int recentLimit = 30,
    DateTime? now,
  }) async {
    final nowUtc = (now ?? _now()).toUtc();
    final (rangeFrom, rangeTo, effFromMs, effToMs) = resolveRange(
      timeframe: timeframe,
      nowUtc: nowUtc,
      customFromMs: fromMs,
      customToMs: toMs,
    );

    final (whereClause, args) = _rangeWhere(fromMs: effFromMs, toMs: effToMs);
    final grouped = <(String, String), Duration>{};
    if (accountId == null) {
      final (joinedWhere, joinedArgs) = _rangeWhere(
        fromMs: effFromMs,
        toMs: effToMs,
        tableAlias: 'e',
      );
      final rows = await _db.db.rawQuery('''
      SELECT a.account_id, a.provider, COALESCE(SUM(e.active_ms), 0) AS elapsed
      FROM play_events e JOIN play_event_accounts a ON a.event_id = e.id
      $joinedWhere GROUP BY a.account_id, a.provider
      ''', joinedArgs);
      for (final row in rows) {
        grouped[(row['account_id'] as String, row['provider'] as String)] =
            Duration(milliseconds: (row['elapsed'] as num?)?.toInt() ?? 0);
      }
    }
    final aggRows = await _db.db.rawQuery('''
      SELECT
        COALESCE(SUM(active_ms), 0) AS total_active_ms,
        COUNT(*) AS session_count,
        COUNT(DISTINCT video_id) AS unique_tracks,
        COUNT(DISTINCT LOWER(COALESCE(NULLIF(TRIM(artist_snapshot), ''), 'Unknown artist'))) AS unique_artists,
        COALESCE(SUM(CASE WHEN outcome = 'completed' THEN 1 ELSE 0 END), 0) AS completed_count,
        COALESCE(SUM(CASE WHEN outcome = 'skipped' THEN 1 ELSE 0 END), 0) AS skipped_count,
        COALESCE(SUM(CASE WHEN outcome != 'open' THEN 1 ELSE 0 END), 0) AS finalized_count,
        COALESCE(SUM(CASE WHEN offline != 0 THEN 1 ELSE 0 END), 0) AS offline_count
      FROM play_events
      $whereClause
      ''', args);

    final agg = aggRows.first;
    final totalActiveMs = (agg['total_active_ms'] as num?)?.toInt() ?? 0;
    final sessionCount = (agg['session_count'] as num?)?.toInt() ?? 0;
    final uniqueTracks = (agg['unique_tracks'] as num?)?.toInt() ?? 0;
    final uniqueArtists = sessionCount == 0
        ? 0
        : ((agg['unique_artists'] as num?)?.toInt() ?? 0);
    final completedCount = (agg['completed_count'] as num?)?.toInt() ?? 0;
    final skippedCount = (agg['skipped_count'] as num?)?.toInt() ?? 0;
    final finalizedCount = (agg['finalized_count'] as num?)?.toInt() ?? 0;
    final offlineCount = (agg['offline_count'] as num?)?.toInt() ?? 0;
    final completionRate = finalizedCount > 0
        ? completedCount / finalizedCount
        : 0.0;

    final sources = await sourceBreakdown(fromMs: effFromMs, toMs: effToMs);
    final playsBySource = <AnalyticsSource, int>{
      for (final s in sources) s.source: s.plays,
    };
    final topTrackRows = await topTracks(
      limit: topLimit,
      fromMs: effFromMs,
      toMs: effToMs,
    );
    final topArtistRows = await topArtists(
      limit: topLimit,
      fromMs: effFromMs,
      toMs: effToMs,
    );
    final effectiveDailyDays = timeframe == AnalyticsTimeframe.last30Days
        ? 30
        : (timeframe == AnalyticsTimeframe.last7Days ? 7 : dailyDays);
    final dailyRows = await dailyListening(
      days: effectiveDailyDays,
      fromMs: effFromMs,
      toMs: effToMs,
      now: nowUtc,
    );
    final recent = await recentSessions(
      limit: recentLimit,
      fromMs: effFromMs,
      toMs: effToMs,
    );
    final streak = await computeCurrentStreakDays(now: nowUtc);

    return AnalyticsSummary(
      from: rangeFrom,
      to: rangeTo,
      timeframe: timeframe,
      activeListening: Duration(milliseconds: totalActiveMs),
      plays: sessionCount,
      completedCount: completedCount,
      skips: skippedCount,
      completionRate: completionRate,
      uniqueTracksCount: uniqueTracks,
      uniqueArtistsCount: uniqueArtists,
      currentStreakDays: streak,
      offlinePlays: offlineCount,
      playsBySource: Map.unmodifiable(playsBySource),
      topTracks: topTrackRows,
      topArtists: topArtistRows,
      sources: sources,
      dailyBuckets: dailyRows,
      hourlyBuckets: await hourlyListening(fromMs: effFromMs, toMs: effToMs),
      accountDurations: Map.unmodifiable(grouped),
      recentSessions: recent,
    );
  }

  Future<List<TopTrack>> topTracks({
    int limit = 20,
    int? fromMs,
    int? toMs,
  }) async {
    final (whereClause, args) = _rangeWhere(
      fromMs: fromMs,
      toMs: toMs,
      tableAlias: 'e',
    );
    final rows = await _db.db.rawQuery(
      '''
      SELECT
        e.video_id,
        COALESCE(
          (
            SELECT NULLIF(TRIM(p.title_snapshot), '')
            FROM play_events p
            WHERE p.video_id = e.video_id
              AND NULLIF(TRIM(p.title_snapshot), '') IS NOT NULL
            ORDER BY p.started_at_ms DESC, p.updated_at_ms DESC
            LIMIT 1
          ),
          e.video_id
        ) AS title,
        COALESCE(
          (
            SELECT NULLIF(TRIM(p.artist_snapshot), '')
            FROM play_events p
            WHERE p.video_id = e.video_id
              AND NULLIF(TRIM(p.artist_snapshot), '') IS NOT NULL
            ORDER BY p.started_at_ms DESC, p.updated_at_ms DESC
            LIMIT 1
          ),
          'Unknown artist'
        ) AS artist,
        COALESCE(SUM(e.active_ms), 0) AS total_ms,
        COUNT(*) AS plays
      FROM play_events e
      $whereClause
      GROUP BY e.video_id
      ORDER BY total_ms DESC, plays DESC, e.video_id ASC
      LIMIT ?
      ''',
      [...args, limit],
    );

    return rows
        .map((row) {
          final videoId = row['video_id'] as String;
          final rawTitle = (row['title'] as String?)?.trim() ?? '';
          final rawArtist = (row['artist'] as String?)?.trim() ?? '';
          return TopTrack(
            videoId: videoId,
            title: rawTitle.isNotEmpty ? rawTitle : videoId,
            artistLabel: rawArtist.isNotEmpty ? rawArtist : 'Unknown artist',
            activeListening: Duration(
              milliseconds: (row['total_ms'] as num?)?.toInt() ?? 0,
            ),
            plays: (row['plays'] as num?)?.toInt() ?? 0,
          );
        })
        .toList(growable: false);
  }

  Future<List<TopArtist>> topArtists({
    int limit = 20,
    int? fromMs,
    int? toMs,
  }) async {
    final (whereClause, args) = _rangeWhere(
      fromMs: fromMs,
      toMs: toMs,
      tableAlias: 'e',
    );
    final rows = await _db.db.rawQuery(
      '''
      SELECT
        COALESCE(
          (
            SELECT NULLIF(TRIM(p.artist_snapshot), '')
            FROM play_events p
            WHERE LOWER(COALESCE(NULLIF(TRIM(p.artist_snapshot), ''), 'Unknown artist')) =
                  LOWER(COALESCE(NULLIF(TRIM(e.artist_snapshot), ''), 'Unknown artist'))
              AND NULLIF(TRIM(p.artist_snapshot), '') IS NOT NULL
            ORDER BY p.started_at_ms DESC, p.updated_at_ms DESC
            LIMIT 1
          ),
          'Unknown artist'
        ) AS artist_name,
        LOWER(COALESCE(NULLIF(TRIM(e.artist_snapshot), ''), 'Unknown artist')) AS artist_key,
        COALESCE(SUM(e.active_ms), 0) AS total_ms,
        COUNT(*) AS plays,
        COUNT(DISTINCT e.video_id) AS unique_tracks
      FROM play_events e
      $whereClause
      GROUP BY artist_key
      ORDER BY total_ms DESC, plays DESC, artist_key ASC
      LIMIT ?
      ''',
      [...args, limit],
    );

    return rows
        .map((row) {
          final rawName = (row['artist_name'] as String?)?.trim() ?? '';
          return TopArtist(
            artistName: rawName.isNotEmpty ? rawName : 'Unknown artist',
            activeListening: Duration(
              milliseconds: (row['total_ms'] as num?)?.toInt() ?? 0,
            ),
            plays: (row['plays'] as num?)?.toInt() ?? 0,
            uniqueTracks: (row['unique_tracks'] as num?)?.toInt() ?? 0,
          );
        })
        .toList(growable: false);
  }

  Future<List<SourceBreakdown>> sourceBreakdown({
    int? fromMs,
    int? toMs,
  }) async {
    final (whereClause, args) = _rangeWhere(fromMs: fromMs, toMs: toMs);
    final rows = await _db.db.rawQuery('''
      SELECT
        source,
        COALESCE(SUM(active_ms), 0) AS total_ms,
        COUNT(*) AS plays
      FROM play_events
      $whereClause
      GROUP BY source
      ORDER BY total_ms DESC, plays DESC
      ''', args);

    return rows
        .map(
          (row) => SourceBreakdown(
            source: AnalyticsSource.fromDbValue(row['source'] as String?),
            activeListening: Duration(
              milliseconds: (row['total_ms'] as num?)?.toInt() ?? 0,
            ),
            plays: (row['plays'] as num?)?.toInt() ?? 0,
          ),
        )
        .toList(growable: false);
  }

  Future<List<DailyListeningBucket>> hourlyListening({
    int? fromMs,
    int? toMs,
  }) async {
    final (clause, args) = _rangeWhere(fromMs: fromMs, toMs: toMs);
    final rows = await _db.db.rawQuery('''
      SELECT CAST(strftime('%H',started_at_ms/1000,'unixepoch','localtime') AS INTEGER) AS hour,
             COALESCE(SUM(active_ms), 0) AS duration, COUNT(*) AS plays
      FROM play_events $clause GROUP BY hour
    ''', args);
    if (rows.isEmpty) return const [];
    final hours = {for (final row in rows) (row['hour'] as num?)?.toInt(): row};
    return List.generate(
      24,
      (hour) => DailyListeningBucket(
        dayKey: '${hour.toString().padLeft(2, '0')}:00',
        dayStartUtc: DateTime.utc(1970, 1, 1, hour),
        activeListening: Duration(
          milliseconds: (hours[hour]?['duration'] as num?)?.toInt() ?? 0,
        ),
        sessions: (hours[hour]?['plays'] as num?)?.toInt() ?? 0,
      ),
    );
  }

  Future<List<DailyListeningBucket>> dailyListening({
    int days = 14,
    int? fromMs,
    int? toMs,
    DateTime? now,
  }) async {
    var effectiveFromMs = fromMs;
    if (effectiveFromMs == null && days > 0) {
      final nowUtc = (now ?? _now()).toUtc();
      final dayEnd = DateTime.utc(
        nowUtc.year,
        nowUtc.month,
        nowUtc.day,
      ).add(const Duration(days: 1));
      effectiveFromMs = dayEnd
          .subtract(Duration(days: days))
          .millisecondsSinceEpoch;
    }

    final (whereClause, args) = _rangeWhere(
      fromMs: effectiveFromMs,
      toMs: toMs,
    );
    final rows = await _db.db.rawQuery(
      '''
      SELECT
        strftime('%Y-%m-%d', started_at_ms / 1000, 'unixepoch') AS day_key,
        COALESCE(SUM(active_ms), 0) AS total_ms,
        COUNT(*) AS sessions
      FROM play_events
      $whereClause
      GROUP BY day_key
      ORDER BY day_key DESC
      LIMIT ?
      ''',
      [...args, days > 0 ? days : 365],
    );

    return rows
        .map((row) {
          final dayKey = row['day_key'] as String;
          final parsedDay = DateTime.parse('${dayKey}T00:00:00Z');
          return DailyListeningBucket(
            dayKey: dayKey,
            dayStartUtc: parsedDay,
            activeListening: Duration(
              milliseconds: (row['total_ms'] as num?)?.toInt() ?? 0,
            ),
            sessions: (row['sessions'] as num?)?.toInt() ?? 0,
          );
        })
        .toList(growable: false);
  }

  Future<List<ListeningSessionRecord>> recentSessions({
    int limit = 30,
    int offset = 0,
    int? fromMs,
    int? toMs,
  }) {
    return ListeningSessionDao(_db).findRecentSessions(
      limit: limit,
      offset: offset,
      fromMs: fromMs,
      toMs: toMs,
      accountId: accountId,
      visibleAccountIds: visibleAccountIds,
    );
  }

  Future<int> countRecentSessions({int? fromMs, int? toMs}) {
    return ListeningSessionDao(_db).countSessions(
      fromMs: fromMs,
      toMs: toMs,
      accountId: accountId,
      visibleAccountIds: visibleAccountIds,
    );
  }

  Future<int> reassignAccountId({
    required String fromAccountId,
    required String toAccountId,
  }) {
    return ListeningSessionDao(
      _db,
    ).reassignAccountId(fromAccountId: fromAccountId, toAccountId: toAccountId);
  }

  Future<int> reassignOrphanedAccountsTo({
    required String targetAccountId,
    required Set<String> protectedAccountIds,
  }) {
    return ListeningSessionDao(_db).reassignOrphanedAccountsTo(
      targetAccountId: targetAccountId,
      protectedAccountIds: protectedAccountIds,
    );
  }

  Future<void> clearAllData() {
    return ListeningSessionDao(_db).deleteAllHistory();
  }

  Future<int> computeCurrentStreakDays({DateTime? now}) async {
    final (whereClause, args) = _rangeWhere();
    final rows = await _db.db.rawQuery('''
      SELECT strftime('%Y-%m-%d', started_at_ms / 1000, 'unixepoch') AS day_key,
             COALESCE(SUM(active_ms), 0) AS total_ms
      FROM play_events
      $whereClause
      GROUP BY day_key
      HAVING total_ms > 0
      ORDER BY day_key DESC
      ''', args);
    if (rows.isEmpty) {
      return 0;
    }

    final activeDays = <DateTime>{};
    for (final row in rows) {
      final key = row['day_key'];
      if (key is String && key.isNotEmpty) {
        activeDays.add(DateTime.parse('${key}T00:00:00Z'));
      }
    }

    final nowUtc = (now ?? _now()).toUtc();
    final today = DateTime.utc(nowUtc.year, nowUtc.month, nowUtc.day);
    var cursor = activeDays.contains(today)
        ? today
        : today.subtract(const Duration(days: 1));
    if (!activeDays.contains(cursor)) {
      return 0;
    }

    var streak = 0;
    while (activeDays.contains(cursor)) {
      streak++;
      cursor = cursor.subtract(const Duration(days: 1));
    }
    return streak;
  }

  (String whereClause, List<Object?> args) _rangeWhere({
    int? fromMs,
    int? toMs,
    String? tableAlias,
  }) {
    final prefix = tableAlias != null ? '$tableAlias.' : '';
    final filter = tableAlias != null
        ? "instr(${prefix}video_id, ':') = 0 AND ${prefix}id NOT IN "
              '(SELECT event_id FROM play_event_accounts '
              "WHERE event_id IS NOT NULL AND provider <> 'youtubeMusic')"
        : ListeningSessionDao.musicEventFilter;
    final parts = <String>[filter];
    final args = <Object?>[];
    if (accountId != null) {
      parts.add(
        '${prefix}id IN (SELECT event_id FROM play_event_accounts WHERE account_id = ? AND provider = ?)',
      );
      args.addAll([accountId, 'youtubeMusic']);
    } else if (visibleAccountIds != null && visibleAccountIds!.isNotEmpty) {
      final ids = visibleAccountIds!.toList(growable: false);
      final placeholders = List.filled(ids.length, '?').join(', ');
      parts.add(
        '(${prefix}id NOT IN (SELECT event_id FROM play_event_accounts WHERE event_id IS NOT NULL) '
        'OR ${prefix}id IN (SELECT event_id FROM play_event_accounts WHERE provider = ? AND account_id IN ($placeholders)))',
      );
      args.add('youtubeMusic');
      args.addAll(ids);
    }
    if (fromMs != null) {
      parts.add('${prefix}started_at_ms >= ?');
      args.add(fromMs);
    }
    if (toMs != null) {
      parts.add('${prefix}started_at_ms < ?');
      args.add(toMs);
    }
    return ('WHERE ${parts.join(' AND ')}', args);
  }
}
