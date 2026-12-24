import 'package:flutter_test/flutter_test.dart';
import 'package:ytmusic_client/core/hotkeys/global_hotkey_models.dart';
import 'package:ytmusic_client/core/hotkeys/global_hotkeys_bridge.dart';
import 'package:ytmusic_client/state/commands.dart';
import 'package:ytmusic_client/state/hotkeys_state.dart';

final class _FakeGlobalHotkeysBridge implements GlobalHotkeysBridge {
  void Function(GlobalHotkeyAction action)? handler;
  final List<HotkeyBindingsConfig> appliedConfigs = [];
  int unregisterCalls = 0;
  int toggleWindowCalls = 0;
  Set<GlobalHotkeyAction> nextRejectedActions = const {};

  @override
  bool get isSupported => true;

  @override
  void setActionHandler(void Function(GlobalHotkeyAction action)? handler) {
    this.handler = handler;
  }

  @override
  Future<GlobalHotkeysSyncResult> applyConfig(
    HotkeyBindingsConfig config,
  ) async {
    appliedConfigs.add(config);
    return GlobalHotkeysSyncResult(rejectedActions: nextRejectedActions);
  }

  @override
  Future<void> unregisterAll() async {
    unregisterCalls++;
  }

  @override
  Future<void> toggleWindowVisibility() async {
    toggleWindowCalls++;
  }
}

