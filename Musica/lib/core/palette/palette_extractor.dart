/// Pure-Dart image decoder, 48x48 median-cut color quantizer, and WCAG 2.1 contrast math.
///
/// Ownership: `lib/core/palette/`. Zero `dart:ui` or Flutter imports.
library;

import 'dart:math' as math;
import 'dart:typed_data';

import 'package:image/image.dart' as img;
import 'package:ytmusic_client/core/palette/palette_models.dart';

/// Computes WCAG 2.1 contrast ratio (`1.0 .. 21.0`) between two ARGB colors.
double wcagContrastRatio(int argbA, int argbB) {
  final l1 = _relativeLuminance(argbA);
  final l2 = _relativeLuminance(argbB);
  final lighter = math.max(l1, l2);
  final darker = math.min(l1, l2);
  return (lighter + 0.05) / (darker + 0.05);
}

/// Returns a readable foreground ARGB color for [darkSurfaceArgb] guaranteed to meet
/// WCAG AA normal text (`>= 4.5:1`).
int ensureAccessibleOnDark(int darkSurfaceArgb, {int? preferredTintArgb}) {
  if (preferredTintArgb != null) {
    final (h, s, _) = _rgbToHsl(preferredTintArgb);
    final softTint = _hslToArgb(h, math.min(s, 0.35), 0.94);
    if (wcagContrastRatio(softTint, darkSurfaceArgb) >= 4.5) {
      return softTint;
    }
  }
  const pureWhite = 0xFFFFFFFF;
  if (wcagContrastRatio(pureWhite, darkSurfaceArgb) >= 4.5) {
    return pureWhite;
  }
  const pureInk = 0xFF111114;
  return wcagContrastRatio(pureInk, darkSurfaceArgb) >=
          wcagContrastRatio(pureWhite, darkSurfaceArgb)
      ? pureInk
      : pureWhite;
}

/// Lifts a dark accent ARGB color in HSL lightness until it achieves at least
/// [minContrast] (WCAG 2.1, default `5.5:1`) against [backgroundArgb] while
/// preserving its hue and vividness.
int ensureAccessibleAccentArgb(
  int argb, {
  int backgroundArgb = 0xFF121216,
  double minContrast = 5.5,
}) {
  if (wcagContrastRatio(argb, backgroundArgb) >= minContrast) {
    return argb;
  }
  final (h, rawS, rawL) = _rgbToHsl(argb);
  final s = rawS > 0.12 ? rawS.clamp(0.42, 0.86) : rawS;
  var low = rawL.clamp(0.0, 0.94);
  var high = 0.94;
  var best = _hslToArgb(h, s, high);
  for (var i = 0; i < 16; i++) {
    final mid = (low + high) * 0.5;
    final candidate = _hslToArgb(h, s, mid);
    if (wcagContrastRatio(candidate, backgroundArgb) >= minContrast) {
      best = candidate;
      high = mid;
    } else {
      low = mid;
    }
  }
  return best;
}

