/// Home & Discovery screen matching `docsui_reference.html` (Screenshot #1).
///
/// Features:
/// - Localized time-aware greeting (`30px w700`).
/// - Quick Access Grid (3x3 on desktop, 2-col on mobile; `60px` translucent white-tint cards, no border)
///   populated from real recent analytics sessions + HomeFeed playable tracks.
/// - Horizontal shelves with `<` and `>` circular `32px` scroll arrow buttons + smooth mouse-drag.
/// - Borderless `184px` cards (`#1C1C22` on hover/active), circular covers for artists, and
///   hover-only / active-only `44px` circular accent Play button.
///
/// Ownership: `lib/ui/screens/`. Uses `package:material_ui/material_ui.dart` and `lib/state/` only.
/// NEVER imports `lib/core/`.
library;

import 'dart:async';

import 'package:material_ui/material_ui.dart';
import 'package:ytmusic_client/ui/widgets/motion/feed_entrance.dart';
import 'package:ytmusic_client/state/app_state.dart';
import 'package:ytmusic_client/state/settings_state.dart';
import 'package:ytmusic_client/state/models/models.dart';
import 'package:ytmusic_client/ui/i18n/app_strings.dart';
import 'package:ytmusic_client/ui/theme/app_theme.dart';
import 'package:ytmusic_client/ui/theme/sona_icons.dart';
import 'package:ytmusic_client/ui/theme/formatters.dart';
import 'package:ytmusic_client/ui/widgets/shore_backdrop.dart';
import 'package:ytmusic_client/ui/widgets/beat_indicator.dart';
import 'package:ytmusic_client/ui/widgets/performance_backdrop.dart';
import 'package:ytmusic_client/ui/widgets/playing_bars_indicator.dart';
import 'package:ytmusic_client/ui/widgets/track_actions.dart';
import 'package:ytmusic_client/ui/widgets/track_artwork.dart';

final class HomeScreen extends StatefulWidget {
  const HomeScreen({
    super.key,
    required this.appState,
    required this.strings,
    required this.filterQuery,
    required this.onOpenSettings,
    required this.onOpenNowPlaying,
  });

  final AppState appState;
  final AppStrings strings;
  final String filterQuery;
  final VoidCallback onOpenSettings;
  final VoidCallback onOpenNowPlaying;

  @override
  State<HomeScreen> createState() => _HomeScreenState();
}

final class _QuickAccessEntry {
  const _QuickAccessEntry({
    required this.id,
    required this.title,
    required this.subtitle,
    required this.thumbnailUrl,
    required this.item,
    this.videoId,
    this.isPinned = false,
  });

  final String id;
  final String title;
  final String subtitle;
  final String? thumbnailUrl;
  final FeedItem item;
  final String? videoId;
  final bool isPinned;
}

final class _HomeScreenState extends State<HomeScreen> {
  static const int _quickAccessMaxPages = 3;
  static const int _quickAccessMaxItems =
      SettingsState.quickAccessLimit * _quickAccessMaxPages;

  HomeFeed? _lastObservedFeed;
  int _refreshEpoch = 0;

  @override
  void initState() {
    super.initState();
    _lastObservedFeed = widget.appState.home.snapshot.feed;
    widget.appState.home.addListener(_onHomeStateChanged);
    final snap = widget.appState.home.snapshot;
    if (snap.feed == null && !snap.loading && snap.error == null) {
      WidgetsBinding.instance.addPostFrameCallback((_) {
        if (mounted) {
          widget.appState.home.refresh();
        }
      });
    }
  }

  @override
  void dispose() {
    widget.appState.home.removeListener(_onHomeStateChanged);
    super.dispose();
  }

  void _onHomeStateChanged() {
    final nextFeed = widget.appState.home.snapshot.feed;
    if (nextFeed != null && !identical(nextFeed, _lastObservedFeed)) {
      final hadPrevious = _lastObservedFeed != null;
      _lastObservedFeed = nextFeed;
      if (hadPrevious) {
        _refreshEpoch++;
      }
    }
  }

