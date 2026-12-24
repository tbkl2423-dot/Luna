/// Windows MethodChannel implementation of [GlobalHotkeysBridge] backed by
/// native Win32 `RegisterHotKey` / `UnregisterHotKey` and `WM_HOTKEY`.
///
/// Ownership: `lib/platform/`.
library;

import 'package:flutter/services.dart';
import 'package:ytmusic_client/core/hotkeys/global_hotkey_models.dart';
import 'package:ytmusic_client/core/hotkeys/global_hotkeys_bridge.dart';

final class WindowsGlobalHotkeysBridge implements GlobalHotkeysBridge {
  WindowsGlobalHotkeysBridge({MethodChannel? channel})
    : _channel = channel ?? const MethodChannel('sona/global_hotkeys') {
    _channel.setMethodCallHandler(_handleNativeCall);
  }

  final MethodChannel _channel;
  void Function(GlobalHotkeyAction action)? _handler;

  @override
  bool get isSupported => true;

  @override
  void setActionHandler(void Function(GlobalHotkeyAction action)? handler) {
    _handler = handler;
  }

  Future<dynamic> _handleNativeCall(MethodCall call) async {
    if (call.method == 'onHotkeyPressed' && call.arguments is String) {
      final action = GlobalHotkeyAction.fromStorageKey(
        call.arguments as String,
      );
      if (action != null) {
        _handler?.call(action);
      }
    }
    return null;
  }

  @override
  Future<GlobalHotkeysSyncResult> applyConfig(
    HotkeyBindingsConfig config,
  ) async {
    try {
      final duplicateKeys = config.findDuplicateConflicts().keys.toSet();
      final payload = <Map<String, dynamic>>[];
      if (config.enabled) {
        for (final action in GlobalHotkeyAction.values) {
          if (duplicateKeys.contains(action)) continue;
          final binding = config.bindingFor(action);
          if (binding == null || !binding.isValidGlobalShortcut) continue;
          payload.add({
            'id': action.win32Id,
            'action': action.storageKey,
            'modifiers': binding.modifiers,
            'vk': binding.vkCode,
          });
        }
      }
      final raw = await _channel.invokeMapMethod<String, dynamic>(
        'setBindings',
        {'enabled': config.enabled, 'bindings': payload},
      );
      final rejected = <GlobalHotkeyAction>{};
      final failedList = raw?['failedActions'];
      if (failedList is List) {
        for (final entry in failedList) {
          if (entry is String) {
            final parsed = GlobalHotkeyAction.fromStorageKey(entry);
            if (parsed != null) rejected.add(parsed);
          }
        }
      }
      return GlobalHotkeysSyncResult(
        rejectedActions: Set<GlobalHotkeyAction>.unmodifiable(rejected),
      );
    } on MissingPluginException {
      return const GlobalHotkeysSyncResult();
    } on PlatformException {
      return const GlobalHotkeysSyncResult();
    }
  }

  @override
  Future<void> unregisterAll() async {
    try {
      await _channel.invokeMethod<void>('unregisterAll');
    } on MissingPluginException {
      // Ignored in tests or non-Windows shells.
    } on PlatformException {
      // Best-effort cleanup.
    }
  }

  @override
  Future<void> toggleWindowVisibility() async {
    try {
      await _channel.invokeMethod<bool>('toggleWindowVisibility');
    } on MissingPluginException {
      // Ignored in tests or non-Windows shells.
    } on PlatformException {
      // Best-effort window toggle.
    }
  }
}
