import 'dart:async';
import 'dart:convert';
import 'dart:io';
import 'dart:isolate';
import 'dart:typed_data';

import 'package:crypto/crypto.dart';
import 'package:image/image.dart' as img;
import 'package:path/path.dart' as p;

const int kMaxCoverBytes = 32 * 1024 * 1024;

String? _detectImageExtensionFromBytes(List<int> raw) {
  if (_isGifBytes(raw)) return '.gif';
  if (raw.length >= 8 &&
      raw[0] == 0x89 &&
      raw[1] == 0x50 &&
      raw[2] == 0x4E &&
      raw[3] == 0x47 &&
      raw[4] == 0x0D &&
      raw[5] == 0x0A &&
      raw[6] == 0x1A &&
      raw[7] == 0x0A) {
    return '.png';
  }
  if (raw.length >= 3 && raw[0] == 0xFF && raw[1] == 0xD8 && raw[2] == 0xFF) {
    return '.jpg';
  }
  if (raw.length >= 12 &&
      raw[0] == 0x52 &&
      raw[1] == 0x49 &&
      raw[2] == 0x46 &&
      raw[3] == 0x46 &&
      raw[8] == 0x57 &&
      raw[9] == 0x45 &&
      raw[10] == 0x42 &&
      raw[11] == 0x50) {
    return '.webp';
  }
  if (raw.length >= 2 && raw[0] == 0x42 && raw[1] == 0x4D) {
    return '.bmp';
  }
  return null;
}

/// Decodes a `data:image/...;base64,...` URI (e.g., dragged from Google Images
/// in a browser) into a temporary local image/GIF file.
Future<String> materializeDataImageUriToTemp(String dataUri) async {
  final trimmed = dataUri.trim();
  final marker = trimmed.indexOf(';base64,');
  if (!trimmed.startsWith('data:image/') || marker < 0) {
    throw const FormatException('Invalid data image URI.');
  }
  final encoded = trimmed
      .substring(marker + ';base64,'.length)
      .replaceAll(RegExp(r'\s+'), '');
  if (encoded.isEmpty) {
    throw const FormatException('Empty base64 image payload.');
  }
  final bytes = base64Decode(encoded);
  if (bytes.isEmpty || bytes.length > kMaxCoverBytes) {
    throw const FormatException('Invalid image payload size.');
  }
  final ext = _detectImageExtensionFromBytes(bytes);
  if (ext == null) {
    throw const FormatException('Unsupported data image format.');
  }
  final digest = sha256.convert(bytes).toString().substring(0, 16);
  final dir = Directory(p.join(Directory.systemTemp.path, 'sona_drop_cache'));
  await dir.create(recursive: true);
  final out = File(p.join(dir.path, 'cover-$digest$ext'));
  await out.writeAsBytes(bytes, flush: true);
  return out.path;
}

/// Downloads an `https://` image or animated GIF dropped from a browser/app
/// into a temporary local file after verifying size and magic bytes.
Future<String> downloadDroppedCoverToTemp(String rawUrl) async {
  final uri = Uri.tryParse(rawUrl.trim());
  if (uri == null || !uri.isScheme('https') || uri.host.isEmpty) {
    throw const FormatException('Only https:// image URLs are supported.');
  }
  final client = HttpClient()..connectionTimeout = const Duration(seconds: 12);
  try {
    final request = await client
        .getUrl(uri)
        .timeout(const Duration(seconds: 12));
    request.headers.set(
      HttpHeaders.acceptHeader,
      'image/gif,image/webp,image/png,image/jpeg,image/*;q=0.9,*/*;q=0.1',
    );
    final response = await request.close().timeout(const Duration(seconds: 15));
    if (response.statusCode < 200 || response.statusCode >= 300) {
      throw const FormatException('Cover image download failed.');
    }
    if (response.contentLength > kMaxCoverBytes) {
      throw const FormatException('Cover image exceeds size limit.');
    }
    final builder = BytesBuilder(copy: false);
    var total = 0;
    await for (final chunk in response.timeout(const Duration(seconds: 15))) {
      total += chunk.length;
      if (total > kMaxCoverBytes) {
        throw const FormatException('Cover image exceeds size limit.');
      }
      builder.add(chunk);
    }
    final bytes = builder.takeBytes();
    final ext = _detectImageExtensionFromBytes(bytes);
    if (ext == null) {
      throw const FormatException('Dropped URL did not return an image.');
    }
    final digest = sha256.convert(bytes).toString().substring(0, 16);
    final dir = Directory(p.join(Directory.systemTemp.path, 'sona_drop_cache'));
    await dir.create(recursive: true);
    final out = File(p.join(dir.path, 'cover-$digest$ext'));
    await out.writeAsBytes(bytes, flush: true);
    return out.path;
  } finally {
    client.close(force: true);
  }
}

