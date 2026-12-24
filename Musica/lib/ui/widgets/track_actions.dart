/// Shared YouTube Music-style track/card context menu (`⋮`), playlist picker, and hover overlays.
///
/// Ownership: `lib/ui/widgets/`. Uses `package:material_ui/material_ui.dart` and `lib/state/` only.
/// NEVER imports `lib/core/`.
library;

import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';
import 'package:ytmusic_client/state/app_state.dart';
import 'package:ytmusic_client/state/apple_state.dart';
import 'package:ytmusic_client/state/commands.dart';
import 'package:ytmusic_client/state/models/models.dart';
import 'package:ytmusic_client/ui/i18n/app_strings.dart';
import 'package:ytmusic_client/ui/theme/app_theme.dart';
import 'package:ytmusic_client/ui/theme/sona_icons.dart';
import 'package:ytmusic_client/ui/widgets/motion/notice_stack.dart';

import 'package:ytmusic_client/ui/widgets/playlist_editor.dart';

enum _TrackMenuAction {
  like,
  removeFromPlaylist,
  goToAlbum,
  copyLink,
  startMix,
  playNext,
  addToQueue,
  download,
  saveToPlaylist,
  removeFromQueue,
  goToArtist,
  pinListenAgain,
  dismissQueue,
}

enum _FeedItemMenuAction { playNow, pinToSidebar, goToArtist, copyLink }

void _showToast(
  BuildContext context,
  String message, {
  String? actionLabel,
  VoidCallback? onAction,
  IconData? icon,
}) {
  AppToastHost.show(
    context,
    message: message,
    actionLabel: actionLabel,
    onAction: onAction,
    icon: icon,
  );
}

Future<bool> showAddToPlaylistPicker({
  required BuildContext context,
  required AppState appState,
  required AppStrings strings,
  required Track track,
}) async {
  // Luna: con la cuenta de Apple se guarda en sus playlists, no hace falta la de YouTube.
  final deApple = appState.library.guardaAjena != null;
  if (!deApple && !appState.settings.authStatus.isAuthenticated) {
    _showToast(context, strings.playlistAuthRequired);
    return false;
  }
  if (!deApple && AppleMusica.pendiente(track)) {
    final lista = await appState.apple.alista(track);
    if (!context.mounted) return false;
    if (lista == null) {
      _showToast(context, strings.writeFailure);
      return false;
    }
    track = lista;
  }
  final generation = appState.library.accountGeneration;
  final editable = appState.library.paraGuardar;
  if (deApple && editable.isEmpty) {
    _showToast(
      context,
      'Todavía no hay playlists en tu cuenta de Apple Music.',
    );
    return false;
  }
  final nueva = deApple ? 0 : 1;
  const create = LibraryPlaylist(browseId: '', title: '');
  var picked = await showDialog<LibraryPlaylist>(
    context: context,
    builder: (ctx) => AlertDialog(
      title: Text(strings.actionSaveToPlaylist),
      content: SizedBox(
        width: 360,
        child: ConstrainedBox(
          constraints: const BoxConstraints(maxHeight: 340),
          child: ListView.separated(
            shrinkWrap: true,
            itemCount: editable.length + nueva,
            separatorBuilder: (_, _) =>
                const Divider(height: 1, color: AppColors.border),
            itemBuilder: (ctx, i) {
              if (i < nueva) {
                return ListTile(
                  leading: const Icon(SonaIcons.newPlaylist),
                  title: Text(strings.newPlaylist),
                  onTap: () => Navigator.pop(ctx, create),
                );
              }
              final pl = editable[i - nueva];
              return ListTile(
                dense: true,
                title: Text(
                  strings.localizeItemTitle(pl.title),
                  maxLines: 1,
                  overflow: TextOverflow.ellipsis,
                  style: const TextStyle(
                    fontSize: 13.5,
                    fontWeight: FontWeight.w600,
                    color: AppColors.textPrimary,
                  ),
                ),
                subtitle: pl.subtitle.isNotEmpty
                    ? Text(
                        pl.subtitle,
                        maxLines: 1,
                        overflow: TextOverflow.ellipsis,
                        style: const TextStyle(
                          fontSize: 12,
                          color: AppColors.textMuted,
                        ),
                      )
                    : null,
                onTap: () => Navigator.of(ctx).pop(pl),
              );
            },
          ),
        ),
      ),
      actions: [
        TextButton(
          onPressed: () => Navigator.of(ctx).pop(),
          child: Text(strings.cancel),
        ),
      ],
    ),
  );

  if (identical(picked, create) &&
      context.mounted &&
      generation == appState.library.accountGeneration) {
    picked = await createYouTubePlaylist(
      context,
      appState,
      strings,
      onFailure: () => _showToast(context, strings.writeFailure),
    );
  }
  if (picked == null ||
      !context.mounted ||
      generation != appState.library.accountGeneration) {
    return false;
  }
  if (deApple) _showToast(context, 'Guardando en «${picked.title}»…');
  final res = await appState.library.addTrackToPlaylist(
    playlist: picked,
    videoId: track.videoId,
    track: track,
  );
  if (!context.mounted || generation != appState.library.accountGeneration) {
    return false;
  }
  if (res is CommandSuccess<String>) {
    _showToast(context, strings.toastAddedToPlaylist(picked.title));
    return true;
  } else if (res case CommandFailure(:final failure)) {
    _showToast(context, failure.userMessage);
  }
  return false;
}

