/// Listening Statistics Dashboard matching `docsui_reference.html` (Screenshot #4).
///
/// Ownership: `lib/ui/screens/`. Uses `package:material_ui/material_ui.dart` and `lib/state/` only.
/// NEVER imports `lib/core/`.
library;

import 'dart:async';
import 'dart:math' as math;

import 'package:material_ui/material_ui.dart';
import 'package:ytmusic_client/ui/widgets/motion/feed_entrance.dart';
import 'package:ytmusic_client/ui/widgets/motion/notice_stack.dart';
import 'package:ytmusic_client/state/analytics_state.dart';
import 'package:ytmusic_client/state/app_state.dart';
import 'package:ytmusic_client/state/models/models.dart';
import 'package:ytmusic_client/ui/i18n/app_strings.dart';
import 'package:ytmusic_client/ui/theme/app_theme.dart';
import 'package:ytmusic_client/ui/theme/sona_icons.dart';
import 'package:ytmusic_client/ui/theme/formatters.dart';
import 'package:ytmusic_client/ui/widgets/analytics_account_filter.dart';
import 'package:ytmusic_client/ui/widgets/motion/sliding_tabs.dart';
import 'package:ytmusic_client/ui/widgets/profile_avatar.dart';
import 'package:ytmusic_client/ui/widgets/status_pill.dart';
import 'package:ytmusic_client/ui/widgets/track_actions.dart';
import 'package:ytmusic_client/ui/widgets/track_artwork.dart';

final class AnalyticsScreen extends StatefulWidget {
  const AnalyticsScreen({
    super.key,
    required this.appState,
    required this.strings,
  });

  final AppState appState;
  final AppStrings strings;

  @override
  State<AnalyticsScreen> createState() => _AnalyticsScreenState();
}

final class _AnalyticsScreenState extends State<AnalyticsScreen> {
  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (mounted) {
        widget.appState.analytics.refresh();
      }
    });
  }

  @override
  Widget build(BuildContext context) {
    final app = widget.appState;
    final strings = widget.strings;

    return AnimatedBuilder(
      animation: Listenable.merge([app.analytics, app.palette, app.settings]),
      builder: (context, _) {
        final analytics = app.analytics;
        final summary = analytics.current;
        final palette = AppPaletteColors.of(context, app.palette.palette);
        final width = MediaQuery.sizeOf(context).width;
        final isWide = width >= 780;
        final horizontalPad = isWide ? 28.0 : 14.0;
        final completionPct = (summary.completionRate * 100).round();

        return FeedEntrance(
          padding: EdgeInsets.fromLTRB(horizontalPad, 4, horizontalPad, 40),
          children: [
            // Header + White-active Timeframe Segmented Pill
            Wrap(
              spacing: 12,
              runSpacing: 12,
              alignment: WrapAlignment.spaceBetween,
              crossAxisAlignment: WrapCrossAlignment.center,
              children: [
                Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      strings.analyticsTitle,
                      style: const TextStyle(
                        fontSize: 30,
                        fontWeight: FontWeight.w700,
                        letterSpacing: -0.9,
                        color: AppColors.textPrimary,
                      ),
                    ),
                    const SizedBox(height: 4),
                    Text(
                      strings.analyticsSubtitle,
                      style: const TextStyle(
                        fontSize: 14,
                        color: AppColors.textMuted,
                      ),
                    ),
                  ],
                ),
                Wrap(
                  spacing: 10,
                  runSpacing: 8,
                  crossAxisAlignment: WrapCrossAlignment.center,
                  children: [
                    if (app.settings.accounts.isNotEmpty ||
                        analytics.cuentasAjenas.isNotEmpty)
                      AnalyticsAccountFilter(
                        key: const Key('analytics-account-scope'),
                        settings: app.settings,
                        otras: analytics.cuentasAjenas,
                        otraActiva: analytics.cuentaAjenaActiva,
                        strings: strings,
                        selectedId: analytics.selectedAccountId,
                        onSelected: analytics.selectAccount,
                      ),
                    SlidingTabs<AnalyticsTimeframe>(
                      key: const Key('analytics_timeframe_sliding_tabs'),
                      selected: analytics.timeframe,
                      equalSlots: false,
                      onSelected: analytics.setTimeframe,
                      options: [
                        SlidingTabsOption(
                          value: AnalyticsTimeframe.last7Days,
                          label: strings.range7d,
                        ),
                        SlidingTabsOption(
                          value: AnalyticsTimeframe.last30Days,
                          label: strings.range30d,
                        ),
                        SlidingTabsOption(
                          value: AnalyticsTimeframe.allTime,
                          label: strings.rangeAll,
                        ),
                      ],
                    ),
                  ],
                ),
              ],
            ),
            const SizedBox(height: 24),

            if (analytics.showPerAccountAnalytics && analytics.allAccounts) ...[
              _AccountListeningBreakdownCard(
                key: const ValueKey('analytics-per-account-breakdown'),
                breakdowns: analytics.accountBreakdowns,
                strings: strings,
              ),
              const SizedBox(height: 20),
            ],
            // Lo que cuenta la propia Apple: tambien lo oido en el telefono.
            for (final r in analytics.repasos) ...[
              _RepasoCard(
                key: ValueKey('repaso-${r.nombre}'),
                appState: app,
                nombre: r.nombre,
                repaso: r.repaso,
                strings: strings,
                accentColor: palette.accent,
                isWide: isWide,
              ),
              const SizedBox(height: 20),
            ],
            // 4-Column KPI Row (Icon + Label, 28px white value, green detail line)
            LayoutBuilder(
              builder: (context, constraints) {
                final cols = constraints.maxWidth >= 680
                    ? 4
                    : (constraints.maxWidth >= 420 ? 2 : 1);
                const gap = 12.0;
                final cardWidth =
                    (constraints.maxWidth - (cols - 1) * gap) / cols;

                final cards = [
                  _KpiCard(
                    icon: SonaIcons.clock,
                    label: strings.kpiTotalTime,
                    value: strings.formatDurationLocalized(
                      summary.activeListening,
                    ),
                    detail: strings.kpiUniqueTracks(summary.uniqueTracksCount),
                  ),
                  _KpiCard(
                    icon: SonaIcons.headphones,
                    label: strings.kpiSessions,
                    value: '${summary.sessionCount}',
                    detail: strings.kpiUniqueArtists(
                      summary.uniqueArtistsCount,
                    ),
                  ),
                  _KpiCard(
                    icon: SonaIcons.flame,
                    label: strings.kpiStreak,
                    value: strings.streakValue(summary.currentStreakDays),
                    detail: strings.kpiConsecutiveDays,
                  ),
                  _KpiCard(
                    icon: SonaIcons.checkCircle,
                    label: strings.kpiCompletion,
                    value: strings.completionPercent(completionPct),
                    detail: strings.kpiSkippedOffline(
                      summary.skippedCount,
                      summary.offlinePlays,
                    ),
                  ),
                ];

                return Wrap(
                  spacing: gap,
                  runSpacing: gap,
                  children: [
                    for (final card in cards)
                      SizedBox(width: cardWidth, child: card),
                  ],
                );
              },
            ),
            const SizedBox(height: 20),

            // Daily Listening Bar Chart (220px, dashed gridlines, #33333C bars, accent peak/hover)
            _DailyListeningCard(
              buckets: summary.dailyBuckets,
              strings: strings,
              accentColor: palette.accent,
            ),
            const SizedBox(height: 20),
            // 2-Column Top Songs & Top Artists (numbered + art + right count over 4px accent mini-bar)
            if (isWide)
              Row(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Expanded(
                    child: _TopTracksCard(
                      appState: app,
                      tracks: summary.topTracks,
                      strings: strings,
                      accentColor: palette.accent,
                    ),
                  ),
                  const SizedBox(width: 16),
                  Expanded(
                    child: _TopArtistsCard(
                      appState: app,
                      artists: summary.topArtists,
                      topTracks: summary.topTracks,
                      strings: strings,
                      accentColor: palette.accent,
                    ),
                  ),
                ],
              )
            else ...[
              _TopTracksCard(
                appState: app,
                tracks: summary.topTracks,
                strings: strings,
                accentColor: palette.accent,
              ),
              const SizedBox(height: 16),
              _TopArtistsCard(
                appState: app,
                artists: summary.topArtists,
                topTracks: summary.topTracks,
                strings: strings,
                accentColor: palette.accent,
              ),
            ],
            const SizedBox(height: 20),

            if (summary.hourlyBuckets.isNotEmpty) ...[
              _DailyListeningCard(
                hourly: true,
                buckets: summary.hourlyBuckets,
                strings: strings,
                accentColor: palette.accent,
              ),
              const SizedBox(height: 20),
            ],
            // Recent Sessions (paginated through full listening history)
            _RecentSessionsCard(
              key: const Key('recent_sessions_card'),
              appState: app,
              sessions: analytics.pagedRecentSessions,
              strings: strings,
              accentColor: palette.accent,
              page: analytics.recentSessionsPage,
              totalPages: analytics.totalRecentSessionPages,
              totalSessions: analytics.totalRecentSessions,
              hasPrevious: analytics.hasPreviousSessionsPage,
              hasNext: analytics.hasNextSessionsPage,
              loadingPage: analytics.loadingSessionsPage,
              onPreviousPage: () =>
                  unawaited(analytics.previousRecentSessionsPage()),
              onNextPage: () => unawaited(analytics.nextRecentSessionsPage()),
            ),
            const SizedBox(height: 20),
            // Clear all listening statistics and history
            _ClearAllAnalyticsCard(
              strings: strings,
              onRequestClear: () =>
                  _confirmAndClearAllData(context, app, strings, palette),
            ),
          ],
        );
      },
    );
  }

  Future<void> _confirmAndClearAllData(
    BuildContext context,
    AppState app,
    AppStrings strings,
    AppPaletteColors palette,
  ) async {
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (dialogCtx) {
        return AlertDialog(
          backgroundColor: AppColors.panel,
          shape: RoundedRectangleBorder(
            borderRadius: BorderRadius.circular(14),
            side: const BorderSide(color: AppColors.borderHover),
          ),
          title: Text(
            strings.clearAllDataDialogTitle,
            style: const TextStyle(
              fontSize: 17,
              fontWeight: FontWeight.w700,
              color: AppColors.textPrimary,
            ),
          ),
          content: Text(
            strings.clearAllDataDialogMessage,
            style: const TextStyle(
              fontSize: 13.5,
              height: 1.45,
              color: AppColors.textMuted,
            ),
          ),
          actions: [
            TextButton(
              key: const Key('analytics_cancel_clear_all_data'),
              onPressed: () => Navigator.of(dialogCtx).pop(false),
              child: Text(
                strings.cancel,
                style: const TextStyle(color: AppColors.textMuted),
              ),
            ),
            FilledButton(
              key: const Key('analytics_confirm_clear_all_data'),
              style: FilledButton.styleFrom(
                backgroundColor: AppColors.danger,
                foregroundColor: Colors.white,
                shape: RoundedRectangleBorder(
                  borderRadius: BorderRadius.circular(999),
                ),
              ),
              onPressed: () => Navigator.of(dialogCtx).pop(true),
              child: Text(strings.clearAllDataConfirm),
            ),
          ],
        );
      },
    );
    if (confirmed != true || !context.mounted) return;
    final res = await app.analytics.clearAllData();
    if (!context.mounted) return;
    if (res.ok) {
      AppToastHost.show(
        context,
        message: strings.clearAllDataSuccessToast,
        icon: SonaIcons.trash,
        stripeColor: palette.accent,
      );
    }
  }
}

