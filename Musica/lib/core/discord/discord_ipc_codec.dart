/// Pure-Dart binary framing and reconnect backoff for Discord's local IPC
/// named pipe protocol (`\\.\pipe\discord-ipc-0..9`).
///
/// Frame layout (little-endian): `[uint32 opcode][uint32 length][UTF-8 JSON]`.
///
/// Ownership: `lib/core/discord/`. Pure Dart; never imports Flutter UI libraries.
library;

import 'dart:convert';
import 'dart:typed_data';

enum DiscordIpcOpcode {
  handshake(0),
  frame(1),
  close(2),
  ping(3),
  pong(4);

  const DiscordIpcOpcode(this.code);
  final int code;

  static DiscordIpcOpcode? fromCode(int code) {
    for (final value in values) {
      if (value.code == code) return value;
    }
    return null;
  }
}

final class DiscordIpcFrame {
  const DiscordIpcFrame({required this.opcode, required this.payload});

  final DiscordIpcOpcode opcode;
  final Map<String, dynamic> payload;
}

/// Encodes a Discord IPC message into `[LE uint32 opcode][LE uint32 length][UTF-8 JSON]`.
Uint8List encodeDiscordIpcFrame(
  DiscordIpcOpcode opcode,
  Map<String, dynamic> payload,
) {
  final body = utf8.encode(jsonEncode(payload));
  final out = Uint8List(8 + body.length);
  final header = ByteData.sublistView(out, 0, 8);
  header.setUint32(0, opcode.code, Endian.little);
  header.setUint32(4, body.length, Endian.little);
  out.setRange(8, 8 + body.length, body);
  return out;
}

/// Decodes a single Discord IPC binary frame. Throws [FormatException] if truncated
/// or malformed.
DiscordIpcFrame decodeDiscordIpcFrame(Uint8List bytes) {
  if (bytes.length < 8) {
    throw const FormatException('Discord IPC frame header is truncated.');
  }
  final header = ByteData.sublistView(bytes, 0, 8);
  final rawOpcode = header.getUint32(0, Endian.little);
  final opcode = DiscordIpcOpcode.fromCode(rawOpcode);
  if (opcode == null) {
    throw FormatException('Unknown Discord IPC opcode: $rawOpcode');
  }
  final length = header.getUint32(4, Endian.little);
  if (length > 1024 * 1024 || bytes.length < 8 + length) {
    throw FormatException(
      'Discord IPC frame payload length ($length) exceeds available bytes.',
    );
  }
  final jsonStr = utf8.decode(Uint8List.sublistView(bytes, 8, 8 + length));
  final decoded = jsonStr.isEmpty
      ? const <String, dynamic>{}
      : jsonDecode(jsonStr);
  if (decoded is! Map<String, dynamic>) {
    throw const FormatException(
      'Discord IPC frame JSON payload must be an object.',
    );
  }
  return DiscordIpcFrame(opcode: opcode, payload: decoded);
}

/// Builds a Discord IPC Handshake payload (opcode 0).
Map<String, dynamic> buildDiscordHandshakePayload(String clientId) => {
  'v': 1,
  'client_id': clientId.trim(),
};

/// Exponential backoff calculator for silent reconnects when Discord is closed.
final class DiscordReconnectBackoff {
  DiscordReconnectBackoff({
    this.initial = const Duration(seconds: 2),
    this.max = const Duration(seconds: 30),
  }) : _current = initial;

  final Duration initial;
  final Duration max;
  Duration _current;

  Duration get current => _current;

  Duration nextDelay() {
    final delay = _current;
    final doubled = Duration(milliseconds: _current.inMilliseconds * 2);
    _current = doubled > max ? max : doubled;
    return delay;
  }

  void reset() {
    _current = initial;
  }
}
