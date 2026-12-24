/// InnerTube `browse` (`FEmusic_home`) adapter producing domain [HomeFeed].
///
/// Ownership: `lib/core/innertube/`. Confines home-feed JSON shape knowledge to this file.
library;

import 'package:ytmusic_client/core/innertube/browse_adapter.dart';
import 'package:ytmusic_client/core/innertube/innertube_client.dart';
import 'package:ytmusic_client/core/innertube/models/models.dart';

final class HomeAdapter {
  const HomeAdapter(this._client);

  static const String homeBrowseId = 'FEmusic_home';

  final InnerTubeClient _client;

  Future<HomeFeed> fetchHome() async {
    final json = await _client.post('browse', {'browseId': homeBrowseId});
    return parseHomeResponse(json);
  }

  Future<HomeFeed> fetchContinuation(String continuation) async {
    final json = await _client.post(
      'browse',
      {'continuation': continuation},
      queryParams: {
        'ctoken': continuation,
        'continuation': continuation,
        'type': 'next',
      },
    );
    return parseHomeResponse(json);
  }

  /// Pure parser for initial `FEmusic_home` and `sectionListContinuation` responses.
  static HomeFeed parseHomeResponse(Map<String, dynamic> json) {
    final sectionList = _findSectionList(json);
    if (sectionList == null) {
      return const HomeFeed(rows: []);
    }

    final rows = <FeedRow>[];
    for (final rawShelf in asJsonList(sectionList['contents'])) {
      final shelfWrapper = asJsonMap(rawShelf);
      if (shelfWrapper == null) continue;

      final row = _parseShelf(shelfWrapper);
      if (row != null && row.items.isNotEmpty) {
        rows.add(row);
      }
    }

    final continuation = extractContinuationToken(sectionList['continuations']);
    return HomeFeed(rows: List.unmodifiable(rows), continuation: continuation);
  }

  static Map<String, dynamic>? _findSectionList(Map<String, dynamic> json) {
    // Initial browse response path.
    final contents = asJsonMap(json['contents']);
    final directSectionList = asJsonMap(contents?['sectionListRenderer']);
    if (directSectionList != null) {
      return directSectionList;
    }
    final singleCol = asJsonMap(contents?['singleColumnBrowseResultsRenderer']);
    final tabs = asJsonList(singleCol?['tabs']);
    if (tabs.isNotEmpty) {
      final firstTab = asJsonMap(tabs.first);
      final tabRenderer = asJsonMap(firstTab?['tabRenderer']);
      final tabContent = asJsonMap(tabRenderer?['content']);
      final sectionList = asJsonMap(tabContent?['sectionListRenderer']);
      if (sectionList != null) {
        return sectionList;
      }
    }

    // Continuation browse response path.
    final contContents = asJsonMap(json['continuationContents']);
    final sectionCont = asJsonMap(contContents?['sectionListContinuation']);
    if (sectionCont != null) {
      return sectionCont;
    }

    return null;
  }

  static bool isVideoShelfTitle(String? title) {
    if (title == null || title.isEmpty) return false;
    final lower = title.toLowerCase();
    return lower.contains('video');
  }

  static bool detectIsVideo({
    required List<Thumbnail> thumbnails,
    String? videoType,
    String? shelfTitle,
    String? subtitle,
    bool forceVideo = false,
  }) {
    if (forceVideo) return true;
    if (videoType == 'MUSIC_VIDEO_TYPE_OMV' ||
        videoType == 'MUSIC_VIDEO_TYPE_UGC') {
      return true;
    }
    if (videoType == 'MUSIC_VIDEO_TYPE_ATV') {
      return false;
    }
    final firstToken = _firstSubtitleTokenLower(subtitle);
    if (firstToken == 'video' || firstToken == 'music video') {
      return true;
    }
    if (firstToken == 'song') {
      return false;
    }
    if (isVideoShelfTitle(shelfTitle)) return true;
    for (final t in thumbnails) {
      if (t.height > 0 && (t.width / t.height) >= 1.25) {
        return true;
      }
    }
    return false;
  }

  static String _firstSubtitleTokenLower(String? subtitle) {
    if (subtitle == null || subtitle.trim().isEmpty) return '';
    return subtitle.split(RegExp(r'[•·]')).first.trim().toLowerCase();
  }

