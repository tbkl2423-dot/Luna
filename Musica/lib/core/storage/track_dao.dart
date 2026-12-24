/// Data Access Object for the local `tracks` metadata cache (`SCHEMA.sql`).
///
/// Ownership: `lib/core/storage/`. Never imports Flutter UI libraries.
library;

import 'dart:convert';

import 'package:ytmusic_client/core/innertube/models/models.dart';
import 'package:ytmusic_client/core/storage/app_database.dart';

final class CachedTrackEntry {
  const CachedTrackEntry({
    required this.track,
    this.loudnessDb,
    this.loudnessPerFormat = false,
    required this.firstSeenMs,
    required this.updatedAtMs,
  });

  final Track track;
  final double? loudnessDb;
  final bool loudnessPerFormat;
  final int firstSeenMs;
  final int updatedAtMs;
}

final class TrackDao {
  TrackDao(this._db, {DateTime Function()? now}) : _now = now ?? DateTime.now;

  final AppDatabase _db;
  final DateTime Function() _now;

  Future<void> upsertTrack(
    Track track, {
    double? loudnessDb,
    bool loudnessPerFormat = false,
    DateTime? now,
  }) async {
    final nowMs = (now ?? _now()).toUtc().millisecondsSinceEpoch;
    final artistsJson = jsonEncode([
      for (final artist in track.artists)
        {'id': artist.id, 'name': artist.name},
    ]);
    final albumJson = track.album == null
        ? null
        : jsonEncode({
            'id': track.album!.id,
            'name': track.album!.name,
            'year': track.album!.year,
          });
    final thumbnailsJson = jsonEncode([
      for (final thumb in track.thumbnails)
        if (!thumb.url.startsWith('file:'))
          {'url': thumb.url, 'w': thumb.width, 'h': thumb.height},
    ]);

    await _db.db.rawInsert(
      '''
      INSERT INTO tracks (
        video_id, title, artists_json, album_json, duration_ms,
        thumbnails_json, explicit, video_type, loudness_db, loudness_per_format,
        first_seen_ms, updated_at_ms, deleted, device_id
      ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?)
      ON CONFLICT(video_id) DO UPDATE SET
        title = excluded.title,
        artists_json = excluded.artists_json,
        album_json = COALESCE(excluded.album_json, tracks.album_json),
        duration_ms = CASE
          WHEN excluded.duration_ms > 0 THEN excluded.duration_ms
          ELSE tracks.duration_ms
        END,
        thumbnails_json = CASE
          WHEN excluded.thumbnails_json != '[]' THEN excluded.thumbnails_json
          ELSE tracks.thumbnails_json
        END,
        explicit = excluded.explicit,
        video_type = COALESCE(excluded.video_type, tracks.video_type),
        loudness_db = COALESCE(excluded.loudness_db, tracks.loudness_db),
        loudness_per_format = CASE
          WHEN excluded.loudness_per_format != 0 THEN excluded.loudness_per_format
          ELSE tracks.loudness_per_format
        END,
        updated_at_ms = excluded.updated_at_ms,
        deleted = 0,
        device_id = excluded.device_id
      ''',
      [
        track.videoId,
        track.title,
        artistsJson,
        albumJson,
        track.duration.inMilliseconds,
        thumbnailsJson,
        track.explicit ? 1 : 0,
        track.videoType,
        loudnessDb,
        loudnessPerFormat ? 1 : 0,
        nowMs,
        nowMs,
        _db.deviceId,
      ],
    );
  }

  Future<CachedTrackEntry?> findByVideoId(String videoId) async {
    final rows = await _db.db.query(
      'tracks',
      where: 'video_id = ? AND deleted = 0',
      whereArgs: [videoId],
      limit: 1,
    );
    if (rows.isEmpty) {
      return null;
    }
    return _rowToEntry(rows.first);
  }

  Future<Map<String, CachedTrackEntry>> findByVideoIds(
    Iterable<String> videoIds,
  ) async {
    final unique = videoIds.toSet().toList(growable: false);
    if (unique.isEmpty) {
      return const {};
    }
    final placeholders = List.filled(unique.length, '?').join(',');
    final rows = await _db.db.query(
      'tracks',
      where: 'video_id IN ($placeholders) AND deleted = 0',
      whereArgs: unique,
    );
    return {
      for (final row in rows)
        if (row['video_id'] is String)
          row['video_id'] as String: _rowToEntry(row),
    };
  }

  Future<int> countTracks() async {
    final rows = await _db.db.rawQuery(
      "SELECT COUNT(*) AS cnt FROM tracks WHERE deleted = 0 AND instr(video_id, ':') = 0",
    );
    if (rows.isEmpty) return 0;
    return (rows.first['cnt'] as num?)?.toInt() ?? 0;
  }

  static CachedTrackEntry _rowToEntry(Map<String, Object?> row) {
    final artists = <ArtistRef>[];
    final rawArtists = row['artists_json'];
    if (rawArtists is String && rawArtists.isNotEmpty) {
      try {
        final decoded = jsonDecode(rawArtists);
        if (decoded is List) {
          for (final item in decoded) {
            if (item is Map) {
              final name = item['name'];
              if (name is String && name.isNotEmpty) {
                artists.add(
                  ArtistRef(
                    id: item['id'] is String ? item['id'] as String : null,
                    name: name,
                  ),
                );
              }
            }
          }
        }
      } catch (_) {}
    }

    AlbumRef? album;
    final rawAlbum = row['album_json'];
    if (rawAlbum is String && rawAlbum.isNotEmpty) {
      try {
        final decoded = jsonDecode(rawAlbum);
        if (decoded is Map && decoded['name'] is String) {
          album = AlbumRef(
            id: decoded['id'] is String ? decoded['id'] as String : null,
            name: decoded['name'] as String,
            year: decoded['year'] is int
                ? decoded['year'] as int
                : (decoded['year'] as num?)?.toInt(),
          );
        }
      } catch (_) {}
    }

    final thumbnails = <Thumbnail>[];
    final rawThumbs = row['thumbnails_json'];
    if (rawThumbs is String && rawThumbs.isNotEmpty) {
      try {
        final decoded = jsonDecode(rawThumbs);
        if (decoded is List) {
          for (final item in decoded) {
            if (item is Map && item['url'] is String) {
              thumbnails.add(
                Thumbnail(
                  url: item['url'] as String,
                  width: (item['w'] as num?)?.toInt() ?? 0,
                  height: (item['h'] as num?)?.toInt() ?? 0,
                ),
              );
            }
          }
        }
      } catch (_) {}
    }

    final durationMs = (row['duration_ms'] as num?)?.toInt() ?? 0;
    final track = Track(
      videoId: row['video_id'] as String,
      title: row['title'] as String,
      artists: List.unmodifiable(artists),
      album: album,
      duration: Duration(milliseconds: durationMs < 0 ? 0 : durationMs),
      thumbnails: List.unmodifiable(thumbnails),
      explicit: ((row['explicit'] as num?)?.toInt() ?? 0) != 0,
      videoType: row['video_type'] as String?,
    );

    return CachedTrackEntry(
      track: track,
      loudnessDb: (row['loudness_db'] as num?)?.toDouble(),
      loudnessPerFormat:
          ((row['loudness_per_format'] as num?)?.toInt() ?? 0) != 0,
      firstSeenMs: (row['first_seen_ms'] as num?)?.toInt() ?? 0,
      updatedAtMs: (row['updated_at_ms'] as num?)?.toInt() ?? 0,
    );
  }
}