/// Decodes [bytes] in pure Dart, downsamples to at most `48x48`, runs deterministic
/// 3D RGB median-cut quantization, and returns [TrackPalette].
///
/// Returns [TrackPalette.fallback] cleanly when bytes cannot be decoded or hold
/// no opaque pixels.
TrackPalette extractFromImageBytes(
  Uint8List bytes, {
  String? sourceUrl,
  int? extractedAtMs,
}) {
  if (bytes.isEmpty) {
    return TrackPalette.fallback.copyWith(sourceUrl: sourceUrl);
  }

  final decoded = img.decodeImage(bytes);
  if (decoded == null || decoded.width <= 0 || decoded.height <= 0) {
    return TrackPalette.fallback.copyWith(sourceUrl: sourceUrl);
  }

  final maxDim = 48;
  final img.Image sampled;
  if (decoded.width > maxDim || decoded.height > maxDim) {
    if (decoded.width >= decoded.height) {
      sampled = img.copyResize(
        decoded,
        width: maxDim,
        interpolation: img.Interpolation.average,
      );
    } else {
      sampled = img.copyResize(
        decoded,
        height: maxDim,
        interpolation: img.Interpolation.average,
      );
    }
  } else {
    sampled = decoded;
  }

  // Bucket into quantized RGB histogram (5 bits/channel) for O(K log K) deterministic median-cut.
  final countsByKey = <int, _ColorSample>{};
  var totalPixels = 0;

  for (final pixel in sampled) {
    final alpha = (pixel.aNormalized * 255).round();
    if (alpha < 128) {
      continue;
    }
    final r = (pixel.rNormalized * 255).round().clamp(0, 255);
    final g = (pixel.gNormalized * 255).round().clamp(0, 255);
    final b = (pixel.bNormalized * 255).round().clamp(0, 255);
    final key = ((r >> 3) << 10) | ((g >> 3) << 5) | (b >> 3);
    final existing = countsByKey[key];
    if (existing == null) {
      countsByKey[key] = _ColorSample(rSum: r, gSum: g, bSum: b, count: 1);
    } else {
      existing.rSum += r;
      existing.gSum += g;
      existing.bSum += b;
      existing.count += 1;
    }
    totalPixels++;
  }

  if (totalPixels == 0 || countsByKey.isEmpty) {
    return TrackPalette.fallback.copyWith(sourceUrl: sourceUrl);
  }

  final samples = countsByKey.entries.toList()
    ..sort((a, b) => a.key.compareTo(b.key));
  final leafNodes = samples
      .map(
        (e) => _RgbNode(
          r: (e.value.rSum / e.value.count).round(),
          g: (e.value.gSum / e.value.count).round(),
          b: (e.value.bSum / e.value.count).round(),
          count: e.value.count,
        ),
      )
      .toList();

  final clusters = _medianCut(leafNodes, maxClusters: 16);
  if (clusters.isEmpty) {
    return TrackPalette.fallback.copyWith(sourceUrl: sourceUrl);
  }

  final filtered = clusters.where((c) {
    final (_, _, l) = _rgbToHsl(c.argb);
    return l >= 0.06 && l <= 0.94;
  }).toList();
  final filteredCount = filtered.fold<int>(0, (sum, c) => sum + c.population);
  final activeClusters =
      (filtered.isNotEmpty && filteredCount * 100 >= totalPixels * 15)
      ? filtered
      : clusters;

  // Sort by population descending (tiebreak by ARGB value for strict determinism).
  activeClusters.sort((a, b) {
    final cmp = b.population.compareTo(a.population);
    return cmp != 0 ? cmp : a.argb.compareTo(b.argb);
  });

  final dominantArgb = activeClusters.first.argb;

  var vibrantCluster = activeClusters.first;
  var bestVibrantScore = -1.0;
  for (final cluster in activeClusters) {
    final (_, s, l) = _rgbToHsl(cluster.argb);
    if (l < 0.14 || l > 0.86) {
      continue;
    }
    final satScore =
        s * (0.4 + 0.6 * math.sqrt(cluster.population / totalPixels));
    if (satScore > bestVibrantScore) {
      bestVibrantScore = satScore;
      vibrantCluster = cluster;
    }
  }
  final vibrantArgb = vibrantCluster.argb;

  var mutedCluster = activeClusters.first;
  var bestMutedScore = -1.0;
  for (final cluster in activeClusters) {
    final (_, s, l) = _rgbToHsl(cluster.argb);
    if (l < 0.15 || l > 0.82) {
      continue;
    }
    final mutedWeight =
        (1.0 - (s - 0.30).abs()) * math.sqrt(cluster.population / totalPixels);
    if (mutedWeight > bestMutedScore) {
      bestMutedScore = mutedWeight;
      mutedCluster = cluster;
    }
  }
  final mutedArgb = mutedCluster.argb;

  // Derive accessible dark surface and accent colors.
  final (domH, domS, domL) = _rgbToHsl(dominantArgb);
  final darkSurfaceArgb = _hslToArgb(
    domH,
    math.min(domS, 0.35),
    domL.clamp(0.08, 0.14),
  );

  final (vibH, vibS, _) = _rgbToHsl(vibrantArgb);
  final rawLightAccentArgb = _hslToArgb(
    vibH,
    vibS > 0.12 ? math.max(vibS, 0.50).clamp(0.0, 0.88) : vibS,
    0.72,
  );
  final lightAccentArgb = ensureAccessibleAccentArgb(
    rawLightAccentArgb,
    backgroundArgb: 0xFF121216,
    minContrast: 5.5,
  );

  final onDarkSurfaceArgb = ensureAccessibleOnDark(
    darkSurfaceArgb,
    preferredTintArgb: lightAccentArgb,
  );
  final contrastRatio = wcagContrastRatio(onDarkSurfaceArgb, darkSurfaceArgb);

  return TrackPalette(
    dominantArgb: dominantArgb,
    vibrantArgb: vibrantArgb,
    mutedArgb: mutedArgb,
    darkSurfaceArgb: darkSurfaceArgb,
    lightAccentArgb: lightAccentArgb,
    onDarkSurfaceArgb: onDarkSurfaceArgb,
    onDarkContrastRatio: double.parse(contrastRatio.toStringAsFixed(2)),
    sourceUrl: sourceUrl,
    fromCache: false,
    isFallback: false,
    extractedAtMs: extractedAtMs,
  );
}