  static FeedRow? _parseShelf(Map<String, dynamic> shelfWrapper) {
    final carousel = asJsonMap(shelfWrapper['musicCarouselShelfRenderer']);
    if (carousel != null) {
      final header = asJsonMap(carousel['header']);
      final basicHeader = asJsonMap(
        header?['musicCarouselShelfBasicHeaderRenderer'],
      );
      final title = extractRunsText(basicHeader?['title']) ?? 'Untitled';
      final items = parseShelfItems(
        asJsonList(carousel['contents']),
        shelfTitle: title,
      );
      return FeedRow(title: title, items: items);
    }

    final shelf = asJsonMap(shelfWrapper['musicShelfRenderer']);
    if (shelf != null) {
      final title = extractRunsText(shelf['title']) ?? 'Untitled';
      final items = parseShelfItems(
        asJsonList(shelf['contents']),
        shelfTitle: title,
      );
      return FeedRow(title: title, items: items);
    }

    final grid = asJsonMap(shelfWrapper['gridRenderer']);
    if (grid != null) {
      final header = asJsonMap(grid['header']);
      final gridHeader = asJsonMap(header?['gridHeaderRenderer']);
      final title = extractRunsText(gridHeader?['title']) ?? 'Library';
      final items = parseShelfItems(
        asJsonList(grid['items']),
        shelfTitle: title,
      );
      return FeedRow(title: title, items: items);
    }

    // Non-content shelves (e.g. musicTastebuilderShelfRenderer) are skipped cleanly.
    return null;
  }

  static List<FeedItem> parseShelfItems(
    List<dynamic> rawItems, {
    String? shelfTitle,
    bool forceVideo = false,
  }) {
    final items = <FeedItem>[];
    for (final raw in rawItems) {
      final itemMap = asJsonMap(raw);
      if (itemMap == null) continue;

      final twoRow = asJsonMap(itemMap['musicTwoRowItemRenderer']);
      if (twoRow != null) {
        final parsed = parseTwoRowItem(
          twoRow,
          shelfTitle: shelfTitle,
          forceVideo: forceVideo,
        );
        if (parsed != null) items.add(parsed);
        continue;
      }

      final responsive = asJsonMap(itemMap['musicResponsiveListItemRenderer']);
      if (responsive != null) {
        final parsed = parseResponsiveListItem(
          responsive,
          shelfTitle: shelfTitle,
          forceVideo: forceVideo,
        );
        if (parsed != null) items.add(parsed);
        continue;
      }
    }
    return List.unmodifiable(items);
  }

