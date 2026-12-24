/// Dedicated YouTube Music-style Artist Page (`#000000` canvas):
/// Hero artwork + subscriber subtitle + Play/Shuffle buttons, playable Popular Songs
/// list with hover `👍 👎 ⋮`, and horizontal shelves (Albums, Singles, 16:9 Videos,
/// clickable Related Artists).
///
/// Ownership: `lib/ui/screens/`. Uses `package:material_ui/material_ui.dart` and `lib/state/` only.
/// NEVER imports `lib/core/`.
library;

import 'package:material_ui/material_ui.dart';
import 'package:ytmusic_client/ui/widgets/motion/notice_stack.dart';
import 'package:ytmusic_client/ui/widgets/motion/feed_entrance.dart';
import 'package:ytmusic_client/state/app_state.dart';
import 'package:ytmusic_client/state/models/models.dart';
import 'package:ytmusic_client/ui/i18n/app_strings.dart';
import 'package:ytmusic_client/ui/theme/app_theme.dart';
import 'package:ytmusic_client/ui/theme/sona_icons.dart';
import 'package:ytmusic_client/ui/theme/formatters.dart';
import 'package:ytmusic_client/ui/widgets/beat_indicator.dart';
import 'package:ytmusic_client/ui/widgets/track_actions.dart';
import 'package:ytmusic_client/ui/widgets/track_artwork.dart';

final class ArtistDetailScreen extends StatelessWidget {
  const ArtistDetailScreen({
    super.key,
    required this.appState,
    required this.strings,
    required this.onOpenPlaylist,
  });

  final AppState appState;
  final AppStrings strings;
  final ValueChanged<LibraryPlaylist> onOpenPlaylist;

  Future<void> _handleShelfItemTap(FeedItem item) async {
    switch (item) {
      case FeedTrack(:final track):
        await appState.queue.startRadio(track, autoPlay: true);
      case FeedArtist(:final browseId, :final name):
        await appState.library.openArtist(browseId: browseId, artistName: name);
      case FeedAlbum(:final browseId, :final album, :final subtitle):
        onOpenPlaylist(
          LibraryPlaylist(
            browseId: browseId,
            title: album.name,
            subtitle: subtitle ?? '',
          ),
        );
      case FeedPlaylist(:final browseId, :final title, :final subtitle):
        onOpenPlaylist(
          LibraryPlaylist(
            browseId: browseId,
            title: title,
            subtitle: subtitle ?? '',
          ),
        );
    }
  }

