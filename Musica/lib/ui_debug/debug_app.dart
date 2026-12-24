/// Minimal Phase 0-6 debug acceptance harness (`CONTRACTS.md` §8).
///
/// Ownership: `lib/ui_debug/`. Flat, unstyled `MaterialApp` consuming `AppState`
/// via constructor injection only. NEVER imports `lib/core/`.
library;

import 'package:flutter/foundation.dart' show defaultTargetPlatform;
import 'package:material_ui/material_ui.dart';
import 'package:ytmusic_client/state/app_state.dart';
import 'package:ytmusic_client/ui_debug/screens/analytics_screen.dart';
import 'package:ytmusic_client/ui_debug/screens/downloads_screen.dart';
import 'package:ytmusic_client/ui_debug/screens/home_feed_screen.dart';
import 'package:ytmusic_client/ui_debug/screens/links_screen.dart';
import 'package:ytmusic_client/ui_debug/screens/lyrics_screen.dart';
import 'package:ytmusic_client/ui_debug/screens/palette_screen.dart';
import 'package:ytmusic_client/ui_debug/screens/playback_screen.dart';
import 'package:ytmusic_client/ui_debug/screens/queue_screen.dart';
import 'package:ytmusic_client/ui_debug/screens/settings_screen.dart';
import 'package:ytmusic_client/ui_debug/screens/sync_screen.dart';

final class DebugApp extends StatelessWidget {
  const DebugApp({super.key, required this.appState});

  final AppState appState;

  @override
  Widget build(BuildContext context) {
    return MaterialApp(
      title: 'ytmusic_client [DEBUG HARNESS]',
      home: _DebugShell(appState: appState),
    );
  }
}

final class _DebugShell extends StatefulWidget {
  const _DebugShell({required this.appState});

  final AppState appState;

  @override
  State<_DebugShell> createState() => _DebugShellState();
}

final class _DebugShellState extends State<_DebugShell> {
  static const int _playbackTabIndex = 0;
  static const int _queueTabIndex = 2;
  static const int _downloadsTabIndex = 6;

  static const List<String> _screenNames = [
    'Playback',
    'HomeFeed',
    'Queue',
    'Lyrics',
    'Palette',
    'Analytics',
    'Downloads',
    'Links',
    'Settings',
    'Sync',
  ];

  int _selectedIndex = 0;

  void _selectTab(int index) {
    setState(() {
      _selectedIndex = index;
    });
  }

  Widget _buildSelectedScreen() {
    final app = widget.appState;
    return switch (_selectedIndex) {
      0 => PlaybackDebugScreen(
        state: app.playback,
        queueState: app.queue,
        downloadsState: app.downloads,
      ),
      1 => HomeFeedDebugScreen(
        state: app.home,
        queueState: app.queue,
        playbackState: app.playback,
        downloadsState: app.downloads,
        onOpenQueue: () => _selectTab(_queueTabIndex),
        onOpenPlayback: () => _selectTab(_playbackTabIndex),
      ),
      2 => QueueDebugScreen(
        state: app.queue,
        playbackState: app.playback,
        downloadsState: app.downloads,
        onOpenPlayback: () => _selectTab(_playbackTabIndex),
      ),
      3 => LyricsDebugScreen(state: app.lyrics),
      4 => PaletteDebugScreen(state: app.palette),
      5 => AnalyticsDebugScreen(state: app.analytics),
      6 => DownloadsDebugScreen(
        state: app.downloads,
        playbackState: app.playback,
        onOpenPlayback: () => _selectTab(_playbackTabIndex),
      ),
      7 => LinksDebugScreen(
        state: app.links,
        onOpenPlayback: () => _selectTab(_playbackTabIndex),
        onOpenQueue: () => _selectTab(_queueTabIndex),
        onOpenDownloads: () => _selectTab(_downloadsTabIndex),
      ),
      8 => SettingsDebugScreen(
        state: app.settings,
        watchtimeBuildFlagEnabled: app.bootstrapInfo.watchtimeBuildFlagEnabled,
      ),
      9 => SyncDebugScreen(state: app.sync),
      _ => PlaybackDebugScreen(
        state: app.playback,
        queueState: app.queue,
        downloadsState: app.downloads,
      ),
    };
  }

  @override
  Widget build(BuildContext context) {
    final info = widget.appState.bootstrapInfo;
    return Scaffold(
      appBar: AppBar(
        title: Text('ytmusic_client Debug — ${_screenNames[_selectedIndex]}'),
      ),
      body: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          AnimatedBuilder(
            animation: Listenable.merge([
              widget.appState.settings,
              widget.appState.playback,
            ]),
            builder: (context, _) {
              final auth = widget.appState.settings.authStatus;
              final pb = widget.appState.playback.snapshot;
              return Container(
                padding: const EdgeInsets.symmetric(
                  horizontal: 16,
                  vertical: 10,
                ),
                color: Theme.of(context).colorScheme.surfaceContainerHighest,
                child: Wrap(
                  spacing: 16,
                  runSpacing: 4,
                  children: [
                    Text('Mode: UI=${info.uiMode.name}'),
                    Text('Platform: ${defaultTargetPlatform.name}'),
                    Text('AppState.init: ${info.initialized}'),
                    Text(
                      'Auth: ${auth.kind.name} (cookies=${auth.cookieCount})',
                    ),
                    Text(
                      'Phase: ${pb.phase.name} (mpv#${pb.engineInstanceId})',
                    ),
                    Text(
                      'Watchtime gate: setting=${widget.appState.settings.watchtimeReportingEnabled}, '
                      'define=${info.watchtimeBuildFlagEnabled}',
                    ),
                  ],
                ),
              );
            },
          ),
          const Divider(height: 1),
          SizedBox(
            height: 48,
            child: ListView.separated(
              scrollDirection: Axis.horizontal,
              padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 6),
              itemCount: _screenNames.length,
              separatorBuilder: (_, _) => const SizedBox(width: 8),
              itemBuilder: (context, index) {
                final selected = index == _selectedIndex;
                return ChoiceChip(
                  label: Text(_screenNames[index]),
                  selected: selected,
                  onSelected: (_) => _selectTab(index),
                );
              },
            ),
          ),
          const Divider(height: 1),
          Expanded(child: _buildSelectedScreen()),
        ],
      ),
    );
  }
}
