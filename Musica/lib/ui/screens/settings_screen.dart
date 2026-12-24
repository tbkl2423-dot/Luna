/// Settings, Smooth-Curve 10-Band Equalizer, Audio Output, Account & PocketBase Sync
/// matching `docsui_reference.html` (Screenshot #3).
///
/// Ownership: `lib/ui/screens/`. Uses `package:material_ui/material_ui.dart` and `lib/state/` only.
/// NEVER imports `lib/core/`.
library;

import 'dart:async';
import 'dart:math' as math;

import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';
import 'package:ytmusic_client/ui/widgets/motion/feed_entrance.dart';
import 'package:ytmusic_client/state/app_state.dart';
import 'package:ytmusic_client/state/update_state.dart';
import 'package:ytmusic_client/ui/widgets/release_notes_dialog.dart';
import 'package:ytmusic_client/state/commands.dart';
import 'package:ytmusic_client/state/models/models.dart';
import 'package:ytmusic_client/ui/i18n/app_strings.dart';
import 'package:ytmusic_client/ui/escritorio.dart';
import 'package:ytmusic_client/ui/theme/app_theme.dart';
import 'package:ytmusic_client/ui/theme/sona_icons.dart';
import 'package:ytmusic_client/ui/widgets/app_controls.dart';
import 'package:ytmusic_client/ui/widgets/feedback_dialog.dart';
import 'package:ytmusic_client/ui/widgets/global_hotkeys_card.dart';
import 'package:ytmusic_client/ui/widgets/profile_avatar.dart';
import 'package:ytmusic_client/ui/widgets/sona_select_menu.dart';
import 'package:ytmusic_client/ui/widgets/status_pill.dart';

final class SettingsScreen extends StatefulWidget {
  const SettingsScreen({
    this.guideLink,
    super.key,
    required this.appState,
    required this.strings,
  });

  final AppState appState;
  final AppStrings strings;

  final LayerLink? guideLink;
  @override
  State<SettingsScreen> createState() => _SettingsScreenState();
}

final class _SettingsScreenState extends State<SettingsScreen> {
  static const MethodChannel _windowChannel = MethodChannel(
    'ytmusic_client/window',
  );

  final LayerLink _fallbackGuideLink = LayerLink();
  final TextEditingController _profileNameController = TextEditingController();
  final TextEditingController _profileAvatarController =
      TextEditingController();
  final TextEditingController _discordAppIdController = TextEditingController();
  final TextEditingController _listenBrainzTokenController =
      TextEditingController();
  final TextEditingController _listenBrainzBaseUrlController =
      TextEditingController();

  String? _statusMessage;
  bool _statusIsError = false;
  String? _syncedAccountId;
  bool _profileControllersSynced = false;

  @override
  void initState() {
    super.initState();
    _syncProfileControllers(force: true);
    widget.appState.settings.addListener(_onSettingsAccountChanged);
  }

  @override
  void didUpdateWidget(covariant SettingsScreen oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (!identical(oldWidget.appState, widget.appState)) {
      oldWidget.appState.settings.removeListener(_onSettingsAccountChanged);
      widget.appState.settings.addListener(_onSettingsAccountChanged);
      _syncProfileControllers(force: true);
    }
  }

  void _onSettingsAccountChanged() {
    if (!mounted) return;
    _syncProfileControllers();
  }

  void _syncProfileControllers({bool force = false}) {
    final settings = widget.appState.settings;
    final activeId = settings.activeAccount?.id;
    if (!force && _profileControllersSynced && activeId == _syncedAccountId) {
      return;
    }
    _syncedAccountId = activeId;
    _profileControllersSynced = true;
    _profileNameController.text = settings.customDisplayName ?? '';
    _profileAvatarController.text = settings.customAvatarPath ?? '';
    _discordAppIdController.text =
        settings.discordRpcSettings.customApplicationId;
    final scrobbleStatus = widget.appState.scrobble.status;
    _listenBrainzBaseUrlController.text = scrobbleStatus.listenBrainzBaseUrl;
  }

  @override
  void dispose() {
    widget.appState.settings.removeListener(_onSettingsAccountChanged);
    _profileNameController.dispose();
    _profileAvatarController.dispose();
    _discordAppIdController.dispose();
    _listenBrainzTokenController.dispose();
    _listenBrainzBaseUrlController.dispose();
    super.dispose();
  }

  Future<void> _pickLocalProfileImage(AppStrings strings) async {
    try {
      final pickedPath = await _windowChannel.invokeMethod<String?>(
        'pickImageFile',
      );
      if (pickedPath == null || pickedPath.trim().isEmpty || !mounted) return;
      _profileAvatarController.text = pickedPath.trim();
      final res = await widget.appState.settings.setCustomProfile(
        avatarPath: pickedPath.trim(),
        updateDisplayName: false,
        updateAvatarPath: true,
      );
      if (!mounted) return;
      if (res.ok) {
        _showStatus(strings.profilePhotoUpdatedToast);
      } else if (res case CommandFailure(:final failure)) {
        _showStatus(failure.userMessage, isError: true);
      }
    } on MissingPluginException {
      _showStatus(strings.profilePickerUnavailable, isError: true);
    } on PlatformException catch (e) {
      _showStatus(e.message ?? strings.profilePickerUnavailable, isError: true);
    }
  }

  void _showStatus(String message, {bool isError = false}) {
    if (!mounted) return;
    setState(() {
      _statusMessage = message;
      _statusIsError = isError;
    });
  }

