import 'package:material_ui/material_ui.dart';
import 'package:ytmusic_client/state/update_state.dart';
import 'package:ytmusic_client/ui/i18n/app_strings.dart';
import 'package:ytmusic_client/ui/theme/app_theme.dart';
import 'package:ytmusic_client/ui/theme/sona_icons.dart';
import 'package:ytmusic_client/ui/widgets/release_notes_dialog.dart';

final class AppUpdateBanner extends StatelessWidget {
  const AppUpdateBanner({
    super.key,
    required this.updates,
    required this.strings,
  });

  final UpdateState updates;
  final AppStrings strings;

  @override
  Widget build(BuildContext context) {
    return AnimatedBuilder(
      animation: updates,
      builder: (context, _) {
        final downloading = updates.status == UpdateStatus.downloading;
        final installing = updates.status == UpdateStatus.installing;
        if (updates.patchFailedNotice && !downloading && !installing) {
          return _buildPatchFailedBanner(context);
        }

        final release = updates.availableRelease;
        if (release == null) return const SizedBox.shrink();
        final available =
            updates.status == UpdateStatus.available &&
            !updates.dismissedBanner &&
            !updates.isSkippedVersion;
        if (!available && !downloading && !installing) {
          return const SizedBox.shrink();
        }
        final trimmedNotes = trimInAppReleaseNotes(release.releaseNotes);
        final effectiveBytes = updates.effectiveDownloadBytes;
        final sizeLabel = effectiveBytes != null && effectiveBytes > 0
            ? strings.formatApproxDownloadSize(effectiveBytes)
            : null;
        final percent = (updates.downloadProgress * 100).round();

        final label = switch (updates.status) {
          UpdateStatus.downloading =>
            updates.isUsingFastPatch && sizeLabel != null
                ? strings.updateDownloadingPatch(percent, sizeLabel)
                : strings.updateDownloading(percent),
          UpdateStatus.installing =>
            updates.isUsingFastPatch
                ? strings.updateApplyingPatch
                : strings.updateInstalling,
          _ =>
            updates.isPatchEligible && sizeLabel != null
                ? strings.updateAvailablePatch(release.version, sizeLabel)
                : strings.updateAvailable(release.version),
        };
        return Container(
          key: const Key('app_update_banner'),
          margin: const EdgeInsets.fromLTRB(12, 2, 12, 8),
          padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 8),
          decoration: BoxDecoration(
            color: AppColors.card,
            border: Border.all(color: Colors.white.withValues(alpha: 0.10)),
            borderRadius: BorderRadius.circular(12),
          ),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              Row(
                children: [
                  const Icon(
                    SonaIcons.download,
                    size: 16,
                    color: AppColors.textPrimary,
                  ),
                  const SizedBox(width: 8),
                  Expanded(
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Text(
                          label,
                          style: const TextStyle(
                            fontSize: 13,
                            fontWeight: FontWeight.w600,
                            fontFeatures: AppTheme.tabularNums,
                            color: AppColors.textPrimary,
                          ),
                        ),
                        if (available)
                          Wrap(
                            spacing: 4,
                            runSpacing: 0,
                            children: [
                              if (trimmedNotes.isNotEmpty)
                                TextButton(
                                  onPressed: () => showReleaseNotes(
                                    context,
                                    strings: strings,
                                    version: release.version,
                                    notes: trimmedNotes,
                                  ),
                                  child: Text(strings.updateWhatsNew),
                                ),
                              TextButton(
                                key: const Key('app_update_skip_button'),
                                onPressed: () => updates.skipCurrentVersion(),
                                child: Text(strings.updateSkipVersion),
                              ),
                            ],
                          ),
                      ],
                    ),
                  ),
                  if (available) ...[
                    const SizedBox(width: 8),
                    FilledButton(
                      onPressed: updates.downloadAndInstall,
                      child: Text(strings.updateAction),
                    ),
                    IconButton(
                      onPressed: updates.dismissBanner,
                      icon: Icon(
                        SonaIcons.close,
                        size: 16,
                        semanticLabel: strings.updateDismiss,
                      ),
                    ),
                  ],
                ],
              ),
              if (downloading) ...[
                const SizedBox(height: 8),
                LinearProgressIndicator(
                  value: updates.downloadProgress,
                  minHeight: 3,
                  color: AppColors.defaultAccent,
                  backgroundColor: AppColors.border,
                  borderRadius: BorderRadius.circular(3),
                ),
              ],
            ],
          ),
        );
      },
    );
  }

  Widget _buildPatchFailedBanner(BuildContext context) {
    return Container(
      key: const Key('app_update_patch_failed_banner'),
      margin: const EdgeInsets.fromLTRB(12, 2, 12, 8),
      padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 10),
      decoration: BoxDecoration(
        color: AppColors.card,
        border: Border.all(color: Colors.amber.withValues(alpha: 0.35)),
        borderRadius: BorderRadius.circular(12),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Row(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              const Padding(
                padding: EdgeInsets.only(top: 2),
                child: Icon(SonaIcons.warning, size: 16, color: Colors.amber),
              ),
              const SizedBox(width: 8),
              Expanded(
                child: Text(
                  strings.updatePatchFailedNotice,
                  style: const TextStyle(
                    fontSize: 13,
                    fontWeight: FontWeight.w500,
                    color: AppColors.textPrimary,
                  ),
                ),
              ),
              IconButton(
                key: const Key('app_update_patch_failed_dismiss'),
                onPressed: updates.dismissPatchFailedNotice,
                icon: Icon(
                  SonaIcons.close,
                  size: 16,
                  semanticLabel: strings.updateDismiss,
                ),
              ),
            ],
          ),
          const SizedBox(height: 8),
          Wrap(
            spacing: 8,
            runSpacing: 8,
            children: [
              FilledButton(
                key: const Key('app_update_retry_full_button'),
                onPressed: updates.isBusy
                    ? null
                    : updates.retryWithFullInstaller,
                child: Text(strings.updateRetryFullInstaller),
              ),
            ],
          ),
        ],
      ),
    );
  }
}