  @override
  Widget build(BuildContext context) {
    return AnimatedBuilder(
      animation: Listenable.merge([
        appState.library,
        appState.playback.transport,
        appState.downloads,
        appState.palette,
      ]),
      builder: (context, _) {
        final lib = appState.library;
        final pb = appState.playback.snapshot;
        final palette = AppPaletteColors.of(context, appState.palette.palette);
        final page = lib.activeArtist;
        final width = MediaQuery.sizeOf(context).width;
        final isCompact = width < 720;
        final padH = isCompact ? 14.0 : 28.0;

        if (lib.activeArtistLoading &&
            (page == null ||
                (lib.activeArtistRequestedName != null &&
                    page.name.toLowerCase() !=
                        lib.activeArtistRequestedName!.toLowerCase()))) {
          return Center(
            child: BeatIndicator(
              color: palette.accent,
              label: lib.activeArtistRequestedName ?? strings.loading,
              showTimer: true,
            ),
          );
        }

        if (lib.activeArtistError != null && page == null) {
          return Center(
            child: ConstrainedBox(
              constraints: const BoxConstraints(maxWidth: 440),
              child: Container(
                margin: const EdgeInsets.all(24),
                padding: const EdgeInsets.all(24),
                decoration: BoxDecoration(
                  color: AppColors.card,
                  borderRadius: BorderRadius.circular(14),
                  border: Border.all(color: AppColors.border),
                ),
                child: Column(
                  mainAxisSize: MainAxisSize.min,
                  children: [
                    const Icon(
                      SonaIcons.artist,
                      size: 38,
                      color: AppColors.textMuted,
                    ),
                    const SizedBox(height: 12),
                    Text(
                      strings.artistLoadErrorTitle,
                      style: const TextStyle(
                        fontSize: 16,
                        fontWeight: FontWeight.w700,
                        color: AppColors.textPrimary,
                      ),
                    ),
                    const SizedBox(height: 6),
                    Text(
                      lib.activeArtistError!.userMessage,
                      textAlign: TextAlign.center,
                      style: const TextStyle(
                        fontSize: 13,
                        color: AppColors.textMuted,
                      ),
                    ),
                    const SizedBox(height: 16),
                    FilledButton(
                      onPressed: () {
                        final req = lib.activeArtistRequestedName;
                        if (req != null && req.isNotEmpty) {
                          lib.openArtist(artistName: req);
                        }
                      },
                      child: Text(strings.retry),
                    ),
                  ],
                ),
              ),
            ),
          );
        }

        if (page == null) {
          return const SizedBox.shrink();
        }

        final heroThumb = pickBestThumbnailUrl(page.thumbnails);
        final activeVideoId = pb.track?.videoId;
        final isPlaying = pb.phase == PlaybackPhase.playing;

        return FeedEntrance(
          key: const Key('artist_detail_screen'),
          padding: EdgeInsets.fromLTRB(padH, 8, padH, 44),
          children: [
            // Hero Header
            Container(
              padding: EdgeInsets.all(isCompact ? 16 : 24),
              decoration: BoxDecoration(
                color: AppColors.card,
                borderRadius: BorderRadius.circular(16),
                border: Border.all(color: AppColors.border),
              ),
              child: isCompact
                  ? Column(
                      crossAxisAlignment: CrossAxisAlignment.center,
                      children: [
                        TrackArtwork(
                          url: heroThumb,
                          size: 128,
                          borderRadius: 999,
                          fallbackIcon: SonaIcons.artist,
                        ),
                        const SizedBox(height: 16),
                        _buildHeroInfo(page, palette, centered: true),
                      ],
                    )
                  : Row(
                      crossAxisAlignment: CrossAxisAlignment.center,
                      children: [
                        TrackArtwork(
                          url: heroThumb,
                          size: 152,
                          borderRadius: 999,
                          fallbackIcon: SonaIcons.artist,
                        ),
                        const SizedBox(width: 24),
                        Expanded(
                          child: _buildHeroInfo(page, palette, centered: false),
                        ),
                      ],
                    ),
            ),
            const SizedBox(height: 28),

            // Top Songs ("Popular Songs")
            if (page.topSongs.isNotEmpty) ...[
              Text(
                strings.artistTopSongs,
                style: const TextStyle(
                  fontSize: 20,
                  fontWeight: FontWeight.w700,
                  letterSpacing: -0.4,
                  color: AppColors.textPrimary,
                ),
              ),
              const SizedBox(height: 12),
              for (var i = 0; i < page.topSongs.length; i++)
                _ArtistSongRow(
                  appState: appState,
                  strings: strings,
                  track: page.topSongs[i],
                  rank: i + 1,
                  accentColor: palette.accent,
                  isActive: page.topSongs[i].videoId == activeVideoId,
                  isPlaying:
                      page.topSongs[i].videoId == activeVideoId && isPlaying,
                  onTap: () {
                    if (page.topSongs[i].videoId == activeVideoId) {
                      appState.playback.togglePlayPause();
                    } else {
                      final ordered = <Track>[
                        ...page.topSongs.sublist(i),
                        ...page.topSongs.sublist(0, i),
                      ];
                      appState.queue.loadTracks(
                        ordered,
                        origin: QueueOrigin.search,
                        sourceLabel: page.name,
                      );
                    }
                  },
                ),
              const SizedBox(height: 28),
            ],

            // Horizontal Shelves (Albums, Singles, Videos, Related Artists)
            for (final row in page.shelves) ...[
              Text(
                strings.localizeShelfTitle(row.title),
                style: const TextStyle(
                  fontSize: 20,
                  fontWeight: FontWeight.w700,
                  letterSpacing: -0.4,
                  color: AppColors.textPrimary,
                ),
              ),
              const SizedBox(height: 12),
              SizedBox(
                height: 266,
                child: ListView.separated(
                  scrollDirection: Axis.horizontal,
                  itemCount: row.items.length,
                  separatorBuilder: (_, _) => const SizedBox(width: 10),
                  itemBuilder: (context, idx) {
                    final item = row.items[idx];
                    final track = item is FeedTrack ? item.track : null;
                    final isActive =
                        track != null && track.videoId == activeVideoId;
                    return _ArtistShelfCard(
                      appState: appState,
                      item: item,
                      strings: strings,
                      accentColor: palette.accent,
                      isActive: isActive,
                      isPlaying: isActive && isPlaying,
                      onTap: () => _handleShelfItemTap(item),
                    );
                  },
                ),
              ),
              const SizedBox(height: 26),
            ],
          ],
        );
      },
    );
  }

