/// Immutable InnerTube domain models (`CONTRACTS.md` §2).
///
/// Ownership: `lib/core/innertube/models/`. Pure Dart, no Flutter or I/O imports.
library;

bool _mapEquals<K, V>(Map<K, V> a, Map<K, V> b) {
  if (identical(a, b)) return true;
  if (a.length != b.length) return false;
  for (final entry in a.entries) {
    if (!b.containsKey(entry.key) || b[entry.key] != entry.value) return false;
  }
  return true;
}

bool _listEquals<T>(List<T> a, List<T> b) {
  if (identical(a, b)) return true;
  if (a.length != b.length) return false;
  for (var i = 0; i < a.length; i++) {
    if (a[i] != b[i]) return false;
  }
  return true;
}

final class ArtistRef {
  const ArtistRef({this.id, required this.name});

  final String? id;
  final String name;

  @override
  bool operator ==(Object other) =>
      other is ArtistRef && other.id == id && other.name == name;

  @override
  int get hashCode => Object.hash(id, name);

  @override
  String toString() => 'ArtistRef(id: $id, name: $name)';
}

final class AlbumRef {
  const AlbumRef({this.id, required this.name, this.year});

  final String? id;
  final String name;
  final int? year;

  @override
  bool operator ==(Object other) =>
      other is AlbumRef &&
      other.id == id &&
      other.name == name &&
      other.year == year;

  @override
  int get hashCode => Object.hash(id, name, year);

  @override
  String toString() => 'AlbumRef(id: $id, name: $name, year: $year)';
}

final class Thumbnail {
  const Thumbnail({
    required this.url,
    required this.width,
    required this.height,
  });

  final String url;
  final int width;
  final int height;

  @override
  bool operator ==(Object other) =>
      other is Thumbnail &&
      other.url == url &&
      other.width == width &&
      other.height == height;

  @override
  int get hashCode => Object.hash(url, width, height);

  @override
  String toString() => 'Thumbnail(${width}x$height, $url)';
}

final class Track {
  const Track({
    required this.videoId,
    this.setVideoId,
    required this.title,
    this.artists = const [],
    this.album,
    this.duration = Duration.zero,
    this.thumbnails = const [],
    this.explicit = false,
    this.videoType,
    this.itagHint,
    this.likeStatus,
    this.pairedVideoId,
    this.isVideo = false,
    this.subtitle,
  });

  final String videoId;
  final String? setVideoId;
  final String title;
  final List<ArtistRef> artists;
  final AlbumRef? album;
  final Duration duration;
  final List<Thumbnail> thumbnails;
  final bool explicit;
  final String? videoType;
  final int? itagHint;
  final TrackRating? likeStatus;
  final String? pairedVideoId;
  final bool isVideo;
  final String? subtitle;

  /// True when explicitly flagged as a video, has an OMV/UGC music video type,
  /// or carries a widescreen thumbnail (`width / height >= 1.25`).
  bool get isWidescreenVideo {
    if (isVideo) return true;
    if (videoType == 'MUSIC_VIDEO_TYPE_OMV' ||
        videoType == 'MUSIC_VIDEO_TYPE_UGC') {
      return true;
    }
    for (final t in thumbnails) {
      if (t.height > 0 && (t.width / t.height) >= 1.25) {
        return true;
      }
    }
    return false;
  }

  String get artistLabel => artists.isEmpty
      ? 'Unknown artist'
      : artists.map((a) => a.name).join(', ');

  @override
  bool operator ==(Object other) =>
      other is Track &&
      other.videoId == videoId &&
      other.title == title &&
      _listEquals(other.artists, artists) &&
      other.album == album &&
      other.duration == duration &&
      _listEquals(other.thumbnails, thumbnails) &&
      other.explicit == explicit &&
      other.videoType == videoType &&
      other.itagHint == itagHint;

  @override
  int get hashCode => Object.hash(
    videoId,
    title,
    Object.hashAll(artists),
    album,
    duration,
    Object.hashAll(thumbnails),
    explicit,
    videoType,
    itagHint,
  );

  @override
  String toString() => 'Track(videoId: $videoId, title: $title)';
}

final class AudioFormat {
  const AudioFormat({
    required this.itag,
    required this.mime,
    required this.codec,
    required this.bitrate,
    required this.sampleRate,
    required this.channels,
    required this.url,
    this.contentLength,
    this.loudnessDb,
  });