/// Builds a complete WCAG-verified [TrackPalette] from a single fixed ARGB seed
/// color for user-selected static themes.
TrackPalette buildPaletteFromSeedArgb(int seedArgb, {String? sourceUrl}) {
  final (h, s, l) = _rgbToHsl(seedArgb);
  final isNeutral = s < 0.08;

  final dominantArgb = isNeutral
      ? _hslToArgb(h, 0.04, 0.28)
      : _hslToArgb(h, s.clamp(0.45, 0.85), l.clamp(0.36, 0.54));
  final vibrantArgb = isNeutral
      ? _hslToArgb(h, 0.05, 0.72)
      : _hslToArgb(h, s.clamp(0.55, 0.92), l.clamp(0.48, 0.62));
  final mutedArgb = isNeutral
      ? _hslToArgb(h, 0.04, 0.44)
      : _hslToArgb(h, math.min(s, 0.42), 0.42);
  final darkSurfaceArgb = isNeutral
      ? 0xFF141418
      : _hslToArgb(h, math.min(s, 0.38), 0.11);

  final rawLightAccentArgb = isNeutral
      ? seedArgb
      : _hslToArgb(h, math.max(s, 0.56).clamp(0.0, 0.90), 0.72);
  final lightAccentArgb = ensureAccessibleAccentArgb(
    rawLightAccentArgb,
    backgroundArgb: 0xFF121216,
    minContrast: 5.5,
  );
  final onDarkSurfaceArgb = ensureAccessibleOnDark(
    darkSurfaceArgb,
    preferredTintArgb: lightAccentArgb,
  );
  final contrastRatio = wcagContrastRatio(onDarkSurfaceArgb, darkSurfaceArgb);

  return TrackPalette(
    dominantArgb: dominantArgb,
    vibrantArgb: vibrantArgb,
    mutedArgb: mutedArgb,
    darkSurfaceArgb: darkSurfaceArgb,
    lightAccentArgb: lightAccentArgb,
    onDarkSurfaceArgb: onDarkSurfaceArgb,
    onDarkContrastRatio: double.parse(contrastRatio.toStringAsFixed(2)),
    sourceUrl: sourceUrl,
    fromCache: true,
    isFallback: false,
  );
}

final class _ColorSample {
  _ColorSample({
    required this.rSum,
    required this.gSum,
    required this.bSum,
    required this.count,
  });

  int rSum;
  int gSum;
  int bSum;
  int count;
}

final class _RgbNode {
  const _RgbNode({
    required this.r,
    required this.g,
    required this.b,
    required this.count,
  });

  final int r;
  final int g;
  final int b;
  final int count;
}

final class _PaletteCluster {
  const _PaletteCluster({required this.argb, required this.population});

  final int argb;
  final int population;
}

final class _ColorBox {
  _ColorBox(this.nodes) {
    _recomputeBounds();
  }

  final List<_RgbNode> nodes;
  late int _minR, _maxR, _minG, _maxG, _minB, _maxB;
  late int _population;

  int get population => _population;
  int get volume =>
      math.max<int>(1, _maxR - _minR + 1) *
      math.max<int>(1, _maxG - _minG + 1) *
      math.max<int>(1, _maxB - _minB + 1);

  bool get canSplit => nodes.length > 1;

  void _recomputeBounds() {
    var minR = 255, maxR = 0;
    var minG = 255, maxG = 0;
    var minB = 255, maxB = 0;
    var pop = 0;
    for (final n in nodes) {
      if (n.r < minR) minR = n.r;
      if (n.r > maxR) maxR = n.r;
      if (n.g < minG) minG = n.g;
      if (n.g > maxG) maxG = n.g;
      if (n.b < minB) minB = n.b;
      if (n.b > maxB) maxB = n.b;
      pop += n.count;
    }
    _minR = minR;
    _maxR = maxR;
    _minG = minG;
    _maxG = maxG;
    _minB = minB;
    _maxB = maxB;
    _population = pop;
  }

  (_ColorBox, _ColorBox)? split() {
    if (!canSplit) {
      return null;
    }
    final rRange = _maxR - _minR;
    final gRange = _maxG - _minG;
    final bRange = _maxB - _minB;

    final sorted = List<_RgbNode>.of(nodes);
    if (rRange >= gRange && rRange >= bRange) {
      sorted.sort((a, b) => a.r.compareTo(b.r));
    } else if (gRange >= bRange) {
      sorted.sort((a, b) => a.g.compareTo(b.g));
    } else {
      sorted.sort((a, b) => a.b.compareTo(b.b));
    }

    var halfPop = _population / 2.0;
    var running = 0;
    var splitIndex = 1;
    for (var i = 0; i < sorted.length - 1; i++) {
      running += sorted[i].count;
      splitIndex = i + 1;
      if (running >= halfPop) {
        break;
      }
    }

    return (
      _ColorBox(sorted.sublist(0, splitIndex)),
      _ColorBox(sorted.sublist(splitIndex)),
    );
  }