  @override
  Widget build(BuildContext context) {
    final app = widget.appState;
    final strings = widget.strings;

    return AnimatedBuilder(
      animation: Listenable.merge([
        app.settings,
        app.feedback,
        app.discordRpc,
        app.scrobble,
        app.hotkeys,
        app.playback.transport,
        app.sync,
        app.palette,
      ]),
      builder: (context, _) {
        final settings = app.settings;
        final pb = app.playback.snapshot;
        final palette = AppPaletteColors.of(context, app.palette.palette);
        final width = MediaQuery.sizeOf(context).width;
        final isWide = width >= 760;
        final horizontalPad = isWide ? 28.0 : 14.0;

        return FeedEntrance(
          padding: EdgeInsets.fromLTRB(horizontalPad, 4, horizontalPad, 40),
          children: [
            Text(
              strings.navSettings,
              style: const TextStyle(
                fontSize: 30,
                fontWeight: FontWeight.w700,
                letterSpacing: -0.9,
                color: AppColors.textPrimary,
              ),
            ),
            const SizedBox(height: 4),
            Text(
              strings.settingsSubtitle,
              style: const TextStyle(fontSize: 14, color: AppColors.textMuted),
            ),

            KeyedSubtree(
              key: const ValueKey('settings_status_banner'),
              child: _statusMessage == null
                  ? const SizedBox.shrink()
                  : Padding(
                      padding: const EdgeInsets.only(top: 12),
                      child: Row(
                        children: [
                          Flexible(
                            child: StatusPill(
                              label: _statusMessage!,
                              color: _statusIsError
                                  ? AppColors.danger
                                  : AppColors.statusGreen,
                              filled: true,
                            ),
                          ),
                          const SizedBox(width: 8),
                          InkWell(
                            onTap: () => setState(() => _statusMessage = null),
                            child: const Icon(
                              SonaIcons.close,
                              size: 16,
                              color: AppColors.textDim,
                            ),
                          ),
                        ],
                      ),
                    ),
            ),
            const SizedBox(height: 24),

            // 0. Profile (Active account + Custom Override)
            _buildProfileCard(app, strings, palette),
            const SizedBox(height: 16),

            // 1. 10-Band Equalizer (local mpv / YouTube Music only)
            _EqualizerCurveCard(
              equalizer: settings.equalizer,
              strings: strings,
              accentColor: palette.accent,
              onPreview: settings.previewEqualizer,
              onCommit: settings.commitEqualizer,
            ),
            const SizedBox(height: 16),

            // 2. General + Audio Output Devices (Audio devices apply to local mpv only)
            if (isWide)
              Row(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Expanded(child: _buildGeneralCard(app, strings, palette, pb)),
                  const SizedBox(width: 16),
                  Expanded(
                    child: _buildAudioDevicesCard(app, strings, palette, pb),
                  ),
                ],
              )
            else ...[
              _buildGeneralCard(app, strings, palette, pb),
              const SizedBox(height: 14),
              _buildAudioDevicesCard(app, strings, palette, pb),
            ],
            const SizedBox(height: 16),
            GlobalHotkeysCard(
              hotkeys: app.hotkeys,
              strings: strings,
              accentColor: palette.accent,
              onStatus: _showStatus,
            ),
            const SizedBox(height: 16),
            _buildDiscordRpcCard(app, strings, palette),
            const SizedBox(height: 16),
            _buildScrobblingCard(app, strings, palette),
            const SizedBox(height: 16),
            // Luna actualiza esta copia, y los comentarios irian al autor de la Sona original.
            if (!Escritorio.activo) ...[
              _buildUpdatesCard(app.updates, strings),
              const SizedBox(height: 16),
              _buildFeedbackCard(app, strings, palette),
            ],
          ],
        );
      },
    );
  }

  Widget _buildDiscordRpcCard(
    AppState app,
    AppStrings strings,
    AppPaletteColors palette,
  ) {
    final rpcSettings = app.settings.discordRpcSettings;
    final rpcState = app.discordRpc;
    return Container(
      key: const Key('settings_discord_rpc_card'),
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
            strings.discordRpcTitle,
            style: const TextStyle(
              fontSize: 15,
              fontWeight: FontWeight.w700,
              color: AppColors.textPrimary,
            ),
          ),
          const SizedBox(height: 4),
          Text(
            strings.discordRpcSubtitle,
            style: const TextStyle(fontSize: 13, color: AppColors.textMuted),
          ),
          const SizedBox(height: 8),
          _SettingsRow(
            topDivider: false,
            title: strings.discordRpcEnableTitle,
            subtitle: strings.discordRpcEnableSubtitle,
            trailing: AppToggle(
              key: const Key('settings_discord_rpc_toggle'),
              value: rpcSettings.enabled,
              accentColor: palette.accent,
              semanticLabel: strings.discordRpcEnableTitle,
              onChanged: (value) => unawaited(
                app.settings.updateDiscordRpcSettings(enabled: value),
              ),
            ),
          ),
          _SettingsRow(
            title: strings.discordRpcShowPausedTitle,
            subtitle: strings.discordRpcShowPausedSubtitle,
            trailing: AppToggle(
              key: const Key('settings_discord_rpc_paused_toggle'),
              value: rpcSettings.showWhenPaused,
              accentColor: palette.accent,
              semanticLabel: strings.discordRpcShowPausedTitle,
              onChanged: (value) => unawaited(
                app.settings.updateDiscordRpcSettings(showWhenPaused: value),
              ),
            ),
          ),
          _SettingsRow(
            title: strings.discordRpcListenButtonTitle,
            subtitle: strings.discordRpcListenButtonSubtitle,
            trailing: AppToggle(
              key: const Key('settings_discord_rpc_button_toggle'),
              value: rpcSettings.showListenButton,
              accentColor: palette.accent,
              semanticLabel: strings.discordRpcListenButtonTitle,
              onChanged: (value) => unawaited(
                app.settings.updateDiscordRpcSettings(showListenButton: value),
              ),
            ),
          ),
          if (!rpcState.isConfigured)
            Padding(
              padding: const EdgeInsets.only(top: 6, bottom: 10),
              child: Text(
                strings.discordRpcUnconfiguredNote,
                style: const TextStyle(
                  fontSize: 12,
                  color: AppColors.textMuted,
                ),
              ),
            ),
          if (!rpcState.hasBundledAppId) ...[
            const SizedBox(height: 6),
            Text(
              strings.discordRpcAppIdLabel,
              style: const TextStyle(
                fontSize: 12.5,
                fontWeight: FontWeight.w600,
                color: AppColors.textPrimary,
              ),
            ),
            const SizedBox(height: 6),
            Row(
              children: [
                Expanded(
                  child: TextField(
                    key: const Key('settings_discord_app_id_field'),
                    controller: _discordAppIdController,
                    style: const TextStyle(
                      fontSize: 13,
                      color: AppColors.textPrimary,
                    ),
                    decoration: InputDecoration(
                      hintText: strings.discordRpcAppIdHint,
                      isDense: true,
                      contentPadding: const EdgeInsets.symmetric(
                        horizontal: 12,
                        vertical: 10,
                      ),
                    ),
                  ),
                ),
                const SizedBox(width: 8),
                OutlinedButton(
                  key: const Key('settings_discord_app_id_save'),
                  onPressed: () async {
                    await app.settings.updateDiscordRpcSettings(
                      customApplicationId: _discordAppIdController.text.trim(),
                    );
                    if (mounted) _showStatus(strings.discordRpcAppIdSaved);
                  },
                  child: Text(strings.discordRpcAppIdSave),
                ),
              ],
            ),
          ],
        ],
      ),
    );
  }

  Widget _buildScrobblingCard(
    AppState app,
    AppStrings strings,
    AppPaletteColors palette,
  ) {
    final st = app.scrobble.status;
    return Container(
      key: const Key('settings_scrobbling_card'),
      padding: const EdgeInsets.all(20),
      decoration: BoxDecoration(
        color: AppColors.card,
        borderRadius: BorderRadius.circular(12),
        border: Border.all(color: AppColors.border),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Wrap(
            spacing: 10,
            runSpacing: 6,
            alignment: WrapAlignment.spaceBetween,
            crossAxisAlignment: WrapCrossAlignment.center,
            children: [
              Text(
                strings.scrobblingTitle,
                style: const TextStyle(
                  fontSize: 15,
                  fontWeight: FontWeight.w700,
                  color: AppColors.textPrimary,
                ),
              ),
              if (st.pendingQueueCount > 0)
                Row(
                  mainAxisSize: MainAxisSize.min,
                  children: [
                    StatusPill(
                      label: strings.scrobblePendingQueue(st.pendingQueueCount),
                      color: Colors.amber,
                      filled: true,
                    ),
                    const SizedBox(width: 8),
                    TextButton(
                      key: const Key('settings_scrobble_flush_button'),
                      onPressed: st.busy
                          ? null
                          : () async {
                              final count = await app.scrobble
                                  .flushPendingQueue();
                              if (mounted) {
                                _showStatus(
                                  strings.scrobbleFlushedToast(count),
                                );
                              }
                            },
                      child: Text(strings.scrobbleFlushNow),
                    ),
                  ],
                ),
            ],
          ),
          const SizedBox(height: 4),
          Text(
            strings.scrobblingSubtitle,
            style: const TextStyle(fontSize: 13, color: AppColors.textMuted),
          ),
          const SizedBox(height: 14),
          const Divider(height: 1, color: AppColors.border),
          const SizedBox(height: 14),

          // ListenBrainz
          Wrap(
            spacing: 10,
            runSpacing: 6,
            crossAxisAlignment: WrapCrossAlignment.center,
            children: [
              Text(
                strings.listenBrainzTitle,
                style: const TextStyle(
                  fontSize: 14,
                  fontWeight: FontWeight.w700,
                  color: AppColors.textPrimary,
                ),
              ),
              StatusPill(
                label:
                    st.listenBrainzConnected && st.listenBrainzUsername != null
                    ? strings.scrobbleConnectedAs(st.listenBrainzUsername!)
                    : strings.scrobbleNotConnected,
                color: st.listenBrainzConnected
                    ? AppColors.statusGreen
                    : AppColors.textDim,
                filled: st.listenBrainzConnected,
              ),
            ],
          ),
          _SettingsRow(
            topDivider: false,
            title: strings.listenBrainzEnableTitle,
            subtitle: strings.listenBrainzEnableSubtitle,
            trailing: AppToggle(
              key: const Key('settings_listenbrainz_toggle'),
              value: st.listenBrainzEnabled,
              accentColor: palette.accent,
              semanticLabel: strings.listenBrainzEnableTitle,
              onChanged: st.listenBrainzConnected
                  ? (v) => unawaited(app.scrobble.setListenBrainzEnabled(v))
                  : null,
            ),
          ),
          if (!st.listenBrainzConnected) ...[
            TextField(
              key: const Key('settings_listenbrainz_token_field'),
              controller: _listenBrainzTokenController,
              obscureText: true,
              style: const TextStyle(
                fontSize: 13,
                color: AppColors.textPrimary,
              ),
              decoration: InputDecoration(
                labelText: strings.listenBrainzTokenLabel,
                hintText: strings.listenBrainzTokenHint,
                isDense: true,
                contentPadding: const EdgeInsets.symmetric(
                  horizontal: 12,
                  vertical: 10,
                ),
              ),
            ),
            const SizedBox(height: 8),
            Wrap(
              spacing: 8,
              runSpacing: 8,
              crossAxisAlignment: WrapCrossAlignment.center,
              children: [
                SizedBox(
                  width: 240,
                  child: TextField(
                    key: const Key('settings_listenbrainz_url_field'),
                    controller: _listenBrainzBaseUrlController,
                    style: const TextStyle(
                      fontSize: 12.5,
                      color: AppColors.textPrimary,
                    ),
                    decoration: InputDecoration(
                      labelText: strings.listenBrainzBaseUrlLabel,
                      hintText: kDefaultListenBrainzBaseUrl,
                      isDense: true,
                      contentPadding: const EdgeInsets.symmetric(
                        horizontal: 12,
                        vertical: 10,
                      ),
                    ),
                  ),
                ),
                FilledButton(
                  key: const Key('settings_listenbrainz_connect_button'),
                  onPressed: st.busy
                      ? null
                      : () async {
                          final res = await app.scrobble.connectListenBrainz(
                            token: _listenBrainzTokenController.text,
                            baseUrl: _listenBrainzBaseUrlController.text,
                          );
                          if (!mounted) return;
                          if (res case CommandSuccess<String>(:final value)) {
                            _listenBrainzTokenController.clear();
                            _showStatus(
                              strings.listenBrainzConnectedToast(value!),
                            );
                          } else if (res case CommandFailure(:final failure)) {
                            _showStatus(failure.userMessage, isError: true);
                          }
                        },
                  child: Text(strings.listenBrainzConnect),
                ),
              ],
            ),
          ] else
            OutlinedButton(
              key: const Key('settings_listenbrainz_disconnect_button'),
              onPressed: st.busy
                  ? null
                  : () async {
                      await app.scrobble.disconnectListenBrainz();
                      if (mounted) {
                        _showStatus(strings.listenBrainzDisconnectedToast);
                      }
                    },
              child: Text(strings.listenBrainzDisconnect),
            ),
        ],
      ),
    );
  }

  Widget _buildUpdatesCard(UpdateState updates, AppStrings strings) {
    return AnimatedBuilder(
      animation: updates,
      builder: (context, _) {
        final release = updates.availableRelease;
        final effectiveBytes = updates.effectiveDownloadBytes;
        final sizeLabel = effectiveBytes != null && effectiveBytes > 0
            ? strings.formatApproxDownloadSize(effectiveBytes)
            : null;
        final percent = (updates.downloadProgress * 100).round();
        final status = switch (updates.status) {
          UpdateStatus.idle =>
            updates.isSupported ? null : strings.updateWindowsOnly,
          UpdateStatus.checking => strings.updateChecking,
          UpdateStatus.upToDate => strings.updateUpToDate,
          UpdateStatus.available =>
            release == null
                ? null
                : (updates.isPatchEligible && sizeLabel != null
                      ? strings.updateAvailablePatch(release.version, sizeLabel)
                      : strings.updateAvailable(release.version)),
          UpdateStatus.downloading =>
            updates.isUsingFastPatch && sizeLabel != null
                ? strings.updateDownloadingPatch(percent, sizeLabel)
                : strings.updateDownloading(percent),
          UpdateStatus.installing =>
            updates.isUsingFastPatch
                ? strings.updateApplyingPatch
                : strings.updateInstalling,
          UpdateStatus.error => switch (updates.failure) {
            UpdateFailure.repositoryMissing => strings.updateRepositoryMissing,
            UpdateFailure.download => strings.updateDownloadFailed,
            UpdateFailure.install => strings.updateInstallFailed,
            _ => strings.updateCheckFailed,
          },
        };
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
                strings.updatesTitle,
                style: const TextStyle(
                  fontSize: 15,
                  fontWeight: FontWeight.w700,
                  color: AppColors.textPrimary,
                ),
              ),
              const SizedBox(height: 8),
              Text(
                strings.updateCurrentVersion(updates.currentVersion),
                style: const TextStyle(
                  color: AppColors.textMuted,
                  fontFeatures: AppTheme.tabularNums,
                ),
              ),
              const SizedBox(height: 4),
              Text(
                strings.licenseLegalese,
                style: const TextStyle(fontSize: 12, color: AppColors.textDim),
              ),
              if (status != null) ...[
                const SizedBox(height: 8),
                Text(
                  status,
                  style: const TextStyle(
                    color: AppColors.textPrimary,
                    fontFeatures: AppTheme.tabularNums,
                  ),
                ),
              ],
              const SizedBox(height: 12),
              Wrap(
                spacing: 8,
                runSpacing: 8,
                children: [
                  if (updates.isSupported) ...[
                    OutlinedButton(
                      onPressed: updates.isBusy
                          ? null
                          : updates.checkForUpdates,
                      child: Text(strings.updateCheck),
                    ),
                    if (release != null && !updates.isBusy)
                      FilledButton(
                        onPressed: updates.downloadAndInstall,
                        child: Text(strings.updateNow),
                      ),
                    if (release != null &&
                        trimInAppReleaseNotes(release.releaseNotes).isNotEmpty)
                      OutlinedButton(
                        onPressed: () => showReleaseNotes(
                          context,
                          strings: strings,
                          version: release.version,
                          notes: release.releaseNotes,
                        ),
                        child: Text(strings.updateWhatsNew),
                      ),
                  ],
                  OutlinedButton(
                    key: const Key('settings_licenses_button'),
                    onPressed: () => showLicensePage(
                      context: context,
                      applicationName: 'Sona',
                      applicationVersion: 'v${updates.currentVersion}',
                      applicationLegalese: strings.licenseLegalese,
                    ),
                    child: Text(strings.openSourceLicenses),
                  ),
                ],
              ),
            ],
          ),
        );
      },
    );
  }

  Widget _buildFeedbackCard(
    AppState app,
    AppStrings strings,
    AppPaletteColors palette,
  ) {
    final cooldownMinutes = app.feedback.remainingCooldownMinutes();
    return Container(
      key: const Key('settings_feedback_card'),
      padding: const EdgeInsets.all(20),
      decoration: BoxDecoration(
        color: AppColors.card,
        borderRadius: BorderRadius.circular(12),
        border: Border.all(color: AppColors.border),
      ),
      child: Wrap(
        spacing: 16,
        runSpacing: 12,
        alignment: WrapAlignment.spaceBetween,
        crossAxisAlignment: WrapCrossAlignment.center,
        children: [
          ConstrainedBox(
            constraints: const BoxConstraints(maxWidth: 460),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  strings.feedbackTitle,
                  style: const TextStyle(
                    fontSize: 15,
                    fontWeight: FontWeight.w700,
                    color: AppColors.textPrimary,
                  ),
                ),
                const SizedBox(height: 4),
                Text(
                  strings.feedbackSubtitle,
                  style: const TextStyle(
                    fontSize: 13,
                    color: AppColors.textMuted,
                  ),
                ),
                if (cooldownMinutes > 0) ...[
                  const SizedBox(height: 6),
                  Text(
                    strings.feedbackCooldownRemaining(cooldownMinutes),
                    key: const Key('settings_feedback_cooldown'),
                    style: const TextStyle(
                      fontSize: 12,
                      color: AppColors.textDim,
                    ),
                  ),
                ],
              ],
            ),
          ),
          OutlinedButton.icon(
            key: const Key('settings_feedback_button'),
            onPressed: () => unawaited(
              showFeedbackDialog(context, appState: app, strings: strings),
            ),
            icon: Icon(SonaIcons.feedback, size: 16, color: palette.accent),
            label: Text(strings.feedbackButton),
          ),
        ],
      ),
    );
  }

  Widget _buildProfileCard(
    AppState app,
    AppStrings strings,
    AppPaletteColors palette,
  ) {
    final settings = app.settings;
    final auth = settings.authStatus;
    const service = 'Google';
    final accountLabel = strings.profileSource(service);
    final account = settings.activeAccount;
    final connected = auth.isAuthenticated;
    final fallback = connected
        ? strings.accountConnected
        : strings.accountAnonymous;
    final handle = account?.handleOrEmail?.trim();
    final accountName = account?.displayName.trim() ?? '';
    final detail = handle != null && handle.isNotEmpty
        ? handle
        : accountName.isNotEmpty
        ? '$accountLabel: $accountName'
        : fallback;
    final effectiveName = settings.effectiveDisplayName;
    final effectiveAvatar = settings.effectiveAvatarSource;
    final initials = computeProfileInitials(
      displayName: effectiveName,
      email: app.sync.signedInEmail,
      authenticated: connected,
    );
    final sourceLabel = settings.hasCustomProfile
        ? strings.profileSourceCustom
        : (accountName.isNotEmpty ? accountLabel : fallback);
    final sourceColor = settings.hasCustomProfile
        ? palette.accent
        : auth.isAuthenticated
        ? AppColors.statusGreen
        : AppColors.textMuted;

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
          Wrap(
            spacing: 12,
            runSpacing: 8,
            alignment: WrapAlignment.spaceBetween,
            crossAxisAlignment: WrapCrossAlignment.center,
            children: [
              Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(
                    strings.profileSectionTitle,
                    style: const TextStyle(
                      fontSize: 15,
                      fontWeight: FontWeight.w700,
                      color: AppColors.textPrimary,
                    ),
                  ),
                  const SizedBox(height: 2),
                  Text(
                    strings.profileSectionSubtitle(service),
                    style: const TextStyle(
                      fontSize: 12.5,
                      color: AppColors.textMuted,
                    ),
                  ),
                ],
              ),
              StatusPill(label: sourceLabel, color: sourceColor, filled: true),
            ],
          ),
          const SizedBox(height: 16),
          Row(
            children: [
              ProfileAvatar(
                source: effectiveAvatar,
                initials: initials,
                size: 56,
                borderColor: AppColors.border,
              ),
              const SizedBox(width: 14),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      effectiveName ?? fallback,
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                      style: const TextStyle(
                        fontSize: 16,
                        fontWeight: FontWeight.w700,
                        color: AppColors.textPrimary,
                      ),
                    ),
                    const SizedBox(height: 3),
                    Text(
                      detail,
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
            ],
          ),
          const SizedBox(height: 16),
          Wrap(
            spacing: 10,
            runSpacing: 10,
            crossAxisAlignment: WrapCrossAlignment.center,
            children: [
              SizedBox(
                width: 260,
                child: TextField(
                  controller: _profileNameController,
                  style: const TextStyle(fontSize: 13),
                  decoration: InputDecoration(
                    labelText: strings.profileDisplayNameLabel,
                    hintText: strings.profileDisplayNameHint(service),
                    fillColor: const Color(0xFF141418),
                    isDense: true,
                  ),
                ),
              ),
              SizedBox(
                width: 320,
                child: TextField(
                  controller: _profileAvatarController,
                  style: const TextStyle(fontSize: 13),
                  decoration: InputDecoration(
                    labelText: strings.profileAvatarUrlLabel,
                    hintText: strings.profileAvatarUrlHint,
                    fillColor: const Color(0xFF141418),
                    isDense: true,
                  ),
                ),
              ),
            ],
          ),
          const SizedBox(height: 12),
          Wrap(
            spacing: 8,
            runSpacing: 8,
            children: [
              _PrimaryWhitePillButton(
                icon: SonaIcons.check,
                label: strings.profileSave,
                onPressed: () async {
                  final res = await settings.setCustomProfile(
                    displayName: _profileNameController.text,
                    avatarPath: _profileAvatarController.text,
                  );
                  if (!mounted) return;
                  if (res.ok) {
                    _showStatus(strings.profileSavedToast);
                  } else if (res case CommandFailure(:final failure)) {
                    _showStatus(failure.userMessage, isError: true);
                  }
                },
              ),
              _SurfacePillButton(
                icon: SonaIcons.image,
                label: strings.profileChoosePhoto,
                onPressed: () => _pickLocalProfileImage(strings),
              ),
              if (settings.hasCustomProfile)
                _SurfacePillButton(
                  icon: SonaIcons.refresh,
                  label: strings.profileReset(service),
                  onPressed: () async {
                    _profileNameController.clear();
                    _profileAvatarController.clear();
                    final res = await settings.resetCustomProfile();
                    if (!mounted) return;
                    if (res.ok) {
                      _showStatus(strings.profileResetToast(service));
                    } else if (res case CommandFailure(:final failure)) {
                      _showStatus(failure.userMessage, isError: true);
                    }
                  },
                ),
            ],
          ),
        ],
      ),
    );
  }

  Widget _buildGeneralCard(
    AppState app,
    AppStrings strings,
    AppPaletteColors palette,
    PlaybackSnapshot pb,
  ) {
    final settings = app.settings;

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
            strings.generalSectionTitle,
            style: const TextStyle(
              fontSize: 15,
              fontWeight: FontWeight.w700,
              color: AppColors.textPrimary,
            ),
          ),
          const SizedBox(height: 6),

          // Luna: en el escritorio no hay idioma que elegir, ni menu de listas, ni foco de ventana.
          if (!Escritorio.activo)
            _SettingsRow(
              topDivider: false,
              title: strings.languageTitle,
              subtitle: strings.languageLabel,
              trailing: const Text('English'),
            ),
          if (app.apple.activa && app.appleInstalada)
            _SettingsRow(
              topDivider: false,
              title: 'Sonido de la app de Apple Music',
              subtitle: settings.sonidoDeApple
                  ? 'Suena la app oficial con tu suscripción, sin que se vea. El ecualizador y el volumen parejo de Sona no se aplican ahí.'
                  : 'Suena Sona, con su ecualizador y su volumen parejo.',
              trailing: AppToggle(
                key: const Key('settings_sonido_apple'),
                value: settings.sonidoDeApple,
                accentColor: palette.accent,
                semanticLabel: 'Sonido de la app de Apple Music',
                onChanged: settings.setSonidoDeApple,
              ),
            ),
          // Audio preferences for the local player
          _SettingsRow(
            topDivider:
                !Escritorio.activo || (app.apple.activa && app.appleInstalada),
            title: strings.loudnessTitle,
            subtitle: strings.loudnessSubtitle(pb.appliedVolumeTrimDb),
            trailing: AppToggle(
              value: settings.loudnessNormalizationEnabled,
              accentColor: palette.accent,
              semanticLabel: strings.loudnessTitle,
              onChanged: settings.setLoudnessNormalization,
            ),
          ),
          _SettingsRow(
            title: strings.smoothPauseFadeTitle,
            subtitle: strings.smoothPauseFadeSubtitle,
            trailing: AppToggle(
              key: const Key('settings_smooth_pause_fade_toggle'),
              value: settings.smoothPauseFadeEnabled,
              accentColor: palette.accent,
              semanticLabel: strings.smoothPauseFadeTitle,
              onChanged: settings.setSmoothPauseFadeEnabled,
            ),
          ),

          // YouTube Watch-History & Recommendation Reporting
          _SettingsRow(
            title: strings.reportYtHistoryTitle,
            subtitle: strings.reportYtHistorySubtitle,
            trailing: AppToggle(
              value: settings.reportYouTubeHistory,
              accentColor: palette.accent,
              semanticLabel: strings.reportYtHistoryTitle,
              onChanged: settings.setReportYouTubeHistory,
            ),
          ),

          Padding(
            padding: const EdgeInsets.only(top: 12, bottom: 4),
            child: Text(
              strings.appearancePerformanceTitle,
              style: const TextStyle(
                fontSize: 13,
                fontWeight: FontWeight.w700,
                color: AppColors.textPrimary,
              ),
            ),
          ),
          _ThemeColorSection(
            strings: strings,
            mode: settings.themeColorMode,
            selectedColorId: settings.staticThemeColorId,
            accentColor: palette.accent,
            onSelectMode: (mode) => unawaited(settings.setThemeColorMode(mode)),
            onSelectColor: (id) => unawaited(settings.setStaticThemeColor(id)),
          ),
          _SettingsRow(
            title: strings.playerBarLayoutTitle,
            subtitle: strings.playerBarLayoutSubtitle,
            trailing: SonaSelectMenu<PlayerBarLayout>(
              key: const Key('settings_player_bar_layout'),
              selectedValue: settings.playerBarLayout,
              semanticLabel: strings.playerBarLayoutTitle,
              reducedMotion: settings.performanceMode,
              width: 210,
              menuWidth: 210,
              menuKey: const Key('player-bar-layout-menu'),
              highlightKey: const Key('player-bar-layout-highlight'),
              options: [
                SonaSelectOption(
                  value: PlayerBarLayout.youtubeMusic,
                  label: strings.layoutYouTubeMusic,
                  itemKey: const ValueKey('player-bar-layout-youtubeMusic'),
                ),
                SonaSelectOption(
                  value: PlayerBarLayout.centered,
                  label: strings.layoutCenteredPlayer,
                  itemKey: const ValueKey('player-bar-layout-centered'),
                ),
              ],
              onSelected: (layout) =>
                  unawaited(settings.setPlayerBarLayout(layout)),
            ),
          ),
          if (!Escritorio.activo)
            _SettingsRow(
              title: strings.sidebarPlaylistLayoutTitle,
              subtitle: strings.sidebarPlaylistLayoutSubtitle,
              trailing: SonaSelectMenu<SidebarPlaylistLayout>(
                key: const Key('settings_sidebar_playlist_layout'),
                selectedValue: settings.sidebarPlaylistLayout,
                semanticLabel: strings.sidebarPlaylistLayoutTitle,
                reducedMotion: settings.performanceMode,
                width: 210,
                menuWidth: 210,
                menuKey: const Key('sidebar-playlist-layout-menu'),
                highlightKey: const Key('sidebar-playlist-layout-highlight'),
                options: [
                  SonaSelectOption(
                    value: SidebarPlaylistLayout.youtubeMusic,
                    label: strings.layoutYouTubeMusic,
                    itemKey: const ValueKey(
                      'sidebar-playlist-layout-youtubeMusic',
                    ),
                  ),
                  SonaSelectOption(
                    value: SidebarPlaylistLayout.artwork,
                    label: strings.layoutArtworkSidebar,
                    itemKey: const ValueKey('sidebar-playlist-layout-artwork'),
                  ),
                ],
                onSelected: (layout) =>
                    unawaited(settings.setSidebarPlaylistLayout(layout)),
              ),
            ),
          _SettingsRow(
            title: strings.heatwaveTitle,
            subtitle: Escritorio.activo
                ? 'La onda de colores que se mueve en la página «Sonando».'
                : strings.heatwaveSubtitle,
            trailing: ValueListenableBuilder<bool>(
              valueListenable: settings.liveBackdrop,
              builder: (_, enabled, _) => AppToggle(
                key: const Key('settings_heatwave_toggle'),
                value: enabled && !settings.reduceVisualMotion,
                accentColor: palette.accent,
                semanticLabel: strings.heatwaveTitle,
                onChanged: settings.setResonanceEnabled,
              ),
            ),
          ),
          _SettingsRow(
            title: strings.performanceModeTitle,
            subtitle: strings.performanceModeSubtitle,
            trailing: CompositedTransformTarget(
              link: widget.guideLink ?? _fallbackGuideLink,
              child: AppToggle(
                key: const Key('settings_performance_mode_toggle'),
                value: settings.performanceMode,
                accentColor: palette.accent,
                semanticLabel: strings.performanceModeTitle,
                onChanged: settings.setPerformanceMode,
              ),
            ),
          ),
          if (!Escritorio.activo)
            _SettingsRow(
              title: strings.pauseUnfocusedAnimationsTitle,
              subtitle: strings.pauseUnfocusedAnimationsSubtitle,
              trailing: Opacity(
                opacity: settings.performanceMode ? 0.45 : 1,
                child: AppToggle(
                  key: const Key('settings_pause_unfocused_animations_toggle'),
                  value: settings.pauseAnimationsWhenUnfocused,
                  accentColor: palette.accent,
                  semanticLabel: strings.pauseUnfocusedAnimationsTitle,
                  onChanged: settings.performanceMode
                      ? null
                      : settings.setPauseAnimationsWhenUnfocused,
                ),
              ),
            ),
          const Divider(height: 1, color: AppColors.border),
          const SizedBox(height: 14),
          Wrap(
            spacing: 8,
            runSpacing: 8,
            children: [
              _SurfacePillButton(
                icon: SonaIcons.refresh,
                label: strings.recreateEngineLabel(pb.engineInstanceId),
                onPressed: app.playback.recreateEngine,
              ),
              _SurfacePillButton(
                key: const Key('settings_copy_diagnostics_button'),
                icon: SonaIcons.copy,
                label: strings.copyDiagnosticsLabel,
                onPressed: () {
                  final report = app.buildDiagnosticsReport();
                  unawaited(Clipboard.setData(ClipboardData(text: report)));
                  _showStatus(strings.diagnosticsCopiedToast);
                },
              ),
            ],
          ),
        ],
      ),
    );
  }

  Widget _buildAudioDevicesCard(
    AppState app,
    AppStrings strings,
    AppPaletteColors palette,
    PlaybackSnapshot pb,
  ) {
    final devices = app.playback.currentAudioDevices;
    final activeId = pb.audioDeviceId ?? 'auto';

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
            strings.audioOutputTitle,
            style: const TextStyle(
              fontSize: 15,
              fontWeight: FontWeight.w700,
              color: AppColors.textPrimary,
            ),
          ),
          const SizedBox(height: 14),
          if (devices.isEmpty)
            Container(
              padding: const EdgeInsets.all(14),
              decoration: BoxDecoration(
                borderRadius: BorderRadius.circular(8),
                border: Border.all(color: AppColors.border),
              ),
              child: Row(
                children: [
                  Container(
                    width: 34,
                    height: 34,
                    decoration: BoxDecoration(
                      color: AppColors.border,
                      borderRadius: BorderRadius.circular(8),
                    ),
                    child: const Icon(
                      SonaIcons.volumeHigh,
                      size: 17,
                      color: AppColors.textMuted,
                    ),
                  ),
                  const SizedBox(width: 12),
                  Expanded(
                    child: Text(
                      strings.audioOutputEmpty,
                      style: const TextStyle(
                        fontSize: 13,
                        color: AppColors.textMuted,
                      ),
                    ),
                  ),
                ],
              ),
            )
          else
            Column(
              children: [
                for (var i = 0; i < devices.length; i++) ...[
                  _AudioDeviceRadioCard(
                    device: devices[i],
                    selected: devices[i].id == activeId,
                    accentColor: palette.accent,
                    onTap: () => app.playback.setAudioDevice(devices[i].id),
                  ),
                  if (i < devices.length - 1) const SizedBox(height: 8),
                ],
              ],
            ),
        ],
      ),
    );
  }
}

