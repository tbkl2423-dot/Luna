import 'dart:convert';
import 'dart:io';
import 'dart:typed_data';

import 'package:path/path.dart' as p;

/// Pure-Dart ZIP extractor for verified Sona fast-patch archives.
///
/// Supports Store (method 0) and Deflate (method 8) entries, validates CRC-32
/// checksums, rejects encrypted/symlink/multi-disk archives, and blocks path
/// traversal (Zip Slip) strictly.
final class ZipExtractException implements Exception {
  const ZipExtractException(this.message);

  final String message;

  @override
  String toString() => message;
}

const int _eocdSignature = 0x06054b50;
const int _centralDirSignature = 0x02014b50;
const int _localHeaderSignature = 0x04034b50;
const int _maxExtractedTotalBytes = 256 * 1024 * 1024;
const int _maxEntries = 4096;

/// Validates and normalizes a forward-slash relative path for patch archives
/// and manifest entries. Returns `null` if unsafe.
String? normalizeSafeRelativePath(String raw) {
  if (raw.isEmpty) return null;
  final slash = raw.replaceAll('\\', '/');
  if (slash.startsWith('/') || slash.contains(':')) return null;
  final segments = slash.split('/');
  final out = <String>[];
  for (final seg in segments) {
    if (seg.isEmpty || seg == '.' || seg == '..') return null;
    if (seg.endsWith('.') || seg.endsWith(' ')) return null;
    for (final code in seg.codeUnits) {
      if (code < 0x20 ||
          code == 0x3C || // <
          code == 0x3E || // >
          code == 0x22 || // "
          code == 0x7C || // |
          code == 0x3F || // ?
          code == 0x2A || // *
          code == 0x3A) {
        return null;
      }
    }
    out.add(seg);
  }
  return out.isEmpty ? null : out.join('/');
}

/// Extracts [zipFile] into [destinationDir] and returns the normalized
/// forward-slash relative paths of all extracted files.
Future<List<String>> extractZipSecure(
  File zipFile,
  Directory destinationDir,
) async {
  final bytes = await zipFile.readAsBytes();
  return extractZipBytesSecure(bytes, destinationDir);
}

