/// Explore (`Explore` / `FEmusic_explore`) screen (`lib/ui/screens/explore_screen.dart`).
///
/// Ownership: `lib/ui/screens/`. Uses `package:material_ui/material_ui.dart` and `lib/state/` only.
/// NEVER imports `lib/core/`.
library;

import 'package:material_ui/material_ui.dart';
import 'package:ytmusic_client/ui/widgets/motion/feed_entrance.dart';
import 'package:ytmusic_client/state/app_state.dart';
import 'package:ytmusic_client/state/commands.dart';
import 'package:ytmusic_client/state/models/models.dart';
import 'package:ytmusic_client/ui/i18n/app_strings.dart';
import 'package:ytmusic_client/ui/theme/app_theme.dart';
import 'package:ytmusic_client/ui/theme/sona_icons.dart';
import 'package:ytmusic_client/ui/theme/formatters.dart';
import 'package:ytmusic_client/ui/widgets/beat_indicator.dart';
import 'package:ytmusic_client/ui/widgets/motion/notice_stack.dart';
import 'package:ytmusic_client/ui/widgets/track_actions.dart';
import 'package:ytmusic_client/ui/widgets/track_artwork.dart';

final class ExploreScreen extends StatefulWidget {
  const ExploreScreen({
    super.key,
    required this.appState,
    required this.strings,
    required this.filterQuery,
    required this.onOpenPlaylist,
  });

  final AppState appState;
  final AppStrings strings;
  final String filterQuery;
  final ValueChanged<LibraryPlaylist> onOpenPlaylist;

  @override
  State<ExploreScreen> createState() => _ExploreScreenState();
}

final class _ExploreScreenState extends State<ExploreScreen> {
  @override
  void initState() {
    super.initState();
    final lib = widget.appState.library;
    if (lib.exploreFeed == null &&
        !lib.exploreLoading &&
        lib.exploreError == null) {
      WidgetsBinding.instance.addPostFrameCallback((_) {
        if (mounted) {
          widget.appState.library.refreshExplore();
        }
      });
    }
  }

  Future<void> _handleItemTap(FeedItem item) async {
    switch (item) {
      case FeedTrack(:final track):
        final res = await widget.appState.queue.startRadio(
          track,
          autoPlay: true,
        );
        if (res case CommandFailure(:final failure) when mounted) {
          AppToastHost.show(
            context,
            message: failure.userMessage,
            icon: SonaIcons.cloudOff,
          );
        }
      case FeedPlaylist(
        :final browseId,
        :final seedVideoId,
        :final title,
        :final subtitle,
        :final thumbnails,
      ):
        if (browseId.isNotEmpty) {
          widget.onOpenPlaylist(
            LibraryPlaylist(
              browseId: browseId,
              title: title,
              subtitle: subtitle ?? '',
              thumbnails: thumbnails,
            ),
          );
        } else if (seedVideoId != null && seedVideoId.isNotEmpty) {
          final res = await widget.appState.queue.startRadio(
            Track(videoId: seedVideoId, title: title, thumbnails: thumbnails),
            autoPlay: true,
          );
          if (res case CommandFailure(:final failure) when mounted) {
            AppToastHost.show(
              context,
              message: failure.userMessage,
              icon: SonaIcons.cloudOff,
            );
          }
        }
      case FeedAlbum(
        :final browseId,
        :final album,
        :final subtitle,
        :final artistName,
        :final thumbnails,
      ):
        widget.onOpenPlaylist(
          LibraryPlaylist(
            browseId: browseId,
            title: album.name,
            subtitle: subtitle ?? artistName ?? widget.strings.itemAlbum,
            thumbnails: thumbnails,
          ),
        );
      case FeedArtist(:final browseId, :final name):
        await widget.appState.library.openArtist(
          browseId: browseId.isNotEmpty ? browseId : null,
          artistName: name,
        );
    }
  }

  List<FeedRow> _filterRows(List<FeedRow> rows) {
    final query = widget.filterQuery.trim().toLowerCase();
    if (query.isEmpty) return rows;
    final out = <FeedRow>[];
    for (final row in rows) {
      final matches = row.items.where((item) {
        final hay = switch (item) {
          FeedTrack(:final track) => '${track.title} ${track.artistLabel}',
          FeedAlbum(:final album) => album.name,
          FeedArtist(:final name) => name,
          FeedPlaylist(:final title) => title,
        }.toLowerCase();
        return hay.contains(query);
      }).toList();
      if (matches.isNotEmpty) {
        out.add(FeedRow(title: row.title, items: matches));
      }
    }
    return out;
  }

