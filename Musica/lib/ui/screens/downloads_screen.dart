/// Offline Downloads management screen matching `docsui_reference.html` (Screenshot #5).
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
import 'package:ytmusic_client/ui/widgets/track_actions.dart';
import 'package:ytmusic_client/ui/widgets/download_progress.dart';
import 'package:ytmusic_client/ui/widgets/track_artwork.dart';

final class DownloadsScreen extends StatefulWidget {
  const DownloadsScreen({
    super.key,
    required this.appState,
    required this.strings,
    required this.filterQuery,
    required this.onOpenNowPlaying,
  });

  final AppState appState;
  final AppStrings strings;
  final String filterQuery;
  final VoidCallback onOpenNowPlaying;

  @override
  State<DownloadsScreen> createState() => _DownloadsScreenState();
}

final class _DownloadsScreenState extends State<DownloadsScreen> {
  final TextEditingController _videoIdController = TextEditingController();

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (mounted) {
        widget.appState.downloads.refresh();
      }
    });
  }

  @override
  void dispose() {
    _videoIdController.dispose();
    super.dispose();
  }

  Future<void> _submitQuickDownload() async {
    final raw = _videoIdController.text.trim();
    if (raw.isEmpty) return;
    final parsed = widget.appState.links.parse(raw);
    final videoId = parsed.videoId ?? raw;
    await widget.appState.downloads.downloadByVideoId(videoId);
    if (mounted) {
      _videoIdController.clear();
    }
  }

  Future<void> _confirmClearAll(AppStrings strings) async {
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: Text(strings.clearAllConfirmTitle),
        content: Text(
          strings.clearAllConfirmBody,
          style: const TextStyle(color: AppColors.textMuted),
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.of(ctx).pop(false),
            child: Text(strings.cancel),
          ),
          FilledButton(
            style: FilledButton.styleFrom(backgroundColor: AppColors.danger),
            onPressed: () => Navigator.of(ctx).pop(true),
            child: Text(strings.clearAllDownloads),
          ),
        ],
      ),
    );
    if (confirmed == true && mounted) {
      await widget.appState.downloads.clearAll();
    }
  }

  @override
  Widget build(BuildContext context) {
    final app = widget.appState;
    final strings = widget.strings;

    return AnimatedBuilder(
      animation: Listenable.merge([
        app.downloads,
        app.playback.transport,
        app.palette,
        app.settings,
      ]),
      builder: (context, _) {
        final dl = app.downloads;
        final pb = app.playback.snapshot;
        final palette = AppPaletteColors.of(context, app.palette.palette);
        final query = widget.filterQuery.trim().toLowerCase();

        final activeItems = dl.items
            .where((i) => i.isActive || i.status == DownloadStatus.paused)
            .toList();
        final failed = dl.items
            .where((i) => i.status == DownloadStatus.failed)
            .toList();
        final allCompleted = dl.items.where((i) => i.isCompleted).toList();
        final completedItems = query.isEmpty
            ? allCompleted
            : allCompleted
                  .where(
                    (i) =>
                        i.title.toLowerCase().contains(query) ||
                        i.artistLabel.toLowerCase().contains(query) ||
                        i.videoId.toLowerCase().contains(query),
                  )
                  .toList();

        final width = MediaQuery.sizeOf(context).width;
        final isWide = width >= 760;
        final horizontalPad = isWide ? 28.0 : 14.0;
        final sizeCard = _buildDownloadSizeCard(
          strings,
          dl.totalStorageBytes,
          dl.downloadsDirectory,
        );

        final allPaused =
            activeItems.isNotEmpty &&
            activeItems.every((i) => i.status == DownloadStatus.paused);

        return FeedEntrance(
          padding: EdgeInsets.fromLTRB(horizontalPad, 4, horizontalPad, 40),
          children: [
            // Header + Pure-White Primary Pill Button ("Play all offline")
            Wrap(
              spacing: 12,
              runSpacing: 12,
              alignment: WrapAlignment.spaceBetween,
              crossAxisAlignment: WrapCrossAlignment.center,
              children: [
                Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      strings.navDownloads,
                      style: const TextStyle(
                        fontSize: 30,
                        fontWeight: FontWeight.w700,
                        letterSpacing: -0.9,
                        color: AppColors.textPrimary,
                      ),
                    ),
                    const SizedBox(height: 4),
                    Text(
                      strings.downloadsSubtitle,
                      style: const TextStyle(
                        fontSize: 14,
                        color: AppColors.textMuted,
                      ),
                    ),
                  ],
                ),
                Wrap(
                  spacing: 8,
                  runSpacing: 8,
                  children: [
                    _WhitePrimaryButton(
                      icon: SonaIcons.offline,
                      label: strings.playAllOffline,
                      onPressed: allCompleted.isEmpty
                          ? null
                          : () async {
                              await app.queue.loadTracks(
                                allCompleted.map((d) => d.toTrack()).toList(),
                                origin: QueueOrigin.download,
                                autoPlay: true,
                              );
                            },
                    ),
                    if (dl.items.isNotEmpty)
                      _DarkPillButton(
                        icon: SonaIcons.trash,
                        label: strings.clearAllDownloads,
                        onPressed: () => _confirmClearAll(strings),
                      ),
                  ],
                ),
              ],
            ),
            const SizedBox(height: 24),

            if (isWide)
              Row(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Expanded(flex: 14, child: sizeCard),
                  const SizedBox(width: 16),
                  Expanded(flex: 10, child: _buildQuickDownloadCard(strings)),
                ],
              )
            else ...[
              sizeCard,
              const SizedBox(height: 14),
              _buildQuickDownloadCard(strings),
            ],

            DownloadProgress(
              downloads: dl,
              strings: strings,
              accent: palette.accent,
            ),
            // Active Downloads
            if (activeItems.isNotEmpty) ...[
              const SizedBox(height: 22),
              Container(
                padding: const EdgeInsets.all(20),
                decoration: BoxDecoration(
                  color: AppColors.card,
                  borderRadius: BorderRadius.circular(12),
                  border: Border.all(color: AppColors.border),
                ),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Wrap(
                      spacing: 12,
                      runSpacing: 8,
                      alignment: WrapAlignment.spaceBetween,
                      crossAxisAlignment: WrapCrossAlignment.center,
                      children: [
                        RichText(
                          text: TextSpan(
                            style: const TextStyle(
                              fontSize: 15,
                              fontWeight: FontWeight.w700,
                              color: AppColors.textPrimary,
                            ),
                            children: [
                              TextSpan(text: strings.activeDownloads),
                              TextSpan(
                                text: ' · ${activeItems.length}',
                                style: const TextStyle(
                                  color: AppColors.textMuted,
                                  fontWeight: FontWeight.w500,
                                ),
                              ),
                            ],
                          ),
                        ),
                        if (!dl.batchBusy)
                          _DarkPillButton(
                            icon: allPaused ? SonaIcons.play : SonaIcons.pause,
                            label: allPaused
                                ? strings.resumeAll
                                : strings.pauseAll,
                            onPressed: () async {
                              for (final item in activeItems) {
                                if (allPaused) {
                                  await dl.resume(item.videoId);
                                } else if (item.status ==
                                        DownloadStatus.downloading ||
                                    item.status == DownloadStatus.queued) {
                                  await dl.pause(item.videoId);
                                }
                              }
                            },
                          ),
                      ],
                    ),
                    const SizedBox(height: 8),
                    for (var i = 0; i < activeItems.length; i++)
                      _ActiveDownloadRow(
                        item: activeItems[i],
                        strings: strings,
                        accentColor: palette.accent,
                        isWide: isWide,
                        topBorder: i > 0,
                        onPause: () => dl.pause(activeItems[i].videoId),
                        onResume: () => dl.resume(activeItems[i].videoId),
                        onRetry: () => dl.retry(activeItems[i].videoId),
                        onCancel: () => dl.cancel(activeItems[i].videoId),
                      ),
                  ],
                ),
              ),
            ],

            if (failed.isNotEmpty) ...[
              const SizedBox(height: 22),
              Text(
                'Failed downloads · ${failed.length}',
                style: const TextStyle(
                  fontSize: 15,
                  fontWeight: FontWeight.w700,
                ),
              ),
              for (final item in failed)
                _ActiveDownloadRow(
                  item: item,
                  strings: strings,
                  accentColor: palette.accent,
                  isWide: isWide,
                  topBorder: false,
                  failureReason: dl.failureReasonFor(item),
                  onPause: () => dl.pause(item.videoId),
                  onResume: () => dl.resume(item.videoId),
                  onRetry: () => dl.retry(item.videoId),
                  onCancel: () => dl.cancel(item.videoId),
                ),
            ],
            // Offline library (Table Layout matching Screenshot #5)
            const SizedBox(height: 28),
            Wrap(
              spacing: 10,
              runSpacing: 6,
              alignment: WrapAlignment.spaceBetween,
              crossAxisAlignment: WrapCrossAlignment.center,
              children: [
                Text(
                  strings.offlineLibrary,
                  style: const TextStyle(
                    fontSize: 20,
                    fontWeight: FontWeight.w700,
                    letterSpacing: -0.4,
                    color: AppColors.textPrimary,
                  ),
                ),
                Text(
                  strings.trackCountLabel(completedItems.length),
                  style: const TextStyle(
                    fontSize: 13,
                    color: AppColors.textMuted,
                  ),
                ),
              ],
            ),
            const SizedBox(height: 14),

            if (completedItems.isEmpty)
              Container(
                padding: const EdgeInsets.all(28),
                decoration: BoxDecoration(
                  color: AppColors.card,
                  borderRadius: BorderRadius.circular(12),
                  border: Border.all(color: AppColors.border),
                ),
                child: Column(
                  children: [
                    const Icon(
                      SonaIcons.offline,
                      size: 34,
                      color: AppColors.textDim,
                    ),
                    const SizedBox(height: 10),
                    Text(
                      query.isNotEmpty
                          ? strings.filterNoMatches(widget.filterQuery.trim())
                          : strings.downloadsEmptyTitle,
                      textAlign: TextAlign.center,
                      style: Theme.of(context).textTheme.titleMedium,
                    ),
                    if (query.isEmpty) ...[
                      const SizedBox(height: 6),
                      Text(
                        strings.downloadsEmptyBody,
                        textAlign: TextAlign.center,
                        style: const TextStyle(
                          fontSize: 13,
                          color: AppColors.textMuted,
                        ),
                      ),
                    ],
                  ],
                ),
              )
            else
              Column(
                children: [
                  // Table header
                  if (isWide)
                    Container(
                      padding: const EdgeInsets.fromLTRB(10, 0, 10, 10),
                      decoration: const BoxDecoration(
                        border: Border(
                          bottom: BorderSide(color: AppColors.border),
                        ),
                      ),
                      child: Row(
                        children: [
                          const SizedBox(
                            width: 34,
                            child: Text(
                              '#',
                              style: TextStyle(
                                fontSize: 12,
                                fontWeight: FontWeight.w600,
                                color: AppColors.textMuted,
                              ),
                            ),
                          ),
                          Expanded(
                            flex: 5,
                            child: Text(
                              strings.colSong,
                              style: const TextStyle(
                                fontSize: 12,
                                fontWeight: FontWeight.w600,
                                color: AppColors.textMuted,
                              ),
                            ),
                          ),
                          SizedBox(
                            width: 110,
                            child: Text(
                              strings.colQuality,
                              style: const TextStyle(
                                fontSize: 12,
                                fontWeight: FontWeight.w600,
                                color: AppColors.textMuted,
                              ),
                            ),
                          ),
                          SizedBox(
                            width: 84,
                            child: Text(
                              strings.colSize,
                              style: const TextStyle(
                                fontSize: 12,
                                fontWeight: FontWeight.w600,
                                color: AppColors.textMuted,
                              ),
                            ),
                          ),
                          SizedBox(
                            width: 210,
                            child: Text(
                              strings.colAction,
                              textAlign: TextAlign.right,
                              style: const TextStyle(
                                fontSize: 12,
                                fontWeight: FontWeight.w600,
                                color: AppColors.textMuted,
                              ),
                            ),
                          ),
                        ],
                      ),
                    ),
                  for (var i = 0; i < completedItems.length; i++)
                    _CompletedTableRow(
                      index: i + 1,
                      appState: app,
                      item: completedItems[i],
                      strings: strings,
                      accentColor: palette.accent,
                      isWide: isWide,
                      isCurrent: pb.track?.videoId == completedItems[i].videoId,
                      onPlay: () async {
                        await app.queue.loadTracks(
                          [completedItems[i].toTrack()],
                          origin: QueueOrigin.download,
                          autoPlay: true,
                        );
                      },
                      onDelete: () => dl.delete(completedItems[i].videoId),
                    ),
                ],
              ),
          ],
        );
      },
    );
  }

  Widget _buildDownloadSizeCard(
    AppStrings strings,
    int totalBytes,
    String? directory,
  ) {
    return Container(
      padding: const EdgeInsets.all(20),
      decoration: BoxDecoration(
        color: AppColors.card,
        borderRadius: BorderRadius.circular(12),
        border: Border.all(color: AppColors.border),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Wrap(
            spacing: 10,
            runSpacing: 6,
            alignment: WrapAlignment.spaceBetween,
            crossAxisAlignment: WrapCrossAlignment.center,
            children: [
              Text(
                strings.downloadsTotalSize,
                style: const TextStyle(
                  fontSize: 15,
                  fontWeight: FontWeight.w700,
                  color: AppColors.textPrimary,
                ),
              ),
              if (directory != null && directory.isNotEmpty)
                Container(
                  constraints: const BoxConstraints(maxWidth: 260),
                  padding: const EdgeInsets.symmetric(
                    horizontal: 8,
                    vertical: 4,
                  ),
                  decoration: BoxDecoration(
                    borderRadius: BorderRadius.circular(999),
                    border: Border.all(color: AppColors.border),
                  ),
                  child: Row(
                    mainAxisSize: MainAxisSize.min,
                    children: [
                      const Icon(
                        SonaIcons.storage,
                        size: 12,
                        color: AppColors.textMuted,
                      ),
                      const SizedBox(width: 5),
                      Flexible(
                        child: Text(
                          directory,
                          maxLines: 1,
                          overflow: TextOverflow.ellipsis,
                          style: const TextStyle(
                            fontFamily: 'monospace',
                            fontSize: 11,
                            color: AppColors.textMuted,
                          ),
                        ),
                      ),
                    ],
                  ),
                ),
            ],
          ),
          const SizedBox(height: 14),
          Text(
            formatFileBytes(totalBytes, allowKilobytes: false),
            key: const Key('downloads_total_size'),
            style: const TextStyle(
              fontFamily: AppTheme.fontFamily,
              fontFeatures: AppTheme.tabularNums,
              fontSize: 32,
              fontWeight: FontWeight.w700,
              letterSpacing: -1,
              color: AppColors.textPrimary,
            ),
          ),
        ],
      ),
    );
  }

  Widget _buildQuickDownloadCard(AppStrings strings) {
    return Container(
      padding: const EdgeInsets.all(20),
      decoration: BoxDecoration(
        color: AppColors.card,
        borderRadius: BorderRadius.circular(12),
        border: Border.all(color: AppColors.border),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(
            strings.quickDownloadTitle,
            style: const TextStyle(
              fontSize: 15,
              fontWeight: FontWeight.w700,
              color: AppColors.textPrimary,
            ),
          ),
          const SizedBox(height: 6),
          Text(
            strings.quickDownloadSubtitle,
            style: const TextStyle(fontSize: 12.5, color: AppColors.textMuted),
          ),
          const SizedBox(height: 16),
          Row(
            children: [
              Expanded(
                child: TextField(
                  controller: _videoIdController,
                  onSubmitted: (_) => _submitQuickDownload(),
                  style: const TextStyle(fontSize: 13),
                  decoration: InputDecoration(
                    hintText: strings.videoIdInputHint,
                    fillColor: const Color(0xFF141418),
                    isDense: true,
                  ),
                ),
              ),
              const SizedBox(width: 8),
              _DarkPillButton(
                icon: SonaIcons.download,
                label: strings.downloadAction,
                onPressed: _submitQuickDownload,
              ),
            ],
          ),
        ],
      ),
    );
  }
}