  List<_QuickAccessEntry> _collectQuickAccessEntries(
    HomeFeed? feed,
    AppStrings strings,
  ) {
    final query = widget.filterQuery.trim().toLowerCase();
    bool matches(String title, String artist) {
      if (query.isEmpty) return true;
      return title.toLowerCase().contains(query) ||
          artist.toLowerCase().contains(query);
    }

    // 0. Always keep tracks pinned via 'Pin to Listen again' at the very front.
    final result = <_QuickAccessEntry>[];
    final seen = <String>{};

    for (final pinned in widget.appState.settings.pinnedTracks) {
      if (result.length >= SettingsState.quickAccessLimit) break;
      if (seen.contains(pinned.videoId)) continue;
      final title = strings.localizeItemTitle(pinned.title);
      if (!matches(title, pinned.artistLabel)) continue;
      seen.add(pinned.videoId);
      result.add(
        _QuickAccessEntry(
          id: pinned.videoId,
          title: title,
          subtitle: strings.localizeArtist(
            pinned.artistLabel,
            fallback: strings.itemTrack,
          ),
          thumbnailUrl: pickBestThumbnailUrl(
            pinned.thumbnails,
            videoId: pinned.videoId,
          ),
          item: FeedTrack(track: pinned),
          videoId: pinned.videoId,
          isPinned: true,
        ),
      );
    }

    // 1. Pull fresh candidates from the live HomeFeed (tracks, mixes/playlists, albums)
    //    so Refresh visibly rotates/updates unpinned cards and every card has real artwork.
    final candidates = <_QuickAccessEntry>[];

    if (feed != null) {
      for (final row in feed.rows) {
        for (final item in row.items) {
          switch (item) {
            case FeedTrack(:final track):
              if (seen.contains(track.videoId)) continue;
              final title = strings.localizeItemTitle(track.title);
              if (!matches(title, track.artistLabel)) continue;
              seen.add(track.videoId);
              candidates.add(
                _QuickAccessEntry(
                  id: track.videoId,
                  title: title,
                  subtitle: [
                    strings.localizeArtist(
                      track.artistLabel,
                      fallback: strings.itemTrack,
                    ),
                    if (track.album != null && track.album!.name.isNotEmpty)
                      track.album!.name,
                  ].join(' · '),
                  thumbnailUrl: pickBestThumbnailUrl(
                    track.thumbnails,
                    videoId: track.videoId,
                  ),
                  item: item,
                  videoId: track.videoId,
                ),
              );
            case FeedPlaylist(
              :final browseId,
              :final title,
              :final thumbnails,
              :final seedVideoId,
            ):
              final thumb =
                  widget.appState.settings.playlistCover(
                    browseId.replaceFirst(RegExp('^VL'), ''),
                  ) ??
                  pickBestThumbnailUrl(thumbnails, videoId: seedVideoId);
              if (thumb == null || seen.contains(browseId)) continue;
              final localizedTitle = strings.localizeItemTitle(title);
              if (!matches(localizedTitle, '')) continue;
              seen.add(browseId);
              candidates.add(
                _QuickAccessEntry(
                  id: browseId,
                  title: localizedTitle,
                  subtitle: strings.itemPlaylist,
                  thumbnailUrl: thumb,
                  item: item,
                  videoId: seedVideoId,
                ),
              );
            case FeedAlbum(:final browseId, :final album, :final thumbnails):
              final thumb = pickBestThumbnailUrl(thumbnails);
              if (thumb == null || seen.contains(browseId)) continue;
              final localizedTitle = strings.localizeItemTitle(album.name);
              if (!matches(localizedTitle, '')) continue;
              seen.add(browseId);
              candidates.add(
                _QuickAccessEntry(
                  id: browseId,
                  title: localizedTitle,
                  subtitle: strings.itemAlbum,
                  thumbnailUrl: thumb,
                  item: item,
                ),
              );
            case FeedArtist():
              break;
          }
        }
      }
    }

    final remainingSlots = _quickAccessMaxItems - result.length;
    if (candidates.isNotEmpty && remainingSlots > 0) {
      final stride = SettingsState.quickAccessLimit;
      final start = candidates.length > remainingSlots
          ? (_refreshEpoch * stride) % candidates.length
          : 0;
      for (
        var k = 0;
        k < candidates.length && result.length < _quickAccessMaxItems;
        k++
      ) {
        result.add(candidates[(start + k) % candidates.length]);
      }
    }

    // 2. Fallback to recent SQLite sessions (with real YouTube hqdefault cover art)
    //    when HomeFeed does not fill all 3 Quick Access pages (e.g., offline mode).
    // Luna: con Apple puesta no se rellena con lo de YouTube.
    final deYouTube = !widget.appState.apple.activa;
    if (deYouTube && result.length < _quickAccessMaxItems) {
      for (final session in widget.appState.analytics.homeSessions) {
        if (result.length >= _quickAccessMaxItems) break;
        if (seen.contains(session.videoId)) {
          continue;
        }
        final artist = session.artistLabel ?? '';
        final title = session.title.isNotEmpty
            ? session.title
            : session.videoId;
        if (!matches(title, artist)) continue;
        seen.add(session.videoId);
        final track = Track(
          videoId: session.videoId,
          title: title,
          artists: artist.isNotEmpty ? [ArtistRef(name: artist)] : const [],
          duration: Duration(milliseconds: session.trackDurationMs),
        );
        result.add(
          _QuickAccessEntry(
            id: session.videoId,
            title: title,
            subtitle: strings.localizeArtist(
              artist,
              fallback: strings.itemTrack,
            ),
            thumbnailUrl: pickBestThumbnailUrl(
              const [],
              videoId: session.videoId,
            ),
            item: FeedTrack(track: track),
            videoId: session.videoId,
          ),
        );
      }
    }

    // 3. Fallback to remote YouTube Music listening history so signed-in users
    //    consistently have up to 3 rich 3x3 pages.
    if (deYouTube && result.length < _quickAccessMaxItems) {
      final historyRows =
          widget.appState.library.listeningHistory?.rows ?? const <FeedRow>[];
      for (final row in historyRows) {
        if (result.length >= _quickAccessMaxItems) break;
        for (final item in row.items) {
          if (result.length >= _quickAccessMaxItems) break;
          if (item is! FeedTrack) continue;
          final track = item.track;
          if (seen.contains(track.videoId)) continue;
          final title = strings.localizeItemTitle(track.title);
          if (!matches(title, track.artistLabel)) continue;
          seen.add(track.videoId);
          result.add(
            _QuickAccessEntry(
              id: track.videoId,
              title: title,
              subtitle: strings.localizeArtist(
                track.artistLabel,
                fallback: strings.itemTrack,
              ),
              thumbnailUrl: pickBestThumbnailUrl(
                track.thumbnails,
                videoId: track.videoId,
              ),
              item: item,
              videoId: track.videoId,
            ),
          );
        }
      }
    }

    return result;
  }

