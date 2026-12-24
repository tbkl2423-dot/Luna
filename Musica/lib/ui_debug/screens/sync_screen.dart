/// Debug screen for PocketBase cross-device `SyncState` (`CONTRACTS.md` §6.9, §8).
///
/// Ownership: `lib/ui_debug/screens/`. Uses `package:material_ui/material_ui.dart`.
/// NEVER imports `lib/core/`.
library;

import 'package:material_ui/material_ui.dart';
import 'package:ytmusic_client/state/commands.dart';
import 'package:ytmusic_client/state/models/models.dart';
import 'package:ytmusic_client/state/sync_state.dart';

final class SyncDebugScreen extends StatefulWidget {
  const SyncDebugScreen({super.key, required this.state});

  final SyncState state;

  @override
  State<SyncDebugScreen> createState() => _SyncDebugScreenState();
}

final class _SyncDebugScreenState extends State<SyncDebugScreen> {
  final TextEditingController _urlController = TextEditingController();
  final TextEditingController _emailController = TextEditingController();
  final TextEditingController _passwordController = TextEditingController();
  bool _hydratedFromState = false;

  @override
  void initState() {
    super.initState();
    _syncFieldsFromState();
  }

  @override
  void dispose() {
    _urlController.dispose();
    _emailController.dispose();
    _passwordController.dispose();
    super.dispose();
  }

  void _syncFieldsFromState() {
    if (_hydratedFromState) {
      return;
    }
    final url = widget.state.serverUrl;
    final email = widget.state.signedInEmail;
    if (url != null && url.isNotEmpty) {
      _urlController.text = url;
      _hydratedFromState = true;
    }
    if (email != null && email.isNotEmpty) {
      _emailController.text = email;
      _hydratedFromState = true;
    }
  }

  String _formatCommandResult(CommandResult? result) {
    return switch (result) {
      null => 'none',
      CommandSuccess(:final value) => 'OK (${value ?? "void"})',
      CommandFailure(:final failure) =>
        'FAIL [${failure.runtimeType}]: ${failure.userMessage}',
    };
  }

  String _formatDateTime(DateTime? dt) {
    if (dt == null) return 'never';
    return dt.toLocal().toIso8601String();
  }