final class _ActiveDownloadRow extends StatelessWidget {
  const _ActiveDownloadRow({
    required this.item,
    required this.strings,
    required this.accentColor,
    required this.isWide,
    required this.topBorder,
    this.failureReason,
    required this.onPause,
    required this.onResume,
    required this.onRetry,
    required this.onCancel,
  });

  final DownloadItem item;
  final AppStrings strings;
  final Color accentColor;
  final bool isWide;
  final bool topBorder;
  final String? failureReason;
  final VoidCallback onPause;
  final VoidCallback onResume;
  final VoidCallback onRetry;
  final VoidCallback onCancel;

  @override
  Widget build(BuildContext context) {
    final pct = (item.progress * 100).floor();
    final isFailed = item.status == DownloadStatus.failed;
    final isPaused = item.status == DownloadStatus.paused;
    final statusText = isFailed
        ? (failureReason != null && failureReason!.isNotEmpty
              ? strings.failedWithReason(failureReason!)
              : strings.failedLabel)
        : (isPaused ? strings.pausedLabel : strings.downloadingLabel);
    final pctText = '$pct%';

    final progressBlock = Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        ClipRRect(
          borderRadius: BorderRadius.circular(5),
          child: LinearProgressIndicator(
            value: item.status == DownloadStatus.queued ? null : item.progress,
            minHeight: 5,
            backgroundColor: const Color(0xFF2E2E36),
            valueColor: AlwaysStoppedAnimation<Color>(
              isFailed
                  ? AppColors.danger
                  : (isPaused ? AppColors.textDim : accentColor),
            ),
          ),
        ),
        const SizedBox(height: 6),
        Row(
          children: [
            Expanded(
              child: Text(
                statusText,
                style: const TextStyle(
                  fontSize: 11.5,
                  color: AppColors.textMuted,
                ),
                maxLines: 2,
                overflow: TextOverflow.ellipsis,
              ),
            ),
            const SizedBox(width: 4),
            Text(
              pctText,
              style: const TextStyle(
                fontFamily: 'monospace',
                fontSize: 11.5,
                color: AppColors.textMuted,
              ),
            ),
          ],
        ),
      ],
    );

    final actionButton = isFailed
        ? _DarkPillButton(
            icon: SonaIcons.refresh,
            label: strings.retry,
            onPressed: onRetry,
          )
        : isPaused
        ? _DarkPillButton(
            icon: SonaIcons.play,
            label: strings.resume,
            onPressed: onResume,
          )
        : _DarkPillButton(
            icon: SonaIcons.pause,
            label: strings.pause,
            onPressed: onPause,
          );

    return Container(
      padding: const EdgeInsets.symmetric(vertical: 12),
      decoration: topBorder
          ? const BoxDecoration(
              border: Border(top: BorderSide(color: AppColors.border)),
            )
          : null,
      child: isWide
          ? Row(
              children: [
                TrackArtwork(
                  url: pickBestThumbnailUrl(const [], videoId: item.videoId),
                  size: 44,
                  borderRadius: 5,
                ),
                const SizedBox(width: 14),
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(
                        item.title,
                        maxLines: 1,
                        overflow: TextOverflow.ellipsis,
                        style: const TextStyle(
                          fontSize: 14,
                          fontWeight: FontWeight.w600,
                          color: AppColors.textPrimary,
                        ),
                      ),
                      const SizedBox(height: 2),
                      Text(
                        '${strings.localizeArtist(item.artistLabel)} · ${formatFileBytes(item.totalBytes ?? item.downloadedBytes)}',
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
                const SizedBox(width: 14),
                SizedBox(width: 210, child: progressBlock),
                const SizedBox(width: 14),
                actionButton,
                const SizedBox(width: 4),
                IconButton(
                  tooltip: strings.cancel,
                  onPressed: onCancel,
                  visualDensity: VisualDensity.compact,
                  icon: const Icon(
                    SonaIcons.close,
                    size: 16,
                    color: AppColors.textMuted,
                  ),
                ),
              ],
            )
          : Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Row(
                  children: [
                    Expanded(
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Text(
                            item.title,
                            maxLines: 1,
                            overflow: TextOverflow.ellipsis,
                            style: const TextStyle(
                              fontSize: 13.5,
                              fontWeight: FontWeight.w600,
                              color: AppColors.textPrimary,
                            ),
                          ),
                          Text(
                            '${item.artistLabel} · ${formatFileBytes(item.totalBytes ?? item.downloadedBytes)}',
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
                    actionButton,
                    IconButton(
                      tooltip: strings.cancel,
                      onPressed: onCancel,
                      visualDensity: VisualDensity.compact,
                      icon: const Icon(
                        SonaIcons.close,
                        size: 16,
                        color: AppColors.textMuted,
                      ),
                    ),
                  ],
                ),
                const SizedBox(height: 8),
                progressBlock,
              ],
            ),
    );
  }
}

