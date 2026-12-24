/// Debug screen for `DownloadsState` (`CONTRACTS.md` §6.7, §8).
///
/// Ownership: `lib/ui_debug/screens/`. Never imports `lib/core/`.
library;

import 'package:material_ui/material_ui.dart';
import 'package:ytmusic_client/state/commands.dart';
import 'package:ytmusic_client/state/downloads_state.dart';
import 'package:ytmusic_client/state/models/models.dart';
import 'package:ytmusic_client/state/playback_state.dart';

final class DownloadsDebugScreen extends StatefulWidget {
  const DownloadsDebugScreen({
    super.key,
    required this.state,
    required this.playbackState,
    this.onOpenPlayback,
  });

  final DownloadsState state;
  final PlaybackState playbackState;
  final VoidCallback? onOpenPlayback;

  @override
  State<DownloadsDebugScreen> createState() => _DownloadsDebugScreenState();
}

final class _DownloadsDebugScreenState extends State<DownloadsDebugScreen> {
  final TextEditingController _videoIdController = TextEditingController();

  @override
  void dispose() {
    _videoIdController.dispose();
    super.dispose();
  }

  String _fmtMb(int? bytes) {
    if (bytes == null || bytes < 0) return '? MB';
    return '${(bytes / (1024 * 1024)).toStringAsFixed(2)} MB';
  }

  String _fmtResult(CommandResult? result) {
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
      animation: widget.state,
      builder: (context, _) {
        final items = widget.state.items;
        return ListView(
          padding: const EdgeInsets.all(16),
          children: [
            Row(
              children: [
                Text(
                  'Downloads',
                  style: Theme.of(context).textTheme.headlineSmall,
                ),
                const Spacer(),
                OutlinedButton(
                  onPressed: widget.state.refresh,
                  child: const Text('Refresh'),
                ),
                const SizedBox(width: 8),
                OutlinedButton(
                  onPressed: items.isEmpty ? null : widget.state.clearAll,
                  child: const Text('Clear All'),
                ),
              ],
            ),
            const SizedBox(height: 6),
            Text(
              'Dir: ${widget.state.downloadsDirectory ?? "uninitialized"}',
              style: Theme.of(context).textTheme.bodySmall,
            ),
            Text(
              'Completed: ${widget.state.completedCount} | '
              'Active: ${widget.state.activeCount} | '
              'Total Storage: ${_fmtMb(widget.state.totalStorageBytes)} (${widget.state.totalStorageBytes} B)',
            ),
            Text(
              'Last CommandResult: ${_fmtResult(widget.state.lastResult)}',
              style: Theme.of(context).textTheme.bodySmall,
            ),
            const SizedBox(height: 12),
            Row(
              children: [
                Expanded(
                  child: TextField(
                    controller: _videoIdController,
                    decoration: const InputDecoration(
                      isDense: true,
                      border: OutlineInputBorder(),
                      labelText: 'videoId',
                      hintText:
                          'Enter videoId to download for offline playback',
                    ),
                  ),
                ),
                const SizedBox(width: 8),
                FilledButton(
                  onPressed: () {
                    widget.state.downloadByVideoId(_videoIdController.text);
                  },
                  child: const Text('Download'),
                ),
              ],
            ),
            const Divider(height: 24),
            if (items.isEmpty)
              const Text(
                'No downloads yet. Enter a videoId above or tap Download on Home/Queue/Playback.',
              )
            else
              for (final item in items)
                Card(
                  margin: const EdgeInsets.only(bottom: 10),
                  child: Padding(
                    padding: const EdgeInsets.all(12),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Row(
                          children: [
                            Expanded(
                              child: Text(
                                '${item.title} (${item.artistLabel})',
                                style: Theme.of(context).textTheme.titleSmall,
                              ),
                            ),
                            Chip(label: Text(item.status.name)),
                          ],
                        ),
                        const SizedBox(height: 4),
                        Text(
                          'id=${item.videoId} | itag=${item.itag ?? "-"} '
                          '(${item.codec ?? item.mimeType ?? "-"}) | '
                          '${_fmtMb(item.downloadedBytes)} / ${_fmtMb(item.totalBytes)}',
                          style: Theme.of(context).textTheme.bodySmall,
                        ),
                        const SizedBox(height: 6),
                        LinearProgressIndicator(value: item.progress),
                        if (item.errorMessage != null) ...[
                          const SizedBox(height: 6),
                          Text(
                            'Error: ${item.errorMessage}',
                            style: TextStyle(
                              color: Theme.of(context).colorScheme.error,
                            ),
                          ),
                        ],
                        const SizedBox(height: 8),
                        Wrap(
                          spacing: 8,
                          runSpacing: 6,
                          children: [
                            if (item.status == DownloadStatus.completed) ...[
                              FilledButton.tonal(
                                onPressed: () {
                                  widget.playbackState.play(
                                    item.toTrack(),
                                    origin: QueueOrigin.download,
                                  );
                                  widget.onOpenPlayback?.call();
                                },
                                child: const Text('Play Offline'),
                              ),
                              OutlinedButton(
                                onPressed: () =>
                                    widget.state.delete(item.videoId),
                                child: const Text('Delete'),
                              ),
                            ] else if (item.status == DownloadStatus.queued ||
                                item.status == DownloadStatus.downloading) ...[
                              OutlinedButton(
                                onPressed: () =>
                                    widget.state.pause(item.videoId),
                                child: const Text('Pause'),
                              ),
                              OutlinedButton(
                                onPressed: () =>
                                    widget.state.cancel(item.videoId),
                                child: const Text('Cancel'),
                              ),
                            ] else if (item.status ==
                                DownloadStatus.paused) ...[
                              FilledButton.tonal(
                                onPressed: () =>
                                    widget.state.resume(item.videoId),
                                child: const Text('Resume'),
                              ),
                              OutlinedButton(
                                onPressed: () =>
                                    widget.state.cancel(item.videoId),
                                child: const Text('Cancel'),
                              ),
                            ] else ...[
                              FilledButton.tonal(
                                onPressed: () =>
                                    widget.state.retry(item.videoId),
                                child: const Text('Retry'),
                              ),
                              OutlinedButton(
                                onPressed: () =>
                                    widget.state.delete(item.videoId),
                                child: const Text('Delete'),
                              ),
                            ],
                          ],
                        ),
                      ],
                    ),
                  ),
                ),
          ],
        );
      },
    );
  }
}
