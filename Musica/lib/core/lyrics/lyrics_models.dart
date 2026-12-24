/// Pure domain models for synced lyrics waterfall (`CONTRACTS.md` §2, §3).
///
/// Ownership: `lib/core/lyrics/`. Pure Dart; never imports Flutter UI libraries.
library;

enum LyricsSource {
  lrclib,
  innertube,
  cache,
  none;

  static LyricsSource fromDbValue(String? raw) {
    return switch (raw?.trim().toLowerCase()) {
      'lrclib' => LyricsSource.lrclib,
      'innertube' || 'yt' => LyricsSource.innertube,
      'cache' => LyricsSource.cache,
      _ => LyricsSource.none,
    };
  }
}

final class LyricLine {
  const LyricLine({required this.timestampMs, required this.text});

  final int timestampMs;
  final String text;

  Duration get start => Duration(milliseconds: timestampMs);

  @override
  bool operator ==(Object other) {
    return other is LyricLine &&
        other.timestampMs == timestampMs &&
        other.text == text;
  }

  @override
  int get hashCode => Object.hash(timestampMs, text);

  @override
  String toString() => 'LyricLine(${timestampMs}ms: $text)';
}

final class LyricsDocument {
  LyricsDocument({
    required this.videoId,
    required this.source,
    this.originProvider,
    this.synced = false,
    this.instrumental = false,
    List<LyricLine> lines = const [],
    this.rawLrc,
    this.plainLyrics,
    this.fetchedAtMs,
  }) : lines = List<LyricLine>.unmodifiable(lines);

  factory LyricsDocument.none(String videoId, {int? fetchedAtMs}) {
    return LyricsDocument(
      videoId: videoId,
      source: LyricsSource.none,
      originProvider: LyricsSource.none,
      synced: false,
      instrumental: false,
      lines: const [],
      fetchedAtMs: fetchedAtMs,
    );
  }

  final String videoId;
  final LyricsSource source;
  final LyricsSource? originProvider;
  final bool synced;
  final bool instrumental;
  final List<LyricLine> lines;
  final String? rawLrc;
  final String? plainLyrics;
  final int? fetchedAtMs;

  bool get isCacheHit => source == LyricsSource.cache;

  bool get hasLyrics =>
      instrumental ||
      lines.isNotEmpty ||
      (plainLyrics != null && plainLyrics!.trim().isNotEmpty);

  List<String> get displayPlainLines {
    if (lines.isNotEmpty) {
      return lines.map((l) => l.text).toList(growable: false);
    }
    final raw = plainLyrics?.trim();
    if (raw == null || raw.isEmpty) {
      return const [];
    }
    return raw
        .replaceAll('\r\n', '\n')
        .split('\n')
        .map((s) => s.trimRight())
        .toList(growable: false);
  }
}

final class LyricsSnapshot {
  const LyricsSnapshot({
    this.videoId,
    this.trackTitle,
    this.artistLabel,
    this.document,
    this.loading = false,
    this.activeLineIndex = -1,
    this.offset = Duration.zero,
    this.errorMessage,
  });

  static const LyricsSnapshot initial = LyricsSnapshot();

  final String? videoId;
  final String? trackTitle;
  final String? artistLabel;
  final LyricsDocument? document;
  final bool loading;
  final int activeLineIndex;
  final Duration offset;
  final String? errorMessage;

  LyricsSnapshot copyWith({
    String? videoId,
    bool clearVideoId = false,
    String? trackTitle,
    bool clearTrackTitle = false,
    String? artistLabel,
    bool clearArtistLabel = false,
    LyricsDocument? document,
    bool clearDocument = false,
    bool? loading,
    int? activeLineIndex,
    Duration? offset,
    String? errorMessage,
    bool clearError = false,
  }) {
    return LyricsSnapshot(
      videoId: clearVideoId ? null : (videoId ?? this.videoId),
      trackTitle: clearTrackTitle ? null : (trackTitle ?? this.trackTitle),
      artistLabel: clearArtistLabel ? null : (artistLabel ?? this.artistLabel),
      document: clearDocument ? null : (document ?? this.document),
      loading: loading ?? this.loading,
      activeLineIndex: activeLineIndex ?? this.activeLineIndex,
      offset: offset ?? this.offset,
      errorMessage: clearError ? null : (errorMessage ?? this.errorMessage),
    );
  }
}
