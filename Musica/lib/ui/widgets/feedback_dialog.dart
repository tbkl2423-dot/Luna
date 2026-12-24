/// In-app feedback modal dialog matching Sona's obsidian desktop design language.
///
/// Ownership: `lib/ui/widgets/`. Uses `package:material_ui/material_ui.dart` and
/// `lib/state/` only; NEVER imports `lib/core/`.
library;

import 'dart:async';

import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';
import 'package:ytmusic_client/state/app_state.dart';
import 'package:ytmusic_client/state/commands.dart';
import 'package:ytmusic_client/state/models/models.dart';
import 'package:ytmusic_client/ui/i18n/app_strings.dart';
import 'package:ytmusic_client/ui/theme/app_theme.dart';
import 'package:ytmusic_client/ui/theme/sona_icons.dart';
import 'package:ytmusic_client/ui/widgets/motion/notice_stack.dart';

const MethodChannel _windowChannel = MethodChannel('ytmusic_client/window');

typedef ExternalUrlOpener = Future<bool> Function(String url);

Future<bool> _defaultOpenExternalUrl(String url) async {
  try {
    final opened = await _windowChannel.invokeMethod<bool>(
      'openExternalUrl',
      url,
    );
    return opened == true;
  } on MissingPluginException {
    return false;
  } on PlatformException {
    return false;
  }
}

/// Opens the Sona feedback modal and returns `true` when feedback was delivered.
Future<bool?> showFeedbackDialog(
  BuildContext context, {
  required AppState appState,
  required AppStrings strings,
  ExternalUrlOpener? openExternalUrl,
}) {
  final parentContext = context;
  final opener = openExternalUrl ?? _defaultOpenExternalUrl;
  return showDialog<bool>(
    context: context,
    barrierDismissible: true,
    builder: (dialogContext) => _FeedbackDialog(
      parentContext: parentContext,
      appState: appState,
      strings: strings,
      openExternalUrl: opener,
    ),
  );
}

final class _FeedbackDialog extends StatefulWidget {
  const _FeedbackDialog({
    required this.parentContext,
    required this.appState,
    required this.strings,
    required this.openExternalUrl,
  });

  final BuildContext parentContext;
  final AppState appState;
  final AppStrings strings;
  final ExternalUrlOpener openExternalUrl;

  @override
  State<_FeedbackDialog> createState() => _FeedbackDialogState();
}

final class _FeedbackDialogState extends State<_FeedbackDialog> {
  final TextEditingController _messageController = TextEditingController();
  final TextEditingController _contactController = TextEditingController();

  FeedbackType _selectedType = FeedbackType.bug;
  String? _errorMessage;
  bool _hasEditedMessage = false;
  Timer? _cooldownTimer;

  @override
  void initState() {
    super.initState();
    _messageController.addListener(_onFieldChanged);
    _contactController.addListener(_onFieldChanged);
    _cooldownTimer = Timer.periodic(const Duration(seconds: 15), (_) {
      if (mounted) setState(() {});
    });
  }

  void _onFieldChanged() {
    if (!mounted) return;
    if (!_hasEditedMessage && _messageController.text.isNotEmpty) {
      _hasEditedMessage = true;
    }
    if (_errorMessage != null) {
      _errorMessage = null;
    }
    setState(() {});
  }

  @override
  void dispose() {
    _cooldownTimer?.cancel();
    _messageController.removeListener(_onFieldChanged);
    _contactController.removeListener(_onFieldChanged);
    _messageController.dispose();
    _contactController.dispose();
    super.dispose();
  }

  void _showToast(String message, {IconData? icon, Color? stripeColor}) {
    final target = widget.parentContext.mounted
        ? widget.parentContext
        : context;
    if (!target.mounted) return;
    AppToastHost.show(
      target,
      message: message,
      icon: icon,
      stripeColor: stripeColor,
    );
  }

  Future<void> _openGitHubIssues() async {
    final opened = await widget.openExternalUrl(kFeedbackGitHubIssuesUrl);
    if (!mounted) return;
    if (!opened) {
      await Clipboard.setData(
        const ClipboardData(text: kFeedbackGitHubIssuesUrl),
      );
      if (!mounted) return;
      _showToast(
        widget.strings.feedbackGitHubLinkCopiedToast,
        icon: SonaIcons.link,
      );
    }
  }