void main() {
  test('HotkeyBindingsConfig serializes, deserializes, and preserves unbound entries', () {
    final original = HotkeyBindingsConfig.defaults(enabled: true)
        .withBinding(
          GlobalHotkeyAction.playPause,
          const HotkeyBinding(
            modifiers: kHotkeyModControl | kHotkeyModShift,
            vkCode: 0x20,
            keyLabel: 'Space',
          ),
        )
        .withBinding(GlobalHotkeyAction.likeToggle, null);

    expect(
      original.bindingFor(GlobalHotkeyAction.playPause)!.toDisplayString(),
      'Ctrl + Shift + Space',
    );
    expect(original.bindingFor(GlobalHotkeyAction.likeToggle), isNull);

    final json = original.toJson();
    final roundTrip = HotkeyBindingsConfig.fromJson(json);
    expect(roundTrip, equals(original));
    expect(roundTrip.enabled, isTrue);
    expect(roundTrip.bindingFor(GlobalHotkeyAction.likeToggle), isNull);

    // Invalid / corrupt payloads fall back cleanly to defaults.
    final fallback = HotkeyBindingsConfig.fromJson('not-a-map');
    expect(fallback.enabled, isFalse);
    expect(
      fallback.bindingFor(GlobalHotkeyAction.playPause),
      kDefaultGlobalHotkeyBindings[GlobalHotkeyAction.playPause],
    );
  });

  test('HotkeyBinding validates modifier requirement vs standalone function/media keys', () {
    const bareLetter = HotkeyBinding(modifiers: 0, vkCode: 0x41, keyLabel: 'A');
    const bareF9 = HotkeyBinding(modifiers: 0, vkCode: 0x78, keyLabel: 'F9');
    const bareMediaPlay = HotkeyBinding(
      modifiers: 0,
      vkCode: 0xB3,
      keyLabel: 'Media Play/Pause',
    );
    const ctrlA = HotkeyBinding(
      modifiers: kHotkeyModControl,
      vkCode: 0x41,
      keyLabel: 'A',
    );

    expect(bareLetter.isValidGlobalShortcut, isFalse);
    expect(bareF9.isValidGlobalShortcut, isTrue);
    expect(bareMediaPlay.isValidGlobalShortcut, isTrue);
    expect(ctrlA.isValidGlobalShortcut, isTrue);
  });

  test('HotkeyBindingsConfig detects duplicate shortcut conflicts cleanly', () {
    const shared = HotkeyBinding(
      modifiers: kHotkeyModControl | kHotkeyModAlt,
      vkCode: 0x50,
      keyLabel: 'P',
    );
    final cfg = HotkeyBindingsConfig.defaults(enabled: true)
        .withBinding(GlobalHotkeyAction.nextTrack, shared);

    final conflicts = cfg.findDuplicateConflicts();
    expect(
      conflicts[GlobalHotkeyAction.playPause],
      equals([GlobalHotkeyAction.nextTrack]),
    );
    expect(
      conflicts[GlobalHotkeyAction.nextTrack],
      equals([GlobalHotkeyAction.playPause]),
    );
    expect(conflicts.containsKey(GlobalHotkeyAction.volumeUp), isFalse);
  });

  test('HotkeysState tracks OS conflicts, suspends during recording, and dispatches all 8 actions', () async {
    final bridge = _FakeGlobalHotkeysBridge();
    final fired = <String>[];
    HotkeyBindingsConfig? persisted;

    final state = HotkeysState(
      bridge: bridge,
      persistConfig: (cfg) async {
        persisted = cfg;
        return CommandSuccess<HotkeyBindingsConfig>(cfg);
      },
      onPlayPause: () async => fired.add('playPause'),
      onNextTrack: () async => fired.add('nextTrack'),
      onPreviousTrack: () async => fired.add('previousTrack'),
      onVolumeUp: () async => fired.add('volumeUp'),
      onVolumeDown: () async => fired.add('volumeDown'),
      onMuteToggle: () async => fired.add('muteToggle'),
      onLikeToggle: () async => fired.add('likeToggle'),
    );
    addTearDown(state.dispose);

    // Reject a bare printable key cleanly.
    final badRes = await state.setBinding(
      GlobalHotkeyAction.muteToggle,
      const HotkeyBinding(modifiers: 0, vkCode: 0x4D, keyLabel: 'M'),
    );
    expect(badRes, isA<CommandFailure>());

    // Enabling surfaces OS registration conflicts reported by Windows.
    bridge.nextRejectedActions = {GlobalHotkeyAction.toggleWindow};
    await state.setEnabled(true);
    expect(persisted?.enabled, isTrue);
    expect(state.osRejectedActions, equals({GlobalHotkeyAction.toggleWindow}));

    // Recording mode temporarily unregisters OS hotkeys and blocks dispatch.
    await state.setRecordingSuspended(true);
    expect(bridge.unregisterCalls, greaterThanOrEqualTo(1));
    bridge.handler?.call(GlobalHotkeyAction.playPause);
    await Future<void>.delayed(Duration.zero);
    expect(fired, isEmpty);

    // Leaving recording mode re-applies active bindings.
    bridge.nextRejectedActions = const {};
    await state.setRecordingSuspended(false);
    expect(state.osRejectedActions, isEmpty);

    // Trigger all 8 actions through the native bridge callback.
    for (final action in GlobalHotkeyAction.values) {
      bridge.handler?.call(action);
    }
    await Future<void>.delayed(Duration.zero);
    expect(
      fired,
      equals([
        'playPause',
        'nextTrack',
        'previousTrack',
        'volumeUp',
        'volumeDown',
        'muteToggle',
        'likeToggle',
      ]),
    );
    expect(bridge.toggleWindowCalls, 1);

    // Resetting to defaults preserves enabled flag and restores all bindings.
    await state.clearBinding(GlobalHotkeyAction.likeToggle);
    expect(state.config.bindingFor(GlobalHotkeyAction.likeToggle), isNull);
    await state.resetToDefaults();
    expect(state.config.enabled, isTrue);
    expect(
      state.config.bindingFor(GlobalHotkeyAction.likeToggle),
      kDefaultGlobalHotkeyBindings[GlobalHotkeyAction.likeToggle],
    );
  });

  test(
    'stepVolumeLinear matches fine low-end and standard high-end stepping',
    () {
      // Below 30%, keyboard stepping uses 1% (2 half-percent ticks).
      expect(
        stepVolumeLinear(0.10, increase: true, keyboard: true),
        closeTo(0.11, 1e-6),
      );
      expect(
        stepVolumeLinear(0.10, increase: false, keyboard: true),
        closeTo(0.09, 1e-6),
      );
      // Above 30%, keyboard stepping uses 5% (10 half-percent ticks).
      expect(
        stepVolumeLinear(0.50, increase: true, keyboard: true),
        closeTo(0.55, 1e-6),
      );
      expect(
        stepVolumeLinear(0.50, increase: false, keyboard: true),
        closeTo(0.45, 1e-6),
      );
      // Crossing 30% snaps cleanly to 30%.
      expect(
        stepVolumeLinear(0.32, increase: false, keyboard: true),
        closeTo(0.30, 1e-6),
      );
    },
  );
}