  final int itag;
  final String mime;
  final String codec;
  final int bitrate;
  final int sampleRate;
  final int channels;
  final String url;
  final int? contentLength;
  final double? loudnessDb;

  @override
  bool operator ==(Object other) =>
      other is AudioFormat &&
      other.itag == itag &&
      other.mime == mime &&
      other.codec == codec &&
      other.bitrate == bitrate &&
      other.sampleRate == sampleRate &&
      other.channels == channels &&
      other.url == url &&
      other.contentLength == contentLength &&
      other.loudnessDb == loudnessDb;

  @override
  int get hashCode => Object.hash(
    itag,
    mime,
    codec,
    bitrate,
    sampleRate,
    channels,
    url,
    contentLength,
    loudnessDb,
  );

  @override
  String toString() =>
      'AudioFormat(itag: $itag, codec: $codec, bitrate: $bitrate, sr: $sampleRate)';
}

final class LoudnessInfo {
  const LoudnessInfo({this.trackLoudnessDb, this.perFormatAvailable = false});

  final double? trackLoudnessDb;
  final bool perFormatAvailable;

  @override
  bool operator ==(Object other) =>
      other is LoudnessInfo &&
      other.trackLoudnessDb == trackLoudnessDb &&
      other.perFormatAvailable == perFormatAvailable;

  @override
  int get hashCode => Object.hash(trackLoudnessDb, perFormatAvailable);

  @override
  String toString() =>
      'LoudnessInfo(trackLoudnessDb: $trackLoudnessDb, perFormat: $perFormatAvailable)';
}

/// Extracted `playbackTracking` base URLs and session `cpn` captured at stream resolution
/// for Phase 2 `PlaybackReporter` (`watchtime_urls.dart`).
final class PlaybackTrackingInfo {
  const PlaybackTrackingInfo({
    required this.cpn,
    this.videostatsPlaybackUrl,
    this.videostatsWatchtimeUrl,
    this.videostatsDelayplayUrl,
    this.atrUrl,
    this.ptrackingUrl,
    this.authenticated = false,
  });

  final String cpn;
  final String? videostatsPlaybackUrl;
  final String? videostatsWatchtimeUrl;
  final String? videostatsDelayplayUrl;
  final String? atrUrl;
  final String? ptrackingUrl;

  /// True when these tracking URLs were issued by an authenticated `WEB_REMIX`
  /// `/player` response bound to the signed-in Google account (as opposed to an
  /// anonymous player fallback such as `VISIONOS`).
  final bool authenticated;

  bool get hasAnyUrl =>
      (videostatsPlaybackUrl?.isNotEmpty ?? false) ||
      (videostatsWatchtimeUrl?.isNotEmpty ?? false) ||
      (videostatsDelayplayUrl?.isNotEmpty ?? false) ||
      (atrUrl?.isNotEmpty ?? false) ||
      (ptrackingUrl?.isNotEmpty ?? false);

  @override
  bool operator ==(Object other) =>
      other is PlaybackTrackingInfo &&
      other.cpn == cpn &&
      other.videostatsPlaybackUrl == videostatsPlaybackUrl &&
      other.videostatsWatchtimeUrl == videostatsWatchtimeUrl &&
      other.videostatsDelayplayUrl == videostatsDelayplayUrl &&
      other.atrUrl == atrUrl &&
      other.ptrackingUrl == ptrackingUrl &&
      other.authenticated == authenticated;

  @override
  int get hashCode => Object.hash(
    cpn,
    videostatsPlaybackUrl,
    videostatsWatchtimeUrl,
    videostatsDelayplayUrl,
    atrUrl,
    ptrackingUrl,
    authenticated,
  );

  @override
  String toString() =>
      'PlaybackTrackingInfo(cpn: $cpn, hasPlayback: ${videostatsPlaybackUrl != null}, '
      'hasWatchtime: ${videostatsWatchtimeUrl != null}, auth: $authenticated)';
}

enum StreamOrigin { stream, cache, download }

final class StreamInfo {
  const StreamInfo({
    required this.videoId,
    required this.audioFormats,
    required this.loudness,
    required this.origin,
    required this.resolvedAt,
    this.expiresAt,
    this.playbackTracking,
    this.resolvedByClient,
    this.httpHeaders = const {},
    this.resolutionLogs = const [],
    this.videoStreamUrl,
    this.videoHttpHeaders = const {},
    this.videoProbePending = false,
  });

