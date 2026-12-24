/// Live YouTube Music global search, continuation paging, live autocomplete suggestions,
/// and YouTube-synced search history state (`CONTRACTS.md` §6.11).
///
/// Ownership: `lib/state/`. Foundation-only reactivity (`ChangeNotifier`).
library;

import 'dart:async';

import 'package:flutter/foundation.dart';
import 'package:ytmusic_client/core/config/settings_store.dart';
import 'package:ytmusic_client/core/innertube/search_adapter.dart';
import 'package:ytmusic_client/state/commands.dart';
import 'package:ytmusic_client/state/models/models.dart';

final class SearchState extends ChangeNotifier {
  final String Function()? _profilePrefix;
  SearchState({
    required this._searchAdapter,
    SettingsStore? settingsStore,
    this._profilePrefix,
  }) {
    _settingsStore = settingsStore;
  }

  static const int _maxLocalHistory = 15;
  String get _localHistoryKey =>
      '${_profilePrefix?.call() ?? ''}localSearchHistory';

  final SearchAdapter _searchAdapter;
  late final SettingsStore? _settingsStore;

  /// Luna: con otra cuenta puesta (Apple), lo que se busca y se sugiere sale de ella.
  Future<SearchResults> Function(String que, SearchFilter filtro)? ajena;
  List<SearchSuggestionItem> Function(String escrito)? sugerenciasAjenas;

  String _query = '';
  SearchFilter _activeFilter = SearchFilter.all;
  bool _isLoading = false;
  bool _isLoadingMore = false;
  AppFailure? _error;
  AppFailure? _loadMoreError;
  FeedItem? _topResult;
  List<FeedItem> _topResultSubItems = const [];
  List<SearchShelf> _shelves = const [];
  SearchSpellCorrection? _spellCorrection;
  String? _continuation;
  final List<String> _recentQueries = [];

  List<SearchSuggestionItem> _suggestions = const [];
  bool _suggestionsLoading = false;

  int _generation = 0;
  int _suggestionGeneration = 0;
  bool _disposed = false;

  String get query => _query;
  SearchFilter get activeFilter => _activeFilter;
  bool get isLoading => _isLoading;
  bool get isLoadingMore => _isLoadingMore;
  AppFailure? get error => _error;
  AppFailure? get loadMoreError => _loadMoreError;
  FeedItem? get topResult => _topResult;
  List<FeedItem> get topResultSubItems => _topResultSubItems;
  List<SearchShelf> get shelves => _shelves;
  SearchSpellCorrection? get spellCorrection => _spellCorrection;
  String? get continuation => _continuation;
  bool get hasMore => _continuation != null && _continuation!.isNotEmpty;
  List<String> get recentQueries => List<String>.unmodifiable(_recentQueries);
  List<SearchSuggestionItem> get suggestions => _suggestions;
  bool get suggestionsLoading => _suggestionsLoading;
  bool get hasResults =>
      _topResult != null ||
      _topResultSubItems.isNotEmpty ||
      _shelves.isNotEmpty;

  Future<void> restoreLocalHistory() async {
    final store = _settingsStore;
    if (store == null || _disposed) return;
    try {
      final key = _localHistoryKey;
      final generation = _historyGeneration;
      final stored = await store.readAll();
      if (_disposed ||
          key != _localHistoryKey ||
          generation != _historyGeneration) {
        return;
      }
      final raw = stored[key];
      if (raw is List) {
        _recentQueries
          ..clear()
          ..addAll(
            raw
                .map((e) => e.toString().trim())
                .where((s) => s.isNotEmpty)
                .take(_maxLocalHistory),
          );
        _notify();
      }
    } catch (_) {
      // Best-effort local history restore.
    }
  }