final class _SettingsRow extends StatelessWidget {
  const _SettingsRow({
    required this.title,
    required this.subtitle,
    required this.trailing,
    this.topDivider = true,
  });

  final String title;
  final String subtitle;
  final Widget trailing;
  final bool topDivider;

  @override
  Widget build(BuildContext context) {
    return Container(
      padding: const EdgeInsets.symmetric(vertical: 14),
      decoration: topDivider
          ? const BoxDecoration(
              border: Border(top: BorderSide(color: AppColors.border)),
            )
          : null,
      child: Wrap(
        spacing: 12,
        runSpacing: 8,
        alignment: WrapAlignment.spaceBetween,
        crossAxisAlignment: WrapCrossAlignment.center,
        children: [
          Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(
                title,
                style: const TextStyle(
                  fontSize: 14,
                  fontWeight: FontWeight.w600,
                  color: AppColors.textPrimary,
                ),
              ),
              const SizedBox(height: 3),
              Text(
                subtitle,
                style: const TextStyle(
                  fontSize: 12.5,
                  color: AppColors.textMuted,
                ),
              ),
            ],
          ),
          trailing,
        ],
      ),
    );
  }
}

final class _ThemeColorSection extends StatelessWidget {
  const _ThemeColorSection({
    required this.strings,
    required this.mode,
    required this.selectedColorId,
    required this.accentColor,
    required this.onSelectMode,
    required this.onSelectColor,
  });