final class PlaylistCoverStore {
  PlaylistCoverStore(String account, String id, {String? root})
    : folder = p.join(
        root ??
            Platform.environment['LOCALAPPDATA'] ??
            Directory.systemTemp.path,
        'luna_musica',
        'playlist_covers',
        account,
      ),
      stem = sha256.convert(utf8.encode(id)).toString();

  final String folder;
  final String stem;

  Future<String> importFile(String uri) {
    final path = File.fromUri(Uri.parse(uri)).path;
    return Isolate.run(() => _storeCover(path, folder, stem));
  }

  Future<void> discard(String previous) async {
    final old = File.fromUri(Uri.parse(previous));
    if (p.equals(old.parent.path, folder) &&
        p.basename(old.path).startsWith('$stem-')) {
      try {
        await old.delete();
      } on FileSystemException {
        /* Already removed or in use. */
      }
    }
  }
}

bool _isGifBytes(List<int> raw) {
  if (raw.length < 6) return false;
  return raw[0] == 0x47 && // G
      raw[1] == 0x49 && // I
      raw[2] == 0x46 && // F
      raw[3] == 0x38 && // 8
      (raw[4] == 0x37 || raw[4] == 0x39) && // 7 or 9
      raw[5] == 0x61; // a
}

bool _hasValidGifStructure(List<int> raw) {
  if (!_isGifBytes(raw) || raw.length < 14) return false;
  final width = raw[6] | (raw[7] << 8);
  final height = raw[8] | (raw[9] << 8);
  if (width <= 0 || height <= 0) return false;
  // Require GIF trailer byte (0x3B) near the end of the file.
  for (var i = raw.length - 1; i >= 13 && i >= raw.length - 16; i--) {
    if (raw[i] == 0x3B) return true;
  }
  return false;
}

// Keep a private local copy so moving the original image/GIF cannot break playlists.
Future<String> _storeCover(String path, String folder, String stem) async {
  final source = File(path);
  if (await source.length() > kMaxCoverBytes) throw const FormatException();
  final rawBytes = await source.readAsBytes();

  // Preserve animated GIFs losslessly so frame timing and transparency stay intact.
  if (_isGifBytes(rawBytes)) {
    var validGif = false;
    try {
      final decodedGif = img.decodeGif(rawBytes);
      validGif =
          decodedGif != null && decodedGif.width > 0 && decodedGif.height > 0;
    } catch (_) {
      validGif = _hasValidGifStructure(rawBytes);
    }
    if (!validGif) {
      throw const FormatException();
    }
    final digest = sha256.convert(rawBytes);
    await Directory(folder).create(recursive: true);
    final target = File(p.join(folder, '$stem-$digest.gif'));
    await target.writeAsBytes(rawBytes, flush: true);
    return target.uri.toString();
  }

  final decoded = img.decodeImage(rawBytes, frame: 0);
  if (decoded == null) throw const FormatException();
  final image = img.bakeOrientation(decoded);
  final edge = (image.width < image.height ? image.width : image.height).clamp(
    1,
    800,
  );
  final square = img.copyResizeCropSquare(
    image,
    size: edge,
    interpolation: img.Interpolation.linear,
  );
  final bytes = img.encodeJpg(square, quality: 92);
  final digest = sha256.convert(bytes);
  await Directory(folder).create(recursive: true);
  final target = File(p.join(folder, '$stem-$digest.jpg'));
  await target.writeAsBytes(bytes, flush: true);
  return target.uri.toString();
}