  _PaletteCluster averageCluster() {
    var rSum = 0;
    var gSum = 0;
    var bSum = 0;
    for (final n in nodes) {
      rSum += n.r * n.count;
      gSum += n.g * n.count;
      bSum += n.b * n.count;
    }
    final denom = math.max(1, _population);
    final r = (rSum / denom).round().clamp(0, 255);
    final g = (gSum / denom).round().clamp(0, 255);
    final b = (bSum / denom).round().clamp(0, 255);
    final argb = (0xFF << 24) | (r << 16) | (g << 8) | b;
    return _PaletteCluster(argb: argb, population: _population);
  }
}

List<_PaletteCluster> _medianCut(List<_RgbNode> nodes, {int maxClusters = 16}) {
  if (nodes.isEmpty) {
    return const [];
  }
  final boxes = <_ColorBox>[_ColorBox(nodes)];
  while (boxes.length < maxClusters) {
    _ColorBox? candidate;
    var candidateIdx = -1;
    var bestMetric = -1;

    for (var i = 0; i < boxes.length; i++) {
      final box = boxes[i];
      if (!box.canSplit) continue;
      final metric = box.population * box.volume;
      if (metric > bestMetric) {
        bestMetric = metric;
        candidate = box;
        candidateIdx = i;
      }
    }

    if (candidate == null || candidateIdx < 0) {
      break;
    }
    final split = candidate.split();
    if (split == null) {
      break;
    }
    boxes.removeAt(candidateIdx);
    boxes.add(split.$1);
    boxes.add(split.$2);
  }

  return boxes.map((b) => b.averageCluster()).toList();
}

double _relativeLuminance(int argb) {
  final r = _linearizeChannel(((argb >> 16) & 0xFF) / 255.0);
  final g = _linearizeChannel(((argb >> 8) & 0xFF) / 255.0);
  final b = _linearizeChannel((argb & 0xFF) / 255.0);
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

double _linearizeChannel(double c) {
  return c <= 0.03928
      ? (c / 12.92)
      : math.pow((c + 0.055) / 1.055, 2.4).toDouble();
}

(double h, double s, double l) _rgbToHsl(int argb) {
  final r = ((argb >> 16) & 0xFF) / 255.0;
  final g = ((argb >> 8) & 0xFF) / 255.0;
  final b = (argb & 0xFF) / 255.0;

  final maxC = math.max(r, math.max(g, b));
  final minC = math.min(r, math.min(g, b));
  final l = (maxC + minC) / 2.0;

  if (maxC == minC) {
    return (0.0, 0.0, l);
  }

  final d = maxC - minC;
  final s = l > 0.5 ? d / (2.0 - maxC - minC) : d / (maxC + minC);
  double h;
  if (maxC == r) {
    h = (g - b) / d + (g < b ? 6.0 : 0.0);
  } else if (maxC == g) {
    h = (b - r) / d + 2.0;
  } else {
    h = (r - g) / d + 4.0;
  }
  h /= 6.0;
  return (h, s, l);
}

int _hslToArgb(double h, double s, double l) {
  final hh = (h % 1.0 + 1.0) % 1.0;
  final ss = s.clamp(0.0, 1.0);
  final ll = l.clamp(0.0, 1.0);

  double r, g, b;
  if (ss == 0.0) {
    r = g = b = ll;
  } else {
    final q = ll < 0.5 ? ll * (1.0 + ss) : ll + ss - ll * ss;
    final p = 2.0 * ll - q;
    r = _hue2rgb(p, q, hh + 1.0 / 3.0);
    g = _hue2rgb(p, q, hh);
    b = _hue2rgb(p, q, hh - 1.0 / 3.0);
  }

  final ri = (r * 255.0).round().clamp(0, 255);
  final gi = (g * 255.0).round().clamp(0, 255);
  final bi = (b * 255.0).round().clamp(0, 255);
  return (0xFF << 24) | (ri << 16) | (gi << 8) | bi;
}

double _hue2rgb(double p, double q, double t) {
  var tt = t;
  if (tt < 0.0) tt += 1.0;
  if (tt > 1.0) tt -= 1.0;
  if (tt < 1.0 / 6.0) return p + (q - p) * 6.0 * tt;
  if (tt < 1.0 / 2.0) return q;
  if (tt < 2.0 / 3.0) return p + (q - p) * (2.0 / 3.0 - tt) * 6.0;
  return p;
}
