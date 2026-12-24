/// Customizable Win32 global hotkeys settings card and interactive shortcut recorder.
///
/// Ownership: `lib/ui/widgets/`. Imports `material_ui`, `lib/state/**`, and `lib/ui/**` only.
library;

import 'dart:async';

import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';
import 'package:ytmusic_client/state/hotkeys_state.dart';
import 'package:ytmusic_client/state/models/models.dart';
import 'package:ytmusic_client/ui/i18n/app_strings.dart';
import 'package:ytmusic_client/ui/escritorio.dart';
import 'package:ytmusic_client/ui/theme/app_theme.dart';
import 'package:ytmusic_client/ui/theme/sona_icons.dart';
import 'package:ytmusic_client/ui/widgets/app_controls.dart';

/// Maps a Flutter [LogicalKeyboardKey] to a `(win32VkCode, displayLabel)` pair,
/// returning `null` for pure modifier keys or unsupported keys.
(int vkCode, String label)? mapLogicalKeyToWin32Vk(LogicalKeyboardKey key) {
  if (_modifierKeys.contains(key)) return null;

  // Letters A..Z (VK 0x41..0x5A)
  final keyId = key.keyId;
  if (keyId >= LogicalKeyboardKey.keyA.keyId &&
      keyId <= LogicalKeyboardKey.keyZ.keyId) {
    final offset = keyId - LogicalKeyboardKey.keyA.keyId;
    final letter = String.fromCharCode(0x41 + offset);
    return (0x41 + offset, letter);
  }

  // Digits 0..9 (VK 0x30..0x39)
  if (keyId >= LogicalKeyboardKey.digit0.keyId &&
      keyId <= LogicalKeyboardKey.digit9.keyId) {
    final offset = keyId - LogicalKeyboardKey.digit0.keyId;
    return (0x30 + offset, '$offset');
  }

  // Numpad 0..9 (VK 0x60..0x69)
  if (keyId >= LogicalKeyboardKey.numpad0.keyId &&
      keyId <= LogicalKeyboardKey.numpad9.keyId) {
    final offset = keyId - LogicalKeyboardKey.numpad0.keyId;
    return (0x60 + offset, 'Num $offset');
  }

  // Function keys F1..F24 (VK 0x70..0x87)
  if (keyId >= LogicalKeyboardKey.f1.keyId &&
      keyId <= LogicalKeyboardKey.f24.keyId) {
    final offset = keyId - LogicalKeyboardKey.f1.keyId;
    return (0x70 + offset, 'F${offset + 1}');
  }

  return _specialKeyMap[key];
}

final Set<LogicalKeyboardKey> _modifierKeys = {
  LogicalKeyboardKey.control,
  LogicalKeyboardKey.controlLeft,
  LogicalKeyboardKey.controlRight,
  LogicalKeyboardKey.alt,
  LogicalKeyboardKey.altLeft,
  LogicalKeyboardKey.altRight,
  LogicalKeyboardKey.shift,
  LogicalKeyboardKey.shiftLeft,
  LogicalKeyboardKey.shiftRight,
  LogicalKeyboardKey.meta,
  LogicalKeyboardKey.metaLeft,
  LogicalKeyboardKey.metaRight,
  LogicalKeyboardKey.capsLock,
  LogicalKeyboardKey.numLock,
};

