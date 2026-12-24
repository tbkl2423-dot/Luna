import 'package:material_ui/material_ui.dart';
import 'package:ytmusic_client/state/downloads_state.dart';
import 'package:ytmusic_client/ui/i18n/app_strings.dart';
import 'package:ytmusic_client/ui/theme/app_theme.dart';
import 'package:ytmusic_client/ui/theme/sona_icons.dart';

class DownloadProgress extends StatelessWidget {
  const DownloadProgress({
    super.key,
    required this.downloads,
    required this.strings,
    required this.accent,
  });
  final DownloadBatch downloads;
  final AppStrings strings;
  final Color accent;

  @override
  Widget build(BuildContext context) => ListenableBuilder(
    listenable: downloads,
    builder: (context, _) {
      final d = downloads;
      if (d.batchTotal == 0) return const SizedBox.shrink();
      final paused = d.batchPaused;
      final count = d.batchDone;
      final total = d.batchTotal;
      final failed = d.batchFailed;
      final skipped = d.batchSkipped;
      final info = [
        if (skipped > 0) strings.downloadSkipped(skipped),
        if (failed > 0) strings.downloadFailedCount(failed),
        if (paused) strings.pausedLabel,
      ];
      return Container(
        key: const ValueKey('download-progress'),
        padding: const EdgeInsets.fromLTRB(16, 10, 8, 14),
        margin: const EdgeInsets.only(top: 14, bottom: 8),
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
                Icon(SonaIcons.download, color: accent, size: 19),
                const SizedBox(width: 10),
                Expanded(
                  child: Text(
                    strings.downloadProgress(count, total),
                    style: const TextStyle(
                      color: AppColors.textPrimary,
                      fontWeight: FontWeight.w600,
                    ),
                  ),
                ),
                if (d.batchBusy)
                  IconButton(
                    tooltip: paused ? strings.resume : strings.pause,
                    onPressed: paused ? d.resumeBatch : d.pauseBatch,
                    icon: Icon(
                      paused ? SonaIcons.play : SonaIcons.pause,
                      size: 18,
                    ),
                  ),
                IconButton(
                  tooltip: d.batchBusy ? strings.cancelDownload : strings.close,
                  onPressed: d.batchBusy ? d.cancelBatch : d.dismissBatch,
                  icon: const Icon(SonaIcons.close, size: 18),
                ),
              ],
            ),
            if (info.isNotEmpty)
              Padding(
                padding: const EdgeInsets.only(bottom: 10),
                child: Text(
                  info.join('  ·  '),
                  style: const TextStyle(
                    color: AppColors.textMuted,
                    fontSize: 12,
                  ),
                ),
              ),
            Padding(
              padding: const EdgeInsets.only(right: 8),
              child: LinearProgressIndicator(
                value: ((count + failed) / total).clamp(0, 1),
                color: accent,
                backgroundColor: AppColors.border,
                minHeight: 4,
                borderRadius: BorderRadius.circular(3),
              ),
            ),
          ],
        ),
      );
    },
  );
}
