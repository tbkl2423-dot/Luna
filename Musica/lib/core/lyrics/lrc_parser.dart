/// Pure LRC timestamp parser and binary-search active-line resolver.
///
/// Ownership: `lib/core/lyrics/`. Pure Dart; zero I/O or Flutter imports.
library;

import 'dart:math' as math;

import 'package:ytmusic_client/core/lyrics/lyrics_models.dart';

final class ParsedLrc {
  ParsedLrc({
    required List<LyricLine> lines,
    required Map<String, String> metadata,
    required this.offsetMs,
  }) : lines = List<LyricLine>.unmodifiable(lines),
       metadata = Map<String, String>.unmodifiable(metadata);

  final List<LyricLine> lines;
  final Map<String, String> metadata;
  final int offsetMs;
}

final class _IndexedLine {
  const _IndexedLine({
    required this.timestampMs,
    required this.order,
    required this.text,
  });

  final int timestampMs;
  final int order;
  final String text;
}

final class LrcParser {
  LrcParser._();

  static final RegExp _timestampRegex = RegExp(
    r'\[(\d{1,3}):(\d{2})(?:[.:](\d{1,3}))?\]',
  );
  static final RegExp _metadataRegex = RegExp(r'^\[([a-zA-Z]+):(.*)\]$');

  /// Parses standard and extended LRC text (`[mm:ss.xx]`, `[mm:ss.xxx]`,
  /// multi-timestamp lines, and `[ar:]`/`[ti:]`/`[al:]`/`[offset:]` tags).
  static ParsedLrc parse(String rawLrc) {
    final normalized = rawLrc.replaceAll('\r\n', '\n').replaceAll('\r', '\n');
    final metadata = <String, String>{};
    var offsetMs = 0;

    final rawEntries = <({int rawMs, int order, String text})>[];
    var orderCounter = 0;

    for (final rawLine in normalized.split('\n')) {
      final line = rawLine.trim();
      if (line.isEmpty) {
        continue;
      }

      final tsMatches = _timestampRegex.allMatches(line).toList();
      if (tsMatches.isEmpty) {
        final metaMatch = _metadataRegex.firstMatch(line);
        if (metaMatch != null) {
          final key = metaMatch.group(1)!.trim().toLowerCase();
          final value = metaMatch.group(2)!.trim();
          if (key == 'offset') {
            final parsedOffset = int.tryParse(value);
            if (parsedOffset != null) {
              offsetMs = parsedOffset;
              metadata[key] = value;
            }
          } else {
            metadata[key] = value;
          }
        }
        continue;
      }

      final text = line.replaceAll(_timestampRegex, '').trim();
      for (final match in tsMatches) {
        final minutes = int.tryParse(match.group(1)!) ?? 0;
        final seconds = int.tryParse(match.group(2)!) ?? 0;
        final fracGroup = match.group(3);
        var millis = 0;
        if (fracGroup != null && fracGroup.isNotEmpty) {
          final padded = fracGroup.padRight(3, '0').substring(0, 3);
          millis = int.tryParse(padded) ?? 0;
        }
        final rawMs = ((minutes * 60) + seconds) * 1000 + millis;
        rawEntries.add((rawMs: rawMs, order: orderCounter++, text: text));
      }
    }

    // Standard LRC [offset:] shifts timestamps by -offsetMs (positive = earlier display).
    final adjusted =
        rawEntries
            .map(
              (e) => _IndexedLine(
                timestampMs: math.max(0, e.rawMs - offsetMs),
                order: e.order,
                text: e.text,
              ),
            )
            .toList()
          ..sort((a, b) {
            final cmp = a.timestampMs.compareTo(b.timestampMs);
            return cmp != 0 ? cmp : a.order.compareTo(b.order);
          });

    final lines = adjusted
        .map((e) => LyricLine(timestampMs: e.timestampMs, text: e.text))
        .toList(growable: false);

    return ParsedLrc(lines: lines, metadata: metadata, offsetMs: offsetMs);
  }

  /// Default visual anticipation lead (+120ms) so synced lyric line highlights
  /// transition right on vocal onset instead of lagging behind.
  static const int defaultVisualLeadMs = 120;

  /// Binary searches [lines] (assumed sorted by `timestampMs`) for the active line
  /// at [positionMs] + [leadMs]. Returns `-1` when [lines] is empty or the effective
  /// position is before the first line.
  static int activeLineIndexAt(
    List<LyricLine> lines,
    int positionMs, {
    int leadMs = 0,
  }) {
    final effectiveMs = positionMs + leadMs;
    if (lines.isEmpty || effectiveMs < lines.first.timestampMs) {
      return -1;
    }

    var low = 0;
    var high = lines.length - 1;
    var best = -1;

    while (low <= high) {
      final mid = low + ((high - low) >> 1);
      if (lines[mid].timestampMs <= effectiveMs) {
        best = mid;
        low = mid + 1;
      } else {
        high = mid - 1;
      }
    }

    return best;
  }
}