final Map<LogicalKeyboardKey, (int, String)> _specialKeyMap = {
  LogicalKeyboardKey.space: (0x20, 'Space'),
  LogicalKeyboardKey.enter: (0x0D, 'Enter'),
  LogicalKeyboardKey.numpadEnter: (0x0D, 'Enter'),
  LogicalKeyboardKey.tab: (0x09, 'Tab'),
  LogicalKeyboardKey.backspace: (0x08, 'Backspace'),
  LogicalKeyboardKey.arrowLeft: (0x25, 'Left'),
  LogicalKeyboardKey.arrowUp: (0x26, 'Up'),
  LogicalKeyboardKey.arrowRight: (0x27, 'Right'),
  LogicalKeyboardKey.arrowDown: (0x28, 'Down'),
  LogicalKeyboardKey.pageUp: (0x21, 'PageUp'),
  LogicalKeyboardKey.pageDown: (0x22, 'PageDown'),
  LogicalKeyboardKey.end: (0x23, 'End'),
  LogicalKeyboardKey.home: (0x24, 'Home'),
  LogicalKeyboardKey.insert: (0x2D, 'Insert'),
  LogicalKeyboardKey.delete: (0x2E, 'Delete'),
  LogicalKeyboardKey.pause: (0x13, 'Pause'),
  LogicalKeyboardKey.printScreen: (0x2C, 'PrintScreen'),
  LogicalKeyboardKey.scrollLock: (0x91, 'ScrollLock'),
  LogicalKeyboardKey.mediaPlayPause: (0xB3, 'Media Play/Pause'),
  LogicalKeyboardKey.mediaStop: (0xB2, 'Media Stop'),
  LogicalKeyboardKey.mediaTrackNext: (0xB0, 'Media Next'),
  LogicalKeyboardKey.mediaTrackPrevious: (0xB1, 'Media Prev'),
  LogicalKeyboardKey.audioVolumeMute: (0xAD, 'Volume Mute'),
  LogicalKeyboardKey.audioVolumeDown: (0xAE, 'Volume Down'),
  LogicalKeyboardKey.audioVolumeUp: (0xAF, 'Volume Up'),
  LogicalKeyboardKey.numpadMultiply: (0x6A, 'Num *'),
  LogicalKeyboardKey.numpadAdd: (0x6B, 'Num +'),
  LogicalKeyboardKey.numpadSubtract: (0x6D, 'Num -'),
  LogicalKeyboardKey.numpadDecimal: (0x6E, 'Num .'),
  LogicalKeyboardKey.numpadDivide: (0x6F, 'Num /'),
  LogicalKeyboardKey.minus: (0xBD, '-'),
  LogicalKeyboardKey.equal: (0xBB, '='),
  LogicalKeyboardKey.bracketLeft: (0xDB, '['),
  LogicalKeyboardKey.bracketRight: (0xDD, ']'),
  LogicalKeyboardKey.backslash: (0xDC, '\\'),
  LogicalKeyboardKey.semicolon: (0xBA, ';'),
  LogicalKeyboardKey.quoteSingle: (0xDE, "'"),
  LogicalKeyboardKey.comma: (0xBC, ','),
  LogicalKeyboardKey.period: (0xBE, '.'),
  LogicalKeyboardKey.slash: (0xBF, '/'),
  LogicalKeyboardKey.backquote: (0xC0, '`'),
};

final class GlobalHotkeysCard extends StatefulWidget {
  const GlobalHotkeysCard({
    super.key,
    required this.hotkeys,
    required this.strings,
    required this.accentColor,
    required this.onStatus,
  });

  final HotkeysState hotkeys;
  final AppStrings strings;
  final Color accentColor;
  final void Function(String message, {bool isError}) onStatus;

  @override
  State<GlobalHotkeysCard> createState() => _GlobalHotkeysCardState();
}

final class _GlobalHotkeysCardState extends State<GlobalHotkeysCard> {
  final FocusNode _recorderFocusNode = FocusNode(
    debugLabel: 'GlobalHotkeyRecorder',
  );
  GlobalHotkeyAction? _recordingAction;

  @override
  void initState() {
    super.initState();
    _recorderFocusNode.addListener(_onRecorderFocusChanged);
  }

  @override
  void dispose() {
    _recorderFocusNode.removeListener(_onRecorderFocusChanged);
    _recorderFocusNode.dispose();
    if (_recordingAction != null) {
      unawaited(widget.hotkeys.setRecordingSuspended(false));
    }
    super.dispose();
  }

  void _onRecorderFocusChanged() {
    if (!_recorderFocusNode.hasFocus && _recordingAction != null) {
      _stopRecording();
    }
  }

  void _startRecording(GlobalHotkeyAction action) {
    setState(() => _recordingAction = action);
    unawaited(widget.hotkeys.setRecordingSuspended(true));
    _recorderFocusNode.requestFocus();
  }

  void _stopRecording() {
    if (_recordingAction == null) return;
    setState(() => _recordingAction = null);
    unawaited(widget.hotkeys.setRecordingSuspended(false));
  }