  List<FeedRow> _filterRows(List<FeedRow> rows) {
    final query = widget.filterQuery.trim().toLowerCase();
    if (query.isEmpty) return rows;
    final filtered = <FeedRow>[];
    for (final row in rows) {
      final matching = row.items.where((item) {
        final haystack = switch (item) {
          FeedTrack(:final track) => '${track.title} ${track.artistLabel}',
          FeedAlbum(:final album) => album.name,
          FeedArtist(:final name) => name,
          FeedPlaylist(:final title) => title,
        }.toLowerCase();
        return haystack.contains(query);
      }).toList();
      if (matching.isNotEmpty) {
        filtered.add(FeedRow(title: row.title, items: matching));
      }
    }
    return filtered;
  }

  Future<void> _playItem(FeedItem item) async {
    switch (item) {
      case FeedTrack(:final track):
        await widget.appState.queue.startRadio(track, autoPlay: true);
      case FeedPlaylist(:final browseId, :final seedVideoId, :final title):
        if (seedVideoId != null && seedVideoId.isNotEmpty) {
          await widget.appState.queue.startRadio(
            Track(videoId: seedVideoId, title: title),
            autoPlay: true,
          );
        } else {
          final cleanList = browseId.startsWith('VL')
              ? browseId.substring(2)
              : browseId;
          await widget.appState.links.resolveAndPlay(
            'https://music.youtube.com/playlist?list=$cleanList',
          );
        }
      case FeedAlbum(:final browseId):
        await widget.appState.links.resolveAndPlay(
          'https://music.youtube.com/browse/$browseId',
        );
      case FeedArtist(:final browseId, :final name):
        await widget.appState.library.openArtist(
          browseId: browseId.isNotEmpty ? browseId : null,
          artistName: name,
        );
    }
  }

