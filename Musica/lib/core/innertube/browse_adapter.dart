/// Shared defensive JSON navigation and continuation helpers reused across InnerTube adapters.
///
/// Ownership: `lib/core/innertube/`. Pure Dart; confines raw InnerTube JSON key access inside `core/innertube/`.
library;

import 'package:ytmusic_client/core/innertube/home_adapter.dart';
import 'package:ytmusic_client/core/innertube/innertube_client.dart';
import 'package:ytmusic_client/core/innertube/models/models.dart';
import 'package:ytmusic_client/core/innertube/radio_adapter.dart';

final class BrowseAdapter {
  const BrowseAdapter(this._client);

  static const String exploreBrowseId = 'FEmusic_explore';
  static const String libraryLandingBrowseId = 'FEmusic_library_landing';
  static const String likedPlaylistsBrowseId = 'FEmusic_liked_playlists';

  final InnerTubeClient _client;

  Future<HomeFeed> fetchExplore() async {
    final json = await _client.post('browse', {'browseId': exploreBrowseId});
    return HomeAdapter.parseHomeResponse(json);
  }

  Future<HomeFeed> fetchLibraryLanding() async {
    final json = await _client.post('browse', {
      'browseId': libraryLandingBrowseId,
    });
    return HomeAdapter.parseHomeResponse(json);
  }

  Future<HomeFeed> fetchListeningHistory() async {
    final json = await _client.post('browse', {'browseId': 'FEmusic_history'});
    return HomeAdapter.parseHomeResponse(json);
  }

  /// Fetches the "Related" (`RELATED`, `MPTR...`) shelves for a playing track.
  Future<HomeFeed> fetchRelated(String relatedBrowseId) async {
    final cleanId = relatedBrowseId.trim();
    if (cleanId.isEmpty) {
      return const HomeFeed(rows: []);
    }
    final json = await _client.post('browse', {'browseId': cleanId});
    return HomeAdapter.parseHomeResponse(json);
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
    return HomeAdapter.parseHomeResponse(json);
  }

  /// Fetches the signed-in user's saved & created playlists (`FEmusic_liked_playlists`).
  Future<List<LibraryPlaylist>> fetchLibraryPlaylists() async {
    final json = await _client.post('browse', {
      'browseId': likedPlaylistsBrowseId,
    });
    final parsed = parseLibraryPlaylistsResponse(json);
    if (parsed.isNotEmpty) {
      return parsed;
    }
    final landingJson = await _client.post('browse', {
      'browseId': libraryLandingBrowseId,
    });
    return parseLibraryPlaylistsResponse(landingJson);
  }

  /// Creates a new YouTube Music playlist via InnerTube `playlist/create`.
  Future<String> createPlaylist({
    required String title,
    String description = '',
    String privacyStatus = 'PRIVATE',
  }) async {
    final cleanTitle = title.trim();
    if (cleanTitle.isEmpty) {
      throw const FormatException('Playlist title cannot be empty.');
    }
    final normalizedPrivacy = switch (privacyStatus.trim().toUpperCase()) {
      'PUBLIC' => 'PUBLIC',
      'UNLISTED' => 'UNLISTED',
      _ => 'PRIVATE',
    };
    final json = await _client.post('playlist/create', {
      'title': cleanTitle,
      'description': description.trim(),
      'privacyStatus': normalizedPrivacy,
    });
    final playlistId = asNonEmptyString(json['playlistId']);
    if (playlistId == null ||
        json['error'] != null ||
        (json['status'] != null && json['status'] != 'STATUS_SUCCEEDED')) {
      throw const InnerTubeShapeException(
        'playlist/create succeeded without returning playlistId.',
      );
    }
    return playlistId;
  }

  /// Applies a YouTube Music rating (`like/like`, `like/dislike`, or `like/removelike`).
  Future<void> setTrackRating(String videoId, TrackRating rating) async {
    final cleanId = videoId.trim();
    if (cleanId.isEmpty) {
      throw const FormatException('videoId cannot be empty.');
    }
    final endpoint = switch (rating) {
      TrackRating.liked => 'like/like',
      TrackRating.disliked => 'like/dislike',
      TrackRating.none => 'like/removelike',
    };
    final result = await _client.post(endpoint, {
      'target': {'videoId': cleanId},
    });
    if (result['error'] != null ||
        (result['status'] != null && result['status'] != 'STATUS_SUCCEEDED')) {
      throw const FormatException('Rating denied');
    }
  }

  /// Appends a track to a user playlist via InnerTube `browse/edit_playlist`.
  Future<void> addTrackToPlaylist({
    required String playlistId,
    required String videoId,
  }) async {
    final cleanPlaylist = playlistId.trim().startsWith('VL')
        ? playlistId.trim().substring(2)
        : playlistId.trim();
    final cleanVideo = videoId.trim();
    if (cleanPlaylist.isEmpty || cleanVideo.isEmpty) {
      throw const FormatException('playlistId and videoId cannot be empty.');
    }
    final result = await _client.post('browse/edit_playlist', {
      'playlistId': cleanPlaylist,
      'actions': [
        {'addedVideoId': cleanVideo, 'action': 'ACTION_ADD_VIDEO'},
      ],
    });
    final changes = result['playlistEditResults'];
    if (result['error'] != null ||
        (result['status'] != 'STATUS_SUCCEEDED' &&
            (result['status'] != null ||
                changes is! List ||
                !changes.any(
                  (e) =>
                      e is Map && e['playlistEditVideoAddedResultData'] != null,
                )))) {
      throw const FormatException('Playlist edit denied');
    }
  }

  static const Set<String> _editablePlaylistIconTypes = {
    'PLAYLIST_EDIT',
    'DELETE',
    'DELETE_OUTLINE',
    'DELETE_SWEEP',
    'TRASH',
    'PLAYLIST_DELETE',
    'EDIT',
    'EDIT_OUTLINE',
    'CREATE',
    'PENCIL',
  };

  static bool _nodeIndicatesEditablePlaylist(Object? node) {
    if (node is Map) {
      if (node.containsKey('playlistEditorEndpoint') ||
          node.containsKey('deletePlaylistServiceEndpoint') ||
          node.containsKey('editPlaylistEndpoint') ||
          node.containsKey('musicPlaylistEditHeaderRenderer') ||
          node.containsKey('musicEditablePlaylistDetailHeaderRenderer')) {
        return true;
      }
      final iconType = asNonEmptyString(node['iconType']);
      if (iconType != null && _editablePlaylistIconTypes.contains(iconType)) {
        return true;
      }
      for (final value in node.values) {
        if (_nodeIndicatesEditablePlaylist(value)) return true;
      }
      return false;
    }
    if (node is List) {
      for (final item in node) {
        if (_nodeIndicatesEditablePlaylist(item)) return true;
      }
    }
    return false;
  }