  KeyEventResult _handleRecorderKeyEvent(FocusNode node, KeyEvent event) {
    final action = _recordingAction;
    if (action == null) return KeyEventResult.ignored;
    if (event is! KeyDownEvent) return KeyEventResult.handled;

    final key = event.logicalKey;
    if (key == LogicalKeyboardKey.escape) {
      _stopRecording();
      return KeyEventResult.handled;
    }
    if (_modifierKeys.contains(key)) {
      return KeyEventResult.handled;
    }

    final mapped = mapLogicalKeyToWin32Vk(key);
    if (mapped == null) {
      widget.onStatus(
        widget.strings.globalHotkeysUnsupportedKey,
        isError: true,
      );
      return KeyEventResult.handled;
    }

    var modifiers = 0;
    final hw = HardwareKeyboard.instance;
    if (hw.isControlPressed) modifiers |= kHotkeyModControl;
    if (hw.isAltPressed) modifiers |= kHotkeyModAlt;
    if (hw.isShiftPressed) modifiers |= kHotkeyModShift;
    if (hw.isMetaPressed) modifiers |= kHotkeyModWin;

    final binding = HotkeyBinding(
      modifiers: modifiers,
      vkCode: mapped.$1,
      keyLabel: mapped.$2,
    );
    if (!binding.isValidGlobalShortcut) {
      widget.onStatus(widget.strings.globalHotkeysNeedsModifier, isError: true);
      return KeyEventResult.handled;
    }

    _stopRecording();
    unawaited(widget.hotkeys.setBinding(action, binding));
    return KeyEventResult.handled;
  }