final class _AccountListeningBreakdownCard extends StatelessWidget {
  const _AccountListeningBreakdownCard({
    super.key,
    required this.breakdowns,
    required this.strings,
  });

  final List<AccountListeningBreakdown> breakdowns;
  final AppStrings strings;

  @override
  Widget build(BuildContext context) {
    final totalDuration = breakdowns.fold<Duration>(
      Duration.zero,
      (acc, item) => acc + item.listenedDuration,
    );

    return Container(
      padding: const EdgeInsets.all(20),
      decoration: BoxDecoration(
        color: const Color(0xFF0C0C10),
        borderRadius: BorderRadius.circular(14),
        border: Border.all(color: Colors.white.withValues(alpha: 0.08)),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      strings.listeningByAccountTitle,
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                      style: const TextStyle(
                        fontSize: 15,
                        fontWeight: FontWeight.w700,
                        letterSpacing: -0.2,
                        color: AppColors.textPrimary,
                      ),
                    ),
                    const SizedBox(height: 3),
                    Text(
                      strings.listeningByAccountSubtitle(
                        breakdowns
                            .where((a) => a.accountId != '__unassigned__')
                            .length,
                      ),
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                      style: const TextStyle(
                        fontSize: 12.5,
                        color: AppColors.textMuted,
                      ),
                    ),
                  ],
                ),
              ),
              const SizedBox(width: 12),
              Text(
                strings.formatAccountListeningDuration(totalDuration),
                style: const TextStyle(
                  fontSize: 13,
                  fontWeight: FontWeight.w600,
                  color: AppColors.textMuted,
                  fontFeatures: [FontFeature.tabularFigures()],
                ),
              ),
            ],
          ),
          const SizedBox(height: 16),
          for (var i = 0; i < breakdowns.length; i++) ...[
            if (i > 0) const SizedBox(height: 14),
            if (breakdowns[i].accountId == '__unassigned__')
              _UnassignedAccountBreakdownRow(
                item: breakdowns[i],
                strings: strings,
              )
            else
              _AccountBreakdownRow(
                item: breakdowns[i],
                fallbackIndex: i + 1,
                strings: strings,
              ),
          ],
        ],
      ),
    );
  }
}

final class _AccountBreakdownRow extends StatelessWidget {
  const _AccountBreakdownRow({
    required this.item,
    required this.fallbackIndex,
    required this.strings,
  });

  final AccountListeningBreakdown item;
  final int fallbackIndex;
  final AppStrings strings;

  @override
  Widget build(BuildContext context) {
    final displayName = item.displayName.trim().isNotEmpty
        ? item.displayName.trim()
        : strings.savedAccountName(fallbackIndex);
    final durationLabel = strings.formatAccountListeningDuration(
      item.listenedDuration,
    );
    final fillColor = item.isActive
        ? const Color(0xFFF4F4F6)
        : Colors.white.withValues(alpha: 0.28);
    final share = item.shareRatio.clamp(0.0, 1.0);

    return Column(
      key: ValueKey('analytics-account-row-${item.accountId}'),
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Row(
          children: [
            ProfileAvatar(
              size: 32,
              source: item.avatarUrl,
              initials: computeProfileInitials(
                displayName: displayName,
                email: item.handleOrEmail,
                authenticated: true,
              ),
            ),
            const SizedBox(width: 12),
            Expanded(
              child: Row(
                children: [
                  Flexible(
                    child: Text(
                      displayName,
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                      style: const TextStyle(
                        fontSize: 13.5,
                        fontWeight: FontWeight.w600,
                        color: AppColors.textPrimary,
                      ),
                    ),
                  ),
                  if (item.isActive) ...[
                    const SizedBox(width: 8),
                    Container(
                      padding: const EdgeInsets.symmetric(
                        horizontal: 7,
                        vertical: 2,
                      ),
                      decoration: BoxDecoration(
                        color: Colors.white.withValues(alpha: 0.10),
                        borderRadius: BorderRadius.circular(999),
                        border: Border.all(
                          color: Colors.white.withValues(alpha: 0.14),
                        ),
                      ),
                      child: Text(
                        strings.accountActiveBadge,
                        style: const TextStyle(
                          fontSize: 10.5,
                          fontWeight: FontWeight.w600,
                          color: Color(0xFFF4F4F6),
                        ),
                      ),
                    ),
                  ],
                ],
              ),
            ),
            const SizedBox(width: 12),
            Text(
              durationLabel,
              style: TextStyle(
                fontSize: 13,
                fontWeight: item.isActive ? FontWeight.w600 : FontWeight.w500,
                color: item.isActive
                    ? const Color(0xFFF4F4F6)
                    : AppColors.textMuted,
                fontFeatures: const [FontFeature.tabularFigures()],
              ),
            ),
          ],
        ),
        const SizedBox(height: 8),
        ClipRRect(
          borderRadius: BorderRadius.circular(999),
          child: Container(
            height: 4,
            width: double.infinity,
            color: Colors.white.withValues(alpha: 0.06),
            alignment: Alignment.centerLeft,
            child: FractionallySizedBox(
              widthFactor: share,
              child: Container(height: 4, color: fillColor),
            ),
          ),
        ),
      ],
    );
  }
}