/// Shows the YouTube Music-style `⋮` popup menu anchored at [globalPosition] for a [Track].
Future<void> showTrackContextMenu({
  required BuildContext context,
  required Offset globalPosition,
  required AppState appState,
  required AppStrings strings,
  required Track track,
  LibraryPlaylist? fromPlaylist,
  int? queueIndex,
  VoidCallback? onCloseQueue,
}) async {
  final overlay = Overlay.of(context).context.findRenderObject() as RenderBox?;
  if (overlay == null) return;

  final downloaded = appState.downloads.isDownloaded(track.videoId);
  final generation = appState.library.accountGeneration;
  final liked = appState.library.ratingOf(track) == TrackRating.liked;
  final pinned = appState.settings.isTrackPinned(track.videoId);

  final selected = await showMenu<_TrackMenuAction>(
    context: context,
    color: AppColors.panel,
    shape: RoundedRectangleBorder(
      borderRadius: BorderRadius.circular(10),
      side: const BorderSide(color: AppColors.borderHover),
    ),
    position: RelativeRect.fromRect(
      Rect.fromLTWH(globalPosition.dx, globalPosition.dy, 1, 1),
      Offset.zero & overlay.size,
    ),
    items: [
      _menuItem(
        _TrackMenuAction.startMix,
        SonaIcons.radio,
        strings.actionStartMix,
      ),
      _menuItem(
        _TrackMenuAction.playNext,
        SonaIcons.playNext,
        strings.actionPlayNext,
      ),
      _menuItem(
        _TrackMenuAction.addToQueue,
        SonaIcons.queue,
        strings.actionAddToQueue,
      ),
      _menuItem(
        _TrackMenuAction.like,
        liked ? SonaIcons.heartActive : SonaIcons.heart,
        liked ? strings.actionUnlike : strings.actionLike,
      ),
      _menuItem(
        _TrackMenuAction.download,
        downloaded ? SonaIcons.downloaded : SonaIcons.download,
        downloaded ? strings.tooltipDownloaded : strings.actionDownload,
      ),
      _menuItem(
        _TrackMenuAction.saveToPlaylist,
        SonaIcons.addToPlaylist,
        strings.actionSaveToPlaylist,
      ),
      if (fromPlaylist != null &&
          (fromPlaylist.isLikedMusic ||
              (fromPlaylist.canManage && track.setVideoId != null)))
        _menuItem(
          _TrackMenuAction.removeFromPlaylist,
          SonaIcons.removeCircle,
          strings.removePlaylistItem,
        ),
      _menuItem(
        _TrackMenuAction.removeFromQueue,
        SonaIcons.removeCircle,
        strings.actionRemoveFromQueue,
      ),
      _menuItem(
        _TrackMenuAction.goToArtist,
        SonaIcons.artist,
        strings.actionGoToArtist,
      ),
      _menuItem(_TrackMenuAction.goToAlbum, SonaIcons.album, strings.openAlbum),
      _menuItem(
        _TrackMenuAction.copyLink,
        SonaIcons.externalLink,
        strings.actionCopyLink,
      ),
      _menuItem(
        _TrackMenuAction.pinListenAgain,
        pinned ? SonaIcons.pinActive : SonaIcons.pin,
        pinned ? strings.actionUnpinListenAgain : strings.actionPinListenAgain,
      ),
      _menuItem(
        _TrackMenuAction.dismissQueue,
        SonaIcons.trash,
        strings.actionDismissQueue,
      ),
    ],
  );

  if (selected == null ||
      !context.mounted ||
      generation != appState.library.accountGeneration) {
    return;
  }
  switch (selected) {
    case _TrackMenuAction.like:
      await appState.library.toggleLike(track);
    case _TrackMenuAction.removeFromPlaylist:
      if (fromPlaylist == null) return;
      final ok = await appState.library.removePlaylistTrack(
        fromPlaylist,
        track,
      );
      if (!ok && context.mounted && !fromPlaylist.isLikedMusic) {
        _showToast(context, strings.writeFailure);
      }
    case _TrackMenuAction.goToAlbum:
      final album = track.album;
      if (album != null && (album.id?.isNotEmpty ?? false)) {
        await appState.library.openAlbum(album);
      } else {
        _showToast(context, strings.albumUnavailable);
      }
    case _TrackMenuAction.copyLink:
      await Clipboard.setData(
        ClipboardData(
          text: Uri.https('music.youtube.com', '/watch', {
            'v': track.videoId,
          }).toString(),
        ),
      );
      if (context.mounted) _showToast(context, strings.toastLinkCopied);
    case _TrackMenuAction.startMix:
      await appState.queue.startRadio(track, autoPlay: true);
    case _TrackMenuAction.playNext:
      await appState.queue.playNext(track);
      if (context.mounted) _showToast(context, strings.toastAddedNext);
    case _TrackMenuAction.addToQueue:
      final wasAutoplay = appState.queue.autoplayEnabled;
      await appState.queue.addToQueue(track);
      if (context.mounted) {
        _showToast(
          context,
          wasAutoplay
              ? strings.toastAddedQueueAutoplayOff
              : strings.toastAddedQueue,
        );
      }
    case _TrackMenuAction.download:
      if (!downloaded) {
        await appState.downloads.downloadTrack(track);
      }
    case _TrackMenuAction.saveToPlaylist:
      await showAddToPlaylistPicker(
        context: context,
        appState: appState,
        strings: strings,
        track: track,
      );
    case _TrackMenuAction.removeFromQueue:
      final items = appState.queue.snapshot.items;
      final targetIdx =
          queueIndex ??
          items.indexWhere((i) => i.track.videoId == track.videoId);
      final removedItem = (targetIdx >= 0 && targetIdx < items.length)
          ? items[targetIdx]
          : null;
      final res = queueIndex != null
          ? await appState.queue.removeAt(queueIndex)
          : await appState.queue.removeByVideoId(track.videoId);
      if (context.mounted && res.ok) {
        _showToast(
          context,
          strings.toastRemovedFromQueue,
          actionLabel: removedItem != null ? strings.actionUndo : null,
          onAction: removedItem != null
              ? () => appState.queue.insertAt(targetIdx, removedItem)
              : null,
          icon: SonaIcons.trash,
        );
      }
    case _TrackMenuAction.goToArtist:
      final artistId = track.artists
          .where((a) => a.id != null && a.id!.trim().isNotEmpty)
          .map((a) => a.id!.trim())
          .firstOrNull;
      final artistName = track.artists.isNotEmpty
          ? track.artists.first.name
          : track.artistLabel;
      if (artistName.trim().isNotEmpty && artistName != 'Unknown artist') {
        await appState.library.openArtist(
          browseId: artistId,
          artistName: artistName,
        );
      } else if (context.mounted) {
        _showToast(context, strings.toastArtistUnavailable);
      }
    case _TrackMenuAction.pinListenAgain:
      final res = await appState.settings.togglePinTrack(track);
      if (context.mounted) {
        if (res case CommandSuccess<bool>(:final value)) {
          _showToast(
            context,
            value == true
                ? strings.toastPinnedListenAgain
                : strings.toastUnpinnedListenAgain,
          );
        }
      }
    case _TrackMenuAction.dismissQueue:
      await appState.queue.clear();
      await appState.playback.stop();
      onCloseQueue?.call();
      if (context.mounted) {
        _showToast(context, strings.toastQueueDismissed);
      }
  }
}

