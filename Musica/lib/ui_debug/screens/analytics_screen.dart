/// Debug screen for `AnalyticsState` (`CONTRACTS.md` §6.6, §8).
///
/// Ownership: `lib/ui_debug/screens/`. Never imports `lib/core/`.
library;

import 'package:material_ui/material_ui.dart';
import 'package:ytmusic_client/state/analytics_state.dart';
import 'package:ytmusic_client/state/commands.dart';
import 'package:ytmusic_client/state/models/models.dart';

final class AnalyticsDebugScreen extends StatelessWidget {
  const AnalyticsDebugScreen({super.key, required this.state});

  final AnalyticsState state;

  static String _fmtDurationWithMs(Duration d) {
    final totalMs = d.inMilliseconds < 0 ? 0 : d.inMilliseconds;
    final totalSecs = totalMs ~/ 1000;
    final hours = totalSecs ~/ 3600;
    final mins = (totalSecs % 3600) ~/ 60;
    final secs = totalSecs % 60;
    final formatted = hours > 0
        ? '${hours}h ${mins}m ${secs}s'
        : (mins > 0 ? '${mins}m ${secs}s' : '${secs}s');
    return '$formatted (${totalMs}ms)';
  }

  static String _fmtResult(CommandResult? result) {
    return switch (result) {
      null => 'none',
      CommandSuccess(:final value) =>
        value is AnalyticsSummary
            ? 'CommandSuccess(plays=${value.plays}, activeMs=${value.totalListenedMs})'
            : 'CommandSuccess($value)',
      CommandFailure(:final failure) =>
        'CommandFailure(${failure.runtimeType}: ${failure.userMessage})',
    };
  }

  static String _fmtTimestamp(int epochMs) {
    final dt = DateTime.fromMillisecondsSinceEpoch(epochMs, isUtc: true);
    return dt.toIso8601String().replaceFirst('T', ' ').substring(0, 19);
  }