final class _UnassignedAccountBreakdownRow extends StatelessWidget {
  const _UnassignedAccountBreakdownRow({
    required this.item,
    required this.strings,
  });

  final AccountListeningBreakdown item;
  final AppStrings strings;

  @override
  Widget build(BuildContext context) {
    final share = item.shareRatio.clamp(0.0, 1.0);
    return Column(
      key: const ValueKey('analytics-account-row-__unassigned__'),
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Row(
          children: [
            Container(
              width: 32,
              height: 32,
              decoration: BoxDecoration(
                color: Colors.white.withValues(alpha: 0.06),
                shape: BoxShape.circle,
                border: Border.all(color: Colors.white.withValues(alpha: 0.10)),
              ),
              child: const Icon(
                SonaIcons.account,
                size: 17,
                color: AppColors.textMuted,
              ),
            ),
            const SizedBox(width: 12),
            Expanded(
              child: Text(
                strings.unknownOrRemovedAccounts,
                maxLines: 1,
                overflow: TextOverflow.ellipsis,
                style: const TextStyle(
                  fontSize: 13.5,
                  fontWeight: FontWeight.w500,
                  color: AppColors.textMuted,
                ),
              ),
            ),
            const SizedBox(width: 12),
            Text(
              strings.formatAccountListeningDuration(item.listenedDuration),
              style: const TextStyle(
                fontSize: 13,
                fontWeight: FontWeight.w500,
                color: AppColors.textMuted,
                fontFeatures: [FontFeature.tabularFigures()],
              ),
            ),
          ],
        ),
        const SizedBox(height: 8),
        ClipRRect(
          borderRadius: BorderRadius.circular(999),
          child: Container(
            height: 4,
            width: double.infinity,
            color: Colors.white.withValues(alpha: 0.06),
            alignment: Alignment.centerLeft,
            child: FractionallySizedBox(
              widthFactor: share,
              child: Container(
                height: 4,
                color: Colors.white.withValues(alpha: 0.20),
              ),
            ),
          ),
        ),
      ],
    );
  }
}

final class _KpiCard extends StatelessWidget {
  const _KpiCard({
    required this.icon,
    required this.label,
    required this.value,
    required this.detail,
  });

  final IconData icon;
  final String label;
  final String value;
  final String detail;

  @override
  Widget build(BuildContext context) {
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 20, vertical: 18),
      decoration: BoxDecoration(
        color: AppColors.card,
        borderRadius: BorderRadius.circular(12),
        border: Border.all(color: AppColors.border),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              Icon(icon, size: 15, color: AppColors.textMuted),
              const SizedBox(width: 8),
              Expanded(
                child: Text(
                  label,
                  maxLines: 1,
                  overflow: TextOverflow.ellipsis,
                  style: const TextStyle(
                    fontSize: 13,
                    fontWeight: FontWeight.w600,
                    color: AppColors.textMuted,
                  ),
                ),
              ),
            ],
          ),
          const SizedBox(height: 12),
          Text(
            value,
            maxLines: 1,
            overflow: TextOverflow.ellipsis,
            style: const TextStyle(
              fontSize: 28,
              fontWeight: FontWeight.w700,
              letterSpacing: -0.8,
              color: AppColors.textPrimary,
            ),
          ),
          const SizedBox(height: 4),
          Text(
            detail,
            maxLines: 1,
            overflow: TextOverflow.ellipsis,
            style: const TextStyle(
              fontSize: 12,
              fontWeight: FontWeight.w600,
              color: AppColors.statusGreen,
            ),
          ),
        ],
      ),
    );
  }
}

final class _DailyListeningCard extends StatelessWidget {
  const _DailyListeningCard({
    this.hourly = false,
    required this.buckets,
    required this.strings,
    required this.accentColor,
  });

  final bool hourly;
  final List<DailyListeningBucket> buckets;
  final AppStrings strings;
  final Color accentColor;

  @override
  Widget build(BuildContext context) {
    final maxBars = MediaQuery.sizeOf(context).width >= 780 ? 30 : 14;
    final List<DailyListeningBucket> visible;
    if (hourly) {
      visible = buckets;
    } else {
      final newestFirst = List<DailyListeningBucket>.of(buckets)
        ..sort((a, b) => b.dayStartUtc.compareTo(a.dayStartUtc));
      visible = newestFirst
          .take(maxBars)
          .toList(growable: false)
          .reversed
          .toList(growable: false);
    }

    var maxMs = 0;
    for (final b in visible) {
      if (b.totalListenedMs > maxMs) {
        maxMs = b.totalListenedMs;
      }
    }

    final useWeekdayLabels =
        !hourly &&
        visible.isNotEmpty &&
        visible.length <= 7 &&
        visible.last.dayStartUtc.difference(visible.first.dayStartUtc).inDays <
            7;
    final denseBars = !hourly && visible.length > 14;
    final labelStep = visible.length > 22 ? 3 : (visible.length > 14 ? 2 : 1);

    return Container(
      padding: const EdgeInsets.all(20),
      decoration: BoxDecoration(
        color: AppColors.card,
        borderRadius: BorderRadius.circular(12),
        border: Border.all(color: AppColors.border),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              Expanded(
                child: Text(
                  hourly
                      ? strings.hourlyListening
                      : strings.dailyListeningChart,
                  maxLines: 1,
                  overflow: TextOverflow.ellipsis,
                  style: const TextStyle(
                    fontSize: 15,
                    fontWeight: FontWeight.w700,
                    color: AppColors.textPrimary,
                  ),
                ),
              ),
              const SizedBox(width: 8),
              Text(
                maxMs > 0
                    ? strings.peakLabel(
                        strings.formatDurationLocalized(
                          Duration(milliseconds: maxMs),
                        ),
                      )
                    : strings.minutesAxisLabel,
                style: const TextStyle(
                  fontSize: 12.5,
                  color: AppColors.textMuted,
                  fontFeatures: [FontFeature.tabularFigures()],
                ),
              ),
            ],
          ),
          const SizedBox(height: 12),
          if (visible.isEmpty || maxMs == 0)
            Padding(
              padding: const EdgeInsets.symmetric(vertical: 40),
              child: Center(
                child: Text(
                  strings.dailyListeningEmpty,
                  style: const TextStyle(
                    fontSize: 13,
                    color: AppColors.textMuted,
                  ),
                ),
              ),
            )
          else
            SizedBox(
              height: 224,
              child: Column(
                children: [
                  Expanded(
                    child: Container(
                      decoration: const BoxDecoration(
                        border: Border(
                          bottom: BorderSide(color: AppColors.border),
                        ),
                      ),
                      child: Stack(
                        children: [
                          Positioned.fill(
                            child: CustomPaint(painter: _DashedGridPainter()),
                          ),
                          Padding(
                            padding: const EdgeInsets.only(top: 16),
                            child: Row(
                              crossAxisAlignment: CrossAxisAlignment.end,
                              children: [
                                for (final bucket in visible)
                                  Expanded(
                                    child: _DailyBar(
                                      bucket: bucket,
                                      maxMs: maxMs,
                                      isPeak:
                                          bucket.totalListenedMs == maxMs &&
                                          maxMs > 0,
                                      dense: denseBars,
                                      accentColor: accentColor,
                                      strings: strings,
                                    ),
                                  ),
                              ],
                            ),
                          ),
                        ],
                      ),
                    ),
                  ),
                  const SizedBox(height: 8),
                  Row(
                    children: [
                      for (var i = 0; i < visible.length; i++)
                        Expanded(
                          child: Text(
                            hourly
                                ? (visible[i].dayStartUtc.hour % 4 == 0
                                      ? visible[i].dayKey.substring(0, 2)
                                      : '')
                                : _formatAxisLabel(
                                    visible[i],
                                    index: i,
                                    total: visible.length,
                                    step: labelStep,
                                    useWeekday: useWeekdayLabels,
                                  ),
                            textAlign: TextAlign.center,
                            maxLines: 1,
                            overflow: TextOverflow.clip,
                            style: const TextStyle(
                              fontSize: 11.5,
                              color: AppColors.textDim,
                              fontFeatures: [FontFeature.tabularFigures()],
                            ),
                          ),
                        ),
                    ],
                  ),
                ],
              ),
            ),
        ],
      ),
    );
  }

  String _formatAxisLabel(
    DailyListeningBucket bucket, {
    required int index,
    required int total,
    required int step,
    required bool useWeekday,
  }) {
    if (step > 1) {
      final isLast = index == total - 1;
      final tooCloseToLast = !isLast && (total - 1 - index) < step;
      if (!isLast && (index % step != 0 || tooCloseToLast)) {
        return '';
      }
    }
    if (useWeekday) {
      const enDays = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'];
      final idx = (bucket.dayStartUtc.weekday - 1).clamp(0, 6);
      return enDays[idx];
    }
    return bucket.dayKey.length >= 10
        ? bucket.dayKey.substring(5)
        : bucket.dayKey;
  }
}