  @override
  Widget build(BuildContext context) {
    final app = widget.appState;
    final strings = widget.strings;

    return AnimatedBuilder(
      animation: Listenable.merge([
        app.home,
        app.library,
        app.playback.transport,
        app.downloads,
        app.analytics,
        app.palette,
        app.settings,
      ]),
      builder: (context, _) {
        final homeSnap = app.home.snapshot;
        final pbSnap = app.playback.snapshot;
        final palette = AppPaletteColors.of(context, app.palette.palette);
        final feed = homeSnap.feed;
        final width = MediaQuery.sizeOf(context).width;
        final isCompact = width < 720;
        final reducedMotion =
            app.settings.reducedMotion ||
            MediaQuery.disableAnimationsOf(context);
        final isPlayingNow = pbSnap.phase == PlaybackPhase.playing;

        Widget wrapWithBackdrop(Widget child) {
          if (SharedShoreScope.isOuterShoreActive(context)) {
            return child;
          }
          if (app.settings.performanceMode) {
            return PerformanceBackdrop(palette: palette, child: child);
          }
          if (reducedMotion) return child;
          return ValueListenableBuilder<bool>(
            valueListenable: app.settings.liveBackdrop,
            child: child,
            builder: (_, enabled, content) => ShoreBackdrop(
              enabled: enabled,
              palette: app.palette.palette,
              isPlaying: isPlayingNow,
              hasTrack: pbSnap.track != null,
              reducedMotion: reducedMotion,
              child: content!,
            ),
          );
        }

        if (homeSnap.loading && feed == null) {
          return wrapWithBackdrop(
            Center(
              child: BeatIndicator(
                color: palette.accent,
                label: strings.loading,
                showTimer: true,
              ),
            ),
          );
        }

        if (homeSnap.error != null && feed == null) {
          return wrapWithBackdrop(
            _HomeMessagePanel(
              icon: SonaIcons.cloudOff,
              title: strings.homeLoadErrorTitle,
              message: homeSnap.error!.userMessage,
              primaryLabel: strings.retry,
              onPrimary: app.home.refresh,
              secondaryLabel: app.settings.authStatus.isAuthenticated
                  ? null
                  : (app.settings.isSigningInWithGoogle
                        ? strings.waitingForGoogleSignIn
                        : strings.signInWithGoogle),
              onSecondary: app.settings.isSigningInWithGoogle
                  ? null
                  : () {
                      if (app.settings.supportsGoogleSignIn) {
                        unawaited(
                          app.settings.signInWithGoogle(
                            windowTitle: strings.googleSignInWindowTitle,
                          ),
                        );
                      } else {
                        widget.onOpenSettings();
                      }
                    },
            ),
          );
        }

        final quickAccess = _collectQuickAccessEntries(feed, strings);
        final visibleRows = feed != null ? _filterRows(feed.rows) : <FeedRow>[];

        if (quickAccess.isEmpty && visibleRows.isEmpty) {
          if (widget.filterQuery.trim().isNotEmpty) {
            return wrapWithBackdrop(
              Center(
                child: Padding(
                  padding: const EdgeInsets.all(24),
                  child: Text(
                    strings.filterNoMatches(widget.filterQuery.trim()),
                    style: const TextStyle(
                      fontSize: 14,
                      color: AppColors.textMuted,
                    ),
                  ),
                ),
              ),
            );
          }
          return wrapWithBackdrop(
            _HomeMessagePanel(
              icon: SonaIcons.explore,
              title: strings.homeEmptyTitle,
              message: strings.homeEmptyMessage(
                app.settings.authStatus.isAuthenticated,
              ),
              primaryLabel: strings.refresh,
              onPrimary: app.home.refresh,
              secondaryLabel: app.settings.authStatus.isAuthenticated
                  ? null
                  : (app.settings.isSigningInWithGoogle
                        ? strings.waitingForGoogleSignIn
                        : strings.signInWithGoogle),
              onSecondary: app.settings.isSigningInWithGoogle
                  ? null
                  : () {
                      if (app.settings.supportsGoogleSignIn) {
                        unawaited(
                          app.settings.signInWithGoogle(
                            windowTitle: strings.googleSignInWindowTitle,
                          ),
                        );
                      } else {
                        widget.onOpenSettings();
                      }
                    },
            ),
          );
        }

        final horizontalPad = isCompact ? 14.0 : 28.0;
        final activeVideoId = pbSnap.track?.videoId;
        final isPlaying = pbSnap.phase == PlaybackPhase.playing;

        return wrapWithBackdrop(
          FeedEntrance(
            padding: EdgeInsets.fromLTRB(horizontalPad, 4, horizontalPad, 40),
            children: [
              _QuickAccessSection(
                greeting: strings.greetingForHour(
                  DateTime.now().hour,
                  displayName: app.settings.effectiveDisplayName,
                ),
                isCompact: isCompact,
                refreshEpoch: _refreshEpoch,
                maxPages: _quickAccessMaxPages,
                appState: app,
                strings: strings,
                entries: quickAccess,
                activeVideoId: activeVideoId,
                isPlaying: isPlaying,
                accentColor: palette.accent,
                onTapEntry: (entry) {
                  if (entry.videoId != null && activeVideoId == entry.videoId) {
                    app.playback.togglePlayPause();
                  } else {
                    _playItem(entry.item);
                  }
                },
              ),
              SizedBox(height: quickAccess.isNotEmpty ? 30 : 24),

              for (var i = 0; i < visibleRows.length; i++) ...[
                _HomeShelfSection(
                  key: ValueKey('shelf_${i}_${visibleRows[i].title}'),
                  appState: app,
                  row: visibleRows[i],
                  strings: strings,
                  accentColor: palette.accent,
                  activeVideoId: activeVideoId,
                  isPlaying: isPlaying,
                  onPlayItem: _playItem,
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
                    onPressed: homeSnap.loadingMore ? null : app.home.loadMore,
                    icon: homeSnap.loadingMore
                        ? const BeatIndicator.compact(size: 14)
                        : const Icon(SonaIcons.collapseDown, size: 18),
                    label: Text(
                      homeSnap.loadingMore
                          ? strings.loadingMore
                          : strings.loadMore,
                    ),
                  ),
                ),
            ],
          ),
        );
      },
    );
  }
}

