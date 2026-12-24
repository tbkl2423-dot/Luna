/// InnerTube lyrics browse (`MPLY...`) adapter producing plain lyrics text.
///
/// Ownership: `lib/core/innertube/`. Confines raw JSON parsing to this adapter.
library;

import 'package:ytmusic_client/core/innertube/browse_adapter.dart';
import 'package:ytmusic_client/core/innertube/innertube_client.dart';
import 'package:ytmusic_client/core/innertube/radio_adapter.dart';

final class LyricsAdapter {
  const LyricsAdapter(this._client);

  final InnerTubeClient _client;

  /// Resolves the watch-next lyrics tab `browseId` (`MPLY...`) for [videoId].
  Future<String?> resolveLyricsBrowseId(String videoId) async {
    final json = await _client.post('next', {
      'videoId': videoId,
      'isAudioOnly': true,
    });
    return RadioAdapter.parseRadioResponse(json).lyricsBrowseId;
  }

  /// Fetches plain lyrics from InnerTube `browse` (`MPLY...`), resolving the
  /// lyrics tab `browseId` via `next` when [lyricsBrowseId] is not provided.
  Future<String?> fetchPlainLyrics({
    required String videoId,
    String? lyricsBrowseId,
  }) async {
    final targetBrowseId =
        (lyricsBrowseId != null && lyricsBrowseId.trim().isNotEmpty)
        ? lyricsBrowseId.trim()
        : await resolveLyricsBrowseId(videoId);
    if (targetBrowseId == null || targetBrowseId.isEmpty) {
      return null;
    }

    final json = await _client.post('browse', {'browseId': targetBrowseId});
    return parseLyricsBrowseResponse(json);
  }

  /// Pure defensive parser for InnerTube `MPLY...` lyrics `browse` responses.
  static String? parseLyricsBrowseResponse(Map<String, dynamic> json) {
    final contents = asJsonMap(json['contents']);
    final sectionList = asJsonMap(contents?['sectionListRenderer']);
    final items = asJsonList(sectionList?['contents']);

    for (final rawItem in items) {
      final item = asJsonMap(rawItem);
      if (item == null) continue;

      final descShelf = asJsonMap(item['musicDescriptionShelfRenderer']);
      if (descShelf != null) {
        final description = extractRunsText(descShelf['description']);
        if (description != null && description.isNotEmpty) {
          return description;
        }
      }
    }

    final timed = asJsonMap(
      asJsonMap(contents?['elementRenderer'])?['newElement'],
    );
    final model = asJsonMap(asJsonMap(timed?['type'])?['componentType']);
    final data = asJsonMap(asJsonMap(model?['model'])?['timedLyricsModel']);
    final lines = asJsonList(asJsonMap(data?['lyricsData'])?['timedLyricsData'])
        .map((row) => asJsonMap(row)?['lyricLine'])
        .whereType<String>()
        .join('\n')
        .trim();
    return lines.isEmpty ? null : lines;
  }
}
