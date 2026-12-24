/// Debug screen for `LinksState` (`CONTRACTS.md` §6.8, §8).
///
/// Ownership: `lib/ui_debug/screens/`. Uses `package:material_ui/material_ui.dart`.
/// NEVER imports `lib/core/`.
library;

import 'package:material_ui/material_ui.dart';
import 'package:ytmusic_client/state/commands.dart';
import 'package:ytmusic_client/state/links_state.dart';

final class LinksDebugScreen extends StatefulWidget {
  const LinksDebugScreen({
    super.key,
    required this.state,
    this.onOpenPlayback,
    this.onOpenQueue,
    this.onOpenDownloads,
  });

  final LinksState state;
  final VoidCallback? onOpenPlayback;
  final VoidCallback? onOpenQueue;
  final VoidCallback? onOpenDownloads;

  @override
  State<LinksDebugScreen> createState() => _LinksDebugScreenState();
}

final class _LinksDebugScreenState extends State<LinksDebugScreen> {
  final TextEditingController _inputController = TextEditingController();

  static const List<(String label, String sample)> _quickExamples = [
    ('watch', 'https://music.youtube.com/watch?v=RAut3N1uZul'),
    ('youtu.be', 'https://youtu.be/YcxhmHEykPg?t=45'),
    (
      'playlist',
      'https://music.youtube.com/playlist?list=PL4fGSI1pDJn5kI81J1fYWK5eZRl1zJ5kM',
    ),
    ('t=1m30s', 'https://www.youtube.com/watch?v=RAut3N1uZul&t=1m30s'),
  ];

  @override
  void dispose() {
    _inputController.dispose();
    super.dispose();
  }

  String _formatCommandResult(CommandResult? result) {
    return switch (result) {
      null => 'none',
      CommandSuccess(:final value) => 'OK (${value.runtimeType})',
      CommandFailure(:final failure) =>
        'FAIL [${failure.runtimeType}]: ${failure.userMessage}',
    };
  }

  @override
  Widget build(BuildContext context) {
    return AnimatedBuilder(
      animation: widget.state,
      builder: (context, _) {
        final s = widget.state;
        final parsed = s.lastParsed;

        return ListView(
          padding: const EdgeInsets.all(16),
          children: [
            Text(
              'YouTube / YT Music Link Bridge',
              style: Theme.of(context).textTheme.titleLarge,
            ),
            const SizedBox(height: 4),
            Text(s.phaseLabel, style: Theme.of(context).textTheme.bodySmall),
            const SizedBox(height: 12),

            Card(
              child: Padding(
                padding: const EdgeInsets.all(14),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [
                    TextField(
                      controller: _inputController,
                      onChanged: (value) {
                        if (value.trim().isNotEmpty) {
                          s.parse(value);
                        }
                      },
                      decoration: const InputDecoration(
                        labelText: 'YouTube / YT Music URL or 11-char videoId',
                        hintText: 'https://music.youtube.com/watch?v=...',
                        border: OutlineInputBorder(),
                        isDense: true,
                      ),
                    ),
                    const SizedBox(height: 8),
                    Wrap(
                      spacing: 8,
                      runSpacing: 6,
                      children: _quickExamples
                          .map(
                            (ex) => ActionChip(
                              label: Text(ex.$1),
                              onPressed: () {
                                _inputController.text = ex.$2;
                                s.parse(ex.$2);
                              },
                            ),
                          )
                          .toList(growable: false),
                    ),
                    const SizedBox(height: 10),
                    Wrap(
                      spacing: 8,
                      runSpacing: 8,
                      children: [
                        OutlinedButton(
                          onPressed: s.resolving
                              ? null
                              : () => s.parse(_inputController.text),
                          child: const Text('Parse'),
                        ),
                        FilledButton(
                          onPressed: s.resolving
                              ? null
                              : () async {
                                  final res = await s.resolveAndPlay(
                                    _inputController.text,
                                  );
                                  if (res.ok) {
                                    widget.onOpenPlayback?.call();
                                  }
                                },
                          child: Text(
                            s.resolving ? 'Resolving...' : 'Play Now',
                          ),
                        ),
                        OutlinedButton(
                          onPressed: s.resolving
                              ? null
                              : () async {
                                  final res = await s.resolveAndPlayRadio(
                                    _inputController.text,
                                  );
                                  if (res.ok) {
                                    widget.onOpenQueue?.call();
                                  }
                                },
                          child: const Text('Play Radio'),
                        ),
                        OutlinedButton(
                          onPressed: s.resolving
                              ? null
                              : () async {
                                  final res = await s.resolveAndQueue(
                                    _inputController.text,
                                  );
                                  if (res.ok) {
                                    widget.onOpenQueue?.call();
                                  }
                                },
                          child: const Text('Queue'),
                        ),
                        OutlinedButton(
                          onPressed: s.resolving
                              ? null
                              : () async {
                                  final res = await s.resolveAndDownload(
                                    _inputController.text,
                                  );
                                  if (res.ok) {
                                    widget.onOpenDownloads?.call();
                                  }
                                },
                          child: const Text('Download'),
                        ),
                      ],
                    ),
                    const SizedBox(height: 8),
                    Text(
                      'Last Command: ${_formatCommandResult(s.lastResult)}',
                      style: Theme.of(context).textTheme.bodySmall,
                    ),
                  ],
                ),
              ),
            ),
            const SizedBox(height: 12),

            Card(
              child: Padding(
                padding: const EdgeInsets.all(14),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [
                    Text(
                      'ParsedLink Breakdown',
                      style: Theme.of(context).textTheme.titleMedium,
                    ),
                    const SizedBox(height: 8),
                    if (parsed == null)
                      const Text('Paste a link or tap a quick example chip.')
                    else ...[
                      Text('kind: ${parsed.kind.name}'),
                      Text('videoId: ${parsed.videoId ?? "-"}'),
                      Text('playlistId: ${parsed.playlistId ?? "-"}'),
                      Text('browseId: ${parsed.browseId ?? "-"}'),
                      Text(
                        'startPosition: ${parsed.startPosition != null ? "${parsed.startPosition!.inSeconds}s" : "-"}',
                      ),
                      SelectableText(
                        'normalizedUrl: ${parsed.normalizedUrl ?? "-"}',
                      ),
                      if (parsed.errorReason != null)
                        Text('errorReason: ${parsed.errorReason}'),
                    ],
                  ],
                ),
              ),
            ),
            const SizedBox(height: 12),

            Card(
              child: Padding(
                padding: const EdgeInsets.all(14),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [
                    Row(
                      children: [
                        Text(
                          'Recent Parsed History (${s.history.length})',
                          style: Theme.of(context).textTheme.titleMedium,
                        ),
                        const Spacer(),
                        if (s.history.isNotEmpty)
                          TextButton(
                            onPressed: s.clearHistory,
                            child: const Text('Clear'),
                          ),
                      ],
                    ),
                    if (s.history.isEmpty)
                      const Text('(no links parsed yet)')
                    else
                      ...s.history.map(
                        (item) => ListTile(
                          dense: true,
                          title: Text(item.normalizedUrl ?? item.rawInput),
                          subtitle: Text(
                            'kind=${item.kind.name}'
                            '${item.videoId != null ? " v=${item.videoId}" : ""}'
                            '${item.playlistId != null ? " list=${item.playlistId}" : ""}'
                            '${item.startPosition != null ? " t=${item.startPosition!.inSeconds}s" : ""}',
                          ),
                          onTap: () {
                            _inputController.text = item.rawInput;
                            s.parse(item.rawInput);
                          },
                        ),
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