final class _DailyBar extends StatefulWidget {
  const _DailyBar({
    required this.bucket,
    required this.maxMs,
    required this.isPeak,
    required this.dense,
    required this.accentColor,
    required this.strings,
  });

  final DailyListeningBucket bucket;
  final int maxMs;
  final bool isPeak;
  final bool dense;
  final Color accentColor;
  final AppStrings strings;

  @override
  State<_DailyBar> createState() => _DailyBarState();
}

final class _DailyBarState extends State<_DailyBar> {
  bool _hovered = false;

  @override
  Widget build(BuildContext context) {
    final ratio = widget.maxMs > 0 && widget.bucket.totalListenedMs > 0
        ? (widget.bucket.totalListenedMs / widget.maxMs).clamp(0.04, 1.0)
        : 0.0;
    final durationLabel = widget.strings.formatDurationDetailed(
      widget.bucket.activeListening,
    );
    final horizontalPad = widget.bucket.dayKey.contains(':')
        ? 1.5
        : (widget.dense ? 2.0 : 4.0);

    return Tooltip(
      message:
          '${widget.bucket.dayKey}\n$durationLabel · '
          '${widget.strings.playsCount(widget.bucket.sessions)}',
      child: MouseRegion(
        onEnter: (_) => setState(() => _hovered = true),
        onExit: (_) => setState(() => _hovered = false),
        child: Padding(
          padding: EdgeInsets.symmetric(horizontal: horizontalPad),
          child: Align(
            alignment: Alignment.bottomCenter,
            child: FractionallySizedBox(
              heightFactor: ratio,
              child: AnimatedContainer(
                duration: const Duration(milliseconds: 220),
                constraints: const BoxConstraints(maxWidth: 44),
                decoration: BoxDecoration(
                  color: (widget.isPeak || _hovered)
                      ? widget.accentColor
                      : const Color(0xFF33333C),
                  borderRadius: const BorderRadius.only(
                    topLeft: Radius.circular(5),
                    topRight: Radius.circular(5),
                    bottomLeft: Radius.circular(2),
                    bottomRight: Radius.circular(2),
                  ),
                ),
              ),
            ),
          ),
        ),
      ),
    );
  }
}

final class _DashedGridPainter extends CustomPainter {
  @override
  void paint(Canvas canvas, Size size) {
    final paint = Paint()
      ..color = AppColors.border
      ..strokeWidth = 1.0;

    for (final factor in const [0.25, 0.50, 0.75]) {
      final y = size.height * (1.0 - factor * 0.91);
      var x = 0.0;
      while (x < size.width) {
        canvas.drawLine(
          Offset(x, y),
          Offset(math.min(x + 4.0, size.width), y),
          paint,
        );
        x += 8.0;
      }
    }
  }

  @override
  bool shouldRepaint(covariant CustomPainter oldDelegate) => false;
}

enum _TopTracksSort { time, plays }

final class _TopTracksCard extends StatefulWidget {
  const _TopTracksCard({
    required this.appState,
    required this.tracks,
    required this.strings,
    required this.accentColor,
  });

  final AppState appState;
  final List<TopTrack> tracks;
  final AppStrings strings;
  final Color accentColor;

  @override
  State<_TopTracksCard> createState() => _TopTracksCardState();
}

final class _TopTracksCardState extends State<_TopTracksCard> {
  _TopTracksSort _sort = _TopTracksSort.time;

  @override
  Widget build(BuildContext context) {
    final ordered = List<TopTrack>.of(widget.tracks);
    if (_sort == _TopTracksSort.plays) {
      ordered.sort((a, b) {
        final byPlays = b.plays.compareTo(a.plays);
        if (byPlays != 0) return byPlays;
        final byMs = b.totalListenedMs.compareTo(a.totalListenedMs);
        if (byMs != 0) return byMs;
        return a.videoId.compareTo(b.videoId);
      });
    } else {
      ordered.sort((a, b) {
        final byMs = b.totalListenedMs.compareTo(a.totalListenedMs);
        if (byMs != 0) return byMs;
        final byPlays = b.plays.compareTo(a.plays);
        if (byPlays != 0) return byPlays;
        return a.videoId.compareTo(b.videoId);
      });
    }

    final maxMetric = ordered.fold<int>(
      0,
      (best, item) => math.max(
        best,
        _sort == _TopTracksSort.plays ? item.plays : item.totalListenedMs,
      ),
    );

    return Container(
      padding: const EdgeInsets.all(20),
      decoration: BoxDecoration(
        color: AppColors.card,
        borderRadius: BorderRadius.circular(12),
        border: Border.all(color: AppColors.border),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              Expanded(
                child: Text(
                  widget.strings.topTracks,
                  maxLines: 1,
                  overflow: TextOverflow.ellipsis,
                  style: const TextStyle(
                    fontSize: 15,
                    fontWeight: FontWeight.w700,
                    color: AppColors.textPrimary,
                  ),
                ),
              ),
              if (ordered.length > 1) ...[
                const SizedBox(width: 8),
                _CompactSortToggle(
                  key: const Key('analytics_top_tracks_sort'),
                  selected: _sort,
                  timeLabel: widget.strings.sortByTime,
                  playsLabel: widget.strings.sortByPlays,
                  onChanged: (next) => setState(() => _sort = next),
                ),
              ],
            ],
          ),
          const SizedBox(height: 10),
          if (ordered.isEmpty)
            Text(
              widget.strings.noTracksPlayed,
              style: const TextStyle(fontSize: 13, color: AppColors.textMuted),
            )
          else
            for (var i = 0; i < ordered.length; i++)
              () {
                final track = ordered[i];
                final displayTitle = track.title.trim().isNotEmpty
                    ? track.title
                    : track.videoId;
                final metric = _sort == _TopTracksSort.plays
                    ? track.plays
                    : track.totalListenedMs;
                final fraction = maxMetric > 0 && metric > 0
                    ? (metric / maxMetric).clamp(0.04, 1.0)
                    : 0.0;
                final detailedTime = widget.strings.formatDurationDetailed(
                  track.activeListening,
                );
                final playLabel = widget.strings.playsCount(track.plays);
                return _RankRow(
                  key: ValueKey('analytics_top_track_${track.videoId}'),
                  rank: i + 1,
                  title: displayTitle,
                  subtitle: widget.strings.localizeArtist(track.artistLabel),
                  statText: widget.strings.trackListeningStats(
                    track.activeListening,
                    track.plays,
                    playsFirst: _sort == _TopTracksSort.plays,
                  ),
                  statTooltip: '$detailedTime · $playLabel',
                  fraction: fraction,
                  accentColor: widget.accentColor,
                  roundIcon: false,
                  thumbnailUrl: pickBestThumbnailUrl(
                    const [],
                    videoId: track.videoId,
                  ),
                  onTap: () {
                    widget.appState.queue.startRadio(
                      Track(
                        videoId: track.videoId,
                        title: displayTitle,
                        artists: [ArtistRef(name: track.artistLabel)],
                      ),
                    );
                  },
                  onMoreTap: (pos) => showTrackContextMenu(
                    context: context,
                    globalPosition: pos,
                    appState: widget.appState,
                    strings: widget.strings,
                    track: Track(
                      videoId: track.videoId,
                      title: displayTitle,
                      artists: [ArtistRef(name: track.artistLabel)],
                    ),
                  ),
                );
              }(),
        ],
      ),
    );
  }
}