  /// Luna: la cancion que mas se parece, sin tocar lo que hay en la pantalla de busqueda.
  /// Con [soloSuya], si no la hay de ese artista devuelve null en lugar de lo mas parecido.
  Future<Track?> cancion(
    String titulo,
    String artista, {
    bool soloSuya = false,
    bool artistaPrimero = false,
    Duration? dura,
  }) async {
    Future<List<Track>> halla(SearchFilter filtro) async {
      final r = await _searchAdapter.search(
        artistaPrimero ? '$artista $titulo' : '$titulo $artista',
        filter: filtro,
      );
      return [
        if (r.topResult case final FeedTrack t) t.track,
        for (final s in r.shelves)
          for (final i in s.items)
            if (i is FeedTrack) i.track,
      ];
    }

    final canciones = await halla(SearchFilter.songs);
    final suya = laPedida(canciones, titulo, artista, otras: false, dura: dura);
    if (suya != null || artista.trim().isEmpty) {
      return suya ?? laPedida(canciones, titulo, artista);
    }
    // Hay canciones que YouTube solo da como video de su artista: eso antes que un cover.
    return laPedida(
          await halla(SearchFilter.videos),
          titulo,
          artista,
          otras: false,
          dura: dura,
        ) ??
        (soloSuya ? null : laPedida(canciones, titulo, artista));
  }

  /// Sin acentos, mayusculas ni signos: cada plataforma escribe distinto el mismo nombre.
  static String llano(String t) {
    const con = 'áàäâãåéèëêíìïîóòöôõúùüûñçÿ';
    const sin = 'aaaaaaeeeeiiiiooooouuuuncy';
    final b = StringBuffer();
    final suelto = t.toLowerCase().replaceAll(RegExp('[\u0300-\u036f]'), '');
    for (final c in suelto.split('')) {
      final i = con.indexOf(c);
      b.write(i < 0 ? c : sin[i]);
    }
    final limpio = b
        .toString()
        .replaceAll(RegExp(r'''[^\p{L}\p{N}]+''', unicode: true), ' ')
        .trim();
    return limpio.isEmpty ? t.trim().toLowerCase() : limpio;
  }

  /// «Banda MS de Sergio Lizárraga» y «Banda Sinaloense MS de Sergio Lizárraga» son los mismos.
  static bool mismoArtista(String a, String b) {
    final (x, y) = (llano(a), llano(b));
    if (x.isEmpty || y.isEmpty) return false;
    if (x.contains(y) || y.contains(x)) return true;
    final (p, q) = (x.split(' ').toSet(), y.split(' ').toSet());
    final (menos, mas) = p.length <= q.length ? (p, q) : (q, p);
    return menos.length >= 3 && mas.containsAll(menos);
  }

  /// Primero la de ese artista: un cover con el mismo nombre no es la cancion que se pidio.
  static Track? laPedida(
    List<Track> halladas,
    String titulo,
    String artista, {
    bool otras = true,
    Duration? dura,
  }) {
    // La misma grabacion dura lo mismo: en vivo, acortada o alargada va despues.
    if (dura != null && dura > Duration.zero) {
      bool cerca(Track t) => (t.duration - dura).inSeconds.abs() <= 4;
      halladas = [
        ...halladas.where(cerca),
        ...halladas.where((t) => !cerca(t)),
      ];
    }
    final nombre = llano(titulo);
    bool suya(Track t) => mismoArtista(t.artistLabel, artista);
    bool igual(Track t) => llano(t.title) == nombre;
    return halladas.where((t) => igual(t) && suya(t)).firstOrNull ??
        halladas
            .where((t) => suya(t) && llano(t.title).contains(nombre))
            .firstOrNull ??
        (otras
            ? halladas.where(igual).firstOrNull ?? halladas.firstOrNull
            : null);
  }

  /// Luna: el video musical de esta cancion, cuando YouTube no dice cual es su pareja (sin cuenta casi nunca lo dice).
  /// Las dos busquedas van juntas: el oficial no siempre sale en la primera.
  Future<List<Track>> videosDe(Track cancion) async {
    final que = '${cancion.title} ${cancion.artistLabel}';
    final r = await Future.wait([
      for (final q in [que, '$que official video'])
        _searchAdapter.search(q, filter: SearchFilter.videos),
    ]);
    return videosBuenos(cancion, [
      for (final uno in r) ...[
        if (uno.topResult case final FeedTrack t) t.track,
        for (final s in uno.shelves)
          for (final i in s.items)
            if (i is FeedTrack) i.track,
      ],
    ]);
  }

