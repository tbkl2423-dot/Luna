/// Shared diagnostic slot widget for Phase 0 placeholder debug screens.
///
/// Ownership: `lib/ui_debug/screens/`. Imports `lib/state/` only; NEVER imports `lib/core/`.
library;

import 'package:material_ui/material_ui.dart';
import 'package:ytmusic_client/state/commands.dart';

final class DebugPlaceholderPanel extends StatelessWidget {
  const DebugPlaceholderPanel({
    super.key,
    required this.screenName,
    required this.phaseLabel,
    required this.summaryLines,
    this.lastResult,
    this.onProbe,
  });

  final String screenName;
  final String phaseLabel;
  final List<String> summaryLines;
  final CommandResult? lastResult;
  final VoidCallback? onProbe;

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
    return ListView(
      padding: const EdgeInsets.all(16),
      children: [
        Text(screenName, style: Theme.of(context).textTheme.headlineSmall),
        const SizedBox(height: 8),
        Text('Scheduled: $phaseLabel'),
        const SizedBox(height: 12),
        for (final line in summaryLines)
          Padding(padding: const EdgeInsets.only(bottom: 4), child: Text(line)),
        const SizedBox(height: 12),
        Text('Last CommandResult: ${_formatResult(lastResult)}'),
        if (onProbe != null) ...[
          const SizedBox(height: 16),
          Align(
            alignment: Alignment.centerLeft,
            child: OutlinedButton(
              onPressed: onProbe,
              child: const Text('Run Phase 0 Command Probe'),
            ),
          ),
        ],
      ],
    );
  }
}