  final String videoId;
  final List<AudioFormat> audioFormats;
  final LoudnessInfo loudness;
  final StreamOrigin origin;
  final DateTime resolvedAt;
  final DateTime? expiresAt;
  final PlaybackTrackingInfo? playbackTracking;

  /// Name of the InnerTube `ClientIdentity` that produced this playable stream.
  final String? resolvedByClient;

  /// Exact HTTP headers (`User-Agent`, `Origin`, `Referer`) verified for opening this stream.
  final Map<String, String> httpHeaders;

  /// Diagnostic lines recorded during client fallback / reachability probing.
  final List<String> resolutionLogs;

  /// Optional video stream URL (MP4/WebM) for the `Song | Video` toggle.
  final String? videoStreamUrl;

  /// Exact HTTP headers for opening [videoStreamUrl].
  final Map<String, String> videoHttpHeaders;

  /// True when slow HLS video variant verification was deferred to the background
  /// so audio playback can start immediately without blocking.
  final bool videoProbePending;

  bool get hasVideo => videoStreamUrl != null && videoStreamUrl!.isNotEmpty;

  AudioFormat? get preferredFormat =>
      audioFormats.isEmpty ? null : audioFormats.first;

  StreamInfo copyWith({
    List<AudioFormat>? audioFormats,
    PlaybackTrackingInfo? playbackTracking,
    String? resolvedByClient,
    Map<String, String>? httpHeaders,
    List<String>? resolutionLogs,
    String? videoStreamUrl,
    Map<String, String>? videoHttpHeaders,
    bool clearVideoStream = false,
    bool? videoProbePending,
  }) {
    return StreamInfo(
      videoId: videoId,
      audioFormats: audioFormats ?? this.audioFormats,
      loudness: loudness,
      origin: origin,
      resolvedAt: resolvedAt,
      expiresAt: expiresAt,
      playbackTracking: playbackTracking ?? this.playbackTracking,
      resolvedByClient: resolvedByClient ?? this.resolvedByClient,
      httpHeaders: httpHeaders ?? this.httpHeaders,
      resolutionLogs: resolutionLogs ?? this.resolutionLogs,
      videoStreamUrl: clearVideoStream
          ? null
          : (videoStreamUrl ?? this.videoStreamUrl),
      videoHttpHeaders: clearVideoStream
          ? const {}
          : (videoHttpHeaders ?? this.videoHttpHeaders),
      videoProbePending: videoProbePending ?? this.videoProbePending,
    );
  }

  @override
  bool operator ==(Object other) =>
      other is StreamInfo &&
      other.videoId == videoId &&
      _listEquals(other.audioFormats, audioFormats) &&
      other.loudness == loudness &&
      other.origin == origin &&
      other.resolvedAt == resolvedAt &&
      other.expiresAt == expiresAt &&
      other.playbackTracking == playbackTracking &&
      other.resolvedByClient == resolvedByClient &&
      _mapEquals(other.httpHeaders, httpHeaders) &&
      _listEquals(other.resolutionLogs, resolutionLogs);

  @override
  int get hashCode => Object.hash(
    videoId,
    Object.hashAll(audioFormats),
    loudness,
    origin,
    resolvedAt,
    expiresAt,
    playbackTracking,
    resolvedByClient,
    Object.hashAllUnordered(
      httpHeaders.entries.map((e) => Object.hash(e.key, e.value)),
    ),
    Object.hashAll(resolutionLogs),
  );
}

final class FeedRow {
  const FeedRow({required this.title, required this.items});

  final String title;
  final List<FeedItem> items;

  @override
  bool operator ==(Object other) =>
      other is FeedRow &&
      other.title == title &&
      _listEquals(other.items, items);

  @override
  int get hashCode => Object.hash(title, Object.hashAll(items));
}

sealed class FeedItem {
  const FeedItem();

  bool get isVideo => false;
}

final class FeedTrack extends FeedItem {
  const FeedTrack({required this.track});

  final Track track;

  @override
  bool get isVideo => track.isWidescreenVideo;

  @override
  bool operator ==(Object other) => other is FeedTrack && other.track == track;

  @override
  int get hashCode => track.hashCode;
}

