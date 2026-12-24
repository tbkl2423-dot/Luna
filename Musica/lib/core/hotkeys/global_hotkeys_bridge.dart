/// Platform bridge abstraction for OS-level global hotkeys (`RegisterHotKey`).
///
/// Ownership: `lib/core/hotkeys/`.
/// Allowed imports: `dart:*`, `lib/core/hotkeys/`.
library;

import 'package:ytmusic_client/core/hotkeys/global_hotkey_models.dart';

/// Result reported by the native OS registration pass.
final class GlobalHotkeysSyncResult {
  const GlobalHotkeysSyncResult({this.rejectedActions = const {}});

  /// Actions rejected by Windows `RegisterHotKey` (e.g. claimed by another app).
  final Set<GlobalHotkeyAction> rejectedActions;
}

/// Abstract OS bridge for registering/receiving global hotkeys and toggling
/// window visibility.
abstract interface class GlobalHotkeysBridge {
  bool get isSupported;

  void setActionHandler(void Function(GlobalHotkeyAction action)? handler);

  Future<GlobalHotkeysSyncResult> applyConfig(HotkeyBindingsConfig config);

  Future<void> unregisterAll();

  Future<void> toggleWindowVisibility();
}

/// Safe no-op implementation for tests and non-Windows platforms.
final class NoopGlobalHotkeysBridge implements GlobalHotkeysBridge {
  const NoopGlobalHotkeysBridge();

  @override
  bool get isSupported => false;

  @override
  void setActionHandler(void Function(GlobalHotkeyAction action)? handler) {}

  @override
  Future<GlobalHotkeysSyncResult> applyConfig(
    HotkeyBindingsConfig config,
  ) async => const GlobalHotkeysSyncResult();

  @override
  Future<void> unregisterAll() async {}

  @override
  Future<void> toggleWindowVisibility() async {}
}