  static FeedItem? parseTwoRowItem(
    Map<String, dynamic> renderer, {
    String? shelfTitle,
    bool forceVideo = false,
  }) {
    final title = extractRunsText(renderer['title']);
    if (title == null) {
      return null;
    }

    final thumbnails = extractThumbnails(renderer['thumbnailRenderer']);
    final nav = asJsonMap(renderer['navigationEndpoint']);
    final overlay = asJsonMap(renderer['thumbnailOverlay']);
    final thumbOverlay = asJsonMap(
      overlay?['musicItemThumbnailOverlayRenderer'],
    );
    final playBtn = asJsonMap(
      asJsonMap(thumbOverlay?['content'])?['musicPlayButtonRenderer'],
    );
    final overlayNav = asJsonMap(playBtn?['playNavigationEndpoint']);

    final watch =
        asJsonMap(nav?['watchEndpoint']) ??
        asJsonMap(overlayNav?['watchEndpoint']);
    final browse = asJsonMap(nav?['browseEndpoint']);
    final watchPlaylist =
        asJsonMap(nav?['watchPlaylistEndpoint']) ??
        asJsonMap(overlayNav?['watchPlaylistEndpoint']);
    final overlaySeedVideoId = asNonEmptyString(
      asJsonMap(overlayNav?['watchEndpoint'])?['videoId'],
    );

    final directWatch = asJsonMap(nav?['watchEndpoint']);
    final directVideoId = asNonEmptyString(directWatch?['videoId']);
    final rawSubtitle = extractRunsText(renderer['subtitle']);
    if (directVideoId != null) {
      final byline = parseBylineRuns(renderer['subtitle']);
      final videoType = extractMusicVideoType(directWatch);
      return FeedTrack(
        track: Track(
          videoId: directVideoId,
          title: title,
          artists: byline.artists,
          album: byline.album,
          duration: byline.duration,
          thumbnails: thumbnails,
          explicit: hasExplicitBadge(renderer['subtitleBadges']),
          videoType: videoType,
          isVideo: detectIsVideo(
            thumbnails: thumbnails,
            videoType: videoType,
            shelfTitle: shelfTitle,
            subtitle: rawSubtitle,
            forceVideo: forceVideo,
          ),
          subtitle: rawSubtitle,
        ),
      );
    }

    final browseId = asNonEmptyString(browse?['browseId']);
    if (browseId != null) {
      final pageType = extractMusicPageType(browse);
      if (pageType == 'MUSIC_PAGE_TYPE_ALBUM' || browseId.startsWith('MPREb')) {
        final byline = parseBylineRuns(renderer['subtitle']);
        final primaryArtist = byline.artists.firstOrNull;
        return FeedAlbum(
          browseId: browseId,
          album: AlbumRef(id: browseId, name: title, year: byline.year),
          thumbnails: thumbnails,
          subtitle: rawSubtitle,
          artistName: primaryArtist?.name,
          artistBrowseId: primaryArtist?.id,
        );
      }
      if (pageType == 'MUSIC_PAGE_TYPE_ARTIST' ||
          pageType == 'MUSIC_PAGE_TYPE_USER_CHANNEL' ||
          browseId.startsWith('UC') ||
          browseId.startsWith('MPLA')) {
        return FeedArtist(
          browseId: browseId,
          name: title,
          thumbnails: thumbnails,
          subtitle: rawSubtitle,
        );
      }
      return FeedPlaylist(
        browseId: browseId,
        seedVideoId: overlaySeedVideoId,
        title: title,
        thumbnails: thumbnails,
        subtitle: rawSubtitle,
      );
    }

    final playlistId = asNonEmptyString(watchPlaylist?['playlistId']);
    if (playlistId != null) {
      return FeedPlaylist(
        browseId: playlistId,
        seedVideoId: overlaySeedVideoId,
        title: title,
        thumbnails: thumbnails,
        subtitle: rawSubtitle,
      );
    }

    final overlayVideoId = asNonEmptyString(watch?['videoId']);
    if (overlayVideoId != null) {
      final byline = parseBylineRuns(renderer['subtitle']);
      final videoType = extractMusicVideoType(watch);
      return FeedTrack(
        track: Track(
          videoId: overlayVideoId,
          title: title,
          artists: byline.artists,
          album: byline.album,
          duration: byline.duration,
          thumbnails: thumbnails,
          explicit: hasExplicitBadge(renderer['subtitleBadges']),
          videoType: videoType,
          isVideo: detectIsVideo(
            thumbnails: thumbnails,
            videoType: videoType,
            shelfTitle: shelfTitle,
            subtitle: rawSubtitle,
            forceVideo: forceVideo,
          ),
          subtitle: rawSubtitle,
        ),
      );
    }

    return null;
  }

