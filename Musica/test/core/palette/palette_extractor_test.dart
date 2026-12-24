import 'dart:typed_data';

import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:image/image.dart' as img;
import 'package:ytmusic_client/core/innertube/models/models.dart';
import 'package:ytmusic_client/core/palette/palette_extractor.dart';
import 'package:ytmusic_client/core/palette/palette_service.dart';
import 'package:ytmusic_client/core/storage/app_database.dart';
import 'package:ytmusic_client/core/storage/palette_cache_dao.dart';

Uint8List _encodeTwoTonePng({
  required (int r, int g, int b) primary,
  required (int r, int g, int b) accent,
}) {
  final image = img.Image(width: 64, height: 64);
  for (var y = 0; y < 64; y++) {
    for (var x = 0; x < 64; x++) {
      final isAccent = x >= 44 && y >= 44;
      final c = isAccent ? accent : primary;
      image.setPixelRgba(x, y, c.$1, c.$2, c.$3, 255);
    }
  }
  return Uint8List.fromList(img.encodePng(image));
}

void main() {
  group('Pure-Dart PaletteExtractor & PaletteService', () {
    test('deterministically extracts dominant/vibrant colors and guarantees WCAG >= 4.5 contrast', () {
      final crimsonBytes = _encodeTwoTonePng(
        primary: (190, 28, 45),
        accent: (245, 195, 40),
      );

      final p1 = extractFromImageBytes(
        crimsonBytes,
        sourceUrl: 'https://example.com/art1.png',
      );
      final p2 = extractFromImageBytes(
        crimsonBytes,
        sourceUrl: 'https://example.com/art1.png',
      );

      expect(p1, p2);
      expect(p1.isFallback, isFalse);
      expect(p1.fromCache, isFalse);

      // Dominant red channel > green & blue.
      final domR = (p1.dominantArgb >> 16) & 0xFF;
      final domG = (p1.dominantArgb >> 8) & 0xFF;
      final domB = p1.dominantArgb & 0xFF;
      expect(domR, greaterThan(domG));
      expect(domR, greaterThan(domB));

      // Guaranteed WCAG AA contrast on darkSurface.
      final ratio = wcagContrastRatio(p1.onDarkSurfaceArgb, p1.darkSurfaceArgb);
      expect(ratio, greaterThanOrEqualTo(4.5));
      expect(p1.onDarkContrastRatio, greaterThanOrEqualTo(4.5));
    });

    test('filters near-black outliers when colorful artwork exists', () {
      final image = img.Image(width: 64, height: 64);
      for (var y = 0; y < 64; y++) {
        for (var x = 0; x < 64; x++) {
          // 50% near-black frame, 50% bright cobalt blue center.
          final isBorder = x < 12 || x >= 52 || y < 12 || y >= 52;
          if (isBorder) {
            image.setPixelRgba(x, y, 4, 4, 4, 255);
          } else {
            image.setPixelRgba(x, y, 30, 120, 235, 255);
          }
        }
      }
      final png = Uint8List.fromList(img.encodePng(image));
      final palette = extractFromImageBytes(png);

      final vibB = palette.vibrantArgb & 0xFF;
      final vibR = (palette.vibrantArgb >> 16) & 0xFF;
      expect(vibB, greaterThan(vibR + 100));
      expect(
        wcagContrastRatio(palette.onDarkSurfaceArgb, palette.darkSurfaceArgb),
        greaterThanOrEqualTo(4.5),
      );
    });

    test('PaletteService caches extracted palette in SQLite palette_cache and serves offline', () async {
      final db = await AppDatabase.openInMemory();
      addTearDown(db.close);
      final dao = PaletteCacheDao(db);

      final bluePng = _encodeTwoTonePng(
        primary: (32, 92, 210),
        accent: (0, 210, 190),
      );
      var fetches = 0;
      final httpClient = MockClient((_) async {
        fetches++;
        return http.Response.bytes(bluePng, 200);
      });

      final service = PaletteService(
        cacheDao: dao,
        httpClient: httpClient,
        useIsolate: false,
      );

      const track = Track(
        videoId: 'vid_pal_1',
        title: 'Blue Track',
        thumbnails: [
          Thumbnail(
            url: 'https://lh3.googleusercontent.com/cover1=w544-h544',
            width: 544,
            height: 544,
          ),
        ],
      );

      final first = await service.getPaletteForTrack(track);
      expect(first.isFallback, isFalse);
      expect(first.fromCache, isFalse);
      expect(fetches, 1);

      // Fresh service instance with an offline failing HTTP client -> hits SQLite cache!
      final offlineService = PaletteService(
        cacheDao: dao,
        httpClient: MockClient((_) async => throw Exception('offline')),
        useIsolate: false,
      );
      final cached = await offlineService.getPaletteForTrack(track);
      expect(cached.fromCache, isTrue);
      expect(cached.dominantArgb, first.dominantArgb);
      expect(cached.onDarkSurfaceArgb, first.onDarkSurfaceArgb);
    });

    test(
      'returns TrackPalette.fallback cleanly on corrupt bytes or HTTP error',
      () async {
        final db = await AppDatabase.openInMemory();
        addTearDown(db.close);
        final service = PaletteService(
          cacheDao: PaletteCacheDao(db),
          httpClient: MockClient((_) async => http.Response('error', 500)),
          useIsolate: false,
        );

        final fromInvalidBytes = extractFromImageBytes(
          Uint8List.fromList([1, 2, 3, 4]),
        );
        expect(fromInvalidBytes.isFallback, isTrue);

        const track = Track(
          videoId: 'vid_pal_err',
          title: 'Err',
          thumbnails: [
            Thumbnail(
              url: 'https://lh3.googleusercontent.com/missing',
              width: 300,
              height: 300,
            ),
          ],
        );
        final fetched = await service.getPaletteForTrack(track);
        expect(fetched.isFallback, isTrue);
        expect(fetched.onDarkContrastRatio, greaterThanOrEqualTo(4.5));
      },
    );
  });
}