  @override
  Widget build(BuildContext context) {
    final app = widget.appState;
    final strings = widget.strings;

    return AnimatedBuilder(
      animation: Listenable.merge([
        app.library,
        app.playback.transport,
        app.downloads,
        app.palette,
      ]),
      builder: (context, _) {
        final lib = app.library;
        final pb = app.playback.snapshot;
        final palette = AppPaletteColors.of(context, app.palette.palette);
        final feed = lib.exploreFeed;
        final width = MediaQuery.sizeOf(context).width;
        final isCompact = width < 720;
        final horizontalPad = isCompact ? 14.0 : 28.0;

        if (lib.exploreLoading && feed == null) {
          return Center(
            child: BeatIndicator(
              color: palette.accent,
              label: strings.loading,
              showTimer: true,
            ),
          );
        }

        if (lib.exploreError != null && feed == null) {
          return Center(
            child: Container(
              margin: const EdgeInsets.all(24),
              padding: const EdgeInsets.all(24),
              decoration: BoxDecoration(
                color: AppColors.card,
                borderRadius: BorderRadius.circular(12),
                border: Border.all(color: AppColors.border),
              ),
              child: Column(
                mainAxisSize: MainAxisSize.min,
                children: [
                  const Icon(
                    SonaIcons.explore,
                    size: 36,
                    color: AppColors.textMuted,
                  ),
                  const SizedBox(height: 12),
                  Text(
                    lib.exploreError!.userMessage,
                    textAlign: TextAlign.center,
                    style: const TextStyle(color: AppColors.textMuted),
                  ),
                  const SizedBox(height: 16),
                  FilledButton(
                    onPressed: lib.refreshExplore,
                    child: Text(strings.retry),
                  ),
                ],
              ),
            ),
          );
        }

        final visibleRows = feed != null ? _filterRows(feed.rows) : <FeedRow>[];
        final activeVideoId = pb.track?.videoId;
        final isPlaying = pb.phase == PlaybackPhase.playing;

        return FeedEntrance(
          padding: EdgeInsets.fromLTRB(horizontalPad, 4, horizontalPad, 40),
          children: [
            Text(
              strings.navExplore,
              style: const TextStyle(
                fontSize: 30,
                fontWeight: FontWeight.w700,
                letterSpacing: -0.9,
                color: AppColors.textPrimary,
              ),
            ),
            const SizedBox(height: 4),
            Text(
              strings.exploreSubtitle,
              style: const TextStyle(fontSize: 14, color: AppColors.textMuted),
            ),
            const SizedBox(height: 24),
            if (visibleRows.isEmpty)
              Padding(
                padding: const EdgeInsets.symmetric(vertical: 40),
                child: Center(
                  child: Text(
                    widget.filterQuery.trim().isNotEmpty
                        ? strings.filterNoMatches(widget.filterQuery.trim())
                        : strings.loading,
                    style: const TextStyle(color: AppColors.textMuted),
                  ),
                ),
              )
            else
              for (var i = 0; i < visibleRows.length; i++) ...[
                _ExploreShelfRow(
                  key: ValueKey('explore_${i}_${visibleRows[i].title}'),
                  appState: app,
                  row: visibleRows[i],
                  strings: strings,
                  accentColor: palette.accent,
                  activeVideoId: activeVideoId,
                  isPlaying: isPlaying,
                  onTapItem: _handleItemTap,
                  onTogglePlayPause: app.playback.togglePlayPause,
                ),
                const SizedBox(height: 28),
              ],
            if (feed != null &&
                feed.continuation != null &&
                feed.continuation!.isNotEmpty &&
                widget.filterQuery.isEmpty)
              Center(
                child: OutlinedButton.icon(
                  onPressed: lib.exploreLoadingMore
                      ? null
                      : lib.loadMoreExplore,
                  icon: lib.exploreLoadingMore
                      ? const BeatIndicator.compact(size: 14)
                      : const Icon(SonaIcons.collapseDown, size: 18),
                  label: Text(
                    lib.exploreLoadingMore
                        ? strings.loadingMore
                        : strings.loadMore,
                  ),
                ),
              ),
          ],
        );
      },
    );
  }
}

