/// Debug screen for `HomeState` (`CONTRACTS.md` §6.3, §8).
///
/// Ownership: `lib/ui_debug/screens/`. Never imports `lib/core/`.
library;

import 'package:material_ui/material_ui.dart';
import 'package:ytmusic_client/state/commands.dart';
import 'package:ytmusic_client/state/downloads_state.dart';
import 'package:ytmusic_client/state/home_state.dart';
import 'package:ytmusic_client/state/models/models.dart';
import 'package:ytmusic_client/state/playback_state.dart';
import 'package:ytmusic_client/state/queue_state.dart';

final class HomeFeedDebugScreen extends StatelessWidget {
  const HomeFeedDebugScreen({
    super.key,
    required this.state,
    required this.queueState,
    required this.playbackState,
    this.downloadsState,
    this.onOpenQueue,
    this.onOpenPlayback,
  });

  final HomeState state;
  final QueueState queueState;
  final PlaybackState playbackState;
  final DownloadsState? downloadsState;
  final VoidCallback? onOpenQueue;
  final VoidCallback? onOpenPlayback;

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
      animation: Listenable.merge([state, ?downloadsState]),
      builder: (context, _) {
        final snapshot = state.snapshot;
        final feed = snapshot.feed;
        final hasContinuation = feed?.continuation != null;

        return Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Padding(
              padding: const EdgeInsets.all(12),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Wrap(
                    spacing: 8,
                    runSpacing: 8,
                    children: [
                      FilledButton(
                        onPressed: snapshot.loading ? null : state.refresh,
                        child: Text(
                          snapshot.loading
                              ? 'Loading Home...'
                              : 'Refresh Home (FEmusic_home)',
                        ),
                      ),
                      OutlinedButton(
                        onPressed: (!hasContinuation || snapshot.loadingMore)
                            ? null
                            : state.loadMore,
                        child: Text(
                          snapshot.loadingMore
                              ? 'Loading More...'
                              : 'Load More Continuation',
                        ),
                      ),
                    ],
                  ),
                  const SizedBox(height: 8),
                  Text(
                    'Rows: ${feed?.rows.length ?? 0} | '
                    'Continuation: ${hasContinuation ? "available" : "none"}',
                  ),
                  Text(
                    'Last CommandResult: ${_formatResult(state.lastResult)}',
                  ),
                  if (snapshot.error != null)
                    Text(
                      'Error: ${snapshot.error.runtimeType}: ${snapshot.error!.userMessage}',
                    ),
                ],
              ),
            ),
            const Divider(height: 1),
            Expanded(
              child: feed == null || feed.rows.isEmpty
                  ? const Center(
                      child: Text(
                        'No home rows loaded yet. Tap "Refresh Home (FEmusic_home)".',
                      ),
                    )
                  : ListView.builder(
                      padding: const EdgeInsets.all(12),
                      itemCount: feed.rows.length,
                      itemBuilder: (context, rowIndex) {
                        final row = feed.rows[rowIndex];
                        return Card(
                          margin: const EdgeInsets.only(bottom: 12),
                          child: Padding(
                            padding: const EdgeInsets.all(12),
                            child: Column(
                              crossAxisAlignment: CrossAxisAlignment.start,
                              children: [
                                Text(
                                  '${row.title} (${row.items.length} items)',
                                  style: Theme.of(context)
                                      .textTheme
                                      .titleMedium,
                                ),
                                const SizedBox(height: 8),
                                for (final item in row.items)
                                  _buildFeedItemTile(item),
                              ],
                            ),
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

  Widget _buildFeedItemTile(FeedItem item) {
    return switch (item) {
      FeedTrack(:final track) => ListTile(
        dense: true,
        contentPadding: EdgeInsets.zero,
        title: Text(track.title),
        subtitle: Text(
          'Track | ${track.artistLabel} | id=${track.videoId}'
          '${track.duration > Duration.zero ? " | ${_fmtDuration(track.duration)}" : ""}',
        ),
        onTap: () {
          state.playFromItem(item);
          onOpenPlayback?.call();
        },
        trailing: Wrap(
          spacing: 6,
          children: [
            FilledButton.tonal(
              onPressed: () {
                queueState.startRadio(track, autoPlay: true);
                onOpenPlayback?.call();
              },
              child: const Text('Play Radio'),
            ),
            OutlinedButton(
              onPressed: () {
                playbackState.resolveStreamPreview(track);
                onOpenPlayback?.call();
              },
              child: const Text('Inspect'),
            ),
            if (downloadsState != null)
              OutlinedButton(
                onPressed: downloadsState!.statusFor(track.videoId) == null
                    ? () => downloadsState!.downloadTrack(track)
                    : null,
                child: Text(
                  downloadsState!.isDownloaded(track.videoId)
                      ? 'Downloaded'
                      : (downloadsState!.statusFor(track.videoId) != null
                            ? downloadsState!.statusFor(track.videoId)!.name
                            : 'Download'),
                ),
              ),
          ],
        ),
      ),
      FeedAlbum(:final browseId, :final album) => ListTile(
        dense: true,
        contentPadding: EdgeInsets.zero,
        title: Text(album.name),
        subtitle: Text(
          'Album | browseId=$browseId${album.year != null ? " | ${album.year}" : ""}',
        ),
      ),
      FeedArtist(:final browseId, :final name) => ListTile(
        dense: true,
        contentPadding: EdgeInsets.zero,
        title: Text(name),
        subtitle: Text('Artist | browseId=$browseId'),
      ),
      FeedPlaylist(:final browseId, :final title) => ListTile(
        dense: true,
        contentPadding: EdgeInsets.zero,
        title: Text(title),
        subtitle: Text('Playlist | browseId=$browseId'),
      ),
    };
  }

  String _fmtDuration(Duration d) {
    final mins = d.inMinutes;
    final secs = (d.inSeconds % 60).toString().padLeft(2, '0');
    return '$mins:$secs';
  }
}
