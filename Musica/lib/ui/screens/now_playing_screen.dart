/// Expanded YouTube Music-style Player View with giant square artwork on the left and
/// 3 tabs on the right: `UP NEXT` (Autoplay toggle, manual queue, mood filter chips,
/// radio list), `LYRICS` (auto-scrolling synced lyrics), and `RELATED` (related feed).
///
/// Ownership: `lib/ui/screens/`. Uses `package:material_ui/material_ui.dart` and `lib/state/` only.
/// NEVER imports `lib/core/`.
library;

import 'dart:async';

import 'package:flutter/gestures.dart';
import 'package:material_ui/material_ui.dart';
import 'package:ytmusic_client/state/app_state.dart';
import 'package:ytmusic_client/state/models/models.dart';
import 'package:ytmusic_client/ui/escritorio.dart';
import 'package:ytmusic_client/ui/i18n/app_strings.dart';
import 'package:ytmusic_client/ui/theme/app_theme.dart';
import 'package:ytmusic_client/ui/theme/sona_icons.dart';
import 'package:ytmusic_client/ui/theme/formatters.dart';
import 'package:ytmusic_client/ui/widgets/resonance_backdrop.dart';
import 'package:ytmusic_client/ui/widgets/beat_indicator.dart';
import 'package:ytmusic_client/ui/widgets/performance_backdrop.dart';
import 'package:ytmusic_client/ui/widgets/interactive_seek_bar.dart';
import 'package:ytmusic_client/ui/widgets/motion/sliding_tabs.dart';
import 'package:ytmusic_client/ui/widgets/motion/playlist_save_button.dart';
import 'package:ytmusic_client/ui/widgets/motion/remove_gesture.dart';
import 'package:ytmusic_client/ui/widgets/motion/notice_stack.dart';
import 'package:ytmusic_client/ui/widgets/motion/tactile_reorder_list.dart';
import 'package:ytmusic_client/ui/widgets/synced_video_viewport.dart';
import 'package:ytmusic_client/ui/widgets/video_en_bucle.dart';
import 'package:ytmusic_client/ui/widgets/track_actions.dart';
import 'package:ytmusic_client/ui/widgets/track_artwork.dart';

enum NowPlayingTab { player, upNext, lyrics, related }

enum _MediaDisplayMode { song, video }

final class NowPlayingScreen extends StatefulWidget {
  const NowPlayingScreen({
    super.key,
    required this.appState,
    required this.strings,
    required this.onClose,
    this.initialTab = NowPlayingTab.upNext,
    this.isTransitioning = false,
    this.onDebugVideoViewportBuild,
  });

  final AppState appState;
  final AppStrings strings;
  final VoidCallback onClose;
  final NowPlayingTab initialTab;
  final bool isTransitioning;
  final VoidCallback? onDebugVideoViewportBuild;

  @override
  State<NowPlayingScreen> createState() => _NowPlayingScreenState();
}

final class _NowPlayingScreenState extends State<NowPlayingScreen> {
  late NowPlayingTab _desktopTab;
  late NowPlayingTab _mobileTab;
  final ScrollController _chipsScrollController = ScrollController();
  String? _lastRelatedTrackId;
  _MediaDisplayMode _mediaMode = _MediaDisplayMode.song;
  String? _lastMediaTrackId;
  bool _videoViewportReady = false;
  bool _videoViewportError = false;

  // Cached structural playback fields so position/bufferedPosition ticks NEVER
  // rebuild NowPlayingScreen, ResonanceBackdrop, or SyncedVideoViewport.
  String? _lastPbVideoId;
  PlaybackPhase _lastPbPhase = PlaybackPhase.idle;
  bool _lastPbHasVideo = false;
  String? _lastPbVideoUrl;
  Duration _lastPbDuration = Duration.zero;
  String? _lastPrecachedNextCoverUrl;