  static bool _hasDeleteConfirmationPayload(Object? node) {
    if (node is Map) {
      if (node.containsKey('removeFromGuideSectionAction') ||
          node.containsKey('deletePlaylistAction') ||
          node.containsKey('showToastCommand')) {
        return true;
      }
      final notifText = asJsonMap(node['notificationTextRenderer']);
      if (notifText != null &&
          notifText['successResponseText'] != null &&
          notifText['failureResponseText'] == null) {
        return true;
      }
      final notifAction = asJsonMap(node['notificationActionRenderer']);
      if (notifAction != null &&
          notifAction['responseText'] != null &&
          notifAction['failureResponseText'] == null) {
        return true;
      }
      final browseEp = asJsonMap(node['browseEndpoint']);
      final redirectBrowseId = asNonEmptyString(browseEp?['browseId']);
      if (redirectBrowseId == likedPlaylistsBrowseId ||
          redirectBrowseId == libraryLandingBrowseId) {
        return true;
      }
      for (final value in node.values) {
        if (_hasDeleteConfirmationPayload(value)) return true;
      }
      return false;
    }
    if (node is List) {
      for (final item in node) {
        if (_hasDeleteConfirmationPayload(item)) return true;
      }
    }
    return false;
  }

  static bool _hasFailureResponseText(Object? node) {
    if (node is Map) {
      if (node['failureResponseText'] != null) return true;
      for (final value in node.values) {
        if (_hasFailureResponseText(value)) return true;
      }
      return false;
    }
    if (node is List) {
      for (final item in node) {
        if (_hasFailureResponseText(item)) return true;
      }
    }
    return false;
  }

  Future<bool> deletePlaylist(String id) async {
    final trimmed = id.trim();
    final cleanId = trimmed.startsWith('VL') ? trimmed.substring(2) : trimmed;
    if (cleanId.isEmpty) return false;
    final result = await _client.post('playlist/delete', {
      'playlistId': cleanId,
    });
    if (result['error'] != null ||
        result['errors'] != null ||
        (result['playlistId'] != null && result['playlistId'] != cleanId) ||
        _hasFailureResponseText(result)) {
      return false;
    }
    if (result['status'] != null) return result['status'] == 'STATUS_SUCCEEDED';
    // WEB_REMIX delete responses may carry toast/notification actions,
    // guide-removal actions, or a redirect command back to Library/Playlists.
    if (_hasDeleteConfirmationPayload(result['actions']) ||
        _hasDeleteConfirmationPayload(result['command']) ||
        _hasDeleteConfirmationPayload(result['onResponseReceivedActions'])) {
      return true;
    }
    // A successful delete may return only responseContext. Verify against a
    // complete library response. A partial page or malformed body is inconclusive.
    if (result.isNotEmpty &&
        result['responseContext'] is! Map &&
        result['actions'] is! List &&
        result['command'] is! Map &&
        result['onResponseReceivedActions'] is! List) {
      return false;
    }
    final check = await _client.post('browse', {
      'browseId': likedPlaylistsBrowseId,
    });
    if (check['contents'] is! Map ||
        check['error'] != null ||
        check['errors'] != null) {
      return false;
    }
    bool hasKey(Object? value, String key) => value is Map
        ? value.containsKey(key) || value.values.any((v) => hasKey(v, key))
        : value is List && value.any((v) => hasKey(v, key));
    // Reject only actual pagination continuations; ignore reloadContinuationData.
    if (hasKey(check, 'continuationItemRenderer') ||
        hasKey(check, 'nextContinuationData')) {
      return false;
    }
    bool mentionsPlaylist(Object? value) => value is Map
        ? value.values.any(mentionsPlaylist)
        : value is List
        ? value.any(mentionsPlaylist)
        : value == cleanId || value == 'VL$cleanId';
    if (mentionsPlaylist(check['contents'])) return false;
    final playlists = parseLibraryPlaylistsResponse(check);
    return (playlists.isNotEmpty ||
            hasKey(check, 'musicNoResultsRenderer') ||
            hasKey(check, 'gridRenderer')) &&
        playlists.every((p) => p.playlistId != cleanId);
  }

  static String? _normalizePrivacyStatus(Object? raw) {
    if (raw is! String) return null;
    return switch (raw.trim().toUpperCase()) {
      'PUBLIC' => 'PUBLIC',
      'UNLISTED' => 'UNLISTED',
      'PRIVATE' => 'PRIVATE',
      _ => null,
    };
  }

  Future<bool> updatePlaylist(
    String id,
    String title,
    String? description, {
    String? privacyStatus,
  }) async {
    if (id.isEmpty || title.trim().isEmpty) return false;
    final normalizedPrivacy = _normalizePrivacyStatus(privacyStatus);
    final result = await _client.post('browse/edit_playlist', {
      'playlistId': id,
      'actions': [
        {'action': 'ACTION_SET_PLAYLIST_NAME', 'playlistName': title.trim()},
        if (description != null)
          {
            'action': 'ACTION_SET_PLAYLIST_DESCRIPTION',
            'playlistDescription': description.trim(),
          },
        if (normalizedPrivacy != null)
          {
            'action': 'ACTION_SET_PLAYLIST_PRIVACY',
            'playlistPrivacy': normalizedPrivacy,
          },
      ],
    });
    return result['error'] == null && result['status'] == 'STATUS_SUCCEEDED';
  }

  Future<bool> removeTrackFromPlaylist(String id, Track track) async {
    final setId = track.setVideoId;
    if (setId == null || setId.isEmpty) return false;
    final result = await _client.post('browse/edit_playlist', {
      'playlistId': id,
      'actions': [
        {
          'action': 'ACTION_REMOVE_VIDEO',
          'removedVideoId': track.videoId,
          'setVideoId': setId,
        },
      ],
    });
    return result['error'] == null && result['status'] == 'STATUS_SUCCEEDED';
  }

