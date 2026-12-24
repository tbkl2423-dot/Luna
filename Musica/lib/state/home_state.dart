/// Home feed state and pagination commands (`CONTRACTS.md` §6.3).
///
/// Ownership: `lib/state/`. Foundation-only reactivity (`ChangeNotifier`).
library;

import 'package:flutter/foundation.dart';
import 'package:ytmusic_client/core/innertube/home_adapter.dart';
import 'package:ytmusic_client/state/commands.dart';
import 'package:ytmusic_client/state/models/models.dart';
import 'package:ytmusic_client/state/queue_state.dart';

final class HomeState extends ChangeNotifier {
  HomeState({required this._homeAdapter, required this._queueState});

  final HomeAdapter _homeAdapter;
  final QueueState _queueState;

  /// Luna: con la cuenta de Apple puesta, Inicio sale de ella.
  Future<HomeFeed> Function()? ajeno;

  HomeSnapshot _snapshot = HomeSnapshot.initial;
  CommandResult? _lastResult;
  int _generation = 0;

  void clearAccountFeed() {
    _generation++;
    _snapshot = HomeSnapshot.initial;
    _lastResult = null;
    notifyListeners();
  }

  @override
  void dispose() {
    _generation++;
    super.dispose();
  }

  HomeSnapshot get snapshot => _snapshot;
  String get phaseLabel =>
      'Phase 1-2 (InnerTube WEB_REMIX home feed & playback)';
  CommandResult? get lastResult => _lastResult;

  Future<CommandResult> refresh() async {
    final generation = ++_generation;
    _snapshot = _snapshot.copyWith(
      loading: true,
      loadingMore: false,
      clearError: true,
    );
    notifyListeners();

    try {
      final feed = await (ajeno?.call() ?? _homeAdapter.fetchHome());
      if (generation != _generation) return const CommandSuccess<void>();
      _snapshot = HomeSnapshot(loading: false, feed: feed);
      final result = CommandSuccess<int>(feed.rows.length);
      _lastResult = result;
      notifyListeners();
      return result;
    } catch (e) {
      if (generation != _generation) return const CommandSuccess<void>();
      final failure = mapInnerTubeException(e);
      _snapshot = _snapshot.copyWith(loading: false, error: failure);
      final result = CommandFailure(failure);
      _lastResult = result;
      notifyListeners();
      return result;
    }
  }

  Future<CommandResult> loadMore() async {
    final generation = _generation;
    final currentFeed = _snapshot.feed;
    final token = currentFeed?.continuation;
    if (currentFeed == null || token == null || token.isEmpty) {
      const result = CommandFailure(
        InvalidState('No home feed continuation token available.'),
      );
      _lastResult = result;
      notifyListeners();
      return result;
    }
    if (_snapshot.loadingMore) {
      const result = CommandFailure(
        InvalidState('Home continuation load already in flight.'),
      );
      _lastResult = result;
      notifyListeners();
      return result;
    }

    _snapshot = _snapshot.copyWith(loadingMore: true, clearError: true);
    notifyListeners();

    try {
      final nextPage = await _homeAdapter.fetchContinuation(token);
      if (generation != _generation) return const CommandSuccess<void>();
      final mergedFeed = HomeFeed(
        rows: List<FeedRow>.unmodifiable([
          ...currentFeed.rows,
          ...nextPage.rows,
        ]),
        continuation: nextPage.continuation,
      );
      _snapshot = HomeSnapshot(
        loading: false,
        loadingMore: false,
        feed: mergedFeed,
      );
      final result = CommandSuccess<int>(nextPage.rows.length);
      _lastResult = result;
      notifyListeners();
      return result;
    } catch (e) {
      if (generation != _generation) return const CommandSuccess<void>();
      final failure = mapInnerTubeException(e);
      _snapshot = _snapshot.copyWith(loadingMore: false, error: failure);
      final result = CommandFailure(failure);
      _lastResult = result;
      notifyListeners();
      return result;
    }
  }

  /// Resolves a tapped home feed item into a seed radio queue and begins playback.
  Future<CommandResult> playFromItem(FeedItem item) async {
    final Track? seedTrack = switch (item) {
      FeedTrack(:final track) => track,
      FeedPlaylist(:final seedVideoId, :final title)
          when seedVideoId != null && seedVideoId.isNotEmpty =>
        Track(videoId: seedVideoId, title: title),
      _ => null,
    };

    if (seedTrack == null) {
      final result = CommandFailure(
        Unsupported(
          'Item type ${item.runtimeType} has no direct videoId seed.',
        ),
      );
      _lastResult = result;
      notifyListeners();
      return result;
    }

    final result = await _queueState.startRadio(seedTrack, autoPlay: true);
    _lastResult = result;
    notifyListeners();
    return result;
  }
}