  final AppStrings strings;
  final ThemeColorMode mode;
  final String selectedColorId;
  final Color accentColor;
  final ValueChanged<ThemeColorMode> onSelectMode;
  final ValueChanged<String> onSelectColor;

  @override
  Widget build(BuildContext context) {
    final isStatic = mode == ThemeColorMode.staticColor;
    final disableAnim = MediaQuery.disableAnimationsOf(context);
    final animDuration = disableAnim
        ? Duration.zero
        : const Duration(milliseconds: 280);

    return Container(
      key: const Key('settings_theme_color_section'),
      padding: const EdgeInsets.symmetric(vertical: 14),
      decoration: const BoxDecoration(
        border: Border(top: BorderSide(color: AppColors.border)),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(
            strings.themeColorTitle,
            style: const TextStyle(
              fontSize: 14,
              fontWeight: FontWeight.w600,
              color: AppColors.textPrimary,
            ),
          ),
          const SizedBox(height: 3),
          Text(
            strings.themeColorSubtitle,
            style: const TextStyle(fontSize: 12.5, color: AppColors.textMuted),
          ),
          const SizedBox(height: 12),
          Wrap(
            spacing: 8,
            runSpacing: 8,
            children: [
              _ThemeModeButton(
                key: const Key('theme-mode-dynamic'),
                label: strings.themeModeDynamic,
                selected: !isStatic,
                accentColor: accentColor,
                onTap: () => onSelectMode(ThemeColorMode.dynamicAlbumArt),
              ),
              _ThemeModeButton(
                key: const Key('theme-mode-static'),
                label: strings.themeModeStatic,
                selected: isStatic,
                accentColor: accentColor,
                onTap: () => onSelectMode(ThemeColorMode.staticColor),
              ),
            ],
          ),
          ClipRect(
            child: AnimatedSize(
              duration: animDuration,
              curve: Curves.easeOutCubic,
              alignment: Alignment.topLeft,
              child: isStatic
                  ? AnimatedOpacity(
                      duration: animDuration,
                      curve: Curves.easeOutCubic,
                      opacity: 1.0,
                      child: Padding(
                        key: const Key('static-theme-palette-grid'),
                        padding: const EdgeInsets.only(top: 14),
                        child: Wrap(
                          spacing: 10,
                          runSpacing: 10,
                          children: [
                            for (var i = 0; i < kStaticThemeColors.length; i++)
                              _AnimatedColorSwatch(
                                preset: kStaticThemeColors[i],
                                index: i,
                                selected:
                                    kStaticThemeColors[i].id == selectedColorId,
                                disableAnimations: disableAnim,
                                onTap: () =>
                                    onSelectColor(kStaticThemeColors[i].id),
                              ),
                          ],
                        ),
                      ),
                    )
                  : const SizedBox(width: double.infinity, height: 0),
            ),
          ),
        ],
      ),
    );
  }
}