  /// Primero el videoclip oficial del artista (suele durar distinto que la cancion del album: Moon le da la vuelta);
  /// si no hay, uno que diga ser el oficial y dure casi lo mismo. Otro video de fondo seria peor que ninguno.
  static List<Track> videosBuenos(Track cancion, List<Track> videos) {
    String llano(String t) => t
        .toLowerCase()
        .replaceAll(RegExp(r'[(\[].*?[)\]]'), ' ')
        .replaceAll(RegExp(r'[^\p{L}\p{N}]+', unicode: true), ' ')
        .trim();
    final nombre = llano(cancion.title);
    final artista = llano(cancion.artists.firstOrNull?.name ?? '');
    if (nombre.isEmpty || artista.isEmpty) return const [];
    int lejos(Track v) => (v.duration - cancion.duration).inSeconds.abs();
    final otro = RegExp(
      r'lyric|letra|karaoke|cover|live|en vivo|audio|visuali[sz]er|remix|sub(titulad|\.| )|legendado|reaction|tour',
      caseSensitive: false,
    );
    final sanos = videos
        .where((v) => v.duration > Duration.zero && !otro.hasMatch(v.title))
        .toList();
    final oficiales = sanos.where((v) {
      final t = llano(v.title);
      return v.videoType == 'MUSIC_VIDEO_TYPE_OMV' &&
          v.artists.any((a) => llano(a.name) == artista) &&
          (t == nombre || t == '$artista $nombre') &&
          lejos(v) <= 120;
    });
    final dicen = sanos.where((v) {
      final t = ' ${llano(v.title)} ${llano(v.artistLabel)} ';
      return RegExp(r'offici?al', caseSensitive: false).hasMatch(v.title) &&
          t.contains(' $nombre ') &&
          t.contains(' $artista ') &&
          lejos(v) <= 15;
    }).toList()..sort((a, b) => lejos(a).compareTo(lejos(b)));
    final ya = <String>{};
    return [...oficiales, ...dicen].where((v) => ya.add(v.videoId)).toList();
  }

  Future<CommandResult> search(
    String query, {
    SearchFilter? filter,
    String? customParams,
  }) async {
    final trimmed = query.trim();
    final targetFilter = filter ?? _activeFilter;
    _activeFilter = targetFilter;

    if (trimmed.isEmpty) {
      clear();
      return const CommandSuccess<void>();
    }

    final gen = ++_generation;
    _query = trimmed;
    _isLoading = true;
    _isLoadingMore = false;
    _error = null;
    _loadMoreError = null;
    _continuation = null;
    _recordRecentQuery(trimmed);
    _prependHistorySuggestion(trimmed);
    _notify();

    try {
      final results = ajena != null
          ? await ajena!(trimmed, targetFilter)
          : await _searchAdapter.search(
              trimmed,
              filter: targetFilter,
              customParams: customParams,
            );
      if (gen != _generation || _disposed) {
        return const CommandSuccess<void>();
      }
      _topResult = results.topResult;
      _topResultSubItems = results.topResultSubItems;
      _shelves = results.shelves;
      _spellCorrection = results.spellCorrection;
      _continuation = results.continuation;
      _isLoading = false;
      _error = null;
      _notify();
      return CommandSuccess<SearchResults>(results);
    } catch (e) {
      if (gen != _generation || _disposed) {
        return const CommandSuccess<void>();
      }
      final failure = mapInnerTubeException(e);
      _isLoading = false;
      _error = failure;
      _notify();
      return CommandFailure(failure);
    }
  }

  /// Switches to a category tab from a `"All"` shelf's `Show all` button.
  Future<CommandResult> showAllForShelf(SearchShelf shelf) async {
    final targetFilter =
        shelf.showAllFilter ??
        SearchAdapter.inferFilterFromTitle(shelf.title) ??
        SearchFilter.songs;
    return search(
      _query,
      filter: targetFilter,
      customParams: shelf.showAllParams,
    );
  }

