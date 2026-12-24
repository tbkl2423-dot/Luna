/// SQLite cache DAO for `palette_cache` (`SCHEMA.sql` §1).
///
/// Ownership: `lib/core/storage/`. Pure Dart; never imports Flutter UI libraries.
library;

import 'package:sqflite_common_ffi/sqflite_ffi.dart';
import 'package:ytmusic_client/core/palette/palette_models.dart';
import 'package:ytmusic_client/core/storage/app_database.dart';

final class PaletteCacheDao {
  PaletteCacheDao(this._db, {DateTime Function()? now})
    : _now = now ?? DateTime.now;

  final AppDatabase _db;
  final DateTime Function() _now;

  Future<TrackPalette?> findByKey(String cacheKey) async {
    final trimmed = cacheKey.trim();
    if (trimmed.isEmpty) {
      return null;
    }
    final rows = await _db.db.query(
      'palette_cache',
      where: 'cache_key = ?',
      whereArgs: [trimmed],
      limit: 1,
    );
    if (rows.isEmpty) {
      return null;
    }
    final row = rows.first;
    return TrackPalette(
      dominantArgb: (row['dominant_argb'] as num).toInt(),
      vibrantArgb: (row['vibrant_argb'] as num).toInt(),
      mutedArgb: (row['muted_argb'] as num).toInt(),
      darkSurfaceArgb: (row['dark_surface_argb'] as num).toInt(),
      lightAccentArgb: (row['light_accent_argb'] as num).toInt(),
      onDarkSurfaceArgb: (row['on_dark_surface_argb'] as num).toInt(),
      onDarkContrastRatio: (row['contrast_ratio'] as num).toDouble(),
      sourceUrl: row['thumbnail_url'] as String?,
      fromCache: true,
      isFallback: false,
      extractedAtMs: (row['extracted_at_ms'] as num?)?.toInt(),
    );
  }

  Future<void> upsert(String cacheKey, TrackPalette palette) async {
    final trimmed = cacheKey.trim();
    if (trimmed.isEmpty || palette.isFallback) {
      return;
    }
    final nowMs =
        palette.extractedAtMs ?? _now().toUtc().millisecondsSinceEpoch;
    await _db.db.insert('palette_cache', {
      'cache_key': trimmed,
      'thumbnail_url': palette.sourceUrl,
      'dominant_argb': palette.dominantArgb,
      'vibrant_argb': palette.vibrantArgb,
      'muted_argb': palette.mutedArgb,
      'dark_surface_argb': palette.darkSurfaceArgb,
      'light_accent_argb': palette.lightAccentArgb,
      'on_dark_surface_argb': palette.onDarkSurfaceArgb,
      'contrast_ratio': palette.onDarkContrastRatio,
      'extracted_at_ms': nowMs,
    }, conflictAlgorithm: ConflictAlgorithm.replace);
  }

  Future<void> deleteByKey(String cacheKey) async {
    await _db.db.delete(
      'palette_cache',
      where: 'cache_key = ?',
      whereArgs: [cacheKey.trim()],
    );
  }
}
