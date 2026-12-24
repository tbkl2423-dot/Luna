/// YouTube / YouTube Music URL link parser & resolver state (`CONTRACTS.md` §6.8).
///
/// Ownership: `lib/state/`. Foundation-only reactivity (`ChangeNotifier`).
library;

import 'package:flutter/foundation.dart';
import 'package:ytmusic_client/core/links/link_parser.dart';
import 'package:ytmusic_client/core/links/link_resolver.dart';
import 'package:ytmusic_client/state/commands.dart';
import 'package:ytmusic_client/state/downloads_state.dart';
import 'package:ytmusic_client/state/models/models.dart';
import 'package:ytmusic_client/state/playback_state.dart';
import 'package:ytmusic_client/state/queue_state.dart';

final class LinksState extends ChangeNotifier {
  static const int maxHistory = 20;

  LinkResolver? _resolver;
  PlaybackState? _playback;
  QueueState? _queue;
  DownloadsState? _downloads;
  bool _disposed = false;

  ParsedLink? _lastParsed;
  ResolvedLinkTarget? _lastResolved;
  final List<ParsedLink> _history = [];
  bool _resolving = false;
  CommandResult? _lastResult;

  ParsedLink? get lastParsed => _lastParsed;
  ResolvedLinkTarget? get lastResolved => _lastResolved;
  List<ParsedLink> get history => List<ParsedLink>.unmodifiable(_history);
  bool get resolving => _resolving;
  String get phaseLabel =>
      'Phase 6 (YouTube / YT Music link parser & playlist/track resolver)';
  CommandResult? get lastResult => _lastResult;

  void attach({
    required LinkResolver resolver,
    required PlaybackState playback,
    required QueueState queue,
    required DownloadsState downloads,
  }) {
    _resolver = resolver;
    _playback = playback;
    _queue = queue;
    _downloads = downloads;
  }

  ParsedLink parse(String input) {
    final parsed = LinkParser.parse(input);
    _lastParsed = parsed;
    _recordHistory(parsed);
    _lastResult = parsed.isSupported
        ? CommandSuccess<ParsedLink>(parsed)
        : CommandFailure(
            InvalidState(parsed.errorReason ?? 'Unsupported link.'),
          );
    _notify();
    return parsed;
  }

  /// Luna: una lista o un album de otra cuenta no es un enlace de YouTube.
  Future<CommandResult> Function(String id)? ponerDeOtra;

  Future<CommandResult> resolveAndPlay(String input) {
    final suya = RegExp(r'(?:list=|browse/)((?:apple|LUNA):.+)$')
        .firstMatch(input);
    return suya != null && ponerDeOtra != null
        ? ponerDeOtra!(suya[1]!)
        : _executeAction(input, _LinkAction.playNow);
  }

  Future<CommandResult> resolveAndPlayRadio(String input) =>
      _executeAction(input, _LinkAction.playRadio);

  Future<CommandResult> resolveAndQueue(String input) =>
      _executeAction(input, _LinkAction.queue);

  Future<CommandResult> resolveAndDownload(String input) =>
      _executeAction(input, _LinkAction.download);

  void clearHistory() {
    _history.clear();
    _lastParsed = null;
    _lastResolved = null;
    _lastResult = const CommandSuccess<void>();
    _notify();
  }

  Future<CommandResult> _executeAction(String input, _LinkAction action) async {
    final parsed = LinkParser.parse(input);
    _lastParsed = parsed;
    _recordHistory(parsed);

    if (!parsed.isSupported) {
      final result = CommandFailure(
        InvalidState(parsed.errorReason ?? 'Unsupported URL.'),
      );
      _lastResult = result;
      _notify();
      return result;
    }

    final resolver = _resolver;
    final playback = _playback;
    final queue = _queue;
    final downloads = _downloads;
    if (resolver == null ||
        playback == null ||
        queue == null ||
        downloads == null) {
      const result = CommandFailure(
        InvalidState('LinksState dependencies are not attached.'),
      );
      _lastResult = result;
      _notify();
      return result;
    }

    _resolving = true;
    _notify();

    try {
      final target = await resolver.resolve(parsed);
      _lastResolved = target;

      final CommandResult actionResult;
      switch (action) {
        case _LinkAction.playNow:
          if (target.isPlaylist) {
            actionResult = await queue.loadTracks(
              target.playlistTracks,
              origin: QueueOrigin.link,
              continuation: target.continuation,
              autoPlay: true,
              startPosition: parsed.startPosition,
            );
          } else {
            // Route hydrated direct links through the exact same queue/radio
            // initialization pipeline used by Search results so UP NEXT,
            // mood chips, lyrics/related IDs, and playback state stay in sync.
            final radioResult = await queue.startRadio(
              target.track!,
              autoPlay: true,
              startPosition: parsed.startPosition,
              origin: QueueOrigin.link,
              prefetchedPage: target.radioPage,
            );
            if (radioResult.ok ||
                playback.snapshot.track?.videoId == target.track!.videoId) {
              actionResult = radioResult;
            } else {
              // If radio context could not be fetched (e.g. non-radioable upload
              // or offline track), still replace UP NEXT with the hydrated track
              // and start playback cleanly instead of leaving a stale queue.
              actionResult = await queue.loadTracks(
                [target.track!],
                origin: QueueOrigin.link,
                autoPlay: true,
                startPosition: parsed.startPosition,
                sourceLabel: target.track!.title,
              );
            }
          }
        case _LinkAction.playRadio:
          if (target.isPlaylist) {
            actionResult = await queue.loadTracks(
              target.playlistTracks,
              origin: QueueOrigin.link,
              continuation: target.continuation,
              autoPlay: true,
              startPosition: parsed.startPosition,
            );
          } else {
            actionResult = await queue.startRadio(
              target.track!,
              autoPlay: true,
              startPosition: parsed.startPosition,
              origin: QueueOrigin.link,
              prefetchedPage: target.radioPage,
            );
          }
        case _LinkAction.queue:
          if (target.isPlaylist) {
            actionResult = await queue.loadTracks(
              target.playlistTracks,
              origin: QueueOrigin.link,
              continuation: target.continuation,
              autoPlay: false,
            );
          } else {
            actionResult = await queue.loadTracks(
              [target.track!],
              origin: QueueOrigin.link,
              autoPlay: false,
            );
          }
        case _LinkAction.download:
          if (target.track == null) {
            actionResult = const CommandFailure(
              InvalidState('No single track target to download.'),
            );
          } else {
            actionResult = await downloads.downloadTrack(target.track!);
          }
      }

      _resolving = false;
      _lastResult = actionResult;
      _notify();
      return actionResult;
    } catch (e) {
      _resolving = false;
      final failure = mapInnerTubeException(e);
      final result = CommandFailure(failure);
      _lastResult = result;
      _notify();
      return result;
    }
  }

  void _recordHistory(ParsedLink parsed) {
    _history.removeWhere((item) => item.rawInput == parsed.rawInput);
    _history.insert(0, parsed);
    if (_history.length > maxHistory) {
      _history.removeRange(maxHistory, _history.length);
    }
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

enum _LinkAction { playNow, playRadio, queue, download }