  Future<CommandResult> setFilter(SearchFilter filter) async {
    if (_activeFilter == filter && hasResults && !_isLoading) {
      return const CommandSuccess<void>();
    }
    _activeFilter = filter;
    if (_query.isEmpty) {
      _notify();
      return const CommandSuccess<void>();
    }
    return search(_query, filter: filter);
  }

  /// Loads the next continuation page for category and unfiltered search results.
  ///
  /// Deduplicates overlapping items returned across InnerTube pages, merges or
  /// appends shelves cleanly per active filter, and chains through empty
  /// intermediate pages (up to 3 hops) so clicks always produce visible results
  /// or clear exhausted continuation tokens.
  Future<CommandResult> loadMore() async {
    final initialToken = _continuation;
    if (_isLoading ||
        _isLoadingMore ||
        initialToken == null ||
        initialToken.isEmpty ||
        _query.isEmpty) {
      return const CommandSuccess<void>();
    }

    final gen = _generation;
    _isLoadingMore = true;
    _loadMoreError = null;
    _notify();

    try {
      const maxHops = 3;
      final seenTokens = <String>{};
      String? token = initialToken;
      var addedAny = false;
      SearchResults? lastPage;

      for (
        var hop = 0;
        hop < maxHops && token != null && token.isNotEmpty;
        hop++
      ) {
        if (!seenTokens.add(token)) {
          token = null;
          break;
        }
        final page = await _searchAdapter.fetchContinuation(
          token,
          query: _query,
          filter: _activeFilter,
        );
        if (gen != _generation || _disposed) {
          return const CommandSuccess<void>();
        }
        lastPage = page;
        final addedThisHop = _mergeContinuationPage(page);
        addedAny = addedAny || addedThisHop;

        final next = page.continuation?.trim();
        token = (next != null && next.isNotEmpty && !seenTokens.contains(next))
            ? next
            : null;
        if (addedThisHop) {
          break;
        }
      }

      // If no new unique items were found even after chaining, clear the token
      // so the button does not remain stuck on an exhausted continuation.
      _continuation = addedAny ? token : null;
      _isLoadingMore = false;
      _loadMoreError = null;
      _notify();
      return CommandSuccess<SearchResults>(
        lastPage ?? SearchResults(query: _query, filter: _activeFilter),
      );
    } catch (e) {
      if (gen != _generation || _disposed) {
        return const CommandSuccess<void>();
      }
      final failure = mapInnerTubeException(e);
      _isLoadingMore = false;
      _loadMoreError = failure;
      _notify();
      return CommandFailure(failure);
    }
  }

  static String _itemKey(FeedItem item) => switch (item) {
    FeedTrack(:final track) => 'track:${track.videoId}',
    FeedAlbum(:final browseId) => 'album:$browseId',
    FeedArtist(:final browseId) => 'artist:$browseId',
    FeedPlaylist(:final browseId) => 'playlist:$browseId',
  };

