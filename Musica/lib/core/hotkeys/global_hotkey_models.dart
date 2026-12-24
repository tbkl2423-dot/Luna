/// Pure-Dart models, defaults, validation, and serialization for Win32 global hotkeys.
///
/// Ownership: `lib/core/hotkeys/`.
/// Allowed imports: `dart:*` only.
library;

/// Win32 `RegisterHotKey` modifier bitmask constants.
const int kHotkeyModAlt = 0x0001;
const int kHotkeyModControl = 0x0002;
const int kHotkeyModShift = 0x0004;
const int kHotkeyModWin = 0x0008;
const int kHotkeyAllowedModifiersMask =
    kHotkeyModAlt | kHotkeyModControl | kHotkeyModShift | kHotkeyModWin;

/// Supported global hotkey actions.
enum GlobalHotkeyAction {
  playPause('playPause'),
  nextTrack('nextTrack'),
  previousTrack('previousTrack'),
  volumeUp('volumeUp'),
  volumeDown('volumeDown'),
  muteToggle('muteToggle'),
  likeToggle('likeToggle'),
  toggleWindow('toggleWindow');

  const GlobalHotkeyAction(this.storageKey);

  final String storageKey;

  /// Stable positive integer ID sent to Win32 `RegisterHotKey`.
  int get win32Id => index + 1;

  static GlobalHotkeyAction? fromStorageKey(String? raw) {
    if (raw == null || raw.isEmpty) return null;
    for (final value in GlobalHotkeyAction.values) {
      if (value.storageKey == raw) return value;
    }
    return null;
  }
}

/// Immutable Win32 shortcut binding (`modifiers` bitmask + `vkCode` + display label).
final class HotkeyBinding {
  const HotkeyBinding({
    required int modifiers,
    required this.vkCode,
    required this.keyLabel,
  }) : modifiers = modifiers & kHotkeyAllowedModifiersMask;

  final int modifiers;
  final int vkCode;
  final String keyLabel;

  bool get hasAlt => (modifiers & kHotkeyModAlt) != 0;
  bool get hasControl => (modifiers & kHotkeyModControl) != 0;
  bool get hasShift => (modifiers & kHotkeyModShift) != 0;
  bool get hasWin => (modifiers & kHotkeyModWin) != 0;

  /// Canonical conflict signature (`modifiers:vkCode`).
  String get signature => '$modifiers:$vkCode';

  /// True for function keys (F1-F24) and dedicated media/volume keys that are
  /// safe to bind globally without modifier keys.
  static bool isStandaloneAllowedVk(int vk) {
    // F1 (0x70) .. F24 (0x87)
    if (vk >= 0x70 && vk <= 0x87) return true;
    // Volume & Media keys (0xAD..0xB3)
    if (vk >= 0xAD && vk <= 0xB3) return true;
    // Pause (0x13), PrintScreen (0x2C), ScrollLock (0x91)
    if (vk == 0x13 || vk == 0x2C || vk == 0x91) return true;
    return false;
  }

  /// True when this binding is safe to register globally (has at least one
  /// modifier OR uses an allowed standalone function/media key).
  bool get isValidGlobalShortcut =>
      vkCode > 0 && (modifiers != 0 || isStandaloneAllowedVk(vkCode));

  String toDisplayString() {
    final parts = <String>[];
    if (hasControl) parts.add('Ctrl');
    if (hasAlt) parts.add('Alt');
    if (hasShift) parts.add('Shift');
    if (hasWin) parts.add('Win');
    parts.add(
      keyLabel.isNotEmpty
          ? keyLabel
          : 'VK 0x${vkCode.toRadixString(16).toUpperCase()}',
    );
    return parts.join(' + ');
  }

  Map<String, dynamic> toJson() => {
    'modifiers': modifiers,
    'vkCode': vkCode,
    'keyLabel': keyLabel,
  };

