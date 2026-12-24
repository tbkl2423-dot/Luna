import 'dart:async';
import 'dart:io';

import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';
import 'package:ytmusic_client/state/app_state.dart';
import 'package:ytmusic_client/state/commands.dart';
import 'package:ytmusic_client/state/models/models.dart';
import 'package:ytmusic_client/state/playlist_cover_store.dart';
import 'package:ytmusic_client/ui/i18n/app_strings.dart';
import 'package:ytmusic_client/ui/theme/app_theme.dart';
import 'package:ytmusic_client/ui/theme/sona_icons.dart';
import 'package:ytmusic_client/ui/widgets/app_controls.dart';
import 'package:ytmusic_client/ui/widgets/file_drop_zone.dart';
import 'package:ytmusic_client/ui/widgets/motion/notice_stack.dart';
import 'package:ytmusic_client/ui/widgets/track_artwork.dart';

typedef PlaylistEdit = ({
  String name,
  String? description,
  String privacy,
  bool privacyChanged,
  String? cover,
});

Future<PlaylistEdit?> showPlaylistEditor(
  BuildContext context,
  AppStrings strings, {
  bool youtubeCreate = false,
  bool showPrivacy = true,
  String? initialPrivacy,
  String? playlistUrl,
  String? initialCover,
  String? title,
  String? description,
}) {
  final effectiveShowPrivacy = showPrivacy || youtubeCreate;
  final normalizedInitialPrivacy = switch (initialPrivacy
      ?.trim()
      .toUpperCase()) {
    'PUBLIC' => 'PUBLIC',
    'UNLISTED' => 'UNLISTED',
    'PRIVATE' => 'PRIVATE',
    _ => null,
  };
  var cover = initialCover;
  var loadingDroppedCover = false;
  var privacy = normalizedInitialPrivacy ?? 'PRIVATE';
  var privacyChanged = false;
  var name = title ?? '';
  // A provider's list subtitle may contain its author or track count.
  // Omit an untouched, unknown description from the write.
  var details = description;
  var copiedLink = false;
  Timer? copyResetTimer;

  return showDialog<PlaylistEdit>(
    context: context,
    builder: (dialog) {
      void submit() {
        if (name.trim().isEmpty) return;
        Navigator.pop(dialog, (
          name: name.trim(),
          privacy: privacy,
          privacyChanged: privacyChanged,
          cover: cover,
          description: details?.trim(),
        ));
      }

      void showNotice(String message) {
        if (context.mounted) {
          AppToastHost.show(context, message: message);
        } else if (dialog.mounted) {
          AppToastHost.show(dialog, message: message);
        }
      }

      Future<void> applyCoverPath(
        String rawInput,
        void Function(VoidCallback fn) refresh,
      ) async {
        final trimmed = rawInput.trim();
        if (trimmed.isEmpty) return;
        final isDataImage =
            trimmed.startsWith('data:image/') && trimmed.contains(';base64,');
        final uri = isDataImage ? null : Uri.tryParse(trimmed);
        final isHttps =
            uri != null && uri.isScheme('https') && uri.host.isNotEmpty;
        if (isHttps && dialog.mounted) {
          refresh(() => loadingDroppedCover = true);
        }
        try {
          final String localPath;
          if (isDataImage) {
            localPath = await materializeDataImageUriToTemp(trimmed);
          } else if (isHttps) {
            localPath = await downloadDroppedCoverToTemp(trimmed);
          } else if (uri != null && uri.isScheme('file')) {
            localPath = File.fromUri(uri).path;
          } else {
            localPath = trimmed;
          }
          final file = File(localPath);
          if (!await file.exists()) {
            throw const FormatException();
          }
          if (dialog.mounted) {
            refresh(() {
              cover = file.uri.toString();
              loadingDroppedCover = false;
            });
          }
        } on FormatException {
          if (dialog.mounted) {
            refresh(() => loadingDroppedCover = false);
          }
          showNotice(strings.unsupportedCoverFormat);
        } catch (_) {
          if (dialog.mounted) {
            refresh(() => loadingDroppedCover = false);
          }
          showNotice(strings.writeFailure);
        }
      }

      Future<void> pickCoverFile(void Function(VoidCallback fn) refresh) async {
        try {
          final path = await const MethodChannel('ytmusic_client/window')
              .invokeMethod<String>('pickImageFile');
          if (path == null || path.isEmpty) return;
          await applyCoverPath(path, refresh);
        } catch (_) {
          showNotice(strings.writeFailure);
        }
      }

      return StatefulBuilder(
        builder: (innerCtx, refresh) {
          final accent = AppPaletteColors.of(innerCtx).accent;
          return FileDropZone(
            key: const Key('playlist-cover-drop-zone'),
            acceptWindowDrop: true,
            onFileDropped: (path) => unawaited(applyCoverPath(path, refresh)),
            onUnsupportedFile: () => showNotice(strings.unsupportedCoverFormat),
            builder: (_, isDragHovering) => AlertDialog(
              title: Text(
                title == null ? strings.newPlaylist : strings.editPlaylist,
              ),
              scrollable: true,
              content: SizedBox(
                width: 400,
                child: Column(
                  mainAxisSize: MainAxisSize.min,
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [
                    AnimatedContainer(
                      key: const Key('playlist-cover-drop-surface'),
                      duration: const Duration(milliseconds: 160),
                      curve: Curves.easeOutCubic,
                      padding: const EdgeInsets.all(10),
                      decoration: BoxDecoration(
                        color: isDragHovering
                            ? accent.withValues(alpha: 0.12)
                            : AppColors.card.withValues(alpha: 0.55),
                        borderRadius: BorderRadius.circular(12),
                        border: Border.all(
                          color: isDragHovering
                              ? accent.withValues(alpha: 0.85)
                              : AppColors.border,
                          width: isDragHovering ? 1.5 : 1,
                        ),
                      ),
                      child: Row(
                        children: [
                          MouseRegion(
                            cursor: SystemMouseCursors.click,
                            child: GestureDetector(
                              onTap: () => unawaited(pickCoverFile(refresh)),
                              child: TrackArtwork(
                                url: cover,
                                size: 64,
                                borderRadius: 8,
                                fallbackIcon: SonaIcons.playlist,
                              ),
                            ),
                          ),
                          const SizedBox(width: 12),
                          Expanded(
                            child: Column(
                              crossAxisAlignment: CrossAxisAlignment.start,
                              children: [
                                if (isDragHovering)
                                  Padding(
                                    padding: const EdgeInsets.only(bottom: 4),
                                    child: Row(
                                      children: [
                                        Icon(
                                          SonaIcons.image,
                                          size: 16,
                                          color: accent,
                                        ),
                                        const SizedBox(width: 6),
                                        Flexible(
                                          child: Text(
                                            strings.dropCoverHint,
                                            style: TextStyle(
                                              fontSize: 13,
                                              fontWeight: FontWeight.w600,
                                              color: accent,
                                            ),
                                          ),
                                        ),
                                      ],
                                    ),
                                  )
                                else
                                  TextButton.icon(
                                    key: const Key('playlist-cover-pick'),
                                    icon: const Icon(SonaIcons.image, size: 18),
                                    label: Text(strings.chooseCover),
                                    onPressed: loadingDroppedCover
                                        ? null
                                        : () =>
                                              unawaited(pickCoverFile(refresh)),
                                  ),
                                Text(
                                  loadingDroppedCover
                                      ? strings.loading
                                      : strings.playlistCoverLocalHint,
                                  style: const TextStyle(
                                    fontSize: 11,
                                    color: AppColors.textMuted,
                                  ),
                                ),
                              ],
                            ),
                          ),
                          if (cover != null)
                            IconButton(
                              tooltip: strings.delete,
                              onPressed: () => refresh(() => cover = null),
                              icon: const Icon(SonaIcons.close, size: 18),
                            ),
                        ],
                      ),
                    ),
                    const SizedBox(height: 14),
                    TextFormField(
                      key: const ValueKey('playlist-edit-title'),
                      initialValue: name,
                      autofocus: true,
                      maxLength: 100,
                      decoration: InputDecoration(
                        labelText: strings.playlistTitleHint,
                      ),
                      onChanged: (v) => refresh(() => name = v),
                      onFieldSubmitted: (_) => submit(),
                    ),
                    TextFormField(
                      key: const ValueKey('playlist-edit-description'),
                      initialValue: description,
                      minLines: 2,
                      maxLines: 4,
                      maxLength: 300,
                      decoration: InputDecoration(
                        labelText: strings.playlistDescHint,
                      ),
                      onChanged: (v) => details = v,
                    ),
                    if (effectiveShowPrivacy) ...[
                      const SizedBox(height: 12),
                      Center(
                        child: Column(
                          mainAxisSize: MainAxisSize.min,
                          children: [
                            Text(
                              strings.privacyLabel,
                              style: const TextStyle(
                                fontSize: 13,
                                fontWeight: FontWeight.w500,
                                color: AppColors.textPrimary,
                              ),
                            ),
                            const SizedBox(height: 8),
                            AppSegmentedControl<String>(
                              key: const Key('playlist-edit-privacy'),
                              selected: privacy,
                              onSelected: (v) => refresh(() {
                                privacy = v;
                                privacyChanged = true;
                              }),
                              options: [
                                AppSegmentOption(
                                  value: 'PRIVATE',
                                  label: strings.privacyPrivate,
                                ),
                                AppSegmentOption(
                                  value: 'UNLISTED',
                                  label: strings.privacyUnlisted,
                                ),
                                AppSegmentOption(
                                  value: 'PUBLIC',
                                  label: strings.privacyPublic,
                                ),
                              ],
                            ),
                          ],
                        ),
                      ),
                    ],
                    if (playlistUrl != null && playlistUrl.isNotEmpty) ...[
                      const SizedBox(height: 14),
                      Text(
                        strings.playlistLinkLabel,
                        style: const TextStyle(
                          fontSize: 12,
                          fontWeight: FontWeight.w500,
                          color: AppColors.textMuted,
                        ),
                      ),
                      const SizedBox(height: 6),
                      Container(
                        key: const Key('playlist-link-box'),
                        padding: const EdgeInsets.fromLTRB(12, 6, 6, 6),
                        decoration: BoxDecoration(
                          color: AppColors.card,
                          borderRadius: BorderRadius.circular(10),
                          border: Border.all(color: AppColors.border),
                        ),
                        child: Row(
                          children: [
                            const Icon(
                              SonaIcons.link,
                              size: 16,
                              color: AppColors.iconMuted,
                            ),
                            const SizedBox(width: 8),
                            Expanded(
                              child: Text(
                                playlistUrl,
                                maxLines: 1,
                                overflow: TextOverflow.ellipsis,
                                style: const TextStyle(
                                  fontFamily: 'monospace',
                                  fontSize: 12,
                                  color: AppColors.textMuted,
                                ),
                              ),
                            ),
                            const SizedBox(width: 8),
                            TextButton.icon(
                              key: const ValueKey('playlist-copy-link'),
                              style: TextButton.styleFrom(
                                padding: const EdgeInsets.symmetric(
                                  horizontal: 10,
                                  vertical: 6,
                                ),
                                minimumSize: Size.zero,
                                tapTargetSize: MaterialTapTargetSize.shrinkWrap,
                              ),
                              onPressed: () {
                                unawaited(
                                  Clipboard.setData(
                                    ClipboardData(text: playlistUrl),
                                  ),
                                );
                                copyResetTimer?.cancel();
                                refresh(() => copiedLink = true);
                                copyResetTimer = Timer(
                                  const Duration(milliseconds: 1600),
                                  () {
                                    if (dialog.mounted) {
                                      refresh(() => copiedLink = false);
                                    }
                                  },
                                );
                                showNotice(strings.playlistLinkCopied);
                              },
                              icon: Icon(
                                copiedLink ? SonaIcons.check : SonaIcons.link,
                                size: 15,
                                color: copiedLink ? accent : null,
                              ),
                              label: Text(
                                copiedLink
                                    ? strings.copiedAction
                                    : strings.copyLinkAction,
                                style: TextStyle(
                                  fontSize: 12.5,
                                  fontWeight: FontWeight.w600,
                                  color: copiedLink ? accent : null,
                                ),
                              ),
                            ),
                          ],
                        ),
                      ),
                    ],
                  ],
                ),
              ),
              actions: [
                TextButton(
                  onPressed: () => Navigator.pop(dialog),
                  child: Text(strings.cancel),
                ),
                FilledButton(
                  key: const ValueKey('playlist-edit-submit'),
                  onPressed: name.trim().isEmpty ? null : submit,
                  child: Text(
                    title == null ? strings.createAction : strings.saveUrl,
                  ),
                ),
              ],
            ),
          );
        },
      );
    },
  ).whenComplete(() => copyResetTimer?.cancel());
}