final class _ExploreShelfRow extends StatefulWidget {
  const _ExploreShelfRow({
    super.key,
    required this.appState,
    required this.row,
    required this.strings,
    required this.accentColor,
    required this.activeVideoId,
    required this.isPlaying,
    required this.onTapItem,
    required this.onTogglePlayPause,
  });

  final AppState appState;
  final FeedRow row;
  final AppStrings strings;
  final Color accentColor;
  final String? activeVideoId;
  final bool isPlaying;
  final Future<void> Function(FeedItem item) onTapItem;
  final VoidCallback onTogglePlayPause;

  @override
  State<_ExploreShelfRow> createState() => _ExploreShelfRowState();
}

final class _ExploreShelfRowState extends State<_ExploreShelfRow> {
  final ScrollController _controller = ScrollController();
  bool _canLeft = false;
  bool _canRight = false;

  @override
  void initState() {
    super.initState();
    _controller.addListener(_sync);
    WidgetsBinding.instance.addPostFrameCallback((_) => _sync());
  }

  @override
  void dispose() {
    _controller.removeListener(_sync);
    _controller.dispose();
    super.dispose();
  }

  void _sync() {
    if (!mounted || !_controller.hasClients) return;
    final pos = _controller.position;
    final l = pos.pixels > 4.0;
    final r = pos.pixels < (pos.maxScrollExtent - 4.0);
    if (l != _canLeft || r != _canRight) {
      setState(() {
        _canLeft = l;
        _canRight = r;
      });
    }
  }

  void _scrollBy(double delta) {
    if (!_controller.hasClients) return;
    final pos = _controller.position;
    _controller.animateTo(
      (pos.pixels + delta).clamp(0.0, pos.maxScrollExtent),
      duration: const Duration(milliseconds: 300),
      curve: Curves.easeOutCubic,
    );
  }

  @override
  Widget build(BuildContext context) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Row(
          children: [
            Expanded(
              child: Text(
                widget.strings.localizeShelfTitle(widget.row.title),
                maxLines: 1,
                overflow: TextOverflow.ellipsis,
                style: const TextStyle(
                  fontSize: 20,
                  fontWeight: FontWeight.w700,
                  letterSpacing: -0.4,
                  color: AppColors.textPrimary,
                ),
              ),
            ),
            const SizedBox(width: 12),
            _ArrowBtn(
              icon: SonaIcons.back,
              enabled: _canLeft,
              onPressed: () => _scrollBy(-576),
            ),
            const SizedBox(width: 6),
            _ArrowBtn(
              icon: SonaIcons.forward,
              enabled: _canRight,
              onPressed: () => _scrollBy(576),
            ),
          ],
        ),
        const SizedBox(height: 14),
        SizedBox(
          height: 264,
          child: NotificationListener<ScrollMetricsNotification>(
            onNotification: (_) {
              _sync();
              return false;
            },
            child: ListView.separated(
              controller: _controller,
              scrollDirection: Axis.horizontal,
              itemCount: widget.row.items.length,
              separatorBuilder: (_, _) => const SizedBox(width: 8),
              itemBuilder: (context, index) {
                final item = widget.row.items[index];
                final track = item is FeedTrack ? item.track : null;
                final isActive =
                    track != null && track.videoId == widget.activeVideoId;
                return _ExploreCard(
                  appState: widget.appState,
                  item: item,
                  strings: widget.strings,
                  accentColor: widget.accentColor,
                  isActive: isActive,
                  isPlaying: isActive && widget.isPlaying,
                  onTap: () {
                    if (isActive) {
                      widget.onTogglePlayPause();
                    } else {
                      widget.onTapItem(item);
                    }
                  },
                );
              },
            ),
          ),
        ),
      ],
    );
  }
}

final class _ArrowBtn extends StatelessWidget {
  const _ArrowBtn({
    required this.icon,
    required this.enabled,
    required this.onPressed,
  });

  final IconData icon;
  final bool enabled;
  final VoidCallback onPressed;