final class FeedAlbum extends FeedItem {
  const FeedAlbum({
    required this.browseId,
    required this.album,
    this.thumbnails = const [],
    this.subtitle,
    this.artistName,
    this.artistBrowseId,
  });

  final String browseId;
  final AlbumRef album;
  final List<Thumbnail> thumbnails;
  final String? subtitle;
  final String? artistName;
  final String? artistBrowseId;

  @override
  bool operator ==(Object other) =>
      other is FeedAlbum &&
      other.browseId == browseId &&
      other.album == album &&
      _listEquals(other.thumbnails, thumbnails);

  @override
  int get hashCode => Object.hash(browseId, album, Object.hashAll(thumbnails));
}

final class FeedArtist extends FeedItem {
  const FeedArtist({
    required this.browseId,
    required this.name,
    this.thumbnails = const [],
    this.subtitle,
  });

  final String browseId;
  final String name;
  final List<Thumbnail> thumbnails;
  final String? subtitle;

  @override
  bool operator ==(Object other) =>
      other is FeedArtist &&
      other.browseId == browseId &&
      other.name == name &&
      _listEquals(other.thumbnails, thumbnails);

  @override
  int get hashCode => Object.hash(browseId, name, Object.hashAll(thumbnails));
}

final class FeedPlaylist extends FeedItem {
  const FeedPlaylist({
    required this.browseId,
    required this.title,
    this.thumbnails = const [],
    this.seedVideoId,
    this.subtitle,
  });

  final String browseId;
  final String title;
  final List<Thumbnail> thumbnails;
  final String? seedVideoId;
  final String? subtitle;

  @override
  bool operator ==(Object other) =>
      other is FeedPlaylist &&
      other.browseId == browseId &&
      other.title == title &&
      _listEquals(other.thumbnails, thumbnails) &&
      other.seedVideoId == seedVideoId;

  @override
  int get hashCode =>
      Object.hash(browseId, title, Object.hashAll(thumbnails), seedVideoId);
}

final class HomeFeed {
  const HomeFeed({required this.rows, this.continuation});

  final List<FeedRow> rows;
  final String? continuation;

  @override
  bool operator ==(Object other) =>
      other is HomeFeed &&
      _listEquals(other.rows, rows) &&
      other.continuation == continuation;

  @override
  int get hashCode => Object.hash(Object.hashAll(rows), continuation);
}

enum SearchFilter { all, songs, videos, albums, artists, playlists }

final class SearchShelf {
  const SearchShelf({
    required this.title,
    required this.items,
    this.isVideoShelf = false,
    this.showAllParams,
    this.showAllFilter,
    this.continuation,
  });

  final String title;
  final List<FeedItem> items;
  final bool isVideoShelf;
  final String? showAllParams;
  final SearchFilter? showAllFilter;
  final String? continuation;

  @override
  bool operator ==(Object other) =>
      other is SearchShelf &&
      other.title == title &&
      other.isVideoShelf == isVideoShelf &&
      other.showAllParams == showAllParams &&
      other.showAllFilter == showAllFilter &&
      other.continuation == continuation &&
      _listEquals(other.items, items);

  @override
  int get hashCode => Object.hash(
    title,
    isVideoShelf,
    showAllParams,
    showAllFilter,
    continuation,
    Object.hashAll(items),
  );
}

final class SearchSuggestionRun {
  const SearchSuggestionRun({required this.text, this.bold = false});

  final String text;
  final bool bold;

  @override
  bool operator ==(Object other) =>
      other is SearchSuggestionRun && other.text == text && other.bold == bold;

  @override
  int get hashCode => Object.hash(text, bold);
}

final class SearchSuggestionItem {
  const SearchSuggestionItem({
    required this.query,
    this.runs = const [],
    this.isHistory = false,
    this.feedbackToken,
    this.entity,
  });

  final String query;
  final List<SearchSuggestionRun> runs;
  final bool isHistory;
  final String? feedbackToken;
  final FeedItem? entity;

  bool get isEntity => entity != null;
}

final class SearchSuggestionsResult {
  const SearchSuggestionsResult({required this.input, this.items = const []});

  final String input;
  final List<SearchSuggestionItem> items;
}

final class ArtistProfileCacheEntry {
  const ArtistProfileCacheEntry({
    required this.artistName,
    this.browseId,
    this.avatarUrl,
  });

  final String artistName;
  final String? browseId;
  final String? avatarUrl;

