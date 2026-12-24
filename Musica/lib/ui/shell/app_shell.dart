/// 3-column floating-panel Desktop + Mobile Shell with collapsible YouTube Music-style sidebar.
///
/// Desktop (`>= 900px`):
///   - Left Sidebar: smoothly collapses/expands (`236px <-> 72px`) via top-left `☰` button.
///     Includes `Home`, `Explore`, `Library` (excluding `Upgrade`), `Downloads`,
///     `Statistics`, `Settings`, `+ New playlist` pill button, scrollable live
///     YouTube Music playlists (`Liked Music` pinned + user/saved playlists), and
///     compact offline + `language` footer.
///   - Center Main Panel: `300px` dynamic cover-art ambient gradient, `< >` nav history,
///     centered search/link pill (`Ctrl K`), refresh button, and avatar account pill.
///   - Collapsible Right Queue Drawer (`0 <-> 340px`, `300ms` easeOutCubic).
///   - Persistent `84px` Bottom Player Bar.
///
/// Ownership: `lib/ui/shell/`. Uses `package:material_ui/material_ui.dart` and `lib/state/` only.
/// NEVER imports `lib/core/`.
library;

import 'dart:async';

import 'package:ytmusic_client/ui/widgets/beat_indicator.dart';
import 'package:ytmusic_client/ui/widgets/analytics_account_filter.dart';
import 'package:ytmusic_client/ui/widgets/queue_motion.dart';
import 'package:ytmusic_client/ui/widgets/startup_gate.dart';
import 'package:ytmusic_client/ui/widgets/player_motion.dart';
import 'package:ytmusic_client/ui/widgets/library_motion.dart';
import 'package:ytmusic_client/ui/widgets/motion/tactile_reorder_list.dart';
import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';
import 'package:ytmusic_client/state/app_state.dart';
import 'package:ytmusic_client/state/commands.dart';
import 'package:ytmusic_client/state/models/models.dart';
import 'package:ytmusic_client/ui/escritorio.dart';
import 'package:ytmusic_client/ui/i18n/app_strings.dart';
import 'package:ytmusic_client/ui/screens/analytics_screen.dart';
import 'package:ytmusic_client/ui/screens/artist_detail_screen.dart';
import 'package:ytmusic_client/ui/screens/downloads_screen.dart';
import 'package:ytmusic_client/ui/screens/explore_screen.dart';
import 'package:ytmusic_client/ui/screens/home_screen.dart';
import 'package:ytmusic_client/ui/screens/library_screen.dart';
import 'package:ytmusic_client/ui/screens/now_playing_screen.dart';
import 'package:ytmusic_client/ui/screens/playlist_detail_screen.dart';
import 'package:ytmusic_client/ui/screens/search_screen.dart';
import 'package:ytmusic_client/ui/screens/settings_screen.dart';
import 'package:ytmusic_client/ui/shell/queue_drawer.dart';
import 'package:ytmusic_client/ui/theme/app_theme.dart';
import 'package:ytmusic_client/ui/theme/formatters.dart';
import 'package:ytmusic_client/ui/theme/sona_icons.dart';
import 'package:ytmusic_client/ui/widgets/playlist_editor.dart';
import 'package:ytmusic_client/ui/widgets/app_update_banner.dart';
import 'package:ytmusic_client/ui/widgets/interactive_seek_bar.dart';
import 'package:ytmusic_client/ui/widgets/motion/notice_stack.dart';
import 'package:ytmusic_client/ui/widgets/profile_avatar.dart';
import 'package:ytmusic_client/ui/widgets/account_switcher_dialog.dart';
import 'package:ytmusic_client/ui/widgets/performance_backdrop.dart';
import 'package:ytmusic_client/ui/widgets/shore_backdrop.dart';
import 'package:ytmusic_client/ui/widgets/sona_logo_mark.dart';
import 'package:ytmusic_client/ui/widgets/player_buttons.dart';
import 'package:ytmusic_client/ui/widgets/status_pill.dart';
import 'package:ytmusic_client/ui/widgets/track_actions.dart';
import 'package:ytmusic_client/ui/widgets/track_artwork.dart';

enum _NavTab {
  home,
  explore,
  library,
  playlist,
  artist,
  search,
  downloads,
  analytics,
  settings,
}

final class _NavHistoryEntry {
  const _NavHistoryEntry({
    required this.tab,
    this.ytPlaylist,
    this.ytArtistBrowseId,
    this.ytArtistName,
    this.searchQuery,
  });

  const _NavHistoryEntry.tab(this.tab)
    : ytPlaylist = null,
      ytArtistBrowseId = null,
      ytArtistName = null,
      searchQuery = null;

  final _NavTab tab;
  final LibraryPlaylist? ytPlaylist;
  final String? ytArtistBrowseId;
  final String? ytArtistName;
  final String? searchQuery;

  bool sameTarget(_NavHistoryEntry other) {
    if (tab != other.tab) return false;
    return switch (tab) {
      _NavTab.playlist =>
        (ytPlaylist?.playlistId ?? '') == (other.ytPlaylist?.playlistId ?? ''),
      _NavTab.artist =>
        (ytArtistBrowseId ?? ytArtistName ?? '') ==
            (other.ytArtistBrowseId ?? other.ytArtistName ?? ''),
      _NavTab.search =>
        (searchQuery?.trim().toLowerCase() ?? '') ==
            (other.searchQuery?.trim().toLowerCase() ?? ''),
      _ => true,
    };
  }
}

final class AppShell extends StatefulWidget {
  const AppShell({super.key, required this.appState});

  final AppState appState;

  @override
  State<AppShell> createState() => _AppShellState();
}