  @override
  Widget build(BuildContext context) {
    return Opacity(
      opacity: enabled ? 1.0 : 0.35,
      child: InkWell(
        onTap: enabled ? onPressed : null,
        borderRadius: BorderRadius.circular(999),
        child: Container(
          width: 36,
          height: 36,
          decoration: BoxDecoration(
            shape: BoxShape.circle,
            color: AppColors.card,
            border: Border.all(color: AppColors.border),
          ),
          child: Icon(icon, size: 20, color: AppColors.textPrimary),
        ),
      ),
    );
  }
}

final class _ExploreCard extends StatefulWidget {
  const _ExploreCard({
    required this.appState,
    required this.item,
    required this.strings,
    required this.accentColor,
    required this.isActive,
    required this.isPlaying,
    required this.onTap,
  });

  final AppState appState;
  final FeedItem item;
  final AppStrings strings;
  final Color accentColor;
  final bool isActive;
  final bool isPlaying;
  final VoidCallback onTap;

  @override
  State<_ExploreCard> createState() => _ExploreCardState();
}

final class _ExploreCardState extends State<_ExploreCard> {
  bool _hovered = false;

  @override
  Widget build(BuildContext context) {
    final isRound = widget.item is FeedArtist;
    final isVideo =
        widget.item is FeedTrack && (widget.item as FeedTrack).track.isVideo;
    final cardWidth = isVideo ? 292.0 : 184.0;
    final artWidth = isVideo ? 272.0 : 164.0;
    const artHeight = 164.0;
    final artRadius = isRound ? 999.0 : 8.0;
    final (title, subtitle, thumbUrl) = switch (widget.item) {
      FeedTrack(:final track) => (
        widget.strings.localizeItemTitle(track.title),
        widget.strings.localizeArtist(
          track.artistLabel,
          fallback: track.subtitle ?? widget.strings.itemTrack,
        ),
        pickBestThumbnailUrl(track.thumbnails, videoId: track.videoId),
      ),
      FeedAlbum(
        :final album,
        :final subtitle,
        :final artistName,
        :final thumbnails,
      ) =>
        (
          widget.strings.localizeItemTitle(album.name),
          (subtitle != null && subtitle.isNotEmpty)
              ? subtitle
              : (artistName != null && artistName.isNotEmpty)
              ? artistName
              : widget.strings.itemAlbum,
          pickBestThumbnailUrl(thumbnails),
        ),
      FeedArtist(:final name, :final subtitle, :final thumbnails) => (
        name,
        (subtitle != null && subtitle.isNotEmpty)
            ? subtitle
            : widget.strings.itemArtist,
        pickBestThumbnailUrl(thumbnails),
      ),
      FeedPlaylist(:final title, :final subtitle, :final thumbnails) => (
        widget.strings.localizeItemTitle(title),
        (subtitle != null && subtitle.isNotEmpty)
            ? subtitle
            : widget.strings.itemPlaylist,
        pickBestThumbnailUrl(thumbnails),
      ),
    };

    final showPlay = _hovered || widget.isActive;

    return MouseRegion(
      cursor: SystemMouseCursors.click,
      onEnter: (_) => setState(() => _hovered = true),
      onExit: (_) => setState(() => _hovered = false),
      child: GestureDetector(
        behavior: HitTestBehavior.opaque,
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
          duration: const Duration(milliseconds: 150),
          width: cardWidth,
          padding: const EdgeInsets.all(10),
          decoration: BoxDecoration(
            color: (_hovered || widget.isActive)
                ? AppColors.card
                : Colors.transparent,
            borderRadius: BorderRadius.circular(8),
          ),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              SizedBox(
                width: artWidth,
                height: artHeight,
                child: Stack(
                  fit: StackFit.expand,
                  children: [
                    TrackArtwork(
                      url: thumbUrl,
                      size: artHeight,
                      width: artWidth,
                      height: artHeight,
                      borderRadius: artRadius,
                      fallbackIcon: isVideo
                          ? SonaIcons.videoMode
                          : SonaIcons.musicNote,
                    ),
                    SquareCoverHoverOverlay(
                      visible: showPlay,
                      isPlaying: widget.isPlaying,
                      moreTooltip: widget.strings.actionMore,
                      style: widget.item is FeedTrack
                          ? CoverOverlayStyle.centeredTrack
                          : CoverOverlayStyle.cornerCollection,
                      borderRadius: artRadius,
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
                  fontSize: 13,
                  height: 1.35,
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