  /// Reorders a track inside a user-owned YouTube Music playlist via
  /// `browse/edit_playlist` (`ACTION_MOVE_VIDEO_AFTER`).
  ///
  /// Pass `movedSetVideoIdPredecessor == null` to move the item to index 0.
  Future<bool> moveTrackInPlaylist({
    required String playlistId,
    required String setVideoId,
    String? movedSetVideoIdPredecessor,
  }) async {
    final cleanPlaylist = playlistId.trim().startsWith('VL')
        ? playlistId.trim().substring(2)
        : playlistId.trim();
    final cleanSetId = setVideoId.trim();
    if (cleanPlaylist.isEmpty || cleanSetId.isEmpty) return false;
    final predecessor = movedSetVideoIdPredecessor?.trim();
    final action = <String, dynamic>{
      'action': 'ACTION_MOVE_VIDEO_AFTER',
      'setVideoId': cleanSetId,
      if (predecessor != null && predecessor.isNotEmpty)
        'movedSetVideoIdPredecessor': predecessor,
    };
    final result = await _client.post('browse/edit_playlist', {
      'playlistId': cleanPlaylist,
      'actions': [action],
    });
    return result['error'] == null && result['status'] == 'STATUS_SUCCEEDED';
  }

  Future<bool> subscribe(ArtistPage artist, bool enabled) async {
    final id = artist.channelId ?? artist.browseId;
    if (!id.startsWith('UC')) return false;
    final result = await _client.post(
      enabled ? 'subscription/subscribe' : 'subscription/unsubscribe',
      {
        'channelIds': [id],
      },
    );
    if (result['error'] != null) return false;
    for (final raw in asJsonList(result['actions'])) {
      final action = asJsonMap(asJsonMap(raw)?['updateSubscribeButtonAction']);
      if (action?['channelId'] == id && action?['subscribed'] is bool) {
        return action!['subscribed'] == enabled;
      }
    }
    final updated = await fetchArtistPage(artist.browseId);
    return updated.subscribed == enabled;
  }

  /// Fetches the signed-in Google/YouTube Music account display name and avatar via
  /// `account/account_menu`. Gracefully returns `null` when anonymous or on failure.
  Future<AccountProfile?> fetchAccountProfile({
    bool rejectInvalidCredentials = false,
  }) async {
    if (!_client.auth.status.isAuthenticated) {
      return null;
    }
    try {
      final json = await _client.post('account/account_menu', const {});
      return parseAccountMenuResponse(json);
    } on InnerTubeAuthException {
      if (rejectInvalidCredentials) {
        throw const FormatException(
          'YouTube Music rejected the imported session.',
        );
      }
      return null;
    } catch (_) {
      return null;
    }
  }

  /// Pure defensive parser for InnerTube `account/account_menu` responses.
  static AccountProfile? parseAccountMenuResponse(Map<String, dynamic> json) {
    Map<String, dynamic>? findActiveHeader(Object? node) {
      if (node is Map) {
        final direct = asJsonMap(node['activeAccountHeaderRenderer']);
        if (direct != null) return direct;
        for (final value in node.values) {
          final found = findActiveHeader(value);
          if (found != null) return found;
        }
      } else if (node is List) {
        for (final item in node) {
          final found = findActiveHeader(item);
          if (found != null) return found;
        }
      }
      return null;
    }

    final header = findActiveHeader(json);
    if (header == null) return null;

    final displayName = extractRunsText(header['accountName']);
    if (displayName == null || displayName.isEmpty) {
      return null;
    }

    final accountHandle =
        extractRunsText(header['channelHandle']) ??
        extractRunsText(header['email']);

    final thumbs = extractThumbnails(header['accountPhoto']);
    String? avatarUrl;
    if (thumbs.isNotEmpty) {
      final sorted = List<Thumbnail>.of(thumbs)
        ..sort((a, b) => b.width.compareTo(a.width));
      final raw = sorted.first.url.trim();
      if (raw.startsWith('//')) {
        avatarUrl = 'https:$raw';
      } else if (raw.isNotEmpty) {
        avatarUrl = raw;
      }
    }

    return AccountProfile(
      displayName: displayName,
      accountHandle: accountHandle,
      avatarUrl: avatarUrl,
    );
  }

  /// Extracts the primary artist name from multi-artist credit strings
  /// (e.g. `"Petite Meller, Kalman..."`, `"A feat. B"`, `"X & Y"`).
  static String extractPrimaryArtistName(String raw) {
    final trimmed = raw.trim();
    if (trimmed.isEmpty) return '';
    final splitter = RegExp(
      r'\s*(?:,|&|•|·|\bfeat\.?\b|\bft\.?\b|\bwith\b|\bx\b)\s*',
      caseSensitive: false,
    );
    final parts = trimmed.split(splitter);
    final first = parts.first.trim();
    return first.isEmpty ? trimmed : first;
  }

  /// Fetches and parses a YouTube Music Artist page (`UC...` / `MPLA...`).
  Future<ArtistPage> fetchArtistPage(String browseId) async {
    final cleanId = browseId.trim();
    if (cleanId.isEmpty) {
      throw const FormatException('Artist browseId cannot be empty.');
    }
    final json = await _client.post('browse', {'browseId': cleanId});
    return parseArtistPageResponse(json, browseId: cleanId);
  }

