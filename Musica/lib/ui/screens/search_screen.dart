/// Live YouTube Music Global Search Screen (`#000000` canvas, `SlidingTabs` category
/// filter, rich `Top result` Top Result card, ALL categorized shelves in `All` with
/// `Show all`, widescreen 16:9 video cards, and continuation paging).
///
/// Ownership: `lib/ui/screens/`. Uses `package:material_ui/material_ui.dart` and `lib/state/` only.
/// NEVER imports `lib/core/`.
library;

import 'package:material_ui/material_ui.dart';
import 'package:ytmusic_client/ui/widgets/motion/feed_entrance.dart';
import 'package:ytmusic_client/state/app_state.dart';
import 'package:ytmusic_client/state/models/models.dart';
import 'package:ytmusic_client/ui/i18n/app_strings.dart';
import 'package:ytmusic_client/ui/theme/app_theme.dart';
import 'package:ytmusic_client/ui/theme/sona_icons.dart';
import 'package:ytmusic_client/ui/theme/formatters.dart';
import 'package:ytmusic_client/ui/widgets/beat_indicator.dart';
import 'package:ytmusic_client/ui/widgets/motion/sliding_tabs.dart';
import 'package:ytmusic_client/ui/widgets/track_actions.dart';
import 'package:ytmusic_client/ui/widgets/track_artwork.dart';

final class SearchScreen extends StatelessWidget {
  const SearchScreen({
    super.key,
    required this.appState,
    required this.strings,
    required this.onSelectRecentQuery,
    this.onOpenPlaylist,
  });

  final AppState appState;
  final AppStrings strings;
  final ValueChanged<String> onSelectRecentQuery;
  final ValueChanged<LibraryPlaylist>? onOpenPlaylist;

  Future<void> _activateFeedItem(FeedItem item) async {
    switch (item) {
      case FeedTrack(:final track):
        await appState.queue.startRadio(track, autoPlay: true);
      case FeedArtist(:final browseId, :final name):
        await appState.library.openArtist(browseId: browseId, artistName: name);
      case FeedAlbum(:final browseId, :final album, :final subtitle):
        if (onOpenPlaylist != null) {
          onOpenPlaylist!(
            LibraryPlaylist(
              browseId: browseId,
              title: album.name,
              subtitle: subtitle ?? '',
            ),
          );
        } else {
          await appState.links.resolveAndPlay(
            'https://music.youtube.com/browse/$browseId',
          );
        }
      case FeedPlaylist(
        :final browseId,
        :final seedVideoId,
        :final title,
        :final subtitle,
      ):
        if (onOpenPlaylist != null && browseId.isNotEmpty) {
          onOpenPlaylist!(
            LibraryPlaylist(
              browseId: browseId,
              title: title,
              subtitle: subtitle ?? '',
            ),
          );
        } else if (seedVideoId != null && seedVideoId.isNotEmpty) {
          await appState.queue.startRadio(
            Track(videoId: seedVideoId, title: title),
            autoPlay: true,
          );
        } else {
          final cleanList = browseId.startsWith('VL')
              ? browseId.substring(2)
              : browseId;
          await appState.links.resolveAndPlay(
            'https://music.youtube.com/playlist?list=$cleanList',
          );
        }
    }
  }