final class _QuickAccessSection extends StatefulWidget {
  const _QuickAccessSection({
    required this.greeting,
    required this.isCompact,
    required this.refreshEpoch,
    required this.maxPages,
    required this.appState,
    required this.strings,
    required this.entries,
    required this.activeVideoId,
    required this.isPlaying,
    required this.accentColor,
    required this.onTapEntry,
  });

  final String greeting;
  final bool isCompact;
  final int refreshEpoch;
  final int maxPages;
  final AppState appState;
  final AppStrings strings;
  final List<_QuickAccessEntry> entries;
  final String? activeVideoId;
  final bool isPlaying;
  final Color accentColor;
  final ValueChanged<_QuickAccessEntry> onTapEntry;

  @override
  State<_QuickAccessSection> createState() => _QuickAccessSectionState();
}

final class _QuickAccessSectionState extends State<_QuickAccessSection> {
  final PageController _pageController = PageController();
  int _currentPage = 0;
  int? _animatingTargetPage;

  @override
  void didUpdateWidget(covariant _QuickAccessSection oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (oldWidget.refreshEpoch != widget.refreshEpoch && _currentPage != 0) {
      _currentPage = 0;
      _animatingTargetPage = null;
      if (_pageController.hasClients) {
        _pageController.jumpToPage(0);
      }
    }
  }

  @override
  void dispose() {
    _pageController.dispose();
    super.dispose();
  }

  void _goToPage(int target, int pageCount) {
    final clamped = target.clamp(0, pageCount - 1);
    if (clamped == _currentPage) return;
    setState(() {
      _currentPage = clamped;
      _animatingTargetPage = clamped;
    });
    if (_pageController.hasClients) {
      unawaited(
        _pageController
            .animateToPage(
              clamped,
              duration: const Duration(milliseconds: 300),
              curve: Curves.easeOutCubic,
            )
            .whenComplete(() {
              if (mounted && _animatingTargetPage == clamped) {
                _animatingTargetPage = null;
              }
            }),
      );
    }
  }

  @override
  Widget build(BuildContext context) {
    return LayoutBuilder(
      builder: (context, constraints) {
        final cols = constraints.maxWidth >= 450
            ? 3
            : constraints.maxWidth >= 300
            ? 2
            : 1;
        const rowsPerPage = 3;
        const cardHeight = 60.0;
        const gap = 10.0;
        final perPage = cols * rowsPerPage;
        final pageCount = widget.entries.isEmpty
            ? 1
            : ((widget.entries.length - 1) ~/ perPage + 1).clamp(
                1,
                widget.maxPages,
              );
        final activePage = _currentPage.clamp(0, pageCount - 1);
        final itemWidth = (constraints.maxWidth - (cols - 1) * gap) / cols;

        final firstPageItemCount = widget.entries.length.clamp(0, perPage);
        final visibleRowCount = firstPageItemCount == 0
            ? 0
            : ((firstPageItemCount - 1) ~/ cols) + 1;
        final gridHeight = visibleRowCount == 0
            ? 0.0
            : (visibleRowCount * cardHeight) + ((visibleRowCount - 1) * gap);

        return Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              crossAxisAlignment: CrossAxisAlignment.center,
              children: [
                Expanded(
                  child: Text(
                    widget.greeting,
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                    style: TextStyle(
                      fontSize: widget.isCompact ? 24 : 30,
                      fontWeight: FontWeight.w700,
                      letterSpacing: -0.6,
                      color: AppColors.textPrimary,
                    ),
                  ),
                ),
                if (widget.entries.isNotEmpty) ...[
                  const SizedBox(width: 12),
                  _ShelfArrowButton(
                    key: const ValueKey('quick-access-prev-btn'),
                    icon: SonaIcons.back,
                    tooltip: widget.strings.scrollLeftTooltip,
                    enabled: activePage > 0,
                    onPressed: () => _goToPage(activePage - 1, pageCount),
                  ),
                  const SizedBox(width: 6),
                  _ShelfArrowButton(
                    key: const ValueKey('quick-access-next-btn'),
                    icon: SonaIcons.forward,
                    tooltip: widget.strings.scrollRightTooltip,
                    enabled: activePage + 1 < pageCount,
                    onPressed: () => _goToPage(activePage + 1, pageCount),
                  ),
                ],
              ],
            ),
            if (widget.entries.isNotEmpty) ...[
              const SizedBox(height: 24),
              SizedBox(
                height: gridHeight,
                child: PageView.builder(
                  key: const ValueKey('quick-access-page-view'),
                  controller: _pageController,
                  itemCount: pageCount,
                  onPageChanged: (index) {
                    if (_animatingTargetPage != null &&
                        index != _animatingTargetPage) {
                      return;
                    }
                    if (index != _currentPage) {
                      setState(() => _currentPage = index);
                    }
                  },
                  itemBuilder: (context, pageIndex) {
                    final start = pageIndex * perPage;
                    final pageEntries = widget.entries
                        .skip(start)
                        .take(perPage)
                        .toList(growable: false);
                    return Align(
                      alignment: Alignment.topLeft,
                      child: Wrap(
                        spacing: gap,
                        runSpacing: gap,
                        children: [
                          for (final entry in pageEntries)
                            SizedBox(
                              width: itemWidth.floorToDouble(),
                              height: cardHeight,
                              child: _QuickAccessCard(
                                cardWidth: itemWidth,
                                appState: widget.appState,
                                strings: widget.strings,
                                entry: entry,
                                isActive:
                                    entry.videoId != null &&
                                    widget.activeVideoId == entry.videoId,
                                isPlaying:
                                    entry.videoId != null &&
                                    widget.activeVideoId == entry.videoId &&
                                    widget.isPlaying,
                                accentColor: widget.accentColor,
                                onTap: () => widget.onTapEntry(entry),
                              ),
                            ),
                        ],
                      ),
                    );
                  },
                ),
              ),
            ],
          ],
        );
      },
    );
  }
}