  /// Pure defensive parser for InnerTube artist `browse` responses.
  static ArtistPage parseArtistPageResponse(
    Map<String, dynamic> json, {
    required String browseId,
  }) {
    final headerMap = asJsonMap(json['header']);
    final header =
        asJsonMap(headerMap?['musicImmersiveHeaderRenderer']) ??
        asJsonMap(headerMap?['musicVisualHeaderRenderer']) ??
        asJsonMap(headerMap?['musicDetailHeaderRenderer']);

    final name = extractRunsText(header?['title']) ?? 'Artist';
    final description = extractRunsText(header?['description']);
    final thumbnails = extractThumbnails(
      header?['thumbnail'] ?? header?['foregroundThumbnail'],
    );

    // Subscriber / monthly-listener subtitle
    String? subtitle = extractRunsText(header?['monthlyListenerCount']);
    // Different YouTube Music clients nest this control in the header action bar.
    Map<String, dynamic>? subscription(Object? node) {
      if (node is Map) {
        final renderer = asJsonMap(node['subscribeButtonRenderer']);
        if (renderer != null) return renderer;
        return subscription(node.values);
      }
      if (node is Iterable) {
        for (final item in node) {
          final found = subscription(item);
          if (found != null) return found;
        }
      }
      return null;
    }

    final subBtn = subscription(headerMap);
    if (subtitle == null || subtitle.isEmpty) {
      subtitle =
          extractRunsText(subBtn?['longSubscriberCountText']) ??
          extractRunsText(subBtn?['subscriberCountText']) ??
          extractRunsText(header?['subtitle']);
    }

    String? extractPlaylistFromButton(Object? btnObj) {
      final btn = asJsonMap(btnObj);
      final renderer = asJsonMap(btn?['buttonRenderer']);
      final nav = asJsonMap(renderer?['navigationEndpoint']);
      final wp = asJsonMap(nav?['watchPlaylistEndpoint']);
      final w = asJsonMap(nav?['watchEndpoint']);
      return asNonEmptyString(wp?['playlistId']) ??
          asNonEmptyString(w?['playlistId']);
    }

    final shufflePlaylistId = extractPlaylistFromButton(header?['playButton']);
    final radioPlaylistId = extractPlaylistFromButton(
      header?['startRadioButton'],
    );

    // Extract sectionListRenderer contents (Top Songs + Albums / Singles / Videos / Related Artists)
    final contents = asJsonMap(json['contents']);
    final singleCol = asJsonMap(contents?['singleColumnBrowseResultsRenderer']);
    final tabs = asJsonList(singleCol?['tabs']);
    Map<String, dynamic>? sectionList = asJsonMap(
      contents?['sectionListRenderer'],
    );
    if (sectionList == null && tabs.isNotEmpty) {
      final firstTab = asJsonMap(asJsonMap(tabs.first)?['tabRenderer']);
      sectionList = asJsonMap(
        asJsonMap(firstTab?['content'])?['sectionListRenderer'],
      );
    }

    final topSongs = <Track>[];
    String? topSongsBrowseId;
    final shelves = <FeedRow>[];

    for (final rawSection in asJsonList(sectionList?['contents'])) {
      final section = asJsonMap(rawSection);
      if (section == null) continue;

      final songShelf = asJsonMap(section['musicShelfRenderer']);
      if (songShelf != null) {
        final title = extractRunsText(songShelf['title']) ?? 'Songs';
        final parsedItems = HomeAdapter.parseShelfItems(
          asJsonList(songShelf['contents']),
          shelfTitle: title,
        );
        final tracks = parsedItems
            .whereType<FeedTrack>()
            .map((f) => f.track)
            .toList(growable: false);
        if (tracks.isNotEmpty && topSongs.isEmpty) {
          topSongs.addAll(tracks);
          final bottomBrowse = asJsonMap(
            asJsonMap(songShelf['bottomEndpoint'])?['browseEndpoint'],
          );
          topSongsBrowseId = asNonEmptyString(bottomBrowse?['browseId']);
        } else if (parsedItems.isNotEmpty) {
          shelves.add(FeedRow(title: title, items: parsedItems));
        }
        continue;
      }

      final carousel = asJsonMap(section['musicCarouselShelfRenderer']);
      if (carousel != null) {
        final basicHeader = asJsonMap(
          asJsonMap(
            carousel['header'],
          )?['musicCarouselShelfBasicHeaderRenderer'],
        );
        final title = extractRunsText(basicHeader?['title']) ?? 'More';
        final items = HomeAdapter.parseShelfItems(
          asJsonList(carousel['contents']),
          shelfTitle: title,
        );
        if (items.isNotEmpty) {
          shelves.add(FeedRow(title: title, items: items));
        }
      }
    }

    return ArtistPage(
      subscribed: subBtn?['subscribed'] is bool
          ? subBtn!['subscribed'] as bool
          : null,
      channelId: asNonEmptyString(subBtn?['channelId']),
      browseId: browseId,
      name: name,
      subtitle: subtitle,
      description: description,
      thumbnails: thumbnails,
      topSongs: List.unmodifiable(topSongs),
      topSongsBrowseId: topSongsBrowseId,
      shelves: List.unmodifiable(shelves),
      shufflePlaylistId: shufflePlaylistId,
      radioPlaylistId: radioPlaylistId,
    );
  }

  /// Pure parser extracting sidebar/library playlists from `FEmusic_liked_playlists` or
  /// `FEmusic_library_landing` responses.
  static List<LibraryPlaylist> parseLibraryPlaylistsResponse(
    Map<String, dynamic> json,
  ) {
    final out = <LibraryPlaylist>[];
    final seen = <String>{};

    void addPlaylist(LibraryPlaylist pl) {
      if (pl.browseId.isEmpty || seen.contains(pl.browseId)) return;
      seen.add(pl.browseId);
      out.add(pl);
    }

    bool? detectMenuEditable(Map<String, dynamic> renderer) {
      final menu = asJsonMap(asJsonMap(renderer['menu'])?['menuRenderer']);
      final items = asJsonList(menu?['items']);
      if (items.isEmpty) return null;
      return _nodeIndicatesEditablePlaylist(items);
    }

    void inspectTwoRow(Map<String, dynamic> renderer) {
      final title = extractRunsText(renderer['title']);
      if (title == null) return;
      final nav = asJsonMap(renderer['navigationEndpoint']);
      final browse = asJsonMap(nav?['browseEndpoint']);
      final browseId = asNonEmptyString(browse?['browseId']);
      if (browseId == null) return; // skips "New playlist" creation card
      final pageType = extractMusicPageType(browse);
      final looksLikePlaylist =
          pageType == 'MUSIC_PAGE_TYPE_PLAYLIST' ||
          browseId.startsWith('VL') ||
          browseId == 'LM';
      if (!looksLikePlaylist) return;
      final subtitle = extractRunsText(renderer['subtitle']) ?? '';
      final thumbnails = extractThumbnails(renderer['thumbnailRenderer']);
      final isPinned = browseId == 'VLLM' || browseId == 'LM';
      addPlaylist(
        LibraryPlaylist(
          browseId: browseId,
          title: title,
          subtitle: subtitle,
          thumbnails: thumbnails,
          isPinned: isPinned,
          isEditable: detectMenuEditable(renderer),
        ),
      );
    }

    void inspectResponsive(Map<String, dynamic> renderer) {
      final nav = asJsonMap(renderer['navigationEndpoint']);
      final browse = asJsonMap(nav?['browseEndpoint']);
      final browseId = asNonEmptyString(browse?['browseId']);
      if (browseId == null) return;
      final pageType = extractMusicPageType(browse);
      final looksLikePlaylist =
          pageType == 'MUSIC_PAGE_TYPE_PLAYLIST' ||
          browseId.startsWith('VL') ||
          browseId == 'LM';
      if (!looksLikePlaylist) return;

      final flexCols = asJsonList(renderer['flexColumns']);
      if (flexCols.isEmpty) return;
      final col0 = asJsonMap(
        asJsonMap(flexCols[0])?['musicResponsiveListItemFlexColumnRenderer'],
      );
      final title = extractRunsText(col0?['text']);
      if (title == null) return;
      String subtitle = '';
      if (flexCols.length > 1) {
        final col1 = asJsonMap(
          asJsonMap(flexCols[1])?['musicResponsiveListItemFlexColumnRenderer'],
        );
        subtitle = extractRunsText(col1?['text']) ?? '';
      }
      final thumbnails = extractThumbnails(renderer['thumbnail']);
      final isPinned = browseId == 'VLLM' || browseId == 'LM';
      addPlaylist(
        LibraryPlaylist(
          browseId: browseId,
          title: title,
          subtitle: subtitle,
          thumbnails: thumbnails,
          isPinned: isPinned,
          isEditable: detectMenuEditable(renderer),
        ),
      );
    }

    void walkNodes(List<dynamic> nodes) {
      for (final raw in nodes) {
        final map = asJsonMap(raw);
        if (map == null) continue;

        final twoRow = asJsonMap(map['musicTwoRowItemRenderer']);
        if (twoRow != null) {
          inspectTwoRow(twoRow);
          continue;
        }
        final responsive = asJsonMap(map['musicResponsiveListItemRenderer']);
        if (responsive != null) {
          inspectResponsive(responsive);
          continue;
        }
        final grid = asJsonMap(map['gridRenderer']);
        if (grid != null) {
          walkNodes(asJsonList(grid['items']));
          continue;
        }
        final carousel = asJsonMap(map['musicCarouselShelfRenderer']);
        if (carousel != null) {
          walkNodes(asJsonList(carousel['contents']));
          continue;
        }
        final shelf = asJsonMap(map['musicShelfRenderer']);
        if (shelf != null) {
          walkNodes(asJsonList(shelf['contents']));
          continue;
        }
        final itemSection = asJsonMap(map['itemSectionRenderer']);
        if (itemSection != null) {
          walkNodes(asJsonList(itemSection['contents']));
          continue;
        }
      }
    }

    final contents = asJsonMap(json['contents']);
    final singleCol = asJsonMap(contents?['singleColumnBrowseResultsRenderer']);
    for (final rawTab in asJsonList(singleCol?['tabs'])) {
      final tabRenderer = asJsonMap(asJsonMap(rawTab)?['tabRenderer']);
      final tabContent = asJsonMap(tabRenderer?['content']);
      final sectionList = asJsonMap(tabContent?['sectionListRenderer']);
      if (sectionList != null) {
        walkNodes(asJsonList(sectionList['contents']));
      }
    }

    // Keep Liked Music (VLLM / LM) pinned at the top just like YT Music.
    out.sort((a, b) {
      if (a.isPinned != b.isPinned) {
        return a.isPinned ? -1 : 1;
      }
      return 0;
    });
    return List<LibraryPlaylist>.unmodifiable(out);
  }