  @override
  Widget build(BuildContext context) {
    return AnimatedBuilder(
      animation: Listenable.merge([
        appState.search,
        appState.playback.transport,
        appState.library,
        appState.downloads,
        appState.palette,
      ]),
      builder: (context, _) {
        final search = appState.search;
        final pb = appState.playback.snapshot;
        final palette = AppPaletteColors.of(context, appState.palette.palette);
        final width = MediaQuery.sizeOf(context).width;
        final isCompact = width < 720;
        final padH = isCompact ? 14.0 : 28.0;
        final activeVideoId = pb.track?.videoId;
        final isPlaying = pb.phase == PlaybackPhase.playing;

        return FeedEntrance(
          padding: EdgeInsets.fromLTRB(padH, 6, padH, 42),
          children: [
            // Horizontal SlidingTabs category filter bar
            SingleChildScrollView(
              scrollDirection: Axis.horizontal,
              child: SlidingTabs<SearchFilter>(
                key: const Key('search_filter_sliding_tabs'),
                selected: search.activeFilter,
                equalSlots: false,
                onSelected: (f) => search.setFilter(f),
                options: [
                  SlidingTabsOption(
                    value: SearchFilter.all,
                    label: strings.searchFilterAll,
                  ),
                  SlidingTabsOption(
                    value: SearchFilter.songs,
                    label: strings.searchFilterSongs,
                  ),
                  SlidingTabsOption(
                    value: SearchFilter.videos,
                    label: strings.searchFilterVideos,
                  ),
                  SlidingTabsOption(
                    value: SearchFilter.albums,
                    label: strings.searchFilterAlbums,
                  ),
                  SlidingTabsOption(
                    value: SearchFilter.artists,
                    label: strings.searchFilterArtists,
                  ),
                  SlidingTabsOption(
                    value: SearchFilter.playlists,
                    label: strings.searchFilterPlaylists,
                  ),
                ],
              ),
            ),
            const SizedBox(height: 22),

            if (search.isLoading)
              Padding(
                padding: const EdgeInsets.symmetric(vertical: 48),
                child: Center(
                  child: BeatIndicator(
                    color: palette.accent,
                    label: strings.loading,
                    showTimer: true,
                  ),
                ),
              )
            else if (search.error != null)
              _SearchStatusBox(
                icon: SonaIcons.cloudOff,
                title: strings.searchResultsTitle(search.query),
                message: search.error!.userMessage,
                actionLabel: strings.retry,
                onAction: () => search.search(search.query),
              )
            else if (search.query.isEmpty) ...[
              if (search.recentQueries.isNotEmpty) ...[
                Text(
                  strings.searchRecentTitle,
                  style: const TextStyle(
                    fontSize: 18,
                    fontWeight: FontWeight.w700,
                    color: AppColors.textPrimary,
                  ),
                ),
                const SizedBox(height: 12),
                Wrap(
                  spacing: 8,
                  runSpacing: 8,
                  children: [
                    for (final q in search.recentQueries)
                      InputChip(
                        label: Text(
                          q,
                          style: const TextStyle(
                            fontSize: 13,
                            color: AppColors.textPrimary,
                          ),
                        ),
                        backgroundColor: AppColors.card,
                        side: const BorderSide(color: AppColors.border),
                        onPressed: () => onSelectRecentQuery(q),
                        onDeleted: () => search.removeRecentQuery(q),
                        deleteIconColor: AppColors.textMuted,
                      ),
                  ],
                ),
                const SizedBox(height: 24),
              ],
              _SearchStatusBox(
                icon: SonaIcons.search,
                title: strings.searchFilterAll,
                message: strings.searchStartHint,
              ),
            ] else if (!search.hasResults)
              _SearchStatusBox(
                icon: SonaIcons.search,
                title: strings.searchResultsTitle(search.query),
                message: strings.searchEmptyMessage(search.query),
              )
            else ...[
              // Optional spell-correction hint (showingResultsFor / didYouMean)
              if (search.spellCorrection case final correction?) ...[
                _SpellCorrectionBanner(
                  key: const ValueKey('search-spell-correction-banner'),
                  correction: correction,
                  strings: strings,
                  onSearchQuery: onSelectRecentQuery,
                ),
                const SizedBox(height: 16),
              ],

              // Top Result ("Top result")
              if (search.topResult != null) ...[
                Text(
                  strings.searchTopResult,
                  style: const TextStyle(
                    fontSize: 20,
                    fontWeight: FontWeight.w700,
                    letterSpacing: -0.4,
                    color: AppColors.textPrimary,
                  ),
                ),
                const SizedBox(height: 12),
                _TopResultCard(
                  appState: appState,
                  item: search.topResult!,
                  strings: strings,
                  accentColor: palette.accent,
                  activeVideoId: activeVideoId,
                  isPlaying: isPlaying,
                  onActivate: () => _activateFeedItem(search.topResult!),
                ),
                SizedBox(height: search.topResultSubItems.isNotEmpty ? 12 : 28),
              ],

              // Inline mixed results right below Top Result (musicCardShelfRenderer.contents
              // + flat itemSectionRenderer rows returned by YouTube Music unfiltered search)
              if (search.topResultSubItems.isNotEmpty) ...[
                Column(
                  key: const ValueKey('search-inline-mixed-results'),
                  children: [
                    for (final item in search.topResultSubItems)
                      _SearchResultRow(
                        appState: appState,
                        item: item,
                        strings: strings,
                        accentColor: palette.accent,
                        showTypeBadge: true,
                        isActive:
                            item is FeedTrack &&
                            item.track.videoId == activeVideoId,
                        isPlaying:
                            item is FeedTrack &&
                            item.track.videoId == activeVideoId &&
                            isPlaying,
                        onTap: () {
                          if (item is FeedTrack &&
                              item.track.videoId == activeVideoId) {
                            appState.playback.togglePlayPause();
                          } else {
                            _activateFeedItem(item);
                          }
                        },
                      ),
                  ],
                ),
                const SizedBox(height: 26),
              ],

              // ALL Categorized Shelves in exact YouTube Music order
              for (final shelf in search.shelves) ...[
                Row(
                  children: [
                    Expanded(
                      child: Text(
                        strings.localizeShelfTitle(shelf.title),
                        style: const TextStyle(
                          fontSize: 20,
                          fontWeight: FontWeight.w700,
                          letterSpacing: -0.4,
                          color: AppColors.textPrimary,
                        ),
                      ),
                    ),
                    if (search.activeFilter == SearchFilter.all &&
                        (shelf.showAllFilter != null ||
                            shelf.showAllParams != null))
                      OutlinedButton(
                        onPressed: () => search.showAllForShelf(shelf),
                        style: OutlinedButton.styleFrom(
                          padding: const EdgeInsets.symmetric(
                            horizontal: 14,
                            vertical: 6,
                          ),
                          minimumSize: const Size(0, 32),
                        ),
                        child: Text(
                          strings.showAllAction,
                          style: const TextStyle(fontSize: 12),
                        ),
                      ),
                  ],
                ),
                const SizedBox(height: 12),
                if (search.activeFilter == SearchFilter.all &&
                    (shelf.isVideoShelf || shelf.items.every((i) => i.isVideo)))
                  SizedBox(
                    height: 280,
                    child: ListView.separated(
                      scrollDirection: Axis.horizontal,
                      itemCount: shelf.items.length,
                      separatorBuilder: (_, _) => const SizedBox(width: 10),
                      itemBuilder: (context, idx) {
                        final item = shelf.items[idx];
                        final track = item is FeedTrack ? item.track : null;
                        final isActive =
                            track != null && track.videoId == activeVideoId;
                        return _SearchVideoCard(
                          appState: appState,
                          item: item,
                          strings: strings,
                          accentColor: palette.accent,
                          isActive: isActive,
                          isPlaying: isActive && isPlaying,
                          onTap: () {
                            if (isActive) {
                              appState.playback.togglePlayPause();
                            } else {
                              _activateFeedItem(item);
                            }
                          },
                        );
                      },
                    ),
                  )
                else if (search.activeFilter == SearchFilter.videos)
                  LayoutBuilder(
                    builder: (context, constraints) {
                      const gap = 12.0;
                      final maxW = constraints.maxWidth;
                      final cols = maxW >= 980
                          ? 3
                          : maxW >= 620
                          ? 2
                          : 1;
                      final cardW = ((maxW - gap * (cols - 1)) / cols).clamp(
                        0.0,
                        maxW,
                      );
                      return Wrap(
                        key: const ValueKey('search-videos-vertical-grid'),
                        spacing: gap,
                        runSpacing: 16,
                        children: [
                          for (final item in shelf.items)
                            Builder(
                              builder: (context) {
                                final track = item is FeedTrack
                                    ? item.track
                                    : null;
                                final isActive =
                                    track != null &&
                                    track.videoId == activeVideoId;
                                return _SearchVideoCard(
                                  appState: appState,
                                  item: item,
                                  strings: strings,
                                  accentColor: palette.accent,
                                  isActive: isActive,
                                  isPlaying: isActive && isPlaying,
                                  cardWidth: cardW,
                                  onTap: () {
                                    if (isActive) {
                                      appState.playback.togglePlayPause();
                                    } else {
                                      _activateFeedItem(item);
                                    }
                                  },
                                );
                              },
                            ),
                        ],
                      );
                    },
                  )
                else
                  Column(
                    children: [
                      for (final item in shelf.items)
                        _SearchResultRow(
                          appState: appState,
                          item: item,
                          strings: strings,
                          accentColor: palette.accent,
                          isActive:
                              item is FeedTrack &&
                              item.track.videoId == activeVideoId,
                          isPlaying:
                              item is FeedTrack &&
                              item.track.videoId == activeVideoId &&
                              isPlaying,
                          onTap: () {
                            if (item is FeedTrack &&
                                item.track.videoId == activeVideoId) {
                              appState.playback.togglePlayPause();
                            } else {
                              _activateFeedItem(item);
                            }
                          },
                        ),
                    ],
                  ),
                const SizedBox(height: 26),
              ],

              // Continuation load-more for deep category & unfiltered browsing
              if (search.hasMore)
                Center(
                  key: const ValueKey('search-load-more-section'),
                  child: Column(
                    mainAxisSize: MainAxisSize.min,
                    children: [
                      if (search.loadMoreError case final err?) ...[
                        Padding(
                          padding: const EdgeInsets.only(bottom: 10),
                          child: Text(
                            err.userMessage,
                            textAlign: TextAlign.center,
                            style: const TextStyle(
                              fontSize: 12.5,
                              color: AppColors.textMuted,
                            ),
                          ),
                        ),
                      ],
                      OutlinedButton.icon(
                        key: const ValueKey('search-load-more-button'),
                        onPressed: search.isLoadingMore
                            ? null
                            : search.loadMore,
                        icon: search.isLoadingMore
                            ? const BeatIndicator.compact(size: 14)
                            : const Icon(SonaIcons.collapseDown, size: 18),
                        label: Text(
                          search.isLoadingMore
                              ? strings.loadingMore
                              : strings.loadMoreResults,
                        ),
                      ),
                    ],
                  ),
                ),
            ],
          ],
        );
      },
    );
  }
}