  Map<String, dynamic> toJson() => {
    'artistName': artistName,
    'browseId': browseId ?? '',
    'avatarUrl': avatarUrl ?? '',
  };

  factory ArtistProfileCacheEntry.fromJson(Map<String, dynamic> json) {
    final bid = json['browseId']?.toString().trim() ?? '';
    final av = json['avatarUrl']?.toString().trim() ?? '';
    return ArtistProfileCacheEntry(
      artistName: json['artistName']?.toString().trim() ?? '',
      browseId: bid.isEmpty ? null : bid,
      avatarUrl: av.isEmpty ? null : av,
    );
  }
}

final class ArtistPage {
  const ArtistPage({
    required this.browseId,
    required this.name,
    this.subscribed,
    this.channelId,
    this.subtitle,
    this.description,
    this.thumbnails = const [],
    this.topSongs = const [],
    this.topSongsBrowseId,
    this.shelves = const [],
    this.shufflePlaylistId,
    this.radioPlaylistId,
  });

  final bool? subscribed;
  final String? channelId;
  final String browseId;
  final String name;
  final String? subtitle;
  final String? description;
  final List<Thumbnail> thumbnails;
  final List<Track> topSongs;
  final String? topSongsBrowseId;
  final List<FeedRow> shelves;
  final String? shufflePlaylistId;
  final String? radioPlaylistId;
}

final class SearchSpellCorrection {
  const SearchSpellCorrection({
    required this.correctedQuery,
    this.originalQuery,
    this.showingResultsForLabel,
    this.searchInsteadForLabel,
    this.isDidYouMean = false,
  });

  final String correctedQuery;
  final String? originalQuery;
  final String? showingResultsForLabel;
  final String? searchInsteadForLabel;
  final bool isDidYouMean;

  @override
  bool operator ==(Object other) =>
      other is SearchSpellCorrection &&
      other.correctedQuery == correctedQuery &&
      other.originalQuery == originalQuery &&
      other.showingResultsForLabel == showingResultsForLabel &&
      other.searchInsteadForLabel == searchInsteadForLabel &&
      other.isDidYouMean == isDidYouMean;

  @override
  int get hashCode => Object.hash(
    correctedQuery,
    originalQuery,
    showingResultsForLabel,
    searchInsteadForLabel,
    isDidYouMean,
  );
}

final class SearchResults {
  const SearchResults({
    required this.query,
    required this.filter,
    this.topResult,
    this.topResultSubItems = const [],
    this.shelves = const [],
    this.spellCorrection,
    this.continuation,
  });

  final String query;
  final SearchFilter filter;
  final FeedItem? topResult;
  final List<FeedItem> topResultSubItems;
  final List<SearchShelf> shelves;
  final SearchSpellCorrection? spellCorrection;
  final String? continuation;

  bool get isEmpty =>
      topResult == null && topResultSubItems.isEmpty && shelves.isEmpty;

  @override
  bool operator ==(Object other) =>
      other is SearchResults &&
      other.query == query &&
      other.filter == filter &&
      other.topResult == topResult &&
      _listEquals(other.topResultSubItems, topResultSubItems) &&
      _listEquals(other.shelves, shelves) &&
      other.spellCorrection == spellCorrection &&
      other.continuation == continuation;

  @override
  int get hashCode => Object.hash(
    query,
    filter,
    topResult,
    Object.hashAll(topResultSubItems),
    Object.hashAll(shelves),
    spellCorrection,
    continuation,
  );
}

enum QueueOrigin { radio, home, search, link, download, resume, unknown }

final class QueueItem {
  const QueueItem({
    required this.track,
    required this.origin,
    this.isAutoplay = false,
  });

  final Track track;
  final QueueOrigin origin;
  final bool isAutoplay;

  QueueItem copyWith({Track? track, QueueOrigin? origin, bool? isAutoplay}) {
    return QueueItem(
      track: track ?? this.track,
      origin: origin ?? this.origin,
      isAutoplay: isAutoplay ?? this.isAutoplay,
    );
  }

  @override
  bool operator ==(Object other) =>
      other is QueueItem &&
      other.track == track &&
      other.origin == origin &&
      other.isAutoplay == isAutoplay;

  @override
  int get hashCode => Object.hash(track, origin, isAutoplay);
}

