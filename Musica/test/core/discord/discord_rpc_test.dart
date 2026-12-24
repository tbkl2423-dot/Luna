import 'dart:convert';
import 'dart:typed_data';

import 'package:flutter_test/flutter_test.dart';
import 'package:ytmusic_client/core/discord/discord_ipc_codec.dart';
import 'package:ytmusic_client/core/discord/discord_rpc_config.dart';
import 'package:ytmusic_client/core/discord/discord_rpc_models.dart';
import 'package:ytmusic_client/core/discord/discord_rpc_transport.dart';
import 'package:ytmusic_client/state/discord_rpc_state.dart';
import 'package:ytmusic_client/state/models/models.dart';

final class _FakeDiscordRpcTransport implements DiscordRpcTransport {
  final List<({String clientId, Map<String, dynamic> payload})> updates = [];
  final List<({String clientId, Map<String, dynamic> payload})> clears = [];
  int disconnectCalls = 0;
  int disposeCalls = 0;

  @override
  Future<void> updateActivity({
    required String clientId,
    required String payloadJson,
  }) async {
    updates.add((
      clientId: clientId,
      payload: jsonDecode(payloadJson) as Map<String, dynamic>,
    ));
  }

  @override
  Future<void> clearActivity({
    required String clientId,
    required String clearPayloadJson,
  }) async {
    clears.add((
      clientId: clientId,
      payload: jsonDecode(clearPayloadJson) as Map<String, dynamic>,
    ));
  }

  @override
  Future<void> disconnect() async {
    disconnectCalls++;
  }

  @override
  Future<bool> isConnected() async => false;

  @override
  Future<void> dispose() async {
    disposeCalls++;
  }
}

