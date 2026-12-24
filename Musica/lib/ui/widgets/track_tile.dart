/// YouTube Music-style track row with thumbnail play-triangle overlay and hover `👍 👎 ⋮` actions (Screenshot #1).
///
/// Ownership: `lib/ui/widgets/`. NEVER imports `lib/core/`.
library;

import 'package:material_ui/material_ui.dart';
import 'package:ytmusic_client/state/models/models.dart';
import 'package:ytmusic_client/ui/i18n/app_strings.dart';
import 'package:ytmusic_client/ui/theme/app_theme.dart';
import 'package:ytmusic_client/ui/theme/formatters.dart';
import 'package:ytmusic_client/ui/theme/sona_icons.dart';
import 'package:ytmusic_client/ui/widgets/beat_indicator.dart';
import 'package:ytmusic_client/ui/widgets/playing_bars_indicator.dart';
import 'package:ytmusic_client/ui/widgets/track_actions.dart';
import 'package:ytmusic_client/ui/widgets/track_artwork.dart';

final class TrackTile extends StatefulWidget {
  const TrackTile({
    super.key,
    required this.track,
    required this.accentColor,
    required this.onTap,
    this.isCurrent = false,
    this.isPlaying = false,
    this.downloadStatus,
    this.onDownloadTap,
    this.rating = TrackRating.none,
    this.strings,
    this.onLike,
    this.onDislike,
    this.onMoreTap,
    this.trailing,
    this.hoverTrailing,
    this.artworkSize = 44,
    this.indexLabel,
    this.reorderIndex,
  });

  final Track track;
  final Color accentColor;
  final VoidCallback onTap;
  final bool isCurrent;
  final bool isPlaying;
  final DownloadStatus? downloadStatus;
  final VoidCallback? onDownloadTap;
  final TrackRating rating;
  final AppStrings? strings;
  final VoidCallback? onLike;
  final VoidCallback? onDislike;
  final void Function(Offset globalPos)? onMoreTap;
  final Widget? trailing;
  final Widget? hoverTrailing;
  final double artworkSize;
  final int? indexLabel;
  final int? reorderIndex;

  @override
  State<TrackTile> createState() => _TrackTileState();
}

final class _TrackTileState extends State<TrackTile> {
  bool _hovered = false;