  /// Resolves a YouTube / YouTube Music playlist ID (`PL...`, `OLAK...`, `RD...`, `LM`, or `VL...`).
  Future<RadioPage> fetchPlaylist(String playlistId) async {
    final clean = playlistId.trim();
    if (clean.isEmpty) {
      return const RadioPage(tracks: []);
    }

    if (clean.startsWith('MP') || clean.startsWith('FE')) {
      final browseJson = await _client.post('browse', {'browseId': clean});
      return parsePlaylistBrowseResponse(browseJson);
    }
    final isBrowsePreferred =
        clean == 'VLLM' || clean == 'LM' || clean.startsWith('VL');
    if (isBrowsePreferred) {
      final browseId = clean.startsWith('VL') ? clean : 'VL$clean';
      try {
        final browseJson = await _client.post('browse', {'browseId': browseId});
        final browsePage = parsePlaylistBrowseResponse(browseJson);
        if (browsePage.tracks.isNotEmpty ||
            browsePage.playlistDescription != null ||
            browsePage.playlistPrivacy != null ||
            browsePage.isEditablePlaylist != null) {
          return browsePage;
        }
      } catch (_) {
        // Fall through to `next`.
      }
    }

    try {
      final nextJson = await _client.post('next', {
        'playlistId': clean.startsWith('VL') ? clean.substring(2) : clean,
        'isAudioOnly': true,
      });
      final nextPage = RadioAdapter.parseRadioResponse(nextJson);
      if (nextPage.tracks.isNotEmpty) {
        return nextPage;
      }
    } catch (_) {
      // Fall through to VL<playlistId> browse endpoint.
    }

    final browseId = clean.startsWith('VL') ? clean : 'VL$clean';
    final browseJson = await _client.post('browse', {'browseId': browseId});
    return parsePlaylistBrowseResponse(browseJson);
  }

  /// Fetches the user's YouTube Music Liked Music playlist (`VLLM`) following up to
  /// [maxPages] continuation pages (~500–1000 recent liked tracks).
  ///
  /// Best-effort: returns an empty list when anonymous or on network failure.
  Future<List<Track>> fetchLikedMusicTracks({int maxPages = 5}) async {
    if (!_client.auth.status.isAuthenticated || maxPages <= 0) {
      return const [];
    }
    final collected = <Track>[];
    final seen = <String>{};
    try {
      final firstJson = await _client.post('browse', {'browseId': 'VLLM'});
      var page = parsePlaylistBrowseResponse(firstJson);
      for (final track in page.tracks) {
        if (seen.add(track.videoId)) {
          collected.add(track);
        }
      }
      var pagesFetched = 1;
      var token = page.continuation;
      while (token != null && token.isNotEmpty && pagesFetched < maxPages) {
        final contJson = await _client.post(
          'browse',
          {'continuation': token},
          queryParams: {'ctoken': token, 'continuation': token, 'type': 'next'},
        );
        page = parsePlaylistBrowseResponse(contJson);
        for (final track in page.tracks) {
          if (seen.add(track.videoId)) {
            collected.add(track);
          }
        }
        pagesFetched++;
        token = page.continuation;
      }
    } catch (_) {
      // Return whatever pages succeeded before failure; never block startup/playback.
    }
    return List<Track>.unmodifiable(collected);
  }