final class _CompactSortToggle extends StatelessWidget {
  const _CompactSortToggle({
    super.key,
    required this.selected,
    required this.timeLabel,
    required this.playsLabel,
    required this.onChanged,
  });

  final _TopTracksSort selected;
  final String timeLabel;
  final String playsLabel;
  final ValueChanged<_TopTracksSort> onChanged;

  @override
  Widget build(BuildContext context) {
    return Container(
      padding: const EdgeInsets.all(2),
      decoration: BoxDecoration(
        color: AppColors.panelDeep,
        borderRadius: BorderRadius.circular(8),
        border: Border.all(color: AppColors.border),
      ),
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          _CompactSortOption(
            label: timeLabel,
            active: selected == _TopTracksSort.time,
            onTap: () => onChanged(_TopTracksSort.time),
          ),
          _CompactSortOption(
            label: playsLabel,
            active: selected == _TopTracksSort.plays,
            onTap: () => onChanged(_TopTracksSort.plays),
          ),
        ],
      ),
    );
  }
}

final class _CompactSortOption extends StatelessWidget {
  const _CompactSortOption({
    required this.label,
    required this.active,
    required this.onTap,
  });

  final String label;
  final bool active;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    return MouseRegion(
      cursor: SystemMouseCursors.click,
      child: GestureDetector(
        behavior: HitTestBehavior.opaque,
        onTap: onTap,
        child: AnimatedContainer(
          duration: const Duration(milliseconds: 140),
          padding: const EdgeInsets.symmetric(horizontal: 9, vertical: 4),
          decoration: BoxDecoration(
            color: active ? Colors.white : Colors.transparent,
            borderRadius: BorderRadius.circular(6),
          ),
          child: Text(
            label,
            style: TextStyle(
              fontSize: 11.5,
              fontWeight: FontWeight.w600,
              color: active ? Colors.black : AppColors.textMuted,
            ),
          ),
        ),
      ),
    );
  }
}

final class _TopArtistsCard extends StatelessWidget {
  const _TopArtistsCard({
    required this.appState,
    required this.artists,
    required this.topTracks,
    required this.strings,
    required this.accentColor,
  });

  final AppState appState;
  final List<TopArtist> artists;
  final List<TopTrack> topTracks;
  final AppStrings strings;
  final Color accentColor;

  static final RegExp _artistSplitPattern = RegExp(
    r'[,&•]|\bfeat\.?\b|\bft\.?\b',
    caseSensitive: false,
  );

  String? _resolveAvatarUrl(String artistName) {
    final trimmed = artistName.trim();
    final lower = trimmed.toLowerCase();
    if (lower.isEmpty || lower == 'unknown artist') {
      return null;
    }
    final cached = appState.analytics.artistProfileFor(trimmed);
    if (cached?.avatarUrl != null && cached!.avatarUrl!.isNotEmpty) {
      return cached.avatarUrl;
    }
    final libCached = appState.library.cachedArtistProfile(trimmed);
    if (libCached?.avatarUrl != null && libCached!.avatarUrl!.isNotEmpty) {
      return libCached.avatarUrl;
    }
    // Pass 1: exact artist label or exact credited token match.
    for (final t in topTracks) {
      final trackArtist = t.artistLabel.trim().toLowerCase();
      if (trackArtist.isEmpty || trackArtist == 'unknown artist') continue;
      if (trackArtist == lower) {
        return pickBestThumbnailUrl(const [], videoId: t.videoId);
      }
      final tokens = trackArtist
          .split(_artistSplitPattern)
          .map((part) => part.trim())
          .where((part) => part.isNotEmpty);
      if (tokens.contains(lower)) {
        return pickBestThumbnailUrl(const [], videoId: t.videoId);
      }
    }
    // Pass 2: safe substring fallback only for non-trivial names.
    if (lower.length >= 3) {
      for (final t in topTracks) {
        final trackArtist = t.artistLabel.trim().toLowerCase();
        if (trackArtist.length < 3 || trackArtist == 'unknown artist') continue;
        if (trackArtist.contains(lower) || lower.contains(trackArtist)) {
          return pickBestThumbnailUrl(const [], videoId: t.videoId);
        }
      }
    }
    return null;
  }

  @override
  Widget build(BuildContext context) {
    final maxMs = artists.fold<int>(
      0,
      (best, artist) => math.max(best, artist.totalListenedMs),
    );

    return Container(
      padding: const EdgeInsets.all(20),
      decoration: BoxDecoration(
        color: AppColors.card,
        borderRadius: BorderRadius.circular(12),
        border: Border.all(color: AppColors.border),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(
            strings.topArtists,
            style: const TextStyle(
              fontSize: 15,
              fontWeight: FontWeight.w700,
              color: AppColors.textPrimary,
            ),
          ),
          const SizedBox(height: 10),
          if (artists.isEmpty)
            Text(
              strings.noArtistsRecorded,
              style: const TextStyle(fontSize: 13, color: AppColors.textMuted),
            )
          else
            for (var i = 0; i < artists.length; i++)
              () {
                final artist = artists[i];
                final fraction = maxMs > 0 && artist.totalListenedMs > 0
                    ? (artist.totalListenedMs / maxMs).clamp(0.04, 1.0)
                    : 0.0;
                final detailedTime = strings.formatDurationDetailed(
                  artist.activeListening,
                );
                return _RankRow(
                  key: ValueKey('analytics_top_artist_${artist.artistName}'),
                  rank: i + 1,
                  title: strings.localizeArtist(artist.artistName),
                  subtitle: strings.kpiUniqueTracks(artist.uniqueTracks),
                  statText: strings.trackListeningStats(
                    artist.activeListening,
                    artist.plays,
                  ),
                  statTooltip:
                      '$detailedTime · ${strings.playsCount(artist.plays)} · '
                      '${strings.kpiUniqueTracks(artist.uniqueTracks)}',
                  fraction: fraction,
                  accentColor: accentColor,
                  roundIcon: true,
                  thumbnailUrl: _resolveAvatarUrl(artist.artistName),
                  onTap: () {
                    final cached = appState.analytics.artistProfileFor(
                      artist.artistName,
                    );
                    appState.library.openArtist(
                      browseId: cached?.browseId,
                      artistName: artist.artistName,
                    );
                  },
                );
              }(),
        ],
      ),
    );
  }
}