  @override
  Widget build(BuildContext context) {
    final bgColor = widget.isCurrent
        ? widget.accentColor.withValues(alpha: 0.12)
        : (_hovered ? AppColors.cardHover : Colors.transparent);

    final hasYtHoverActions =
        widget.strings != null &&
        widget.onLike != null &&
        widget.onDislike != null &&
        widget.onMoreTap != null;
    final showHoverActions =
        _hovered && (hasYtHoverActions || widget.hoverTrailing != null);

    final subtitleParts = <String>[
      if (widget.track.artistLabel.isNotEmpty)
        widget.strings != null
            ? widget.strings!.localizeArtist(widget.track.artistLabel)
            : widget.track.artistLabel
      else
        widget.track.videoId,
      if (widget.track.album != null && widget.track.album!.name.isNotEmpty)
        widget.track.album!.name,
    ];

    return MouseRegion(
      cursor: SystemMouseCursors.click,
      onEnter: (_) => setState(() => _hovered = true),
      onExit: (_) => setState(() => _hovered = false),
      child: Material(
        color: bgColor,
        borderRadius: BorderRadius.circular(8),
        child: InkWell(
          onSecondaryTapDown: (d) => widget.onMoreTap?.call(d.globalPosition),
          onTap: widget.onTap,
          borderRadius: BorderRadius.circular(8),
          child: Padding(
            padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 7),
            child: Row(
              children: [
                if (widget.indexLabel != null) ...[
                  SizedBox(
                    width: 24,
                    child: widget.isCurrent
                        ? Center(
                            child: PlayingBarsIndicator(
                              color: widget.accentColor,
                              playing: widget.isPlaying,
                              size: 13,
                            ),
                          )
                        : Text(
                            '${widget.indexLabel}',
                            textAlign: TextAlign.center,
                            style: const TextStyle(
                              fontSize: 11.5,
                              fontFeatures: AppTheme.tabularNums,
                              color: AppColors.textDim,
                            ),
                          ),
                  ),
                  const SizedBox(width: 6),
                ],

                // Thumbnail with YouTube Music hover play-triangle overlay (Screenshot #1)
                SizedBox(
                  width: widget.artworkSize,
                  height: widget.artworkSize,
                  child: Stack(
                    fit: StackFit.expand,
                    children: [
                      TrackArtwork(
                        url: pickBestThumbnailUrl(
                          widget.track.thumbnails,
                          videoId: widget.track.videoId,
                        ),
                        size: widget.artworkSize,
                        borderRadius: 6,
                      ),
                      if (_hovered || widget.isCurrent)
                        ClipRRect(
                          borderRadius: BorderRadius.circular(6),
                          child: Container(
                            color: Colors.black.withValues(alpha: 0.56),
                            alignment: Alignment.center,
                            child: Icon(
                              widget.isCurrent && widget.isPlaying
                                  ? SonaIcons.pause
                                  : SonaIcons.play,
                              size: widget.artworkSize * 0.44,
                              color: AppColors.textPrimary,
                            ),
                          ),
                        ),
                    ],
                  ),
                ),
                const SizedBox(width: 12),

                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    mainAxisSize: MainAxisSize.min,
                    children: [
                      Text(
                        widget.track.title,
                        maxLines: 1,
                        overflow: TextOverflow.ellipsis,
                        style: TextStyle(
                          fontSize: 13.5,
                          fontWeight: FontWeight.w600,
                          color: widget.isCurrent
                              ? widget.accentColor
                              : AppColors.textPrimary,
                        ),
                      ),
                      const SizedBox(height: 2),
                      Text(
                        subtitleParts.join(' · '),
                        maxLines: 1,
                        overflow: TextOverflow.ellipsis,
                        style: const TextStyle(
                          fontSize: 12,
                          color: AppColors.textMuted,
                        ),
                      ),
                    ],
                  ),
                ),

                if (showHoverActions && hasYtHoverActions) ...[
                  const SizedBox(width: 8),
                  TrackRowHoverActions(
                    rating: widget.rating,
                    strings: widget.strings!,
                    onLike: widget.onLike!,
                    onDislike: widget.onDislike!,
                    onMoreTap: widget.onMoreTap!,
                  ),
                ] else ...[
                  if (widget.track.duration > Duration.zero &&
                      !(widget.hoverTrailing != null && _hovered)) ...[
                    const SizedBox(width: 8),
                    Text(
                      formatClockDuration(widget.track.duration),
                      style: const TextStyle(
                        fontSize: 11.5,
                        fontFeatures: AppTheme.tabularNums,
                        color: AppColors.textDim,
                      ),
                    ),
                  ],
                  if (widget.onDownloadTap != null &&
                      widget.downloadStatus == DownloadStatus.completed) ...[
                    const SizedBox(width: 6),
                    const Icon(
                      SonaIcons.downloaded,
                      size: 15,
                      color: AppColors.statusGreen,
                    ),
                  ] else if (widget.onDownloadTap != null &&
                      (widget.downloadStatus == DownloadStatus.downloading ||
                          widget.downloadStatus == DownloadStatus.queued)) ...[
                    const SizedBox(width: 6),
                    const BeatIndicator.compact(size: 13),
                  ],
                  if (widget.hoverTrailing != null && _hovered) ...[
                    const SizedBox(width: 4),
                    widget.hoverTrailing!,
                  ] else if (widget.trailing != null) ...[
                    const SizedBox(width: 4),
                    widget.trailing!,
                  ],
                ],
              ],
            ),
          ),
        ),
      ),
    );
  }
}