Future<LibraryPlaylist?> createYouTubePlaylist(
  BuildContext context,
  AppState app,
  AppStrings strings, {
  required VoidCallback onFailure,
}) async {
  final scope = app.settings.libraryScope;
  final lib = app.library;
  final generation = lib.accountGeneration;
  final edit = await showPlaylistEditor(context, strings, youtubeCreate: true);
  if (!context.mounted || edit == null || generation != lib.accountGeneration) {
    return null;
  }
  final result = await lib.createPlaylist(
    title: edit.name,
    description: edit.description ?? '',
    privacyStatus: edit.privacy,
  );
  if (result is CommandSuccess<String> &&
      result.value != null &&
      edit.cover != null &&
      scope == app.settings.libraryScope &&
      generation == lib.accountGeneration) {
    await saveLocalCover(
      context.mounted ? context : null,
      app,
      strings,
      result.value!,
      edit.cover,
    );
  }
  if (!context.mounted || generation != lib.accountGeneration) return null;
  if (result is CommandSuccess<String>) {
    return lib.playlists.where((p) => p.playlistId == result.value).firstOrNull;
  }
  onFailure();
  return null;
}

Future<void> managePlaylist(
  BuildContext context,
  AppState app,
  AppStrings strings, {
  required bool delete,
  required LibraryPlaylist yt,
}) async {
  final scope = app.settings.libraryScope;
  final title = yt.title;
  final generation = app.library.accountGeneration;
  bool current() =>
      context.mounted &&
      scope == app.settings.libraryScope &&
      generation == app.library.accountGeneration;
  final id = yt.playlistId;
  final previous = app.settings.playlistCover(id);
  final bool ok;
  if (delete) {
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (dialog) => AlertDialog(
        scrollable: true,
        title: Text(strings.deletePlaylist),
        content: Text(strings.confirmPlaylistDeletion(title, 'YouTube Music')),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(dialog, false),
            child: Text(strings.cancel),
          ),
          FilledButton(
            key: const ValueKey('playlist-confirm-delete'),
            style: FilledButton.styleFrom(backgroundColor: AppColors.danger),
            onPressed: () => Navigator.pop(dialog, true),
            child: Text(strings.delete),
          ),
        ],
      ),
    );
    if (confirmed != true || !current()) return;
    ok = await app.library.deletePlaylist(yt);

    if (ok && previous != null && scope == app.settings.libraryScope) {
      await saveLocalCover(
        context.mounted ? context : null,
        app,
        strings,
        id,
        null,
      );
    }
  } else {
    final initialPrivacy = app.library.playlistPrivacy(id);
    final edit = await showPlaylistEditor(
      context,
      strings,
      title: title,
      showPrivacy: true,
      initialPrivacy: initialPrivacy,
      playlistUrl: 'https://music.youtube.com/playlist?list=$id',
      initialCover: previous,
      description: app.library.playlistDescription(id),
    );
    if (edit == null || !current()) return;
    final oldDescription = app.library.playlistDescription(id);
    final privacyToSend = edit.privacyChanged ? edit.privacy : null;
    final onlyCover =
        previous != edit.cover &&
        edit.name == title &&
        (edit.description ?? '') == (oldDescription ?? '') &&
        privacyToSend == null;
    ok =
        onlyCover ||
        await app.library.updatePlaylist(
          yt,
          edit.name,
          edit.description,
          privacyStatus: privacyToSend,
        );
    if (ok && previous != edit.cover && scope == app.settings.libraryScope) {
      if (!await saveLocalCover(
        context.mounted ? context : null,
        app,
        strings,
        id,
        edit.cover,
      )) {
        return;
      }
    }
  }
  if (context.mounted && current()) {
    AppToastHost.show(
      context,
      message: !ok
          ? strings.writeFailure
          : delete
          ? strings.playlistDeleted
          : strings.writeSuccess,
    );
  }
}

Future<bool> saveLocalCover(
  BuildContext? context,
  AppState app,
  AppStrings strings,
  String id,
  String? cover,
) async {
  try {
    final settings = app.settings;
    final account = settings.libraryScope;
    final previous = settings.playlistCover(id);
    final store = PlaylistCoverStore(account, id);
    final saved = cover == null ? null : await store.importFile(cover);
    if (account != settings.libraryScope) return false;
    await settings.setPlaylistCover(id, saved);
    if (previous != null && previous != saved) await store.discard(previous);
    return true;
  } catch (_) {
    if (context != null && context.mounted) {
      AppToastHost.show(context, message: 'Could not save the cover.');
    }
    return false;
  }
}