  /// Pure parser for `browse` (`VL<playlistId>`, `MPREb_...` albums, etc.) pages.
  static RadioPage parsePlaylistBrowseResponse(Map<String, dynamic> json) {
    final tracks = <Track>[];
    String? continuation;
    List<Thumbnail> headerThumbnails = const [];
    List<ArtistRef> headerArtists = const [];
    String? headerTitle;
    String? playlistDescription;
    String? playlistPrivacy;
    bool? isEditablePlaylist;

    void inspectHeader(Map<String, dynamic> header) {
      headerTitle ??= extractRunsText(header['title']);
      final description = asJsonMap(header['description']);
      final shelf = asJsonMap(description?['musicDescriptionShelfRenderer']);
      playlistDescription ??= extractRunsText(
        shelf?['description'] ?? description,
      );
      final editHeader = asJsonMap(header['editHeader']);
      final editRenderer = asJsonMap(
        editHeader?['musicPlaylistEditHeaderRenderer'],
      );
      playlistPrivacy ??=
          _normalizePrivacyStatus(editRenderer?['privacy']) ??
          _normalizePrivacyStatus(header['privacy']) ??
          _normalizePrivacyStatus(header['privacyStatus']);
      if (headerThumbnails.isEmpty) {
        headerThumbnails = extractThumbnails(
          header['thumbnail'] ?? header['foregroundThumbnail'],
        );
      }
      if (headerArtists.isEmpty) {
        final strapline = parseBylineRuns(header['straplineTextOne']);
        if (strapline.artists.isNotEmpty) {
          headerArtists = strapline.artists;
        } else {
          final sub = parseBylineRuns(header['subtitle']);
          if (sub.artists.isNotEmpty) {
            headerArtists = sub.artists;
          }
        }
      }
    }

    Track enrichTrack(Track track) {
      final needsThumb =
          track.thumbnails.isEmpty && headerThumbnails.isNotEmpty;
      final needsArtists = track.artists.isEmpty && headerArtists.isNotEmpty;
      final needsAlbum =
          track.album == null && headerTitle != null && headerTitle!.isNotEmpty;
      if (!needsThumb && !needsArtists && !needsAlbum) {
        return track;
      }
      return Track(
        videoId: track.videoId,
        setVideoId: track.setVideoId,
        title: track.title,
        artists: needsArtists ? headerArtists : track.artists,
        album: needsAlbum ? AlbumRef(name: headerTitle!) : track.album,
        duration: track.duration,
        thumbnails: needsThumb ? headerThumbnails : track.thumbnails,
        explicit: track.explicit,
        videoType: track.videoType,
        itagHint: track.itagHint,
        likeStatus: track.likeStatus,
        pairedVideoId: track.pairedVideoId,
        isVideo: track.isVideo,
        subtitle: track.subtitle,
      );
    }

    final topHeader = asJsonMap(json['header']);
    final detailHeader =
        asJsonMap(topHeader?['musicDetailHeaderRenderer']) ??
        asJsonMap(topHeader?['musicResponsiveHeaderRenderer']) ??
        asJsonMap(topHeader?['musicEditablePlaylistDetailHeaderRenderer']);
    if (topHeader?['musicEditablePlaylistDetailHeaderRenderer'] != null ||
        (detailHeader != null &&
            _nodeIndicatesEditablePlaylist(detailHeader))) {
      isEditablePlaylist = true;
    } else if (topHeader?['musicDetailHeaderRenderer'] != null ||
        topHeader?['musicResponsiveHeaderRenderer'] != null) {
      isEditablePlaylist ??= false;
    }
    if (detailHeader != null) {
      inspectHeader(detailHeader);
      final innerHeader = asJsonMap(detailHeader['header']);
      final innerResponsive =
          asJsonMap(innerHeader?['musicResponsiveHeaderRenderer']) ??
          asJsonMap(innerHeader?['musicDetailHeaderRenderer']);
      if (innerResponsive != null) {
        inspectHeader(innerResponsive);
      }
    }

    void walkShelfContents(List<dynamic> contents) {
      for (final raw in contents) {
        final map = asJsonMap(raw);
        if (map == null) continue;

        final responsiveHeader = asJsonMap(
          map['musicResponsiveHeaderRenderer'],
        );
        if (responsiveHeader != null) {
          if (_nodeIndicatesEditablePlaylist(responsiveHeader)) {
            isEditablePlaylist = true;
          } else {
            isEditablePlaylist ??= false;
          }
          inspectHeader(responsiveHeader);
          continue;
        }

        final editableHeader = asJsonMap(
          map['musicEditablePlaylistDetailHeaderRenderer'],
        );
        if (editableHeader != null) {
          isEditablePlaylist = true;
          inspectHeader(editableHeader);
          final inner = asJsonMap(editableHeader['header']);
          final innerResp =
              asJsonMap(inner?['musicResponsiveHeaderRenderer']) ??
              asJsonMap(inner?['musicDetailHeaderRenderer']);
          if (innerResp != null) inspectHeader(innerResp);
          continue;
        }

        final responsive = asJsonMap(map['musicResponsiveListItemRenderer']);
        if (responsive != null) {
          final track = extractTrackFromResponsiveListItem(responsive);
          if (track != null) {
            tracks.add(track);
          }
          continue;
        }

        final twoRow = asJsonMap(map['musicTwoRowItemRenderer']);
        if (twoRow != null) {
          final parsed = HomeAdapter.parseTwoRowItem(twoRow);
          if (parsed is FeedTrack) {
            tracks.add(parsed.track);
          }
          continue;
        }

        final playlistShelf = asJsonMap(map['musicPlaylistShelfRenderer']);
        if (playlistShelf != null) {
          continuation ??= extractContinuationToken(
            playlistShelf['continuations'],
          );
          walkShelfContents(asJsonList(playlistShelf['contents']));
          continue;
        }

        final musicShelf = asJsonMap(map['musicShelfRenderer']);
        if (musicShelf != null) {
          continuation ??= extractContinuationToken(
            musicShelf['continuations'],
          );
          walkShelfContents(asJsonList(musicShelf['contents']));
          continue;
        }

        final carousel = asJsonMap(map['musicCarouselShelfRenderer']);
        if (carousel != null) {
          walkShelfContents(asJsonList(carousel['contents']));
          continue;
        }

        final grid = asJsonMap(map['gridRenderer']);
        if (grid != null) {
          walkShelfContents(asJsonList(grid['items']));
          continue;
        }

        final itemSection = asJsonMap(map['itemSectionRenderer']);
        if (itemSection != null) {
          walkShelfContents(asJsonList(itemSection['contents']));
          continue;
        }
      }
    }

    final contContents = asJsonMap(json['continuationContents']);
    if (contContents != null) {
      for (final key in const [
        'musicPlaylistShelfContinuation',
        'musicShelfContinuation',
        'sectionListContinuation',
      ]) {
        final shelfCont = asJsonMap(contContents[key]);
        if (shelfCont != null) {
          continuation ??= extractContinuationToken(shelfCont['continuations']);
          walkShelfContents(asJsonList(shelfCont['contents']));
        }
      }
    }

    final contents = asJsonMap(json['contents']);
    final singleCol = asJsonMap(contents?['singleColumnBrowseResultsRenderer']);
    for (final rawTab in asJsonList(singleCol?['tabs'])) {
      final tabRenderer = asJsonMap(asJsonMap(rawTab)?['tabRenderer']);
      final tabContent = asJsonMap(tabRenderer?['content']);
      final sectionList = asJsonMap(tabContent?['sectionListRenderer']);
      if (sectionList != null) {
        walkShelfContents(asJsonList(sectionList['contents']));
      }
    }

    // Walk tabs before secondaryContents so album/playlist header metadata
    // (artwork & primary artist) is collected before enriching track rows.
    final twoCol = asJsonMap(contents?['twoColumnBrowseResultsRenderer']);
    for (final rawTab in asJsonList(twoCol?['tabs'])) {
      final tabRenderer = asJsonMap(asJsonMap(rawTab)?['tabRenderer']);
      final tabContent = asJsonMap(tabRenderer?['content']);
      final sectionList = asJsonMap(tabContent?['sectionListRenderer']);
      if (sectionList != null) {
        walkShelfContents(asJsonList(sectionList['contents']));
      }
    }
    final secondary = asJsonMap(twoCol?['secondaryContents']);
    final secondarySection = asJsonMap(secondary?['sectionListRenderer']);
    if (secondarySection != null) {
      walkShelfContents(asJsonList(secondarySection['contents']));
    }

    return RadioPage(
      tracks: List.unmodifiable(tracks.map(enrichTrack)),
      playlistDescription: playlistDescription,
      playlistPrivacy: playlistPrivacy,
      isEditablePlaylist: isEditablePlaylist,
      continuation: continuation,
    );
  }
}