/// Filter chip returned inside `musicQueueRenderer.subHeaderChipCloud`
/// (e.g., `All`, `Deep cuts`, `Popular`, `Familiar songs`, `Discover`).
final class RadioMoodChip {
  const RadioMoodChip({
    required this.label,
    required this.playlistId,
    this.params,
    this.isSelected = false,
  });

  final String label;
  final String playlistId;
  final String? params;
  final bool isSelected;

  RadioMoodChip copyWith({bool? isSelected}) {
    return RadioMoodChip(
      label: label,
      playlistId: playlistId,
      params: params,
      isSelected: isSelected ?? this.isSelected,
    );
  }

  @override
  bool operator ==(Object other) =>
      other is RadioMoodChip &&
      other.label == label &&
      other.playlistId == playlistId &&
      other.params == params &&
      other.isSelected == isSelected;

  @override
  int get hashCode => Object.hash(label, playlistId, params, isSelected);
}

/// Page returned by `RadioAdapter` (`next` `RDAMVM<videoId>`, `params: wAEB`).
final class RadioPage {
  const RadioPage({
    required this.tracks,
    this.continuation,
    this.playlistDescription,
    this.playlistPrivacy,
    this.isEditablePlaylist,
    this.lyricsBrowseId,
    this.relatedBrowseId,
    this.chips = const [],
  });

  final List<Track> tracks;
  final String? continuation;
  final String? playlistDescription;
  final String? playlistPrivacy;
  final bool? isEditablePlaylist;
  final String? lyricsBrowseId;
  final String? relatedBrowseId;
  final List<RadioMoodChip> chips;

  @override
  bool operator ==(Object other) =>
      other is RadioPage &&
      _listEquals(other.tracks, tracks) &&
      other.continuation == continuation &&
      other.playlistDescription == playlistDescription &&
      other.playlistPrivacy == playlistPrivacy &&
      other.isEditablePlaylist == isEditablePlaylist &&
      other.lyricsBrowseId == lyricsBrowseId &&
      other.relatedBrowseId == relatedBrowseId &&
      _listEquals(other.chips, chips);

  @override
  int get hashCode => Object.hash(
    Object.hashAll(tracks),
    continuation,
    playlistDescription,
    playlistPrivacy,
    isEditablePlaylist,
    lyricsBrowseId,
    relatedBrowseId,
    Object.hashAll(chips),
  );
}

/// User or auto-generated playlist entry shown in the sidebar & Library (`FEmusic_liked_playlists`).
final class LibraryPlaylist {
  const LibraryPlaylist({
    required this.browseId,
    required this.title,
    this.subtitle = '',
    this.thumbnails = const [],
    this.isPinned = false,
    this.isEditable,
  });

  final String browseId;
  final String title;
  final String subtitle;
  final List<Thumbnail> thumbnails;
  final bool isPinned;

  /// Explicit editability parsed from InnerTube menu/header when available.
  final bool? isEditable;

  String get playlistId =>
      browseId.startsWith('VL') ? browseId.substring(2) : browseId;

  static final RegExp _autoSubtitleRe = RegExp(
    r'(?:^|[•·]\s*)(?:auto playlist|youtube music|youtube|episodes for later)(?:\s*[•·]|$)',
    caseSensitive: false,
  );

  static final RegExp _autoTitleRe = RegExp(
    r'\b(?:recap|supermix|discover mix|new release mix|replay mix|archive mix|cached songs|episodes for later|your episodes|liked music)\b',
    caseSensitive: false,
  );

  bool get _isSystemPlaylistId {
    if (isLikedMusic) return true;
    final pid = playlistId;
    if (pid.isEmpty) return true;
    return const [
      'MP',
      'FE',
      'RD',
      'OLAK',
      'WL',
      'LL',
      'SE',
      'SS',
      'LM',
    ].any(pid.startsWith);
  }

  bool get isAutoGenerated {
    if (_isSystemPlaylistId) return true;
    if (isEditable == true) return false;
    if (subtitle.trim().isNotEmpty && _autoSubtitleRe.hasMatch(subtitle)) {
      return true;
    }
    if (title.trim().isNotEmpty && _autoTitleRe.hasMatch(title)) {
      return true;
    }
    return false;
  }

