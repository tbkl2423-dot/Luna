/// Playlist detail & tracklist screen opened from the sidebar playlists or Library.
///
/// Ownership: `lib/ui/screens/`. Uses `package:material_ui/material_ui.dart` and `lib/state/` only.
/// NEVER imports `lib/core/`.
library;

import 'package:ytmusic_client/ui/widgets/motion/notice_stack.dart';
import 'package:ytmusic_client/ui/widgets/motion/remove_gesture.dart';

import 'dart:math';

import 'package:material_ui/material_ui.dart';
import 'package:ytmusic_client/ui/widgets/motion/feed_entrance.dart';
import 'package:ytmusic_client/state/app_state.dart';
import 'package:ytmusic_client/state/models/models.dart';
import 'package:ytmusic_client/ui/escritorio.dart';
import 'package:ytmusic_client/ui/i18n/app_strings.dart';
import 'package:ytmusic_client/ui/theme/app_theme.dart';
import 'package:ytmusic_client/ui/theme/sona_icons.dart';
import 'package:ytmusic_client/ui/theme/formatters.dart';
import 'package:ytmusic_client/ui/widgets/beat_indicator.dart';
import 'package:ytmusic_client/ui/widgets/motion/tactile_reorder_list.dart';
import 'package:ytmusic_client/ui/widgets/playlist_editor.dart';
import 'package:ytmusic_client/ui/widgets/download_progress.dart';
import 'package:ytmusic_client/ui/widgets/track_actions.dart';
import 'package:ytmusic_client/ui/widgets/track_artwork.dart';
import 'package:ytmusic_client/ui/widgets/track_tile.dart';

final class PlaylistDetailScreen extends StatelessWidget {
  const PlaylistDetailScreen({
    super.key,
    required this.appState,
    required this.strings,
    required this.filterQuery,
  });

  final AppState appState;
  final AppStrings strings;
  final String filterQuery;

