/// Debug screen for `SettingsState` — WEB_REMIX cookie auth, 10-band EQ, loudness normalization,
/// and Watchtime Reporting dev gate (`CONTRACTS.md` §6.9, §8).
///
/// Ownership: `lib/ui_debug/screens/`. Never imports `lib/core/`.
library;

import 'package:material_ui/material_ui.dart';
import 'package:ytmusic_client/state/commands.dart';
import 'package:ytmusic_client/state/models/models.dart';
import 'package:ytmusic_client/state/settings_state.dart';

final class SettingsDebugScreen extends StatefulWidget {
  const SettingsDebugScreen({
    super.key,
    required this.state,
    required this.watchtimeBuildFlagEnabled,
  });

  final SettingsState state;
  final bool watchtimeBuildFlagEnabled;

  @override
  State<SettingsDebugScreen> createState() => _SettingsDebugScreenState();
}

final class _SettingsDebugScreenState extends State<SettingsDebugScreen> {
  final TextEditingController _cookieController = TextEditingController();
  String? _webViewMessage;

  @override
  void dispose() {
    _cookieController.dispose();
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

  Future<void> _openWebViewSignIn() async {
    setState(() {
      _webViewMessage = null;
    });

    if (!widget.state.supportsGoogleSignIn) {
      setState(() {
        _webViewMessage = 'Native Google sign-in window is unavailable on this platform. Use Manual Cookie Import below.';
      });
      return;
    }

    final result = await widget.state.signInWithGoogle(
      windowTitle: 'Sona — Sign in with Google',
    );
    if (!mounted) return;
    setState(() {
      _webViewMessage = switch (result) {
        CommandSuccess<bool>(value: true) => 'Captured cookies from native WebView2 sign-in and saved to secure storage.',
        CommandSuccess<bool>(value: false) => 'Sign-in window cancelled.',
        CommandSuccess() => 'Captured cookies from native WebView2 sign-in and saved to secure storage.',
        CommandFailure() => 'WebView2 sign-in failed: ${_formatResult(result)}',
      };
    });
  }

  Future<void> _importManualCookies() async {
    final raw = _cookieController.text;
    final result = await widget.state.importCookieHeader(raw);
    if (result.ok) {
      _cookieController.clear();
    }
  }

  @override
  Widget build(BuildContext context) {
    return AnimatedBuilder(
      animation: widget.state,
      builder: (context, _) {
        final auth = widget.state.authStatus;
        final eq = widget.state.equalizer;
        final selectedPresetName =
            EqualizerPresets.byName(eq.presetName)?.name ?? '__custom__';

        return ListView(
          padding: const EdgeInsets.all(16),
          children: [
            Text('Settings', style: Theme.of(context).textTheme.headlineSmall),
            const SizedBox(height: 6),
            Text('Scheduled: ${widget.state.phaseLabel}'),
            const SizedBox(height: 16),
            // 10-Band Equalizer
            Text(
              '10-Band Equalizer (31 Hz – 16 kHz)',
              style: Theme.of(context).textTheme.titleMedium,
            ),
            SwitchListTile(
              contentPadding: EdgeInsets.zero,
              title: const Text('Enable Equalizer'),
              subtitle: Text(
                'Preset: ${eq.presetName ?? "Custom"} (applies live to mpv af)',
              ),
              value: eq.enabled,
              onChanged: (enabled) {
                widget.state.setEqualizer(eq.copyWith(enabled: enabled));
              },
            ),
            Row(
              children: [
                const Text('Preset: '),
                const SizedBox(width: 8),
                DropdownButton<String>(
                  value: selectedPresetName,
                  items: [
                    for (final preset in EqualizerPresets.all)
                      DropdownMenuItem<String>(
                        value: preset.name,
                        child: Text(preset.name),
                      ),
                    if (selectedPresetName == '__custom__')
                      const DropdownMenuItem<String>(
                        value: '__custom__',
                        child: Text('Custom'),
                      ),
                  ],
                  onChanged: (name) {
                    final preset = EqualizerPresets.byName(name);
                    if (preset != null) {
                      widget.state.setEqualizer(
                        preset.toSettings(enabled: eq.enabled),
                      );
                    }
                  },
                ),
                const SizedBox(width: 12),
                OutlinedButton(
                  onPressed: () {
                    widget.state.setEqualizer(
                      EqualizerPresets.flat.toSettings(enabled: eq.enabled),
                    );
                  },
                  child: const Text('Reset to Flat'),
                ),
              ],
            ),
            const SizedBox(height: 8),
            for (var i = 0; i < kEqualizerBandFrequenciesHz.length; i++)
              Row(
                children: [
                  SizedBox(
                    width: 56,
                    child: Text('${kEqualizerBandLabels[i]} Hz'),
                  ),
                  Expanded(
                    child: Slider(
                      value: eq.bandGainsDb[i].clamp(
                        kEqMinGainDb,
                        kEqMaxGainDb,
                      ),
                      min: kEqMinGainDb,
                      max: kEqMaxGainDb,
                      divisions: 48,
                      onChanged: (gain) {
                        widget.state.setEqualizer(eq.withBandGain(i, gain));
                      },
                    ),
                  ),
                  SizedBox(
                    width: 64,
                    child: Text(
                      '${eq.bandGainsDb[i] >= 0 ? "+" : ""}${eq.bandGainsDb[i].toStringAsFixed(1)} dB',
                      textAlign: TextAlign.right,
                    ),
                  ),
                ],
              ),
            const Divider(height: 24),
            // Loudness Normalization & Watchtime Gate
            Text(
              'Audio Normalization & Telemetry Gates',
              style: Theme.of(context).textTheme.titleMedium,
            ),
            SwitchListTile(
              contentPadding: EdgeInsets.zero,
              title: const Text('Loudness Normalization'),
              subtitle: const Text(
                'Applies bounded volume trim from InnerTube loudnessDb via mpv af',
              ),
              value: widget.state.loudnessNormalizationEnabled,
              onChanged: (enabled) {
                widget.state.setLoudnessNormalization(enabled);
              },
            ),
            SwitchListTile(
              contentPadding: EdgeInsets.zero,
              title: const Text('Watchtime Reporting (Dev Gate)'),
              subtitle: Text(
                'Default OFF until live-capture parity is verified. '
                'Build flag --dart-define=WATCHTIME=${widget.watchtimeBuildFlagEnabled ? "on" : "off"}.',
              ),
              value: widget.state.watchtimeReportingEnabled,
              onChanged: (enabled) {
                widget.state.setWatchtimeReporting(enabled);
              },
            ),
            const Divider(height: 24),
            // WEB_REMIX Cookie Auth
            Text(
              'WEB_REMIX Cookie Auth',
              style: Theme.of(context).textTheme.titleMedium,
            ),
            const SizedBox(height: 6),
            Text(
              'Status: ${auth.isAuthenticated ? "Signed in (SAPISIDHASH)" : "Anonymous"}',
            ),
            Text(
              'Cookies stored: ${auth.cookieCount} '
              '(SAPISID=${auth.hasSapisid}, 1P=${auth.has1pSapisid}, 3P=${auth.has3pSapisid})',
            ),
            const SizedBox(height: 12),
            Wrap(
              spacing: 8,
              runSpacing: 8,
              children: [
                FilledButton(
                  onPressed: _openWebViewSignIn,
                  child: const Text('Embedded WebView Sign-In'),
                ),
                OutlinedButton(
                  onPressed: () {
                    widget.state.clearAuth();
                  },
                  child: const Text('Clear Auth / Sign Out'),
                ),
              ],
            ),
            if (_webViewMessage != null) ...[
              const SizedBox(height: 8),
              Text(_webViewMessage!),
            ],
            const SizedBox(height: 16),
            TextField(
              controller: _cookieController,
              maxLines: 3,
              decoration: const InputDecoration(
                border: OutlineInputBorder(),
                labelText: 'Manual Cookie Import (paste browser Cookie header)',
                hintText: 'SAPISID=...; __Secure-3PAPISID=...; SID=...;',
              ),
            ),
            const SizedBox(height: 8),
            Align(
              alignment: Alignment.centerLeft,
              child: OutlinedButton(
                onPressed: _importManualCookies,
                child: const Text('Import Cookie Header'),
              ),
            ),
            const SizedBox(height: 16),
            Text(
              'Last CommandResult: ${_formatResult(widget.state.lastResult)}',
            ),
          ],
        );
      },
    );
  }
}