final class _ThemeModeButton extends StatefulWidget {
  const _ThemeModeButton({
    super.key,
    required this.label,
    required this.selected,
    required this.accentColor,
    required this.onTap,
  });

  final String label;
  final bool selected;
  final Color accentColor;
  final VoidCallback onTap;

  @override
  State<_ThemeModeButton> createState() => _ThemeModeButtonState();
}

final class _ThemeModeButtonState extends State<_ThemeModeButton> {
  bool _hovered = false;

  @override
  Widget build(BuildContext context) {
    final disableAnim = MediaQuery.disableAnimationsOf(context);
    return MouseRegion(
      cursor: SystemMouseCursors.click,
      onEnter: (_) => setState(() => _hovered = true),
      onExit: (_) => setState(() => _hovered = false),
      child: GestureDetector(
        onTap: widget.onTap,
        child: AnimatedContainer(
          duration: disableAnim
              ? Duration.zero
              : const Duration(milliseconds: 160),
          curve: Curves.easeOutCubic,
          padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 9),
          decoration: BoxDecoration(
            color: widget.selected
                ? widget.accentColor.withValues(alpha: 0.18)
                : (_hovered ? AppColors.cardHover : AppColors.panel),
            borderRadius: BorderRadius.circular(10),
            border: Border.all(
              color: widget.selected
                  ? widget.accentColor.withValues(alpha: 0.72)
                  : (_hovered ? AppColors.borderHover : AppColors.border),
              width: widget.selected ? 1.2 : 1.0,
            ),
          ),
          child: Text(
            widget.label,
            style: TextStyle(
              fontSize: 13,
              fontWeight: widget.selected ? FontWeight.w600 : FontWeight.w500,
              color: widget.selected
                  ? AppColors.textPrimary
                  : AppColors.textMuted,
            ),
          ),
        ),
      ),
    );
  }
}