  @override
  Widget build(BuildContext context) {
    return AnimatedBuilder(
      animation: widget.state,
      builder: (context, _) {
        _syncFieldsFromState();
        final s = widget.state;
        final run = s.lastSyncResult;
        final isSyncing = s.phase == SyncPhase.syncing;

        return ListView(
          padding: const EdgeInsets.all(16),
          children: [
            Text(
              'PocketBase Cross-Device Sync',
              style: Theme.of(context).textTheme.titleLarge,
            ),
            const SizedBox(height: 4),
            Text(s.phaseLabel, style: Theme.of(context).textTheme.bodySmall),
            const SizedBox(height: 16),

            // ---------------------------------------------------------------
            // 1. Server & Auth Section
            // ---------------------------------------------------------------
            Card(
              child: Padding(
                padding: const EdgeInsets.all(14),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [
                    Text(
                      'Server & Authentication',
                      style: Theme.of(context).textTheme.titleMedium,
                    ),
                    const SizedBox(height: 8),
                    TextField(
                      controller: _urlController,
                      decoration: const InputDecoration(
                        labelText: 'PocketBase Server URL',
                        hintText:
                            'http://127.0.0.1:8090 or https://pb.example.com',
                        border: OutlineInputBorder(),
                        isDense: true,
                      ),
                    ),
                    const SizedBox(height: 8),
                    Wrap(
                      spacing: 8,
                      runSpacing: 8,
                      children: [
                        FilledButton(
                          onPressed: isSyncing
                              ? null
                              : () => s.setServerUrl(_urlController.text),
                          child: const Text('Save URL'),
                        ),
                        OutlinedButton(
                          onPressed: isSyncing
                              ? null
                              : () async {
                                  final typed = _urlController.text.trim();
                                  if (typed.isNotEmpty &&
                                      typed != (s.serverUrl ?? '')) {
                                    await s.setServerUrl(typed);
                                  }
                                  await s.testConnection();
                                },
                          child: const Text('Test Connection'),
                        ),
                      ],
                    ),
                    const Divider(height: 24),
                    Text(
                      s.isAuthenticated
                          ? 'Auth: Signed in as ${s.signedInEmail ?? "(unknown)"} '
                                '(user=${s.signedInUserId ?? "-"})'
                          : 'Auth: Signed out (PocketBase token stored only in secure storage)',
                      style: Theme.of(context).textTheme.bodyMedium,
                    ),
                    const SizedBox(height: 8),
                    TextField(
                      controller: _emailController,
                      decoration: const InputDecoration(
                        labelText: 'Account Email',
                        border: OutlineInputBorder(),
                        isDense: true,
                      ),
                    ),
                    const SizedBox(height: 8),
                    TextField(
                      controller: _passwordController,
                      obscureText: true,
                      decoration: const InputDecoration(
                        labelText: 'Password',
                        border: OutlineInputBorder(),
                        isDense: true,
                      ),
                    ),
                    const SizedBox(height: 8),
                    Wrap(
                      spacing: 8,
                      runSpacing: 8,
                      children: [
                        FilledButton(
                          onPressed: isSyncing
                              ? null
                              : () async {
                                  final typedUrl = _urlController.text.trim();
                                  if (typedUrl.isNotEmpty &&
                                      typedUrl != (s.serverUrl ?? '')) {
                                    await s.setServerUrl(typedUrl);
                                  }
                                  final res = await s.signIn(
                                    _emailController.text,
                                    _passwordController.text,
                                  );
                                  if (res.ok) {
                                    _passwordController.clear();
                                  }
                                },
                          child: const Text('Sign In'),
                        ),
                        OutlinedButton(
                          onPressed: (!s.isAuthenticated || isSyncing)
                              ? null
                              : () => s.signOut(),
                          child: const Text('Sign Out'),
                        ),
                      ],
                    ),
                  ],
                ),
              ),
            ),
            const SizedBox(height: 12),

            // ---------------------------------------------------------------
            // 2. Sync Controls Section
            // ---------------------------------------------------------------
            Card(
              child: Padding(
                padding: const EdgeInsets.all(14),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [
                    Row(
                      children: [
                        Text(
                          'Sync Controls',
                          style: Theme.of(context).textTheme.titleMedium,
                        ),
                        const Spacer(),
                        Chip(label: Text('Status: ${s.phase.name}')),
                      ],
                    ),
                    const SizedBox(height: 8),
                    Wrap(
                      spacing: 16,
                      runSpacing: 6,
                      children: [
                        Text('Device ID: ${s.deviceId ?? "-"}'),
                        Text(
                          'Pending play_events: ${s.pendingPlayEventsCount}',
                        ),
                        Text('Last sync: ${_formatDateTime(s.lastSyncAt)}'),
                      ],
                    ),
                    const SizedBox(height: 10),
                    SwitchListTile(
                      contentPadding: EdgeInsets.zero,
                      title: const Text('Auto-Sync'),
                      subtitle: const Text(
                        'Automatically sync on startup and after analytics/settings updates',
                      ),
                      value: s.autoSyncEnabled,
                      onChanged: (v) => s.setAutoSync(v),
                    ),
                    const SizedBox(height: 8),
                    Wrap(
                      spacing: 8,
                      runSpacing: 8,
                      children: [
                        FilledButton(
                          onPressed: isSyncing ? null : () => s.syncNow(),
                          child: Text(isSyncing ? 'Syncing...' : 'Sync Now'),
                        ),
                        OutlinedButton(
                          onPressed: () => s.refreshPendingCount(),
                          child: const Text('Refresh Pending'),
                        ),
                      ],
                    ),
                  ],
                ),
              ),
            ),
            const SizedBox(height: 12),

            // ---------------------------------------------------------------
            // 3. Last Sync Result & Diagnostics
            // ---------------------------------------------------------------
            Card(
              child: Padding(
                padding: const EdgeInsets.all(14),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [
                    Text(
                      'Last Sync Result & Diagnostics',
                      style: Theme.of(context).textTheme.titleMedium,
                    ),
                    const SizedBox(height: 8),
                    Text('Last Command: ${_formatCommandResult(s.lastResult)}'),
                    const SizedBox(height: 6),
                    if (run == null)
                      const Text('No sync run recorded in this session yet.')
                    else ...[
                      Text(
                        'Outcome: ${run.ok ? "OK" : (run.skipped ? "SKIPPED" : "ERROR")}',
                      ),
                      Text('Pushed play_events: ${run.pushedPlayEvents}'),
                      Text('Pulled play_events: ${run.pulledPlayEvents}'),
                      Text('LWW settings action: ${run.settingsAction.name}'),
                      if (run.errorMessage != null)
                        Text('Error: ${run.errorMessage}'),
                    ],
                    if (s.status.lastError != null &&
                        s.status.lastError != run?.errorMessage) ...[
                      const SizedBox(height: 4),
                      Text('Last status error: ${s.status.lastError}'),
                    ],
                    const Divider(height: 20),
                    Text(
                      'Recent Sync Logs (${s.recentLogs.length}/20)',
                      style: Theme.of(context).textTheme.titleSmall,
                    ),
                    const SizedBox(height: 6),
                    if (s.recentLogs.isEmpty)
                      const Text('(no log entries yet)')
                    else
                      ...s.recentLogs.reversed.map(
                        (line) => Padding(
                          padding: const EdgeInsets.symmetric(vertical: 2),
                          child: SelectableText(
                            line,
                            style: const TextStyle(
                              fontFamily: 'monospace',
                              fontSize: 12,
                            ),
                          ),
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