/// El año de otra cuenta segun ella misma. Los numeros son los suyos y no se suman con los de Sona.
final class _RepasoCard extends StatelessWidget {
  const _RepasoCard({
    super.key,
    required this.appState,
    required this.nombre,
    required this.repaso,
    required this.strings,
    required this.accentColor,
    required this.isWide,
  });

  final AppState appState;
  final String nombre;
  final RepasoAjeno repaso;
  final AppStrings strings;
  final Color accentColor;
  final bool isWide;

  static const _titulo = TextStyle(
    fontSize: 15,
    fontWeight: FontWeight.w700,
    color: AppColors.textPrimary,
  );
  static const _tenue = TextStyle(fontSize: 12.5, color: AppColors.textMuted);

  static String _miles(int n) =>
      '$n'.replaceAllMapped(RegExp(r'(\d)(?=(\d{3})+$)'), (m) => '${m[1]},');

  Future<void> _pon(String titulo, String artista, Track? track) async {
    final t =
        track ?? await appState.search.cancion(titulo, artista, soloSuya: true);
    if (t != null) await appState.queue.startRadio(t);
  }

  double _parte(int n, int max) =>
      n > 0 && max > 0 ? (n / max).clamp(0.04, 1.0) : 0;

  @override
  Widget build(BuildContext context) {
    final (artistas, canciones) = (
      repaso.artistas.take(10).toList(),
      repaso.canciones.take(10).toList(),
    );
    final masMinutos = artistas.fold(0, (m, a) => math.max(m, a.minutos));
    final masVeces = canciones.fold(0, (m, c) => math.max(m, c.veces));
    final columnas = [
      Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(strings.topTracks, style: _titulo),
          const SizedBox(height: 10),
          for (final (i, c) in canciones.indexed)
            _RankRow(
              key: ValueKey('repaso-cancion-$i'),
              rank: i + 1,
              title: c.titulo,
              subtitle: c.artista,
              statText: strings.playsCount(c.veces),
              fraction: _parte(c.veces, masVeces),
              accentColor: accentColor,
              roundIcon: false,
              thumbnailUrl: c.track == null
                  ? null
                  : pickBestThumbnailUrl(const [], videoId: c.track!.videoId),
              onTap: () => unawaited(_pon(c.titulo, c.artista, c.track)),
            ),
        ],
      ),
      Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(strings.topArtists, style: _titulo),
          const SizedBox(height: 10),
          for (final (i, a) in artistas.indexed)
            _RankRow(
              key: ValueKey('repaso-artista-$i'),
              rank: i + 1,
              title: a.nombre,
              subtitle: '',
              statText: '${_miles(a.minutos)} min',
              fraction: _parte(a.minutos, masMinutos),
              accentColor: accentColor,
              roundIcon: true,
              thumbnailUrl: appState.analytics
                  .artistProfileFor(a.nombre)
                  ?.avatarUrl,
              onTap: () => appState.library.openArtist(
                browseId: appState.analytics
                    .artistProfileFor(a.nombre)
                    ?.browseId,
                artistName: a.nombre,
              ),
            ),
          if (repaso.listas.isNotEmpty) ...[
            const SizedBox(height: 18),
            const Text('Tus listas', style: _titulo),
            const SizedBox(height: 8),
            for (final l in repaso.listas.take(5))
              Padding(
                padding: const EdgeInsets.symmetric(vertical: 4, horizontal: 6),
                child: Row(
                  children: [
                    Expanded(
                      child: Text(
                        l.nombre,
                        maxLines: 1,
                        overflow: TextOverflow.ellipsis,
                        style: const TextStyle(
                          fontSize: 13.5,
                          color: AppColors.textPrimary,
                        ),
                      ),
                    ),
                    Text('${_miles(l.minutos)} min', style: _tenue),
                  ],
                ),
              ),
          ],
          if (repaso.generos.isNotEmpty) ...[
            const SizedBox(height: 18),
            const Text('Tus géneros', style: _titulo),
            const SizedBox(height: 8),
            Wrap(
              spacing: 8,
              runSpacing: 8,
              children: [
                for (final g in repaso.generos)
                  Container(
                    padding: const EdgeInsets.symmetric(
                      horizontal: 11,
                      vertical: 5,
                    ),
                    decoration: BoxDecoration(
                      color: AppColors.panelDeep,
                      borderRadius: BorderRadius.circular(999),
                      border: Border.all(color: AppColors.border),
                    ),
                    child: Text(g, style: _tenue),
                  ),
              ],
            ),
          ],
        ],
      ),
    ];
    return Container(
      padding: const EdgeInsets.all(20),
      decoration: BoxDecoration(
        color: AppColors.card,
        borderRadius: BorderRadius.circular(12),
        border: Border.all(color: AppColors.border),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(
            'Tu ${repaso.anio} en $nombre',
            style: _titulo.copyWith(fontSize: 18),
          ),
          const SizedBox(height: 3),
          Text(
            'Lo que cuenta $nombre'
            '${repaso.leido.isEmpty ? '' : ', leído el ${repaso.leido}'}. '
            'Va aparte de lo que oyes aquí.',
            style: _tenue,
          ),
          const SizedBox(height: 18),
          if (isWide)
            Row(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Expanded(child: columnas[0]),
                const SizedBox(width: 28),
                Expanded(child: columnas[1]),
              ],
            )
          else ...[
            columnas[0],
            const SizedBox(height: 18),
            columnas[1],
          ],
        ],
      ),
    );
  }
}

final class _RankRow extends StatefulWidget {
  const _RankRow({
    super.key,
    required this.rank,
    required this.title,
    required this.subtitle,
    required this.statText,
    this.statTooltip,
    required this.fraction,
    required this.accentColor,
    required this.roundIcon,
    this.thumbnailUrl,
    this.onTap,
    this.onMoreTap,
  });

  final int rank;
  final String title;
  final String subtitle;
  final String statText;
  final String? statTooltip;
  final double fraction;
  final Color accentColor;
  final bool roundIcon;
  final String? thumbnailUrl;
  final VoidCallback? onTap;
  final void Function(Offset globalPos)? onMoreTap;

  @override
  State<_RankRow> createState() => _RankRowState();
}

final class _RankRowState extends State<_RankRow> {
  bool _hovered = false;

  @override
  Widget build(BuildContext context) {
    final compact = MediaQuery.sizeOf(context).width < 520;
    final statWidth = compact ? 110.0 : 132.0;

    final statBlock = SizedBox(
      width: statWidth,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.end,
        children: [
          Text(
            widget.statText,
            maxLines: 1,
            overflow: TextOverflow.ellipsis,
            textAlign: TextAlign.right,
            style: const TextStyle(
              fontSize: 12,
              fontWeight: FontWeight.w500,
              color: AppColors.textMuted,
              fontFeatures: [FontFeature.tabularFigures()],
            ),
          ),
          const SizedBox(height: 6),
          ClipRRect(
            borderRadius: BorderRadius.circular(4),
            child: LinearProgressIndicator(
              value: widget.fraction,
              minHeight: 4,
              backgroundColor: const Color(0xFF2E2E36),
              valueColor: AlwaysStoppedAnimation<Color>(widget.accentColor),
            ),
          ),
        ],
      ),
    );