/// Shows the `⋮` popup menu for non-track [FeedItem] cards (playlist, album, artist).
Future<void> showFeedItemContextMenu({
  required BuildContext context,
  required Offset globalPosition,
  required AppState appState,
  required AppStrings strings,
  required FeedItem item,
  required VoidCallback onPlay,
}) async {
  if (item case FeedTrack(:final track)) {
    await showTrackContextMenu(
      context: context,
      globalPosition: globalPosition,
      appState: appState,
      strings: strings,
      track: track,
    );
    return;
  }

  final overlay = Overlay.of(context).context.findRenderObject() as RenderBox?;
  if (overlay == null) return;

  final shareUrl = switch (item) {
    FeedPlaylist(:final browseId) =>
      'https://music.youtube.com/playlist?list=${browseId.startsWith('VL') ? browseId.substring(2) : browseId}',
    FeedAlbum(:final browseId) => 'https://music.youtube.com/browse/$browseId',
    FeedArtist(:final browseId) =>
      'https://music.youtube.com/channel/$browseId',
    FeedTrack(:final track) =>
      'https://music.youtube.com/watch?v=${track.videoId}',
  };

  final artistTarget = switch (item) {
    FeedArtist(:final browseId, :final name) => (id: browseId, name: name),
    FeedAlbum(:final artistBrowseId, :final artistName, :final album) =>
      (artistName != null && artistName.isNotEmpty)
          ? (id: artistBrowseId, name: artistName)
          : (id: artistBrowseId, name: album.name),
    _ => null,
  };

  final pinnablePlaylist = switch (item) {
    FeedPlaylist(
      :final browseId,
      :final title,
      :final thumbnails,
      :final subtitle,
    )
        when browseId.isNotEmpty && browseId != 'VLLM' && browseId != 'LM' =>
      LibraryPlaylist(
        browseId: browseId,
        title: title,
        subtitle: subtitle ?? '',
        thumbnails: thumbnails,
      ),
    FeedAlbum(:final browseId, :final album, :final thumbnails, :final subtitle)
        when browseId.isNotEmpty =>
      LibraryPlaylist(
        browseId: browseId,
        title: album.name,
        subtitle: subtitle ?? '',
        thumbnails: thumbnails,
      ),
    _ => null,
  };
  final isAlreadyPinned =
      pinnablePlaylist != null &&
      appState.library.isUserPinnedToSidebar(pinnablePlaylist.browseId);

  final selected = await showMenu<_FeedItemMenuAction>(
    context: context,
    color: AppColors.panel,
    shape: RoundedRectangleBorder(
      borderRadius: BorderRadius.circular(10),
      side: const BorderSide(color: AppColors.borderHover),
    ),
    position: RelativeRect.fromRect(
      Rect.fromLTWH(globalPosition.dx, globalPosition.dy, 1, 1),
      Offset.zero & overlay.size,
    ),
    items: [
      _menuItem(
        _FeedItemMenuAction.playNow,
        SonaIcons.play,
        strings.actionPlayNow,
      ),
      if (pinnablePlaylist != null)
        _menuItem(
          _FeedItemMenuAction.pinToSidebar,
          isAlreadyPinned ? SonaIcons.pin : SonaIcons.pinActive,
          isAlreadyPinned
              ? strings.actionUnpinFromSidebar
              : strings.actionPinToSidebar,
        ),
      if (artistTarget != null)
        _menuItem(
          _FeedItemMenuAction.goToArtist,
          SonaIcons.artist,
          strings.actionGoToArtist,
        ),
      _menuItem(
        _FeedItemMenuAction.copyLink,
        SonaIcons.link,
        strings.actionCopyLink,
      ),
    ],
  );

  if (selected == null || !context.mounted) return;
  switch (selected) {
    case _FeedItemMenuAction.playNow:
      onPlay();
    case _FeedItemMenuAction.pinToSidebar:
      if (pinnablePlaylist != null) {
        await appState.library.togglePinSidebarPlaylist(pinnablePlaylist);
      }
    case _FeedItemMenuAction.goToArtist:
      if (artistTarget != null) {
        await appState.library.openArtist(
          browseId: artistTarget.id,
          artistName: artistTarget.name,
        );
      }
    case _FeedItemMenuAction.copyLink:
      await Clipboard.setData(ClipboardData(text: shareUrl));
      if (context.mounted) _showToast(context, strings.toastLinkCopied);
  }
}