  static HotkeyBinding? fromJson(Object? raw) {
    if (raw is! Map) return null;
    final mods = raw['modifiers'];
    final vk = raw['vkCode'];
    final label = raw['keyLabel'];
    if (mods is! num || vk is! num) return null;
    final vkInt = vk.toInt();
    if (vkInt <= 0) return null;
    final cleanLabel = label is String && label.trim().isNotEmpty
        ? label.trim()
        : 'VK 0x${vkInt.toRadixString(16).toUpperCase()}';
    return HotkeyBinding(
      modifiers: mods.toInt(),
      vkCode: vkInt,
      keyLabel: cleanLabel,
    );
  }

  @override
  bool operator ==(Object other) =>
      identical(this, other) ||
      other is HotkeyBinding &&
          other.modifiers == modifiers &&
          other.vkCode == vkCode &&
          other.keyLabel == keyLabel;

  @override
  int get hashCode => Object.hash(modifiers, vkCode, keyLabel);

  @override
  String toString() => 'HotkeyBinding(${toDisplayString()})';
}

/// Default Ctrl+Alt shortcuts chosen to avoid colliding with typing or common
/// browser/editor shortcuts while staying memorable in fullscreen apps.
const Map<GlobalHotkeyAction, HotkeyBinding> kDefaultGlobalHotkeyBindings = {
  GlobalHotkeyAction.playPause: HotkeyBinding(
    modifiers: kHotkeyModControl | kHotkeyModAlt,
    vkCode: 0x50, // P
    keyLabel: 'P',
  ),
  GlobalHotkeyAction.nextTrack: HotkeyBinding(
    modifiers: kHotkeyModControl | kHotkeyModAlt,
    vkCode: 0x27, // VK_RIGHT
    keyLabel: 'Right',
  ),
  GlobalHotkeyAction.previousTrack: HotkeyBinding(
    modifiers: kHotkeyModControl | kHotkeyModAlt,
    vkCode: 0x25, // VK_LEFT
    keyLabel: 'Left',
  ),
  GlobalHotkeyAction.volumeUp: HotkeyBinding(
    modifiers: kHotkeyModControl | kHotkeyModAlt,
    vkCode: 0x26, // VK_UP
    keyLabel: 'Up',
  ),
  GlobalHotkeyAction.volumeDown: HotkeyBinding(
    modifiers: kHotkeyModControl | kHotkeyModAlt,
    vkCode: 0x28, // VK_DOWN
    keyLabel: 'Down',
  ),
  GlobalHotkeyAction.muteToggle: HotkeyBinding(
    modifiers: kHotkeyModControl | kHotkeyModAlt,
    vkCode: 0x4D, // M
    keyLabel: 'M',
  ),
  GlobalHotkeyAction.likeToggle: HotkeyBinding(
    modifiers: kHotkeyModControl | kHotkeyModAlt,
    vkCode: 0x4C, // L
    keyLabel: 'L',
  ),
  GlobalHotkeyAction.toggleWindow: HotkeyBinding(
    modifiers: kHotkeyModControl | kHotkeyModAlt,
    vkCode: 0x53, // S
    keyLabel: 'S',
  ),
};

/// Full persisted configuration for global hotkeys.
final class HotkeyBindingsConfig {
  HotkeyBindingsConfig({
    required this.enabled,
    required Map<GlobalHotkeyAction, HotkeyBinding?> bindings,
  }) : bindings = Map<GlobalHotkeyAction, HotkeyBinding?>.unmodifiable({
         for (final action in GlobalHotkeyAction.values)
           action: bindings[action],
       });

  factory HotkeyBindingsConfig.defaults({bool enabled = false}) {
    return HotkeyBindingsConfig(
      enabled: enabled,
      bindings: {
        for (final action in GlobalHotkeyAction.values)
          action: kDefaultGlobalHotkeyBindings[action],
      },
    );
  }

  final bool enabled;
  final Map<GlobalHotkeyAction, HotkeyBinding?> bindings;

  HotkeyBinding? bindingFor(GlobalHotkeyAction action) => bindings[action];

  HotkeyBindingsConfig copyWith({
    bool? enabled,
    Map<GlobalHotkeyAction, HotkeyBinding?>? bindings,
  }) {
    return HotkeyBindingsConfig(
      enabled: enabled ?? this.enabled,
      bindings: bindings ?? this.bindings,
    );
  }