    final row = AnimatedContainer(
      duration: const Duration(milliseconds: 120),
      padding: const EdgeInsets.symmetric(horizontal: 6, vertical: 8),
      decoration: BoxDecoration(
        color: _hovered && widget.onTap != null
            ? AppColors.cardHover
            : Colors.transparent,
        borderRadius: BorderRadius.circular(8),
      ),
      child: Row(
        children: [
          SizedBox(
            width: 22,
            child: Text(
              '${widget.rank}',
              textAlign: TextAlign.right,
              style: const TextStyle(
                fontSize: 12.5,
                fontWeight: FontWeight.w500,
                color: AppColors.textDim,
                fontFeatures: [FontFeature.tabularFigures()],
              ),
            ),
          ),
          const SizedBox(width: 10),
          if (widget.thumbnailUrl != null && widget.thumbnailUrl!.isNotEmpty)
            widget.roundIcon
                ? ClipOval(
                    child: TrackArtwork(
                      url: widget.thumbnailUrl,
                      size: 40,
                      borderRadius: 999,
                      fallbackIcon: SonaIcons.artist,
                    ),
                  )
                : TrackArtwork(
                    url: widget.thumbnailUrl,
                    size: 40,
                    borderRadius: 5,
                  )
          else
            Container(
              width: 40,
              height: 40,
              decoration: BoxDecoration(
                color: AppColors.panelDeep,
                borderRadius: BorderRadius.circular(widget.roundIcon ? 999 : 5),
                border: Border.all(color: AppColors.border),
              ),
              child: Icon(
                widget.roundIcon ? SonaIcons.artist : SonaIcons.musicNote,
                size: 18,
                color: AppColors.textMuted,
              ),
            ),
          const SizedBox(width: 10),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  widget.title,
                  maxLines: 1,
                  overflow: TextOverflow.ellipsis,
                  style: const TextStyle(
                    fontSize: 13.5,
                    fontWeight: FontWeight.w600,
                    color: AppColors.textPrimary,
                  ),
                ),
                if (widget.subtitle.isNotEmpty) ...[
                  const SizedBox(height: 2),
                  Text(
                    widget.subtitle,
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                    style: const TextStyle(
                      fontSize: 12.5,
                      color: AppColors.textMuted,
                    ),
                  ),
                ],
              ],
            ),
          ),
          const SizedBox(width: 8),
          if (widget.statTooltip != null && widget.statTooltip!.isNotEmpty)
            Tooltip(message: widget.statTooltip!, child: statBlock)
          else
            statBlock,
          if (widget.onMoreTap != null) ...[
            const SizedBox(width: 4),
            GestureDetector(
              behavior: HitTestBehavior.opaque,
              onTapDown: (d) => widget.onMoreTap!(d.globalPosition),
              child: SizedBox(
                width: 26,
                height: 28,
                child: AnimatedOpacity(
                  duration: const Duration(milliseconds: 120),
                  opacity: _hovered ? 1.0 : 0.35,
                  child: const Icon(
                    SonaIcons.more,
                    size: 16,
                    color: AppColors.textPrimary,
                  ),
                ),
              ),
            ),
          ],
        ],
      ),
    );

    if (widget.onTap == null) return row;
    return MouseRegion(
      cursor: SystemMouseCursors.click,
      onEnter: (_) => setState(() => _hovered = true),
      onExit: (_) => setState(() => _hovered = false),
      child: GestureDetector(
        onTap: widget.onTap,
        onSecondaryTapDown: (d) => widget.onMoreTap?.call(d.globalPosition),
        child: row,
      ),
    );
  }
}

final class _RecentSessionsCard extends StatelessWidget {
  const _RecentSessionsCard({
    super.key,
    required this.appState,
    required this.sessions,
    required this.strings,
    required this.accentColor,
    required this.page,
    required this.totalPages,
    required this.totalSessions,
    required this.hasPrevious,
    required this.hasNext,
    required this.loadingPage,
    required this.onPreviousPage,
    required this.onNextPage,
  });

  final AppState appState;
  final List<ListeningSessionRecord> sessions;
  final AppStrings strings;
  final Color accentColor;
  final int page;
  final int totalPages;
  final int totalSessions;
  final bool hasPrevious;
  final bool hasNext;
  final bool loadingPage;
  final VoidCallback onPreviousPage;
  final VoidCallback onNextPage;

  String _formatSessionTimestamp(int startedAtMs) {
    final local = DateTime.fromMillisecondsSinceEpoch(
      startedAtMs,
      isUtc: true,
    ).toLocal();
    final now = DateTime.now();
    final today = DateTime(now.year, now.month, now.day);
    final sessionDay = DateTime(local.year, local.month, local.day);
    final hh = local.hour.toString().padLeft(2, '0');
    final mm = local.minute.toString().padLeft(2, '0');
    final diffDays = today.difference(sessionDay).inDays;
    if (diffDays == 0) return 'Today $hh:$mm';
    if (diffDays == 1) return 'Yesterday $hh:$mm';
    const months = [
      'Jan',
      'Feb',
      'Mar',
      'Apr',
      'May',
      'Jun',
      'Jul',
      'Aug',
      'Sep',
      'Oct',
      'Nov',
      'Dec',
    ];
    final monthName = months[(local.month - 1).clamp(0, 11)];
    return '$monthName ${local.day}, $hh:$mm';
  }

  @override
  Widget build(BuildContext context) {
    return Container(
      padding: const EdgeInsets.all(20),
      decoration: BoxDecoration(
        color: AppColors.card,
        borderRadius: BorderRadius.circular(12),
        border: Border.all(color: AppColors.border),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              Expanded(
                child: Text(
                  strings.recentSessions,
                  style: const TextStyle(
                    fontSize: 15,
                    fontWeight: FontWeight.w700,
                    color: AppColors.textPrimary,
                  ),
                ),
              ),
              if (totalSessions > 0)
                Text(
                  '${page + 1} / $totalPages',
                  key: const Key('recent_sessions_page_indicator'),
                  style: const TextStyle(
                    fontSize: 12,
                    fontWeight: FontWeight.w500,
                    fontFeatures: AppTheme.tabularNums,
                    color: AppColors.textMuted,
                  ),
                ),
            ],
          ),
          const SizedBox(height: 10),
          if (sessions.isEmpty)
            Text(
              strings.noSessionsYet,
              style: const TextStyle(fontSize: 13, color: AppColors.textMuted),
            )
          else ...[
            for (var i = 0; i < sessions.length; i++) ...[
              _RecentSessionRow(
                session: sessions[i],
                timestampLabel: _formatSessionTimestamp(
                  sessions[i].startedAtMs,
                ),
                appState: appState,
                strings: strings,
                accentColor: accentColor,
              ),
              if (i < sessions.length - 1)
                const Divider(height: 1, color: AppColors.border),
            ],
            const SizedBox(height: 14),
            const Divider(height: 1, color: AppColors.border),
            const SizedBox(height: 14),
            Center(
              child: Row(
                mainAxisSize: MainAxisSize.min,
                children: [
                  _CirclePageArrowButton(
                    key: const Key('recent_sessions_prev_page'),
                    icon: SonaIcons.arrowLeft,
                    tooltip: strings.recentSessionsPreviousPage,
                    enabled: hasPrevious && !loadingPage,
                    onTap: onPreviousPage,
                  ),
                  const SizedBox(width: 14),
                  _CirclePageArrowButton(
                    key: const Key('recent_sessions_next_page'),
                    icon: SonaIcons.arrowRight,
                    tooltip: strings.recentSessionsNextPage,
                    enabled: hasNext && !loadingPage,
                    onTap: onNextPage,
                  ),
                ],
              ),
            ),
          ],
        ],
      ),
    );
  }
}

final class _CirclePageArrowButton extends StatefulWidget {
  const _CirclePageArrowButton({
    super.key,
    required this.icon,
    required this.tooltip,
    required this.enabled,
    required this.onTap,
  });

  final IconData icon;
  final String tooltip;
  final bool enabled;
  final VoidCallback onTap;