  bool _mergeContinuationPage(SearchResults page) {
    var addedCount = 0;

    if (page.topResultSubItems.isNotEmpty) {
      final existingKeys = <String>{
        if (_topResult != null) _itemKey(_topResult!),
        for (final item in _topResultSubItems) _itemKey(item),
      };
      final uniqueIncoming = <FeedItem>[];
      for (final item in page.topResultSubItems) {
        if (existingKeys.add(_itemKey(item))) {
          uniqueIncoming.add(item);
        }
      }
      if (uniqueIncoming.isNotEmpty) {
        _topResultSubItems = List<FeedItem>.unmodifiable([
          ..._topResultSubItems,
          ...uniqueIncoming,
        ]);
        addedCount += uniqueIncoming.length;
      }
    }

    if (page.shelves.isNotEmpty) {
      if (_activeFilter != SearchFilter.all) {
        final incoming = [for (final s in page.shelves) ...s.items];
        if (_shelves.isEmpty) {
          final seen = <String>{};
          final deduped = [
            for (final item in incoming)
              if (seen.add(_itemKey(item))) item,
          ];
          if (deduped.isNotEmpty) {
            final first = page.shelves.first;
            _shelves = List<SearchShelf>.unmodifiable([
              SearchShelf(
                title: first.title,
                items: List<FeedItem>.unmodifiable(deduped),
                isVideoShelf: first.isVideoShelf,
                showAllParams: first.showAllParams,
                showAllFilter: first.showAllFilter,
                continuation: page.continuation,
              ),
            ]);
            addedCount += deduped.length;
          }
        } else {
          final updated = List<SearchShelf>.of(_shelves);
          final last = updated.last;
          final existingKeys = <String>{
            for (final item in last.items) _itemKey(item),
          };
          final uniqueIncoming = <FeedItem>[];
          for (final item in incoming) {
            if (existingKeys.add(_itemKey(item))) {
              uniqueIncoming.add(item);
            }
          }
          if (uniqueIncoming.isNotEmpty) {
            updated[updated.length - 1] = SearchShelf(
              title: last.title,
              items: List<FeedItem>.unmodifiable([
                ...last.items,
                ...uniqueIncoming,
              ]),
              isVideoShelf: last.isVideoShelf,
              showAllParams: last.showAllParams,
              showAllFilter: last.showAllFilter,
              continuation: page.continuation,
            );
            _shelves = List<SearchShelf>.unmodifiable(updated);
            addedCount += uniqueIncoming.length;
          }
        }
      } else {
        // In All mode, preserve distinct new shelves from sectionListContinuation
        // and only merge when a returned shelf matches an existing shelf title.
        final updated = List<SearchShelf>.of(_shelves);
        for (final incomingShelf in page.shelves) {
          final matchIndex = updated.indexWhere(
            (existing) =>
                existing.title.trim().toLowerCase() ==
                incomingShelf.title.trim().toLowerCase(),
          );
          if (matchIndex >= 0) {
            final target = updated[matchIndex];
            final existingKeys = <String>{
              for (final item in target.items) _itemKey(item),
            };
            final uniqueIncoming = [
              for (final item in incomingShelf.items)
                if (existingKeys.add(_itemKey(item))) item,
            ];
            if (uniqueIncoming.isNotEmpty) {
              updated[matchIndex] = SearchShelf(
                title: target.title,
                items: List<FeedItem>.unmodifiable([
                  ...target.items,
                  ...uniqueIncoming,
                ]),
                isVideoShelf: target.isVideoShelf,
                showAllParams:
                    target.showAllParams ?? incomingShelf.showAllParams,
                showAllFilter:
                    target.showAllFilter ?? incomingShelf.showAllFilter,
                continuation: incomingShelf.continuation ?? page.continuation,
              );
              addedCount += uniqueIncoming.length;
            }
          } else {
            final seen = <String>{};
            final uniqueIncoming = [
              for (final item in incomingShelf.items)
                if (seen.add(_itemKey(item))) item,
            ];
            if (uniqueIncoming.isNotEmpty) {
              updated.add(
                SearchShelf(
                  title: incomingShelf.title,
                  items: List<FeedItem>.unmodifiable(uniqueIncoming),
                  isVideoShelf: incomingShelf.isVideoShelf,
                  showAllParams: incomingShelf.showAllParams,
                  showAllFilter: incomingShelf.showAllFilter,
                  continuation: incomingShelf.continuation,
                ),
              );
              addedCount += uniqueIncoming.length;
            }
          }
        }
        if (addedCount > 0) {
          _shelves = List<SearchShelf>.unmodifiable(updated);
        }
      }
    }

    return addedCount > 0;
  }

