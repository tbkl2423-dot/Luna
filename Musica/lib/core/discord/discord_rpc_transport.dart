/// Abstract transport boundary for Discord local IPC (`lib/core/discord/`).
///
/// Ownership: `lib/core/discord/`. Pure Dart; platform MethodChannel lives in `lib/platform/`.
library;

abstract interface class DiscordRpcTransport {
  Future<void> updateActivity({
    required String clientId,
    required String payloadJson,
  });

  Future<void> clearActivity({
    required String clientId,
    required String clearPayloadJson,
  });

  Future<void> disconnect();

  Future<bool> isConnected();

  Future<void> dispose();
}

final class NoopDiscordRpcTransport implements DiscordRpcTransport {
  const NoopDiscordRpcTransport();

  @override
  Future<void> updateActivity({
    required String clientId,
    required String payloadJson,
  }) async {}

  @override
  Future<void> clearActivity({
    required String clientId,
    required String clearPayloadJson,
  }) async {}

  @override
  Future<void> disconnect() async {}

  @override
  Future<bool> isConnected() async => false;

  @override
  Future<void> dispose() async {}
}
