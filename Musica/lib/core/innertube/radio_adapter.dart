/// InnerTube `next` (`RDAMVM<videoId>`, `params: wAEB`) radio queue adapter.
///
/// Ownership: `lib/core/innertube/`. Confines watch-next/radio JSON shape knowledge to this file.
library;

import 'package:ytmusic_client/core/innertube/browse_adapter.dart';
import 'package:ytmusic_client/core/innertube/innertube_client.dart';
import 'package:ytmusic_client/core/innertube/models/models.dart';

final class RadioAdapter {
  const RadioAdapter(this._client);

  static const String radioParams = 'wAEB';
  static const String radioPlaylistPrefix = 'RDAMVM';

  final InnerTubeClient _client;

  Future<RadioPage> startRadio(String videoId) async {
    final json = await _client.post('next', {
      'videoId': videoId,
      'playlistId': '$radioPlaylistPrefix$videoId',
      'params': radioParams,
      'isAudioOnly': true,
    });
    return parseRadioResponse(json);
  }

  /// Fetches the watch-next panel for a single [videoId] without a radio mix
  /// prefix, useful for hydrating track metadata on videos where `RDAMVM` does
  /// not return the requested item at index 0.
  Future<RadioPage> fetchWatchNext(String videoId) async {
    final json = await _client.post('next', {
      'videoId': videoId,
      'isAudioOnly': true,
    });
    return parseRadioResponse(json);
  }

  Future<RadioPage> fetchMoodChip(
    RadioMoodChip chip, {
    String? currentVideoId,
  }) async {
    final body = <String, dynamic>{
      'playlistId': chip.playlistId,
      'isAudioOnly': true,
    };
    if (chip.params != null && chip.params!.isNotEmpty) {
      body['params'] = chip.params;
    }
    if (currentVideoId != null && currentVideoId.isNotEmpty) {
      body['videoId'] = currentVideoId;
    }
    final json = await _client.post('next', body);
    return parseRadioResponse(json);
  }

  Future<RadioPage> fetchContinuation(String continuation) async {
    final json = await _client.post('next', {
      'continuation': continuation,
      'isAudioOnly': true,
    });
    return parseRadioResponse(json);
  }

  /// Pure parser for initial `next` watch-playlist and `playlistPanelContinuation` responses.
  static RadioPage parseRadioResponse(Map<String, dynamic> json) {
    // 1. Continuation payload shape.
    final contContents = asJsonMap(json['continuationContents']);
    final panelCont = asJsonMap(contContents?['playlistPanelContinuation']);
    if (panelCont != null) {
      return RadioPage(
        tracks: _parsePanelContents(asJsonList(panelCont['contents'])),
        continuation: extractContinuationToken(panelCont['continuations']),
      );
    }

    // 2. Initial watch-next tabbed payload shape.
    final contents = asJsonMap(json['contents']);
    final watchNext = asJsonMap(
      contents?['singleColumnMusicWatchNextResultsRenderer'],
    );
    final tabbed = asJsonMap(watchNext?['tabbedRenderer']);
    final tabbedResults = asJsonMap(tabbed?['watchNextTabbedResultsRenderer']);
    final tabs = asJsonList(tabbedResults?['tabs']);

    Map<String, dynamic>? playlistPanel;
    List<RadioMoodChip> chips = const [];
    String? lyricsBrowseId;
    String? relatedBrowseId;

    for (final rawTab in tabs) {
      final tabRenderer = asJsonMap(asJsonMap(rawTab)?['tabRenderer']);
      if (tabRenderer == null) continue;

      final endpoint = asJsonMap(tabRenderer['endpoint']);
      final browseId = asNonEmptyString(
        asJsonMap(endpoint?['browseEndpoint'])?['browseId'],
      );
      if (browseId != null && browseId.startsWith('MPLY')) {
        lyricsBrowseId ??= browseId;
      } else if (browseId != null && browseId.startsWith('MPTR')) {
        relatedBrowseId ??= browseId;
      }

      if (playlistPanel == null) {
        final content = asJsonMap(tabRenderer['content']);
        final queueRenderer = asJsonMap(content?['musicQueueRenderer']);
        if (queueRenderer != null) {
          final parsedChips = _parseMoodChips(queueRenderer);
          if (parsedChips.isNotEmpty) {
            chips = parsedChips;
          }
        }
        final queueContent = asJsonMap(queueRenderer?['content']);
        final candidate = asJsonMap(queueContent?['playlistPanelRenderer']);
        if (candidate != null) {
          playlistPanel = candidate;
        }
      }
    }

    if (playlistPanel == null) {
      return RadioPage(
        tracks: const [],
        lyricsBrowseId: lyricsBrowseId,
        relatedBrowseId: relatedBrowseId,
        chips: chips,
      );
    }

    return RadioPage(
      tracks: _parsePanelContents(asJsonList(playlistPanel['contents'])),
      continuation: extractContinuationToken(playlistPanel['continuations']),
      lyricsBrowseId: lyricsBrowseId,
      relatedBrowseId: relatedBrowseId,
      chips: chips,
    );
  }