  @override
  Widget build(BuildContext context) {
    return AnimatedBuilder(
      animation: state,
      builder: (context, _) {
        final summary = state.current;
        final activeTimeframe = state.timeframe;

        return ListView(
          padding: const EdgeInsets.all(16),
          children: [
            Row(
              children: [
                Text(
                  'Analytics',
                  style: Theme.of(context).textTheme.headlineSmall,
                ),
                const Spacer(),
                FilledButton(
                  onPressed: state.loading ? null : state.refresh,
                  child: Text(state.loading ? 'Loading...' : 'Refresh'),
                ),
              ],
            ),
            const SizedBox(height: 6),
            Text(
              'DB: ${state.databasePath ?? "unopened"} | '
              'schema v${state.schemaVersion} | '
              'device=${state.deviceId ?? "-"} | '
              'cached tracks=${state.cachedTrackCount}',
              style: Theme.of(context).textTheme.bodySmall,
            ),
            const SizedBox(height: 4),
            Text(
              'Last CommandResult: ${_fmtResult(state.lastResult)}',
              style: Theme.of(context).textTheme.bodySmall,
            ),
            const SizedBox(height: 12),
            // Timeframe Selector
            Wrap(
              spacing: 8,
              runSpacing: 8,
              children: [
                for (final tf in const [
                  AnalyticsTimeframe.last7Days,
                  AnalyticsTimeframe.last30Days,
                  AnalyticsTimeframe.allTime,
                ])
                  ChoiceChip(
                    label: Text(tf.label),
                    selected: activeTimeframe == tf,
                    onSelected: (_) {
                      state.setTimeframe(tf);
                    },
                  ),
              ],
            ),
            const Divider(height: 24),
            // Summary Metrics Block
            Text(
              'Summary (${activeTimeframe.label})',
              style: Theme.of(context).textTheme.titleMedium,
            ),
            const SizedBox(height: 8),
            Text(
              'Total Listened: ${_fmtDurationWithMs(summary.activeListening)}',
            ),
            Text(
              'Sessions: ${summary.sessionCount} | '
              'Unique Tracks: ${summary.uniqueTracksCount} | '
              'Unique Artists: ${summary.uniqueArtistsCount}',
            ),
            Text(
              'Completed: ${summary.completedCount} '
              '(${(summary.completionRate * 100).toStringAsFixed(1)}%) | '
              'Skipped: ${summary.skippedCount} | '
              'Offline: ${summary.offlinePlays}',
            ),
            Text('Active Streak: ${summary.currentStreakDays} day(s)'),
            if (summary.sources.isNotEmpty) ...[
              const SizedBox(height: 8),
              Wrap(
                spacing: 8,
                runSpacing: 6,
                children: [
                  for (final src in summary.sources)
                    Chip(
                      label: Text(
                        '${src.source.name}: ${src.plays}x (${_fmtDurationWithMs(src.activeListening)})',
                      ),
                    ),
                ],
              ),
            ],
            const Divider(height: 24),
            // Top Tracks
            Text(
              'Top Tracks (${summary.topTracks.length})',
              style: Theme.of(context).textTheme.titleMedium,
            ),
            const SizedBox(height: 6),
            if (summary.topTracks.isEmpty)
              const Text('No listening sessions recorded yet.')
            else
              for (var i = 0; i < summary.topTracks.length; i++)
                ListTile(
                  dense: true,
                  contentPadding: EdgeInsets.zero,
                  leading: Text('#${i + 1}'),
                  title: Text(summary.topTracks[i].title),
                  subtitle: Text(
                    '${summary.topTracks[i].artistLabel} • ${summary.topTracks[i].videoId}',
                  ),
                  trailing: Text(
                    '${summary.topTracks[i].plays}x | '
                    '${_fmtDurationWithMs(summary.topTracks[i].activeListening)}',
                  ),
                ),
            const Divider(height: 24),
            // Top Artists
            Text(
              'Top Artists (${summary.topArtists.length})',
              style: Theme.of(context).textTheme.titleMedium,
            ),
            const SizedBox(height: 6),
            if (summary.topArtists.isEmpty)
              const Text('No artists recorded yet.')
            else
              for (var i = 0; i < summary.topArtists.length; i++)
                ListTile(
                  dense: true,
                  contentPadding: EdgeInsets.zero,
                  leading: Text('#${i + 1}'),
                  title: Text(summary.topArtists[i].artistName),
                  subtitle: Text(
                    '${summary.topArtists[i].plays} session(s) • '
                    '${summary.topArtists[i].uniqueTracks} unique track(s)',
                  ),
                  trailing: Text(
                    _fmtDurationWithMs(summary.topArtists[i].activeListening),
                  ),
                ),
            const Divider(height: 24),
            // Daily Breakdown
            Text(
              'Daily Breakdown (${summary.dailyBuckets.length} day(s))',
              style: Theme.of(context).textTheme.titleMedium,
            ),
            const SizedBox(height: 6),
            if (summary.dailyBuckets.isEmpty)
              const Text('No daily listening buckets yet.')
            else
              for (final day in summary.dailyBuckets)
                Padding(
                  padding: const EdgeInsets.symmetric(vertical: 2),
                  child: Row(
                    mainAxisAlignment: MainAxisAlignment.spaceBetween,
                    children: [
                      Text('${day.dayKey} (${day.sessions} session(s))'),
                      Text(_fmtDurationWithMs(day.activeListening)),
                    ],
                  ),
                ),
            const Divider(height: 24),
            // Recent Sessions
            Text(
              'Recent Sessions (${summary.recentSessions.length})',
              style: Theme.of(context).textTheme.titleMedium,
            ),
            const SizedBox(height: 6),
            if (summary.recentSessions.isEmpty)
              const Text('No sessions in this range.')
            else
              for (final session in summary.recentSessions)
                ListTile(
                  dense: true,
                  contentPadding: EdgeInsets.zero,
                  title: Text(session.title),
                  subtitle: Text(
                    '${session.artistLabel ?? "Unknown artist"} | '
                    '${session.listenedMs}ms / ${session.trackDurationMs}ms | '
                    '${session.source.name} | ${_fmtTimestamp(session.startedAtMs)} UTC',
                  ),
                  trailing: Chip(label: Text(session.outcome.name)),
                ),
          ],
        );
      },
    );
  }
}