void main() {
  test(
    'Default Discord Application ID is bundled and resolved by DiscordRpcState',
    () {
      expect(kDiscordAppId, '1585314098680438999');
      final transport = _FakeDiscordRpcTransport();
      final state = DiscordRpcState(transport: transport);
      addTearDown(state.dispose);
      expect(state.hasBundledAppId, isTrue);
      expect(state.isConfigured, isTrue);
      expect(state.effectiveApplicationId, '1585314098680438999');
    },
  );

  test('Discord IPC codec encodes/decodes little-endian binary frames and rejects malformed frames', () {
    final handshake = buildDiscordHandshakePayload('123456789012345678');
    final bytes = encodeDiscordIpcFrame(DiscordIpcOpcode.handshake, handshake);

    final header = ByteData.sublistView(bytes, 0, 8);
    expect(header.getUint32(0, Endian.little), 0);
    expect(header.getUint32(4, Endian.little), bytes.length - 8);

    final decoded = decodeDiscordIpcFrame(bytes);
    expect(decoded.opcode, DiscordIpcOpcode.handshake);
    expect(decoded.payload['v'], 1);
    expect(decoded.payload['client_id'], '123456789012345678');

    expect(
      () => decodeDiscordIpcFrame(Uint8List.fromList([0, 0, 0])),
      throwsFormatException,
    );
    expect(
      () =>
          decodeDiscordIpcFrame(Uint8List.fromList([99, 0, 0, 0, 0, 0, 0, 0])),
      throwsFormatException,
    );
  });

  test(
    'DiscordReconnectBackoff grows exponentially up to max and resets cleanly',
    () {
      final backoff = DiscordReconnectBackoff(
        initial: const Duration(seconds: 2),
        max: const Duration(seconds: 30),
      );
      expect(backoff.nextDelay(), const Duration(seconds: 2));
      expect(backoff.nextDelay(), const Duration(seconds: 4));
      expect(backoff.nextDelay(), const Duration(seconds: 8));
      expect(backoff.nextDelay(), const Duration(seconds: 16));
      expect(backoff.nextDelay(), const Duration(seconds: 30));
      expect(backoff.nextDelay(), const Duration(seconds: 30));
      backoff.reset();
      expect(backoff.nextDelay(), const Duration(seconds: 2));
    },
  );

  test('buildDiscordSetActivityPayload formats Listening type 2 for playing, paused, and clear states', () {
    const track = Track(
      videoId: 'dQw4w9WgXcQ',
      title: 'Midnight City',
      artists: [ArtistRef(name: 'M83')],
      album: AlbumRef(name: 'Hurry Up, We Are Dreaming'),
      duration: Duration(minutes: 4, seconds: 3),
      thumbnails: [
        Thumbnail(
          url: 'https://lh3.googleusercontent.com/cover.jpg',
          width: 544,
          height: 544,
        ),
      ],
    );
    final nowUtc = DateTime.utc(2026, 12, 23, 18, 0, 0);

    // Playing payload includes type: 2, live timestamps, artwork, and Listen button.
    final playing = buildDiscordSetActivityPayload(
      processId: 4242,
      nonce: 'n1',
      track: track,
      isPlaying: true,
      position: const Duration(seconds: 30),
      duration: const Duration(minutes: 4, seconds: 3),
      nowUtc: nowUtc,
      showWhenPaused: false,
      showListenButton: true,
    );
    expect(playing['cmd'], 'SET_ACTIVITY');
    final act =
        (playing['args'] as Map<String, dynamic>)['activity']
            as Map<String, dynamic>;
    expect(act['type'], 2);
    expect(act['details'], 'Midnight City');
    expect(act['state'], 'M83');
    final ts = act['timestamps'] as Map<String, dynamic>;
    expect(ts['start'], nowUtc.millisecondsSinceEpoch - 30000);
    expect(ts['end'], nowUtc.millisecondsSinceEpoch - 30000 + 243000);
    final assets = act['assets'] as Map<String, dynamic>;
    expect(
      assets['large_image'],
      'https://lh3.googleusercontent.com/cover.jpg',
    );
    expect(assets['small_image'], 'sona_logo');
    final buttons = act['buttons'] as List<dynamic>;
    expect(buttons, hasLength(1));
    expect(
      (buttons.first as Map<String, dynamic>)['url'],
      'https://music.youtube.com/watch?v=dQw4w9WgXcQ',
    );

    // Paused with showWhenPaused=false clears activity.
    final pausedCleared = buildDiscordSetActivityPayload(
      processId: 4242,
      nonce: 'n2',
      track: track,
      isPlaying: false,
      position: const Duration(seconds: 30),
      duration: const Duration(minutes: 4, seconds: 3),
      nowUtc: nowUtc,
      showWhenPaused: false,
      showListenButton: false,
    );
    expect((pausedCleared['args'] as Map<String, dynamic>)['activity'], isNull);

    // Paused with showWhenPaused=true omits timestamps and shows Paused state.
    final pausedShown = buildDiscordSetActivityPayload(
      processId: 4242,
      nonce: 'n3',
      track: track,
      isPlaying: false,
      position: const Duration(seconds: 30),
      duration: const Duration(minutes: 4, seconds: 3),
      nowUtc: nowUtc,
      showWhenPaused: true,
      showListenButton: false,
    );
    final pausedAct =
        (pausedShown['args'] as Map<String, dynamic>)['activity']
            as Map<String, dynamic>;
    expect(pausedAct['type'], 2);
    expect(pausedAct['state'], 'Paused · M83');
    expect(pausedAct.containsKey('timestamps'), isFalse);
    expect(pausedAct.containsKey('buttons'), isFalse);
  });

  test('DiscordRpcState respects disabled/unconfigured state, updates on play/seek, clears on pause/dispose', () async {
    var fakeNow = DateTime.utc(2026, 12, 23, 18, 0, 0);
    final transport = _FakeDiscordRpcTransport();
    final state = DiscordRpcState(
      transport: transport,
      bundledAppId: '',
      now: () => fakeNow,
      processId: 1111,
    );

    const track = Track(
      videoId: 'abc12345678',
      title: 'Nightcall',
      artists: [ArtistRef(name: 'Kavinsky')],
      duration: Duration(minutes: 4),
    );

    // Unconfigured / disabled -> no-op.
    state.onPlaybackUpdated(
      const PlaybackSnapshot(
        phase: PlaybackPhase.playing,
        track: track,
        position: Duration(seconds: 5),
        duration: Duration(minutes: 4),
      ),
    );
    await Future<void>.delayed(Duration.zero);
    expect(transport.updates, isEmpty);

    // Enable with custom App ID -> immediately sends activity.
    state.applySettings(
      const DiscordRpcSettings(
        enabled: true,
        showWhenPaused: false,
        showListenButton: true,
        customApplicationId: '999888777666555444',
      ),
    );
    await Future<void>.delayed(Duration.zero);
    expect(transport.updates, hasLength(1));
    expect(transport.updates.single.clientId, '999888777666555444');

    // Pause with showWhenPaused=false -> clears activity.
    state.onPlaybackUpdated(
      const PlaybackSnapshot(
        phase: PlaybackPhase.paused,
        track: track,
        position: Duration(seconds: 15),
        duration: Duration(minutes: 4),
      ),
    );
    await Future<void>.delayed(Duration.zero);
    expect(transport.clears, hasLength(1));

    // Resume then seek forward by 60s -> sends refreshed timestamps.
    fakeNow = fakeNow.add(const Duration(seconds: 10));
    state.onPlaybackUpdated(
      const PlaybackSnapshot(
        phase: PlaybackPhase.playing,
        track: track,
        position: Duration(seconds: 15),
        duration: Duration(minutes: 4),
      ),
    );
    await Future<void>.delayed(Duration.zero);
    expect(transport.updates, hasLength(2));

    fakeNow = fakeNow.add(const Duration(seconds: 1));
    state.onPlaybackUpdated(
      const PlaybackSnapshot(
        phase: PlaybackPhase.playing,
        track: track,
        position: Duration(seconds: 75),
        duration: Duration(minutes: 4),
      ),
    );
    await Future<void>.delayed(Duration.zero);
    expect(transport.updates, hasLength(3));

    state.dispose();
    await Future<void>.delayed(Duration.zero);
    expect(transport.clears.length, greaterThanOrEqualTo(2));
    expect(transport.disconnectCalls, greaterThanOrEqualTo(1));
  });
}