/// Extracts raw ZIP [bytes] into [destinationDir] and returns the normalized
/// forward-slash relative paths of all extracted files.
Future<List<String>> extractZipBytesSecure(
  Uint8List bytes,
  Directory destinationDir,
) async {
  if (bytes.length < 22) {
    throw const ZipExtractException('Archive is too small to be a valid ZIP.');
  }
  final data = ByteData.sublistView(bytes);
  final eocdOffset = _findEocdOffset(bytes, data);
  if (eocdOffset < 0) {
    throw const ZipExtractException('ZIP end-of-central-directory not found.');
  }

  final diskNumber = data.getUint16(eocdOffset + 4, Endian.little);
  final cdStartDisk = data.getUint16(eocdOffset + 6, Endian.little);
  final entriesOnDisk = data.getUint16(eocdOffset + 8, Endian.little);
  final totalEntries = data.getUint16(eocdOffset + 10, Endian.little);
  final cdSize = data.getUint32(eocdOffset + 12, Endian.little);
  final cdOffset = data.getUint32(eocdOffset + 16, Endian.little);

  if (diskNumber != 0 || cdStartDisk != 0 || entriesOnDisk != totalEntries) {
    throw const ZipExtractException('Multi-disk ZIP archives are unsupported.');
  }
  if (totalEntries == 0xFFFF ||
      cdSize == 0xFFFFFFFF ||
      cdOffset == 0xFFFFFFFF) {
    throw const ZipExtractException('ZIP64 archives are unsupported.');
  }
  if (totalEntries > _maxEntries) {
    throw const ZipExtractException('ZIP archive contains too many entries.');
  }
  if (cdOffset + cdSize > eocdOffset) {
    throw const ZipExtractException(
      'ZIP central directory bounds are invalid.',
    );
  }

  await destinationDir.create(recursive: true);
  final extracted = <String>[];
  final seenLower = <String>{};
  var totalUncompressed = 0;

  var offset = cdOffset;
  for (var i = 0; i < totalEntries; i++) {
    if (offset + 46 > cdOffset + cdSize) {
      throw const ZipExtractException('Truncated ZIP central directory entry.');
    }
    if (data.getUint32(offset, Endian.little) != _centralDirSignature) {
      throw const ZipExtractException(
        'Invalid ZIP central directory signature.',
      );
    }
    final flags = data.getUint16(offset + 8, Endian.little);
    final method = data.getUint16(offset + 10, Endian.little);
    final expectedCrc = data.getUint32(offset + 16, Endian.little);
    final compressedSize = data.getUint32(offset + 20, Endian.little);
    final uncompressedSize = data.getUint32(offset + 24, Endian.little);
    final nameLen = data.getUint16(offset + 28, Endian.little);
    final extraLen = data.getUint16(offset + 30, Endian.little);
    final commentLen = data.getUint16(offset + 32, Endian.little);
    final externalAttrs = data.getUint32(offset + 38, Endian.little);
    final localHeaderOffset = data.getUint32(offset + 42, Endian.little);

    final nextOffset = offset + 46 + nameLen + extraLen + commentLen;
    if (nextOffset > cdOffset + cdSize) {
      throw const ZipExtractException(
        'ZIP entry metadata exceeds central directory bounds.',
      );
    }

    if ((flags & 0x0001) != 0) {
      throw const ZipExtractException(
        'Encrypted ZIP archives are unsupported.',
      );
    }
    // Reject Unix symlink mode (0120000).
    if (((externalAttrs >> 16) & 0xF000) == 0xA000) {
      throw const ZipExtractException('Symlink entries are rejected.');
    }

    final rawName = utf8.decode(
      Uint8List.sublistView(bytes, offset + 46, offset + 46 + nameLen),
    );
    offset = nextOffset;

    // Directory entry.
    if (rawName.endsWith('/') && uncompressedSize == 0) {
      continue;
    }

    final normalized = normalizeSafeRelativePath(rawName);
    if (normalized == null) {
      throw ZipExtractException('Unsafe path in patch ZIP: $rawName');
    }
    if (!seenLower.add(normalized.toLowerCase())) {
      throw ZipExtractException('Duplicate path in patch ZIP: $normalized');
    }

    totalUncompressed += uncompressedSize;
    if (totalUncompressed > _maxExtractedTotalBytes) {
      throw const ZipExtractException('Patch archive exceeds safe size limit.');
    }

    if (localHeaderOffset + 30 > bytes.length) {
      throw const ZipExtractException('ZIP local file header out of bounds.');
    }
    if (data.getUint32(localHeaderOffset, Endian.little) !=
        _localHeaderSignature) {
      throw const ZipExtractException('Invalid ZIP local file header.');
    }
    final localNameLen = data.getUint16(localHeaderOffset + 26, Endian.little);
    final localExtraLen = data.getUint16(localHeaderOffset + 28, Endian.little);
    final payloadStart = localHeaderOffset + 30 + localNameLen + localExtraLen;
    final payloadEnd = payloadStart + compressedSize;
    if (payloadEnd > bytes.length) {
      throw const ZipExtractException('ZIP file payload exceeds archive size.');
    }

    final compressed = Uint8List.sublistView(bytes, payloadStart, payloadEnd);
    final List<int> content;
    if (method == 0) {
      content = compressed;
    } else if (method == 8) {
      try {
        content = ZLibDecoder(raw: true).convert(compressed);
      } on Object catch (e) {
        throw ZipExtractException('Failed to deflate $normalized: $e');
      }
    } else {
      throw ZipExtractException(
        'Unsupported ZIP compression method $method for $normalized.',
      );
    }

    if (content.length != uncompressedSize) {
      throw ZipExtractException(
        'Extracted size mismatch for $normalized '
        '(expected $uncompressedSize, got ${content.length}).',
      );
    }
    if (computeCrc32(content) != expectedCrc) {
      throw ZipExtractException('CRC-32 mismatch for $normalized.');
    }

    final targetPath = p.joinAll([
      destinationDir.path,
      ...normalized.split('/'),
    ]);
    final targetFile = File(targetPath);
    await targetFile.parent.create(recursive: true);
    await targetFile.writeAsBytes(content, flush: true);
    extracted.add(normalized);
  }

  return extracted;
}

int _findEocdOffset(Uint8List bytes, ByteData data) {
  final minOffset = bytes.length > 65557 ? bytes.length - 65557 : 0;
  for (var i = bytes.length - 22; i >= minOffset; i--) {
    if (data.getUint32(i, Endian.little) == _eocdSignature) {
      final commentLen = data.getUint16(i + 20, Endian.little);
      if (i + 22 + commentLen == bytes.length) {
        return i;
      }
    }
  }
  return -1;
}

final Uint32List _crc32Table = _buildCrc32Table();

Uint32List _buildCrc32Table() {
  final table = Uint32List(256);
  for (var i = 0; i < 256; i++) {
    var c = i;
    for (var k = 0; k < 8; k++) {
      c = (c & 1) != 0 ? (0xEDB88320 ^ (c >>> 1)) : (c >>> 1);
    }
    table[i] = c;
  }
  return table;
}

/// Computes IEEE 802.3 CRC-32 checksum matching the ZIP specification.
int computeCrc32(List<int> bytes) {
  var crc = 0xFFFFFFFF;
  for (final b in bytes) {
    crc = _crc32Table[(crc ^ b) & 0xFF] ^ (crc >>> 8);
  }
  return (crc ^ 0xFFFFFFFF) & 0xFFFFFFFF;
}