final class _AppShellState extends State<AppShell>
    with TickerProviderStateMixin {
  static const double _desktopBreakpoint = 900.0;
  static const MethodChannel _windowChannel = MethodChannel(
    'ytmusic_client/window',
  );
  static const Cubic _glideOpenCurve = Cubic(0.16, 1.0, 0.3, 1.0);
  static const Cubic _glideCloseCurve = Cubic(0.4, 0.0, 0.2, 1.0);

  final GlobalKey<ScaffoldState> _mobileScaffoldKey =
      GlobalKey<ScaffoldState>();
  final List<_NavHistoryEntry> _history = [
    const _NavHistoryEntry.tab(_NavTab.home),
  ];
  int _historyIndex = 0;
  bool _restoringHistory = false;

  final _accountLink = LayerLink(), _performanceLink = LayerLink();
  bool _sidebarExpanded = true;
  bool _queueDrawerOpen = !Escritorio.activo;

  /// Luna: la pantalla (inicio, busqueda, artista...) abierta en el escritorio.
  bool _pantalla = false;
  bool _nowPlayingOpen = false;
  bool _nowPlayingMounted = false;
  bool _nowPlayingTransitioning = false;
  bool _nowPlayingOpening = true;
  NowPlayingTab _nowPlayingInitialTab = NowPlayingTab.player;

  static const _barHeight = 92.0;
  late final AnimationController _barController;
  late final Animation<double> _barProgress;
  bool _barVisible = false;
  bool _hadQueue = false;
  bool _localWasPlaying = false;
  bool _disableMotion = false;

  void _syncPlayerBar() {
    final app = widget.appState;
    final local = app.playback.snapshot;
    final playing = local.track != null && local.phase == PlaybackPhase.playing;
    final queued = app.queue.snapshot.items.isNotEmpty;
    bool visible;
    if (app.settings.activeAccount == null) {
      visible = false;
    } else {
      // A single shared link can play without ever creating a queue.
      final cleared =
          !queued && (_hadQueue || local.phase == PlaybackPhase.stopped);
      visible =
          !cleared &&
          local.track != null &&
          (_barVisible || (playing && !_localWasPlaying));
    }
    _localWasPlaying = playing;
    _hadQueue = queued;
    if (_barVisible == visible && !_barController.isAnimating) return;
    final changed = visible != _barVisible;
    _barVisible = visible;
    if (_disableMotion || app.settings.reduceVisualMotion) {
      _barController.value = visible ? 1 : 0;
    } else if (changed) {
      if (visible) {
        _barController.forward();
      } else {
        _barController.reverse();
      }
    }
  }

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    _disableMotion = MediaQuery.disableAnimationsOf(context);
    _syncPlayerBar();
  }

  Widget _playerSlot(Widget child) => AnimatedBuilder(
    animation: _barProgress,
    child: child,
    builder: (context, bar) {
      final t = _barProgress.value;
      if (t == 0) return const SizedBox.shrink();
      // Clip the full-height bar from the bottom. Its top edge and the
      // adjacent Expanded content move together without squeezing controls.
      return ClipRect(
        key: const ValueKey('bottom-player-slot'),
        child: Align(
          alignment: Alignment.topCenter,
          heightFactor: t,
          child: IgnorePointer(ignoring: !_barVisible, child: bar),
        ),
      );
    },
  );

  late final AnimationController _curtainCtrl;
  late final Animation<double> _curtainOpenFadeAnim;

  final FocusNode _shellFocusNode = FocusNode();
  final FocusNode _searchFocusNode = FocusNode();
  final TextEditingController _searchController = TextEditingController();
  final AppToastController _toastController = AppToastController();
  final LayerLink _searchLayerLink = LayerLink();
  final GlobalKey _searchFieldKey = GlobalKey();
  bool _suggestionsVisible = false;
  static bool _looksLikeLink(String raw) {
    final trimmed = raw.trim().toLowerCase();
    return trimmed.startsWith('http://') || trimmed.startsWith('https://');
  }

  Future<void> _loadSuggestions(String input) {
    if (_looksLikeLink(input)) {
      return Future<void>.value();
    }
    return widget.appState.search.loadSuggestions(input);
  }

  List<SearchSuggestionItem> get _suggestions =>
      widget.appState.search.suggestions;
  Timer? _suggestionDebounce;
  String? _lastAccountId;
  int _highlightedSuggestionIdx = -1;

  bool _hasSearchText = false;
  String? _linkBannerMessage;
  bool _linkBannerError = false;
  Timer? _linkBannerTimer;
  int _lastSeenDislikeEvent = 0;
  int _lastSeenArtistOpenRequest = 0;
  int _lastSeenPinEvent = 0;
  String? _lastHandledArtistFallback;
  DateTime? _lastSeenSyncAt;

  _NavTab get _activeTab => _history[_historyIndex].tab;
  bool get _canGoBack => _historyIndex > 0;
  bool get _canGoForward => _historyIndex < _history.length - 1;

  void _pushHistoryEntry(_NavHistoryEntry entry) {
    if (Escritorio.activo) {
      if (_nowPlayingOpen) _closeNowPlaying();
      if (!_pantalla) setState(() => _pantalla = true);
    }
    if (_history[_historyIndex].sameTarget(entry)) {
      return;
    }
    setState(() {
      if (_historyIndex < _history.length - 1) {
        _history.removeRange(_historyIndex + 1, _history.length);
      }
      _history.add(entry);
      _historyIndex = _history.length - 1;
    });
  }

  void _selectTab(_NavTab tab) {
    if (tab == _NavTab.playlist || tab == _NavTab.artist) {
      _pushHistoryEntry(
        _NavHistoryEntry(
          tab: tab,
          ytPlaylist: widget.appState.library.activePlaylist,
          ytArtistBrowseId: widget.appState.library.activeArtist?.browseId,
          ytArtistName:
              widget.appState.library.activeArtist?.name ??
              widget.appState.library.activeArtistRequestedName,
        ),
      );
      return;
    }
    _pushHistoryEntry(_NavHistoryEntry.tab(tab));
  }

  void _openPlaylist(LibraryPlaylist playlist) {
    widget.appState.library.openPlaylist(playlist);
    _pushHistoryEntry(
      _NavHistoryEntry(tab: _NavTab.playlist, ytPlaylist: playlist),
    );
  }

  void _restoreHistoryEntry(_NavHistoryEntry entry) {
    _restoringHistory = true;
    try {
      switch (entry.tab) {
        case _NavTab.playlist:
          if (entry.ytPlaylist != null) {
            unawaited(widget.appState.library.openPlaylist(entry.ytPlaylist!));
          }
        case _NavTab.artist:
          if ((entry.ytArtistBrowseId != null || entry.ytArtistName != null)) {
            unawaited(
              widget.appState.library.openArtist(
                browseId: entry.ytArtistBrowseId,
                artistName: entry.ytArtistName ?? '',
              ),
            );
          }
        case _NavTab.search:
          final q = entry.searchQuery?.trim() ?? '';
          if (q.isNotEmpty) {
            _searchController.text = q;
            _hasSearchText = true;
            if (widget.appState.search.query != q) {
              unawaited(widget.appState.search.search(q));
            }
          }
        default:
          break;
      }
    } finally {
      _restoringHistory = false;
    }
  }

  void _goBack() {
    if (!_canGoBack) return;
    setState(() {
      _historyIndex--;
      if (_historyIndex == 0) _pantalla = false;
    });
    _restoreHistoryEntry(_history[_historyIndex]);
  }

  void _goForward() {
    if (!_canGoForward) return;
    setState(() {
      _historyIndex++;
      _pantalla = true;
    });
    _restoreHistoryEntry(_history[_historyIndex]);
  }

  @override
  void initState() {
    super.initState();
    _barController = AnimationController(
      vsync: this,
      duration: const Duration(milliseconds: 400),
    );
    _barProgress = _barController.drive(
      CurveTween(curve: Curves.easeInOutCubic),
    );
    widget.appState.queue.addListener(_syncPlayerBar);
    widget.appState.settings.addListener(_syncPlayerBar);
    _curtainCtrl = AnimationController(
      vsync: this,
      value: 0.0,
      duration: const Duration(milliseconds: 320),
      reverseDuration: const Duration(milliseconds: 220),
    );
    _curtainOpenFadeAnim = _GlideFadeAnimation(_curtainCtrl);
    _lastSeenDislikeEvent = widget.appState.library.dislikeEventCount;
    _lastSeenArtistOpenRequest = widget.appState.library.artistOpenRequestCount;
    _lastSeenPinEvent = widget.appState.library.pinEventCount;
    _lastSeenSyncAt = widget.appState.sync.lastSyncAt;
    _lastAccountId = widget.appState.settings.activeAccount?.id;
    widget.appState.playback.transport.addListener(_onLocalPlayback);
    widget.appState.settings.addListener(_onActiveAccountChanged);
    _searchFocusNode.addListener(_onSearchFocusChanged);
    Escritorio.pideBuscar.addListener(_alPedirBuscar);
    Escritorio.pideBiblioteca.addListener(_alPedirBiblioteca);
    Escritorio.pideCuentas.addListener(_alPedirCuentas);
    Escritorio.encima.addListener(_alQuitarDeEncima);
    widget.appState.library.addListener(_onLibraryChanged);
    widget.appState.sync.addListener(_onSyncChanged);
    HardwareKeyboard.instance.addHandler(_onGlobalKeyEvent);
    _scheduleUpdatedToast();
  }

  @override
  void didUpdateWidget(AppShell oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (!identical(oldWidget.appState, widget.appState)) {
      _scheduleUpdatedToast();
    }
  }

  void _scheduleUpdatedToast() {
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (!mounted) return;
      final updatedVersion = widget.appState.updates
          .consumeUpdatedToVersionNotice();
      if (updatedVersion == null || updatedVersion.isEmpty) return;
      final strings = AppStrings.ofCode(widget.appState.settings.localeCode);
      final accent = AppPaletteColors.of(
        context,
        widget.appState.palette.palette,
      ).accent;
      _toastController.show(
        message: strings.updateCompletedToast(updatedVersion),
        stripeColor: accent,
        icon: SonaIcons.checkCircleFill,
      );
    });
  }

  void _onActiveAccountChanged() {
    final id = widget.appState.settings.activeAccount?.id;
    if (id == _lastAccountId) return;
    _lastAccountId = id;
    _suggestionDebounce?.cancel();
    _hideSuggestionsOverlay();
    _searchFocusNode.unfocus();
    _searchController.clear();
    setState(() {
      _hasSearchText = false;
      if (id == null) {
        _nowPlayingOpen = false;
        _nowPlayingMounted = false;
        _nowPlayingTransitioning = false;
        _curtainCtrl.value = 0.0;
      }
      if (_activeTab == _NavTab.playlist ||
          _activeTab == _NavTab.artist ||
          _activeTab == _NavTab.search) {
        _history
          ..clear()
          ..add(const _NavHistoryEntry.tab(_NavTab.home));
        _historyIndex = 0;
      }
    });
  }

  @override
  void dispose() {
    _suggestionDebounce?.cancel();
    _linkBannerTimer?.cancel();
    _suggestionsVisible = false;
    widget.appState.playback.transport.removeListener(_onLocalPlayback);
    widget.appState.settings.removeListener(_onActiveAccountChanged);
    _searchFocusNode.removeListener(_onSearchFocusChanged);
    Escritorio.pideBuscar.removeListener(_alPedirBuscar);
    Escritorio.pideBiblioteca.removeListener(_alPedirBiblioteca);
    Escritorio.pideCuentas.removeListener(_alPedirCuentas);
    Escritorio.encima.removeListener(_alQuitarDeEncima);
    widget.appState.library.removeListener(_onLibraryChanged);
    widget.appState.sync.removeListener(_onSyncChanged);
    HardwareKeyboard.instance.removeHandler(_onGlobalKeyEvent);
    widget.appState.queue.removeListener(_syncPlayerBar);
    widget.appState.settings.removeListener(_syncPlayerBar);
    _barController.dispose();
    _curtainCtrl.dispose();
    _toastController.dispose();
    _shellFocusNode.dispose();
    _searchFocusNode.dispose();
    _searchController.dispose();
    super.dispose();
  }

  void _leaveDeletedPlaylist() {
    if (!mounted) return;
    final current = _history[_historyIndex];
    if (current.tab != _NavTab.playlist) return;
    final deletedYtId = current.ytPlaylist?.playlistId;
    setState(() {
      for (var i = 0; i < _history.length; i++) {
        final item = _history[i];
        if (item.tab != _NavTab.playlist) continue;
        final matches =
            (deletedYtId != null &&
                item.ytPlaylist?.playlistId == deletedYtId) ||
            i == _historyIndex;
        if (matches) {
          _history[i] = const _NavHistoryEntry.tab(_NavTab.library);
        }
      }
    });
  }

  Object? _lastShownFailure;
  void _onLocalPlayback() {
    _syncPlayerBar();
    final snap = widget.appState.playback.snapshot;
    final failure = snap.phase == PlaybackPhase.error ? snap.lastFailure : null;
    if (identical(_lastShownFailure, failure)) return;
    _lastShownFailure = failure;
    if (!mounted || failure == null) return;
    final strings = AppStrings.ofCode(widget.appState.settings.localeCode);
    _toastController.show(
      message: strings.streamError(failure.userMessage),
      icon: SonaIcons.warning,
    );
  }

  void _onSyncChanged() {
    if (!mounted) return;
    final latest = widget.appState.sync.lastSyncAt;
    if (latest != null &&
        (_lastSeenSyncAt == null || latest.isAfter(_lastSeenSyncAt!))) {
      _lastSeenSyncAt = latest;
      final strings = AppStrings.ofCode(widget.appState.settings.localeCode);
      final accent = AppPaletteColors.of(
        context,
        widget.appState.palette.palette,
      ).accent;
      _toastController.show(
        message: strings.toastSyncCompleted,
        stripeColor: accent,
        icon: SonaIcons.cloudDone,
      );
    }
  }

  int _lastAlbumRequest = 0;
  int _lastRatingErrors = 0;
  void _onLibraryChanged() {
    if (!mounted) return;
    final lib = widget.appState.library;
    if (lib.activePlaylist == null) _leaveDeletedPlaylist();
    if (lib.albumOpenRequestCount > _lastAlbumRequest) {
      _lastAlbumRequest = lib.albumOpenRequestCount;
      _hideSuggestionsOverlay();
      if (_nowPlayingOpen) _closeNowPlaying();
      if (!_restoringHistory) {
        _pushHistoryEntry(
          _NavHistoryEntry(
            tab: _NavTab.playlist,
            ytPlaylist: lib.activePlaylist,
          ),
        );
      }
    }
    if (lib.ratingErrors > _lastRatingErrors) {
      _lastRatingErrors = lib.ratingErrors;
      _toastController.show(
        message: lib.guardaAjena != null && lib.lastRatingError != null
            ? lib.lastRatingError!
            : AppStrings.ofCode(widget.appState.settings.localeCode)
                  .writeFailure,
        stripeColor: AppPaletteColors.of(
          context,
          widget.appState.palette.palette,
        ).accent,
        icon: SonaIcons.heart,
      );
    }
    final count = lib.dislikeEventCount;
    if (count > _lastSeenDislikeEvent) {
      _lastSeenDislikeEvent = count;
      final strings = AppStrings.ofCode(widget.appState.settings.localeCode);
      final accent = AppPaletteColors.of(
        context,
        widget.appState.palette.palette,
      ).accent;
      _toastController.show(
        message: strings.toastDislikedUpdated,
        stripeColor: accent,
        icon: SonaIcons.dislikeActive,
      );
    }

    final pinCount = lib.pinEventCount;
    final pinEvent = lib.lastPinEvent;
    if (pinCount > _lastSeenPinEvent && pinEvent != null) {
      _lastSeenPinEvent = pinCount;
      final strings = AppStrings.ofCode(widget.appState.settings.localeCode);
      final accent = AppPaletteColors.of(
        context,
        widget.appState.palette.palette,
      ).accent;
      final label = strings.localizeItemTitle(pinEvent.playlist.title);
      _toastController.show(
        message: pinEvent.pinned
            ? strings.toastPinnedToSidebar(label)
            : strings.toastUnpinnedFromSidebar(label),
        stripeColor: accent,
        icon: pinEvent.pinned ? SonaIcons.pinActive : SonaIcons.pin,
        actionLabel: strings.undoAction,
        onAction: () {
          unawaited(
            widget.appState.library.togglePinSidebarPlaylist(
              pinEvent.playlist,
              emitToastEvent: false,
            ),
          );
        },
      );
    }

    if (lib.artistOpenRequestCount > _lastSeenArtistOpenRequest) {
      _lastSeenArtistOpenRequest = lib.artistOpenRequestCount;
      _lastHandledArtistFallback = null;
      _hideSuggestionsOverlay();
      if (_nowPlayingOpen) {
        _closeNowPlaying();
      }
      if (!_restoringHistory) {
        _pushHistoryEntry(
          _NavHistoryEntry(
            tab: _NavTab.artist,
            ytArtistBrowseId: lib.activeArtist?.browseId,
            ytArtistName:
                lib.activeArtist?.name ?? lib.activeArtistRequestedName,
          ),
        );
      }
    }

    final fallback = lib.lastArtistSearchFallbackQuery;
    if (!lib.activeArtistLoading &&
        fallback != null &&
        fallback.isNotEmpty &&
        fallback != _lastHandledArtistFallback) {
      _lastHandledArtistFallback = fallback;
      _searchController.text = fallback;
      _selectTab(_NavTab.search);
      unawaited(
        widget.appState.search.search(fallback, filter: SearchFilter.artists),
      );
    }
  }

  void _onSearchFocusChanged() {
    if (!mounted) return;
    if (_searchFocusNode.hasFocus) {
      _highlightedSuggestionIdx = -1;
      _showSuggestionsOverlay();
      unawaited(_loadSuggestions(_searchController.text));
    } else {
      // Allow pointer clicks inside the overlay to process before dismissing.
      Future<void>.delayed(const Duration(milliseconds: 140), () {
        if (mounted && !_searchFocusNode.hasFocus) {
          _hideSuggestionsOverlay();
        }
      });
    }
  }

  void _showSuggestionsOverlay() {
    if (mounted && !_suggestionsVisible) {
      setState(() => _suggestionsVisible = true);
    }
  }

  void _hideSuggestionsOverlay() {
    _suggestionDebounce?.cancel();
    if (mounted && _suggestionsVisible) {
      setState(() => _suggestionsVisible = false);
    }
    _highlightedSuggestionIdx = -1;
  }

  Future<void> _activateSuggestion(
    SearchSuggestionItem item,
    AppStrings strings,
  ) async {
    _hideSuggestionsOverlay();
    _searchFocusNode.unfocus();

    final entity = item.entity;
    if (entity != null) {
      switch (entity) {
        case FeedTrack(:final track):
          _searchController.text = track.title;
          setState(() => _hasSearchText = track.title.isNotEmpty);
          await widget.appState.queue.startRadio(track);
          return;
        case FeedArtist(:final browseId, :final name):
          _searchController.text = name;
          setState(() => _hasSearchText = name.isNotEmpty);
          await widget.appState.library.openArtist(
            browseId: browseId.isNotEmpty ? browseId : null,
            artistName: name,
          );
          return;
        case FeedAlbum(:final browseId, :final album, :final thumbnails):
          _searchController.text = album.name;
          setState(() => _hasSearchText = album.name.isNotEmpty);
          _openPlaylist(
            LibraryPlaylist(
              browseId: browseId,
              title: album.name,
              subtitle: strings.searchFilterAlbums,
              thumbnails: thumbnails,
            ),
          );
          return;
        case FeedPlaylist(:final browseId, :final title, :final thumbnails):
          _searchController.text = title;
          setState(() => _hasSearchText = title.isNotEmpty);
          _openPlaylist(
            LibraryPlaylist(
              browseId: browseId,
              title: title,
              subtitle: strings.searchFilterPlaylists,
              thumbnails: thumbnails,
            ),
          );
          return;
      }
    }

    final q = item.query.trim();
    if (q.isEmpty) return;
    _searchController.text = q;
    await _onSearchSubmitted(q, strings);
  }

  Widget _buildSuggestionsOverlay(BuildContext ctx) {
    final box =
        _searchFieldKey.currentContext?.findRenderObject() as RenderBox?;
    final fieldWidth = (box != null && box.hasSize ? box.size.width : 260.0)
        .clamp(120.0, 560.0);

    return Positioned.fill(
      child: Stack(
        children: [
          CompositedTransformFollower(
            link: _searchLayerLink,
            showWhenUnlinked: false,
            offset: const Offset(0, 50),
            child: TapRegion(
              groupId: 'search_dropdown',
              onTapOutside: (_) {
                _hideSuggestionsOverlay();
                if (_searchFocusNode.hasFocus) {
                  _searchFocusNode.unfocus();
                }
              },
              child: Material(
                color: Colors.transparent,
                child: AnimatedBuilder(
                  animation: Listenable.merge([
                    widget.appState.search,
                    widget.appState.settings,
                    widget.appState.palette,
                  ]),
                  builder: (context, _) {
                    final strings = AppStrings.ofCode(
                      widget.appState.settings.localeCode,
                    );
                    final palette = AppPaletteColors.of(
                      context,
                      widget.appState.palette.palette,
                    );
                    final searchState = widget.appState.search;
                    final items = _suggestions;
                    final loading = searchState.suggestionsLoading;

                    return Container(
                      key: const Key('search_suggestions_dropdown'),
                      width: fieldWidth,
                      constraints: const BoxConstraints(maxHeight: 420),
                      decoration: BoxDecoration(
                        color: const Color(0xFF121215),
                        borderRadius: BorderRadius.circular(12),
                        border: Border.all(color: const Color(0xFF26262E)),
                        boxShadow: [
                          BoxShadow(
                            color: Colors.black.withValues(alpha: 0.65),
                            blurRadius: 24,
                            offset: const Offset(0, 12),
                          ),
                        ],
                      ),
                      child: ClipRRect(
                        borderRadius: BorderRadius.circular(12),
                        child: items.isEmpty
                            ? Padding(
                                padding: const EdgeInsets.symmetric(
                                  horizontal: 16,
                                  vertical: 14,
                                ),
                                child: Row(
                                  children: [
                                    if (loading)
                                      BeatIndicator.compact(
                                        size: 14,
                                        color: palette.accent,
                                      )
                                    else
                                      const Icon(
                                        SonaIcons.history,
                                        size: 16,
                                        color: AppColors.textDim,
                                      ),
                                    const SizedBox(width: 10),
                                    Expanded(
                                      child: Text(
                                        loading
                                            ? strings.loading
                                            : strings.searchHistoryEmpty,
                                        style: const TextStyle(
                                          fontSize: 13,
                                          color: AppColors.textMuted,
                                        ),
                                      ),
                                    ),
                                  ],
                                ),
                              )
                            : ListView.builder(
                                shrinkWrap: true,
                                padding: const EdgeInsets.symmetric(
                                  vertical: 6,
                                ),
                                itemCount: items.length,
                                itemBuilder: (context, idx) {
                                  final item = items[idx];
                                  final highlighted =
                                      idx == _highlightedSuggestionIdx;
                                  return _SearchSuggestionRow(
                                    item: item,
                                    strings: strings,
                                    highlighted: highlighted,
                                    accentColor: palette.accent,
                                    onTap: () =>
                                        _activateSuggestion(item, strings),
                                    onDeleteHistory: item.isHistory
                                        ? () => unawaited(
                                            searchState.removeSearchHistoryItem(
                                              item,
                                            ),
                                          )
                                        : null,
                                  );
                                },
                              ),
                      ),
                    );
                  },
                ),
              ),
            ),
          ),
        ],
      ),
    );
  }

  bool _isTextInputFocused() {
    if (_searchFocusNode.hasFocus) return true;
    final focusCtx = FocusManager.instance.primaryFocus?.context;
    if (focusCtx == null) return false;
    final w = focusCtx.widget;
    if (w is EditableText || w is TextField || w is TextFormField) {
      return true;
    }
    return focusCtx.findAncestorWidgetOfExactType<EditableText>() != null ||
        focusCtx.findAncestorWidgetOfExactType<TextField>() != null ||
        focusCtx.findAncestorWidgetOfExactType<TextFormField>() != null;
  }

  bool _onGlobalKeyEvent(KeyEvent event) {
    if (event is! KeyDownEvent) return false;
    if (widget.appState.hotkeys.isRecordingSuspended) return false;
    if (AnalyticsAccountFilter.handlesKey(event.logicalKey)) return false;
    final key = event.logicalKey;
    final ctrlPressed = HardwareKeyboard.instance.isControlPressed;

    if (key == LogicalKeyboardKey.f11) {
      unawaited(_toggleWindowFullscreen());
      return true;
    }
    if (ctrlPressed &&
        key == LogicalKeyboardKey.keyK &&
        !_isTextInputFocused()) {
      if (_nowPlayingOpen) _closeNowPlaying();
      _searchFocusNode.requestFocus();
      return true;
    }
    if (key == LogicalKeyboardKey.escape) {
      if (_suggestionsVisible && !_nowPlayingOpen) {
        _hideSuggestionsOverlay();
        _searchFocusNode.unfocus();
        return true;
      }
      if (_nowPlayingOpen) {
        _closeNowPlaying();
        return true;
      }
      if (_searchFocusNode.hasFocus) {
        _searchFocusNode.unfocus();
        return true;
      }
      return false;
    }

    if (_searchFocusNode.hasFocus && _suggestionsVisible) {
      final suggestions = _suggestions;
      if (suggestions.isNotEmpty) {
        if (key == LogicalKeyboardKey.arrowDown) {
          _highlightedSuggestionIdx =
              (_highlightedSuggestionIdx + 1) % suggestions.length;
          setState(() {});
          return true;
        }
        if (key == LogicalKeyboardKey.arrowUp) {
          _highlightedSuggestionIdx = _highlightedSuggestionIdx <= 0
              ? suggestions.length - 1
              : _highlightedSuggestionIdx - 1;
          setState(() {});
          return true;
        }
        if ((key == LogicalKeyboardKey.enter ||
                key == LogicalKeyboardKey.numpadEnter) &&
            _highlightedSuggestionIdx >= 0 &&
            _highlightedSuggestionIdx < suggestions.length) {
          final strings = AppStrings.ofCode(
            widget.appState.settings.localeCode,
          );
          unawaited(
            _activateSuggestion(
              suggestions[_highlightedSuggestionIdx],
              strings,
            ),
          );
          return true;
        }
      }
    }

    // Never intercept typing shortcuts while any text input has focus.
    if (_isTextInputFocused() &&
        !(_nowPlayingOpen && _searchFocusNode.hasFocus)) {
      return false;
    }

    if (key == LogicalKeyboardKey.arrowUp ||
        key == LogicalKeyboardKey.arrowDown) {
      final app = widget.appState;
      final current = app.playback.snapshot.volume;
      final target = VolumeRail.nudge(
        current,
        increase: key == LogicalKeyboardKey.arrowUp,
        fine: HardwareKeyboard.instance.isShiftPressed,
        keyboard: true,
      );
      unawaited(app.playback.setVolume(target));
      return true;
    }
    final pb = widget.appState.playback;
    final snap = pb.snapshot;

    if (key == LogicalKeyboardKey.space) {
      if (ModalRoute.of(context)?.isCurrent == false) {
        return false;
      }
      unawaited(widget.appState.togglePlayPauseOrResumeLast());
      return true;
    }
    if (key == LogicalKeyboardKey.arrowRight) {
      if (ctrlPressed) {
        unawaited(widget.appState.queue.next());
      } else {
        final maxMs = snap.duration.inMilliseconds > 0
            ? snap.duration.inMilliseconds
            : 1 << 30;
        final nextMs = (snap.position + const Duration(seconds: 5))
            .inMilliseconds
            .clamp(0, maxMs);
        unawaited(pb.seek(Duration(milliseconds: nextMs)));
      }
      return true;
    }
    if (key == LogicalKeyboardKey.arrowLeft) {
      if (ctrlPressed) {
        unawaited(widget.appState.queue.previous());
      } else {
        final nextMs = (snap.position - const Duration(seconds: 5))
            .inMilliseconds
            .clamp(0, 1 << 30);
        unawaited(pb.seek(Duration(milliseconds: nextMs)));
      }
      return true;
    }
    if (key == LogicalKeyboardKey.keyM) {
      _toggleMute();
      return true;
    }
    return false;
  }

  Future<void> _toggleWindowFullscreen() async {
    try {
      await _windowChannel.invokeMethod<bool>('toggleFullscreen');
    } on MissingPluginException {
      // Non-Windows platforms or offline widget tests without native runner.
    } on PlatformException {
      // Ignore transient platform window errors cleanly.
    }
  }

  bool get _isNowPlayingFullyOpen =>
      _nowPlayingOpen &&
      !_nowPlayingTransitioning &&
      _curtainCtrl.value >= 0.99;

  void _openNowPlaying([NowPlayingTab tab = NowPlayingTab.upNext]) {
    final reduced = widget.appState.settings.reduceVisualMotion;
    _hideSuggestionsOverlay();
    FocusManager.instance.primaryFocus?.unfocus();
    final alreadyOpen = _nowPlayingOpen && _nowPlayingMounted;
    setState(() {
      _nowPlayingInitialTab = tab;
      _nowPlayingOpen = true;
      _nowPlayingMounted = true;
      _nowPlayingOpening = true;
      if (!alreadyOpen) {
        _nowPlayingTransitioning = true;
      }
    });
    if (alreadyOpen &&
        !_curtainCtrl.isAnimating &&
        _curtainCtrl.value >= 0.99) {
      return;
    }

    final future = _curtainCtrl.animateTo(
      1.0,
      duration: Duration(milliseconds: reduced ? 140 : 320),
      curve: reduced ? Curves.easeOut : _glideOpenCurve,
    );

    future.whenCompleteOrCancel(() {
      if (!mounted) return;
      if (_nowPlayingOpen && !_curtainCtrl.isAnimating) {
        setState(() => _nowPlayingTransitioning = false);
      }
    });
  }

  void _togglePlayerPage([NowPlayingTab tab = NowPlayingTab.upNext]) {
    if (_nowPlayingOpen) {
      _closeNowPlaying();
    } else {
      _openNowPlaying(tab);
    }
  }

  void _closeNowPlaying() {
    if (!_nowPlayingOpen && !_nowPlayingMounted) return;
    final reduced = widget.appState.settings.reduceVisualMotion;
    setState(() {
      _nowPlayingOpen = false;
      _nowPlayingOpening = false;
      _nowPlayingTransitioning = true;
    });

    final future = _curtainCtrl.animateTo(
      0.0,
      duration: Duration(milliseconds: reduced ? 140 : 220),
      curve: reduced ? Curves.easeIn : _glideCloseCurve,
    );
    future.whenCompleteOrCancel(() {
      if (!mounted) return;
      if (!_nowPlayingOpen && _curtainCtrl.value <= 0.002) {
        setState(() {
          _nowPlayingMounted = false;
          _nowPlayingTransitioning = false;
        });
      }
    });
  }

  void _toggleMute() {
    unawaited(widget.appState.playback.toggleMute());
  }

  Future<void> _showCreatePlaylistDialog(AppStrings strings) async {
    if (!widget.appState.settings.authStatus.isAuthenticated) {
      final goSettings = await showDialog<bool>(
        context: context,
        builder: (ctx) => AlertDialog(
          title: Text(strings.newPlaylist),
          content: Text(
            strings.playlistAuthRequired,
            style: const TextStyle(color: AppColors.textMuted),
          ),
          actions: [
            TextButton(
              onPressed: () => Navigator.of(ctx).pop(false),
              child: Text(strings.cancel),
            ),
            FilledButton(
              onPressed: () => Navigator.of(ctx).pop(true),
              child: Text(strings.navSettings),
            ),
          ],
        ),
      );
      if (goSettings == true && mounted) {
        _selectTab(_NavTab.settings);
      }
      return;
    }

    if (widget.appState.library.creatingPlaylist) return;
    final created = await createYouTubePlaylist(
      context,
      widget.appState,
      strings,
      onFailure: () => _toastController.show(message: strings.writeFailure),
    );
    if (!mounted || created == null) return;
    _toastController.show(message: strings.playlistCreated);
    _openPlaylist(created);
  }

  KeyEventResult _handleKeyEvent(FocusNode node, KeyEvent event) {
    // Handled globally by _onGlobalKeyEvent so shortcuts work across Focus scopes
    // without double-firing.
    return KeyEventResult.ignored;
  }

  void _scheduleLinkBannerDismiss() {
    _linkBannerTimer?.cancel();
    _linkBannerTimer = Timer(const Duration(seconds: 5), () {
      _linkBannerTimer = null;
      if (!mounted || _linkBannerMessage == null) return;
      setState(() => _linkBannerMessage = null);
    });
  }

  Future<void> _onSearchSubmitted(String rawValue, AppStrings strings) async {
    _hideSuggestionsOverlay();
    _searchFocusNode.unfocus();
    final trimmed = rawValue.trim();
    if (trimmed.isEmpty) {
      _linkBannerTimer?.cancel();
      setState(() {
        _hasSearchText = false;
        _linkBannerMessage = null;
      });
      return;
    }

    final parsed = widget.appState.links.parse(trimmed);
    if (parsed.isSupported) {
      _linkBannerTimer?.cancel();
      setState(() {
        _linkBannerMessage = strings.linkResolving(parsed.kind.name);
        _linkBannerError = false;
      });
      final res = await widget.appState.links.resolveAndPlay(trimmed);
      if (!mounted) return;
      if (res.ok) {
        _searchController.clear();
        final resolvedTitle = widget.appState.links.lastResolved?.track?.title
            .trim();
        final displayLabel = (resolvedTitle != null && resolvedTitle.isNotEmpty)
            ? resolvedTitle
            : (parsed.videoId ?? parsed.playlistId ?? trimmed);
        setState(() {
          _hasSearchText = false;
          _linkBannerMessage = strings.linkPlaying(displayLabel);
          _linkBannerError = false;
        });
        _scheduleLinkBannerDismiss();
      } else if (res case CommandFailure(:final failure)) {
        setState(() {
          _linkBannerMessage = failure.userMessage;
          _linkBannerError = true;
        });
        _scheduleLinkBannerDismiss();
      }
      return;
    }

    // Live YouTube Music global search via InnerTube /search
    _linkBannerTimer?.cancel();
    setState(() {
      _hasSearchText = trimmed.isNotEmpty;
      _linkBannerMessage = null;
    });
    _pushHistoryEntry(
      _NavHistoryEntry(tab: _NavTab.search, searchQuery: trimmed),
    );
    await widget.appState.search.search(trimmed);
  }

  void _refreshActiveTab() {
    switch (_activeTab) {
      case _NavTab.home:
        widget.appState.home.refresh();
        widget.appState.analytics.refresh();
      case _NavTab.explore:
        widget.appState.library.refreshExplore();
      case _NavTab.library:
        widget.appState.library.refreshLibrary();
        widget.appState.library.refreshListeningHistory();
      case _NavTab.playlist:
        final active = widget.appState.library.activePlaylist;
        if (active != null) {
          widget.appState.library.openPlaylist(active);
        }
      case _NavTab.artist:
        final artist = widget.appState.library.activeArtist;
        final requested = widget.appState.library.activeArtistRequestedName;
        if (artist != null) {
          unawaited(
            widget.appState.library.openArtist(
              browseId: artist.browseId,
              artistName: artist.name,
            ),
          );
        } else if (requested != null && requested.isNotEmpty) {
          unawaited(widget.appState.library.openArtist(artistName: requested));
        }
      case _NavTab.search:
        final q = widget.appState.search.query;
        if (q.isNotEmpty) {
          widget.appState.search.search(q);
        }
      case _NavTab.downloads:
        widget.appState.downloads.refresh();
      case _NavTab.analytics:
        widget.appState.analytics.refresh();
      case _NavTab.settings:
        widget.appState.sync.refreshPendingCount();
    }
  }

  void _openMobileQueueSheet(AppStrings strings, Color accent) {
    showModalBottomSheet<void>(
      context: context,
      isScrollControlled: true,
      backgroundColor: AppColors.panel,
      shape: const RoundedRectangleBorder(
        borderRadius: BorderRadius.vertical(top: Radius.circular(16)),
        side: BorderSide(color: AppColors.border),
      ),
      builder: (ctx) => SizedBox(
        height: MediaQuery.sizeOf(ctx).height * 0.78,
        child: QueueDrawerContent(
          onLyrics: () {
            Navigator.pop(ctx);
            _openNowPlaying(NowPlayingTab.lyrics);
          },
          appState: widget.appState,
          strings: strings,
          accentColor: accent,
          onClose: () => Navigator.of(ctx).pop(),
          onOpenNowPlaying: () {
            Navigator.of(ctx).pop();
            _openNowPlaying(NowPlayingTab.player);
          },
        ),
      ),
    );
  }

  Widget _buildActiveScreen(AppStrings strings) {
    return switch (_activeTab) {
      _NavTab.home => HomeScreen(
        appState: widget.appState,
        strings: strings,
        filterQuery: '',
        onOpenSettings: () => _selectTab(_NavTab.settings),
        onOpenNowPlaying: () => _openNowPlaying(NowPlayingTab.player),
      ),
      _NavTab.explore => ExploreScreen(
        appState: widget.appState,
        strings: strings,
        filterQuery: '',
        onOpenPlaylist: _openPlaylist,
      ),
      _NavTab.library => LibraryScreen(
        appState: widget.appState,
        strings: strings,
        filterQuery: '',
        onOpenPlaylist: _openPlaylist,
        onCreatePlaylist: () => _showCreatePlaylistDialog(strings),
        onOpenSettings: () => _selectTab(_NavTab.settings),
      ),
      _NavTab.playlist => PlaylistDetailScreen(
        appState: widget.appState,
        strings: strings,
        filterQuery: '',
      ),
      _NavTab.artist => ArtistDetailScreen(
        appState: widget.appState,
        strings: strings,
        onOpenPlaylist: _openPlaylist,
      ),
      _NavTab.search => SearchScreen(
        appState: widget.appState,
        strings: strings,
        onSelectRecentQuery: (q) {
          _searchController.text = q;
          unawaited(_onSearchSubmitted(q, strings));
        },
        onOpenPlaylist: _openPlaylist,
      ),
      _NavTab.downloads => DownloadsScreen(
        appState: widget.appState,
        strings: strings,
        filterQuery: '',
        onOpenNowPlaying: () => _openNowPlaying(NowPlayingTab.player),
      ),
      _NavTab.analytics => AnalyticsScreen(
        appState: widget.appState,
        strings: strings,
      ),
      _NavTab.settings => SettingsScreen(
        key: ValueKey(widget.appState.settings.profilePrefix),
        guideLink: _performanceLink,
        appState: widget.appState,
        strings: strings,
      ),
    };
  }

  @override
  Widget build(BuildContext context) {
    if (!Escritorio.activo) return _armar(context);
    // Al arrastrar de una pieza a otra hace falta ver tambien los huecos.
    Offset? desde;
    return Listener(
      onPointerDown: (p) => desde = p.position,
      onPointerMove: (p) {
        final d = desde;
        if (d != null && (p.position - d).distance > 12) {
          Escritorio.arrastre.value = true;
        }
      },
      onPointerUp: (_) => Escritorio.arrastre.value = false,
      onPointerCancel: (_) => Escritorio.arrastre.value = false,
      child: _armar(context),
    );
  }

  Widget _armar(BuildContext context) {
    final app = widget.appState;
    return Focus(
      focusNode: _shellFocusNode,
      autofocus: true,
      onKeyEvent: _handleKeyEvent,
      child: AnimatedBuilder(
        animation: Listenable.merge([
          app.palette,
          app.playback.transport,
          app.queue,
          app.library,
          app.downloads,
          app.settings,
          app.sync,
          app.links,
          if (Escritorio.activo) ...[
            Escritorio.emergentes,
            Escritorio.encima,
            Escritorio.arrastre,
            Escritorio.estilo,
            _toastController,
          ],
        ]),
        builder: (context, _) {
          final strings = AppStrings.ofCode(app.settings.localeCode);
          final palette = AppPaletteColors.of(context, app.palette.palette);
          final width = MediaQuery.sizeOf(context).width;
          final isDesktop = Escritorio.activo || width >= _desktopBreakpoint;

          final reducedMotion =
              app.settings.reduceVisualMotion ||
              MediaQuery.disableAnimationsOf(context);
          final mediaData = MediaQuery.of(context)
              .copyWith(disableAnimations: reducedMotion);

          final outerShoreActive = SharedShoreScope.isOuterShoreActive(context);
          final settingsTab = _activeTab == _NavTab.settings;
          final guideKey = settingsTab
              ? 'hasSeenSettingsOnboarding'
              : 'hasSeenAccountOnboarding';
          return MediaQuery(
            data: mediaData,
            child: GuideHost(
              link: settingsTab ? _performanceLink : _accountLink,
              text: settingsTab
                  ? (app.settings.hasSeenSettingsOnboarding
                        ? null
                        : strings.settingsTip)
                  : (app.settings.hasSeenAccountOnboarding
                        ? null
                        : strings.accountTip),
              onShown: () => app.settings.setPreference(guideKey, true),
              child: AnimatedBuilder(
                animation: _barProgress,
                builder: (_, body) => AppToastHost(
                  controller: _toastController,
                  defaultStripeColor: palette.accent,
                  bottomOffset: isDesktop
                      ? 12 + _barHeight * _barProgress.value
                      : 88 + 60 * _barProgress.value,
                  child: body!,
                ),
                child: Stack(
                  children: [
                    RepaintBoundary(
                      child: TickerMode(
                        enabled: isDesktop || !_isNowPlayingFullyOpen,
                        child: Scaffold(
                          key: _mobileScaffoldKey,
                          backgroundColor: outerShoreActive || Escritorio.activo
                              ? Colors.transparent
                              : AppColors.bg,
                          drawer: isDesktop
                              ? null
                              : Drawer(
                                  backgroundColor: AppColors.bg,
                                  child: SafeArea(
                                    child: _DesktopSidebar(
                                      appState: app,
                                      strings: strings,
                                      selected: _activeTab,
                                      expanded: true,
                                      accentColor: palette.accent,
                                      onToggleExpand: () =>
                                          Navigator.of(context).pop(),
                                      onSelect: (tab) {
                                        Navigator.of(context).pop();
                                        _selectTab(tab);
                                      },
                                      onOpenPlaylist: (pl) {
                                        Navigator.of(context).pop();
                                        _openPlaylist(pl);
                                      },
                                      onCreatePlaylist: () {
                                        Navigator.of(context).pop();
                                        _showCreatePlaylistDialog(strings);
                                      },
                                    ),
                                  ),
                                ),
                          body: isDesktop
                              ? _buildDesktopShell(
                                  context,
                                  strings,
                                  palette,
                                  width,
                                )
                              : _buildMobileShell(context, strings, palette),
                        ),
                      ),
                    ),
                    if (_suggestionsVisible) _buildSuggestionsOverlay(context),
                    if (_nowPlayingMounted &&
                        (!Escritorio.activo ||
                            (Escritorio.estilo.value.visible &&
                                Escritorio.estilo.value.ver(Pieza.sonando))))
                      AnimatedBuilder(
                        animation: _barProgress,
                        builder: (_, screen) => Escritorio.activo
                            ? PiezaSuelta(
                                lugar: Escritorio.estilo.value.lugar(
                                  Pieza.sonando,
                                  MediaQuery.sizeOf(context),
                                ),
                                child: screen!,
                              )
                            : Positioned(
                                top: 0,
                                left: 0,
                                right: 0,
                                bottom: isDesktop
                                    ? _barHeight * _barProgress.value
                                    : 0,
                                child: ClipRect(child: screen!),
                              ),
                        child: AnimatedBuilder(
                          animation: _curtainCtrl,
                          child: RepaintBoundary(
                            child: NowPlayingScreen(
                              appState: app,
                              strings: strings,
                              initialTab: _nowPlayingInitialTab,
                              isTransitioning: _nowPlayingTransitioning,
                              onClose: _closeNowPlaying,
                            ),
                          ),
                          builder: (context, child) {
                            final t = _curtainCtrl.value.clamp(0.0, 1.0);
                            if (reducedMotion) {
                              return FadeTransition(
                                opacity: _curtainCtrl,
                                child: child,
                              );
                            }
                            final opening = _nowPlayingOpening;
                            final fadeAnim = opening
                                ? _curtainOpenFadeAnim
                                : _curtainCtrl;
                            final dy = (opening ? 0.06 : 0.05) * (1.0 - t);
                            return FractionalTranslation(
                              translation: Offset(0, dy),
                              child: FadeTransition(
                                opacity: fadeAnim,
                                child: child,
                              ),
                            );
                          },
                        ),
                      ),
                  ],
                ),
              ),
            ),
          );
        },
      ),
    );
  }

  // ---------------------------------------------------------------------------
  // Desktop 3-Column Floating-Panel Shell (>= 900px)
  // ---------------------------------------------------------------------------

  Widget _buildDesktopWorkspaceBackdrop({
    required BuildContext context,
    required AppPaletteColors palette,
    required Widget child,
  }) {
    if (SharedShoreScope.isOuterShoreActive(context)) {
      return child;
    }

    final app = widget.appState;
    final pbSnap = app.playback.snapshot;
    final reducedMotion =
        app.settings.reducedMotion || MediaQuery.disableAnimationsOf(context);
    final isHome = _activeTab == _NavTab.home;

    // Lightweight static dynamic-theme ambient wash used when Shore is off,
    // reduced motion is active, or on non-Home tabs so the transparent right
    // sidebar and frameless Lyrics preview still float over Sona's live theme.
    Widget ambientGradient(Widget content) => Stack(
      key: const ValueKey('desktop-ambient-backdrop'),
      fit: StackFit.expand,
      children: [
        RepaintBoundary(
          child: DecoratedBox(
            decoration: BoxDecoration(
              gradient: RadialGradient(
                center: const Alignment(0.55, 0.35),
                radius: 1.35,
                colors: [
                  Color.alphaBlend(
                    palette.accent.withValues(alpha: 0.16),
                    palette.darkSurface,
                  ),
                  Color.alphaBlend(
                    palette.dominant.withValues(alpha: 0.20),
                    AppColors.panelDeep,
                  ),
                  AppColors.bg,
                ],
              ),
            ),
          ),
        ),
        content,
      ],
    );

    if (isHome) {
      if (app.settings.performanceMode) {
        return SharedShoreScope(
          outerShoreActive: true,
          child: PerformanceBackdrop(palette: palette, child: child),
        );
      }
      if (!reducedMotion) {
        return SharedShoreScope(
          outerShoreActive: true,
          child: ValueListenableBuilder<bool>(
            valueListenable: app.settings.liveBackdrop,
            child: child,
            builder: (_, enabled, content) => ShoreBackdrop(
              enabled: enabled,
              palette: app.palette.palette,
              isPlaying: pbSnap.phase == PlaybackPhase.playing,
              hasTrack: pbSnap.track != null,
              reducedMotion: reducedMotion,
              fallback: DecoratedBox(
                decoration: BoxDecoration(
                  gradient: RadialGradient(
                    center: const Alignment(0.55, 0.35),
                    radius: 1.35,
                    colors: [
                      Color.alphaBlend(
                        palette.accent.withValues(alpha: 0.16),
                        palette.darkSurface,
                      ),
                      Color.alphaBlend(
                        palette.dominant.withValues(alpha: 0.20),
                        AppColors.panelDeep,
                      ),
                      AppColors.bg,
                    ],
                  ),
                ),
              ),
              child: content!,
            ),
          ),
        );
      }
    }

    return ambientGradient(child);
  }

  void _cierraPantalla() {
    Escritorio.encima.value = false;
    setState(() => _pantalla = false);
  }

  void _alQuitarDeEncima() {
    if (Escritorio.encima.value) return;
    _searchFocusNode.unfocus();
    setState(() => _pantalla = false);
  }

  /// Luna: la lupa de Moon abre el buscador de Sona, listo para escribir.
  void _alPedirBuscar() {
    if (_nowPlayingOpen) _closeNowPlaying();
    setState(() => _pantalla = true);
    unawaited(Escritorio.enfocar());
    _searchFocusNode.requestFocus();
  }

  void _alPedirBiblioteca() => _selectTab(_NavTab.library);

  Future<void> _alPedirCuentas() async {
    if (_nowPlayingOpen) _closeNowPlaying();
    final app = widget.appState;
    await showAccountSwitcher(
      context,
      app.settings,
      AppStrings.ofCode(app.settings.localeCode),
    );
    Escritorio.encima.value = false;
  }

  /// Luna: cada parte de Sona en su lugar del escritorio.
  Widget _buildEscritorio(
    BuildContext context,
    AppStrings strings,
    AppPaletteColors palette,
  ) {
    final e = Escritorio.estilo.value;
    final area = MediaQuery.sizeOf(context);
    if (!Escritorio.seVe) {
      // En otro escritorio: la musica sigue, pero no se dibuja nada.
      WidgetsBinding.instance.addPostFrameCallback(
        (_) => Escritorio.zonas(const []),
      );
      return const SizedBox.shrink();
    }
    final buscador = e.lugar(Pieza.buscador, area);
    final pantalla = e.lugar(Pieza.pantalla, area);
    final reproductor = e.lugar(Pieza.reproductor, area);
    final cola = e.lugar(Pieza.cola, area);
    final verPantalla = _pantalla && !_nowPlayingMounted;
    // Moon la aparta mientras sus ajustes estan abiertos en ese lugar.
    final verCola = _queueDrawerOpen && e.ver(Pieza.cola);
    // Encima de los programas solo va lo de escoger musica: la barra de Moon ya trae los controles.
    final encima = Escritorio.encima.value;
    final verBuscador = encima || e.ver(Pieza.buscador);
    final verReproductor =
        !encima &&
        e.ver(Pieza.reproductor) &&
        widget.appState.playback.snapshot.track != null;
    // Las opciones de Sona, repartidas: dos en el buscador y cuatro sobre la linea de tiempo.
    // Si el reproductor no esta (o es angosto), todas van en el buscador: ninguna se pierde.
    final verOpciones = encima || e.verOpciones;
    final caben = verReproductor && reproductor.width >= 1128;
    List<Widget> opciones(List<_NavTab> tabs) => [
      for (final tab in tabs)
        _opcion(tab, strings, palette, abierta: verPantalla),
    ];
    final zonas = [
      if (verBuscador) buscador,
      if (_suggestionsVisible)
        Rect.fromLTWH(buscador.left, buscador.bottom - 12, buscador.width, 440),
      if (verPantalla) pantalla,
      if (_nowPlayingMounted && e.ver(Pieza.sonando))
        e.lugar(Pieza.sonando, area),
      if (verReproductor) reproductor,
      if (verCola) cola,
      if (_toastController.hayAvisos)
        Rect.fromLTWH(area.width - 406, area.height - 340, 392, 240),
    ];
    WidgetsBinding.instance.addPostFrameCallback(
      (_) => Escritorio.zonas(zonas),
    );
    return Stack(
      fit: StackFit.expand,
      children: [
        if (verBuscador)
          PiezaSuelta(
            key: const ValueKey('pieza-buscador'),
            lugar: buscador,
            child: _buildTopBar(
              context,
              strings,
              palette,
              compact: false,
              opciones: !verOpciones
                  ? const []
                  : opciones([
                      _NavTab.home,
                      _NavTab.explore,
                      if (!caben) ...[
                        _NavTab.library,
                        _NavTab.downloads,
                        _NavTab.analytics,
                        _NavTab.settings,
                      ],
                    ]),
            ),
          ),
        if (verPantalla)
          PiezaSuelta(
            key: const ValueKey('pieza-pantalla'),
            lugar: pantalla,
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                Align(
                  alignment: Alignment.centerRight,
                  child: Padding(
                    padding: const EdgeInsets.fromLTRB(0, 8, 8, 0),
                    child: _TopCircleIconBtn(
                      icon: SonaIcons.close,
                      tooltip: strings.close,
                      onPressed: _cierraPantalla,
                    ),
                  ),
                ),
                Expanded(
                  child: SharedShoreScope(
                    outerShoreActive: true,
                    child: _buildActiveScreen(strings),
                  ),
                ),
              ],
            ),
          ),
        if (verCola)
          PiezaSuelta(
            key: const ValueKey('pieza-cola'),
            lugar: cola,
            child: QueueDrawerContent(
              onLyrics: () => _openNowPlaying(NowPlayingTab.lyrics),
              appState: widget.appState,
              strings: strings,
              accentColor: palette.accent,
              onClose: () => setState(() => _queueDrawerOpen = false),
              onOpenNowPlaying: () => _openNowPlaying(NowPlayingTab.upNext),
            ),
          ),
        if (verReproductor)
          PiezaSuelta(
            key: const ValueKey('pieza-reproductor'),
            lugar: reproductor,
            child: _DesktopPlayerBar(
              appState: widget.appState,
              strings: strings,
              palette: palette,
              queueOpen: _queueDrawerOpen,
              playerPageOpen: _nowPlayingOpen,
              onOpenNowPlaying: () => _togglePlayerPage(NowPlayingTab.upNext),
              onOpenLyrics: () => _openNowPlaying(NowPlayingTab.lyrics),
              onToggleQueue: () =>
                  setState(() => _queueDrawerOpen = !_queueDrawerOpen),
              onCloseQueue: () => setState(() => _queueDrawerOpen = false),
              onToggleMute: _toggleMute,
              opciones: verOpciones && caben
                  ? opciones(const [
                      _NavTab.library,
                      _NavTab.downloads,
                      _NavTab.analytics,
                      _NavTab.settings,
                    ])
                  : const [],
            ),
          ),
      ],
    );
  }

  /// Una opcion de Sona en una barra. Otra vez en la misma cierra su pantalla.
  Widget _opcion(
    _NavTab tab,
    AppStrings strings,
    AppPaletteColors palette, {
    required bool abierta,
  }) {
    final elegida = abierta && tab == _activeTab;
    final (icono, activo, nombre) = switch (tab) {
      _NavTab.explore => (
        SonaIcons.explore,
        SonaIcons.exploreActive,
        strings.navExplore,
      ),
      _NavTab.library => (
        SonaIcons.library,
        SonaIcons.libraryActive,
        strings.navLibrary,
      ),
      _NavTab.downloads => (
        SonaIcons.downloads,
        SonaIcons.downloadsActive,
        strings.navDownloads,
      ),
      _NavTab.analytics => (
        SonaIcons.analytics,
        SonaIcons.analyticsActive,
        strings.navAnalytics,
      ),
      _NavTab.settings => (
        SonaIcons.settings,
        SonaIcons.settingsActive,
        strings.navSettings,
      ),
      _ => (SonaIcons.home, SonaIcons.homeActive, strings.navHome),
    };
    return PlayerBarIconButton(
      key: ValueKey('opcion-${tab.name}'),
      tooltip: nombre,
      icon: elegida ? activo : icono,
      size: 38,
      iconSize: 18,
      active: elegida,
      accentColor: palette.accent,
      onPressed: () => elegida ? _cierraPantalla() : _selectTab(tab),
    );
  }

  Widget _buildDesktopShell(
    BuildContext context,
    AppStrings strings,
    AppPaletteColors palette,
    double viewportWidth,
  ) {
    if (Escritorio.activo) return _buildEscritorio(context, strings, palette);
    final showQueue = _queueDrawerOpen && viewportWidth >= 1040;

    return Column(
      children: [
        Expanded(
          child: TickerMode(
            enabled: !_isNowPlayingFullyOpen,
            child: _buildDesktopWorkspaceBackdrop(
              context: context,
              palette: palette,
              child: Padding(
                padding: const EdgeInsets.fromLTRB(8, 8, 8, 0),
                child: Row(
                  children: [
                    // 1. Collapsible Left Sidebar (236px expanded <-> 72px compact rail) on refined obsidian panel
                    AnimatedContainer(
                      duration: widget.appState.settings.reduceVisualMotion
                          ? Duration.zero
                          : const Duration(milliseconds: 240),
                      curve: Curves.easeOutCubic,
                      width: _sidebarExpanded ? 236 : 72,
                      child: _FloatingPanel(
                        color: AppColors.panel,
                        child: _DesktopSidebar(
                          key: const ValueKey('desktop-sidebar'),
                          appState: widget.appState,
                          strings: strings,
                          selected: _activeTab,
                          expanded: _sidebarExpanded,
                          accentColor: palette.accent,
                          onToggleExpand: () => setState(
                            () => _sidebarExpanded = !_sidebarExpanded,
                          ),
                          onSelect: _selectTab,
                          onOpenPlaylist: _openPlaylist,
                          onCreatePlaylist: () =>
                              _showCreatePlaylistDialog(strings),
                        ),
                      ),
                    ),
                    const SizedBox(width: 8),

                    // 2. Center Main Panel (transparent on Home so shared backdrop spans continuously)
                    Expanded(
                      child: _FloatingPanel(
                        color: _activeTab == _NavTab.home
                            ? Colors.transparent
                            : AppColors.bg,
                        child: Column(
                          children: [
                            _buildTopBar(
                              context,
                              strings,
                              palette,
                              compact: false,
                            ),
                            AppUpdateBanner(
                              updates: widget.appState.updates,
                              strings: strings,
                            ),
                            Expanded(child: _buildActiveScreen(strings)),
                          ],
                        ),
                      ),
                    ),

                    // 3. Right Sidebar (transparent container so app background shows through Lyrics preview)
                    QueueCurtain(
                      open: showQueue,
                      accent: palette.accent,
                      child: Padding(
                        padding: const EdgeInsets.only(left: 8),
                        child: _FloatingPanel(
                          key: const ValueKey('desktop-queue-panel'),
                          width: 340,
                          color: Colors.transparent,
                          child: QueueDrawerContent(
                            onLyrics: () =>
                                _openNowPlaying(NowPlayingTab.lyrics),
                            appState: widget.appState,
                            strings: strings,
                            accentColor: palette.accent,
                            onClose: () =>
                                setState(() => _queueDrawerOpen = false),
                            onOpenNowPlaying: () =>
                                _openNowPlaying(NowPlayingTab.upNext),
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
        _playerSlot(
          _DesktopPlayerBar(
            appState: widget.appState,
            strings: strings,
            palette: palette,
            queueOpen: showQueue,
            playerPageOpen: _nowPlayingOpen,
            onOpenNowPlaying: () => _togglePlayerPage(NowPlayingTab.upNext),
            onOpenLyrics: () => _openNowPlaying(NowPlayingTab.lyrics),
            onToggleQueue: () =>
                setState(() => _queueDrawerOpen = !_queueDrawerOpen),
            onCloseQueue: () => setState(() => _queueDrawerOpen = false),
            onToggleMute: _toggleMute,
          ),
        ),
      ],
    );
  }

  // ---------------------------------------------------------------------------
  // Mobile / Narrow Shell (< 900px)
  // ---------------------------------------------------------------------------

  Widget _buildMobileShell(
    BuildContext context,
    AppStrings strings,
    AppPaletteColors palette,
  ) {
    const tabs = [
      _NavTab.home,
      _NavTab.downloads,
      _NavTab.analytics,
      _NavTab.settings,
    ];
    final currentIdx = tabs.indexOf(_activeTab);

    return SafeArea(
      bottom: false,
      child: Column(
        children: [
          _buildTopBar(context, strings, palette, compact: true),
          AppUpdateBanner(updates: widget.appState.updates, strings: strings),
          Expanded(child: _buildActiveScreen(strings)),
          _playerSlot(
            _MobileMiniPlayer(
              appState: widget.appState,
              strings: strings,
              accentColor: palette.accent,
              onTap: () => _openNowPlaying(NowPlayingTab.player),
              onOpenQueue: () => _openMobileQueueSheet(strings, palette.accent),
            ),
          ),
          NavigationBar(
            selectedIndex: currentIdx < 0 ? 0 : currentIdx,
            onDestinationSelected: (idx) => _selectTab(tabs[idx]),
            destinations: [
              NavigationDestination(
                icon: const Icon(SonaIcons.home),
                selectedIcon: const Icon(SonaIcons.homeActive),
                label: strings.navHome,
              ),
              NavigationDestination(
                icon: const Icon(SonaIcons.downloads),
                selectedIcon: const Icon(SonaIcons.downloadsActive),
                label: strings.navDownloads,
              ),
              NavigationDestination(
                icon: const Icon(SonaIcons.analytics),
                selectedIcon: const Icon(SonaIcons.analyticsActive),
                label: strings.navAnalytics,
              ),
              NavigationDestination(
                icon: const Icon(SonaIcons.settings),
                selectedIcon: const Icon(SonaIcons.settingsActive),
                label: strings.navSettings,
              ),
            ],
          ),
        ],
      ),
    );
  }

  Widget _buildTopBar(
    BuildContext context,
    AppStrings strings,
    AppPaletteColors palette, {
    required bool compact,
    List<Widget> opciones = const [],
  }) {
    final settings = widget.appState.settings;
    final auth = settings.authStatus;
    final resolving = widget.appState.links.resolving;
    final account = settings.activeAccount;
    final effectiveName =
        settings.effectiveDisplayName ??
        (account == null
            ? null
            : strings.savedAccountName(settings.accounts.indexOf(account) + 1));
    final effectiveAvatar = settings.effectiveAvatarSource;
    final initials = computeProfileInitials(
      displayName: effectiveName,
      email: account?.handleOrEmail,
      authenticated: auth.isAuthenticated,
    );
    final profileLabel =
        effectiveName ??
        (auth.isAuthenticated
            ? strings.accountConnected
            : strings.accountAnonymous);

    return Padding(
      padding: EdgeInsets.fromLTRB(
        compact ? 10 : 20,
        compact ? 8 : 14,
        compact ? 12 : 20,
        compact ? 8 : 10,
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        mainAxisSize: MainAxisSize.min,
        children: [
          Row(
            children: [
              if (compact) ...[
                _TopCircleIconBtn(
                  icon: SonaIcons.sidebarToggle,
                  tooltip: strings.toggleSidebarTooltip,
                  onPressed: () =>
                      _mobileScaffoldKey.currentState?.openDrawer(),
                ),
                const SizedBox(width: 6),
              ] else ...[
                _TopCircleIconBtn(
                  icon: SonaIcons.back,
                  tooltip: strings.navBack,
                  onPressed: _canGoBack ? _goBack : null,
                ),
                const SizedBox(width: 4),
                _TopCircleIconBtn(
                  icon: SonaIcons.forward,
                  tooltip: strings.navForward,
                  onPressed: _canGoForward ? _goForward : null,
                ),
                if (opciones.isNotEmpty) const SizedBox(width: 6),
                ...opciones,
                const SizedBox(width: 12),
              ],
              Expanded(
                child: Center(
                  child: ConstrainedBox(
                    constraints: const BoxConstraints(maxWidth: 560),
                    child: CompositedTransformTarget(
                      link: _searchLayerLink,
                      child: TapRegion(
                        groupId: 'search_dropdown',
                        child: SizedBox(
                          key: _searchFieldKey,
                          height: 44,
                          child: TextField(
                            key: const Key('global-search'),
                            controller: _searchController,
                            focusNode: _searchFocusNode,
                            textInputAction: TextInputAction.search,
                            onTap: () {
                              if (!_suggestionsVisible) {
                                _showSuggestionsOverlay();
                                unawaited(
                                  _loadSuggestions(_searchController.text),
                                );
                              }
                            },
                            onChanged: (value) {
                              final hasText = value.isNotEmpty;
                              final shouldClearBanner =
                                  value.trim().isEmpty &&
                                  _linkBannerMessage != null;
                              if (hasText != _hasSearchText ||
                                  shouldClearBanner) {
                                setState(() {
                                  _hasSearchText = hasText;
                                  if (shouldClearBanner) {
                                    _linkBannerMessage = null;
                                  }
                                });
                              }

                              _highlightedSuggestionIdx = -1;
                              _suggestionDebounce?.cancel();
                              if (_looksLikeLink(value)) {
                                _hideSuggestionsOverlay();
                                return;
                              }
                              _showSuggestionsOverlay();
                              _suggestionDebounce = Timer(
                                const Duration(milliseconds: 180),
                                () {
                                  if (mounted && _searchFocusNode.hasFocus) {
                                    unawaited(_loadSuggestions(value));
                                  }
                                },
                              );
                            },
                            onSubmitted: (v) => _onSearchSubmitted(v, strings),
                            style: const TextStyle(fontSize: 13.5),
                            decoration: InputDecoration(
                              hintText: (compact
                                  ? strings.searchBarHintCompact
                                  : widget.appState.apple.activa
                                  ? 'Busca canciones, artistas o álbumes en Apple Music...'
                                  : strings.searchBarHint),
                              filled: true,
                              fillColor: AppColors.card,
                              prefixIcon: const Icon(
                                SonaIcons.search,
                                size: 17,
                                color: AppColors.iconMuted,
                              ),
                              suffixIcon: resolving
                                  ? const Padding(
                                      padding: EdgeInsets.all(12),
                                      child: BeatIndicator.compact(size: 16),
                                    )
                                  : _searchController.text.isNotEmpty
                                  ? IconButton(
                                      tooltip: strings.clear,
                                      onPressed: () {
                                        _searchController.clear();
                                        _linkBannerTimer?.cancel();
                                        setState(() {
                                          _hasSearchText = false;
                                          _linkBannerMessage = null;
                                        });
                                        if (_searchFocusNode.hasFocus) {
                                          unawaited(_loadSuggestions(''));
                                        }
                                      },
                                      icon: const Icon(
                                        SonaIcons.close,
                                        size: 16,
                                        color: AppColors.iconMuted,
                                      ),
                                    )
                                  : (compact
                                        ? null
                                        : Padding(
                                            padding: const EdgeInsets.only(
                                              right: 12,
                                            ),
                                            child: Center(
                                              widthFactor: 1.0,
                                              child: Container(
                                                padding:
                                                    const EdgeInsets.symmetric(
                                                      horizontal: 6,
                                                      vertical: 2,
                                                    ),
                                                decoration: BoxDecoration(
                                                  borderRadius:
                                                      BorderRadius.circular(5),
                                                  border: Border.all(
                                                    color: AppColors.border,
                                                  ),
                                                ),
                                                child: const Text(
                                                  'Ctrl K',
                                                  style: TextStyle(
                                                    fontFamily: 'monospace',
                                                    fontSize: 11,
                                                    color: AppColors.textDim,
                                                  ),
                                                ),
                                              ),
                                            ),
                                          )),
                              contentPadding: const EdgeInsets.symmetric(
                                horizontal: 14,
                                vertical: 0,
                              ),
                              border: OutlineInputBorder(
                                borderRadius: BorderRadius.circular(999),
                                borderSide: const BorderSide(
                                  color: AppColors.border,
                                ),
                              ),
                              enabledBorder: OutlineInputBorder(
                                borderRadius: BorderRadius.circular(999),
                                borderSide: const BorderSide(
                                  color: AppColors.border,
                                ),
                              ),
                              focusedBorder: OutlineInputBorder(
                                borderRadius: BorderRadius.circular(999),
                                borderSide: const BorderSide(
                                  color: AppColors.borderHover,
                                  width: 1.2,
                                ),
                              ),
                            ),
                          ),
                        ),
                      ),
                    ),
                  ),
                ),
              ),
              if (!compact) ...[
                const SizedBox(width: 12),
                _TopCircleIconBtn(
                  icon: SonaIcons.refresh,
                  tooltip: strings.refresh,
                  onPressed: _refreshActiveTab,
                ),
              ],
              SizedBox(width: compact ? 6 : 8),
              CompositedTransformTarget(
                link: _accountLink,
                child: Semantics(
                  container: true,
                  label: '${strings.switchAccount}: $profileLabel',
                  button: true,
                  onTap: () {
                    _hideSuggestionsOverlay();
                    unawaited(showAccountSwitcher(context, settings, strings));
                  },
                  child: ExcludeSemantics(
                    child: InkWell(
                      key: const ValueKey('profile-account-switcher'),
                      onTap: () {
                        _hideSuggestionsOverlay();
                        unawaited(
                          showAccountSwitcher(context, settings, strings),
                        );
                      },
                      borderRadius: BorderRadius.circular(999),
                      child: Container(
                        padding: EdgeInsets.fromLTRB(4, 4, compact ? 4 : 12, 4),
                        decoration: BoxDecoration(
                          color: Colors.black.withValues(alpha: 0.35),
                          borderRadius: BorderRadius.circular(999),
                          border: Border.all(color: AppColors.border),
                        ),
                        child: Row(
                          mainAxisSize: MainAxisSize.min,
                          children: [
                            ProfileAvatar(
                              source: effectiveAvatar,
                              initials: initials,
                              size: 30,
                            ),
                            if (!compact) ...[
                              const SizedBox(width: 8),
                              ConstrainedBox(
                                constraints: const BoxConstraints(
                                  maxWidth: 160,
                                ),
                                child: Text(
                                  profileLabel,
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
                          ],
                        ),
                      ),
                    ),
                  ),
                ),
              ),
            ],
          ),
          if (_linkBannerMessage != null) ...[
            const SizedBox(height: 8),
            Center(
              child: Row(
                mainAxisSize: MainAxisSize.min,
                children: [
                  StatusPill(
                    label: _linkBannerMessage!,
                    color: _linkBannerError ? AppColors.danger : palette.accent,
                    filled: true,
                  ),
                  const SizedBox(width: 6),
                  InkWell(
                    onTap: () {
                      _linkBannerTimer?.cancel();
                      setState(() => _linkBannerMessage = null);
                    },
                    child: const Icon(
                      SonaIcons.close,
                      size: 14,
                      color: AppColors.textDim,
                    ),
                  ),
                ],
              ),
            ),
          ],
        ],
      ),
    );
  }
}

final class _TopCircleIconBtn extends StatefulWidget {
  const _TopCircleIconBtn({
    required this.icon,
    required this.tooltip,
    this.onPressed,
  });

  final IconData icon;
  final String tooltip;
  final VoidCallback? onPressed;

  @override
  State<_TopCircleIconBtn> createState() => _TopCircleIconBtnState();
}

final class _TopCircleIconBtnState extends State<_TopCircleIconBtn> {
  bool _hovered = false;

  @override
  Widget build(BuildContext context) {
    final enabled = widget.onPressed != null;
    return Semantics(
      container: true,
      button: true,
      enabled: enabled,
      child: Tooltip(
        message: widget.tooltip,
        child: MouseRegion(
          onEnter: (_) => setState(() => _hovered = true),
          onExit: (_) => setState(() => _hovered = false),
          child: InkWell(
            onTap: widget.onPressed,
            borderRadius: BorderRadius.circular(999),
            child: AnimatedContainer(
              duration: const Duration(milliseconds: 120),
              width: 38,
              height: 38,
              decoration: BoxDecoration(
                shape: BoxShape.circle,
                color: enabled && _hovered
                    ? Colors.white.withValues(alpha: 0.09)
                    : Colors.transparent,
              ),
              child: Icon(
                widget.icon,
                size: 18,
                color: enabled
                    ? (_hovered ? AppColors.iconHover : AppColors.iconMuted)
                    : AppColors.textDim.withValues(alpha: 0.4),
              ),
            ),
          ),
        ),
      ),
    );
  }
}

final class _FloatingPanel extends StatelessWidget {
  const _FloatingPanel({
    super.key,
    required this.child,
    this.width,
    this.color = AppColors.panel,
  });

  final Widget child;
  final double? width;
  final Color color;

  @override
  Widget build(BuildContext context) {
    return Container(
      width: width,
      decoration: BoxDecoration(
        color: color,
        borderRadius: BorderRadius.circular(12),
        border: Border.all(color: AppColors.border, width: 1),
      ),
      clipBehavior: Clip.antiAlias,
      child: child,
    );
  }
}

final class _DesktopSidebar extends StatelessWidget {
  const _DesktopSidebar({
    super.key,
    required this.appState,
    required this.strings,
    required this.selected,
    required this.expanded,
    required this.accentColor,
    required this.onToggleExpand,
    required this.onSelect,
    required this.onOpenPlaylist,
    required this.onCreatePlaylist,
  });

  final AppState appState;
  final AppStrings strings;
  final _NavTab selected;
  final bool expanded;
  final Color accentColor;
  final VoidCallback onToggleExpand;
  final ValueChanged<_NavTab> onSelect;
  final ValueChanged<LibraryPlaylist> onOpenPlaylist;
  final VoidCallback onCreatePlaylist;

  @override
  Widget build(BuildContext context) {
    return LayoutBuilder(
      builder: (context, constraints) {
        final showExpanded = expanded && constraints.maxWidth >= 190;
        return SelectionRail(child: _buildBody(context, showExpanded));
      },
    );
  }

  Widget _buildBody(BuildContext context, bool showExpanded) {
    final lib = appState.library;
    final auth = appState.settings.authStatus;
    final activePlaylistId = selected == _NavTab.playlist
        ? lib.activePlaylist?.browseId
        : null;
    final toggle = Tooltip(
      message: strings.toggleSidebarTooltip,
      child: InkWell(
        onTap: onToggleExpand,
        borderRadius: BorderRadius.circular(999),
        child: const SizedBox(
          width: 36,
          height: 36,
          child: Icon(
            SonaIcons.sidebarToggle,
            size: 19,
            color: AppColors.textPrimary,
          ),
        ),
      ),
    );
    const mark = SonaLogoMark(size: 28, color: AppColors.textPrimary);

    return Padding(
      padding: EdgeInsets.fromLTRB(
        showExpanded ? 12 : 10,
        14,
        showExpanded ? 12 : 10,
        12,
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Padding(
            padding: EdgeInsets.fromLTRB(showExpanded ? 2 : 0, 0, 0, 14),
            child: showExpanded
                ? Row(
                    children: [
                      toggle,
                      const SizedBox(width: 10),
                      mark,
                      const SizedBox(width: 10),
                      Flexible(
                        child: Text(
                          strings.brandName,
                          maxLines: 1,
                          overflow: TextOverflow.ellipsis,
                          style: const TextStyle(
                            fontFamily: AppTheme.fontFamily,
                            fontSize: 18,
                            fontWeight: FontWeight.w700,
                            letterSpacing: -0.45,
                            color: AppColors.textPrimary,
                          ),
                        ),
                      ),
                    ],
                  )
                : Column(children: [toggle, const SizedBox(height: 6), mark]),
          ),

          _SidebarNavItem(
            icon: SonaIcons.home,
            activeIcon: SonaIcons.homeActive,
            label: strings.navHome,
            selected: selected == _NavTab.home,
            expanded: showExpanded,
            accentColor: accentColor,
            onTap: () => onSelect(_NavTab.home),
          ),
          const SizedBox(height: 2),
          _SidebarNavItem(
            icon: SonaIcons.explore,
            activeIcon: SonaIcons.exploreActive,
            label: strings.navExplore,
            selected: selected == _NavTab.explore,
            expanded: showExpanded,
            accentColor: accentColor,
            onTap: () => onSelect(_NavTab.explore),
          ),
          const SizedBox(height: 2),
          _SidebarNavItem(
            icon: SonaIcons.library,
            activeIcon: SonaIcons.libraryActive,
            label: strings.navLibrary,
            selected: selected == _NavTab.library,
            expanded: showExpanded,
            accentColor: accentColor,
            onTap: () => onSelect(_NavTab.library),
          ),

          const Padding(
            padding: EdgeInsets.symmetric(vertical: 8),
            child: Divider(height: 1, color: AppColors.border),
          ),

          // Core Sona utility tabs
          _SidebarNavItem(
            icon: SonaIcons.downloads,
            activeIcon: SonaIcons.downloadsActive,
            label: strings.navDownloads,
            selected: selected == _NavTab.downloads,
            expanded: showExpanded,
            accentColor: accentColor,
            onTap: () => onSelect(_NavTab.downloads),
          ),
          const SizedBox(height: 2),
          _SidebarNavItem(
            icon: SonaIcons.analytics,
            activeIcon: SonaIcons.analyticsActive,
            label: strings.navAnalytics,
            selected: selected == _NavTab.analytics,
            expanded: showExpanded,
            accentColor: accentColor,
            onTap: () => onSelect(_NavTab.analytics),
          ),
          const SizedBox(height: 2),
          _SidebarNavItem(
            icon: SonaIcons.settings,
            activeIcon: SonaIcons.settingsActive,
            label: strings.navSettings,
            selected: selected == _NavTab.settings,
            expanded: showExpanded,
            accentColor: accentColor,
            onTap: () => onSelect(_NavTab.settings),
          ),

          if (showExpanded) ...[
            const Padding(
              padding: EdgeInsets.symmetric(vertical: 10),
              child: Divider(height: 1, color: AppColors.border),
            ),

            // "+ New playlist" pill button
            InkWell(
              onTap: onCreatePlaylist,
              borderRadius: BorderRadius.circular(999),
              child: Container(
                height: 36,
                padding: const EdgeInsets.symmetric(horizontal: 12),
                decoration: BoxDecoration(
                  color: AppColors.card,
                  borderRadius: BorderRadius.circular(999),
                  border: Border.all(color: AppColors.border),
                ),
                child: Row(
                  mainAxisAlignment: MainAxisAlignment.center,
                  children: [
                    const Icon(
                      SonaIcons.newPlaylist,
                      size: 16,
                      color: AppColors.textPrimary,
                    ),
                    const SizedBox(width: 7),
                    Flexible(
                      child: Text(
                        strings.newPlaylist,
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
            ),
            const SizedBox(height: 10),

            // Scrollable Live Playlists List (Liked Music -> user-pinned -> rest)
            Expanded(
              child:
                  !auth.isAuthenticated && lib.orderedSidebarPlaylists.isEmpty
                  ? Align(
                      alignment: Alignment.topLeft,
                      child: InkWell(
                        onTap: () => onSelect(_NavTab.settings),
                        borderRadius: BorderRadius.circular(8),
                        child: Padding(
                          padding: const EdgeInsets.symmetric(
                            horizontal: 8,
                            vertical: 8,
                          ),
                          child: Text(
                            strings.sidebarPlaylistsSignInHint,
                            style: const TextStyle(
                              fontSize: 12,
                              color: AppColors.textDim,
                            ),
                          ),
                        ),
                      ),
                    )
                  : lib.playlistsLoading && lib.orderedSidebarPlaylists.isEmpty
                  ? const Center(child: BeatIndicator.compact(size: 18))
                  : Builder(
                      builder: (context) {
                        final sidebarPlaylists = ytCollections(appState);
                        return TactileReorderList(
                          accentColor: accentColor,
                          onReorder: (from, to) {
                            if (sidebarPlaylists[from].isPinned ==
                                sidebarPlaylists[to].isPinned) {
                              appState.settings.reorderLibrary(
                                sidebarPlaylists
                                    .map((e) => e.playlistId)
                                    .toList(),
                                from,
                                to,
                              );
                            }
                          },
                          padding: EdgeInsets.zero,
                          itemCount: sidebarPlaylists.length,
                          itemBuilder: (context, index) {
                            final pl = sidebarPlaylists[index];
                            final isSelected = activePlaylistId == pl.browseId;
                            final displayTitle = pl.isLikedMusic
                                ? strings.likedMusicTitle
                                : strings.localizeItemTitle(pl.title);
                            final displaySub =
                                pl.isLikedMusic && pl.subtitle.isEmpty
                                ? strings.autoPlaylistSubtitle
                                : pl.subtitle;
                            final isLoadingPlay =
                                lib.loadingPlayPlaylistId == pl.playlistId;

                            return RailItem(
                              key: ValueKey(pl.playlistId),
                              active: isSelected,
                              child: TrackDestination(
                                app: appState,
                                accent: accentColor,
                                yt: pl,
                                child: _SidebarPlaylistTile(
                                  cover: appState.settings.playlistCover(
                                    pl.playlistId,
                                  ),
                                  showArtwork: appState
                                      .settings
                                      .showSidebarPlaylistArtwork,
                                  playlist: pl,
                                  title: displayTitle,
                                  subtitle: displaySub,
                                  isPinned: pl.isPinned,
                                  selected: isSelected,
                                  isLoadingPlay: isLoadingPlay,
                                  strings: strings,
                                  onTap: () => onOpenPlaylist(pl),
                                  onPlayDirect: () =>
                                      unawaited(lib.playPlaylistDirect(pl)),
                                  onSecondaryTapDown: (pos) =>
                                      _showSidebarPlaylistContextMenu(
                                        context,
                                        pos,
                                        pl,
                                      ),
                                ),
                              ),
                            );
                          },
                        );
                      },
                    ),
            ),
          ] else
            const Spacer(),
        ],
      ),
    );
  }

  Future<void> _showSidebarPlaylistContextMenu(
    BuildContext context,
    Offset globalPosition,
    LibraryPlaylist playlist,
  ) async {
    final overlay =
        Overlay.of(context).context.findRenderObject() as RenderBox?;
    if (overlay == null) return;
    final lib = appState.library;
    final isPinned = lib.isUserPinnedToSidebar(playlist.browseId);

    final scope = appState.settings.libraryScope;
    final action = await showMenu<_SidebarPlaylistAction>(
      context: context,
      color: AppColors.panel,
      constraints: const BoxConstraints(minWidth: 220, maxWidth: 320),
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.circular(10),
        side: const BorderSide(color: AppColors.borderHover),
      ),
      position: RelativeRect.fromRect(
        Rect.fromLTWH(globalPosition.dx, globalPosition.dy, 1, 1),
        Offset.zero & overlay.size,
      ),
      items: [
        PopupMenuItem<_SidebarPlaylistAction>(
          value: _SidebarPlaylistAction.play,
          height: 38,
          child: Row(
            children: [
              const Icon(
                SonaIcons.play,
                size: 16,
                color: AppColors.textPrimary,
              ),
              const SizedBox(width: 12),
              Flexible(
                child: Text(
                  strings.actionPlayNow,
                  maxLines: 1,
                  overflow: TextOverflow.ellipsis,
                  style: const TextStyle(
                    fontSize: 13,
                    color: AppColors.textPrimary,
                  ),
                ),
              ),
            ],
          ),
        ),
        PopupMenuItem<_SidebarPlaylistAction>(
          value: _SidebarPlaylistAction.addToQueue,
          height: 38,
          child: Row(
            children: [
              const Icon(
                SonaIcons.queue,
                size: 16,
                color: AppColors.textPrimary,
              ),
              const SizedBox(width: 12),
              Flexible(
                child: Text(
                  strings.actionAddToQueue,
                  maxLines: 1,
                  overflow: TextOverflow.ellipsis,
                  style: const TextStyle(
                    fontSize: 13,
                    color: AppColors.textPrimary,
                  ),
                ),
              ),
            ],
          ),
        ),
        PopupMenuItem<_SidebarPlaylistAction>(
          value: _SidebarPlaylistAction.togglePin,
          height: 38,
          child: Row(
            children: [
              Icon(
                isPinned ? SonaIcons.pin : SonaIcons.pinActive,
                size: 16,
                color: AppColors.textPrimary,
              ),
              const SizedBox(width: 12),
              Flexible(
                child: Text(
                  isPinned
                      ? strings.actionUnpinFromSidebar
                      : strings.actionPinToSidebar,
                  maxLines: 1,
                  overflow: TextOverflow.ellipsis,
                  style: const TextStyle(
                    fontSize: 13,
                    color: AppColors.textPrimary,
                  ),
                ),
              ),
            ],
          ),
        ),
        if (playlist.canManage) ...[
          PopupMenuItem(
            value: _SidebarPlaylistAction.edit,
            child: Text(strings.editPlaylist),
          ),
          PopupMenuItem(
            value: _SidebarPlaylistAction.delete,
            child: Text(
              strings.deletePlaylist,
              style: const TextStyle(color: AppColors.danger),
            ),
          ),
        ],
      ],
    );

    if (action == null ||
        !context.mounted ||
        scope != appState.settings.libraryScope) {
      return;
    }
    switch (action) {
      case _SidebarPlaylistAction.edit:
      case _SidebarPlaylistAction.delete:
        await managePlaylist(
          context,
          appState,
          strings,
          yt: playlist,
          delete: action == _SidebarPlaylistAction.delete,
        );
      case _SidebarPlaylistAction.play:
        unawaited(lib.playPlaylistDirect(playlist));
      case _SidebarPlaylistAction.addToQueue:
        unawaited(lib.playPlaylistDirect(playlist, enqueueOnly: true));
      case _SidebarPlaylistAction.togglePin:
        unawaited(lib.togglePinSidebarPlaylist(playlist));
    }
  }
}

enum _SidebarPlaylistAction { play, addToQueue, togglePin, edit, delete }

final class _SidebarPlaylistTile extends StatefulWidget {
  final String? cover;
  final bool showArtwork;
  const _SidebarPlaylistTile({
    required this.cover,
    required this.showArtwork,
    required this.playlist,
    required this.title,
    required this.subtitle,
    required this.isPinned,
    required this.selected,
    required this.isLoadingPlay,
    required this.strings,
    required this.onTap,
    required this.onPlayDirect,
    this.onSecondaryTapDown,
  });

  final LibraryPlaylist playlist;
  final String title;
  final String subtitle;
  final bool isPinned;
  final bool selected;
  final bool isLoadingPlay;
  final AppStrings strings;
  final VoidCallback onTap;
  final VoidCallback onPlayDirect;
  final void Function(Offset globalPosition)? onSecondaryTapDown;

  @override
  State<_SidebarPlaylistTile> createState() => _SidebarPlaylistTileState();
}

final class _SidebarPlaylistTileState extends State<_SidebarPlaylistTile> {
  bool _hovered = false;
  bool _playHovered = false;

  @override
  Widget build(BuildContext context) {
    final showPlayBtn = _hovered || widget.isLoadingPlay;

    return MouseRegion(
      cursor: SystemMouseCursors.click,
      onEnter: (_) => setState(() => _hovered = true),
      onExit: (_) => setState(() {
        _hovered = false;
        _playHovered = false;
      }),
      child: GestureDetector(
        onTap: widget.onTap,
        onSecondaryTapDown: widget.onSecondaryTapDown == null
            ? null
            : (d) => widget.onSecondaryTapDown!(d.globalPosition),
        child: AnimatedContainer(
          duration: const Duration(milliseconds: 130),
          padding: const EdgeInsets.fromLTRB(10, 7, 8, 7),
          decoration: BoxDecoration(
            color: widget.selected
                ? Colors.transparent
                : (_hovered ? AppColors.cardHover : Colors.transparent),
            borderRadius: BorderRadius.circular(8),
          ),
          child: Row(
            children: [
              if (widget.showArtwork) ...[
                TrackArtwork(
                  key: Key(
                    'sidebar_playlist_art_${widget.playlist.playlistId}',
                  ),
                  url:
                      widget.cover ??
                      pickBestThumbnailUrl(widget.playlist.thumbnails),
                  size: 36,
                  borderRadius: 6,
                  fallbackIcon: widget.playlist.isLikedMusic
                      ? SonaIcons.heartActive
                      : SonaIcons.playlist,
                ),
                const SizedBox(width: 10),
              ],
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      widget.title,
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                      style: const TextStyle(
                        fontSize: 13,
                        fontWeight: FontWeight.w600,
                        color: AppColors.textPrimary,
                      ),
                    ),
                    if (widget.subtitle.isNotEmpty || widget.isPinned) ...[
                      const SizedBox(height: 2),
                      Row(
                        children: [
                          if (widget.isPinned) ...[
                            const Icon(
                              SonaIcons.pinActive,
                              size: 12,
                              color: AppColors.textMuted,
                            ),
                            const SizedBox(width: 4),
                          ],
                          Expanded(
                            child: Text(
                              widget.subtitle,
                              maxLines: 1,
                              overflow: TextOverflow.ellipsis,
                              style: const TextStyle(
                                fontSize: 11.5,
                                color: AppColors.textMuted,
                              ),
                            ),
                          ),
                        ],
                      ),
                    ],
                  ],
                ),
              ),
              AnimatedOpacity(
                opacity: showPlayBtn ? 1.0 : 0.0,
                duration: const Duration(milliseconds: 140),
                curve: Curves.easeOut,
                child: IgnorePointer(
                  ignoring: !showPlayBtn,
                  child: Padding(
                    padding: const EdgeInsets.only(left: 6),
                    child: Tooltip(
                      message: widget.strings.tooltipPlayPlaylist,
                      child: MouseRegion(
                        cursor: SystemMouseCursors.click,
                        onEnter: (_) => setState(() => _playHovered = true),
                        onExit: (_) => setState(() => _playHovered = false),
                        child: GestureDetector(
                          behavior: HitTestBehavior.opaque,
                          onTap: widget.isLoadingPlay
                              ? null
                              : widget.onPlayDirect,
                          child: AnimatedContainer(
                            key: Key(
                              'sidebar_playlist_play_${widget.playlist.playlistId}',
                            ),
                            duration: const Duration(milliseconds: 110),
                            width: 30,
                            height: 30,
                            decoration: BoxDecoration(
                              shape: BoxShape.circle,
                              color: _playHovered
                                  ? const Color(0xFF353540)
                                  : const Color(0xFF26262E),
                            ),
                            child: Center(
                              child: widget.isLoadingPlay
                                  ? const BeatIndicator.compact(
                                      size: 14,
                                      color: Colors.white,
                                    )
                                  : const Icon(
                                      SonaIcons.play,
                                      size: 14,
                                      color: AppColors.textPrimary,
                                    ),
                            ),
                          ),
                        ),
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

final class _SidebarNavItem extends StatefulWidget {
  const _SidebarNavItem({
    required this.icon,
    required this.activeIcon,
    required this.label,
    required this.selected,
    required this.expanded,
    required this.accentColor,
    required this.onTap,
  });

  final IconData icon;
  final IconData activeIcon;
  final String label;
  final bool selected;
  final bool expanded;
  final Color accentColor;
  final VoidCallback onTap;

  @override
  State<_SidebarNavItem> createState() => _SidebarNavItemState();
}

final class _SidebarNavItemState extends State<_SidebarNavItem> {
  bool _hovered = false;

  @override
  Widget build(BuildContext context) {
    final child = MouseRegion(
      cursor: SystemMouseCursors.click,
      onEnter: (_) => setState(() => _hovered = true),
      onExit: (_) => setState(() => _hovered = false),
      child: GestureDetector(
        onTap: widget.onTap,
        child: AnimatedContainer(
          duration: const Duration(milliseconds: 140),
          padding: EdgeInsets.symmetric(
            horizontal: widget.expanded ? 12 : 0,
            vertical: 9,
          ),
          decoration: BoxDecoration(
            color: widget.selected
                ? Colors.transparent
                : (_hovered
                      ? Colors.white.withValues(alpha: 0.04)
                      : Colors.transparent),
            borderRadius: BorderRadius.circular(8),
          ),
          child: Row(
            mainAxisAlignment: widget.expanded
                ? MainAxisAlignment.start
                : MainAxisAlignment.center,
            children: [
              Icon(
                widget.selected ? widget.activeIcon : widget.icon,
                size: 19,
                color: widget.selected
                    ? AppColors.textPrimary
                    : (_hovered ? AppColors.iconHover : AppColors.iconMuted),
              ),
              if (widget.expanded) ...[
                const SizedBox(width: 14),
                Expanded(
                  child: Text(
                    widget.label,
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                    style: TextStyle(
                      fontSize: 13.5,
                      fontWeight: widget.selected
                          ? FontWeight.w600
                          : FontWeight.w500,
                      color: widget.selected || _hovered
                          ? AppColors.textPrimary
                          : AppColors.textMuted,
                    ),
                  ),
                ),
              ],
            ],
          ),
        ),
      ),
    );

    return RailItem(
      active: widget.selected,
      child: widget.expanded
          ? child
          : Tooltip(message: widget.label, child: child),
    );
  }
}

final class _DesktopPlayerBar extends StatelessWidget {
  const _DesktopPlayerBar({
    required this.appState,
    required this.strings,
    required this.palette,
    required this.queueOpen,
    required this.playerPageOpen,
    required this.onOpenNowPlaying,
    required this.onOpenLyrics,
    required this.onToggleQueue,
    required this.onCloseQueue,
    required this.onToggleMute,
    this.opciones = const [],
  });

  /// Luna: las opciones de Sona, mitad a cada lado de los controles, sobre la linea de tiempo.
  final List<Widget> opciones;
  final AppState appState;
  final AppStrings strings;
  final AppPaletteColors palette;
  final bool queueOpen;
  final bool playerPageOpen;
  final VoidCallback onOpenNowPlaying;
  final VoidCallback onOpenLyrics;
  final VoidCallback onToggleQueue;
  final VoidCallback onCloseQueue;
  final VoidCallback onToggleMute;

  @override
  Widget build(BuildContext context) {
    final pb = appState.playback.snapshot;
    final track = pb.track;
    final isPlaying = pb.phase == PlaybackPhase.playing;
    final isBusy =
        pb.phase == PlaybackPhase.resolving ||
        pb.phase == PlaybackPhase.buffering;

    final viewportWidth = MediaQuery.sizeOf(context).width;
    final isWideBar = viewportWidth >= 1120;
    final rightBtnGap = isWideBar ? 4.0 : 2.0;
    final hasActiveTrack = track != null || playerPageOpen;
    final isCenteredLayout = appState.settings.isCenteredPlayerBarLayout;
    final gusta =
        track != null && appState.library.ratingOf(track) == TrackRating.liked;

    Widget buildArtworkAndMeta({required double artSize}) {
      return Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          DragCover(
            data: track == null
                ? null
                : SonaTrackDragData(
                    appState.settings.libraryScope,
                    track: track,
                  ),
            child: InkWell(
              onTap: onOpenNowPlaying,
              borderRadius: BorderRadius.circular(6),
              child: TrackArtwork(
                url: track != null
                    ? pickBestThumbnailUrl(
                        track.thumbnails,
                        videoId: track.videoId,
                      )
                    : null,
                size: artSize,
                borderRadius: 6,
                keepPreviousOnChange: true,
              ),
            ),
          ),
          const SizedBox(width: 12),
          Flexible(
            child: InkWell(
              onTap: onOpenNowPlaying,
              borderRadius: BorderRadius.circular(6),
              child: Padding(
                padding: const EdgeInsets.symmetric(vertical: 4),
                child: Column(
                  mainAxisAlignment: MainAxisAlignment.center,
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      track?.title ?? strings.nothingPlaying,
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                      style: const TextStyle(
                        fontSize: 14,
                        fontWeight: FontWeight.w600,
                        color: AppColors.textPrimary,
                      ),
                    ),
                    const SizedBox(height: 3),
                    Text(
                      track != null
                          ? strings.localizeArtist(
                              track.artistLabel,
                              fallback: strings.playerIdleHint,
                            )
                          : strings.playerIdleHint,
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
            ),
          ),
          if (Escritorio.activo && track != null) ...[
            const SizedBox(width: 8),
            PlayerBarIconButton(
              key: const ValueKey('player-bar-like'),
              tooltip: gusta ? strings.actionUnlike : strings.actionLike,
              icon: gusta ? SonaIcons.heartActive : SonaIcons.heart,
              size: 34,
              iconSize: 18,
              active: gusta,
              showActiveDot: false,
              accentColor: palette.accent,
              onPressed: () => appState.library.toggleLike(track),
            ),
            PlayerBarIconButton(
              key: const ValueKey('player-bar-save'),
              tooltip: strings.actionSaveToPlaylist,
              icon: SonaIcons.addToPlaylist,
              size: 34,
              iconSize: 18,
              onPressed: () => showAddToPlaylistPicker(
                context: context,
                appState: appState,
                strings: strings,
                track: track,
              ),
            ),
          ],
        ],
      );
    }

    Widget buildShuffleButton({double size = 38, double iconSize = 18}) {
      return PlayerBarIconButton(
        tooltip: strings.tooltipShuffle,
        icon: appState.queue.shuffleEnabled
            ? SonaIcons.shuffleActive
            : SonaIcons.shuffle,
        size: size,
        iconSize: iconSize,
        active: appState.queue.shuffleEnabled,
        accentColor: palette.accent,
        onPressed: appState.queue.toggleShuffle,
      );
    }

    Widget buildRepeatButton({double size = 38, double iconSize = 18}) {
      return PlayerBarIconButton(
        tooltip: switch (appState.queue.repeatMode) {
          QueueRepeatMode.off => strings.tooltipRepeatOff,
          QueueRepeatMode.all => strings.tooltipRepeatAll,
          QueueRepeatMode.one => strings.tooltipRepeatOne,
        },
        icon: switch (appState.queue.repeatMode) {
          QueueRepeatMode.off => SonaIcons.repeat,
          QueueRepeatMode.all => SonaIcons.repeatActive,
          QueueRepeatMode.one => SonaIcons.repeatOne,
        },
        size: size,
        iconSize: iconSize,
        active: appState.queue.repeatMode != QueueRepeatMode.off,
        accentColor: palette.accent,
        onPressed: appState.queue.cycleRepeatMode,
      );
    }

    Widget buildTransportButtons() {
      final mainGap = isWideBar ? 14.0 : 10.0;
      final sideGap = isWideBar ? 10.0 : 6.0;
      return Row(
        key: const ValueKey('player-bar-center-controls'),
        mainAxisSize: MainAxisSize.min,
        mainAxisAlignment: MainAxisAlignment.center,
        children: [
          if (isCenteredLayout) ...[
            buildShuffleButton(size: 36, iconSize: 17),
            SizedBox(width: sideGap),
          ],
          PlayerBarIconButton(
            tooltip: strings.tooltipPrevious,
            icon: SonaIcons.previous,
            size: 40,
            iconSize: 19,
            color: AppColors.textPrimary,
            onPressed: appState.queue.previous,
          ),
          SizedBox(width: mainGap),
          PlayPauseHoverButton(
            tooltip: strings.tooltipPlayPause,
            isPlaying: isPlaying,
            isBusy: isBusy,
            onTap: appState.togglePlayPauseOrResumeLast,
          ),
          SizedBox(width: mainGap),
          PlayerBarIconButton(
            tooltip: strings.tooltipNext,
            icon: SonaIcons.next,
            size: 40,
            iconSize: 19,
            color: AppColors.textPrimary,
            onPressed: appState.queue.next,
          ),
          if (isCenteredLayout) ...[
            SizedBox(width: sideGap),
            buildRepeatButton(size: 36, iconSize: 17),
          ],
        ],
      );
    }

    Widget buildMoreButton() {
      return Builder(
        builder: (btnCtx) {
          return PlayerBarIconButton(
            tooltip: strings.actionMore,
            icon: SonaIcons.more,
            size: 34,
            height: 26,
            iconSize: 19,
            color: track != null
                ? AppColors.iconMuted
                : AppColors.textDim.withValues(alpha: 0.35),
            onPressed: track == null
                ? null
                : () {
                    final box = btnCtx.findRenderObject() as RenderBox?;
                    final pos = box != null
                        ? box.localToGlobal(Offset(box.size.width, 0))
                        : Offset.zero;
                    final curIdx = appState.queue.snapshot.currentIndex;
                    showTrackContextMenu(
                      context: btnCtx,
                      globalPosition: pos,
                      appState: appState,
                      strings: strings,
                      track: track,
                      queueIndex: curIdx >= 0 ? curIdx : null,
                      onCloseQueue: onCloseQueue,
                    );
                  },
          );
        },
      );
    }

    Widget buildRightUtilityControls() {
      return Row(
        key: const ValueKey('player-bar-right-controls'),
        mainAxisSize: MainAxisSize.min,
        children: [
          if (!playerPageOpen) ...[
            PlayerBarIconButton(
              tooltip: strings.tooltipQueue,
              icon: queueOpen ? SonaIcons.queueActive : SonaIcons.queue,
              size: 38,
              iconSize: 18,
              active: queueOpen,
              accentColor: palette.accent,
              onPressed: onToggleQueue,
            ),
            SizedBox(width: rightBtnGap),
          ],
          if (isCenteredLayout) ...[
            PlayerBarIconButton(
              key: const ValueKey('player-bar-lyrics-btn'),
              tooltip: strings.lyricsTab,
              icon: SonaIcons.lyrics,
              size: 38,
              iconSize: 18,
              accentColor: palette.accent,
              onPressed: onOpenLyrics,
            ),
            SizedBox(width: rightBtnGap),
          ],
          PlayerBarIconButton(
            tooltip: strings.tooltipMute,
            icon: pb.volume <= 0.001
                ? SonaIcons.volumeMuted
                : (pb.volume < 0.5
                      ? SonaIcons.volumeLow
                      : SonaIcons.volumeHigh),
            size: 38,
            iconSize: 18,
            active: pb.volume <= 0.001,
            accentColor: palette.accent,
            onPressed: onToggleMute,
          ),
          VolumeRail(
            volume: pb.volume.clamp(0.0, 1.0),
            width: isWideBar ? 124 : 88,
            maxStretch: 8,
            accentColor: palette.accent,
            onChanged: appState.playback.setVolume,
          ),
          if (!isCenteredLayout) ...[
            SizedBox(width: rightBtnGap),
            buildRepeatButton(),
            SizedBox(width: rightBtnGap),
            buildShuffleButton(),
          ],
          SizedBox(width: rightBtnGap),
          PlayerBarIconButton(
            tooltip: playerPageOpen ? strings.close : strings.tooltipExpand,
            icon: playerPageOpen ? SonaIcons.collapseDown : SonaIcons.expandUp,
            size: 38,
            iconSize: 19,
            active: playerPageOpen,
            showActiveDot: false,
            accentColor: palette.accent,
            onPressed: onOpenNowPlaying,
          ),
        ],
      );
    }

    final barBody = Container(
      key: ValueKey(
        isCenteredLayout
            ? 'player-bar-layout-mode-centered'
            : 'player-bar-layout-mode-youtubeMusic',
      ),
      height: _AppShellState._barHeight,
      color: Escritorio.activo ? Colors.transparent : AppColors.bg,
      padding: const EdgeInsets.symmetric(horizontal: 20),
      child: LayoutBuilder(
        builder: (context, constraints) {
          final innerW = constraints.maxWidth;
          // Reserve symmetrical left/right wing space large enough for the
          // widest right-utility bar so the center controls stay pinned at the
          // exact horizontal midpoint regardless of layout mode, Now Playing
          // expansion, or fullscreen viewport width.
          final minWingWidth = isWideBar ? 344.0 : 300.0;
          final availableCenter = innerW - (minWingWidth * 2);
          final centerWidth = availableCenter.clamp(240.0, 650.0);
          final balanceMoreInset = centerWidth >= 340.0;

          return Row(
            children: [
              Expanded(
                child: Align(
                  alignment: Alignment.centerLeft,
                  child: Padding(
                    padding: const EdgeInsets.only(right: 12),
                    child: buildArtworkAndMeta(artSize: 56),
                  ),
                ),
              ),
              SizedBox(
                width: centerWidth,
                child: Column(
                  mainAxisAlignment: MainAxisAlignment.center,
                  children: [
                    Padding(
                      padding: const EdgeInsets.only(top: 4),
                      child: opciones.isEmpty
                          ? buildTransportButtons()
                          : Row(
                              mainAxisAlignment: MainAxisAlignment.spaceBetween,
                              children: [
                                Row(
                                  mainAxisSize: MainAxisSize.min,
                                  children: opciones.sublist(
                                    0,
                                    opciones.length ~/ 2,
                                  ),
                                ),
                                buildTransportButtons(),
                                Row(
                                  mainAxisSize: MainAxisSize.min,
                                  children: opciones.sublist(
                                    opciones.length ~/ 2,
                                  ),
                                ),
                              ],
                            ),
                    ),
                    const SizedBox(height: 6),
                    Row(
                      crossAxisAlignment: CrossAxisAlignment.center,
                      children: [
                        if (balanceMoreInset) const SizedBox(width: 38),
                        Expanded(
                          child: ListenableBuilder(
                            listenable: appState.playback,
                            builder: (_, _) => InteractiveSeekBar(
                              position: appState.playback.snapshot.position,
                              duration: pb.duration,
                              buffered:
                                  appState.playback.snapshot.bufferedPosition,
                              accentColor: palette.accent,
                              compact: true,
                              enabled: track != null,
                              onSeek: appState.playback.seek,
                            ),
                          ),
                        ),
                        const SizedBox(width: 4),
                        buildMoreButton(),
                      ],
                    ),
                  ],
                ),
              ),
              Expanded(
                child: Align(
                  alignment: Alignment.centerRight,
                  child: Padding(
                    padding: const EdgeInsets.only(left: 12),
                    child: FittedBox(
                      fit: BoxFit.scaleDown,
                      alignment: Alignment.centerRight,
                      child: buildRightUtilityControls(),
                    ),
                  ),
                ),
              ),
            ],
          );
        },
      ),
    );

    return MouseRegion(
      cursor: hasActiveTrack
          ? SystemMouseCursors.click
          : SystemMouseCursors.basic,
      child: GestureDetector(
        key: const ValueKey('ytm-desktop-player-bar-tap'),
        behavior: HitTestBehavior.opaque,
        onTap: hasActiveTrack ? onOpenNowPlaying : null,
        child: barBody,
      ),
    );
  }
}

final class _MobileMiniPlayer extends StatelessWidget {
  const _MobileMiniPlayer({
    required this.appState,
    required this.strings,
    required this.accentColor,
    required this.onTap,
    required this.onOpenQueue,
  });

  final AppState appState;
  final AppStrings strings;
  final Color accentColor;
  final VoidCallback onTap;
  final VoidCallback onOpenQueue;

  @override
  Widget build(BuildContext context) {
    final pb = appState.playback.snapshot;
    final track = pb.track;
    final isPlaying = pb.phase == PlaybackPhase.playing;
    final totalMs = pb.duration.inMilliseconds;

    return Padding(
      padding: const EdgeInsets.fromLTRB(8, 4, 8, 6),
      child: Material(
        color: AppColors.panel,
        borderRadius: BorderRadius.circular(12),
        clipBehavior: Clip.antiAlias,
        child: InkWell(
          onTap: onTap,
          child: Container(
            decoration: BoxDecoration(
              borderRadius: BorderRadius.circular(12),
              border: Border.all(color: AppColors.border),
            ),
            child: Column(
              mainAxisSize: MainAxisSize.min,
              children: [
                ListenableBuilder(
                  listenable: appState.playback,
                  builder: (_, _) => LinearProgressIndicator(
                    value: totalMs > 0
                        ? (appState.playback.snapshot.position.inMilliseconds /
                                  totalMs)
                              .clamp(0.0, 1.0)
                        : 0.0,
                    minHeight: 2.5,
                    backgroundColor: AppColors.border,
                    valueColor: AlwaysStoppedAnimation<Color>(accentColor),
                  ),
                ),
                Padding(
                  padding: const EdgeInsets.fromLTRB(10, 8, 6, 8),
                  child: Row(
                    children: [
                      DragCover(
                        size: 40,
                        onLift: () => Scaffold.maybeOf(context)?.openDrawer(),
                        data: track == null
                            ? null
                            : SonaTrackDragData(
                                appState.settings.libraryScope,
                                track: track,
                              ),
                        child: TrackArtwork(
                          url: track != null
                              ? pickBestThumbnailUrl(
                                  track.thumbnails,
                                  videoId: track.videoId,
                                )
                              : null,
                          size: 40,
                          borderRadius: 6,
                        ),
                      ),
                      const SizedBox(width: 10),
                      Expanded(
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          mainAxisSize: MainAxisSize.min,
                          children: [
                            Text(
                              track?.title ?? strings.nothingPlaying,
                              maxLines: 1,
                              overflow: TextOverflow.ellipsis,
                              style: const TextStyle(
                                fontSize: 13,
                                fontWeight: FontWeight.w600,
                                color: AppColors.textPrimary,
                              ),
                            ),
                            Text(
                              track != null
                                  ? strings.localizeArtist(
                                      track.artistLabel,
                                      fallback: strings.playerIdleHint,
                                    )
                                  : strings.playerIdleHint,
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
                      IconButton(
                        tooltip: strings.tooltipQueue,
                        onPressed: onOpenQueue,
                        visualDensity: VisualDensity.compact,
                        icon: const Icon(
                          SonaIcons.queue,
                          size: 19,
                          color: AppColors.iconMuted,
                        ),
                      ),
                      IconButton(
                        tooltip: strings.tooltipPlayPause,
                        onPressed: appState.togglePlayPauseOrResumeLast,
                        visualDensity: VisualDensity.compact,
                        icon: Icon(
                          isPlaying ? SonaIcons.pause : SonaIcons.play,
                          size: 20,
                          color: AppColors.textPrimary,
                        ),
                      ),
                    ],
                  ),
                ),
              ],
            ),
          ),
        ),
      ),
    );
  }
}

/// GPU-composited opacity driver for the zero-bounce Now Playing glide (`0.0..0.65 -> 0.0..1.0`).
final class _GlideFadeAnimation extends Animation<double>
    with AnimationWithParentMixin<double> {
  _GlideFadeAnimation(this.parent);

  @override
  final Animation<double> parent;

  @override
  double get value => (parent.value / 0.65).clamp(0.0, 1.0);
}

final class _SearchSuggestionRow extends StatefulWidget {
  const _SearchSuggestionRow({
    required this.item,
    required this.strings,
    required this.highlighted,
    required this.accentColor,
    required this.onTap,
    this.onDeleteHistory,
  });

  final SearchSuggestionItem item;
  final AppStrings strings;
  final bool highlighted;
  final Color accentColor;
  final VoidCallback onTap;
  final VoidCallback? onDeleteHistory;

  @override
  State<_SearchSuggestionRow> createState() => _SearchSuggestionRowState();
}

final class _SearchSuggestionRowState extends State<_SearchSuggestionRow> {
  bool _hovered = false;

  @override
  Widget build(BuildContext context) {
    final item = widget.item;
    final entity = item.entity;
    final active = _hovered || widget.highlighted;

    return MouseRegion(
      cursor: SystemMouseCursors.click,
      onEnter: (_) => setState(() => _hovered = true),
      onExit: (_) => setState(() => _hovered = false),
      child: InkWell(
        onTap: widget.onTap,
        child: Container(
          padding: EdgeInsets.symmetric(
            horizontal: 14,
            vertical: entity != null ? 8 : 9,
          ),
          color: active
              ? Colors.white.withValues(alpha: 0.07)
              : Colors.transparent,
          child: entity != null
              ? _buildEntityRow(entity)
              : _buildQueryRow(item),
        ),
      ),
    );
  }

  Widget _buildQueryRow(SearchSuggestionItem item) {
    final runs = item.runs;
    final hasRuns = runs.isNotEmpty;
    return Row(
      children: [
        Icon(
          item.isHistory ? SonaIcons.history : SonaIcons.search,
          size: 16,
          color: widget.highlighted ? widget.accentColor : AppColors.iconMuted,
        ),
        const SizedBox(width: 12),
        Expanded(
          child: hasRuns
              ? RichText(
                  maxLines: 1,
                  overflow: TextOverflow.ellipsis,
                  text: TextSpan(
                    style: const TextStyle(
                      fontSize: 13.5,
                      color: AppColors.textPrimary,
                    ),
                    children: [
                      for (final run in runs)
                        TextSpan(
                          text: run.text,
                          style: TextStyle(
                            fontWeight: run.bold
                                ? FontWeight.w700
                                : FontWeight.w400,
                            color: run.bold
                                ? AppColors.textPrimary
                                : AppColors.textMuted,
                          ),
                        ),
                    ],
                  ),
                )
              : Text(
                  item.query,
                  maxLines: 1,
                  overflow: TextOverflow.ellipsis,
                  style: const TextStyle(
                    fontSize: 13.5,
                    color: AppColors.textPrimary,
                  ),
                ),
        ),
        if (widget.onDeleteHistory != null)
          Tooltip(
            message: widget.strings.removeFromHistoryTooltip,
            child: InkWell(
              onTap: widget.onDeleteHistory,
              borderRadius: BorderRadius.circular(999),
              child: const Padding(
                padding: EdgeInsets.all(4),
                child: Icon(
                  SonaIcons.close,
                  size: 14,
                  color: AppColors.textDim,
                ),
              ),
            ),
          ),
      ],
    );
  }

  Widget _buildEntityRow(FeedItem entity) {
    String title;
    String subtitle;
    String? thumbUrl;
    bool isArtist = false;
    bool isVideo = false;
    switch (entity) {
      case FeedTrack(:final track):
        title = track.title;
        subtitle = track.subtitle?.isNotEmpty == true
            ? track.subtitle!
            : widget.strings.localizeArtist(track.artistLabel);
        thumbUrl = pickBestThumbnailUrl(
          track.thumbnails,
          videoId: track.videoId,
        );
        isVideo = track.isWidescreenVideo;
      case FeedArtist(:final name, :final thumbnails, subtitle: final sub):
        title = name;
        subtitle = sub?.isNotEmpty == true
            ? sub!
            : widget.strings.searchFilterArtists;
        thumbUrl = pickBestThumbnailUrl(thumbnails);
        isArtist = true;
      case FeedAlbum(:final album, :final thumbnails, subtitle: final sub):
        title = album.name;
        subtitle = sub?.isNotEmpty == true
            ? sub!
            : widget.strings.searchFilterAlbums;
        thumbUrl = pickBestThumbnailUrl(thumbnails);
      case FeedPlaylist(
        title: final plTitle,
        :final thumbnails,
        subtitle: final sub,
      ):
        title = plTitle;
        subtitle = sub?.isNotEmpty == true
            ? sub!
            : widget.strings.searchFilterPlaylists;
        thumbUrl = pickBestThumbnailUrl(thumbnails);
    }

    final Widget artwork;
    if (isArtist) {
      artwork = ClipOval(
        child: TrackArtwork(
          url: thumbUrl,
          size: 38,
          borderRadius: 0,
          fallbackIcon: SonaIcons.artist,
        ),
      );
    } else if (isVideo) {
      artwork = TrackArtwork(
        url: thumbUrl,
        size: 36,
        width: 64,
        borderRadius: 5,
        fallbackIcon: SonaIcons.videoMode,
      );
    } else {
      artwork = TrackArtwork(url: thumbUrl, size: 38, borderRadius: 6);
    }

    return Row(
      children: [
        artwork,
        const SizedBox(width: 12),
        Expanded(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(
                title,
                maxLines: 1,
                overflow: TextOverflow.ellipsis,
                style: const TextStyle(
                  fontSize: 13.5,
                  fontWeight: FontWeight.w600,
                  color: AppColors.textPrimary,
                ),
              ),
              if (subtitle.isNotEmpty) ...[
                const SizedBox(height: 1),
                Text(
                  subtitle,
                  maxLines: 1,
                  overflow: TextOverflow.ellipsis,
                  style: const TextStyle(
                    fontSize: 12,
                    color: AppColors.textMuted,
                  ),
                ),
              ],
            ],
          ),
        ),
      ],
    );
  }
}