final class _QuickAccessCard extends StatefulWidget {
  final double cardWidth;
  const _QuickAccessCard({
    required this.cardWidth,
    required this.appState,
    required this.strings,
    required this.entry,
    required this.isActive,
    required this.isPlaying,
    required this.accentColor,
    required this.onTap,
  });

  final AppState appState;
  final AppStrings strings;
  final _QuickAccessEntry entry;
  final bool isActive;
  final bool isPlaying;
  final Color accentColor;
  final VoidCallback onTap;

  @override
  State<_QuickAccessCard> createState() => _QuickAccessCardState();
}

final class _QuickAccessCardState extends State<_QuickAccessCard> {
  bool _hovered = false;

  @override
  Widget build(BuildContext context) {
    final item = widget.entry.item;
    final track = item is FeedTrack ? item.track : null;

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
          duration: const Duration(milliseconds: 140),
          decoration: BoxDecoration(
            color: Colors.white.withValues(alpha: _hovered ? 0.11 : 0.06),
            borderRadius: BorderRadius.circular(8),
          ),
          clipBehavior: Clip.antiAlias,
          child: Row(
            children: [
              // Thumbnail with YouTube Music play-triangle hover scrim (Screenshot #1)
              SizedBox(
                width: 60,
                height: 60,
                child: Stack(
                  fit: StackFit.expand,
                  children: [
                    TrackArtwork(
                      url: widget.entry.thumbnailUrl,
                      size: 60,
                      borderRadius: 0,
                    ),
                    if (_hovered || widget.isActive)
                      Container(
                        color: Colors.black.withValues(alpha: 0.54),
                        alignment: Alignment.center,
                        child: Icon(
                          widget.isActive && widget.isPlaying
                              ? SonaIcons.pause
                              : SonaIcons.play,
                          size: 28,
                          color: Colors.white,
                        ),
                      ),
                  ],
                ),
              ),
              const SizedBox(width: 12),
              Expanded(
                child: Column(
                  mainAxisAlignment: MainAxisAlignment.center,
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Row(
                      children: [
                        if (widget.entry.isPinned) ...[
                          Icon(
                            SonaIcons.pinActive,
                            size: 12,
                            color: widget.accentColor,
                          ),
                          const SizedBox(width: 4),
                        ],
                        Expanded(
                          child: Text(
                            widget.entry.title,
                            maxLines: 1,
                            overflow: TextOverflow.ellipsis,
                            style: const TextStyle(
                              fontSize: 13.5,
                              fontWeight: FontWeight.w600,
                              color: AppColors.textPrimary,
                            ),
                          ),
                        ),
                      ],
                    ),
                    if (widget.entry.subtitle.isNotEmpty) ...[
                      const SizedBox(height: 2),
                      Text(
                        widget.entry.subtitle,
                        maxLines: 1,
                        overflow: TextOverflow.ellipsis,
                        style: const TextStyle(
                          fontSize: 11.5,
                          color: AppColors.textMuted,
                        ),
                      ),
                    ],
                  ],
                ),
              ),
              if (_hovered && track != null && widget.cardWidth >= 240)
                Padding(
                  padding: const EdgeInsets.only(right: 4),
                  child: TrackRowHoverActions(
                    compact: true,
                    rating: widget.appState.library.ratingOf(track),
                    strings: widget.strings,
                    onLike: () => widget.appState.library.toggleLike(track),
                    onDislike: () =>
                        widget.appState.library.toggleDislike(track),
                    onMoreTap: (pos) => showTrackContextMenu(
                      context: context,
                      globalPosition: pos,
                      appState: widget.appState,
                      strings: widget.strings,
                      track: track,
                    ),
                  ),
                )
              else if (_hovered)
                Padding(
                  padding: const EdgeInsets.only(right: 4),
                  child: Tooltip(
                    message: widget.strings.actionMore,
                    child: GestureDetector(
                      behavior: HitTestBehavior.opaque,
                      onTapDown: (details) => showFeedItemContextMenu(
                        context: context,
                        globalPosition: details.globalPosition,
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
                          color: Colors.white,
                        ),
                      ),
                    ),
                  ),
                )
              else if (widget.isActive)
                Padding(
                  padding: const EdgeInsets.only(left: 8, right: 14),
                  child: PlayingBarsIndicator(
                    color: widget.accentColor,
                    playing: widget.isPlaying,
                    size: 14,
                  ),
                )
              else
                const SizedBox(width: 10),
            ],
          ),
        ),
      ),
    );
  }
}