PopupMenuItem<T> _menuItem<T>(T value, IconData icon, String label) {
  return PopupMenuItem<T>(
    value: value,
    height: 38,
    child: Row(
      children: [
        Icon(icon, size: 17, color: AppColors.textPrimary),
        const SizedBox(width: 12),
        Text(
          label,
          style: const TextStyle(
            fontSize: 13,
            fontWeight: FontWeight.w500,
            color: AppColors.textPrimary,
          ),
        ),
      ],
    ),
  );
}

enum CoverOverlayStyle {
  /// Track square cards: dark scrim + large centered white play triangle + top-right `⋮`.
  centeredTrack,

  /// Album / playlist / mix square cards: subtle gradient + top-right `⋮` + bottom-right dark circular white play button.
  cornerCollection,
}

/// YouTube Music-style hover overlay for square cover cards:
/// - `centeredTrack`: dark scrim, large centered white Play/Pause triangle, and top-right `⋮`.
/// - `cornerCollection`: subtle gradient, top-right `⋮`, and bottom-right dark circular white Play button.
final class SquareCoverHoverOverlay extends StatelessWidget {
  const SquareCoverHoverOverlay({
    super.key,
    required this.visible,
    required this.isPlaying,
    required this.moreTooltip,
    required this.onMoreTap,
    this.style = CoverOverlayStyle.centeredTrack,
    this.borderRadius = 6,
  });