final class _SpellCorrectionBanner extends StatelessWidget {
  const _SpellCorrectionBanner({
    super.key,
    required this.correction,
    required this.strings,
    required this.onSearchQuery,
  });

  final SearchSpellCorrection correction;
  final AppStrings strings;
  final ValueChanged<String> onSearchQuery;

  @override
  Widget build(BuildContext context) {
    final primaryLabel = correction.isDidYouMean
        ? (correction.showingResultsForLabel ?? strings.searchDidYouMean)
        : (correction.showingResultsForLabel ??
              strings.searchShowingResultsFor);
    final secondaryLabel =
        correction.searchInsteadForLabel ?? strings.searchInsteadFor;
    final original = correction.originalQuery;
    final showInstead =
        !correction.isDidYouMean &&
        original != null &&
        original.isNotEmpty &&
        original.toLowerCase() != correction.correctedQuery.toLowerCase();

    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 10),
      decoration: BoxDecoration(
        color: const Color(0xFF0C0C10),
        borderRadius: BorderRadius.circular(10),
        border: Border.all(color: Colors.white.withValues(alpha: 0.08)),
      ),
      child: Wrap(
        spacing: 6,
        runSpacing: 4,
        crossAxisAlignment: WrapCrossAlignment.center,
        children: [
          Text(
            primaryLabel,
            style: const TextStyle(fontSize: 13, color: AppColors.textMuted),
          ),
          InkWell(
            onTap: () => onSearchQuery(correction.correctedQuery),
            borderRadius: BorderRadius.circular(4),
            child: Padding(
              padding: const EdgeInsets.symmetric(horizontal: 2, vertical: 1),
              child: Text(
                correction.correctedQuery,
                style: const TextStyle(
                  fontSize: 13,
                  fontWeight: FontWeight.w600,
                  fontStyle: FontStyle.italic,
                  color: Color(0xFFF4F4F6),
                ),
              ),
            ),
          ),
          if (showInstead) ...[
            const Text(
              '·',
              style: TextStyle(fontSize: 13, color: AppColors.textDim),
            ),
            Text(
              secondaryLabel,
              style: const TextStyle(fontSize: 12.5, color: AppColors.textDim),
            ),
            InkWell(
              onTap: () => onSearchQuery(original),
              borderRadius: BorderRadius.circular(4),
              child: Padding(
                padding: const EdgeInsets.symmetric(horizontal: 2, vertical: 1),
                child: Text(
                  original,
                  style: const TextStyle(
                    fontSize: 12.5,
                    fontWeight: FontWeight.w500,
                    color: AppColors.textMuted,
                    decoration: TextDecoration.underline,
                  ),
                ),
              ),
            ),
          ],
        ],
      ),
    );
  }
}

