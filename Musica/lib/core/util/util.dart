/// Shared pure core utilities (UUIDv7 hex32 generator, time helpers, validation helpers).
///
/// Ownership: `lib/core/util/`. Pure Dart; never imports Flutter UI libraries.
library;

import 'dart:math';

final Random _defaultUuidRandom = _createUuidRandom();

Random _createUuidRandom() {
  try {
    return Random.secure();
  } catch (_) {
    return Random();
  }
}

/// Generates a lowercase 32-char hex UUIDv7 (`^[0-9a-f]{32}$`) matching `SCHEMA.sql`:
/// - 48 bits big-endian UTC epoch milliseconds
/// - 4-bit version `0x7`
/// - 12 bits randomness (`rand_a`)
/// - 2-bit RFC 9562 variant `0b10`
/// - 62 bits randomness (`rand_b`)
String generateUuidV7Hex32({DateTime? now, Random? random}) {
  final rng = random ?? _defaultUuidRandom;
  final ms = (now ?? DateTime.now()).toUtc().millisecondsSinceEpoch;

  final bytes = List<int>.filled(16, 0);
  // 48-bit big-endian timestamp in bytes 0..5.
  bytes[0] = (ms >> 40) & 0xff;
  bytes[1] = (ms >> 32) & 0xff;
  bytes[2] = (ms >> 24) & 0xff;
  bytes[3] = (ms >> 16) & 0xff;
  bytes[4] = (ms >> 8) & 0xff;
  bytes[5] = ms & 0xff;

  for (var i = 6; i < 16; i++) {
    bytes[i] = rng.nextInt(256);
  }

  // Version 7 in high nibble of byte 6; RFC 9562 variant (10xx) in byte 8.
  bytes[6] = (bytes[6] & 0x0f) | 0x70;
  bytes[8] = (bytes[8] & 0x3f) | 0x80;

  final buf = StringBuffer();
  for (final b in bytes) {
    buf.write(b.toRadixString(16).padLeft(2, '0'));
  }
  return buf.toString();
}
