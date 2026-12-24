/// Reactive state for customizable Win32 global hotkeys.
///
/// Ownership: `lib/state/`.
/// Allowed imports: `dart:*`, `package:flutter/foundation.dart`, `lib/core/**`, `lib/state/**`.
library;

import 'dart:async';

import 'package:flutter/foundation.dart';
import 'package:ytmusic_client/core/hotkeys/global_hotkey_models.dart';
import 'package:ytmusic_client/core/hotkeys/global_hotkeys_bridge.dart';
import 'package:ytmusic_client/state/commands.dart';

/// Coordinates persisted shortcut bindings, duplicate/OS conflict diagnostics,
/// recording-mode suspension, and action dispatch into Sona's playback/window layer.
final class HotkeysState extends ChangeNotifier {
  HotkeysState({
    GlobalHotkeysBridge? bridge,
    required this._persistConfig,
    required this._onPlayPause,
    required this._onNextTrack,
    required this._onPreviousTrack,
    required this._onVolumeUp,
    required this._onVolumeDown,
    required this._onMuteToggle,
    required this._onLikeToggle,
  }) : _bridge = bridge ?? const NoopGlobalHotkeysBridge() {
    _bridge.setActionHandler((action) {
      unawaited(handleAction(action));
    });
  }

  final GlobalHotkeysBridge _bridge;
  final Future<CommandResult> Function(HotkeyBindingsConfig config)
  _persistConfig;
  final Future<void> Function() _onPlayPause;
  final Future<void> Function() _onNextTrack;
  final Future<void> Function() _onPreviousTrack;
  final Future<void> Function() _onVolumeUp;
  final Future<void> Function() _onVolumeDown;
  final Future<void> Function() _onMuteToggle;
  final Future<void> Function() _onLikeToggle;

  HotkeyBindingsConfig _config = HotkeyBindingsConfig.defaults();
  Set<GlobalHotkeyAction> _osRejectedActions = const {};
  bool _recordingSuspended = false;
  int _syncGeneration = 0;
  bool _disposed = false;

  bool get isSupported => _bridge.isSupported;
  HotkeyBindingsConfig get config => _config;
  bool get enabled => _config.enabled;
  bool get isRecordingSuspended => _recordingSuspended;

  Map<GlobalHotkeyAction, List<GlobalHotkeyAction>> get duplicateConflicts =>
      _config.findDuplicateConflicts();

  Set<GlobalHotkeyAction> get osRejectedActions => _osRejectedActions;

  /// Applies a loaded or updated configuration to the native Win32 bridge.
  Future<void> applyConfig(HotkeyBindingsConfig next) async {
    if (_disposed) return;
    _config = next;
    await _syncWithBridge();
  }

  /// Temporarily unregisters OS hotkeys while the Settings shortcut recorder
  /// is capturing a keystroke so currently bound shortcuts can be re-recorded.
  Future<void> setRecordingSuspended(bool suspended) async {
    if (_disposed || _recordingSuspended == suspended) return;
    _recordingSuspended = suspended;
    await _syncWithBridge();
  }

  Future<void> _syncWithBridge() async {
    final gen = ++_syncGeneration;
    if (_recordingSuspended || !_config.enabled) {
      await _bridge.unregisterAll();
      if (_disposed || gen != _syncGeneration) return;
      _osRejectedActions = const {};
      notifyListeners();
      return;
    }

    final result = await _bridge.applyConfig(_config);
    if (_disposed || gen != _syncGeneration) return;
    _osRejectedActions = result.rejectedActions;
    notifyListeners();
  }

  Future<CommandResult> setEnabled(bool enabled) async {
    final next = _config.copyWith(enabled: enabled);
    final res = await _persistConfig(next);
    await applyConfig(next);
    return res;
  }

  Future<CommandResult> setBinding(
    GlobalHotkeyAction action,
    HotkeyBinding? binding,
  ) async {
    if (binding != null && !binding.isValidGlobalShortcut) {
      return const CommandFailure(
        InvalidState(
          'Global shortcuts must include a modifier key (Ctrl, Alt, Shift, Win) or use a Function/Media key.',
        ),
      );
    }
    final next = _config.withBinding(action, binding);
    final res = await _persistConfig(next);
    await applyConfig(next);
    return res;
  }

  Future<CommandResult> clearBinding(GlobalHotkeyAction action) =>
      setBinding(action, null);

  Future<CommandResult> resetToDefaults() async {
    final next = HotkeyBindingsConfig.defaults(enabled: _config.enabled);
    final res = await _persistConfig(next);
    await applyConfig(next);
    return res;
  }

  Future<void> handleAction(GlobalHotkeyAction action) async {
    if (_disposed || _recordingSuspended) return;
    switch (action) {
      case GlobalHotkeyAction.playPause:
        await _onPlayPause();
      case GlobalHotkeyAction.nextTrack:
        await _onNextTrack();
      case GlobalHotkeyAction.previousTrack:
        await _onPreviousTrack();
      case GlobalHotkeyAction.volumeUp:
        await _onVolumeUp();
      case GlobalHotkeyAction.volumeDown:
        await _onVolumeDown();
      case GlobalHotkeyAction.muteToggle:
        await _onMuteToggle();
      case GlobalHotkeyAction.likeToggle:
        await _onLikeToggle();
      case GlobalHotkeyAction.toggleWindow:
        await _bridge.toggleWindowVisibility();
    }
  }

  @override
  void dispose() {
    _disposed = true;
    _bridge.setActionHandler(null);
    unawaited(_bridge.unregisterAll());
    super.dispose();
  }
}