final class _TopResultCard extends StatefulWidget {
  const _TopResultCard({
    required this.appState,
    required this.item,
    required this.strings,
    required this.accentColor,
    required this.activeVideoId,
    required this.isPlaying,
    required this.onActivate,
  });

  final AppState appState;
  final FeedItem item;
  final AppStrings strings;
  final Color accentColor;
  final String? activeVideoId;
  final bool isPlaying;
  final VoidCallback onActivate;

  @override
  State<_TopResultCard> createState() => _TopResultCardState();
}

final class _TopResultCardState extends State<_TopResultCard> {
  bool _hovered = false;

  @override
  Widget build(BuildContext context) {
    final item = widget.item;
    final track = item is FeedTrack ? item.track : null;
    final isVideo = item.isVideo;
    final isRound = item is FeedArtist;
    final isActive = track != null && track.videoId == widget.activeVideoId;

    final (title, subtitle, thumbUrl) = switch (item) {
      FeedTrack(:final track) => (
        widget.strings.localizeItemTitle(track.title),
        track.subtitle ??
            '${isVideo ? 'Video' : widget.strings.itemTrack} · ${widget.strings.localizeArtist(track.artistLabel, fallback: widget.strings.itemTrack)}',
        pickBestThumbnailUrl(track.thumbnails, videoId: track.videoId),
      ),
      FeedAlbum(:final album, :final thumbnails, :final subtitle) => (
        widget.strings.localizeItemTitle(album.name),
        subtitle ?? widget.strings.itemAlbum,
        pickBestThumbnailUrl(thumbnails),
      ),
      FeedArtist(:final name, :final thumbnails, :final subtitle) => (
        name,
        subtitle ?? widget.strings.itemArtist,
        pickBestThumbnailUrl(thumbnails),
      ),
      FeedPlaylist(:final title, :final thumbnails, :final subtitle) => (
        widget.strings.localizeItemTitle(title),
        subtitle ?? widget.strings.itemPlaylist,
        pickBestThumbnailUrl(thumbnails),
      ),
    };

    final isCompactCard = MediaQuery.sizeOf(context).width < 520;
    final double artH = isCompactCard ? 64 : 88;
    final double artW = isVideo ? (isCompactCard ? 114 : 156) : artH;

    final actionButtons = Wrap(
      spacing: 8,
      runSpacing: 6,
      children: [
        FilledButton.icon(
          onPressed: widget.onActivate,
          icon: Icon(
            isRound
                ? SonaIcons.artist
                : (isActive && widget.isPlaying
                      ? SonaIcons.pause
                      : SonaIcons.play),
            size: 18,
          ),
          label: Text(
            isRound
                ? widget.strings.actionGoToArtist
                : widget.strings.playAction,
          ),
        ),
        if (track != null)
          OutlinedButton.icon(
            onPressed: () => widget.appState.queue.addToQueue(track),
            icon: const Icon(SonaIcons.queue, size: 16),
            label: Text(widget.strings.actionAddToQueue),
          ),
      ],
    );

    final trailingActions = track != null
        ? TrackRowHoverActions(
            compact: isCompactCard,
            rating: widget.appState.library.ratingOf(track),
            strings: widget.strings,
            onLike: () => widget.appState.library.toggleLike(track),
            onDislike: () => widget.appState.library.toggleDislike(track),
            onMoreTap: (pos) => showTrackContextMenu(
              context: context,
              globalPosition: pos,
              appState: widget.appState,
              strings: widget.strings,
              track: track,
            ),
          )
        : GestureDetector(
            behavior: HitTestBehavior.opaque,
            onTapDown: (d) => showFeedItemContextMenu(
              context: context,
              globalPosition: d.globalPosition,
              appState: widget.appState,
              strings: widget.strings,
              item: item,
              onPlay: widget.onActivate,
            ),
            child: const SizedBox(
              width: 34,
              height: 34,
              child: Icon(SonaIcons.more, size: 19, color: AppColors.textMuted),
            ),
          );

    return MouseRegion(
      cursor: SystemMouseCursors.click,
      onEnter: (_) => setState(() => _hovered = true),
      onExit: (_) => setState(() => _hovered = false),
      child: GestureDetector(
        onSecondaryTapDown: (d) => showFeedItemContextMenu(
          context: context,
          globalPosition: d.globalPosition,
          appState: widget.appState,
          strings: widget.strings,
          item: item,
          onPlay: widget.onActivate,
        ),
        onTap: widget.onActivate,
        child: AnimatedContainer(
          key: const Key('search_top_result_card'),
          duration: const Duration(milliseconds: 160),
          padding: EdgeInsets.all(isCompactCard ? 12 : 16),
          decoration: BoxDecoration(
            color: _hovered ? AppColors.cardHover : AppColors.card,
            borderRadius: BorderRadius.circular(14),
            border: Border.all(
              color: isActive
                  ? widget.accentColor.withValues(alpha: 0.45)
                  : AppColors.border,
            ),
          ),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            mainAxisSize: MainAxisSize.min,
            children: [
              Row(
                children: [
                  TrackArtwork(
                    url: thumbUrl,
                    size: artH,
                    width: artW,
                    height: artH,
                    borderRadius: isRound ? 999 : 8,
                    fallbackIcon: isRound
                        ? SonaIcons.artist
                        : (isVideo ? SonaIcons.videoMode : SonaIcons.musicNote),
                  ),
                  SizedBox(width: isCompactCard ? 12 : 16),
                  Expanded(
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      mainAxisSize: MainAxisSize.min,
                      children: [
                        Text(
                          title,
                          maxLines: 2,
                          overflow: TextOverflow.ellipsis,
                          style: TextStyle(
                            fontSize: isCompactCard ? 16 : 19,
                            fontWeight: FontWeight.w700,
                            letterSpacing: -0.3,
                            color: isActive
                                ? widget.accentColor
                                : AppColors.textPrimary,
                          ),
                        ),
                        const SizedBox(height: 5),
                        Text(
                          subtitle,
                          maxLines: 1,
                          overflow: TextOverflow.ellipsis,
                          style: const TextStyle(
                            fontSize: 13.5,
                            color: AppColors.textMuted,
                          ),
                        ),
                        if (!isCompactCard) ...[
                          const SizedBox(height: 12),
                          actionButtons,
                        ],
                      ],
                    ),
                  ),
                  if (!isCompactCard) trailingActions,
                ],
              ),
              if (isCompactCard) ...[
                const SizedBox(height: 12),
                Row(
                  children: [
                    Expanded(child: actionButtons),
                    trailingActions,
                  ],
                ),
              ],
            ],
          ),
        ),
      ),
    );
  }
}