final class _AnimatedColorSwatch extends StatefulWidget {
  const _AnimatedColorSwatch({
    required this.preset,
    required this.index,
    required this.selected,
    required this.disableAnimations,
    required this.onTap,
  });

  final StaticThemeColor preset;
  final int index;
  final bool selected;
  final bool disableAnimations;
  final VoidCallback onTap;

  @override
  State<_AnimatedColorSwatch> createState() => _AnimatedColorSwatchState();
}

final class _AnimatedColorSwatchState extends State<_AnimatedColorSwatch>
    with SingleTickerProviderStateMixin {
  late final AnimationController _enterCtrl;
  late final CurvedAnimation _revealCurve;
  bool _hovered = false;

  @override
  void initState() {
    super.initState();
    final delayMs = widget.index * 16;
    final totalMs = 200 + delayMs;
    _enterCtrl = AnimationController(
      vsync: this,
      duration: widget.disableAnimations
          ? Duration.zero
          : Duration(milliseconds: totalMs),
      value: widget.disableAnimations ? 1.0 : 0.0,
    );
    final startFrac = (delayMs / totalMs).clamp(0.0, 0.7);
    _revealCurve = CurvedAnimation(
      parent: _enterCtrl,
      curve: Interval(startFrac, 1.0, curve: Curves.easeOutCubic),
    );
    if (!widget.disableAnimations) {
      _enterCtrl.forward();
    }
  }

  @override
  void dispose() {
    _revealCurve.dispose();
    _enterCtrl.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final swatchColor = Color(widget.preset.seedArgb);
    final checkColor = swatchColor.computeLuminance() > 0.55
        ? const Color(0xFF0A0A0D)
        : Colors.white;

    final swatch = Tooltip(
      message: widget.preset.label,
      child: Semantics(
        button: true,
        selected: widget.selected,
        label: widget.preset.label,
        child: MouseRegion(
          cursor: SystemMouseCursors.click,
          onEnter: (_) => setState(() => _hovered = true),
          onExit: (_) => setState(() => _hovered = false),
          child: GestureDetector(
            key: Key('static-theme-color-${widget.preset.id}'),
            onTap: widget.onTap,
            child: AnimatedContainer(
              duration: widget.disableAnimations
                  ? Duration.zero
                  : const Duration(milliseconds: 160),
              width: 34,
              height: 34,
              padding: const EdgeInsets.all(2.5),
              decoration: BoxDecoration(
                shape: BoxShape.circle,
                border: Border.all(
                  color: widget.selected
                      ? Colors.white
                      : (_hovered
                            ? Colors.white.withValues(alpha: 0.45)
                            : Colors.white.withValues(alpha: 0.14)),
                  width: widget.selected ? 2.0 : 1.0,
                ),
              ),
              child: DecoratedBox(
                decoration: BoxDecoration(
                  color: swatchColor,
                  shape: BoxShape.circle,
                ),
                child: widget.selected
                    ? Center(
                        child: Icon(
                          SonaIcons.check,
                          size: 14,
                          color: checkColor,
                        ),
                      )
                    : null,
              ),
            ),
          ),
        ),
      ),
    );

    if (widget.disableAnimations) {
      return swatch;
    }

    return AnimatedBuilder(
      animation: _revealCurve,
      child: swatch,
      builder: (context, child) {
        final t = _revealCurve.value;
        return Opacity(
          opacity: t,
          child: Transform.translate(
            offset: Offset(0, (1.0 - t) * 8.0),
            child: child,
          ),
        );
      },
    );
  }
}

final class _AudioDeviceRadioCard extends StatelessWidget {
  const _AudioDeviceRadioCard({
    required this.device,
    required this.selected,
    required this.accentColor,
    required this.onTap,
  });

  final AudioDevice device;
  final bool selected;
  final Color accentColor;
  final VoidCallback onTap;

  IconData _iconForDevice() {
    final hay = '${device.description} ${device.id}'.toLowerCase();
    if (hay.contains('headphone') ||
        hay.contains('headset') ||
        hay.contains('bluetooth') ||
        hay.contains('ear') ||
        hay.contains('airpod') ||
        hay.contains('wh-')) {
      return SonaIcons.headphones;
    }
    if (hay.contains('hdmi') ||
        hay.contains('display') ||
        hay.contains('monitor') ||
        hay.contains('nvidia') ||
        hay.contains('amd')) {
      return SonaIcons.monitor;
    }
    return SonaIcons.volumeHigh;
  }

  @override
  Widget build(BuildContext context) {
    return InkWell(
      onTap: onTap,
      borderRadius: BorderRadius.circular(8),
      child: AnimatedContainer(
        duration: const Duration(milliseconds: 150),
        padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 10),
        decoration: BoxDecoration(
          color: selected
              ? accentColor.withValues(alpha: 0.08)
              : Colors.transparent,
          borderRadius: BorderRadius.circular(8),
          border: Border.all(
            color: selected
                ? accentColor.withValues(alpha: 0.55)
                : AppColors.border,
          ),
        ),
        child: Row(
          children: [
            Container(
              width: 34,
              height: 34,
              decoration: BoxDecoration(
                color: AppColors.border,
                borderRadius: BorderRadius.circular(8),
              ),
              child: Icon(
                _iconForDevice(),
                size: 17,
                color: AppColors.textMuted,
              ),
            ),
            const SizedBox(width: 12),
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(
                    device.description.isNotEmpty
                        ? device.description
                        : device.id,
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
                    device.id,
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
            const SizedBox(width: 10),
            AnimatedContainer(
              duration: const Duration(milliseconds: 150),
              width: 16,
              height: 16,
              decoration: BoxDecoration(
                shape: BoxShape.circle,
                border: Border.all(
                  color: selected ? accentColor : const Color(0xFF44444E),
                  width: selected ? 5.0 : 2.0,
                ),
              ),
            ),
          ],
        ),
      ),
    );
  }
}

final class _EqualizerCurveCard extends StatefulWidget {
  const _EqualizerCurveCard({
    required this.equalizer,
    required this.strings,
    required this.accentColor,
    required this.onPreview,
    required this.onCommit,
  });

  final EqualizerSettings equalizer;
  final AppStrings strings;
  final Color accentColor;
  final void Function(EqualizerSettings eq) onPreview;
  final Future<CommandResult> Function(EqualizerSettings eq) onCommit;

  @override
  State<_EqualizerCurveCard> createState() => _EqualizerCurveCardState();
}

final class _EqualizerCurveCardState extends State<_EqualizerCurveCard> {
  late final ValueNotifier<EqualizerSettings> _draftEq;
  bool _isDragging = false;

  @override
  void initState() {
    super.initState();
    _draftEq = ValueNotifier<EqualizerSettings>(widget.equalizer);
  }

  @override
  void didUpdateWidget(covariant _EqualizerCurveCard oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (!_isDragging && oldWidget.equalizer != widget.equalizer) {
      _draftEq.value = widget.equalizer;
    }
  }

  @override
  void dispose() {
    _draftEq.dispose();
    super.dispose();
  }

  void _handlePreviewBand(int index, double rawGain) {
    final snapped = (rawGain * 10).round() / 10.0;
    final next = _draftEq.value
        .copyWith(enabled: true)
        .withBandGain(index, snapped);
    _draftEq.value = next;
    widget.onPreview(next);
  }

  void _handleCommitCurrent() {
    _isDragging = false;
    unawaited(widget.onCommit(_draftEq.value));
  }

  void _handleResetBand(int index) {
    _isDragging = false;
    final next = _draftEq.value
        .copyWith(enabled: true)
        .withBandGain(index, 0.0);
    _draftEq.value = next;
    unawaited(widget.onCommit(next));
  }

  void _handleSelectPreset(EqualizerPreset preset) {
    _isDragging = false;
    final next = preset.toSettings(enabled: true);
    _draftEq.value = next;
    unawaited(widget.onCommit(next));
  }

  void _handleToggleEnabled(bool enabled) {
    _isDragging = false;
    final next = _draftEq.value.copyWith(enabled: enabled);
    _draftEq.value = next;
    unawaited(widget.onCommit(next));
  }