  Widget _buildHeroInfo(
    ArtistPage page,
    AppPaletteColors palette, {
    required bool centered,
  }) {
    final align = centered
        ? CrossAxisAlignment.center
        : CrossAxisAlignment.start;
    return Column(
      crossAxisAlignment: align,
      mainAxisSize: MainAxisSize.min,
      children: [
        Text(
          page.name,
          textAlign: centered ? TextAlign.center : TextAlign.left,
          style: const TextStyle(
            fontSize: 30,
            fontWeight: FontWeight.w800,
            letterSpacing: -0.8,
            color: AppColors.textPrimary,
          ),
        ),
        if (page.subtitle != null && page.subtitle!.isNotEmpty) ...[
          const SizedBox(height: 6),
          Text(
            page.subtitle!,
            textAlign: centered ? TextAlign.center : TextAlign.left,
            style: const TextStyle(fontSize: 13.5, color: AppColors.textMuted),
          ),
        ],
        if (page.description != null && page.description!.isNotEmpty) ...[
          const SizedBox(height: 10),
          Text(
            page.description!,
            maxLines: 3,
            overflow: TextOverflow.ellipsis,
            textAlign: centered ? TextAlign.center : TextAlign.left,
            style: const TextStyle(
              fontSize: 13,
              height: 1.45,
              color: AppColors.textMuted,
            ),
          ),
        ],
        const SizedBox(height: 16),
        Wrap(
          spacing: 10,
          runSpacing: 8,
          alignment: centered ? WrapAlignment.center : WrapAlignment.start,
          children: [
            if (appState.library.subscriptionStatus(page)
                case final bool subscribed)
              Builder(
                builder: (context) => OutlinedButton(
                  key: const ValueKey('artist-follow'),
                  onPressed: appState.library.subscriptionPending(page)
                      ? null
                      : () async {
                          final ok = await appState.library.followArtist(
                            page,
                            !subscribed,
                          );
                          if (!ok && context.mounted) {
                            AppToastHost.show(
                              context,
                              message: strings.writeFailure,
                            );
                          }
                        },
                  child: Text(subscribed ? strings.unfollow : strings.follow),
                ),
              ),
            if (page.topSongs.isNotEmpty)
              FilledButton.icon(
                onPressed: () => appState.queue.loadTracks(
                  page.topSongs,
                  origin: QueueOrigin.search,
                ),
                icon: const Icon(SonaIcons.play, size: 19),
                label: Text(strings.playAction),
              ),
            if (page.topSongs.length > 1)
              OutlinedButton.icon(
                onPressed: () {
                  final shuffled = List<Track>.of(page.topSongs)..shuffle();
                  appState.queue.loadTracks(
                    shuffled,
                    origin: QueueOrigin.search,
                  );
                },
                icon: const Icon(SonaIcons.shuffle, size: 17),
                label: Text(strings.artistShuffle),
              ),
            if (page.topSongs.isNotEmpty)
              OutlinedButton.icon(
                onPressed: () => appState.queue.startRadio(page.topSongs.first),
                icon: const Icon(SonaIcons.radio, size: 17),
                label: Text(strings.artistRadio),
              ),
          ],
        ),
      ],
    );
  }
}

final class _ArtistSongRow extends StatefulWidget {
  const _ArtistSongRow({
    required this.appState,
    required this.strings,
    required this.track,
    required this.rank,
    required this.accentColor,
    required this.isActive,
    required this.isPlaying,
    required this.onTap,
  });

  final AppState appState;
  final AppStrings strings;
  final Track track;
  final int rank;
  final Color accentColor;
  final bool isActive;
  final bool isPlaying;
  final VoidCallback onTap;

  @override
  State<_ArtistSongRow> createState() => _ArtistSongRowState();
}

final class _ArtistSongRowState extends State<_ArtistSongRow> {
  bool _hovered = false;