  @override
  Widget build(BuildContext context) {
    final strings = widget.strings;
    final hotkeys = widget.hotkeys;
    final config = hotkeys.config;
    final duplicates = hotkeys.duplicateConflicts;
    final osRejected = hotkeys.osRejectedActions;

    return Focus(
      focusNode: _recorderFocusNode,
      onKeyEvent: _handleRecorderKeyEvent,
      child: Container(
        key: const Key('settings_global_hotkeys_card'),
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
                ConstrainedBox(
                  constraints: const BoxConstraints(maxWidth: 460),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(
                        strings.globalHotkeysTitle,
                        style: const TextStyle(
                          fontSize: 15,
                          fontWeight: FontWeight.w700,
                          color: AppColors.textPrimary,
                        ),
                      ),
                      const SizedBox(height: 3),
                      Text(
                        strings.globalHotkeysSubtitle,
                        style: const TextStyle(
                          fontSize: 13,
                          color: AppColors.textMuted,
                        ),
                      ),
                    ],
                  ),
                ),
                OutlinedButton(
                  key: const Key('settings_global_hotkeys_reset'),
                  onPressed: () async {
                    _stopRecording();
                    await hotkeys.resetToDefaults();
                    if (mounted) {
                      widget.onStatus(strings.globalHotkeysResetToast);
                    }
                  },
                  child: Text(strings.globalHotkeysReset),
                ),
              ],
            ),
            const SizedBox(height: 12),
            Container(
              padding: const EdgeInsets.symmetric(vertical: 12),
              decoration: const BoxDecoration(
                border: Border(top: BorderSide(color: AppColors.border)),
              ),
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
                        strings.globalHotkeysEnableTitle,
                        style: const TextStyle(
                          fontSize: 14,
                          fontWeight: FontWeight.w600,
                          color: AppColors.textPrimary,
                        ),
                      ),
                      const SizedBox(height: 3),
                      Text(
                        strings.globalHotkeysEnableSubtitle,
                        style: const TextStyle(
                          fontSize: 12.5,
                          color: AppColors.textMuted,
                        ),
                      ),
                    ],
                  ),
                  AppToggle(
                    key: const Key('settings_global_hotkeys_toggle'),
                    value: config.enabled,
                    accentColor: widget.accentColor,
                    semanticLabel: strings.globalHotkeysEnableTitle,
                    onChanged: (v) {
                      _stopRecording();
                      unawaited(hotkeys.setEnabled(v));
                    },
                  ),
                ],
              ),
            ),
            for (final action in GlobalHotkeyAction.values.where(
              // En el escritorio no hay una ventana que esconder.
              (a) => !Escritorio.activo || a != GlobalHotkeyAction.toggleWindow,
            )) ...[
              _buildActionRow(
                action: action,
                binding: config.bindingFor(action),
                isRecording: _recordingAction == action,
                duplicateWith: duplicates[action],
                osConflict: osRejected.contains(action),
                enabled: config.enabled,
                strings: strings,
              ),
            ],
          ],
        ),
      ),
    );
  }

  Widget _buildActionRow({
    required GlobalHotkeyAction action,
    required HotkeyBinding? binding,
    required bool isRecording,
    required List<GlobalHotkeyAction>? duplicateWith,
    required bool osConflict,
    required bool enabled,
    required AppStrings strings,
  }) {
    final hasDuplicate = duplicateWith != null && duplicateWith.isNotEmpty;
    final hasWarning = hasDuplicate || osConflict;
    final label = strings.globalHotkeysActionLabel(action.storageKey);
    final displayText = isRecording
        ? strings.globalHotkeysPressPrompt
        : (binding?.toDisplayString() ?? strings.globalHotkeysNotSet);

    return Container(
      padding: const EdgeInsets.symmetric(vertical: 10),
      decoration: const BoxDecoration(
        border: Border(top: BorderSide(color: AppColors.border)),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Wrap(
            spacing: 10,
            runSpacing: 8,
            alignment: WrapAlignment.spaceBetween,
            crossAxisAlignment: WrapCrossAlignment.center,
            children: [
              Text(
                label,
                style: TextStyle(
                  fontSize: 13.5,
                  fontWeight: FontWeight.w500,
                  color: enabled ? AppColors.textPrimary : AppColors.textMuted,
                ),
              ),
              Row(
                mainAxisSize: MainAxisSize.min,
                children: [
                  Flexible(
                    child: InkWell(
                      key: Key('hotkey_recorder_${action.storageKey}'),
                      onTap: () {
                        if (isRecording) {
                          _stopRecording();
                        } else {
                          _startRecording(action);
                        }
                      },
                      borderRadius: BorderRadius.circular(8),
                      child: Container(
                        constraints: const BoxConstraints(minWidth: 120),
                        padding: const EdgeInsets.symmetric(
                          horizontal: 12,
                          vertical: 7,
                        ),
                        decoration: BoxDecoration(
                          color: isRecording
                              ? widget.accentColor.withValues(alpha: 0.16)
                              : const Color(0xFF141418),
                          borderRadius: BorderRadius.circular(8),
                          border: Border.all(
                            color: isRecording
                                ? widget.accentColor
                                : hasWarning
                                ? AppColors.danger
                                : AppColors.border,
                          ),
                        ),
                        child: Text(
                          displayText,
                          maxLines: 1,
                          overflow: TextOverflow.ellipsis,
                          textAlign: TextAlign.center,
                          style: TextStyle(
                            fontSize: 12.5,
                            fontWeight: FontWeight.w600,
                            color: isRecording
                                ? widget.accentColor
                                : (binding != null
                                      ? AppColors.textPrimary
                                      : AppColors.textDim),
                          ),
                        ),
                      ),
                    ),
                  ),
                  if (binding != null) ...[
                    const SizedBox(width: 6),
                    Tooltip(
                      message: strings.globalHotkeysClearTooltip,
                      child: InkWell(
                        key: Key('hotkey_clear_${action.storageKey}'),
                        onTap: () {
                          if (isRecording) _stopRecording();
                          unawaited(widget.hotkeys.clearBinding(action));
                        },
                        borderRadius: BorderRadius.circular(6),
                        child: const Padding(
                          padding: EdgeInsets.all(6),
                          child: Icon(
                            SonaIcons.close,
                            size: 14,
                            color: AppColors.textDim,
                          ),
                        ),
                      ),
                    ),
                  ],
                ],
              ),
            ],
          ),
          if (hasDuplicate)
            Padding(
              key: Key('hotkey_duplicate_warning_${action.storageKey}'),
              padding: const EdgeInsets.only(top: 6),
              child: Text(
                strings.globalHotkeysDuplicateConflict(
                  duplicateWith
                      .map(
                        (a) => strings.globalHotkeysActionLabel(a.storageKey),
                      )
                      .join(', '),
                ),
                style: const TextStyle(fontSize: 12, color: Colors.amber),
              ),
            ),
          if (osConflict)
            Padding(
              key: Key('hotkey_os_conflict_${action.storageKey}'),
              padding: const EdgeInsets.only(top: 4),
              child: Text(
                strings.globalHotkeysOsConflict,
                style: const TextStyle(fontSize: 12, color: AppColors.danger),
              ),
            ),
        ],
      ),
    );
  }
}
