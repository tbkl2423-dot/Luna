/// Debug screen for `LyricsState` (`CONTRACTS.md` §6.4, §8).
///
/// Ownership: `lib/ui_debug/screens/`. Uses `package:material_ui/material_ui.dart`.
/// NEVER imports `lib/core/`.
library;

import 'package:material_ui/material_ui.dart';
import 'package:ytmusic_client/state/commands.dart';
import 'package:ytmusic_client/state/lyrics_state.dart';
import 'package:ytmusic_client/state/models/models.dart';

final class LyricsDebugScreen extends StatelessWidget {
  const LyricsDebugScreen({super.key, required this.state});

  final LyricsState state;

  String _formatCommandResult(CommandResult? result) {
    return switch (result) {
      null => 'none',
      CommandSuccess(:final value) => 'OK (${value.runtimeType})',
      CommandFailure(:final failure) =>
        'FAIL [${failure.runtimeType}]: ${failure.userMessage}',
    };
  }

  String _formatTimestamp(int ms) {
    final totalSeconds = ms ~/ 1000;
    final minutes = totalSeconds ~/ 60;
    final seconds = totalSeconds % 60;
    final centis = (ms % 1000) ~/ 10;
    return '${minutes.toString().padLeft(2, '0')}:'
        '${seconds.toString().padLeft(2, '0')}.'
        '${centis.toString().padLeft(2, '0')}';
  }

  @override
  Widget build(BuildContext context) {
    return AnimatedBuilder(
      animation: state,
      builder: (context, _) {
        final snap = state.snapshot;
        final doc = snap.document;
        final sourceLabel = doc == null
            ? 'none'
            : (doc.isCacheHit && doc.originProvider != null
                  ? 'cache (${doc.originProvider!.name})'
                  : doc.source.name);
        final modeLabel = doc == null
            ? 'idle'
            : doc.instrumental
            ? 'instrumental'
            : (doc.synced ? 'synced' : (doc.hasLyrics ? 'plain' : 'none'));

        return Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Padding(
              padding: const EdgeInsets.fromLTRB(16, 16, 16, 8),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  Row(
                    children: [
                      Expanded(
                        child: Text(
                          'Lyrics Waterfall',
                          style: Theme.of(context).textTheme.titleLarge,
                        ),
                      ),
                      Chip(label: Text('Source: $sourceLabel')),
                      const SizedBox(width: 8),
                      Chip(label: Text('Type: $modeLabel')),
                    ],
                  ),
                  const SizedBox(height: 4),
                  Text(
                    state.phaseLabel,
                    style: Theme.of(context).textTheme.bodySmall,
                  ),
                  const SizedBox(height: 8),
                  Card(
                    child: Padding(
                      padding: const EdgeInsets.all(12),
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.stretch,
                        children: [
                          Text(
                            snap.trackTitle != null
                                ? '${snap.trackTitle} — ${snap.artistLabel ?? "Unknown"}'
                                : 'No active track (start playback to auto-fetch lyrics)',
                            style: Theme.of(context).textTheme.titleSmall,
                          ),
                          const SizedBox(height: 4),
                          Wrap(
                            spacing: 12,
                            runSpacing: 6,
                            children: [
                              Text('videoId: ${snap.videoId ?? "-"}'),
                              Text('Loading: ${snap.loading}'),
                              Text('Active line: ${snap.activeLineIndex}'),
                              Text('Offset: ${snap.offset.inMilliseconds} ms'),
                            ],
                          ),
                          const SizedBox(height: 8),
                          Wrap(
                            spacing: 8,
                            runSpacing: 8,
                            children: [
                              FilledButton(
                                onPressed:
                                    (snap.loading || snap.videoId == null)
                                    ? null
                                    : () => state.fetchForCurrentTrack(
                                        forceRefresh: true,
                                      ),
                                child: Text(
                                  snap.loading ? 'Loading...' : 'Refresh',
                                ),
                              ),
                              OutlinedButton(
                                onPressed: () => state.setOffset(
                                  snap.offset -
                                      const Duration(milliseconds: 250),
                                ),
                                child: const Text('-250ms'),
                              ),
                              OutlinedButton(
                                onPressed: () => state.setOffset(Duration.zero),
                                child: const Text('0ms'),
                              ),
                              OutlinedButton(
                                onPressed: () => state.setOffset(
                                  snap.offset +
                                      const Duration(milliseconds: 250),
                                ),
                                child: const Text('+250ms'),
                              ),
                            ],
                          ),
                          const SizedBox(height: 6),
                          Text(
                            'Last Command: ${_formatCommandResult(state.lastResult)}',
                            style: Theme.of(context).textTheme.bodySmall,
                          ),
                        ],
                      ),
                    ),
                  ),
                ],
              ),
            ),
            const Divider(height: 1),
            Expanded(child: _buildLyricsBody(context, snap, doc)),
          ],
        );
      },
    );
  }

  Widget _buildLyricsBody(
    BuildContext context,
    LyricsSnapshot snap,
    LyricsDocument? doc,
  ) {
    if (snap.loading && (doc == null || !doc.hasLyrics)) {
      return const Center(child: CircularProgressIndicator());
    }
    if (doc == null || !doc.hasLyrics) {
      return Center(
        child: Text(
          snap.videoId == null
              ? 'Play a track to fetch synced/plain lyrics.'
              : 'No lyrics found for ${snap.trackTitle ?? snap.videoId}.',
        ),
      );
    }
    if (doc.instrumental &&
        doc.lines.isEmpty &&
        (doc.plainLyrics ?? '').isEmpty) {
      return const Center(child: Text('Instrumental track (no vocals).'));
    }

    if (doc.synced && doc.lines.isNotEmpty) {
      return ListView.builder(
        padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 8),
        itemCount: doc.lines.length,
        itemBuilder: (context, index) {
          final line = doc.lines[index];
          final active = index == snap.activeLineIndex;
          return ListTile(
            dense: true,
            selected: active,
            selectedTileColor: Theme.of(context).colorScheme.primaryContainer
                .withValues(alpha: 0.45),
            leading: Text(
              '[${_formatTimestamp(line.timestampMs)}]',
              style: TextStyle(
                fontFamily: 'monospace',
                fontWeight: active ? FontWeight.bold : FontWeight.normal,
              ),
            ),
            title: Text(
              line.text.isEmpty ? '♪' : line.text,
              style: TextStyle(
                fontWeight: active ? FontWeight.bold : FontWeight.normal,
              ),
            ),
            onTap: () => state.seekToLine(index),
          );
        },
      );
    }

    final plainLines = doc.displayPlainLines;
    return ListView.builder(
      padding: const EdgeInsets.all(16),
      itemCount: plainLines.length,
      itemBuilder: (context, index) {
        return Padding(
          padding: const EdgeInsets.symmetric(vertical: 3),
          child: Text(plainLines[index]),
        );
      },
    );
  }
}