Track? extractTrackFromResponsiveListItem(Map<String, dynamic> renderer) {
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
  if (videoId == null) {
    return null;
  }

  final secondCol = flexColumns.length > 1
      ? asJsonMap(
          asJsonMap(
            flexColumns[1],
          )?['musicResponsiveListItemFlexColumnRenderer'],
        )
      : null;
  final byline = parseBylineRuns(secondCol?['text']);

  var duration = byline.duration;
  if (duration == Duration.zero) {
    for (final fixed in asJsonList(renderer['fixedColumns'])) {
      final fixedRenderer = asJsonMap(
        asJsonMap(fixed)?['musicResponsiveListItemFixedColumnRenderer'],
      );
      final parsed = parseDurationText(extractRunsText(fixedRenderer?['text']));
      if (parsed > Duration.zero) {
        duration = parsed;
        break;
      }
    }
  }

  return Track(
    videoId: videoId,
    setVideoId: asNonEmptyString(
      playlistItemData?['playlistSetVideoId'] ??
          playlistItemData?['setVideoId'] ??
          watchEndpoint?['playlistSetVideoId'],
    ),
    title: title,
    artists: byline.artists,
    album: byline.album,
    duration: duration,
    thumbnails: thumbnails,
    explicit: hasExplicitBadge(renderer['badges']),
    videoType: extractMusicVideoType(watchEndpoint),
    likeStatus: extractLikeStatus(renderer),
  );
}

/// Defensively extracts YouTube Music `LIKE` / `DISLIKE` / `INDIFFERENT` status
/// from a track renderer (or its `menu.menuRenderer` like button).
TrackRating? extractLikeStatus(Map<String, dynamic> renderer) {
  TrackRating? parseRaw(String? raw) {
    return switch (raw?.trim().toUpperCase()) {
      'LIKE' => TrackRating.liked,
      'DISLIKE' => TrackRating.disliked,
      'INDIFFERENT' => TrackRating.none,
      _ => null,
    };
  }

  final direct = parseRaw(asNonEmptyString(renderer['likeStatus']));
  if (direct != null) return direct;

  final menu = asJsonMap(asJsonMap(renderer['menu'])?['menuRenderer']);
  if (menu != null) {
    for (final rawBtn in asJsonList(menu['topLevelButtons'])) {
      final likeBtn = asJsonMap(asJsonMap(rawBtn)?['likeButtonRenderer']);
      final status = parseRaw(asNonEmptyString(likeBtn?['likeStatus']));
      if (status != null) return status;
    }
  }
  return null;
}

Map<String, dynamic>? asJsonMap(Object? value) {
  if (value is Map<String, dynamic>) {
    return value;
  }
  if (value is Map) {
    return Map<String, dynamic>.from(value);
  }
  return null;
}

List<dynamic> asJsonList(Object? value) {
  return value is List ? value : const [];
}

String? asNonEmptyString(Object? value) {
  if (value is String) {
    final trimmed = value.trim();
    if (trimmed.isNotEmpty) {
      return trimmed;
    }
  }
  return null;
}

int? asIntValue(Object? value) {
  if (value is int) return value;
  if (value is num) return value.toInt();
  if (value is String) return int.tryParse(value.trim());
  return null;
}

double? asDoubleValue(Object? value) {
  if (value is double) return value;
  if (value is num) return value.toDouble();
  if (value is String) return double.tryParse(value.trim());
  return null;
}

/// Concatenates `runs[].text` or falls back to `simpleText`.
String? extractRunsText(Object? textObject) {
  final map = asJsonMap(textObject);
  if (map == null) {
    return asNonEmptyString(textObject);
  }
  final simple = asNonEmptyString(map['simpleText']);
  if (simple != null) {
    return simple;
  }
  final runs = asJsonList(map['runs']);
  if (runs.isEmpty) {
    return null;
  }
  final buffer = StringBuffer();
  for (final run in runs) {
    final runMap = asJsonMap(run);
    final text = runMap?['text'];
    if (text is String) {
      buffer.write(text);
    }
  }
  final joined = buffer.toString().trim();
  return joined.isEmpty ? null : joined;
}

List<Thumbnail> extractThumbnails(Object? container) {
  final map = asJsonMap(container);
  if (map == null) {
    return const [];
  }

  List<dynamic> rawList = asJsonList(map['thumbnails']);
  if (rawList.isEmpty) {
    final innerThumb = asJsonMap(map['thumbnail']);
    rawList = asJsonList(innerThumb?['thumbnails']);
  }
  if (rawList.isEmpty) {
    final musicThumb = asJsonMap(map['musicThumbnailRenderer']);
    final innerThumb = asJsonMap(musicThumb?['thumbnail']);
    rawList = asJsonList(innerThumb?['thumbnails']);
  }

  final out = <Thumbnail>[];
  for (final entry in rawList) {
    final item = asJsonMap(entry);
    final url = asNonEmptyString(item?['url']);
    if (url == null) continue;
    out.add(
      Thumbnail(
        url: url,
        width: asIntValue(item?['width']) ?? 0,
        height: asIntValue(item?['height']) ?? 0,
      ),
    );
  }
  return List.unmodifiable(out);
}