  @override
  Widget build(BuildContext context) {
    return AnimatedBuilder(
      animation: Listenable.merge([
        appState.library,
        appState.settings,
        appState.playback.transport,
        appState.downloads,
        appState.palette,
      ]),
      builder: (context, _) {
        final lib = appState.library;

        final pb = appState.playback.snapshot;
        final palette = AppPaletteColors.of(context, appState.palette.palette);
        final playlist = lib.activePlaylist;
        if (playlist == null) {
          return Center(
            child: Text(
              strings.playlistEmpty,
              style: const TextStyle(color: AppColors.textMuted),
            ),
          );
        }

        final width = MediaQuery.sizeOf(context).width;
        final isCompact = width < 720;
        final horizontalPad = isCompact ? 14.0 : 28.0;

        final allTracks = lib.activePlaylistTracks;
        final query = filterQuery.trim().toLowerCase();
        final tracks = query.isEmpty
            ? allTracks
            : allTracks
                  .where(
                    (t) =>
                        t.title.toLowerCase().contains(query) ||
                        t.artistLabel.toLowerCase().contains(query),
                  )
                  .toList();

        final displayTitle = playlist.isLikedMusic
            ? strings.likedMusicTitle
            : strings.localizeItemTitle(playlist.title);
        final displaySubtitle = playlist.isPinned && playlist.subtitle.isEmpty
            ? strings.autoPlaylistSubtitle
            : lib.playlistDescription(playlist.playlistId) ?? playlist.subtitle;
        final heroThumb =
            appState.settings.playlistCover(playlist.playlistId) ??
            pickBestThumbnailUrl(playlist.thumbnails) ??
            (allTracks.isNotEmpty
                ? pickBestThumbnailUrl(
                    allTracks.first.thumbnails,
                    videoId: allTracks.first.videoId,
                  )
                : null);

        return ScrollConfiguration(
          behavior: const NoMouseDragScrollBehavior(),
          child: FeedEntrance(
            padding: EdgeInsets.fromLTRB(horizontalPad, 8, horizontalPad, 40),
            children: [
              // Hero Header
              Wrap(
                spacing: 20,
                runSpacing: 16,
                crossAxisAlignment: WrapCrossAlignment.end,
                children: [
                  TrackArtwork(
                    url: heroThumb,
                    size: isCompact ? 120 : 164,
                    borderRadius: 10,
                  ),
                  ConstrainedBox(
                    constraints: const BoxConstraints(maxWidth: 520),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        if (displaySubtitle.isNotEmpty)
                          Text(
                            displaySubtitle,
                            style: const TextStyle(
                              fontSize: 13,
                              color: AppColors.textMuted,
                            ),
                          ),
                        const SizedBox(height: 6),
                        Text(
                          displayTitle,
                          maxLines: 2,
                          overflow: TextOverflow.ellipsis,
                          style: TextStyle(
                            fontSize: isCompact ? 24 : 30,
                            fontWeight: FontWeight.w700,
                            letterSpacing: -0.8,
                            color: AppColors.textPrimary,
                          ),
                        ),
                        const SizedBox(height: 8),
                        Text(
                          strings.trackCountLabel(allTracks.length),
                          style: const TextStyle(
                            fontSize: 13,
                            color: AppColors.textMuted,
                          ),
                        ),
                        const SizedBox(height: 16),
                        Wrap(
                          spacing: 10,
                          runSpacing: 8,
                          children: [
                            InkWell(
                              onTap: allTracks.isEmpty
                                  ? null
                                  : () => appState.queue.loadTracks(
                                      allTracks,
                                      origin: QueueOrigin.home,
                                      autoPlay: true,
                                    ),
                              borderRadius: BorderRadius.circular(999),
                              child: Opacity(
                                opacity: allTracks.isEmpty ? 0.45 : 1.0,
                                child: Container(
                                  height: 36,
                                  padding: const EdgeInsets.symmetric(
                                    horizontal: 16,
                                  ),
                                  decoration: BoxDecoration(
                                    color: AppColors.textPrimary,
                                    borderRadius: BorderRadius.circular(999),
                                  ),
                                  child: Row(
                                    mainAxisSize: MainAxisSize.min,
                                    children: [
                                      const Icon(
                                        SonaIcons.play,
                                        size: 18,
                                        color: AppColors.bg,
                                      ),
                                      const SizedBox(width: 6),
                                      Text(
                                        strings.playAll,
                                        style: const TextStyle(
                                          fontSize: 13,
                                          fontWeight: FontWeight.w600,
                                          color: AppColors.bg,
                                        ),
                                      ),
                                    ],
                                  ),
                                ),
                              ),
                            ),
                            InkWell(
                              onTap: allTracks.isEmpty
                                  ? null
                                  : () {
                                      final shuffled = List<Track>.from(
                                        allTracks,
                                      )..shuffle(Random());
                                      appState.queue.loadTracks(
                                        shuffled,
                                        origin: QueueOrigin.home,
                                        autoPlay: true,
                                      );
                                    },
                              borderRadius: BorderRadius.circular(999),
                              child: Opacity(
                                opacity: allTracks.isEmpty ? 0.45 : 1.0,
                                child: Container(
                                  height: 36,
                                  padding: const EdgeInsets.symmetric(
                                    horizontal: 14,
                                  ),
                                  decoration: BoxDecoration(
                                    color: const Color(0xFF24242B),
                                    borderRadius: BorderRadius.circular(999),
                                    border: Border.all(color: AppColors.border),
                                  ),
                                  child: Row(
                                    mainAxisSize: MainAxisSize.min,
                                    children: [
                                      const Icon(
                                        SonaIcons.shuffle,
                                        size: 16,
                                        color: AppColors.textPrimary,
                                      ),
                                      const SizedBox(width: 6),
                                      Text(
                                        strings.shufflePlay,
                                        style: const TextStyle(
                                          fontSize: 13,
                                          fontWeight: FontWeight.w600,
                                          color: AppColors.textPrimary,
                                        ),
                                      ),
                                    ],
                                  ),
                                ),
                              ),
                            ),
                            InkWell(
                              key: const ValueKey('yt-download-all'),
                              onTap: allTracks.isEmpty
                                  ? null
                                  : () {
                                      final queued = appState.downloads
                                          .downloadTracks(allTracks);
                                      AppToastHost.show(
                                        context,
                                        message: queued
                                            ? strings.downloadQueued
                                            : strings.writeFailure,
                                      );
                                    },
                              borderRadius: BorderRadius.circular(999),
                              child: Opacity(
                                opacity: allTracks.isEmpty ? 0.45 : 1.0,
                                child: Container(
                                  height: 36,
                                  padding: const EdgeInsets.symmetric(
                                    horizontal: 14,
                                  ),
                                  decoration: BoxDecoration(
                                    color: const Color(0xFF24242B),
                                    borderRadius: BorderRadius.circular(999),
                                    border: Border.all(color: AppColors.border),
                                  ),
                                  child: Row(
                                    mainAxisSize: MainAxisSize.min,
                                    children: [
                                      const Icon(
                                        SonaIcons.download,
                                        size: 16,
                                        color: AppColors.textPrimary,
                                      ),
                                      const SizedBox(width: 6),
                                      Text(
                                        strings.downloadAll,
                                        style: const TextStyle(
                                          fontSize: 13,
                                          fontWeight: FontWeight.w600,
                                          color: AppColors.textPrimary,
                                        ),
                                      ),
                                    ],
                                  ),
                                ),
                              ),
                            ),
                            if (playlist.canManage)
                              for (final delete in [false, true])
                                TextButton(
                                  key: ValueKey(
                                    delete
                                        ? 'yt-delete-playlist'
                                        : 'yt-edit-playlist',
                                  ),
                                  onPressed:
                                      lib.writingPlaylist(playlist.playlistId)
                                      ? null
                                      : () => managePlaylist(
                                          context,
                                          appState,
                                          strings,
                                          delete: delete,
                                          yt: playlist,
                                        ),
                                  child: Text(
                                    delete
                                        ? strings.deletePlaylist
                                        : strings.editPlaylist,
                                    style: delete
                                        ? const TextStyle(
                                            color: AppColors.danger,
                                          )
                                        : null,
                                  ),
                                ),
                            // En el escritorio no hay menu lateral donde fijarla.
                            if (!playlist.isLikedMusic && !Escritorio.activo)
                              Builder(
                                builder: (context) {
                                  final isPinned = lib.isUserPinnedToSidebar(
                                    playlist.browseId,
                                  );
                                  return InkWell(
                                    onTap: () =>
                                        lib.togglePinSidebarPlaylist(playlist),
                                    borderRadius: BorderRadius.circular(999),
                                    child: Container(
                                      height: 36,
                                      padding: const EdgeInsets.symmetric(
                                        horizontal: 14,
                                      ),
                                      decoration: BoxDecoration(
                                        color: isPinned
                                            ? palette.accent.withValues(
                                                alpha: 0.16,
                                              )
                                            : const Color(0xFF24242B),
                                        borderRadius: BorderRadius.circular(
                                          999,
                                        ),
                                        border: Border.all(
                                          color: isPinned
                                              ? palette.accent.withValues(
                                                  alpha: 0.45,
                                                )
                                              : AppColors.border,
                                        ),
                                      ),
                                      child: Row(
                                        mainAxisSize: MainAxisSize.min,
                                        children: [
                                          Icon(
                                            isPinned
                                                ? SonaIcons.pinActive
                                                : SonaIcons.pin,
                                            size: 16,
                                            color: isPinned
                                                ? palette.accent
                                                : AppColors.textPrimary,
                                          ),
                                          const SizedBox(width: 6),
                                          Text(
                                            isPinned
                                                ? strings.actionUnpinFromSidebar
                                                : strings.actionPinToSidebar,
                                            style: TextStyle(
                                              fontSize: 13,
                                              fontWeight: FontWeight.w600,
                                              color: isPinned
                                                  ? palette.accent
                                                  : AppColors.textPrimary,
                                            ),
                                          ),
                                        ],
                                      ),
                                    ),
                                  );
                                },
                              ),
                          ],
                        ),
                      ],
                    ),
                  ),
                ],
              ),
              const SizedBox(height: 16),
              DownloadProgress(
                downloads: appState.downloads,
                strings: strings,
                accent: palette.accent,
              ),
              const SizedBox(height: 8),
              const Divider(height: 1, color: AppColors.border),
              const SizedBox(height: 12),

              if (lib.activePlaylistLoading)
                Padding(
                  padding: const EdgeInsets.symmetric(vertical: 40),
                  child: Center(
                    child: BeatIndicator(
                      color: palette.accent,
                      label: strings.loading,
                      showTimer: true,
                    ),
                  ),
                )
              else if (lib.activePlaylistError != null)
                Padding(
                  padding: const EdgeInsets.symmetric(vertical: 32),
                  child: Column(
                    children: [
                      Text(
                        lib.activePlaylistError!.userMessage,
                        textAlign: TextAlign.center,
                        style: const TextStyle(color: AppColors.textMuted),
                      ),
                      const SizedBox(height: 12),
                      OutlinedButton(
                        onPressed: () => lib.openPlaylist(playlist),
                        child: Text(strings.retry),
                      ),
                    ],
                  ),
                )
              else if (tracks.isEmpty)
                Padding(
                  padding: const EdgeInsets.symmetric(vertical: 36),
                  child: Center(
                    child: Text(
                      query.isNotEmpty
                          ? strings.filterNoMatches(filterQuery.trim())
                          : strings.playlistEmpty,
                      style: const TextStyle(color: AppColors.textMuted),
                    ),
                  ),
                )
              else if (playlist.canManage &&
                  query.isEmpty &&
                  tracks.length > 1 &&
                  tracks.every(
                    (t) => t.setVideoId != null && t.setVideoId!.isNotEmpty,
                  ))
                TactileReorderList(
                  key: const ValueKey('yt-playlist-reorder-list'),
                  itemCount: tracks.length,
                  shrinkWrap: true,
                  physics: const NeverScrollableScrollPhysics(),
                  accentColor: palette.accent,
                  onReorder: (oldIndex, newIndex) async {
                    final ok = await lib.reorderActivePlaylistTrack(
                      oldIndex,
                      newIndex,
                    );
                    if (!ok && context.mounted) {
                      AppToastHost.show(context, message: strings.writeFailure);
                    }
                  },
                  itemBuilder: (context, i) {
                    final track = tracks[i];
                    return RemoveGesture(
                      key: ValueKey(
                        'yt-row-${track.setVideoId ?? track.videoId}-$i',
                      ),
                      enabled: true,
                      deleteLabel: strings.actionSwipeRemove,
                      confirmDelete: () async {
                        final ok = await lib.removePlaylistTrack(
                          playlist,
                          track,
                        );
                        if (!ok && context.mounted) {
                          AppToastHost.show(
                            context,
                            message: strings.writeFailure,
                          );
                        }
                        return ok;
                      },
                      child: TrackTile(
                        track: track,
                        accentColor: palette.accent,
                        indexLabel: i + 1,
                        reorderIndex: i,
                        isCurrent: pb.track?.videoId == track.videoId,
                        isPlaying:
                            pb.track?.videoId == track.videoId &&
                            pb.phase == PlaybackPhase.playing,
                        downloadStatus: appState.downloads.statusFor(
                          track.videoId,
                        ),
                        onDownloadTap: () =>
                            appState.downloads.downloadTrack(track),
                        rating: lib.ratingOf(track),
                        strings: strings,
                        onLike: () => lib.toggleLike(track),
                        onDislike: () => lib.toggleDislike(track),
                        onMoreTap: (pos) => showTrackContextMenu(
                          context: context,
                          globalPosition: pos,
                          appState: appState,
                          strings: strings,
                          track: track,
                          fromPlaylist: playlist,
                        ),
                        onTap: () {
                          final rotated = [
                            ...allTracks.sublist(allTracks.indexOf(track)),
                          ];
                          appState.queue.loadTracks(
                            rotated,
                            origin: QueueOrigin.home,
                            autoPlay: true,
                          );
                        },
                      ),
                    );
                  },
                )
              else
                for (var i = 0; i < tracks.length; i++)
                  RemoveGesture(
                    key: ObjectKey(tracks[i]),
                    enabled:
                        playlist.isLikedMusic ||
                        (playlist.canManage && tracks[i].setVideoId != null),
                    deleteLabel: strings.actionSwipeRemove,

                    confirmDelete: () async {
                      final ok = await lib.removePlaylistTrack(
                        playlist,
                        tracks[i],
                      );
                      if (!ok && context.mounted) {
                        AppToastHost.show(
                          context,
                          message: strings.writeFailure,
                        );
                      }
                      return ok;
                    },
                    child: TrackTile(
                      track: tracks[i],
                      accentColor: palette.accent,
                      indexLabel: i + 1,
                      isCurrent: pb.track?.videoId == tracks[i].videoId,
                      isPlaying:
                          pb.track?.videoId == tracks[i].videoId &&
                          pb.phase == PlaybackPhase.playing,
                      downloadStatus: appState.downloads.statusFor(
                        tracks[i].videoId,
                      ),
                      onDownloadTap: () =>
                          appState.downloads.downloadTrack(tracks[i]),
                      rating: lib.ratingOf(tracks[i]),
                      strings: strings,
                      onLike: () => lib.toggleLike(tracks[i]),
                      onDislike: () => lib.toggleDislike(tracks[i]),
                      onMoreTap: (pos) => showTrackContextMenu(
                        context: context,
                        globalPosition: pos,
                        appState: appState,
                        strings: strings,
                        track: tracks[i],
                        fromPlaylist: playlist,
                      ),
                      onTap: () {
                        final rotated = [
                          ...allTracks.sublist(allTracks.indexOf(tracks[i])),
                        ];
                        appState.queue.loadTracks(
                          rotated,
                          origin: QueueOrigin.home,
                          autoPlay: true,
                        );
                      },
                    ),
                  ),
            ],
          ),
        );
      },
    );
  }
}