  static List<RadioMoodChip> _parseMoodChips(
    Map<String, dynamic> queueRenderer,
  ) {
    final subHeader = asJsonMap(queueRenderer['subHeaderChipCloud']);
    final cloud = asJsonMap(subHeader?['chipCloudRenderer']);
    final rawChips = asJsonList(cloud?['chips']);
    if (rawChips.isEmpty) return const [];

    final out = <RadioMoodChip>[];
    final seen = <String>{};
    for (final raw in rawChips) {
      final chipRenderer = asJsonMap(asJsonMap(raw)?['chipCloudChipRenderer']);
      if (chipRenderer == null) continue;
      final label = extractRunsText(chipRenderer['text']);
      if (label == null || label.isEmpty) continue;

      final nav = asJsonMap(chipRenderer['navigationEndpoint']);
      final queueCmd = asJsonMap(nav?['queueUpdateCommand']);
      final fetchCmd = asJsonMap(queueCmd?['fetchContentsCommand']);
      final watch =
          asJsonMap(fetchCmd?['watchEndpoint']) ??
          asJsonMap(nav?['watchEndpoint']);
      final playlistId = asNonEmptyString(watch?['playlistId']);
      if (playlistId == null) continue;

      final params = asNonEmptyString(watch?['params']);
      final key = '$playlistId|${params ?? ''}';
      if (!seen.add(key)) continue;

      out.add(
        RadioMoodChip(
          label: label,
          playlistId: playlistId,
          params: params,
          isSelected: chipRenderer['isSelected'] == true,
        ),
      );
    }
    return List.unmodifiable(out);
  }

  static List<Track> _parsePanelContents(List<dynamic> contents) {
    final tracks = <Track>[];
    for (final raw in contents) {
      final entry = asJsonMap(raw);
      if (entry == null) continue;

      var videoRenderer = asJsonMap(entry['playlistPanelVideoRenderer']);
      String? pairedVideoId;
      if (videoRenderer == null) {
        final wrapper = asJsonMap(entry['playlistPanelVideoWrapperRenderer']);
        final primary = asJsonMap(wrapper?['primaryRenderer']);
        videoRenderer = asJsonMap(primary?['playlistPanelVideoRenderer']);
        for (final rawCounter in asJsonList(wrapper?['counterpart'])) {
          final counterRenderer = asJsonMap(
            asJsonMap(rawCounter)?['counterpartRenderer'],
          );
          final counterVideo = asJsonMap(
            counterRenderer?['playlistPanelVideoRenderer'],
          );
          final counterNav = asJsonMap(counterVideo?['navigationEndpoint']);
          final counterWatch = asJsonMap(counterNav?['watchEndpoint']);
          final candidateId =
              asNonEmptyString(counterVideo?['videoId']) ??
              asNonEmptyString(counterWatch?['videoId']);
          if (candidateId != null) {
            pairedVideoId = candidateId;
            break;
          }
        }
      }
      if (videoRenderer == null) continue;

      final track = _parsePanelVideoRenderer(
        videoRenderer,
        pairedVideoId: pairedVideoId,
      );
      if (track != null) {
        tracks.add(track);
      }
    }
    return List.unmodifiable(tracks);
  }

  static Track? _parsePanelVideoRenderer(
    Map<String, dynamic> renderer, {
    String? pairedVideoId,
  }) {
    final nav = asJsonMap(renderer['navigationEndpoint']);
    final watch = asJsonMap(nav?['watchEndpoint']);
    final videoId =
        asNonEmptyString(renderer['videoId']) ??
        asNonEmptyString(watch?['videoId']);
    final title = extractRunsText(renderer['title']);
    if (videoId == null || title == null) {
      return null;
    }

    final longByline = parseBylineRuns(renderer['longBylineText']);
    final artists = longByline.artists.isNotEmpty
        ? longByline.artists
        : parseBylineRuns(renderer['shortBylineText']).artists;

    final duration = parseDurationText(extractRunsText(renderer['lengthText']));
    final thumbnails = extractThumbnails(renderer['thumbnail']);
    final videoType = extractMusicVideoType(watch);
    final hasWidescreenThumb = thumbnails.any(
      (t) => t.height > 0 && (t.width / t.height) >= 1.25,
    );
    final isVideo =
        videoType == 'MUSIC_VIDEO_TYPE_OMV' ||
        videoType == 'MUSIC_VIDEO_TYPE_UGC' ||
        (videoType != 'MUSIC_VIDEO_TYPE_ATV' && hasWidescreenThumb);

    return Track(
      videoId: videoId,
      setVideoId: asNonEmptyString(
        renderer['playlistSetVideoId'] ?? watch?['playlistSetVideoId'],
      ),
      title: title,
      artists: artists,
      album: longByline.album,
      duration: duration,
      thumbnails: thumbnails,
      explicit: hasExplicitBadge(renderer['badges']),
      videoType: videoType,
      likeStatus: extractLikeStatus(renderer),
      pairedVideoId: pairedVideoId != null && pairedVideoId != videoId
          ? pairedVideoId
          : null,
      isVideo: isVideo,
    );
  }
}