/// Parses duration strings like `3:45` or `1:02:03` into a [Duration].
Duration parseDurationText(String? text) {
  if (text == null) {
    return Duration.zero;
  }
  final trimmed = text.trim();
  if (trimmed.isEmpty || !trimmed.contains(':')) {
    return Duration.zero;
  }
  final parts = trimmed.split(':');
  if (parts.length < 2 || parts.length > 3) {
    return Duration.zero;
  }
  final nums = <int>[];
  for (final p in parts) {
    final parsed = int.tryParse(p.trim());
    if (parsed == null || parsed < 0) {
      return Duration.zero;
    }
    nums.add(parsed);
  }
  if (nums.length == 2) {
    return Duration(minutes: nums[0], seconds: nums[1]);
  }
  return Duration(hours: nums[0], minutes: nums[1], seconds: nums[2]);
}

/// Extracts the first next-page continuation token from a `continuations` array.
///
/// Deliberately ignores `reloadContinuationData`, which YouTube Music uses for
/// live chip/view refreshes rather than next-page pagination.
String? extractContinuationToken(Object? continuations) {
  for (final entry in asJsonList(continuations)) {
    final map = asJsonMap(entry);
    if (map == null) continue;
    for (final key in const [
      'nextContinuationData',
      'nextRadioContinuationData',
    ]) {
      final data = asJsonMap(map[key]);
      final token = asNonEmptyString(data?['continuation']);
      if (token != null) {
        return token;
      }
    }
  }
  return null;
}

/// Extracts the first pagination token from a `continuationItemRenderer` entry
/// inside a `contents` / `items` / `continuationItems` array.
String? extractContinuationItemToken(Object? contents) {
  for (final entry in asJsonList(contents)) {
    final item = asJsonMap(asJsonMap(entry)?['continuationItemRenderer']);
    if (item == null) continue;
    final endpoint = asJsonMap(item['continuationEndpoint']);
    final token = asNonEmptyString(
      asJsonMap(endpoint?['continuationCommand'])?['token'],
    );
    if (token != null) return token;

    final btn = asJsonMap(asJsonMap(item['button'])?['buttonRenderer']);
    final btnCmd =
        asJsonMap(btn?['command']) ?? asJsonMap(btn?['navigationEndpoint']);
    final btnToken = asNonEmptyString(
      asJsonMap(btnCmd?['continuationCommand'])?['token'],
    );
    if (btnToken != null) return btnToken;
  }
  return null;
}

bool hasExplicitBadge(Object? badges) {
  for (final entry in asJsonList(badges)) {
    final map = asJsonMap(entry);
    final badge = asJsonMap(map?['musicInlineBadgeRenderer']);
    final iconType = asNonEmptyString(asJsonMap(badge?['icon'])?['iconType']);
    if (iconType == 'MUSIC_EXPLICIT_BADGE') {
      return true;
    }
  }
  return false;
}

String? extractMusicPageType(Map<String, dynamic>? browseEndpoint) {
  if (browseEndpoint == null) {
    return null;
  }
  final configs = asJsonMap(
    browseEndpoint['browseEndpointContextSupportedConfigs'],
  );
  final musicConfig = asJsonMap(configs?['browseEndpointContextMusicConfig']);
  return asNonEmptyString(musicConfig?['pageType']);
}

String? extractMusicVideoType(Map<String, dynamic>? watchEndpoint) {
  if (watchEndpoint == null) {
    return null;
  }
  final configs = asJsonMap(
    watchEndpoint['watchEndpointMusicSupportedConfigs'],
  );
  final musicConfig = asJsonMap(configs?['watchEndpointMusicConfig']);
  return asNonEmptyString(musicConfig?['musicVideoType']);
}

final class BylineMetadata {
  const BylineMetadata({
    required this.artists,
    this.album,
    this.year,
    this.duration = Duration.zero,
  });

  final List<ArtistRef> artists;
  final AlbumRef? album;
  final int? year;
  final Duration duration;
}

/// Extracts artists, album, year, and duration defensively from YouTube Music `runs`.
BylineMetadata parseBylineRuns(Object? textObject) {
  final map = asJsonMap(textObject);
  final runs = asJsonList(map?['runs']);
  if (runs.isEmpty) {
    return const BylineMetadata(artists: []);
  }

  final artists = <ArtistRef>[];
  final fallbackPlainTexts = <String>[];
  String? albumId;
  String? albumName;
  int? year;
  var duration = Duration.zero;

  for (final entry in runs) {
    final run = asJsonMap(entry);
    final text = asNonEmptyString(run?['text']);
    if (text == null || _isSeparatorText(text)) {
      continue;
    }

    final nav = asJsonMap(run?['navigationEndpoint']);
    final browse = asJsonMap(nav?['browseEndpoint']);
    final browseId = asNonEmptyString(browse?['browseId']);
    final pageType = extractMusicPageType(browse);

    if (pageType == 'MUSIC_PAGE_TYPE_ARTIST' ||
        pageType == 'MUSIC_PAGE_TYPE_USER_CHANNEL' ||
        (browseId != null &&
            (browseId.startsWith('UC') || browseId.startsWith('MPLA')))) {
      artists.add(ArtistRef(id: browseId, name: text));
      continue;
    }

    if (pageType == 'MUSIC_PAGE_TYPE_ALBUM' ||
        (browseId != null && browseId.startsWith('MPREb'))) {
      albumId = browseId;
      albumName = text;
      continue;
    }

    if (RegExp(r'^\d{4}$').hasMatch(text)) {
      year = int.tryParse(text);
      continue;
    }

    if (RegExp(r'^\d{1,2}:\d{2}(?::\d{2})?$').hasMatch(text)) {
      duration = parseDurationText(text);
      continue;
    }

    if (_isMetadataNoise(text)) {
      continue;
    }

    fallbackPlainTexts.add(text);
  }

  if (artists.isEmpty && fallbackPlainTexts.isNotEmpty) {
    artists.add(ArtistRef(name: fallbackPlainTexts.first));
  }

  final album = albumName != null
      ? AlbumRef(id: albumId, name: albumName, year: year)
      : null;

  return BylineMetadata(
    artists: List.unmodifiable(artists),
    album: album,
    year: year,
    duration: duration,
  );
}

bool _isSeparatorText(String text) {
  return text == '•' || text == ',' || text == '&' || text == '·';
}

bool _isMetadataNoise(String text) {
  final lower = text.toLowerCase();
  return lower == 'song' ||
      lower == 'video' ||
      lower == 'music video' ||
      lower == 'album' ||
      lower == 'single' ||
      lower == 'ep' ||
      lower == 'playlist' ||
      lower == 'artist' ||
      lower.endsWith(' plays') ||
      lower.endsWith(' views') ||
      lower.endsWith(' listeners') ||
      lower.endsWith(' subscribers');
}