  @override
  Widget build(BuildContext context) {
    final track = widget.track;
    final thumbUrl = pickBestThumbnailUrl(
      track.thumbnails,
      videoId: track.videoId,
    );
    final downloaded = widget.appState.downloads.isDownloaded(track.videoId);

    return MouseRegion(
      cursor: SystemMouseCursors.click,
      onEnter: (_) => setState(() => _hovered = true),
      onExit: (_) => setState(() => _hovered = false),
      child: GestureDetector(
        onSecondaryTapDown: (d) => showTrackContextMenu(
          context: context,
          globalPosition: d.globalPosition,
          appState: widget.appState,
          strings: widget.strings,
          track: track,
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
                width: 24,
                child: Text(
                  '${widget.rank}',
                  textAlign: TextAlign.right,
                  style: const TextStyle(
                    fontFamily: 'monospace',
                    fontSize: 12.5,
                    color: AppColors.textDim,
                  ),
                ),
              ),
              const SizedBox(width: 12),
              SizedBox(
                width: 44,
                height: 44,
                child: Stack(
                  fit: StackFit.expand,
                  children: [
                    TrackArtwork(url: thumbUrl, size: 44, borderRadius: 6),
                    if (_hovered || widget.isActive)
                      Container(
                        decoration: BoxDecoration(
                          color: Colors.black.withValues(alpha: 0.52),
                          borderRadius: BorderRadius.circular(6),
                        ),
                        child: Icon(
                          widget.isPlaying ? SonaIcons.pause : SonaIcons.play,
                          size: 20,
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
                    Text(
                      track.title,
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
                    const SizedBox(height: 2),
                    Text(
                      track.subtitle ??
                          widget.strings.localizeArtist(
                            track.artistLabel,
                            fallback: widget.strings.itemTrack,
                          ),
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
              if (_hovered || downloaded)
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
              if (_hovered)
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
              else if (track.duration > Duration.zero)
                Padding(
                  padding: const EdgeInsets.only(left: 8, right: 6),
                  child: Text(
                    formatClockDuration(track.duration),
                    style: const TextStyle(
                      fontFamily: 'monospace',
                      fontSize: 12,
                      color: AppColors.textDim,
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

final class _ArtistShelfCard extends StatefulWidget {
  const _ArtistShelfCard({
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
  State<_ArtistShelfCard> createState() => _ArtistShelfCardState();
}

final class _ArtistShelfCardState extends State<_ArtistShelfCard> {
  bool _hovered = false;

  @override
  Widget build(BuildContext context) {
    final isRound = widget.item is FeedArtist;
    final isVideo = widget.item.isVideo;
    const double artH = 176.0;
    final double artW = isVideo ? 312.0 : artH;
    final double radius = isRound ? 999.0 : 8.0;

    final (title, subtitle, thumbUrl) = switch (widget.item) {
      FeedTrack(:final track) => (
        widget.strings.localizeItemTitle(track.title),
        track.subtitle ??
            widget.strings.localizeArtist(
              track.artistLabel,
              fallback: widget.strings.itemTrack,
            ),
        pickBestThumbnailUrl(track.thumbnails, videoId: track.videoId),
      ),
      FeedAlbum(:final album, :final thumbnails, :final subtitle) => (
        widget.strings.localizeItemTitle(album.name),
        subtitle ??
            (album.year != null
                ? '${widget.strings.itemAlbum} · ${album.year}'
                : widget.strings.itemAlbum),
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
          duration: const Duration(milliseconds: 140),
          width: artW + 20,
          padding: const EdgeInsets.all(10),
          decoration: BoxDecoration(
            color: (_hovered || widget.isActive)
                ? AppColors.cardHover
                : Colors.transparent,
            borderRadius: BorderRadius.circular(10),
          ),
          child: Column(
            crossAxisAlignment: isRound
                ? CrossAxisAlignment.center
                : CrossAxisAlignment.start,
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
                      borderRadius: radius,
                      fallbackIcon: isRound
                          ? SonaIcons.artist
                          : (isVideo
                                ? SonaIcons.videoMode
                                : SonaIcons.musicNote),
                    ),
                    SquareCoverHoverOverlay(
                      visible: _hovered || widget.isActive,
                      isPlaying: widget.isPlaying,
                      moreTooltip: widget.strings.actionMore,
                      style: widget.item is FeedTrack
                          ? CoverOverlayStyle.centeredTrack
                          : CoverOverlayStyle.cornerCollection,
                      borderRadius: radius,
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
                textAlign: isRound ? TextAlign.center : TextAlign.left,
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
                textAlign: isRound ? TextAlign.center : TextAlign.left,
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