  @override
  State<_CirclePageArrowButton> createState() => _CirclePageArrowButtonState();
}

final class _CirclePageArrowButtonState extends State<_CirclePageArrowButton> {
  bool _hovered = false;

  @override
  Widget build(BuildContext context) {
    final enabled = widget.enabled;
    return Semantics(
      button: true,
      enabled: enabled,
      label: widget.tooltip,
      child: Tooltip(
        message: widget.tooltip,
        child: MouseRegion(
          cursor: enabled ? SystemMouseCursors.click : SystemMouseCursors.basic,
          onEnter: (_) => setState(() => _hovered = true),
          onExit: (_) => setState(() => _hovered = false),
          child: GestureDetector(
            onTap: enabled ? widget.onTap : null,
            child: AnimatedContainer(
              duration: const Duration(milliseconds: 140),
              width: 38,
              height: 38,
              decoration: BoxDecoration(
                shape: BoxShape.circle,
                color: enabled && _hovered
                    ? const Color(0xFF27272E)
                    : const Color(0xFF151519),
                border: Border.all(
                  color: enabled
                      ? (_hovered ? AppColors.borderHover : AppColors.border)
                      : AppColors.border.withValues(alpha: 0.45),
                ),
              ),
              child: Center(
                child: Icon(
                  widget.icon,
                  size: 17,
                  color: enabled
                      ? AppColors.textPrimary
                      : AppColors.textDim.withValues(alpha: 0.4),
                ),
              ),
            ),
          ),
        ),
      ),
    );
  }
}

final class _ClearAllAnalyticsCard extends StatefulWidget {
  const _ClearAllAnalyticsCard({
    required this.strings,
    required this.onRequestClear,
  });

  final AppStrings strings;
  final VoidCallback onRequestClear;

  @override
  State<_ClearAllAnalyticsCard> createState() => _ClearAllAnalyticsCardState();
}

final class _ClearAllAnalyticsCardState extends State<_ClearAllAnalyticsCard> {
  bool _hovered = false;

  @override
  Widget build(BuildContext context) {
    return Container(
      key: const Key('analytics_clear_all_data_card'),
      padding: const EdgeInsets.all(20),
      decoration: BoxDecoration(
        color: AppColors.card,
        borderRadius: BorderRadius.circular(12),
        border: Border.all(color: AppColors.danger.withValues(alpha: 0.28)),
      ),
      child: Wrap(
        spacing: 16,
        runSpacing: 12,
        alignment: WrapAlignment.spaceBetween,
        crossAxisAlignment: WrapCrossAlignment.center,
        children: [
          ConstrainedBox(
            constraints: const BoxConstraints(maxWidth: 560),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  widget.strings.clearAllDataTitle,
                  style: const TextStyle(
                    fontSize: 15,
                    fontWeight: FontWeight.w700,
                    color: AppColors.textPrimary,
                  ),
                ),
                const SizedBox(height: 4),
                Text(
                  widget.strings.clearAllDataSubtitle,
                  style: const TextStyle(
                    fontSize: 12.5,
                    color: AppColors.textMuted,
                  ),
                ),
              ],
            ),
          ),
          MouseRegion(
            cursor: SystemMouseCursors.click,
            onEnter: (_) => setState(() => _hovered = true),
            onExit: (_) => setState(() => _hovered = false),
            child: GestureDetector(
              key: const Key('analytics_clear_all_data_button'),
              onTap: widget.onRequestClear,
              child: AnimatedContainer(
                duration: const Duration(milliseconds: 140),
                padding: const EdgeInsets.symmetric(
                  horizontal: 16,
                  vertical: 10,
                ),
                decoration: BoxDecoration(
                  color: _hovered
                      ? AppColors.danger.withValues(alpha: 0.24)
                      : AppColors.danger.withValues(alpha: 0.14),
                  borderRadius: BorderRadius.circular(999),
                  border: Border.all(
                    color: _hovered
                        ? AppColors.danger
                        : AppColors.danger.withValues(alpha: 0.55),
                  ),
                ),
                child: Row(
                  mainAxisSize: MainAxisSize.min,
                  children: [
                    const Icon(
                      SonaIcons.trash,
                      size: 16,
                      color: AppColors.danger,
                    ),
                    const SizedBox(width: 8),
                    Text(
                      widget.strings.clearAllDataButton,
                      style: const TextStyle(
                        fontSize: 13,
                        fontWeight: FontWeight.w600,
                        color: AppColors.danger,
                      ),
                    ),
                  ],
                ),
              ),
            ),
          ),
        ],
      ),
    );
  }
}

final class _RecentSessionRow extends StatefulWidget {
  const _RecentSessionRow({
    required this.session,
    required this.timestampLabel,
    required this.appState,
    required this.strings,
    required this.accentColor,
  });

  final ListeningSessionRecord session;
  final String timestampLabel;
  final AppState appState;
  final AppStrings strings;
  final Color accentColor;

  @override
  State<_RecentSessionRow> createState() => _RecentSessionRowState();
}

final class _RecentSessionRowState extends State<_RecentSessionRow> {
  bool _hovered = false;

  @override
  Widget build(BuildContext context) {
    final session = widget.session;
    final displayTitle = session.title.trim().isNotEmpty
        ? session.title
        : session.videoId;
    final artistName = widget.strings.localizeArtist(
      session.artistLabel,
      fallback: widget.strings.unknownArtist,
    );
    final durationLabel = widget.strings.formatDurationDetailed(
      Duration(milliseconds: session.listenedMs),
    );
    final track = Track(
      videoId: session.videoId,
      title: displayTitle,
      artists: [ArtistRef(name: artistName)],
    );

    return MouseRegion(
      cursor: SystemMouseCursors.click,
      onEnter: (_) => setState(() => _hovered = true),
      onExit: (_) => setState(() => _hovered = false),
      child: GestureDetector(
        behavior: HitTestBehavior.opaque,
        onTap: () => widget.appState.queue.startRadio(track),
        onSecondaryTapDown: (d) => showTrackContextMenu(
          context: context,
          globalPosition: d.globalPosition,
          appState: widget.appState,
          strings: widget.strings,
          track: track,
        ),
        child: AnimatedContainer(
          duration: const Duration(milliseconds: 120),
          padding: const EdgeInsets.symmetric(horizontal: 6, vertical: 8),
          decoration: BoxDecoration(
            color: _hovered ? AppColors.cardHover : Colors.transparent,
            borderRadius: BorderRadius.circular(8),
          ),
          child: Row(
            children: [
              TrackArtwork(
                url: pickBestThumbnailUrl(const [], videoId: session.videoId),
                size: 36,
                borderRadius: 5,
              ),
              const SizedBox(width: 10),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      displayTitle,
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                      style: const TextStyle(
                        fontSize: 13.5,
                        fontWeight: FontWeight.w600,
                        color: AppColors.textPrimary,
                      ),
                    ),
                    const SizedBox(height: 2),
                    Text(
                      '$artistName · $durationLabel · ${widget.timestampLabel}',
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                      style: const TextStyle(
                        fontSize: 12,
                        color: AppColors.textMuted,
                      ),
                    ),
                  ],
                ),
              ),
              const SizedBox(width: 8),
              if (session.offline) ...[
                StatusPill(
                  label: widget.strings.badgeOffline,
                  color: AppColors.statusGreen,
                ),
                const SizedBox(width: 6),
              ],
              StatusPill(
                label: widget.strings.outcomeLabel(session.outcome.name),
                color: switch (session.outcome) {
                  PlayEventOutcome.completed => AppColors.statusGreen,
                  PlayEventOutcome.skipped => AppColors.warning,
                  PlayEventOutcome.error => AppColors.danger,
                  _ => widget.accentColor,
                },
              ),
            ],
          ),
        ),
      ),
    );
  }
}