final class _SearchVideoCard extends StatefulWidget {
  const _SearchVideoCard({
    required this.appState,
    required this.item,
    required this.strings,
    required this.accentColor,
    required this.isActive,
    required this.isPlaying,
    required this.onTap,
    this.cardWidth,
  });

  final AppState appState;
  final FeedItem item;
  final AppStrings strings;
  final Color accentColor;
  final bool isActive;
  final bool isPlaying;
  final VoidCallback onTap;
  final double? cardWidth;

  @override
  State<_SearchVideoCard> createState() => _SearchVideoCardState();
}

final class _SearchVideoCardState extends State<_SearchVideoCard> {
  bool _hovered = false;

  @override
  Widget build(BuildContext context) {
    final track = widget.item is FeedTrack
        ? (widget.item as FeedTrack).track
        : null;
    final title = track != null
        ? widget.strings.localizeItemTitle(track.title)
        : '';
    final subtitle = track != null
        ? (track.subtitle ??
              widget.strings.localizeArtist(
                track.artistLabel,
                fallback: widget.strings.itemTrack,
              ))
        : '';
    final thumbUrl = track != null
        ? pickBestThumbnailUrl(track.thumbnails, videoId: track.videoId)
        : null;

    final double totalW = widget.cardWidth ?? 332;
    final double artW = (totalW - 20).clamp(40.0, 480.0);
    final double artH = artW * 9 / 16;

    return MouseRegion(
      cursor: SystemMouseCursors.click,
      onEnter: (_) => setState(() => _hovered = true),
      onExit: (_) => setState(() => _hovered = false),
      child: GestureDetector(
        onSecondaryTapDown: (d) => showFeedItemContextMenu(
          context: context,
          globalPosition: d.globalPosition,
          appState: widget.appState,
          strings: widget.strings,
          item: widget.item,
          onPlay: widget.onTap,
        ),
        onTap: widget.onTap,
        child: AnimatedContainer(
          key: const Key('widescreen_video_card'),
          duration: const Duration(milliseconds: 150),
          width: totalW,
          padding: const EdgeInsets.all(10),
          decoration: BoxDecoration(
            color: (_hovered || widget.isActive)
                ? AppColors.cardHover
                : Colors.transparent,
            borderRadius: BorderRadius.circular(10),
          ),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              SizedBox(
                width: artW,
                height: artH,
                child: Stack(
                  fit: StackFit.expand,
                  children: [
                    TrackArtwork(
                      url: thumbUrl,
                      size: artH,
                      width: artW,
                      height: artH,
                      borderRadius: 8,
                      fallbackIcon: SonaIcons.videoMode,
                    ),
                    SquareCoverHoverOverlay(
                      visible: _hovered || widget.isActive,
                      isPlaying: widget.isPlaying,
                      moreTooltip: widget.strings.actionMore,
                      style: CoverOverlayStyle.centeredTrack,
                      borderRadius: 8,
                      onMoreTap: (pos) => showFeedItemContextMenu(
                        context: context,
                        globalPosition: pos,
                        appState: widget.appState,
                        strings: widget.strings,
                        item: widget.item,
                        onPlay: widget.onTap,
                      ),
                    ),
                  ],
                ),
              ),
              const SizedBox(height: 12),
              Text(
                title,
                maxLines: 1,
                overflow: TextOverflow.ellipsis,
                style: TextStyle(
                  fontSize: 14,
                  fontWeight: FontWeight.w600,
                  color: widget.isActive
                      ? widget.accentColor
                      : AppColors.textPrimary,
                ),
              ),
              const SizedBox(height: 4),
              Text(
                subtitle,
                maxLines: 2,
                overflow: TextOverflow.ellipsis,
                style: const TextStyle(
                  fontSize: 12.5,
                  color: AppColors.textMuted,
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }
}

final class _SearchResultRow extends StatefulWidget {
  const _SearchResultRow({
    required this.appState,
    required this.item,
    required this.strings,
    required this.accentColor,
    required this.isActive,
    required this.isPlaying,
    required this.onTap,
    this.showTypeBadge = false,
  });

  final AppState appState;
  final FeedItem item;
  final AppStrings strings;
  final Color accentColor;
  final bool isActive;
  final bool isPlaying;
  final VoidCallback onTap;
  final bool showTypeBadge;

  @override
  State<_SearchResultRow> createState() => _SearchResultRowState();
}

final class _SearchResultRowState extends State<_SearchResultRow> {
  bool _hovered = false;

  @override
  Widget build(BuildContext context) {
    final item = widget.item;
    final track = item is FeedTrack ? item.track : null;
    final isVideo = item.isVideo;
    final isRound = item is FeedArtist;
    final downloaded =
        track != null && widget.appState.downloads.isDownloaded(track.videoId);

    final (title, subtitle, thumbUrl, durationText) = switch (item) {
      FeedTrack(:final track) => (
        widget.strings.localizeItemTitle(track.title),
        track.subtitle ??
            widget.strings.localizeArtist(
              track.artistLabel,
              fallback: widget.strings.itemTrack,
            ),
        pickBestThumbnailUrl(track.thumbnails, videoId: track.videoId),
        track.duration > Duration.zero
            ? formatClockDuration(track.duration)
            : null,
      ),
      FeedAlbum(:final album, :final thumbnails, :final subtitle) => (
        widget.strings.localizeItemTitle(album.name),
        subtitle ??
            (album.year != null
                ? '${widget.strings.itemAlbum} · ${album.year}'
                : widget.strings.itemAlbum),
        pickBestThumbnailUrl(thumbnails),
        null,
      ),
      FeedArtist(:final name, :final thumbnails, :final subtitle) => (
        name,
        subtitle ?? widget.strings.itemArtist,
        pickBestThumbnailUrl(thumbnails),
        null,
      ),
      FeedPlaylist(:final title, :final thumbnails, :final subtitle) => (
        widget.strings.localizeItemTitle(title),
        subtitle ?? widget.strings.itemPlaylist,
        pickBestThumbnailUrl(thumbnails),
        null,
      ),
    };

    const double artH = 48;
    final double artW = isVideo ? 85 : artH;

    return MouseRegion(
      cursor: SystemMouseCursors.click,
      onEnter: (_) => setState(() => _hovered = true),
      onExit: (_) => setState(() => _hovered = false),
      child: GestureDetector(
        onSecondaryTapDown: (d) => showFeedItemContextMenu(
          context: context,
          globalPosition: d.globalPosition,
          appState: widget.appState,
          strings: widget.strings,
          item: item,
          onPlay: widget.onTap,
        ),
        onTap: widget.onTap,
        child: AnimatedContainer(
          duration: const Duration(milliseconds: 120),
          margin: const EdgeInsets.symmetric(vertical: 2),
          padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 8),
          decoration: BoxDecoration(
            color: _hovered || widget.isActive
                ? AppColors.cardHover
                : Colors.transparent,
            borderRadius: BorderRadius.circular(8),
          ),
          child: Row(
            children: [
              SizedBox(
                width: artW,
                height: artH,
                child: Stack(
                  fit: StackFit.expand,
                  children: [
                    TrackArtwork(
                      url: thumbUrl,
                      size: artH,
                      width: artW,
                      height: artH,
                      borderRadius: isRound ? 999 : 6,
                      fallbackIcon: isRound
                          ? SonaIcons.artist
                          : (isVideo
                                ? SonaIcons.videoMode
                                : SonaIcons.musicNote),
                    ),
                    if (_hovered || widget.isActive)
                      Container(
                        decoration: BoxDecoration(
                          color: Colors.black.withValues(alpha: 0.52),
                          borderRadius: BorderRadius.circular(
                            isRound ? 999 : 6,
                          ),
                        ),
                        child: Icon(
                          isRound
                              ? SonaIcons.artist
                              : (widget.isPlaying
                                    ? SonaIcons.pause
                                    : SonaIcons.play),
                          size: 22,
                          color: Colors.white,
                        ),
                      ),
                  ],
                ),
              ),
              const SizedBox(width: 14),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  mainAxisSize: MainAxisSize.min,
                  children: [
                    Row(
                      children: [
                        if (track?.explicit == true) ...[
                          Container(
                            padding: const EdgeInsets.symmetric(
                              horizontal: 4,
                              vertical: 1,
                            ),
                            margin: const EdgeInsets.only(right: 6),
                            decoration: BoxDecoration(
                              color: AppColors.textDim.withValues(alpha: 0.3),
                              borderRadius: BorderRadius.circular(3),
                            ),
                            child: const Text(
                              'E',
                              style: TextStyle(
                                fontSize: 10,
                                fontWeight: FontWeight.w700,
                                color: AppColors.textMuted,
                              ),
                            ),
                          ),
                        ],
                        Expanded(
                          child: Text(
                            title,
                            maxLines: 1,
                            overflow: TextOverflow.ellipsis,
                            style: TextStyle(
                              fontSize: 14,
                              fontWeight: FontWeight.w600,
                              color: widget.isActive
                                  ? widget.accentColor
                                  : AppColors.textPrimary,
                            ),
                          ),
                        ),
                      ],
                    ),
                    const SizedBox(height: 2),
                    if (widget.showTypeBadge)
                      Row(
                        children: [
                          Container(
                            padding: const EdgeInsets.symmetric(
                              horizontal: 6,
                              vertical: 1.5,
                            ),
                            margin: const EdgeInsets.only(right: 7),
                            decoration: BoxDecoration(
                              color: Colors.white.withValues(alpha: 0.07),
                              borderRadius: BorderRadius.circular(4),
                              border: Border.all(
                                color: Colors.white.withValues(alpha: 0.08),
                              ),
                            ),
                            child: Text(
                              _typeBadgeLabel(item, widget.strings),
                              style: const TextStyle(
                                fontSize: 10.5,
                                fontWeight: FontWeight.w600,
                                color: AppColors.textMuted,
                              ),
                            ),
                          ),
                          Expanded(
                            child: Text(
                              _stripLeadingTypeToken(subtitle),
                              maxLines: 1,
                              overflow: TextOverflow.ellipsis,
                              style: const TextStyle(
                                fontSize: 12.5,
                                color: AppColors.textMuted,
                              ),
                            ),
                          ),
                        ],
                      )
                    else
                      Text(
                        subtitle,
                        maxLines: 1,
                        overflow: TextOverflow.ellipsis,
                        style: const TextStyle(
                          fontSize: 12.5,
                          color: AppColors.textMuted,
                        ),
                      ),
                  ],
                ),
              ),
              if (track != null && (_hovered || downloaded)) ...[
                IconButton(
                  tooltip: downloaded
                      ? widget.strings.tooltipDownloaded
                      : widget.strings.actionDownload,
                  visualDensity: VisualDensity.compact,
                  onPressed: downloaded
                      ? null
                      : () => widget.appState.downloads.downloadTrack(track),
                  icon: Icon(
                    downloaded ? SonaIcons.checkCircleFill : SonaIcons.download,
                    size: 18,
                    color: downloaded
                        ? AppColors.statusGreen
                        : AppColors.textMuted,
                  ),
                ),
              ],
              if (_hovered && track != null)
                TrackRowHoverActions(
                  compact: true,
                  rating: widget.appState.library.ratingOf(track),
                  strings: widget.strings,
                  onLike: () => widget.appState.library.toggleLike(track),
                  onDislike: () => widget.appState.library.toggleDislike(track),
                  onMoreTap: (pos) => showTrackContextMenu(
                    context: context,
                    globalPosition: pos,
                    appState: widget.appState,
                    strings: widget.strings,
                    track: track,
                  ),
                )
              else if (_hovered)
                GestureDetector(
                  behavior: HitTestBehavior.opaque,
                  onTapDown: (d) => showFeedItemContextMenu(
                    context: context,
                    globalPosition: d.globalPosition,
                    appState: widget.appState,
                    strings: widget.strings,
                    item: item,
                    onPlay: widget.onTap,
                  ),
                  child: const SizedBox(
                    width: 30,
                    height: 30,
                    child: Icon(
                      SonaIcons.more,
                      size: 18,
                      color: AppColors.textPrimary,
                    ),
                  ),
                )
              else if (durationText != null)
                Padding(
                  padding: const EdgeInsets.only(left: 8, right: 6),
                  child: Text(
                    durationText,
                    style: const TextStyle(
                      fontSize: 12.5,
                      color: AppColors.textDim,
                      fontFeatures: [FontFeature.tabularFigures()],
                    ),
                  ),
                ),
            ],
          ),
        ),
      ),
    );
  }
}

final class _SearchStatusBox extends StatelessWidget {
  const _SearchStatusBox({
    required this.icon,
    required this.title,
    required this.message,
    this.actionLabel,
    this.onAction,
  });

  final IconData icon;
  final String title;
  final String message;
  final String? actionLabel;
  final VoidCallback? onAction;

  @override
  Widget build(BuildContext context) {
    return Center(
      child: ConstrainedBox(
        constraints: const BoxConstraints(maxWidth: 440),
        child: Container(
          margin: const EdgeInsets.symmetric(vertical: 28),
          padding: const EdgeInsets.all(24),
          decoration: BoxDecoration(
            color: AppColors.card,
            borderRadius: BorderRadius.circular(14),
            border: Border.all(color: AppColors.border),
          ),
          child: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              Icon(icon, size: 36, color: AppColors.textMuted),
              const SizedBox(height: 12),
              Text(
                title,
                textAlign: TextAlign.center,
                style: const TextStyle(
                  fontSize: 16,
                  fontWeight: FontWeight.w700,
                  color: AppColors.textPrimary,
                ),
              ),
              const SizedBox(height: 6),
              Text(
                message,
                textAlign: TextAlign.center,
                style: const TextStyle(
                  fontSize: 13,
                  color: AppColors.textMuted,
                ),
              ),
              if (actionLabel != null && onAction != null) ...[
                const SizedBox(height: 16),
                FilledButton(onPressed: onAction, child: Text(actionLabel!)),
              ],
            ],
          ),
        ),
      ),
    );
  }
}

String _typeBadgeLabel(FeedItem item, AppStrings strings) {
  return switch (item) {
    FeedTrack(:final track) =>
      track.isVideo ? strings.itemVideo : strings.itemTrack,
    FeedAlbum() => strings.itemAlbum,
    FeedArtist() => strings.itemArtist,
    FeedPlaylist() => strings.itemPlaylist,
  };
}

String _stripLeadingTypeToken(String subtitle) {
  final parts = subtitle.split(RegExp(r'\s*[•·]\s*'));
  if (parts.length <= 1) return subtitle;
  const redundant = <String>{
    'song',
    'video',
    'music video',
    'album',
    'artist',
    'playlist',
  };
  if (redundant.contains(parts.first.trim().toLowerCase())) {
    return parts.sublist(1).join(' · ');
  }
  return subtitle;
}