  @override
  Widget build(BuildContext context) {
    final strings = widget.strings;
    final accentColor = widget.accentColor;

    return RepaintBoundary(
      child: ValueListenableBuilder<EqualizerSettings>(
        valueListenable: _draftEq,
        builder: (context, eq, _) {
          final isCustom = eq.presetName == null;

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
                Wrap(
                  spacing: 12,
                  runSpacing: 10,
                  alignment: WrapAlignment.spaceBetween,
                  crossAxisAlignment: WrapCrossAlignment.center,
                  children: [
                    Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Text(
                          strings.eqSectionTitle,
                          style: const TextStyle(
                            fontSize: 15,
                            fontWeight: FontWeight.w700,
                            color: AppColors.textPrimary,
                          ),
                        ),
                        const SizedBox(height: 3),
                        Text(
                          strings.eqSectionSubtitle,
                          style: const TextStyle(
                            fontSize: 13,
                            color: AppColors.textMuted,
                          ),
                        ),
                      ],
                    ),
                    Row(
                      mainAxisSize: MainAxisSize.min,
                      children: [
                        Text(
                          strings.enabledLabel,
                          style: const TextStyle(
                            fontSize: 13,
                            color: AppColors.textMuted,
                          ),
                        ),
                        const SizedBox(width: 10),
                        AppToggle(
                          value: eq.enabled,
                          accentColor: accentColor,
                          semanticLabel: strings.eqSectionTitle,
                          onChanged: _handleToggleEnabled,
                        ),
                      ],
                    ),
                  ],
                ),
                const SizedBox(height: 16),

                // Preset chips matching Screenshot #3 (.chip.on: 16% accent bg, 50% accent border)
                Wrap(
                  spacing: 8,
                  runSpacing: 8,
                  children: [
                    for (final preset in EqualizerPresets.all)
                      _EqPresetChip(
                        label: strings.eqPresetLabel(preset.name),
                        selected: eq.presetName == preset.name,
                        accentColor: accentColor,
                        onTap: () => _handleSelectPreset(preset),
                      ),
                    _EqPresetChip(
                      label: strings.eqPresetCustom,
                      selected: isCustom,
                      accentColor: accentColor,
                      onTap: () {},
                    ),
                  ],
                ),
                const SizedBox(height: 20),

                // 10-band vertical sliders with rectangular white pill thumbs + smooth S-curve
                LayoutBuilder(
                  builder: (context, constraints) {
                    final canvasWidth = constraints.maxWidth < 520
                        ? 520.0
                        : constraints.maxWidth;

                    return SingleChildScrollView(
                      scrollDirection: Axis.horizontal,
                      child: SizedBox(
                        width: canvasWidth,
                        child: Column(
                          children: [
                            // Top dB readout row (+7, +6, +4, 0, ...) — double-tap resets band to 0 dB
                            Row(
                              children: [
                                for (var i = 0; i < 10; i++)
                                  Expanded(
                                    child: GestureDetector(
                                      behavior: HitTestBehavior.opaque,
                                      onDoubleTap: () => _handleResetBand(i),
                                      child: Padding(
                                        padding: const EdgeInsets.symmetric(
                                          vertical: 2,
                                        ),
                                        child: Center(
                                          child: Text(
                                            _formatEqDb(eq.bandGainsDb[i]),
                                            key: Key('eq_band_readout_$i'),
                                            style: const TextStyle(
                                              fontFamily: 'monospace',
                                              fontSize: 11.5,
                                              color: AppColors.textMuted,
                                            ),
                                          ),
                                        ),
                                      ),
                                    ),
                                  ),
                              ],
                            ),
                            const SizedBox(height: 8),

                            // 160px curve + 10 continuous vertical sliders (double-tap resets band to 0 dB)
                            SizedBox(
                              height: 160,
                              child: Stack(
                                children: [
                                  Positioned.fill(
                                    child: RepaintBoundary(
                                      child: CustomPaint(
                                        painter: _EqBezierCurvePainter(
                                          gainsDb: eq.bandGainsDb,
                                          accentColor: eq.enabled
                                              ? accentColor
                                              : AppColors.textDim,
                                          enabled: eq.enabled,
                                        ),
                                      ),
                                    ),
                                  ),
                                  Row(
                                    children: [
                                      for (var i = 0; i < 10; i++)
                                        Expanded(
                                          child: _EqVerticalBandSlider(
                                            key: Key('eq_band_slider_$i'),
                                            value: eq.bandGainsDb[i].clamp(
                                              kEqMinGainDb,
                                              kEqMaxGainDb,
                                            ),
                                            min: kEqMinGainDb,
                                            max: kEqMaxGainDb,
                                            accentColor: accentColor,
                                            onChangeStart: () =>
                                                _isDragging = true,
                                            onChanged: (v) =>
                                                _handlePreviewBand(i, v),
                                            onChangeEnd: _handleCommitCurrent,
                                            onDoubleTap: () =>
                                                _handleResetBand(i),
                                          ),
                                        ),
                                    ],
                                  ),
                                ],
                              ),
                            ),
                            const SizedBox(height: 8),

                            // Bottom frequency labels (31, 62, 125, ..., 16k)
                            Row(
                              children: [
                                for (var i = 0; i < 10; i++)
                                  Expanded(
                                    child: Center(
                                      child: Text(
                                        kEqualizerBandLabels[i],
                                        style: const TextStyle(
                                          fontFamily: 'monospace',
                                          fontSize: 11.5,
                                          fontWeight: FontWeight.w600,
                                          color: AppColors.textDim,
                                        ),
                                      ),
                                    ),
                                  ),
                              ],
                            ),
                          ],
                        ),
                      ),
                    );
                  },
                ),
              ],
            ),
          );
        },
      ),
    );
  }

  String _formatEqDb(double db) {
    final rounded = db.roundToDouble();
    final isWhole = (db - rounded).abs() < 0.05;
    final numStr = isWhole ? '${db.round()}' : db.toStringAsFixed(1);
    return db > 0.05 ? '+$numStr' : numStr;
  }
}

/// Zero-OverlayPortal vertical EQ band slider with rectangular pill thumb,
/// 60+ FPS direct vertical drag, tap-to-set, double-tap reset to 0 dB, and
/// clean Windows-safe Semantics.
final class _EqVerticalBandSlider extends StatefulWidget {
  const _EqVerticalBandSlider({
    super.key,
    required this.value,
    required this.min,
    required this.max,
    required this.accentColor,
    required this.onChangeStart,
    required this.onChanged,
    required this.onChangeEnd,
    required this.onDoubleTap,
  });

  final double value;
  final double min;
  final double max;
  final Color accentColor;
  final VoidCallback onChangeStart;
  final ValueChanged<double> onChanged;
  final VoidCallback onChangeEnd;
  final VoidCallback onDoubleTap;

  @override
  State<_EqVerticalBandSlider> createState() => _EqVerticalBandSliderState();
}

final class _EqVerticalBandSliderState extends State<_EqVerticalBandSlider> {
  static const double _verticalPad = 14.0;
  bool _hovered = false;

  double _valueFromLocalDy(double dy, double boxHeight) {
    final trackHeight = (boxHeight - _verticalPad * 2).clamp(
      1.0,
      double.infinity,
    );
    final normalized = (1.0 - ((dy - _verticalPad) / trackHeight)).clamp(
      0.0,
      1.0,
    );
    return (widget.min + normalized * (widget.max - widget.min)).clamp(
      widget.min,
      widget.max,
    );
  }