final class _CompletedTableRow extends StatefulWidget {
  const _CompletedTableRow({
    required this.index,
    required this.appState,
    required this.item,
    required this.strings,
    required this.accentColor,
    required this.isWide,
    required this.isCurrent,
    required this.onPlay,
    required this.onDelete,
  });

  final int index;
  final AppState appState;
  final DownloadItem item;
  final AppStrings strings;
  final Color accentColor;
  final bool isWide;
  final bool isCurrent;
  final VoidCallback onPlay;
  final VoidCallback onDelete;

  @override
  State<_CompletedTableRow> createState() => _CompletedTableRowState();
}

final class _CompletedTableRowState extends State<_CompletedTableRow> {
  bool _hovered = false;

  @override
  Widget build(BuildContext context) {
    final item = widget.item;
    final sizeText = formatFileBytes(item.totalBytes ?? item.downloadedBytes);
    final qualityText = item.bitrate != null && item.bitrate! > 0
        ? '${(item.bitrate! / 1000).round()} kbps'
        : (item.codec?.toUpperCase() ?? 'OPUS');

    return MouseRegion(
      onEnter: (_) => setState(() => _hovered = true),
      onExit: (_) => setState(() => _hovered = false),
      child: AnimatedContainer(
        duration: const Duration(milliseconds: 130),
        padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 9),
        decoration: BoxDecoration(
          color: _hovered
              ? Colors.white.withValues(alpha: 0.04)
              : Colors.transparent,
          borderRadius: BorderRadius.circular(6),
        ),
        child: widget.isWide
            ? Row(
                children: [
                  SizedBox(
                    width: 34,
                    child: Text(
                      '${widget.index}',
                      style: const TextStyle(
                        fontFamily: 'monospace',
                        fontSize: 13,
                        color: AppColors.textMuted,
                      ),
                    ),
                  ),
                  Expanded(
                    flex: 5,
                    child: Row(
                      children: [
                        TrackArtwork(
                          url: pickBestThumbnailUrl(
                            item.toTrack().thumbnails,
                            videoId: item.videoId,
                          ),
                          size: 38,
                          borderRadius: 4,
                        ),
                        const SizedBox(width: 12),
                        Expanded(
                          child: Column(
                            crossAxisAlignment: CrossAxisAlignment.start,
                            children: [
                              Text(
                                item.title,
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
                                widget.strings.localizeArtist(item.artistLabel),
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
                      ],
                    ),
                  ),
                  SizedBox(
                    width: 110,
                    child: Align(
                      alignment: Alignment.centerLeft,
                      child: Container(
                        padding: const EdgeInsets.symmetric(
                          horizontal: 7,
                          vertical: 3,
                        ),
                        decoration: BoxDecoration(
                          borderRadius: BorderRadius.circular(5),
                          border: Border.all(color: AppColors.border),
                        ),
                        child: Text(
                          qualityText,
                          style: const TextStyle(
                            fontSize: 11,
                            fontWeight: FontWeight.w600,
                            color: AppColors.textMuted,
                          ),
                        ),
                      ),
                    ),
                  ),
                  SizedBox(
                    width: 84,
                    child: Text(
                      sizeText,
                      style: const TextStyle(
                        fontFamily: 'monospace',
                        fontSize: 13,
                        color: AppColors.textMuted,
                      ),
                    ),
                  ),
                  SizedBox(
                    width: 210,
                    child: Row(
                      mainAxisAlignment: MainAxisAlignment.end,
                      children: [
                        Flexible(
                          child: _DarkPillButton(
                            icon: SonaIcons.offline,
                            label: widget.strings.playOffline,
                            onPressed: widget.onPlay,
                          ),
                        ),
                        const SizedBox(width: 2),
                        Builder(
                          builder: (btnCtx) => IconButton(
                            tooltip: widget.strings.actionMore,
                            onPressed: () {
                              final box =
                                  btnCtx.findRenderObject() as RenderBox?;
                              if (box == null) return;
                              final pos = box.localToGlobal(
                                box.size.bottomRight(Offset.zero),
                              );
                              showTrackContextMenu(
                                context: btnCtx,
                                globalPosition: pos,
                                appState: widget.appState,
                                strings: widget.strings,
                                track: item.toTrack(),
                              );
                            },
                            visualDensity: VisualDensity.compact,
                            icon: const Icon(
                              SonaIcons.more,
                              size: 16,
                              color: AppColors.textMuted,
                            ),
                          ),
                        ),
                        IconButton(
                          tooltip: widget.strings.delete,
                          onPressed: widget.onDelete,
                          visualDensity: VisualDensity.compact,
                          icon: const Icon(
                            SonaIcons.trash,
                            size: 16,
                            color: AppColors.textDim,
                          ),
                        ),
                      ],
                    ),
                  ),
                ],
              )
            : Row(
                children: [
                  Expanded(
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Text(
                          item.title,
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
                          '${widget.strings.localizeArtist(item.artistLabel)} · $qualityText · $sizeText',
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
                  const SizedBox(width: 8),
                  IconButton(
                    tooltip: widget.strings.playOffline,
                    onPressed: widget.onPlay,
                    icon: const Icon(SonaIcons.play, size: 20),
                  ),
                  Builder(
                    builder: (btnCtx) => IconButton(
                      tooltip: widget.strings.actionMore,
                      onPressed: () {
                        final box = btnCtx.findRenderObject() as RenderBox?;
                        if (box == null) return;
                        final pos = box.localToGlobal(
                          box.size.bottomRight(Offset.zero),
                        );
                        showTrackContextMenu(
                          context: btnCtx,
                          globalPosition: pos,
                          appState: widget.appState,
                          strings: widget.strings,
                          track: item.toTrack(),
                        );
                      },
                      icon: const Icon(
                        SonaIcons.more,
                        size: 18,
                        color: AppColors.textMuted,
                      ),
                    ),
                  ),
                  IconButton(
                    tooltip: widget.strings.delete,
                    onPressed: widget.onDelete,
                    icon: const Icon(
                      SonaIcons.trash,
                      size: 18,
                      color: AppColors.textMuted,
                    ),
                  ),
                ],
              ),
      ),
    );
  }
}

final class _WhitePrimaryButton extends StatelessWidget {
  const _WhitePrimaryButton({
    required this.label,
    required this.onPressed,
    this.icon,
  });

  final String label;
  final VoidCallback? onPressed;
  final IconData? icon;

  @override
  Widget build(BuildContext context) {
    return Opacity(
      opacity: onPressed != null ? 1.0 : 0.45,
      child: InkWell(
        onTap: onPressed,
        borderRadius: BorderRadius.circular(999),
        child: Container(
          height: 36,
          padding: const EdgeInsets.symmetric(horizontal: 14),
          decoration: BoxDecoration(
            color: AppColors.textPrimary,
            borderRadius: BorderRadius.circular(999),
          ),
          child: Row(
            mainAxisSize: MainAxisSize.min,
            children: [
              if (icon != null) ...[
                Icon(icon, size: 15, color: AppColors.bg),
                const SizedBox(width: 8),
              ],
              Flexible(
                child: Text(
                  label,
                  maxLines: 1,
                  overflow: TextOverflow.ellipsis,
                  style: const TextStyle(
                    fontSize: 13,
                    fontWeight: FontWeight.w600,
                    color: AppColors.bg,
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

final class _DarkPillButton extends StatelessWidget {
  const _DarkPillButton({
    required this.label,
    required this.onPressed,
    this.icon,
  });

  final String label;
  final VoidCallback? onPressed;
  final IconData? icon;

  @override
  Widget build(BuildContext context) {
    return InkWell(
      onTap: onPressed,
      borderRadius: BorderRadius.circular(999),
      child: Container(
        height: 34,
        padding: const EdgeInsets.symmetric(horizontal: 13),
        decoration: BoxDecoration(
          color: const Color(0xFF24242B),
          borderRadius: BorderRadius.circular(999),
          border: Border.all(color: AppColors.border),
        ),
        child: Row(
          mainAxisSize: MainAxisSize.min,
          children: [
            if (icon != null) ...[
              Icon(icon, size: 14, color: AppColors.textPrimary),
              const SizedBox(width: 7),
            ],
            Flexible(
              child: Text(
                label,
                maxLines: 1,
                overflow: TextOverflow.ellipsis,
                style: const TextStyle(
                  fontSize: 12.5,
                  fontWeight: FontWeight.w600,
                  color: AppColors.textPrimary,
                ),
              ),
            ),
          ],
        ),
      ),
    );
  }
}