final class _HomeShelfSection extends StatefulWidget {
  const _HomeShelfSection({
    super.key,
    required this.appState,
    required this.row,
    required this.strings,
    required this.accentColor,
    required this.activeVideoId,
    required this.isPlaying,
    required this.onPlayItem,
    required this.onTogglePlayPause,
  });

  final AppState appState;
  final FeedRow row;
  final AppStrings strings;
  final Color accentColor;
  final String? activeVideoId;
  final bool isPlaying;
  final Future<void> Function(FeedItem item) onPlayItem;
  final VoidCallback onTogglePlayPause;

  @override
  State<_HomeShelfSection> createState() => _HomeShelfSectionState();
}

final class _HomeShelfSectionState extends State<_HomeShelfSection> {
  static const double _cardWidth = 196.0;
  static const double _cardGap = 8.0;
  static const double _scrollStep = (_cardWidth + _cardGap) * 3;

  final ScrollController _scrollController = ScrollController();
  bool _canScrollLeft = false;
  bool _canScrollRight = false;

  @override
  void initState() {
    super.initState();
    _scrollController.addListener(_syncScrollExtents);
    WidgetsBinding.instance.addPostFrameCallback((_) => _syncScrollExtents());
  }

  @override
  void dispose() {
    _scrollController.removeListener(_syncScrollExtents);
    _scrollController.dispose();
    super.dispose();
  }

  void _syncScrollExtents() {
    if (!mounted || !_scrollController.hasClients) return;
    final pos = _scrollController.position;
    final left = pos.pixels > 4.0;
    final right = pos.pixels < (pos.maxScrollExtent - 4.0);
    if (left != _canScrollLeft || right != _canScrollRight) {
      setState(() {
        _canScrollLeft = left;
        _canScrollRight = right;
      });
    }
  }