  @override
  void initState() {
    super.initState();
    _desktopTab = _normalizeDesktopTab(widget.initialTab);
    _mobileTab = widget.initialTab == NowPlayingTab.upNext
        ? NowPlayingTab.player
        : widget.initialTab;
    _capturePlaybackStructure(widget.appState.playback.snapshot);
    widget.appState.playback.addListener(_onPlaybackStructuralChanged);
    widget.appState.queue.addListener(_onQueueChanged);

    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (!mounted) return;
      _syncTabData(_desktopTab);
      _precacheNextArtwork();
    });
  }

  void _precacheNextArtwork() {
    if (!mounted) return;
    final nextTrack = widget.appState.queue.peekNextTrackForPreload();
    final rawUrl = nextTrack != null
        ? pickBestThumbnailUrl(nextTrack.thumbnails, videoId: nextTrack.videoId)
        : null;
    final clean = rawUrl?.trim();
    if (clean == null || clean.isEmpty || clean == _lastPrecachedNextCoverUrl) {
      return;
    }
    _lastPrecachedNextCoverUrl = clean;
    final candidates = TrackArtwork.imageCandidates(clean, 560);
    if (candidates.isEmpty) return;
    _precacheCoverCandidates(candidates, 0);
  }

  void _precacheCoverCandidates(List<String> candidates, int index) {
    if (!mounted || index >= candidates.length) return;
    var failed = false;
    unawaited(
      precacheImage(
            TrackArtwork.providerForUrl(candidates[index]),
            context,
            onError: (_, _) {
              failed = true;
            },
          )
          .then((_) {
            if (failed && mounted) {
              _precacheCoverCandidates(candidates, index + 1);
            }
          })
          .catchError((_) {}),
    );
  }

  void _capturePlaybackStructure(PlaybackSnapshot pb) {
    _lastPbVideoId = pb.track?.videoId;
    _lastPbPhase = pb.phase;
    _lastPbHasVideo = pb.hasVideo;
    _lastPbVideoUrl = pb.videoStreamUrl;
    _lastPbDuration = pb.duration;
  }

  void _onPlaybackStructuralChanged() {
    if (!mounted) return;
    final pb = widget.appState.playback.snapshot;
    final changed =
        pb.track?.videoId != _lastPbVideoId ||
        pb.phase != _lastPbPhase ||
        pb.hasVideo != _lastPbHasVideo ||
        pb.videoStreamUrl != _lastPbVideoUrl ||
        pb.duration != _lastPbDuration;
    if (!changed) return;
    _capturePlaybackStructure(pb);
    _precacheNextArtwork();
    setState(() {});
  }

  @override
  void didUpdateWidget(covariant NowPlayingScreen oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (oldWidget.initialTab != widget.initialTab) {
      final nextDesktop = _normalizeDesktopTab(widget.initialTab);
      setState(() {
        _desktopTab = nextDesktop;
        _mobileTab = widget.initialTab == NowPlayingTab.upNext
            ? NowPlayingTab.player
            : widget.initialTab;
      });
      _syncTabData(nextDesktop);
    }
  }

  NowPlayingTab _normalizeDesktopTab(NowPlayingTab tab) {
    return switch (tab) {
      NowPlayingTab.lyrics => NowPlayingTab.lyrics,
      NowPlayingTab.related => NowPlayingTab.related,
      NowPlayingTab.upNext || NowPlayingTab.player => NowPlayingTab.upNext,
    };
  }

  void _syncTabData(NowPlayingTab tab) {
    if (tab == NowPlayingTab.upNext) {
      unawaited(widget.appState.queue.ensureRadioContextLoaded());
    } else if (tab == NowPlayingTab.related) {
      final curId =
          widget.appState.playback.snapshot.track?.videoId ??
          widget.appState.queue.snapshot.currentItem?.track.videoId;
      _lastRelatedTrackId = curId;
      unawaited(widget.appState.queue.loadRelated());
    }
  }

  void _onQueueChanged() {
    if (!mounted) return;
    _precacheNextArtwork();
    if (_desktopTab == NowPlayingTab.related ||
        _mobileTab == NowPlayingTab.related) {
      final curId =
          widget.appState.playback.snapshot.track?.videoId ??
          widget.appState.queue.snapshot.currentItem?.track.videoId;
      if (curId != null && curId != _lastRelatedTrackId) {
        _lastRelatedTrackId = curId;
        unawaited(widget.appState.queue.loadRelated(forceRefresh: true));
      }
    }
  }

  @override
  void dispose() {
    widget.appState.playback.removeListener(_onPlaybackStructuralChanged);
    widget.appState.queue.removeListener(_onQueueChanged);
    _chipsScrollController.dispose();
    super.dispose();
  }

  void _selectDesktopTab(NowPlayingTab tab) {
    if (_desktopTab == tab) return;
    setState(() => _desktopTab = tab);
    _syncTabData(tab);
  }

  @override
  Widget build(BuildContext context) {
    final app = widget.appState;
    final strings = widget.strings;

    return AnimatedBuilder(
      animation: Listenable.merge([
        app.queue,
        app.lyrics,
        app.palette,
        app.downloads,
        app.library,
        app.settings,
      ]),
      builder: (context, _) {
        final pb = app.playback.snapshot;
        final q = app.queue.snapshot;
        final lyrics = app.lyrics.snapshot;
        final palette = AppPaletteColors.of(context, app.palette.palette);
        final track = pb.track ?? q.currentItem?.track;
        final isPlayingBackdrop = pb.phase == PlaybackPhase.playing;
        final hasTrackBackdrop = track != null;
        final size = MediaQuery.sizeOf(context);
        final isDesktop = size.width >= 900;
        final reducedMotion =
            app.settings.reducedMotion ||
            MediaQuery.disableAnimationsOf(context);

        // Reset Song/Video mode cleanly on track change or when video is unavailable.
        final hasPlayableVideo =
            pb.hasVideo && (pb.videoStreamUrl?.isNotEmpty ?? false);
        final currentVideoId = track?.videoId;
        if (currentVideoId != _lastMediaTrackId) {
          _lastMediaTrackId = currentVideoId;
          _mediaMode = _MediaDisplayMode.song;
          _videoViewportReady = false;
          _videoViewportError = false;
        } else if (!hasPlayableVideo && _mediaMode == _MediaDisplayMode.video) {
          _mediaMode = _MediaDisplayMode.song;
          _videoViewportReady = false;
          _videoViewportError = false;
        } else if (!hasPlayableVideo) {
          _videoViewportReady = false;
          _videoViewportError = false;
        }

        final foreground = SafeArea(
          bottom: !isDesktop,
          child: Stack(
            children: [
              Column(
                children: [
                  _buildTopBar(strings, isDesktop),
                  Expanded(
                    child: isDesktop
                        ? _buildDesktopSplit(
                            context,
                            pb,
                            q,
                            lyrics,
                            strings,
                            palette,
                            size,
                          )
                        : _buildMobileBody(
                            context,
                            pb,
                            q,
                            lyrics,
                            strings,
                            palette,
                          ),
                  ),
                ],
              ),
            ],
          ),
        );

        Widget staticBackdrop() => ClipRect(
          child: Stack(
            fit: StackFit.expand,
            children: [
              // Radial accent glow + deep obsidian scrim (strictly clipped to NowPlaying bounds)
              Positioned.fill(
                child: DecoratedBox(
                  decoration: BoxDecoration(
                    gradient: RadialGradient(
                      center: const Alignment(-0.45, -0.15),
                      radius: 1.15,
                      colors: [
                        palette.accent.withValues(alpha: 0.20),
                        Colors.transparent,
                      ],
                    ),
                  ),
                ),
              ),
              Positioned.fill(
                child: DecoratedBox(
                  decoration: BoxDecoration(
                    gradient: LinearGradient(
                      begin: Alignment.topCenter,
                      end: Alignment.bottomCenter,
                      colors: [
                        const Color(0xFF060608).withValues(alpha: 0.45),
                        const Color(0xFF060608).withValues(alpha: 0.90),
                      ],
                    ),
                  ),
                ),
              ),
            ],
          ),
        );
        return Material(
          color: Escritorio.activo ? Colors.transparent : AppColors.bg,
          clipBehavior: Clip.hardEdge,
          child: app.settings.performanceMode
              ? PerformanceBackdrop(palette: palette, child: foreground)
              : reducedMotion
              ? Stack(
                  fit: StackFit.expand,
                  children: [staticBackdrop(), foreground],
                )
              : ValueListenableBuilder<bool>(
                  valueListenable: app.settings.liveBackdrop,
                  child: foreground,
                  builder: (_, enabled, content) => ResonanceBackdrop(
                    enabled: enabled,
                    fallback: enabled
                        ? const SizedBox.shrink()
                        : staticBackdrop(),
                    palette: app.palette.palette,
                    isPlaying: isPlayingBackdrop,
                    hasTrack: hasTrackBackdrop,
                    isTransitioning: widget.isTransitioning,
                    child: content!,
                  ),
                ),
        );
      },
    );
  }

  Widget _buildTopBar(AppStrings strings, bool isDesktop) {
    return Padding(
      padding: EdgeInsets.fromLTRB(
        isDesktop ? 40 : 16,
        isDesktop ? 12 : 8,
        isDesktop ? 28 : 12,
        4,
      ),
      child: Row(
        children: [
          const Spacer(),
          IconButton(
            tooltip: strings.close,
            onPressed: widget.onClose,
            icon: Icon(
              isDesktop ? SonaIcons.collapseDown : SonaIcons.exitFullscreen,
              size: isDesktop ? 26 : 19,
              color: AppColors.textPrimary,
            ),
          ),
        ],
      ),
    );
  }

  // ---------------------------------------------------------------------------
  // Desktop 2-Column YouTube Music Player Page (Screenshots #2 & #3)
  // ---------------------------------------------------------------------------

  Widget _buildDesktopSplit(
    BuildContext context,
    PlaybackSnapshot pb,
    QueueSnapshot q,
    LyricsSnapshot lyrics,
    AppStrings strings,
    AppPaletteColors palette,
    Size viewport,
  ) {
    final track = pb.track ?? q.currentItem?.track;
    final coverUrl = track != null
        ? pickBestThumbnailUrl(track.thumbnails, videoId: track.videoId)
        : null;

    final isVideoMode =
        _mediaMode == _MediaDisplayMode.video &&
        pb.hasVideo &&
        pb.videoStreamUrl != null;

    return Padding(
      padding: EdgeInsets.fromLTRB(
        isVideoMode ? 32 : 48,
        4,
        isVideoMode ? 28 : 40,
        20,
      ),
      child: LayoutBuilder(
        builder: (context, splitConstraints) {
          final totalW = splitConstraints.maxWidth;
          final gap = isVideoMode ? 28.0 : 40.0;
          final rightPanelWidth = isVideoMode
              ? (totalW * 0.34).clamp(340.0, 420.0)
              : (totalW * 0.42).clamp(360.0, 520.0);

          return Row(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              // Left: Smoothly expands to ~62–66% widescreen in Video mode,
              // or centers a square album cover in Song mode.
              Expanded(
                child: LayoutBuilder(
                  builder: (context, constraints) {
                    final verticalReserve = pb.hasVideo ? 88.0 : 36.0;
                    final availH = (constraints.maxHeight - verticalReserve)
                        .clamp(180.0, 760.0);
                    final availW =
                        (constraints.maxWidth - (isVideoMode ? 12.0 : 48.0))
                            .clamp(220.0, 1200.0);

                    final squareSide = (availH < availW ? availH : availW)
                        .clamp(220.0, 560.0);

                    // Compute generous 16:9 widescreen dimensions clamped to viewport.
                    var videoW = availW;
                    var videoH = videoW / (16.0 / 9.0);
                    if (videoH > availH) {
                      videoH = availH;
                      videoW = videoH * (16.0 / 9.0);
                    }

                    return Center(
                      child: Column(
                        mainAxisSize: MainAxisSize.min,
                        children: [
                          if (pb.hasVideo &&
                              (pb.videoStreamUrl?.isNotEmpty ?? false)) ...[
                            _buildMediaModePill(strings, palette),
                            const SizedBox(height: 16),
                          ],
                          _buildArtworkOrVideoStage(
                            pb: pb,
                            track: track,
                            coverUrl: coverUrl,
                            strings: strings,
                            squareSize: squareSide,
                            videoWidth: videoW,
                            videoHeight: videoH,
                            artBorderRadius: 6,
                          ),
                          if (track == null) ...[
                            const SizedBox(height: 18),
                            Text(
                              strings.nothingPlaying,
                              style: const TextStyle(
                                fontSize: 18,
                                fontWeight: FontWeight.w600,
                                color: AppColors.textMuted,
                              ),
                            ),
                          ],
                        ],
                      ),
                    );
                  },
                ),
              ),

              AnimatedContainer(
                duration: const Duration(milliseconds: 260),
                curve: Curves.easeOutCubic,
                width: gap,
              ),

              // Right: UP NEXT | LYRICS | RELATED Tabbed Panel
              AnimatedContainer(
                duration: const Duration(milliseconds: 260),
                curve: Curves.easeOutCubic,
                width: rightPanelWidth,
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [
                    _buildDesktopTabHeader(strings),
                    const SizedBox(height: 10),
                    Expanded(
                      child: switch (_desktopTab) {
                        NowPlayingTab.upNext || NowPlayingTab.player =>
                          _buildUpNextPanel(context, q, pb, strings, palette),
                        NowPlayingTab.lyrics => _buildLyricsView(
                          lyrics,
                          strings,
                          palette,
                          centered: false,
                        ),
                        NowPlayingTab.related => _buildRelatedPanel(
                          context,
                          q,
                          strings,
                          palette,
                        ),
                      },
                    ),
                  ],
                ),
              ),
            ],
          );
        },
      ),
    );
  }

  Widget _buildDesktopTabHeader(AppStrings strings) {
    return Padding(
      padding: const EdgeInsets.only(bottom: 4),
      child: SlidingTabs<NowPlayingTab>(
        key: const Key('now_playing_tabs_sliding_tabs'),
        selected: _desktopTab,
        equalSlots: true,
        expand: true,
        onSelected: _selectDesktopTab,
        options: [
          SlidingTabsOption(
            value: NowPlayingTab.upNext,
            label: strings.playerTabUpNext,
          ),
          SlidingTabsOption(
            value: NowPlayingTab.lyrics,
            label: strings.playerTabLyrics,
          ),
          SlidingTabsOption(
            value: NowPlayingTab.related,
            label: strings.playerTabRelated,
          ),
        ],
      ),
    );
  }

  // ---------------------------------------------------------------------------
  // Tab 1: UP NEXT (Screenshot #2)
  // ---------------------------------------------------------------------------

  Widget _buildUpNextPanel(
    BuildContext context,
    QueueSnapshot q,
    PlaybackSnapshot pb,
    AppStrings strings,
    AppPaletteColors palette,
  ) {
    final currentTrack = pb.track ?? q.currentItem?.track;
    final primaryCount = q.primaryCount.clamp(0, q.items.length);
    final hasAutoplayItems = q.autoplayEnabled && primaryCount < q.items.length;

    return ScrollConfiguration(
      behavior: const NoMouseDragScrollBehavior(),
      child: ListView(
        padding: const EdgeInsets.only(bottom: 24),
        children: [
          // Top-right "+ Save" pill (YouTube Music only)
          Padding(
            padding: const EdgeInsets.fromLTRB(4, 2, 4, 10),
            child: Row(
              mainAxisAlignment: MainAxisAlignment.end,
              children: [
                PlaylistSaveButton(
                  key: ValueKey((
                    widget.appState.library.accountGeneration,
                    currentTrack?.videoId,
                  )),
                  strings: strings,
                  accent: palette.lightAccent,
                  onSave: currentTrack == null
                      ? null
                      : () => showAddToPlaylistPicker(
                          context: context,
                          appState: widget.appState,
                          strings: strings,
                          track: currentTrack,
                        ),
                ),
              ],
            ),
          ),

          // Primary / Explicit Queue tracks (0..primaryCount-1) with RemoveGesture + TactileReorderList
          if (q.items.isEmpty)
            Padding(
              padding: const EdgeInsets.symmetric(horizontal: 6, vertical: 20),
              child: Text(
                strings.queueEmptyHint,
                style: const TextStyle(
                  fontSize: 13.5,
                  color: AppColors.textMuted,
                ),
              ),
            )
          else if (primaryCount > 0)
            TactileReorderList(
              itemCount: primaryCount,
              shrinkWrap: true,
              physics: const NeverScrollableScrollPhysics(),
              accentColor: palette.accent,
              onReorder: (oldIndex, newIndex) =>
                  widget.appState.queue.reorder(oldIndex, newIndex),
              itemBuilder: (context, i) {
                final queueItem = q.items[i];
                return RemoveGesture(
                  key: ValueKey('np_primary_${i}_${queueItem.track.videoId}'),
                  deleteLabel: strings.actionSwipeRemove,
                  onDelete: () async {
                    final items = widget.appState.queue.snapshot.items;
                    if (i >= items.length || !identical(items[i], queueItem)) {
                      return;
                    }
                    final removal = widget.appState.queue.removeAt(i);
                    AppToastHost.show(
                      context,
                      duration: widget.appState.settings.queueNoticeDuration,
                      message: strings.toastQueueRemoved(queueItem.track.title),
                      actionLabel: strings.actionUndo,
                      onAction: () =>
                          widget.appState.queue.insertAt(i, queueItem),
                      stripeColor: palette.accent,
                      icon: SonaIcons.trash,
                    );
                    await removal;
                  },
                  child: _UpNextTrackRow(
                    key: i == q.currentIndex
                        ? const ValueKey('ytm-np-current-track')
                        : null,
                    reorderIndex: i,
                    track: queueItem.track,
                    isCurrent: i == q.currentIndex,
                    isPlaying:
                        i == q.currentIndex &&
                        pb.phase == PlaybackPhase.playing,
                    strings: strings,
                    onTap: () => widget.appState.queue.jumpTo(i),
                    onMoreTap: (pos) => showTrackContextMenu(
                      context: context,
                      globalPosition: pos,
                      appState: widget.appState,
                      strings: strings,
                      track: queueItem.track,
                      queueIndex: i,
                      onCloseQueue: widget.onClose,
                    ),
                  ),
                );
              },
            ),

          // Autoplay toggle relocated below the active/primary track section
          const SizedBox(height: 14),
          const Divider(height: 1, color: Color(0xFF22222A)),
          const SizedBox(height: 12),
          _NowPlayingAutoplayRow(
            key: const ValueKey('ytm-np-autoplay-row'),
            switchKey: const ValueKey('ytm-np-autoplay-switch'),
            strings: strings,
            value: q.autoplayEnabled,
            onChanged: (v) => widget.appState.queue.setAutoplayEnabled(v),
          ),

          // Autoplay Section
          if (q.autoplayEnabled) ...[
            const SizedBox(height: 10),

            // Mood Filter Chips (All, Deep cuts, Popular, Familiar songs, Discover...)
            _buildMoodChipsBar(q, strings),

            if (q.loadingChip || q.autoExtending)
              Padding(
                padding: const EdgeInsets.fromLTRB(4, 10, 4, 6),
                child: LinearProgressIndicator(
                  minHeight: 2,
                  color: palette.accent,
                  backgroundColor: Colors.white.withValues(alpha: 0.08),
                ),
              )
            else
              const SizedBox(height: 8),

            // Autoplay tracks (primaryCount..items.length-1) with RemoveGesture + TactileReorderList
            if (hasAutoplayItems)
              TactileReorderList(
                itemCount: q.items.length - primaryCount,
                shrinkWrap: true,
                physics: const NeverScrollableScrollPhysics(),
                accentColor: palette.accent,
                onReorder: (oldLocal, newLocal) => widget.appState.queue
                    .reorder(primaryCount + oldLocal, primaryCount + newLocal),
                itemBuilder: (context, localIdx) {
                  final i = primaryCount + localIdx;
                  final queueItem = q.items[i];
                  return RemoveGesture(
                    key: ValueKey('np_auto_${i}_${queueItem.track.videoId}'),
                    deleteLabel: strings.actionSwipeRemove,
                    onDelete: () async {
                      final items = widget.appState.queue.snapshot.items;
                      if (i >= items.length ||
                          !identical(items[i], queueItem)) {
                        return;
                      }
                      final removal = widget.appState.queue.removeAt(i);
                      AppToastHost.show(
                        context,
                        duration: widget.appState.settings.queueNoticeDuration,
                        message: strings.toastQueueRemoved(
                          queueItem.track.title,
                        ),
                        actionLabel: strings.actionUndo,
                        onAction: () =>
                            widget.appState.queue.insertAt(i, queueItem),
                        stripeColor: palette.accent,
                        icon: SonaIcons.trash,
                      );
                      await removal;
                    },
                    child: _UpNextTrackRow(
                      reorderIndex: localIdx,
                      track: queueItem.track,
                      isCurrent: i == q.currentIndex,
                      isPlaying:
                          i == q.currentIndex &&
                          pb.phase == PlaybackPhase.playing,
                      strings: strings,
                      onTap: () => widget.appState.queue.jumpTo(i),
                      onMoreTap: (pos) => showTrackContextMenu(
                        context: context,
                        globalPosition: pos,
                        appState: widget.appState,
                        strings: strings,
                        track: queueItem.track,
                        queueIndex: i,
                        onCloseQueue: widget.onClose,
                      ),
                    ),
                  );
                },
              )
            else if (!q.loadingChip && !q.autoExtending && q.items.isNotEmpty)
              Padding(
                padding: const EdgeInsets.symmetric(
                  horizontal: 6,
                  vertical: 10,
                ),
                child: Text(
                  strings.queueEmpty,
                  style: const TextStyle(
                    fontSize: 13,
                    color: AppColors.textMuted,
                  ),
                ),
              ),

            if (q.hasMore && !q.loadingChip) ...[
              const SizedBox(height: 12),
              Padding(
                padding: const EdgeInsets.symmetric(horizontal: 4),
                child: OutlinedButton.icon(
                  onPressed: q.autoExtending
                      ? null
                      : widget.appState.queue.loadMoreRadio,
                  icon: q.autoExtending
                      ? const BeatIndicator.compact(size: 14)
                      : const Icon(SonaIcons.sparkle, size: 15),
                  label: Text(strings.loadMoreRadio),
                ),
              ),
            ],
          ] else ...[
            const SizedBox(height: 12),
            _AutoplayOffHintCard(strings: strings),
          ],
        ],
      ),
    );
  }

  Widget _buildMoodChipsBar(QueueSnapshot q, AppStrings strings) {
    final chips = q.moodChips;
    if (chips.isEmpty) {
      // Show a single selected "All" chip placeholder until InnerTube chips arrive.
      return Padding(
        padding: const EdgeInsets.symmetric(horizontal: 4),
        child: Wrap(
          children: [
            Container(
              padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 7),
              decoration: BoxDecoration(
                color: Colors.white.withValues(alpha: 0.16),
                borderRadius: BorderRadius.circular(8),
                border: Border.all(color: Colors.white.withValues(alpha: 0.25)),
              ),
              child: Text(
                strings.chipAllFallback,
                style: const TextStyle(
                  fontSize: 13,
                  fontWeight: FontWeight.w600,
                  color: AppColors.textPrimary,
                ),
              ),
            ),
          ],
        ),
      );
    }

    return SizedBox(
      height: 50,
      child: Scrollbar(
        controller: _chipsScrollController,
        thumbVisibility: true,
        thickness: 5,
        radius: const Radius.circular(999),
        child: ListView.separated(
          controller: _chipsScrollController,
          scrollDirection: Axis.horizontal,
          padding: const EdgeInsets.fromLTRB(4, 0, 4, 12),
          itemCount: chips.length,
          separatorBuilder: (_, _) => const SizedBox(width: 8),
          itemBuilder: (context, index) {
            final chip = chips[index];
            final selected =
                chip.isSelected ||
                (q.activeChipPlaylistId != null &&
                    chip.playlistId == q.activeChipPlaylistId);
            final label = strings.localizeMoodChip(chip.label);

            return InkWell(
              onTap: q.loadingChip
                  ? null
                  : () => widget.appState.queue.selectMoodChip(chip),
              borderRadius: BorderRadius.circular(8),
              child: AnimatedContainer(
                duration: const Duration(milliseconds: 160),
                padding: const EdgeInsets.symmetric(
                  horizontal: 14,
                  vertical: 7,
                ),
                alignment: Alignment.center,
                decoration: BoxDecoration(
                  color: selected
                      ? Colors.white.withValues(alpha: 0.18)
                      : Colors.white.withValues(alpha: 0.06),
                  borderRadius: BorderRadius.circular(8),
                  border: Border.all(
                    color: selected
                        ? Colors.white.withValues(alpha: 0.38)
                        : Colors.white.withValues(alpha: 0.10),
                  ),
                ),
                child: Text(
                  label,
                  style: TextStyle(
                    fontSize: 13,
                    fontWeight: selected ? FontWeight.w700 : FontWeight.w500,
                    color: selected
                        ? AppColors.textPrimary
                        : AppColors.textPrimary.withValues(alpha: 0.82),
                  ),
                ),
              ),
            );
          },
        ),
      ),
    );
  }

  // ---------------------------------------------------------------------------
  // Tab 3: RELATED (Related Feed)
  // ---------------------------------------------------------------------------

  Widget _buildRelatedPanel(
    BuildContext context,
    QueueSnapshot q,
    AppStrings strings,
    AppPaletteColors palette,
  ) {
    if (q.relatedLoading && q.relatedFeed == null) {
      return Center(
        child: BeatIndicator(
          color: palette.accent,
          label: strings.relatedLoading,
          showTimer: true,
        ),
      );
    }

    final rows = q.relatedFeed?.rows ?? const <FeedRow>[];
    if (rows.isEmpty) {
      return Center(
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            const Icon(SonaIcons.explore, size: 36, color: AppColors.textDim),
            const SizedBox(height: 10),
            Text(
              strings.relatedEmpty,
              textAlign: TextAlign.center,
              style: const TextStyle(fontSize: 14, color: AppColors.textMuted),
            ),
            const SizedBox(height: 12),
            OutlinedButton.icon(
              onPressed: () =>
                  widget.appState.queue.loadRelated(forceRefresh: true),
              icon: const Icon(SonaIcons.refresh, size: 16),
              label: Text(strings.refresh),
            ),
          ],
        ),
      );
    }

    return ListView.separated(
      padding: const EdgeInsets.only(top: 4, bottom: 24),
      itemCount: rows.length,
      separatorBuilder: (_, _) => const SizedBox(height: 18),
      itemBuilder: (context, rowIdx) {
        final row = rows[rowIdx];
        final title = strings.localizeShelfTitle(row.title);
        final trackItems = row.items.whereType<FeedTrack>().toList();

        return Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            if (title.isNotEmpty)
              Padding(
                padding: const EdgeInsets.fromLTRB(6, 0, 6, 8),
                child: Text(
                  title,
                  style: const TextStyle(
                    fontSize: 15,
                    fontWeight: FontWeight.w700,
                    color: AppColors.textPrimary,
                  ),
                ),
              ),
            if (trackItems.length == row.items.length && trackItems.isNotEmpty)
              for (final item in trackItems.take(8))
                _UpNextTrackRow(
                  track: item.track,
                  isCurrent:
                      widget.appState.playback.snapshot.track?.videoId ==
                      item.track.videoId,
                  isPlaying:
                      widget.appState.playback.snapshot.track?.videoId ==
                          item.track.videoId &&
                      widget.appState.playback.snapshot.phase ==
                          PlaybackPhase.playing,
                  strings: strings,
                  onTap: () => widget.appState.queue.startRadio(
                    item.track,
                    autoPlay: true,
                  ),
                  onMoreTap: (pos) => showTrackContextMenu(
                    context: context,
                    globalPosition: pos,
                    appState: widget.appState,
                    strings: strings,
                    track: item.track,
                    onCloseQueue: widget.onClose,
                  ),
                )
            else
              SizedBox(
                height: 166,
                child: ListView.separated(
                  scrollDirection: Axis.horizontal,
                  padding: const EdgeInsets.symmetric(horizontal: 4),
                  itemCount: row.items.length,
                  separatorBuilder: (_, _) => const SizedBox(width: 12),
                  itemBuilder: (context, i) {
                    final item = row.items[i];
                    return _RelatedCard(
                      item: item,
                      strings: strings,
                      onTap: () => _openRelatedItem(item),
                    );
                  },
                ),
              ),
          ],
        );
      },
    );
  }

  void _openRelatedItem(FeedItem item) {
    switch (item) {
      case FeedTrack(:final track):
        widget.appState.queue.startRadio(track, autoPlay: true);
      case FeedPlaylist(:final browseId, :final seedVideoId):
        if (seedVideoId != null && seedVideoId.isNotEmpty) {
          widget.appState.queue.startRadio(
            Track(videoId: seedVideoId, title: item.title),
            autoPlay: true,
          );
        } else {
          final id = browseId.startsWith('VL')
              ? browseId.substring(2)
              : browseId;
          widget.appState.links.resolveAndPlay(
            'https://music.youtube.com/playlist?list=$id',
          );
        }
      case FeedAlbum(:final browseId):
        widget.appState.links.resolveAndPlay(
          'https://music.youtube.com/browse/$browseId',
        );
      case FeedArtist(:final browseId, :final name):
        widget.appState.library.openArtist(
          browseId: browseId.isNotEmpty ? browseId : null,
          artistName: name,
        );
    }
  }

  // ---------------------------------------------------------------------------
  // Mobile Body (Preserves Player | Lyrics + adds Up next | Related)
  // ---------------------------------------------------------------------------

  Widget _buildMobileBody(
    BuildContext context,
    PlaybackSnapshot pb,
    QueueSnapshot q,
    LyricsSnapshot lyrics,
    AppStrings strings,
    AppPaletteColors palette,
  ) {
    return Column(
      children: [
        Padding(
          padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 6),
          child: Container(
            padding: const EdgeInsets.all(3),
            decoration: BoxDecoration(
              color: Colors.white.withValues(alpha: 0.06),
              borderRadius: BorderRadius.circular(10),
              border: Border.all(color: Colors.white.withValues(alpha: 0.10)),
            ),
            child: Row(
              children: [
                for (final (tab, label) in [
                  (NowPlayingTab.player, strings.playerTab),
                  (NowPlayingTab.upNext, strings.playerTabUpNext),
                  (NowPlayingTab.lyrics, strings.lyricsTab),
                  (NowPlayingTab.related, strings.playerTabRelated),
                ])
                  Expanded(
                    child: InkWell(
                      onTap: () {
                        setState(() => _mobileTab = tab);
                        _syncTabData(tab);
                      },
                      borderRadius: BorderRadius.circular(8),
                      child: AnimatedContainer(
                        duration: const Duration(milliseconds: 140),
                        padding: const EdgeInsets.symmetric(
                          horizontal: 4,
                          vertical: 8,
                        ),
                        alignment: Alignment.center,
                        decoration: BoxDecoration(
                          color: _mobileTab == tab
                              ? Colors.white.withValues(alpha: 0.16)
                              : Colors.transparent,
                          borderRadius: BorderRadius.circular(8),
                        ),
                        child: Text(
                          label,
                          maxLines: 1,
                          overflow: TextOverflow.ellipsis,
                          style: TextStyle(
                            fontSize: 11.5,
                            fontWeight: _mobileTab == tab
                                ? FontWeight.w700
                                : FontWeight.w500,
                            color: _mobileTab == tab
                                ? AppColors.textPrimary
                                : AppColors.textMuted,
                          ),
                        ),
                      ),
                    ),
                  ),
              ],
            ),
          ),
        ),
        Expanded(
          child: switch (_mobileTab) {
            NowPlayingTab.player => SingleChildScrollView(
              padding: const EdgeInsets.fromLTRB(24, 14, 24, 24),
              child: _buildMobilePlayerColumn(pb, strings, palette),
            ),
            NowPlayingTab.upNext => Padding(
              padding: const EdgeInsets.symmetric(horizontal: 12),
              child: _buildUpNextPanel(context, q, pb, strings, palette),
            ),
            NowPlayingTab.lyrics => _buildLyricsView(
              lyrics,
              strings,
              palette,
              centered: true,
            ),
            NowPlayingTab.related => Padding(
              padding: const EdgeInsets.symmetric(horizontal: 12),
              child: _buildRelatedPanel(context, q, strings, palette),
            ),
          },
        ),
      ],
    );
  }

  Widget _buildMobilePlayerColumn(
    PlaybackSnapshot pb,
    AppStrings strings,
    AppPaletteColors palette,
  ) {
    final track = pb.track;
    final isPlaying = pb.phase == PlaybackPhase.playing;
    final isBusy =
        pb.phase == PlaybackPhase.resolving ||
        pb.phase == PlaybackPhase.buffering;
    final coverUrl = track != null
        ? pickBestThumbnailUrl(track.thumbnails, videoId: track.videoId)
        : null;

    return Column(
      mainAxisSize: MainAxisSize.min,
      crossAxisAlignment: CrossAxisAlignment.center,
      children: [
        if (pb.hasVideo && (pb.videoStreamUrl?.isNotEmpty ?? false)) ...[
          _buildMediaModePill(strings, palette),
          const SizedBox(height: 14),
        ],
        LayoutBuilder(
          builder: (context, constraints) {
            final videoW = constraints.maxWidth.clamp(220.0, 520.0);
            final videoH = videoW / (16.0 / 9.0);
            return _buildArtworkOrVideoStage(
              pb: pb,
              track: track,
              coverUrl: coverUrl,
              strings: strings,
              squareSize: 260,
              videoWidth: videoW,
              videoHeight: videoH,
              artBorderRadius: 14,
            );
          },
        ),
        const SizedBox(height: 22),
        Text(
          track?.title ?? strings.nothingPlaying,
          maxLines: 2,
          overflow: TextOverflow.ellipsis,
          textAlign: TextAlign.center,
          style: const TextStyle(
            fontSize: 22,
            fontWeight: FontWeight.w700,
            letterSpacing: -0.6,
            color: AppColors.textPrimary,
          ),
        ),
        const SizedBox(height: 6),
        Text(
          track != null
              ? strings.localizeArtist(
                  track.artistLabel,
                  fallback: strings.playerIdleHint,
                )
              : strings.playerIdleHint,
          maxLines: 1,
          overflow: TextOverflow.ellipsis,
          textAlign: TextAlign.center,
          style: TextStyle(
            fontSize: 15,
            color: AppColors.textPrimary.withValues(alpha: 0.7),
          ),
        ),
        const SizedBox(height: 20),
        AnimatedBuilder(
          animation: widget.appState.playback,
          builder: (context, _) {
            final livePb = widget.appState.playback.snapshot;
            return InteractiveSeekBar(
              position: livePb.position,
              duration: livePb.duration,
              buffered: livePb.bufferedPosition,
              accentColor: palette.accent,
              compact: true,
              enabled: livePb.track != null,
              onSeek: widget.appState.playback.seek,
            );
          },
        ),
        const SizedBox(height: 18),
        Row(
          mainAxisAlignment: MainAxisAlignment.center,
          children: [
            IconButton(
              tooltip: strings.tooltipShuffle,
              onPressed: widget.appState.queue.toggleShuffle,
              icon: Icon(
                SonaIcons.shuffle,
                size: 21,
                color: widget.appState.queue.shuffleEnabled
                    ? palette.accent
                    : AppColors.textPrimary.withValues(alpha: 0.65),
              ),
            ),
            const SizedBox(width: 10),
            IconButton(
              tooltip: strings.tooltipPrevious,
              onPressed: widget.appState.queue.previous,
              icon: Icon(
                SonaIcons.previous,
                size: 28,
                color: AppColors.textPrimary.withValues(alpha: 0.8),
              ),
            ),
            const SizedBox(width: 16),
            InkWell(
              onTap: widget.appState.playback.togglePlayPause,
              borderRadius: BorderRadius.circular(999),
              child: Container(
                width: 56,
                height: 56,
                decoration: const BoxDecoration(
                  shape: BoxShape.circle,
                  color: AppColors.textPrimary,
                ),
                child: isBusy
                    ? const Center(child: BeatIndicator(color: AppColors.bg))
                    : Icon(
                        isPlaying ? SonaIcons.pause : SonaIcons.play,
                        size: 28,
                        color: AppColors.bg,
                      ),
              ),
            ),
            const SizedBox(width: 16),
            IconButton(
              tooltip: strings.tooltipNext,
              onPressed: widget.appState.queue.next,
              icon: Icon(
                SonaIcons.next,
                size: 28,
                color: AppColors.textPrimary.withValues(alpha: 0.8),
              ),
            ),
            const SizedBox(width: 10),
            IconButton(
              tooltip: switch (widget.appState.queue.repeatMode) {
                QueueRepeatMode.off => strings.tooltipRepeatOff,
                QueueRepeatMode.all => strings.tooltipRepeatAll,
                QueueRepeatMode.one => strings.tooltipRepeatOne,
              },
              onPressed: widget.appState.queue.cycleRepeatMode,
              icon: Icon(
                widget.appState.queue.repeatMode == QueueRepeatMode.one
                    ? SonaIcons.repeatOne
                    : SonaIcons.repeat,
                size: 21,
                color: widget.appState.queue.repeatMode != QueueRepeatMode.off
                    ? palette.accent
                    : AppColors.textPrimary.withValues(alpha: 0.65),
              ),
            ),
          ],
        ),
      ],
    );
  }

  Widget _buildMediaModePill(AppStrings strings, AppPaletteColors palette) {
    return SlidingTabs<_MediaDisplayMode>(
      key: const Key('now_playing_media_mode_pill'),
      selected: _mediaMode,
      compact: true,
      equalSlots: true,
      radius: 999,
      onSelected: (mode) {
        if (_mediaMode != mode) {
          setState(() => _mediaMode = mode);
        }
      },
      options: [
        SlidingTabsOption(
          key: const Key('media_mode_song'),
          value: _MediaDisplayMode.song,
          label: strings.mediaModeSong,
          icon: SonaIcons.musicNote,
        ),
        SlidingTabsOption(
          key: const Key('media_mode_video'),
          value: _MediaDisplayMode.video,
          label: strings.mediaModeVideo,
          icon: SonaIcons.videoMode,
        ),
      ],
    );
  }

  Widget _buildArtworkOrVideoStage({
    required PlaybackSnapshot pb,
    required Track? track,
    required String? coverUrl,
    required AppStrings strings,
    required double squareSize,
    required double videoWidth,
    required double videoHeight,
    required double artBorderRadius,
  }) {
    final hasPlayableVideo =
        pb.hasVideo && (pb.videoStreamUrl?.isNotEmpty ?? false);
    final showVideo = _mediaMode == _MediaDisplayMode.video && hasPlayableVideo;
    // Keep the muted video player mounted and playing in lockstep behind Song
    // artwork while Now Playing is open (unless Performance Mode is enabled) so
    // Song <-> Video switches reveal the already-synced frame instantaneously.
    final mountVideoViewport =
        hasPlayableVideo &&
        (!widget.appState.settings.performanceMode || showVideo);
    // Keep the album cover visible until the locked video frame is ready (or
    // an error card needs user retry), eliminating black loading screens.
    final showCoverOverlay =
        !showVideo || (!_videoViewportReady && !_videoViewportError);
    final showWarmingScrim =
        showVideo && !_videoViewportReady && !_videoViewportError;

    final targetWidth = showVideo ? videoWidth : squareSize;
    final targetHeight = showVideo ? videoHeight : squareSize;
    final targetRadius = showVideo ? 12.0 : artBorderRadius;

    return AnimatedContainer(
      key: const Key('now_playing_media_stage'),
      duration: const Duration(milliseconds: 260),
      curve: Curves.easeOutCubic,
      width: targetWidth,
      height: targetHeight,
      decoration: BoxDecoration(
        borderRadius: BorderRadius.circular(targetRadius),
        boxShadow: [
          BoxShadow(
            color: Colors.black.withValues(alpha: 0.65),
            blurRadius: 56,
            offset: const Offset(0, 24),
          ),
        ],
      ),
      child: ClipRRect(
        borderRadius: BorderRadius.circular(targetRadius),
        child: Stack(
          fit: StackFit.expand,
          children: [
            if (mountVideoViewport)
              Positioned.fill(
                child: IgnorePointer(
                  ignoring: !showVideo,
                  child: VideoEnBucle.es(pb.videoStreamUrl)
                      ? VideoEnBucle(
                          key: const ValueKey('now_playing_video_en_bucle'),
                          url: pb.videoStreamUrl!,
                          suena: pb.phase == PlaybackPhase.playing,
                          alEstarListo: (listo) {
                            if (_videoViewportReady == listo) return;
                            setState(() => _videoViewportReady = listo);
                          },
                        )
                      : SyncedVideoViewport(
                          key: const ValueKey('now_playing_synced_video'),
                          videoUrl: pb.videoStreamUrl!,
                          httpHeaders: pb.videoHttpHeaders,
                          playbackState: widget.appState.playback,
                          isPresented: showVideo,
                          borderRadius: targetRadius,
                          errorLabel: strings.videoLoadFailed,
                          retryLabel: strings.retry,
                          onRetry: widget.appState.playback.refreshVideoStream,
                          onReadyChanged: (ready) {
                            if (!mounted || _videoViewportReady == ready)
                              return;
                            setState(() => _videoViewportReady = ready);
                          },
                          onErrorChanged: (hasError) {
                            if (!mounted || _videoViewportError == hasError)
                              return;
                            setState(() => _videoViewportError = hasError);
                          },
                          onDebugBuild: widget.onDebugVideoViewportBuild,
                        ),
                ),
              ),
            Positioned.fill(
              child: IgnorePointer(
                ignoring: !showCoverOverlay || showVideo,
                child: AnimatedOpacity(
                  key: const ValueKey('now_playing_cover_overlay'),
                  opacity: showCoverOverlay ? 1.0 : 0.0,
                  duration: const Duration(milliseconds: 220),
                  curve: Curves.easeOutCubic,
                  child: LayoutBuilder(
                    builder: (context, stageConstraints) {
                      final w = stageConstraints.maxWidth.isFinite
                          ? stageConstraints.maxWidth
                          : targetWidth;
                      final h = stageConstraints.maxHeight.isFinite
                          ? stageConstraints.maxHeight
                          : targetHeight;
                      return Stack(
                        fit: StackFit.expand,
                        children: [
                          TrackArtwork(
                            key: const ValueKey('now_playing_song_art'),
                            url: coverUrl,
                            size: squareSize,
                            width: w,
                            height: h,
                            borderRadius: targetRadius,
                            keepPreviousOnChange: true,
                          ),
                          if (showWarmingScrim)
                            ColoredBox(
                              color: Colors.black.withValues(alpha: 0.42),
                              child: Center(
                                child:
                                    WidgetsBinding.instance
                                        is WidgetsFlutterBinding
                                    ? const BeatIndicator(color: Colors.white)
                                    : const SizedBox.shrink(),
                              ),
                            ),
                        ],
                      );
                    },
                  ),
                ),
              ),
            ),
          ],
        ),
      ),
    );
  }

  // ---------------------------------------------------------------------------
  // Tab 2: LYRICS (Masked Auto-Scrolling Synced Lyrics)
  // ---------------------------------------------------------------------------

  Widget _buildLyricsView(
    LyricsSnapshot lyrics,
    AppStrings strings,
    AppPaletteColors palette, {
    required bool centered,
  }) {
    if (lyrics.loading && lyrics.document == null) {
      return Center(
        child: BeatIndicator(
          color: palette.accent,
          label: strings.loading,
          showTimer: true,
        ),
      );
    }

    final doc = lyrics.document;
    if (doc == null) {
      return Center(
        child: Text(
          strings.lyricsStartTrackHint,
          textAlign: TextAlign.center,
          style: TextStyle(
            fontSize: 16,
            color: AppColors.textPrimary.withValues(alpha: 0.5),
          ),
        ),
      );
    }

    if (doc.instrumental) {
      return Center(
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            Icon(SonaIcons.musicNote, size: 36, color: palette.accent),
            const SizedBox(height: 10),
            Text(
              strings.lyricsInstrumental,
              style: const TextStyle(
                fontSize: 20,
                fontWeight: FontWeight.w600,
                color: AppColors.textPrimary,
              ),
            ),
          ],
        ),
      );
    }

    if (doc.synced && doc.lines.isNotEmpty) {
      return _SyncedLyricsView(
        key: ValueKey('synced_lyrics_${lyrics.videoId ?? 'none'}'),
        appState: widget.appState,
        lyrics: lyrics,
        strings: strings,
        accentColor: palette.accent,
        centered: centered,
      );
    }

    if (doc.plainLyrics != null && doc.plainLyrics!.trim().isNotEmpty) {
      return ShaderMask(
        shaderCallback: (bounds) => const LinearGradient(
          begin: Alignment.topCenter,
          end: Alignment.bottomCenter,
          colors: [
            Colors.transparent,
            Colors.white,
            Colors.white,
            Colors.transparent,
          ],
          stops: [0.0, 0.08, 0.92, 1.0],
        ).createShader(bounds),
        blendMode: BlendMode.dstIn,
        child: SingleChildScrollView(
          padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 44),
          child: Text(
            doc.plainLyrics!,
            textAlign: centered ? TextAlign.center : TextAlign.left,
            style: TextStyle(
              fontSize: 18,
              height: 1.7,
              fontWeight: FontWeight.w500,
              color: AppColors.textPrimary.withValues(alpha: 0.85),
            ),
          ),
        ),
      );
    }

    return Center(
      child: Column(
        mainAxisSize: MainAxisSize.min,
        children: [
          Text(
            strings.lyricsNotFound,
            style: TextStyle(
              fontSize: 15,
              color: AppColors.textPrimary.withValues(alpha: 0.65),
            ),
          ),
          const SizedBox(height: 12),
          OutlinedButton.icon(
            onPressed: () =>
                widget.appState.lyrics.fetchForCurrentTrack(forceRefresh: true),
            icon: const Icon(SonaIcons.refresh, size: 16),
            label: Text(strings.retry),
          ),
        ],
      ),
    );
  }
}