  @override
  Widget build(BuildContext context) {
    final span = (widget.max - widget.min).abs();
    final fraction = span > 0
        ? ((widget.value - widget.min) / span).clamp(0.0, 1.0)
        : 0.5;
    final valLabel = '${widget.value.toStringAsFixed(1)} dB';
    final incLabel =
        '${(widget.value + 1.0).clamp(widget.min, widget.max).toStringAsFixed(1)} dB';
    final decLabel =
        '${(widget.value - 1.0).clamp(widget.min, widget.max).toStringAsFixed(1)} dB';

    return Semantics(
      container: true,
      slider: true,
      enabled: true,
      value: valLabel,
      increasedValue: incLabel,
      decreasedValue: decLabel,
      onIncrease: () {
        widget.onChangeStart();
        widget.onChanged((widget.value + 1.0).clamp(widget.min, widget.max));
        widget.onChangeEnd();
      },
      onDecrease: () {
        widget.onChangeStart();
        widget.onChanged((widget.value - 1.0).clamp(widget.min, widget.max));
        widget.onChangeEnd();
      },
      child: MouseRegion(
        cursor: SystemMouseCursors.click,
        onEnter: (_) => setState(() => _hovered = true),
        onExit: (_) => setState(() => _hovered = false),
        child: LayoutBuilder(
          builder: (context, constraints) {
            final boxHeight = constraints.maxHeight;
            final trackHeight = (boxHeight - _verticalPad * 2).clamp(
              0.0,
              double.infinity,
            );
            final thumbCenterY = _verticalPad + (1.0 - fraction) * trackHeight;

            return GestureDetector(
              behavior: HitTestBehavior.opaque,
              onDoubleTap: widget.onDoubleTap,
              onTapDown: (d) {
                widget.onChangeStart();
                widget.onChanged(
                  _valueFromLocalDy(d.localPosition.dy, boxHeight),
                );
                widget.onChangeEnd();
              },
              onVerticalDragStart: (d) {
                widget.onChangeStart();
                widget.onChanged(
                  _valueFromLocalDy(d.localPosition.dy, boxHeight),
                );
              },
              onVerticalDragUpdate: (d) {
                widget.onChanged(
                  _valueFromLocalDy(d.localPosition.dy, boxHeight),
                );
              },
              onVerticalDragEnd: (_) => widget.onChangeEnd(),
              onVerticalDragCancel: widget.onChangeEnd,
              child: Stack(
                alignment: Alignment.topCenter,
                clipBehavior: Clip.none,
                children: [
                  Positioned(
                    top: _verticalPad,
                    bottom: _verticalPad,
                    child: Container(
                      width: 4.0,
                      decoration: BoxDecoration(
                        color: const Color(0xFF2E2E36),
                        borderRadius: BorderRadius.circular(999),
                      ),
                    ),
                  ),
                  Positioned(
                    top: (thumbCenterY - 7.5).clamp(
                      0.0,
                      (boxHeight - 15.0).clamp(0.0, double.infinity),
                    ),
                    child: Container(
                      width: 23,
                      height: 15,
                      alignment: Alignment.center,
                      decoration: BoxDecoration(
                        color: AppColors.card,
                        borderRadius: BorderRadius.circular(5),
                        boxShadow: _hovered
                            ? [
                                BoxShadow(
                                  color: widget.accentColor.withValues(
                                    alpha: 0.25,
                                  ),
                                  blurRadius: 8,
                                ),
                              ]
                            : null,
                      ),
                      child: Container(
                        width: 18,
                        height: 10,
                        decoration: BoxDecoration(
                          color: AppColors.textPrimary,
                          borderRadius: BorderRadius.circular(3),
                        ),
                      ),
                    ),
                  ),
                ],
              ),
            );
          },
        ),
      ),
    );
  }
}

final class _EqPresetChip extends StatelessWidget {
  const _EqPresetChip({
    required this.label,
    required this.selected,
    required this.accentColor,
    required this.onTap,
  });

  final String label;
  final bool selected;
  final Color accentColor;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    return InkWell(
      onTap: onTap,
      borderRadius: BorderRadius.circular(999),
      child: AnimatedContainer(
        duration: const Duration(milliseconds: 150),
        padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 6),
        decoration: BoxDecoration(
          color: selected
              ? accentColor.withValues(alpha: 0.16)
              : Colors.transparent,
          borderRadius: BorderRadius.circular(999),
          border: Border.all(
            color: selected
                ? accentColor.withValues(alpha: 0.50)
                : AppColors.border,
          ),
        ),
        child: Text(
          label,
          style: TextStyle(
            fontSize: 12.5,
            fontWeight: FontWeight.w600,
            color: selected ? AppColors.textPrimary : AppColors.textMuted,
          ),
        ),
      ),
    );
  }
}

/// Exact S-curve Bezier matching `docsui_reference.html` `drawCurve()`:
/// `C mx,y0 mx,y1 x1,y1`, dashed 0 dB centerline `#26262E`, 2px accent stroke + 28%->0% gradient fill.
final class _EqBezierCurvePainter extends CustomPainter {
  const _EqBezierCurvePainter({
    required this.gainsDb,
    required this.accentColor,
    required this.enabled,
  });

  final List<double> gainsDb;
  final Color accentColor;
  final bool enabled;

  @override
  void paint(Canvas canvas, Size size) {
    if (gainsDb.isEmpty) return;

    const padY = 12.0;
    final usableH = (size.height - padY * 2).clamp(1.0, size.height);
    final midY = size.height / 2.0;

    // Dashed 0 dB center reference line (#26262E)
    final dashPaint = Paint()
      ..color = AppColors.border
      ..strokeWidth = 1.0;
    var dx = 0.0;
    while (dx < size.width) {
      canvas.drawLine(
        Offset(dx, midY),
        Offset(math.min(dx + 4.0, size.width), midY),
        dashPaint,
      );
      dx += 8.0;
    }

    final count = gainsDb.length;
    final colW = size.width / count;
    final pts = <Offset>[];
    for (var i = 0; i < count; i++) {
      final v = gainsDb[i].clamp(kEqMinGainDb, kEqMaxGainDb);
      final x = colW * (i + 0.5);
      final y = midY - (v / 12.0) * (usableH / 2.0);
      pts.add(Offset(x, y));
    }

    final curvePath = Path()..moveTo(pts.first.dx, pts.first.dy);
    for (var i = 1; i < pts.length; i++) {
      final p0 = pts[i - 1];
      final p1 = pts[i];
      final mx = (p0.dx + p1.dx) / 2.0;
      curvePath.cubicTo(mx, p0.dy, mx, p1.dy, p1.dx, p1.dy);
    }

    final fillPath = Path.from(curvePath)
      ..lineTo(pts.last.dx, size.height)
      ..lineTo(pts.first.dx, size.height)
      ..close();

    final fillPaint = Paint()
      ..shader = LinearGradient(
        begin: Alignment.topCenter,
        end: Alignment.bottomCenter,
        colors: [
          accentColor.withValues(alpha: enabled ? 0.28 : 0.08),
          accentColor.withValues(alpha: 0.0),
        ],
      ).createShader(Rect.fromLTWH(0, 0, size.width, size.height));
    canvas.drawPath(fillPath, fillPaint);

    final strokePaint = Paint()
      ..color = accentColor.withValues(alpha: enabled ? 1.0 : 0.4)
      ..style = PaintingStyle.stroke
      ..strokeWidth = 2.0
      ..strokeCap = StrokeCap.round;
    canvas.drawPath(curvePath, strokePaint);
  }

  @override
  bool shouldRepaint(covariant _EqBezierCurvePainter oldDelegate) {
    if (oldDelegate.accentColor != accentColor ||
        oldDelegate.enabled != enabled ||
        oldDelegate.gainsDb.length != gainsDb.length) {
      return true;
    }
    for (var i = 0; i < gainsDb.length; i++) {
      if (oldDelegate.gainsDb[i] != gainsDb[i]) return true;
    }
    return false;
  }
}

final class _SurfacePillButton extends StatelessWidget {
  const _SurfacePillButton({
    super.key,
    required this.label,
    required this.onPressed,
    this.icon,
  });

  final String label;
  final VoidCallback? onPressed;
  final IconData? icon;

  @override
  Widget build(BuildContext context) {
    return InkWell(
      onTap: onPressed,
      borderRadius: BorderRadius.circular(999),
      child: Container(
        height: 34,
        padding: const EdgeInsets.symmetric(horizontal: 14),
        decoration: BoxDecoration(
          color: const Color(0xFF24242B),
          borderRadius: BorderRadius.circular(999),
          border: Border.all(color: AppColors.border),
        ),
        child: Row(
          mainAxisSize: MainAxisSize.min,
          children: [
            if (icon != null) ...[
              Icon(icon, size: 15, color: AppColors.textPrimary),
              const SizedBox(width: 7),
            ],
            Flexible(
              child: Text(
                label,
                maxLines: 1,
                overflow: TextOverflow.ellipsis,
                style: const TextStyle(
                  fontSize: 13,
                  fontWeight: FontWeight.w600,
                  color: AppColors.textPrimary,
                ),
              ),
            ),
          ],
        ),
      ),
    );
  }
}

final class _PrimaryWhitePillButton extends StatelessWidget {
  const _PrimaryWhitePillButton({
    required this.label,
    required this.onPressed,
    this.icon,
  });

  final String label;
  final VoidCallback? onPressed;
  final IconData? icon;

  @override
  Widget build(BuildContext context) {
    return Opacity(
      opacity: onPressed != null ? 1.0 : 0.45,
      child: InkWell(
        onTap: onPressed,
        borderRadius: BorderRadius.circular(999),
        child: Container(
          height: 34,
          padding: const EdgeInsets.symmetric(horizontal: 14),
          decoration: BoxDecoration(
            color: AppColors.textPrimary,
            borderRadius: BorderRadius.circular(999),
          ),
          child: Row(
            mainAxisSize: MainAxisSize.min,
            children: [
              if (icon != null) ...[
                Icon(icon, size: 15, color: AppColors.bg),
                const SizedBox(width: 7),
              ],
              Flexible(
                child: Text(
                  label,
                  maxLines: 1,
                  overflow: TextOverflow.ellipsis,
                  style: const TextStyle(
                    fontSize: 13,
                    fontWeight: FontWeight.w600,
                    color: AppColors.bg,
                  ),
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }
}
