import 'package:flutter_test/flutter_test.dart';
import 'package:ytmusic_client/core/lyrics/lrc_parser.dart';
import 'package:ytmusic_client/core/lyrics/lyrics_models.dart';

void main() {
  group('LrcParser', () {
    test('parses [mm:ss.xx], [mm:ss.xxx], metadata tags, multi-timestamps, and sorts ascending', () {
      const raw = '''
[ar:Metric]
[ti:Black Sheep]
[al:Scott Pilgrim]
[00:45.500]Late line millisecond precision
[00:12.30][01:02.30]Chorus hook line
[00:05.25]Opening verse line
[00:20]Exact second line
''';

      final parsed = LrcParser.parse(raw);
      expect(parsed.metadata['ar'], 'Metric');
      expect(parsed.metadata['ti'], 'Black Sheep');
      expect(parsed.metadata['al'], 'Scott Pilgrim');
      expect(parsed.offsetMs, 0);

      expect(parsed.lines, hasLength(5));
      expect(
        parsed.lines[0],
        const LyricLine(timestampMs: 5250, text: 'Opening verse line'),
      );
      expect(
        parsed.lines[1],
        const LyricLine(timestampMs: 12300, text: 'Chorus hook line'),
      );
      expect(
        parsed.lines[2],
        const LyricLine(timestampMs: 20000, text: 'Exact second line'),
      );
      expect(
        parsed.lines[3],
        const LyricLine(
          timestampMs: 45500,
          text: 'Late line millisecond precision',
        ),
      );
      expect(
        parsed.lines[4],
        const LyricLine(timestampMs: 62300, text: 'Chorus hook line'),
      );
    });

    test('applies positive and negative [offset:] tags and clamps at zero', () {
      const positiveOffset = '''
[offset:500]
[00:00.30]Early clamped
[00:05.00]Shifted earlier
''';
      final posParsed = LrcParser.parse(positiveOffset);
      expect(posParsed.offsetMs, 500);
      expect(posParsed.lines[0].timestampMs, 0);
      expect(posParsed.lines[1].timestampMs, 4500);

      const negativeOffset = '''
[offset:-250]
[00:02.00]Shifted later
''';
      final negParsed = LrcParser.parse(negativeOffset);
      expect(negParsed.lines.single.timestampMs, 2250);
    });

    test('activeLineIndexAt binary search handles all boundary conditions', () {
      const lines = [
        LyricLine(timestampMs: 5000, text: 'Line 0'),
        LyricLine(timestampMs: 10000, text: 'Line 1'),
        LyricLine(timestampMs: 10000, text: 'Line 2 same ms'),
        LyricLine(timestampMs: 25000, text: 'Line 3'),
      ];

      expect(LrcParser.activeLineIndexAt(const [], 10000), -1);
      expect(LrcParser.activeLineIndexAt(lines, 0), -1);
      expect(LrcParser.activeLineIndexAt(lines, 4999), -1);
      expect(LrcParser.activeLineIndexAt(lines, 5000), 0);
      expect(LrcParser.activeLineIndexAt(lines, 9999), 0);
      // Duplicate timestamp resolves to last line at that timestamp.
      expect(LrcParser.activeLineIndexAt(lines, 10000), 2);
      expect(LrcParser.activeLineIndexAt(lines, 24999), 2);
      expect(LrcParser.activeLineIndexAt(lines, 25000), 3);
      expect(LrcParser.activeLineIndexAt(lines, 999999), 3);
    });
  });
}
