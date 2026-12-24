/// Debug screen for `QueueState` (`CONTRACTS.md` §6.2, §8).
///
/// Ownership: `lib/ui_debug/screens/`. Never imports `lib/core/`.
library;

import 'package:material_ui/material_ui.dart';
import 'package:ytmusic_client/state/commands.dart';
import 'package:ytmusic_client/state/downloads_state.dart';
import 'package:ytmusic_client/state/models/models.dart';
import 'package:ytmusic_client/state/playback_state.dart';
import 'package:ytmusic_client/state/queue_state.dart';

final class QueueDebugScreen extends StatefulWidget {
  const QueueDebugScreen({
    super.key,
    required this.state,
    required this.playbackState,
    this.downloadsState,
    this.onOpenPlayback,
  });

  final QueueState state;
  final PlaybackState playbackState;
  final DownloadsState? downloadsState;
  final VoidCallback? onOpenPlayback;

  @override
  State<QueueDebugScreen> createState() => _QueueDebugScreenState();
}

final class _QueueDebugScreenState extends State<QueueDebugScreen> {
  final TextEditingController _seedVideoIdController = TextEditingController();

  @override
  void dispose() {
    _seedVideoIdController.dispose();
    super.dispose();
  }

  String _formatResult(CommandResult? result) {
    return switch (result) {
      null => 'none',
      CommandSuccess(:final value) => 'CommandSuccess($value)',
      CommandFailure(:final failure) =>
        'CommandFailure(${failure.runtimeType}: ${failure.userMessage})',
    };
  }

  @override
  Widget build(BuildContext context) {
    return AnimatedBuilder(
      animation: Listenable.merge([
        widget.state,
        if (widget.downloadsState != null) widget.downloadsState!,
      ]),
      builder: (context, _) {
        final snapshot = widget.state.snapshot;
        return Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Padding(
              padding: const EdgeInsets.all(12),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Row(
                    children: [
                      Expanded(
                        child: TextField(
                          controller: _seedVideoIdController,
                          decoration: const InputDecoration(
                            isDense: true,
                            border: OutlineInputBorder(),
                            labelText: 'Seed videoId (starts RDAMVM<id> radio & plays)',
                            hintText: 'e.g. fRyhqobl0sk',
                          ),
                        ),
                      ),
                      const SizedBox(width: 8),
                      FilledButton(
                        onPressed: snapshot.autoExtending
                            ? null
                            : () {
                                final id = _seedVideoIdController.text.trim();
                                if (id.isEmpty) return;
                                widget.state.startRadio(
                                  Track(videoId: id, title: 'Seed $id'),
                                  autoPlay: true,
                                );
                              },
                        child: const Text('Start Radio & Play'),
                      ),
                    ],
                  ),
                  const SizedBox(height: 8),
                  Wrap(
                    spacing: 8,
                    runSpacing: 8,
                    children: [
                      FilledButton.tonal(
                        onPressed: (!snapshot.hasMore || snapshot.autoExtending)
                            ? null
                            : widget.state.loadMoreRadio,
                        child: Text(
                          snapshot.autoExtending
                              ? 'Extending Radio...'
                              : 'Load More Continuation',
                        ),
                      ),
                      OutlinedButton(
                        onPressed: widget.state.previous,
                        child: const Text('Prev'),
                      ),
                      OutlinedButton(
                        onPressed: widget.state.next,
                        child: const Text('Next'),
                      ),
                      OutlinedButton(
                        onPressed: widget.state.clear,
                        child: const Text('Clear'),
                      ),
                    ],
                  ),
                  const SizedBox(height: 8),
                  Text(
                    'Seed: ${snapshot.seedTrack?.title ?? "none"} '
                    '(${snapshot.seedTrack?.videoId ?? "-"}) | '
                    'Items: ${snapshot.items.length} | '
                    'Current index: ${snapshot.currentIndex} | '
                    'Has continuation: ${snapshot.hasMore}',
                  ),
                  Text(
                    'Lyrics browseId (Phase 6 hook): ${snapshot.lyricsBrowseId ?? "none"}',
                  ),
                  Text(
                    'Last CommandResult: ${_formatResult(widget.state.lastResult)}',
                  ),
                ],
              ),
            ),
            const Divider(height: 1),
            Expanded(
              child: snapshot.items.isEmpty
                  ? const Center(
                      child: Text(
                        'Queue empty. Start radio from HomeFeed or enter a seed videoId above.',
                      ),
                    )
                  : ListView.separated(
                      itemCount: snapshot.items.length,
                      separatorBuilder: (_, _) => const Divider(height: 1),
                      itemBuilder: (context, index) {
                        final item = snapshot.items[index];
                        final selected = index == snapshot.currentIndex;
                        return ListTile(
                          dense: true,
                          selected: selected,
                          leading: Text('#${index + 1}'),
                          title: Text(item.track.title),
                          subtitle: Text(
                            '${item.track.artistLabel} | id=${item.track.videoId}'
                            '${item.track.duration > Duration.zero ? " | ${_fmtDuration(item.track.duration)}" : ""}',
                          ),
                          onTap: () {
                            widget.state.jumpTo(index);
                            widget.onOpenPlayback?.call();
                          },
                          trailing: Wrap(
                            spacing: 6,
                            children: [
                              OutlinedButton(
                                onPressed: () {
                                  widget.playbackState.resolveStreamPreview(
                                    item.track,
                                  );
                                  widget.onOpenPlayback?.call();
                                },
                                child: const Text('Inspect'),
                              ),
                              if (widget.downloadsState != null)
                                OutlinedButton(
                                  onPressed:
                                      widget.downloadsState!.statusFor(
                                            item.track.videoId,
                                          ) ==
                                          null
                                      ? () => widget.downloadsState!
                                            .downloadTrack(item.track)
                                      : null,
                                  child: Text(
                                    widget.downloadsState!.isDownloaded(
                                          item.track.videoId,
                                        )
                                        ? 'Downloaded'
                                        : (widget.downloadsState!.statusFor(
                                                    item.track.videoId,
                                                  ) !=
                                                  null
                                              ? widget.downloadsState!
                                                    .statusFor(
                                                      item.track.videoId,
                                                    )!
                                                    .name
                                              : 'Download'),
                                  ),
                                ),
                            ],
                          ),
                        );
                      },
                    ),
            ),
          ],
        );
      },
    );
  }

  String _fmtDuration(Duration d) {
    final mins = d.inMinutes;
    final secs = (d.inSeconds % 60).toString().padLeft(2, '0');
    return '$mins:$secs';
  }
}
