/// SQLite cache DAO for `lyrics_cache` (`SCHEMA.sql` §1).
///
/// Ownership: `lib/core/storage/`. Pure Dart; never imports Flutter UI libraries.
library;

import 'package:sqflite_common_ffi/sqflite_ffi.dart';
import 'package:ytmusic_client/core/lyrics/lrc_parser.dart';
import 'package:ytmusic_client/core/lyrics/lyrics_models.dart';
import 'package:ytmusic_client/core/storage/app_database.dart';

final class LyricsCacheDao {
  LyricsCacheDao(this._db, {DateTime Function()? now})
    : _now = now ?? DateTime.now;

  final AppDatabase _db;
  final DateTime Function() _now;

  Future<LyricsDocument?> findByVideoId(String videoId) async {
    final rows = await _db.db.query(
      'lyrics_cache',
      where: 'video_id = ?',
      whereArgs: [videoId],
      limit: 1,
    );
    if (rows.isEmpty) {
      return null;
    }

    final row = rows.first;
    final provider = LyricsSource.fromDbValue(row['provider'] as String?);
    final synced = ((row['synced'] as num?)?.toInt() ?? 0) != 0;
    final instrumental = ((row['instrumental'] as num?)?.toInt() ?? 0) != 0;
    final rawLrc = row['lrc'] as String?;
    final plain = row['plain'] as String?;
    final fetchedAtMs = (row['fetched_at_ms'] as num?)?.toInt();

    final parsedLines = (synced && rawLrc != null && rawLrc.trim().isNotEmpty)
        ? LrcParser.parse(rawLrc).lines
        : const <LyricLine>[];

    return LyricsDocument(
      videoId: videoId,
      source: LyricsSource.cache,
      originProvider: provider,
      synced: synced && parsedLines.isNotEmpty,
      instrumental: instrumental,
      lines: parsedLines,
      rawLrc: rawLrc,
      plainLyrics: plain,
      fetchedAtMs: fetchedAtMs,
    );
  }

  Future<void> upsert(LyricsDocument document) async {
    if (!document.hasLyrics) {
      return;
    }
    final nowMs = document.fetchedAtMs ?? _now().toUtc().millisecondsSinceEpoch;
    final providerName = switch (document.originProvider ?? document.source) {
      LyricsSource.innertube => 'innertube',
      LyricsSource.lrclib => 'lrclib',
      LyricsSource.cache => 'lrclib',
      LyricsSource.none => 'none',
    };

    await _db.db.insert('lyrics_cache', {
      'video_id': document.videoId,
      'provider': providerName,
      'synced': document.synced ? 1 : 0,
      'instrumental': document.instrumental ? 1 : 0,
      'lrc': document.rawLrc,
      'plain': document.plainLyrics,
      'fetched_at_ms': nowMs,
    }, conflictAlgorithm: ConflictAlgorithm.replace);
  }

  Future<void> deleteByVideoId(String videoId) async {
    await _db.db.delete(
      'lyrics_cache',
      where: 'video_id = ?',
      whereArgs: [videoId],
    );
  }
}