  static FeedItem? parseResponsiveListItem(
    Map<String, dynamic> renderer, {
    String? shelfTitle,
    bool forceVideo = false,
  }) {
    final flexColumns = asJsonList(renderer['flexColumns']);
    if (flexColumns.isEmpty) {
      return null;
    }

    final firstCol = asJsonMap(
      asJsonMap(flexColumns[0])?['musicResponsiveListItemFlexColumnRenderer'],
    );
    final titleObj = asJsonMap(firstCol?['text']);
    final title = extractRunsText(titleObj);
    if (title == null) {
      return null;
    }

    final thumbnails = extractThumbnails(renderer['thumbnail']);

    // Locate watchEndpoint across title run, overlay play button, or playlistItemData.
    Map<String, dynamic>? watchEndpoint;
    final titleRuns = asJsonList(titleObj?['runs']);
    if (titleRuns.isNotEmpty) {
      final firstRunNav = asJsonMap(
        asJsonMap(titleRuns.first)?['navigationEndpoint'],
      );
      watchEndpoint = asJsonMap(firstRunNav?['watchEndpoint']);
    }

    if (watchEndpoint == null) {
      final overlay = asJsonMap(renderer['overlay']);
      final thumbOverlay = asJsonMap(
        overlay?['musicItemThumbnailOverlayRenderer'],
      );
      final playBtn = asJsonMap(
        asJsonMap(thumbOverlay?['content'])?['musicPlayButtonRenderer'],
      );
      final playNav = asJsonMap(playBtn?['playNavigationEndpoint']);
      watchEndpoint = asJsonMap(playNav?['watchEndpoint']);
    }

    final playlistItemData = asJsonMap(renderer['playlistItemData']);
    final videoId =
        asNonEmptyString(watchEndpoint?['videoId']) ??
        asNonEmptyString(playlistItemData?['videoId']);

    final secondCol = flexColumns.length > 1
        ? asJsonMap(
            asJsonMap(
              flexColumns[1],
            )?['musicResponsiveListItemFlexColumnRenderer'],
          )
        : null;
    final thirdCol = flexColumns.length > 2
        ? asJsonMap(
            asJsonMap(
              flexColumns[2],
            )?['musicResponsiveListItemFlexColumnRenderer'],
          )
        : null;
    final secondSubtitle = extractRunsText(secondCol?['text']);
    final thirdSubtitle = extractRunsText(thirdCol?['text']);
    final combinedSubtitle = [
      if (secondSubtitle != null && secondSubtitle.isNotEmpty) secondSubtitle,
      if (thirdSubtitle != null && thirdSubtitle.isNotEmpty) thirdSubtitle,
    ].join(' · ');

    if (videoId != null) {
      final byline = parseBylineRuns(secondCol?['text']);

      var duration = byline.duration;
      if (duration == Duration.zero) {
        for (final fixed in asJsonList(renderer['fixedColumns'])) {
          final fixedRenderer = asJsonMap(
            asJsonMap(fixed)?['musicResponsiveListItemFixedColumnRenderer'],
          );
          final parsed = parseDurationText(
            extractRunsText(fixedRenderer?['text']),
          );
          if (parsed > Duration.zero) {
            duration = parsed;
            break;
          }
        }
      }

      final videoType = extractMusicVideoType(watchEndpoint);
      return FeedTrack(
        track: Track(
          videoId: videoId,
          title: title,
          artists: byline.artists,
          album: byline.album,
          duration: duration,
          thumbnails: thumbnails,
          explicit: hasExplicitBadge(renderer['badges']),
          videoType: videoType,
          isVideo: detectIsVideo(
            thumbnails: thumbnails,
            videoType: videoType,
            shelfTitle: shelfTitle,
            subtitle: combinedSubtitle,
            forceVideo: forceVideo,
          ),
          subtitle: combinedSubtitle.isEmpty ? null : combinedSubtitle,
        ),
      );
    }

    // Fallback to browse item (album / artist / playlist).
    final nav = asJsonMap(renderer['navigationEndpoint']);
    final browse = asJsonMap(nav?['browseEndpoint']);
    final browseId = asNonEmptyString(browse?['browseId']);
    if (browseId != null) {
      final pageType = extractMusicPageType(browse);
      final firstToken = _firstSubtitleTokenLower(combinedSubtitle);
      final isAlbumByToken =
          firstToken == 'album' || firstToken == 'ep' || firstToken == 'single';
      final isArtistByToken = firstToken == 'artist';
      if (pageType == 'MUSIC_PAGE_TYPE_ALBUM' ||
          browseId.startsWith('MPREb') ||
          (pageType == null && isAlbumByToken)) {
        final byline = parseBylineRuns(secondCol?['text']);
        final primaryArtist = byline.artists.firstOrNull;
        return FeedAlbum(
          browseId: browseId,
          album: AlbumRef(id: browseId, name: title, year: byline.year),
          thumbnails: thumbnails,
          subtitle: combinedSubtitle.isEmpty ? null : combinedSubtitle,
          artistName: primaryArtist?.name,
          artistBrowseId: primaryArtist?.id,
        );
      }
      if (pageType == 'MUSIC_PAGE_TYPE_ARTIST' ||
          pageType == 'MUSIC_PAGE_TYPE_USER_CHANNEL' ||
          browseId.startsWith('UC') ||
          browseId.startsWith('MPLA') ||
          (pageType == null && isArtistByToken)) {
        return FeedArtist(
          browseId: browseId,
          name: title,
          thumbnails: thumbnails,
          subtitle: combinedSubtitle.isEmpty ? null : combinedSubtitle,
        );
      }
      return FeedPlaylist(
        browseId: browseId,
        title: title,
        thumbnails: thumbnails,
        subtitle: combinedSubtitle.isEmpty ? null : combinedSubtitle,
      );
    }

    return null;
  }
}