  void _scrollBy(double delta) {
    if (!_scrollController.hasClients) return;
    final pos = _scrollController.position;
    final target = (pos.pixels + delta).clamp(0.0, pos.maxScrollExtent);
    _scrollController.animateTo(
      target,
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
            _ShelfArrowButton(
              icon: SonaIcons.back,
              tooltip: widget.strings.scrollLeftTooltip,
              enabled: _canScrollLeft,
              onPressed: () => _scrollBy(-_scrollStep),
            ),
            const SizedBox(width: 6),
            _ShelfArrowButton(
              icon: SonaIcons.forward,
              tooltip: widget.strings.scrollRightTooltip,
              enabled: _canScrollRight,
              onPressed: () => _scrollBy(_scrollStep),
            ),
          ],
        ),
        const SizedBox(height: 14),
        SizedBox(
          height: 266,
          child: NotificationListener<ScrollMetricsNotification>(
            onNotification: (_) {
              _syncScrollExtents();
              return false;
            },
            child: ListView.separated(
              controller: _scrollController,
              scrollDirection: Axis.horizontal,
              itemCount: widget.row.items.length,
              separatorBuilder: (_, _) => const SizedBox(width: _cardGap),
              itemBuilder: (context, index) {
                final item = widget.row.items[index];
                final track = item is FeedTrack ? item.track : null;
                final isActive =
                    track != null && track.videoId == widget.activeVideoId;
                return _ShelfItemCard(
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
                      widget.onPlayItem(item);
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

final class _ShelfArrowButton extends StatelessWidget {
  const _ShelfArrowButton({
    super.key,
    required this.icon,
    required this.tooltip,
    required this.enabled,
    required this.onPressed,
  });

  final IconData icon;
  final String tooltip;
  final bool enabled;
  final VoidCallback onPressed;

  @override
  Widget build(BuildContext context) {
    return Tooltip(
      message: tooltip,
      child: Opacity(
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
      ),
    );
  }
}

final class _ShelfItemCard extends StatefulWidget {
  const _ShelfItemCard({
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
  State<_ShelfItemCard> createState() => _ShelfItemCardState();
}

final class _ShelfItemCardState extends State<_ShelfItemCard> {
  bool _hovered = false;

  @override
  Widget build(BuildContext context) {
    final isRound = widget.item is FeedArtist;
    final isVideo = widget.item.isVideo;
    const double artHeight = 176.0;
    final double artWidth = isVideo ? 312.0 : artHeight;
    final double cardWidth = artWidth + 20.0;
    final double artRadius = isRound ? 999.0 : 8.0;

    final (title, subtitle, thumbUrl) = switch (widget.item) {
      FeedTrack(:final track) => (
        widget.strings.localizeItemTitle(track.title),
        widget.strings.localizeArtist(
          track.artistLabel,
          fallback: widget.strings.itemTrack,
        ),
        pickBestThumbnailUrl(track.thumbnails, videoId: track.videoId),
      ),
      FeedAlbum(:final album, :final thumbnails) => (
        widget.strings.localizeItemTitle(album.name),
        widget.strings.itemAlbum,
        pickBestThumbnailUrl(thumbnails),
      ),
      FeedArtist(:final name, :final thumbnails) => (
        name,
        widget.strings.itemArtist,
        pickBestThumbnailUrl(thumbnails),
      ),
      FeedPlaylist(:final title, :final thumbnails, :final browseId) => (
        widget.strings.localizeItemTitle(title),
        widget.strings.itemPlaylist,
        widget.appState.settings.playlistCover(
              browseId.replaceFirst(RegExp('^VL'), ''),
            ) ??
            pickBestThumbnailUrl(thumbnails),
      ),
    };

    final showOverlay = _hovered || widget.isActive;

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
          key: isVideo ? const Key('widescreen_video_card') : null,
          duration: const Duration(milliseconds: 150),
          width: cardWidth,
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
                width: artWidth,
                height: artHeight,
                child: Stack(
                  fit: StackFit.expand,
                  children: [
                    Container(
                      decoration: BoxDecoration(
                        borderRadius: BorderRadius.circular(artRadius),
                        boxShadow: [
                          BoxShadow(
                            color: Colors.black.withValues(alpha: 0.45),
                            blurRadius: 24,
                            offset: const Offset(0, 8),
                          ),
                        ],
                      ),
                      child: TrackArtwork(
                        url: thumbUrl,
                        size: artHeight,
                        width: artWidth,
                        height: artHeight,
                        borderRadius: artRadius,
                        fallbackIcon: isVideo
                            ? SonaIcons.videoMode
                            : SonaIcons.musicNote,
                      ),
                    ),
                    SquareCoverHoverOverlay(
                      visible: showOverlay,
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

final class _HomeMessagePanel extends StatelessWidget {
  const _HomeMessagePanel({
    required this.icon,
    required this.title,
    required this.message,
    required this.primaryLabel,
    required this.onPrimary,
    this.secondaryLabel,
    this.onSecondary,
  });

  final IconData icon;
  final String title;
  final String message;
  final String primaryLabel;
  final VoidCallback onPrimary;
  final String? secondaryLabel;
  final VoidCallback? onSecondary;

  @override
  Widget build(BuildContext context) {
    return Center(
      child: ConstrainedBox(
        constraints: const BoxConstraints(maxWidth: 460),
        child: Container(
          margin: const EdgeInsets.all(24),
          padding: const EdgeInsets.all(28),
          decoration: BoxDecoration(
            color: AppColors.card,
            borderRadius: BorderRadius.circular(12),
            border: Border.all(color: AppColors.border),
          ),
          child: SingleChildScrollView(
            child: Column(
              mainAxisSize: MainAxisSize.min,
              children: [
                Icon(icon, size: 38, color: AppColors.textMuted),
                const SizedBox(height: 14),
                Text(
                  title,
                  textAlign: TextAlign.center,
                  style: Theme.of(context).textTheme.titleLarge,
                ),
                const SizedBox(height: 8),
                Text(
                  message,
                  textAlign: TextAlign.center,
                  style: const TextStyle(
                    fontSize: 13.5,
                    color: AppColors.textMuted,
                  ),
                ),
                const SizedBox(height: 20),
                Wrap(
                  spacing: 10,
                  runSpacing: 10,
                  alignment: WrapAlignment.center,
                  children: [
                    FilledButton(
                      onPressed: onPrimary,
                      child: Text(primaryLabel),
                    ),
                    if (secondaryLabel != null && onSecondary != null)
                      OutlinedButton(
                        onPressed: onSecondary,
                        child: Text(secondaryLabel!),
                      ),
                  ],
                ),
              ],
            ),
          ),
        ),
      ),
    );
  }
}