  bool get canManage {
    if (_isSystemPlaylistId) return false;
    // Luna: lo de otra cuenta se edita en su plataforma, no aqui.
    if (browseId.startsWith('apple:') || browseId.startsWith('LUNA:')) {
      return false;
    }
    if (isEditable != null) return isEditable!;
    if (isAutoGenerated) return false;
    return playlistId.isNotEmpty;
  }

  bool get isLikedMusic =>
      browseId == 'VLLM' || browseId == 'LM' || playlistId == 'LM';

  LibraryPlaylist copyWith({
    String? title,
    String? subtitle,
    List<Thumbnail>? thumbnails,
    bool? isPinned,
    bool? isEditable,
  }) => LibraryPlaylist(
    browseId: browseId,
    title: title ?? this.title,
    subtitle: subtitle ?? this.subtitle,
    thumbnails: thumbnails ?? this.thumbnails,
    isPinned: isPinned ?? this.isPinned,
    isEditable: isEditable ?? this.isEditable,
  );

  @override
  bool operator ==(Object other) =>
      other is LibraryPlaylist &&
      other.browseId == browseId &&
      other.title == title &&
      other.subtitle == subtitle &&
      _listEquals(other.thumbnails, thumbnails) &&
      other.isPinned == isPinned &&
      other.isEditable == isEditable;

  @override
  int get hashCode => Object.hash(
    browseId,
    title,
    subtitle,
    Object.hashAll(thumbnails),
    isPinned,
    isEditable,
  );
}

/// User-pinned playlist or album persisted in `SqliteSettingsStore` for the left sidebar.
final class PinnedSidebarPlaylist {
  const PinnedSidebarPlaylist({
    required this.browseId,
    required this.title,
    this.subtitle = '',
    this.thumbnailUrl,
    this.pinnedAtMs = 0,
  });

  final String browseId;
  final String title;
  final String subtitle;
  final String? thumbnailUrl;
  final int pinnedAtMs;

  String get playlistId =>
      browseId.startsWith('VL') ? browseId.substring(2) : browseId;

  LibraryPlaylist toLibraryPlaylist() {
    return LibraryPlaylist(
      browseId: browseId,
      title: title,
      subtitle: subtitle,
      thumbnails: thumbnailUrl != null && thumbnailUrl!.isNotEmpty
          ? [Thumbnail(url: thumbnailUrl!, width: 226, height: 226)]
          : const [],
      isPinned: true,
    );
  }

  Map<String, dynamic> toJson() => {
    'browseId': browseId,
    'title': title,
    'subtitle': subtitle,
    'thumbnailUrl': thumbnailUrl ?? '',
    'pinnedAtMs': pinnedAtMs,
  };

  factory PinnedSidebarPlaylist.fromJson(Map<String, dynamic> json) {
    final thumb = json['thumbnailUrl']?.toString().trim() ?? '';
    return PinnedSidebarPlaylist(
      browseId: json['browseId']?.toString().trim() ?? '',
      title: json['title']?.toString().trim() ?? '',
      subtitle: json['subtitle']?.toString().trim() ?? '',
      thumbnailUrl: thumb.isEmpty ? null : thumb,
      pinnedAtMs: (json['pinnedAtMs'] as num?)?.toInt() ?? 0,
    );
  }

  @override
  bool operator ==(Object other) =>
      other is PinnedSidebarPlaylist &&
      other.browseId == browseId &&
      other.title == title &&
      other.subtitle == subtitle &&
      other.thumbnailUrl == thumbnailUrl &&
      other.pinnedAtMs == pinnedAtMs;

  @override
  int get hashCode =>
      Object.hash(browseId, title, subtitle, thumbnailUrl, pinnedAtMs);
}

enum TrackRating { none, liked, disliked }

/// Active signed-in Google/YouTube Music account profile fetched via `account/account_menu`.
final class AccountProfile {
  const AccountProfile({
    required this.displayName,
    this.accountHandle,
    this.avatarUrl,
  });

  final String displayName;
  final String? accountHandle;
  final String? avatarUrl;

  @override
  bool operator ==(Object other) =>
      other is AccountProfile &&
      other.displayName == displayName &&
      other.accountHandle == accountHandle &&
      other.avatarUrl == avatarUrl;

  @override
  int get hashCode => Object.hash(displayName, accountHandle, avatarUrl);

  @override
  String toString() =>
      'AccountProfile(displayName: $displayName, handle: $accountHandle, hasAvatar: ${avatarUrl != null})';
}
