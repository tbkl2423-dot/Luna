/// Debug screen for `PaletteState` (`CONTRACTS.md` §6.5, §8).
///
/// Ownership: `lib/ui_debug/screens/`. Uses `package:material_ui/material_ui.dart`.
/// Converts pure `int` ARGB values from `lib/state/` into UI `Color`s strictly here.
/// NEVER imports `lib/core/`.
library;

import 'package:material_ui/material_ui.dart';
import 'package:ytmusic_client/state/commands.dart';
import 'package:ytmusic_client/state/models/models.dart';
import 'package:ytmusic_client/state/palette_state.dart';

final class PaletteDebugScreen extends StatefulWidget {
  const PaletteDebugScreen({super.key, required this.state});

  final PaletteState state;

  @override
  State<PaletteDebugScreen> createState() => _PaletteDebugScreenState();
}

final class _PaletteDebugScreenState extends State<PaletteDebugScreen> {
  final TextEditingController _urlController = TextEditingController();

  @override
  void dispose() {
    _urlController.dispose();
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
        final p = s.palette;
        final aaPass = p.onDarkContrastRatio >= 4.5;

        return ListView(
          padding: const EdgeInsets.all(16),
          children: [
            Row(
              children: [
                Expanded(
                  child: Text(
                    'Pure-Dart Cover-Art Palette',
                    style: Theme.of(context).textTheme.titleLarge,
                  ),
                ),
                Chip(label: Text(p.fromCache ? 'Cache: HIT' : 'Cache: MISS')),
                const SizedBox(width: 8),
                Chip(
                  label: Text(
                    p.isFallback ? 'Fallback Palette' : 'Extracted Palette',
                  ),
                ),
              ],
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
                    Text('Track videoId: ${s.currentVideoId ?? "-"}'),
                    const SizedBox(height: 4),
                    SelectableText(
                      'Thumbnail URL: ${p.sourceUrl ?? s.currentThumbnailUrl ?? "(none)"}',
                      style: Theme.of(context).textTheme.bodySmall,
                    ),
                    const SizedBox(height: 8),
                    Text(
                      'WCAG onDarkSurface/darkSurface Contrast: '
                      '${p.onDarkContrastRatio.toStringAsFixed(2)}:1 '
                      '(${aaPass ? "AA PASS >= 4.5" : "FAIL"})',
                      style: Theme.of(context).textTheme.titleSmall,
                    ),
                    const SizedBox(height: 10),
                    Row(
                      children: [
                        Expanded(
                          child: TextField(
                            controller: _urlController,
                            decoration: const InputDecoration(
                              labelText: 'Test Thumbnail Image URL',
                              hintText: 'https://lh3.googleusercontent.com/...',
                              border: OutlineInputBorder(),
                              isDense: true,
                            ),
                          ),
                        ),
                        const SizedBox(width: 8),
                        FilledButton(
                          onPressed: s.extracting
                              ? null
                              : () => s.extractForUrl(
                                  _urlController.text,
                                  forceRefresh: true,
                                ),
                          child: Text(
                            s.extracting ? 'Working...' : 'Extract URL',
                          ),
                        ),
                        const SizedBox(width: 8),
                        OutlinedButton(
                          onPressed: s.extracting
                              ? null
                              : () => s.resetDefault(),
                          child: const Text('Reset'),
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

            // Contrast sample preview card.
            Container(
              padding: const EdgeInsets.all(16),
              decoration: BoxDecoration(
                color: Color(p.darkSurfaceArgb),
                borderRadius: BorderRadius.circular(12),
                border: Border.all(color: Color(p.lightAccentArgb), width: 1.5),
              ),
              child: Row(
                children: [
                  Expanded(
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Text(
                          'Readable Surface Preview (onDarkSurface)',
                          style: TextStyle(
                            color: Color(p.onDarkSurfaceArgb),
                            fontSize: 16,
                            fontWeight: FontWeight.bold,
                          ),
                        ),
                        const SizedBox(height: 4),
                        Text(
                          'Contrast ratio ${p.onDarkContrastRatio.toStringAsFixed(2)}:1 against darkSurface ${TrackPalette.toHexRgb(p.darkSurfaceArgb)}',
                          style: TextStyle(
                            color: Color(p.onDarkSurfaceArgb)
                                .withValues(alpha: 0.85),
                          ),
                        ),
                      ],
                    ),
                  ),
                  const SizedBox(width: 12),
                  Container(
                    padding: const EdgeInsets.symmetric(
                      horizontal: 12,
                      vertical: 8,
                    ),
                    decoration: BoxDecoration(
                      color: Color(p.lightAccentArgb),
                      borderRadius: BorderRadius.circular(8),
                    ),
                    child: Text(
                      'Accent',
                      style: TextStyle(
                        color: Color(p.darkSurfaceArgb),
                        fontWeight: FontWeight.bold,
                      ),
                    ),
                  ),
                ],
              ),
            ),
            const SizedBox(height: 12),

            Wrap(
              spacing: 12,
              runSpacing: 12,
              children: [
                _SwatchCard(label: 'dominant', argb: p.dominantArgb),
                _SwatchCard(label: 'vibrant', argb: p.vibrantArgb),
                _SwatchCard(label: 'muted', argb: p.mutedArgb),
                _SwatchCard(label: 'darkSurface', argb: p.darkSurfaceArgb),
                _SwatchCard(label: 'lightAccent', argb: p.lightAccentArgb),
                _SwatchCard(label: 'onDarkSurface', argb: p.onDarkSurfaceArgb),
              ],
            ),
          ],
        );
      },
    );
  }
}

final class _SwatchCard extends StatelessWidget {
  const _SwatchCard({required this.label, required this.argb});

  final String label;
  final int argb;

  @override
  Widget build(BuildContext context) {
    final hex = TrackPalette.toHexRgb(argb);
    return SizedBox(
      width: 170,
      child: Card(
        clipBehavior: Clip.antiAlias,
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Container(height: 64, color: Color(argb)),
            Padding(
              padding: const EdgeInsets.all(10),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(label, style: Theme.of(context).textTheme.titleSmall),
                  const SizedBox(height: 2),
                  SelectableText(
                    hex,
                    style: const TextStyle(
                      fontFamily: 'monospace',
                      fontSize: 13,
                    ),
                  ),
                ],
              ),
            ),
          ],
        ),
      ),
    );
  }
}