  /// Loads live YouTube Music suggestions + YouTube-synced search history,
  /// deduplicated cleanly with local fallback history for anonymous/offline use.
  Future<void> loadSuggestions(String input) async {
    if (_disposed) return;
    final gen = ++_suggestionGeneration;
    final trimmed = input.trim();

    // Immediately show matching local fallback history while network resolves.
    if (_suggestions.isEmpty) {
      _suggestions = _buildLocalHistorySuggestions(trimmed);
    }
    _suggestionsLoading = true;
    _notify();

    try {
      final res = sugerenciasAjenas != null
          ? SearchSuggestionsResult(
              input: input,
              items: sugerenciasAjenas!(input),
            )
          : await _searchAdapter.fetchSearchSuggestions(input);
      if (gen != _suggestionGeneration || _disposed) return;

      final merged = <SearchSuggestionItem>[...res.items];
      final seenLower = <String>{
        for (final item in merged)
          if (!item.isEntity) item.query.toLowerCase(),
      };
      // Append deduplicated local fallback history items when input is empty or matches.
      for (final local in _buildLocalHistorySuggestions(trimmed)) {
        if (seenLower.add(local.query.toLowerCase())) {
          merged.add(local);
        }
      }
      _suggestions = List<SearchSuggestionItem>.unmodifiable(merged);
      _suggestionsLoading = false;
      _notify();
    } catch (_) {
      if (gen != _suggestionGeneration || _disposed) return;
      _suggestions = _buildLocalHistorySuggestions(trimmed);
      _suggestionsLoading = false;
      _notify();
    }
  }

  /// Removes a history entry from both local fallback history and (when authenticated
  /// with a [feedbackToken]) the user's real YouTube Music search history via `/feedback`.
  Future<bool> removeSearchHistoryItem(SearchSuggestionItem item) async {
    final lower = item.query.trim().toLowerCase();
    _recentQueries.removeWhere((q) => q.toLowerCase() == lower);
    _suggestions = List<SearchSuggestionItem>.unmodifiable(
      _suggestions.where(
        (s) => !(s.isHistory && s.query.trim().toLowerCase() == lower),
      ),
    );
    _notify();
    unawaited(_persistLocalHistory());

    final token = item.feedbackToken;
    if (token != null && token.isNotEmpty) {
      return _searchAdapter.deleteSearchHistoryItem(token);
    }
    return true;
  }

  int _historyGeneration = 0;
  void clearAccountResults() {
    _historyGeneration++;
    _recentQueries.clear();
    _suggestionGeneration++;
    _suggestionsLoading = false;
    _suggestions = const [];
    clear();
  }

  void clear() {
    _generation++;
    _query = '';
    _isLoading = false;
    _isLoadingMore = false;
    _error = null;
    _loadMoreError = null;
    _topResult = null;
    _topResultSubItems = const [];
    _shelves = const [];
    _spellCorrection = null;
    _continuation = null;
    _notify();
  }

  void removeRecentQuery(String query) {
    final lower = query.trim().toLowerCase();
    _recentQueries.removeWhere((q) => q.toLowerCase() == lower);
    _notify();
    unawaited(_persistLocalHistory());
  }

  List<SearchSuggestionItem> _buildLocalHistorySuggestions(String filter) {
    final lower = filter.toLowerCase();
    return _recentQueries
        .where((q) => lower.isEmpty || q.toLowerCase().contains(lower))
        .map(
          (q) => SearchSuggestionItem(
            query: q,
            runs: [SearchSuggestionRun(text: q)],
            isHistory: true,
          ),
        )
        .toList(growable: false);
  }

  void _prependHistorySuggestion(String query) {
    final lower = query.toLowerCase();
    final updated = <SearchSuggestionItem>[
      SearchSuggestionItem(
        query: query,
        runs: [SearchSuggestionRun(text: query)],
        isHistory: true,
      ),
      for (final s in _suggestions)
        if (!(s.isHistory && s.query.toLowerCase() == lower)) s,
    ];
    _suggestions = List<SearchSuggestionItem>.unmodifiable(updated);
  }

  void _recordRecentQuery(String query) {
    _recentQueries.removeWhere((q) => q.toLowerCase() == query.toLowerCase());
    _recentQueries.insert(0, query);
    if (_recentQueries.length > _maxLocalHistory) {
      _recentQueries.removeRange(_maxLocalHistory, _recentQueries.length);
    }
    unawaited(_persistLocalHistory());
  }

  Future<void> _persistLocalHistory() async {
    final store = _settingsStore;
    if (store == null) return;
    try {
      _historyGeneration++;
      await store.writeAll({_localHistoryKey: List<String>.of(_recentQueries)});
    } catch (_) {}
  }

  void _notify() {
    if (!_disposed) {
      notifyListeners();
    }
  }

  @override
  void dispose() {
    _disposed = true;
    super.dispose();
  }
}
