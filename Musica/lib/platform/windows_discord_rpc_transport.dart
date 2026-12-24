/// Windows MethodChannel transport for [DiscordRpcTransport] backed by
/// `windows/runner/discord_ipc.cpp` (`\\.\pipe\discord-ipc-0..9`).
///
/// Ownership: `lib/platform/`. Wired at `lib/main.dart`.
library;

import 'package:flutter/services.dart';
import 'package:ytmusic_client/core/discord/discord_rpc_transport.dart';

final class WindowsDiscordRpcTransport implements DiscordRpcTransport {
  const WindowsDiscordRpcTransport();

  static const MethodChannel _channel = MethodChannel('sona/discord_rpc');

  @override
  Future<void> updateActivity({
    required String clientId,
    required String payloadJson,
  }) async {
    try {
      await _channel.invokeMethod<void>('updateActivity', {
        'clientId': clientId,
        'payloadJson': payloadJson,
      });
    } on MissingPluginException {
      // Headless / non-Windows test host.
    } on PlatformException {
      // Discord unavailable; never crash or spam logs.
    }
  }

  @override
  Future<void> clearActivity({
    required String clientId,
    required String clearPayloadJson,
  }) async {
    try {
      await _channel.invokeMethod<void>('clearActivity', {
        'clientId': clientId,
        'payloadJson': clearPayloadJson,
      });
    } on MissingPluginException {
      // No-op.
    } on PlatformException {
      // No-op.
    }
  }

  @override
  Future<void> disconnect() async {
    try {
      await _channel.invokeMethod<void>('disconnect');
    } on MissingPluginException {
      // No-op.
    } on PlatformException {
      // No-op.
    }
  }

  @override
  Future<bool> isConnected() async {
    try {
      final result = await _channel.invokeMethod<bool>('isConnected');
      return result == true;
    } on MissingPluginException {
      return false;
    } on PlatformException {
      return false;
    }
  }

  @override
  Future<void> dispose() => disconnect();
}