  Future<void> _submit() async {
    final feedback = widget.appState.feedback;
    if (feedback.isSubmitting) return;

    setState(() {
      _hasEditedMessage = true;
      _errorMessage = null;
    });

    final result = await feedback.submit(
      type: _selectedType,
      message: _messageController.text,
      contact: _contactController.text,
    );
    if (!mounted) return;

    if (result.ok) {
      Navigator.of(context).pop(true);
      _showToast(
        widget.strings.feedbackSentToast,
        icon: SonaIcons.checkCircle,
        stripeColor: AppColors.statusGreen,
      );
      return;
    }

    if (result case CommandFailure(:final failure)) {
      setState(() => _errorMessage = failure.userMessage);
      _showToast(
        failure.userMessage,
        icon: SonaIcons.warning,
        stripeColor: AppColors.danger,
      );
    }
  }

  @override
  Widget build(BuildContext context) {
    final feedback = widget.appState.feedback;
    final strings = widget.strings;
    final palette = AppPaletteColors.of(
      context,
      widget.appState.palette.palette,
    );

    return AnimatedBuilder(
      animation: feedback,
      builder: (context, _) {
        final isSubmitting = feedback.isSubmitting;
        final cooldownMinutes = feedback.remainingCooldownMinutes();
        final isOnCooldown = cooldownMinutes > 0;
        final trimmedLen = _messageController.text.trim().length;
        final contactLen = _contactController.text.trim().length;
        final isMessageTooShort = trimmedLen < kFeedbackMinMessageLength;
        final isMessageTooLong = trimmedLen > kFeedbackMaxMessageLength;
        final isContactTooLong = contactLen > kFeedbackMaxContactLength;
        final canSubmit =
            !isSubmitting &&
            !isOnCooldown &&
            !isMessageTooShort &&
            !isMessageTooLong &&
            !isContactTooLong;

        final counterColor = isMessageTooLong
            ? AppColors.danger
            : (_hasEditedMessage && isMessageTooShort)
            ? AppColors.danger
            : AppColors.textDim;

        final isCompact = MediaQuery.sizeOf(context).width < 460;
        return Dialog(
          key: const Key('feedback_dialog'),
          backgroundColor: AppColors.card,
          surfaceTintColor: Colors.transparent,
          shape: RoundedRectangleBorder(
            borderRadius: BorderRadius.circular(16),
            side: const BorderSide(color: AppColors.border),
          ),
          insetPadding: EdgeInsets.symmetric(
            horizontal: isCompact ? 14 : 20,
            vertical: 20,
          ),
          child: ConstrainedBox(
            constraints: const BoxConstraints(maxWidth: 480),
            child: SingleChildScrollView(
              padding: EdgeInsets.all(isCompact ? 18 : 24),
              child: Column(
                mainAxisSize: MainAxisSize.min,
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  Row(
                    children: [
                      Icon(SonaIcons.feedback, size: 20, color: palette.accent),
                      const SizedBox(width: 10),
                      Expanded(
                        child: Text(
                          strings.feedbackDialogTitle,
                          style: const TextStyle(
                            fontSize: 18,
                            fontWeight: FontWeight.w700,
                            letterSpacing: -0.3,
                            color: AppColors.textPrimary,
                          ),
                        ),
                      ),
                      IconButton(
                        key: const Key('feedback_close_button'),
                        tooltip: strings.close,
                        onPressed: isSubmitting
                            ? null
                            : () => Navigator.of(context).pop(false),
                        icon: const Icon(
                          SonaIcons.close,
                          size: 18,
                          color: AppColors.textMuted,
                        ),
                        visualDensity: VisualDensity.compact,
                      ),
                    ],
                  ),
                  const SizedBox(height: 16),

                  if (isOnCooldown) ...[
                    Container(
                      key: const Key('feedback_cooldown_banner'),
                      padding: const EdgeInsets.symmetric(
                        horizontal: 12,
                        vertical: 10,
                      ),
                      decoration: BoxDecoration(
                        color: AppColors.panel,
                        borderRadius: BorderRadius.circular(10),
                        border: Border.all(
                          color: palette.accent.withValues(alpha: 0.45),
                        ),
                      ),
                      child: Row(
                        children: [
                          Icon(
                            SonaIcons.clock,
                            size: 16,
                            color: palette.accent,
                          ),
                          const SizedBox(width: 8),
                          Expanded(
                            child: Text(
                              strings.feedbackCooldownRemaining(
                                cooldownMinutes,
                              ),
                              style: const TextStyle(
                                fontSize: 12.5,
                                color: AppColors.textPrimary,
                                fontWeight: FontWeight.w500,
                              ),
                            ),
                          ),
                        ],
                      ),
                    ),
                    const SizedBox(height: 16),
                  ],

                  Text(
                    strings.feedbackCategoryLabel,
                    style: const TextStyle(
                      fontSize: 12.5,
                      fontWeight: FontWeight.w600,
                      color: AppColors.textMuted,
                    ),
                  ),
                  const SizedBox(height: 8),
                  Wrap(
                    spacing: 8,
                    runSpacing: 8,
                    children: [
                      _CategoryChip(
                        key: const ValueKey('feedback-category-bug'),
                        label: strings.feedbackTypeBug,
                        selected: _selectedType == FeedbackType.bug,
                        accent: palette.accent,
                        enabled: !isSubmitting,
                        onTap: () =>
                            setState(() => _selectedType = FeedbackType.bug),
                      ),
                      _CategoryChip(
                        key: const ValueKey('feedback-category-feature'),
                        label: strings.feedbackTypeFeature,
                        selected: _selectedType == FeedbackType.feature,
                        accent: palette.accent,
                        enabled: !isSubmitting,
                        onTap: () => setState(
                          () => _selectedType = FeedbackType.feature,
                        ),
                      ),
                      _CategoryChip(
                        key: const ValueKey('feedback-category-suggestion'),
                        label: strings.feedbackTypeSuggestion,
                        selected: _selectedType == FeedbackType.suggestion,
                        accent: palette.accent,
                        enabled: !isSubmitting,
                        onTap: () => setState(
                          () => _selectedType = FeedbackType.suggestion,
                        ),
                      ),
                      _CategoryChip(
                        key: const ValueKey('feedback-category-other'),
                        label: strings.feedbackTypeOther,
                        selected: _selectedType == FeedbackType.other,
                        accent: palette.accent,
                        enabled: !isSubmitting,
                        onTap: () =>
                            setState(() => _selectedType = FeedbackType.other),
                      ),
                    ],
                  ),
                  const SizedBox(height: 16),

                  Row(
                    children: [
                      Expanded(
                        child: Text(
                          strings.feedbackMessageLabel,
                          style: const TextStyle(
                            fontSize: 12.5,
                            fontWeight: FontWeight.w600,
                            color: AppColors.textMuted,
                          ),
                        ),
                      ),
                      Text(
                        '$trimmedLen / $kFeedbackMaxMessageLength',
                        key: const Key('feedback_message_counter'),
                        style: TextStyle(
                          fontSize: 12,
                          fontWeight: FontWeight.w500,
                          color: counterColor,
                        ),
                      ),
                    ],
                  ),
                  const SizedBox(height: 8),
                  TextField(
                    key: const Key('feedback_message_field'),
                    controller: _messageController,
                    enabled: !isSubmitting,
                    minLines: 4,
                    maxLines: 6,
                    maxLength: kFeedbackMaxMessageLength,
                    maxLengthEnforcement: MaxLengthEnforcement.enforced,
                    style: const TextStyle(
                      fontSize: 13.5,
                      color: AppColors.textPrimary,
                      height: 1.4,
                    ),
                    decoration: InputDecoration(
                      hintText: strings.feedbackMessageHint,
                      counterText: '',
                      filled: true,
                      fillColor: AppColors.bg,
                      contentPadding: const EdgeInsets.all(12),
                      border: OutlineInputBorder(
                        borderRadius: BorderRadius.circular(10),
                        borderSide: const BorderSide(color: AppColors.border),
                      ),
                      enabledBorder: OutlineInputBorder(
                        borderRadius: BorderRadius.circular(10),
                        borderSide: const BorderSide(color: AppColors.border),
                      ),
                      focusedBorder: OutlineInputBorder(
                        borderRadius: BorderRadius.circular(10),
                        borderSide: BorderSide(color: palette.accent),
                      ),
                    ),
                  ),
                  if (_hasEditedMessage && isMessageTooShort) ...[
                    const SizedBox(height: 6),
                    Text(
                      strings.feedbackMessageMinHint(kFeedbackMinMessageLength),
                      key: const Key('feedback_min_length_hint'),
                      style: const TextStyle(
                        fontSize: 12,
                        color: AppColors.danger,
                      ),
                    ),
                  ],
                  const SizedBox(height: 14),

                  Text(
                    strings.feedbackContactLabel,
                    style: const TextStyle(
                      fontSize: 12.5,
                      fontWeight: FontWeight.w600,
                      color: AppColors.textMuted,
                    ),
                  ),
                  const SizedBox(height: 8),
                  TextField(
                    key: const Key('feedback_contact_field'),
                    controller: _contactController,
                    enabled: !isSubmitting,
                    maxLines: 1,
                    maxLength: kFeedbackMaxContactLength,
                    maxLengthEnforcement: MaxLengthEnforcement.enforced,
                    style: const TextStyle(
                      fontSize: 13.5,
                      color: AppColors.textPrimary,
                    ),
                    decoration: InputDecoration(
                      hintText: strings.feedbackContactHint,
                      counterText: '',
                      filled: true,
                      fillColor: AppColors.bg,
                      contentPadding: const EdgeInsets.symmetric(
                        horizontal: 12,
                        vertical: 11,
                      ),
                      border: OutlineInputBorder(
                        borderRadius: BorderRadius.circular(10),
                        borderSide: const BorderSide(color: AppColors.border),
                      ),
                      enabledBorder: OutlineInputBorder(
                        borderRadius: BorderRadius.circular(10),
                        borderSide: const BorderSide(color: AppColors.border),
                      ),
                      focusedBorder: OutlineInputBorder(
                        borderRadius: BorderRadius.circular(10),
                        borderSide: BorderSide(color: palette.accent),
                      ),
                    ),
                  ),

                  if (_errorMessage != null) ...[
                    const SizedBox(height: 14),
                    Container(
                      key: const Key('feedback_error_banner'),
                      padding: const EdgeInsets.symmetric(
                        horizontal: 12,
                        vertical: 10,
                      ),
                      decoration: BoxDecoration(
                        color: AppColors.danger.withValues(alpha: 0.12),
                        borderRadius: BorderRadius.circular(10),
                        border: Border.all(
                          color: AppColors.danger.withValues(alpha: 0.45),
                        ),
                      ),
                      child: Row(
                        children: [
                          const Icon(
                            SonaIcons.warning,
                            size: 16,
                            color: AppColors.danger,
                          ),
                          const SizedBox(width: 8),
                          Expanded(
                            child: Text(
                              _errorMessage!,
                              style: const TextStyle(
                                fontSize: 12.5,
                                color: AppColors.danger,
                              ),
                            ),
                          ),
                        ],
                      ),
                    ),
                  ],

                  const SizedBox(height: 16),
                  Text(
                    strings.feedbackPrivacyNotice,
                    key: const Key('feedback_privacy_notice'),
                    style: const TextStyle(
                      fontSize: 11.5,
                      color: AppColors.textDim,
                      height: 1.4,
                    ),
                  ),
                  const SizedBox(height: 12),

                  Wrap(
                    alignment: WrapAlignment.end,
                    crossAxisAlignment: WrapCrossAlignment.center,
                    spacing: 10,
                    runSpacing: 8,
                    children: [
                      TextButton(
                        onPressed: isSubmitting
                            ? null
                            : () => Navigator.of(context).pop(false),
                        child: Text(strings.cancel),
                      ),
                      FilledButton(
                        key: const Key('feedback_submit_button'),
                        onPressed: canSubmit ? _submit : null,
                        child: isSubmitting
                            ? Row(
                                mainAxisSize: MainAxisSize.min,
                                children: [
                                  const SizedBox(
                                    width: 14,
                                    height: 14,
                                    child: CircularProgressIndicator(
                                      strokeWidth: 2,
                                    ),
                                  ),
                                  const SizedBox(width: 8),
                                  Text(strings.feedbackSending),
                                ],
                              )
                            : Text(strings.feedbackSubmit),
                      ),
                    ],
                  ),

                  const SizedBox(height: 14),
                  const Divider(height: 1, color: AppColors.border),
                  const SizedBox(height: 10),
                  Center(
                    child: TextButton.icon(
                      key: const Key('feedback_github_issues_link'),
                      onPressed: isSubmitting ? null : _openGitHubIssues,
                      style: TextButton.styleFrom(
                        foregroundColor: AppColors.textMuted,
                        visualDensity: VisualDensity.compact,
                      ),
                      icon: const Icon(SonaIcons.externalLink, size: 14),
                      label: Text(
                        strings.feedbackPreferGitHub,
                        style: const TextStyle(fontSize: 12.5),
                      ),
                    ),
                  ),
                ],
              ),
            ),
          ),
        );
      },
    );
  }
}

final class _CategoryChip extends StatelessWidget {
  const _CategoryChip({
    super.key,
    required this.label,
    required this.selected,
    required this.accent,
    required this.enabled,
    required this.onTap,
  });

  final String label;
  final bool selected;
  final Color accent;
  final bool enabled;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    return Material(
      color: Colors.transparent,
      borderRadius: BorderRadius.circular(999),
      child: InkWell(
        onTap: enabled ? onTap : null,
        borderRadius: BorderRadius.circular(999),
        child: AnimatedContainer(
          duration: const Duration(milliseconds: 160),
          curve: Curves.easeOutCubic,
          padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 8),
          decoration: BoxDecoration(
            color: selected ? accent.withValues(alpha: 0.16) : AppColors.panel,
            borderRadius: BorderRadius.circular(999),
            border: Border.all(color: selected ? accent : AppColors.border),
          ),
          child: Text(
            label,
            style: TextStyle(
              fontSize: 12.5,
              fontWeight: selected ? FontWeight.w600 : FontWeight.w500,
              color: selected ? AppColors.textPrimary : AppColors.textMuted,
            ),
          ),
        ),
      ),
    );
  }
}