  HotkeyBindingsConfig withBinding(
    GlobalHotkeyAction action,
    HotkeyBinding? binding,
  ) {
    final next = Map<GlobalHotkeyAction, HotkeyBinding?>.from(bindings);
    next[action] = binding;
    return HotkeyBindingsConfig(enabled: enabled, bindings: next);
  }

  /// Detects actions that share the exact same `(modifiers, vkCode)` binding.
  /// Returns a map from each conflicting action to the other conflicting actions.
  Map<GlobalHotkeyAction, List<GlobalHotkeyAction>> findDuplicateConflicts() {
    final bySig = <String, List<GlobalHotkeyAction>>{};
    for (final action in GlobalHotkeyAction.values) {
      final b = bindings[action];
      if (b == null) continue;
      (bySig[b.signature] ??= <GlobalHotkeyAction>[]).add(action);
    }
    final conflicts = <GlobalHotkeyAction, List<GlobalHotkeyAction>>{};
    for (final group in bySig.values) {
      if (group.length < 2) continue;
      for (final action in group) {
        conflicts[action] = List<GlobalHotkeyAction>.unmodifiable(
          group.where((other) => other != action),
        );
      }
    }
    return Map<GlobalHotkeyAction, List<GlobalHotkeyAction>>.unmodifiable(
      conflicts,
    );
  }

  Map<String, dynamic> toJson() => {
    'enabled': enabled,
    'bindings': {
      for (final action in GlobalHotkeyAction.values)
        action.storageKey: bindings[action]?.toJson(),
    },
  };

  static HotkeyBindingsConfig fromJson(Object? raw) {
    if (raw is! Map) {
      return HotkeyBindingsConfig.defaults();
    }
    final enabled = raw['enabled'] == true;
    final rawBindings = raw['bindings'];
    final map = <GlobalHotkeyAction, HotkeyBinding?>{};
    if (rawBindings is Map) {
      for (final action in GlobalHotkeyAction.values) {
        if (rawBindings.containsKey(action.storageKey)) {
          map[action] = HotkeyBinding.fromJson(rawBindings[action.storageKey]);
        } else {
          map[action] = kDefaultGlobalHotkeyBindings[action];
        }
      }
    } else {
      for (final action in GlobalHotkeyAction.values) {
        map[action] = kDefaultGlobalHotkeyBindings[action];
      }
    }
    return HotkeyBindingsConfig(enabled: enabled, bindings: map);
  }

  @override
  bool operator ==(Object other) {
    if (identical(this, other)) return true;
    if (other is! HotkeyBindingsConfig || other.enabled != enabled) {
      return false;
    }
    for (final action in GlobalHotkeyAction.values) {
      if (other.bindings[action] != bindings[action]) return false;
    }
    return true;
  }

  @override
  int get hashCode => Object.hash(
    enabled,
    Object.hashAll([
      for (final action in GlobalHotkeyAction.values) bindings[action],
    ]),
  );
}

/// Pure-Dart equivalent of Sona's fine volume stepping (`VolumeRail.nudge`)
/// so global volume hotkeys match in-app keyboard/wheel stepping identically.
double stepVolumeLinear(
  double volume, {
  required bool increase,
  bool fine = false,
  bool keyboard = true,
}) {
  const ticksTotal = 200; // 0.5% per tick
  const lowEnd = ticksTotal * 30 ~/ 100; // finer control below 30%
  final ticks = (volume.clamp(0.0, 1.0) * ticksTotal).round();
  final low = increase ? ticks < lowEnd : ticks <= lowEnd;
  final step = switch ((fine, low, keyboard)) {
    (true, _, _) => 1,
    (_, true, _) => 2,
    (_, _, true) => 10,
    _ => 4,
  };
  final next = ticks + (increase ? step : -step);
  if ((ticks < lowEnd && next > lowEnd) || (ticks > lowEnd && next < lowEnd)) {
    return lowEnd / ticksTotal;
  }
  return next.clamp(0, ticksTotal) / ticksTotal;
}