  final bool visible;
  final bool isPlaying;
  final String moreTooltip;
  final void Function(Offset globalPos) onMoreTap;
  final CoverOverlayStyle style;
  final double borderRadius;

  @override
  Widget build(BuildContext context) {
    if (!visible) return const SizedBox.shrink();

    final isCorner = style == CoverOverlayStyle.cornerCollection;

    return Positioned.fill(
      child: ClipRRect(
        borderRadius: BorderRadius.circular(borderRadius),
        child: Container(
          decoration: BoxDecoration(
            gradient: LinearGradient(
              begin: Alignment.topCenter,
              end: Alignment.bottomCenter,
              colors: isCorner
                  ? [
                      Colors.black.withValues(alpha: 0.36),
                      Colors.black.withValues(alpha: 0.06),
                      Colors.black.withValues(alpha: 0.32),
                    ]
                  : [
                      Colors.black.withValues(alpha: 0.50),
                      Colors.black.withValues(alpha: 0.34),
                      Colors.black.withValues(alpha: 0.44),
                    ],
            ),
          ),
          child: Stack(
            children: [
              if (isCorner)
                // Album / Playlist style: bottom-right dark translucent circle with crisp white play triangle
                Positioned(
                  right: 10,
                  bottom: 10,
                  child: Container(
                    width: 44,
                    height: 44,
                    decoration: BoxDecoration(
                      shape: BoxShape.circle,
                      color: Colors.black.withValues(alpha: 0.72),
                      boxShadow: [
                        BoxShadow(
                          color: Colors.black.withValues(alpha: 0.45),
                          blurRadius: 12,
                          offset: const Offset(0, 4),
                        ),
                      ],
                    ),
                    alignment: Alignment.center,
                    child: Icon(
                      isPlaying ? SonaIcons.pause : SonaIcons.play,
                      size: 20,
                      color: AppColors.textPrimary,
                    ),
                  ),
                )
              else
                // Track style: large centered crisp off-white play/pause triangle
                Center(
                  child: Icon(
                    isPlaying ? SonaIcons.pause : SonaIcons.play,
                    size: 38,
                    color: AppColors.textPrimary,
                    shadows: [
                      Shadow(
                        color: Colors.black.withValues(alpha: 0.55),
                        blurRadius: 16,
                      ),
                    ],
                  ),
                ),

              // Top-right 3-dot overflow button (⋮)
              Positioned(
                top: 4,
                right: 4,
                child: Tooltip(
                  message: moreTooltip,
                  child: GestureDetector(
                    behavior: HitTestBehavior.opaque,
                    onTapDown: (details) => onMoreTap(details.globalPosition),
                    child: Container(
                      width: 32,
                      height: 32,
                      alignment: Alignment.center,
                      child: const Icon(
                        SonaIcons.more,
                        size: 19,
                        color: AppColors.textPrimary,
                      ),
                    ),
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

/// YouTube Music-style horizontal row trailing actions on hover (Screenshot #1):
/// Thumbs Up, Thumbs Down, and 3-dot menu (`⋮`).
final class TrackRowHoverActions extends StatelessWidget {
  const TrackRowHoverActions({
    super.key,
    required this.rating,
    required this.strings,
    required this.onLike,
    required this.onDislike,
    required this.onMoreTap,
    this.compact = false,
  });

  final TrackRating rating;
  final AppStrings strings;
  final VoidCallback onLike;
  final VoidCallback onDislike;
  final void Function(Offset globalPos) onMoreTap;
  final bool compact;

  @override
  Widget build(BuildContext context) {
    final isLiked = rating == TrackRating.liked;
    final isDisliked = rating == TrackRating.disliked;
    final iconSize = compact ? 17.0 : 19.0;
    final boxSize = compact ? 30.0 : 34.0;

    return Row(
      mainAxisSize: MainAxisSize.min,
      children: [
        Tooltip(
          message: isLiked ? strings.actionUnlike : strings.actionLike,
          child: InkWell(
            onTap: onLike,
            borderRadius: BorderRadius.circular(999),
            child: SizedBox(
              width: boxSize,
              height: boxSize,
              child: Icon(
                isLiked ? SonaIcons.likeActive : SonaIcons.like,
                size: iconSize,
                color: AppColors.textPrimary,
              ),
            ),
          ),
        ),
        Tooltip(
          message: isDisliked ? strings.actionUndislike : strings.actionDislike,
          child: InkWell(
            onTap: onDislike,
            borderRadius: BorderRadius.circular(999),
            child: SizedBox(
              width: boxSize,
              height: boxSize,
              child: Icon(
                isDisliked ? SonaIcons.dislikeActive : SonaIcons.dislike,
                size: iconSize,
                color: AppColors.textPrimary,
              ),
            ),
          ),
        ),
        Tooltip(
          message: strings.actionMore,
          child: GestureDetector(
            behavior: HitTestBehavior.opaque,
            onTapDown: (details) => onMoreTap(details.globalPosition),
            child: SizedBox(
              width: boxSize,
              height: boxSize,
              child: Icon(
                SonaIcons.more,
                size: iconSize,
                color: AppColors.textPrimary,
              ),
            ),
          ),
        ),
      ],
    );
  }
}