final class _UpNextTrackRow extends StatefulWidget {
  const _UpNextTrackRow({
    super.key,
    this.reorderIndex,
    required this.track,
    required this.isCurrent,
    required this.isPlaying,
    required this.strings,
    required this.onTap,
    required this.onMoreTap,
  });

  final int? reorderIndex;
  final Track track;
  final bool isCurrent;
  final bool isPlaying;
  final AppStrings strings;
  final VoidCallback onTap;
  final void Function(Offset globalPos) onMoreTap;

  @override
  State<_UpNextTrackRow> createState() => _UpNextTrackRowState();
}

final class _UpNextTrackRowState extends State<_UpNextTrackRow> {
  bool _hovered = false;

  @override
  Widget build(BuildContext context) {
    final thumbUrl = pickBestThumbnailUrl(
      widget.track.thumbnails,
      videoId: widget.track.videoId,
    );

    return MouseRegion(
      onEnter: (_) => setState(() => _hovered = true),
      onExit: (_) => setState(() => _hovered = false),
      child: InkWell(
        onSecondaryTapDown: (d) => widget.onMoreTap(d.globalPosition),
        onTap: widget.onTap,
        borderRadius: BorderRadius.circular(6),
        child: AnimatedContainer(
          duration: const Duration(milliseconds: 120),
          padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 7),
          decoration: BoxDecoration(
            color: widget.isCurrent
                ? Colors.white.withValues(alpha: 0.10)
                : (_hovered
                      ? Colors.white.withValues(alpha: 0.06)
                      : Colors.transparent),
            borderRadius: BorderRadius.circular(6),
          ),
          child: Row(
            children: [
              SizedBox(
                width: 44,
                height: 44,
                child: Stack(
                  fit: StackFit.expand,
                  children: [
                    TrackArtwork(url: thumbUrl, size: 44, borderRadius: 4),
                    if (widget.isCurrent || _hovered)
                      Container(
                        decoration: BoxDecoration(
                          color: Colors.black.withValues(alpha: 0.52),
                          borderRadius: BorderRadius.circular(4),
                        ),
                        child: Icon(
                          widget.isPlaying
                              ? SonaIcons.volumeHigh
                              : SonaIcons.play,
                          size: 22,
                          color: Colors.white,
                        ),
                      ),
                  ],
                ),
              ),
              const SizedBox(width: 12),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      widget.track.title,
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                      style: TextStyle(
                        fontSize: 14,
                        fontWeight: widget.isCurrent
                            ? FontWeight.w700
                            : FontWeight.w600,
                        color: AppColors.textPrimary,
                      ),
                    ),
                    const SizedBox(height: 2),
                    Text(
                      widget.strings.localizeArtist(
                        widget.track.artistLabel,
                        fallback: widget.track.videoId,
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
              const SizedBox(width: 8),
              if (_hovered)
                Tooltip(
                  message: widget.strings.actionMore,
                  child: GestureDetector(
                    behavior: HitTestBehavior.opaque,
                    onTapDown: (d) => widget.onMoreTap(d.globalPosition),
                    child: Container(
                      width: 30,
                      height: 30,
                      alignment: Alignment.center,
                      decoration: BoxDecoration(
                        shape: BoxShape.circle,
                        color: Colors.white.withValues(alpha: 0.10),
                      ),
                      child: const Icon(
                        SonaIcons.more,
                        size: 18,
                        color: AppColors.textPrimary,
                      ),
                    ),
                  ),
                )
              else if (widget.track.duration > Duration.zero)
                Text(
                  formatClockDuration(widget.track.duration),
                  style: const TextStyle(
                    fontFamily: 'monospace',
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

final class _RelatedCard extends StatelessWidget {
  const _RelatedCard({
    required this.item,
    required this.strings,
    required this.onTap,
  });

  final FeedItem item;
  final AppStrings strings;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final (title, subtitle, thumbUrl) = switch (item) {
      FeedTrack(:final track) => (
        track.title,
        strings.localizeArtist(track.artistLabel),
        pickBestThumbnailUrl(track.thumbnails, videoId: track.videoId),
      ),
      FeedPlaylist(:final title, :final thumbnails, :final seedVideoId) => (
        strings.localizeItemTitle(title),
        strings.playlistLabel,
        pickBestThumbnailUrl(thumbnails, videoId: seedVideoId),
      ),
      FeedAlbum(:final album, :final thumbnails) => (
        album.name,
        strings.albumLabel,
        pickBestThumbnailUrl(thumbnails),
      ),
      FeedArtist(:final name, :final thumbnails) => (
        name,
        strings.artistLabel,
        pickBestThumbnailUrl(thumbnails),
      ),
    };

    return InkWell(
      onTap: onTap,
      borderRadius: BorderRadius.circular(8),
      child: SizedBox(
        width: 118,
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            TrackArtwork(url: thumbUrl, size: 118, borderRadius: 6),
            const SizedBox(height: 6),
            Text(
              title,
              maxLines: 1,
              overflow: TextOverflow.ellipsis,
              style: const TextStyle(
                fontSize: 12.5,
                fontWeight: FontWeight.w600,
                color: AppColors.textPrimary,
              ),
            ),
            const SizedBox(height: 2),
            Text(
              subtitle,
              maxLines: 1,
              overflow: TextOverflow.ellipsis,
              style: const TextStyle(
                fontSize: 11.5,
                color: AppColors.textMuted,
              ),
            ),
          ],
        ),
      ),
    );
  }
}

/// Exact `RenderBox`-measured auto-centering synced lyrics pane.
///
/// Uses `SingleChildScrollView` + `Column` with per-line `GlobalKey`s so every line
/// ALWAYS has an active `RenderBox` even when off-screen, centering the active line
/// at ~36% of the viewport height with zero wrap-height estimation drift.
final class _SyncedLyricsView extends StatefulWidget {
  const _SyncedLyricsView({
    super.key,
    required this.appState,
    required this.lyrics,
    required this.strings,
    required this.accentColor,
    required this.centered,
  });

  final AppState appState;
  final LyricsSnapshot lyrics;
  final AppStrings strings;
  final Color accentColor;
  final bool centered;

  @override
  State<_SyncedLyricsView> createState() => _SyncedLyricsViewState();
}

final class _SyncedLyricsViewState extends State<_SyncedLyricsView> {
  static const Duration _manualPauseDuration = Duration(milliseconds: 3500);
  static const Duration _scrollAnimDuration = Duration(milliseconds: 320);
  static const Duration _interpolatedTickInterval = Duration(milliseconds: 100);

  final ScrollController _scrollController = ScrollController();
  final GlobalKey _viewportKey = GlobalKey();
  late List<GlobalKey> _lineKeys;

  Timer? _resumeAutoScrollTimer;
  Timer? _interpolatedSyncTimer;
  bool _userPausedAutoScroll = false;
  int _lastCenteredLine = -1;
  Duration? _lastAudioPosition;

  bool get _isRealFlutterBinding =>
      WidgetsBinding.instance is WidgetsFlutterBinding;

  List<LyricLine> get _lines => widget.lyrics.document?.lines ?? const [];

  @override
  void initState() {
    super.initState();
    _lineKeys = List<GlobalKey>.generate(_lines.length, (_) => GlobalKey());
    _lastAudioPosition = widget.appState.playback.snapshot.position;
    widget.appState.playback.addListener(_onPlaybackTickForLyrics);
    _syncInterpolatedTimer();

    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (!mounted) return;
      final idx = widget.lyrics.activeLineIndex;
      if (idx >= 0) {
        _lastCenteredLine = idx;
        _scrollToLine(idx, animate: false);
      }
    });
  }

  @override
  void didUpdateWidget(covariant _SyncedLyricsView oldWidget) {
    super.didUpdateWidget(oldWidget);
    final oldCount = oldWidget.lyrics.document?.lines.length ?? 0;
    final newCount = _lines.length;
    final trackChanged = oldWidget.lyrics.videoId != widget.lyrics.videoId;

    if (trackChanged || oldCount != newCount) {
      _lineKeys = List<GlobalKey>.generate(newCount, (_) => GlobalKey());
      _clearManualScrollPause(recenter: false);
      _lastCenteredLine = -1;
      WidgetsBinding.instance.addPostFrameCallback((_) {
        if (!mounted) return;
        final idx = widget.lyrics.activeLineIndex;
        if (idx >= 0) {
          _lastCenteredLine = idx;
          _scrollToLine(idx, animate: false);
        } else if (_scrollController.hasClients) {
          _scrollController.jumpTo(0.0);
        }
      });
      return;
    }

    final nextIdx = widget.lyrics.activeLineIndex;
    if (nextIdx != _lastCenteredLine && nextIdx >= 0) {
      _lastCenteredLine = nextIdx;
      if (!_userPausedAutoScroll) {
        WidgetsBinding.instance.addPostFrameCallback((_) {
          if (!mounted || _userPausedAutoScroll) return;
          _scrollToLine(nextIdx, animate: true);
        });
      }
    }
  }

  void _onPlaybackTickForLyrics() {
    if (!mounted) return;
    _syncInterpolatedTimer();

    final pos = widget.appState.playback.snapshot.position;
    final prev = _lastAudioPosition;
    _lastAudioPosition = pos;

    // Detect explicit user seek (> 1.5s jump) -> resume auto-centering immediately.
    if (prev != null && (pos - prev).inMilliseconds.abs() > 1500) {
      _clearManualScrollPause(recenter: true, animate: false);
    }
  }

  void _syncInterpolatedTimer() {
    if (!_isRealFlutterBinding) return;
    final isPlaying =
        widget.appState.playback.snapshot.phase == PlaybackPhase.playing;
    if (isPlaying && _lines.isNotEmpty) {
      _interpolatedSyncTimer ??= Timer.periodic(_interpolatedTickInterval, (_) {
        if (!mounted) return;
        widget.appState.lyrics.refreshActiveLineInterpolated();
      });
    } else {
      _interpolatedSyncTimer?.cancel();
      _interpolatedSyncTimer = null;
    }
  }

  void _onUserManualScroll() {
    if (!mounted) return;
    if (!_userPausedAutoScroll) {
      setState(() => _userPausedAutoScroll = true);
    }
    _resumeAutoScrollTimer?.cancel();
    _resumeAutoScrollTimer = Timer(_manualPauseDuration, () {
      if (!mounted) return;
      _clearManualScrollPause(recenter: true, animate: true);
    });
  }

  void _clearManualScrollPause({required bool recenter, bool animate = true}) {
    _resumeAutoScrollTimer?.cancel();
    _resumeAutoScrollTimer = null;
    if (_userPausedAutoScroll && mounted) {
      setState(() => _userPausedAutoScroll = false);
    }
    if (recenter) {
      final idx = widget.lyrics.activeLineIndex;
      if (idx >= 0) {
        _lastCenteredLine = idx;
        WidgetsBinding.instance.addPostFrameCallback((_) {
          if (!mounted) return;
          _scrollToLine(idx, animate: animate);
        });
      }
    }
  }

  void _scrollToLine(int index, {required bool animate}) {
    if (!mounted || !_scrollController.hasClients) return;
    if (index < 0 || index >= _lineKeys.length) return;
    final lineCtx = _lineKeys[index].currentContext;
    if (lineCtx == null) return;
    final lineBox = lineCtx.findRenderObject() as RenderBox?;
    final viewportBox =
        _viewportKey.currentContext?.findRenderObject() as RenderBox?;
    if (lineBox == null ||
        viewportBox == null ||
        !lineBox.hasSize ||
        !viewportBox.hasSize) {
      return;
    }

    final lineTopInViewport = lineBox
        .localToGlobal(Offset.zero, ancestor: viewportBox)
        .dy;
    final lineCenterInViewport = lineTopInViewport + lineBox.size.height * 0.5;
    final desiredCenterInViewport = viewportBox.size.height * 0.36;
    final delta = lineCenterInViewport - desiredCenterInViewport;

    final maxExtent = _scrollController.position.maxScrollExtent;
    final targetOffset = (_scrollController.offset + delta).clamp(
      0.0,
      maxExtent,
    );
    if ((targetOffset - _scrollController.offset).abs() < 1.5) return;

    if (animate) {
      unawaited(
        _scrollController.animateTo(
          targetOffset,
          duration: _scrollAnimDuration,
          curve: Curves.easeOutCubic,
        ),
      );
    } else {
      _scrollController.jumpTo(targetOffset);
    }
  }

  @override
  void dispose() {
    widget.appState.playback.removeListener(_onPlaybackTickForLyrics);
    _resumeAutoScrollTimer?.cancel();
    _interpolatedSyncTimer?.cancel();
    _scrollController.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final lines = _lines;
    final activeIdx = widget.lyrics.activeLineIndex;
    final centered = widget.centered;

    return LayoutBuilder(
      builder: (context, constraints) {
        final viewportH = constraints.maxHeight.isFinite
            ? constraints.maxHeight
            : 480.0;
        final topPad = (viewportH * 0.35).clamp(72.0, 260.0);
        final bottomPad = (viewportH * 0.45).clamp(96.0, 320.0);

        return Stack(
          children: [
            Listener(
              onPointerSignal: (event) {
                if (event is PointerScrollEvent) {
                  _onUserManualScroll();
                }
              },
              child: NotificationListener<ScrollStartNotification>(
                onNotification: (notification) {
                  // ONLY treat direct pointer drag as manual scroll — NEVER programmatic animateTo.
                  if (notification.dragDetails != null) {
                    _onUserManualScroll();
                  }
                  return false;
                },
                child: ShaderMask(
                  shaderCallback: (bounds) => const LinearGradient(
                    begin: Alignment.topCenter,
                    end: Alignment.bottomCenter,
                    colors: [
                      Colors.transparent,
                      Colors.white,
                      Colors.white,
                      Colors.transparent,
                    ],
                    stops: [0.0, 0.14, 0.86, 1.0],
                  ).createShader(bounds),
                  blendMode: BlendMode.dstIn,
                  child: SingleChildScrollView(
                    key: _viewportKey,
                    controller: _scrollController,
                    padding: EdgeInsets.fromLTRB(8, topPad, 8, bottomPad),
                    child: Column(
                      crossAxisAlignment: centered
                          ? CrossAxisAlignment.center
                          : CrossAxisAlignment.stretch,
                      children: [
                        for (var index = 0; index < lines.length; index++)
                          _buildLyricLineTile(
                            index: index,
                            line: lines[index],
                            activeIdx: activeIdx,
                            centered: centered,
                          ),
                      ],
                    ),
                  ),
                ),
              ),
            ),
            if (_userPausedAutoScroll && activeIdx >= 0)
              Positioned(
                left: 0,
                right: 0,
                bottom: 14,
                child: Center(
                  child: Material(
                    color: Colors.transparent,
                    child: InkWell(
                      key: const Key('lyrics_back_to_current_pill'),
                      onTap: () => _clearManualScrollPause(
                        recenter: true,
                        animate: true,
                      ),
                      borderRadius: BorderRadius.circular(999),
                      child: Container(
                        padding: const EdgeInsets.symmetric(
                          horizontal: 14,
                          vertical: 8,
                        ),
                        decoration: BoxDecoration(
                          color: const Color(0xFF141418)
                              .withValues(alpha: 0.92),
                          borderRadius: BorderRadius.circular(999),
                          border: Border.all(
                            color: widget.accentColor.withValues(alpha: 0.55),
                            width: 1,
                          ),
                          boxShadow: [
                            BoxShadow(
                              color: Colors.black.withValues(alpha: 0.55),
                              blurRadius: 16,
                              offset: const Offset(0, 6),
                            ),
                          ],
                        ),
                        child: Row(
                          mainAxisSize: MainAxisSize.min,
                          children: [
                            Icon(
                              SonaIcons.centerFocus,
                              size: 15,
                              color: widget.accentColor,
                            ),
                            const SizedBox(width: 7),
                            Text(
                              widget.strings.lyricsBackToCurrentLine,
                              style: const TextStyle(
                                fontSize: 12.5,
                                fontWeight: FontWeight.w600,
                                color: AppColors.textPrimary,
                              ),
                            ),
                          ],
                        ),
                      ),
                    ),
                  ),
                ),
              ),
          ],
        );
      },
    );
  }

  Widget _buildLyricLineTile({
    required int index,
    required LyricLine line,
    required int activeIdx,
    required bool centered,
  }) {
    final isActive = index == activeIdx;
    final isPast = activeIdx >= 0 && index < activeIdx;
    final textColor = isActive
        ? Colors.white
        : isPast
        ? Colors.white.withValues(alpha: 0.20)
        : Colors.white.withValues(alpha: 0.30);

    return KeyedSubtree(
      key: _lineKeys[index],
      child: Padding(
        padding: const EdgeInsets.symmetric(vertical: 4),
        child: GestureDetector(
          behavior: HitTestBehavior.opaque,
          onTap: () {
            _clearManualScrollPause(recenter: false);
            unawaited(widget.appState.lyrics.seekToLine(index));
            _lastCenteredLine = index;
            WidgetsBinding.instance.addPostFrameCallback((_) {
              if (!mounted) return;
              _scrollToLine(index, animate: true);
            });
          },
          child: AnimatedContainer(
            duration: const Duration(milliseconds: 220),
            curve: Curves.easeOutCubic,
            decoration: BoxDecoration(
              color: isActive
                  ? Colors.white.withValues(alpha: 0.08)
                  : Colors.transparent,
              borderRadius: BorderRadius.circular(10),
            ),
            child: IntrinsicHeight(
              child: Row(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  // Fixed 3px accent indicator bar -> zero horizontal reflow on activation.
                  AnimatedContainer(
                    duration: const Duration(milliseconds: 220),
                    curve: Curves.easeOutCubic,
                    width: 3,
                    margin: const EdgeInsets.symmetric(vertical: 8),
                    decoration: BoxDecoration(
                      color: isActive ? widget.accentColor : Colors.transparent,
                      borderRadius: BorderRadius.circular(99),
                    ),
                  ),
                  Expanded(
                    child: Padding(
                      padding: const EdgeInsets.fromLTRB(13, 10, 28, 10),
                      child: AnimatedDefaultTextStyle(
                        duration: const Duration(milliseconds: 220),
                        curve: Curves.easeOutCubic,
                        style: TextStyle(
                          fontSize: 20,
                          height: 1.45,
                          fontWeight: FontWeight.w700,
                          letterSpacing: -0.25,
                          color: textColor,
                          shadows: isActive
                              ? [
                                  Shadow(
                                    color: Colors.white.withValues(alpha: 0.32),
                                    blurRadius: 16,
                                  ),
                                ]
                              : null,
                        ),
                        child: Text(
                          key: Key('synced_lyric_line_$index'),
                          line.text.isEmpty ? '• • •' : line.text,
                          textAlign: centered
                              ? TextAlign.center
                              : TextAlign.left,
                        ),
                      ),
                    ),
                  ),
                ],
              ),
            ),
          ),
        ),
      ),
    );
  }
}

final class _NowPlayingAutoplayRow extends StatelessWidget {
  const _NowPlayingAutoplayRow({
    super.key,
    required this.switchKey,
    required this.strings,
    required this.value,
    required this.onChanged,
  });

  final Key switchKey;
  final AppStrings strings;
  final bool value;
  final ValueChanged<bool> onChanged;

  @override
  Widget build(BuildContext context) {
    return Padding(
      padding: const EdgeInsets.fromLTRB(4, 0, 4, 2),
      child: Row(
        children: [
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  strings.autoplayTitle,
                  style: const TextStyle(
                    fontSize: 14.5,
                    fontWeight: FontWeight.w700,
                    color: AppColors.textPrimary,
                  ),
                ),
                const SizedBox(height: 2),
                Text(
                  strings.autoplaySubtitle,
                  style: const TextStyle(
                    fontSize: 12.5,
                    color: AppColors.textMuted,
                  ),
                ),
              ],
            ),
          ),
          const SizedBox(width: 12),
          Switch(
            key: switchKey,
            value: value,
            activeThumbColor: const Color(0xFF3EA6FF),
            activeTrackColor: const Color(0xFF3EA6FF).withValues(alpha: 0.42),
            inactiveThumbColor: AppColors.textMuted,
            inactiveTrackColor: Colors.white.withValues(alpha: 0.14),
            onChanged: onChanged,
          ),
        ],
      ),
    );
  }
}

final class _AutoplayOffHintCard extends StatelessWidget {
  const _AutoplayOffHintCard({required this.strings});

  final AppStrings strings;

  @override
  Widget build(BuildContext context) {
    return Container(
      margin: const EdgeInsets.symmetric(horizontal: 4),
      padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 10),
      decoration: BoxDecoration(
        color: Colors.white.withValues(alpha: 0.04),
        borderRadius: BorderRadius.circular(8),
        border: Border.all(color: Colors.white.withValues(alpha: 0.08)),
      ),
      child: Row(
        children: [
          const Icon(SonaIcons.queue, size: 16, color: AppColors.textMuted),
          const SizedBox(width: 8),
          Expanded(
            child: Text(
              strings.autoplayOffHint,
              style: const TextStyle(
                fontSize: 12.5,
                color: AppColors.textMuted,
              ),
            ),
          ),
        ],
      ),
    );
  }
}
