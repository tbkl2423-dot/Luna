/// Rounded cover-art widget with graceful offline/error placeholder and
/// flash-free crossfade transitions when switching active tracks.
///
/// Ownership: `lib/ui/widgets/`. NEVER imports `lib/core/`.
library;

import 'dart:async';
import 'dart:io';

import 'package:material_ui/material_ui.dart';
import 'package:ytmusic_client/ui/theme/app_theme.dart';
import 'package:ytmusic_client/ui/theme/sona_icons.dart';

final class TrackArtwork extends StatefulWidget {
  const TrackArtwork({
    super.key,
    required this.url,
    required this.size,
    this.width,
    this.height,
    this.borderRadius = 8,
    this.fallbackIcon = SonaIcons.musicNote,
    this.glowColor,
    this.showBorder = true,
    this.keepPreviousOnChange,
    @visibleForTesting this.imageProviderOverride,
  });

  final String? url;
  final double size;
  final double? width;
  final double? height;
  final double borderRadius;
  final IconData fallbackIcon;
  final Color? glowColor;
  final bool showBorder;

  /// When `true`, keeps the previous track's decoded cover visible while the
  /// next track's image loads (and across fallback retries) so track changes
  /// never flash a dark placeholder box. Defaults to `true` for large covers
  /// (`>= 160px`) and `false` for compact scrolling list tiles.
  final bool? keepPreviousOnChange;

  /// Optional test hook allowing widget tests to supply deterministic
  /// `ImageProvider`s without hitting live HTTP.
  final ImageProvider<Object> Function(String url)? imageProviderOverride;

  static final _googleSize = RegExp(r'=(?:w(\d+)-h(\d+)|s(\d+))(?=-|$)');
  static final _youtubeThumb = RegExp(
    r'^/vi(?:_webp)?/([A-Za-z0-9_-]{11})/(?:default|mqdefault|hqdefault|sddefault|hq720|maxresdefault)\.(?:jpg|webp)$',
  );

  /// Builds an [ImageProvider] for a resolved artwork candidate URL (`file:` or `https:`).
  static ImageProvider<Object> providerForUrl(String imageUrl) {
    if (imageUrl.startsWith('file:')) {
      return FileImage(File.fromUri(Uri.parse(imageUrl)));
    }
    return NetworkImage(imageUrl);
  }

  /// Prefer larger CDN variants for artwork. The original signed thumbnail
  /// remains available when the upload has no high-resolution still.
  static List<String> imageCandidates(String url, double edge) {
    final uri = Uri.tryParse(url);
    if (edge < 160 && uri != null && uri.scheme == 'https') {
      if (uri.host.endsWith('.googleusercontent.com') ||
          uri.host.endsWith('.ggpht.com')) {
        final match = _googleSize.firstMatch(uri.path);
        if (match != null) {
          final size = int.parse(match[1] ?? match[3]!);
          final target = edge <= 80 ? 192 : 320;
          if (size > target && (match[2] == null || match[1] == match[2])) {
            final dims = match[3] == null ? '=w$target-h$target' : '=s$target';
            return [
              uri
                  .replace(
                    path: uri.path.replaceRange(match.start, match.end, dims),
                  )
                  .toString(),
              url,
            ];
          }
        }
      }
      if (uri.host.endsWith('.ytimg.com') &&
          _youtubeThumb.hasMatch(uri.path) &&
          (uri.path.contains('maxresdefault') ||
              uri.path.contains('sddefault'))) {
        final id = _youtubeThumb.firstMatch(uri.path)![1];
        return ['https://i.ytimg.com/vi/$id/hqdefault.jpg', url];
      }
    }
    if (edge < 160 || uri == null || !uri.isScheme('https')) {
      return [url];
    }
    final host = uri.host;
    if (host.endsWith('.googleusercontent.com') ||
        host.endsWith('.ggpht.com')) {
      final match = _googleSize.firstMatch(uri.path);
      if (match == null) return [url];
      final width = int.tryParse(match[1] ?? match[3]!) ?? 0;
      final height = int.tryParse(match[2] ?? match[3]!) ?? 0;
      if (width <= 0 || height <= 0) return [url];
      final longSide = width > height ? width : height;
      final variants = <String>[];
      for (final size in [if (edge >= 320) 1080, 640]) {
        if (longSide >= size) continue;
        final dimensions = match[3] == null
            ? '=w${(width * size / longSide).round()}-h${(height * size / longSide).round()}'
            : '=s$size';
        variants.add(
          uri
              .replace(
                path: uri.path.replaceRange(match.start, match.end, dimensions),
              )
              .toString(),
        );
      }
      return [...variants, url];
    }
    if (host == 'img.youtube.com' ||
        host == 'ytimg.com' ||
        host.endsWith('.ytimg.com')) {
      final videoId = _youtubeThumb.firstMatch(uri.path)?[1];
      if (videoId != null) {
        final base = 'https://i.ytimg.com/vi/$videoId';
        return <String>{
          if (edge >= 320 ||
              uri.path.contains('maxresdefault') ||
              uri.path.contains('hq720'))
            '$base/maxresdefault.jpg',
          if (uri.path.contains('hq720')) url,
          '$base/sddefault.jpg',
          '$base/hqdefault.jpg',
          url,
        }.toList();
      }
    }
    return [url];
  }

  @override
  State<TrackArtwork> createState() => _TrackArtworkState();
}

final class _TrackArtworkState extends State<TrackArtwork>
    with SingleTickerProviderStateMixin {
  late final AnimationController _fadeController;
  late final CurvedAnimation _fadeCurve;

  List<String> _candidates = const [];
  int _candidateIndex = 0;
  String? _lastCleanUrl;
  int? _lastDecodeWidth;
  ImageStream? _activeStream;
  ImageStreamListener? _activeListener;
  ImageInfo? _currentInfo;
  ImageInfo? _previousInfo;
  int _resolveGeneration = 0;
  bool _inLifecycleSync = false;
  bool _hasResolvedForCurrentUrl = false;

  static bool _isGifUrl(String url) {
    final uri = Uri.tryParse(url);
    final path = (uri?.path ?? url).toLowerCase();
    return path.endsWith('.gif');
  }

  double get _w => widget.width ?? widget.size;
  double get _h => widget.height ?? widget.size;
  bool get _isLargeCover => _w >= 160 || _h >= 160;
  bool get _keepPrevious => widget.keepPreviousOnChange ?? _isLargeCover;

  @override
  void initState() {
    super.initState();
    _fadeController = AnimationController(
      vsync: this,
      duration: const Duration(milliseconds: 180),
      value: 1.0,
    );
    _fadeCurve = CurvedAnimation(
      parent: _fadeController,
      curve: Curves.easeOutCubic,
    );
    _fadeController.addStatusListener(_handleFadeStatus);
  }

  void _handleFadeStatus(AnimationStatus status) {
    if (status == AnimationStatus.completed && _previousInfo != null) {
      final stale = _previousInfo;
      _previousInfo = null;
      if (mounted) {
        setState(() {});
      }
      _disposeImageInfoSafely(stale);
    }
  }

  void _disposeImageInfoSafely(ImageInfo? info) {
    if (info == null) return;
    WidgetsBinding.instance.addPostFrameCallback((_) {
      info.dispose();
    });
  }

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    _inLifecycleSync = true;
    try {
      _syncImageIfNeeded();
    } finally {
      _inLifecycleSync = false;
    }
  }

  @override
  void didUpdateWidget(covariant TrackArtwork oldWidget) {
    super.didUpdateWidget(oldWidget);
    _inLifecycleSync = true;
    try {
      _syncImageIfNeeded(
        force: oldWidget.imageProviderOverride != widget.imageProviderOverride,
      );
    } finally {
      _inLifecycleSync = false;
    }
  }

  @override
  void dispose() {
    _resolveGeneration++;
    _detachStream();
    _fadeController.removeStatusListener(_handleFadeStatus);
    _fadeCurve.dispose();
    _fadeController.dispose();
    _currentInfo?.dispose();
    _currentInfo = null;
    _previousInfo?.dispose();
    _previousInfo = null;
    super.dispose();
  }

  int? _computeDecodeWidth(BuildContext context) {
    if (_isLargeCover) return null;
    final dpr = MediaQuery.devicePixelRatioOf(context).clamp(1.0, 4.0);
    final requested = (_w * dpr).round().clamp((_w * 2).round(), 640);
    return const [
      128,
      192,
      320,
      480,
      640,
    ].firstWhere((bucket) => bucket >= requested);
  }

  static bool _listEquals(List<String> a, List<String> b) {
    if (identical(a, b)) return true;
    if (a.length != b.length) return false;
    for (var i = 0; i < a.length; i++) {
      if (a[i] != b[i]) return false;
    }
    return true;
  }

  void _syncImageIfNeeded({bool force = false}) {
    final cleanUrl = widget.url?.trim();
    final hasUrl = cleanUrl != null && cleanUrl.isNotEmpty;
    final decodeWidth = _computeDecodeWidth(context);
    final edge = _w > _h ? _w : _h;
    final candidates = hasUrl
        ? TrackArtwork.imageCandidates(cleanUrl, edge)
        : const <String>[];

    if (!force &&
        cleanUrl == _lastCleanUrl &&
        decodeWidth == _lastDecodeWidth &&
        _listEquals(candidates, _candidates)) {
      return;
    }

    _lastCleanUrl = cleanUrl;
    _lastDecodeWidth = decodeWidth;
    _candidates = candidates;
    _candidateIndex = 0;
    _hasResolvedForCurrentUrl = false;
    _resolveGeneration++;
    _detachStream();

    if (candidates.isEmpty) {
      _clearDisplayedImages();
      return;
    }

    if (!_keepPrevious) {
      _clearDisplayedImages();
    }

    _resolveCurrentCandidate();
  }

  void _clearDisplayedImages() {
    final oldCurr = _currentInfo;
    final oldPrev = _previousInfo;
    _currentInfo = null;
    _previousInfo = null;
    _fadeController.value = 1.0;
    _disposeImageInfoSafely(oldCurr);
    _disposeImageInfoSafely(oldPrev);
  }

  void _detachStream() {
    if (_activeStream != null && _activeListener != null) {
      _activeStream!.removeListener(_activeListener!);
    }
    _activeStream = null;
    _activeListener = null;
  }

  void _resolveCurrentCandidate() {
    if (!mounted) return;
    if (_candidateIndex >= _candidates.length) {
      _detachStream();
      if (_currentInfo != null || _previousInfo != null) {
        _clearDisplayedImages();
        if (!_inLifecycleSync && mounted) {
          setState(() {});
        }
      }
      return;
    }

    final url = _candidates[_candidateIndex];
    final baseProvider = widget.imageProviderOverride != null
        ? widget.imageProviderOverride!(url)
        : TrackArtwork.providerForUrl(url);
    // Avoid resizing animated GIFs per frame so native multi-frame playback stays smooth.
    final effectiveProvider = _isGifUrl(url)
        ? baseProvider
        : ResizeImage.resizeIfNeeded(_lastDecodeWidth, null, baseProvider);

    final gen = _resolveGeneration;
    final config = createLocalImageConfiguration(context, size: Size(_w, _h));
    final stream = effectiveProvider.resolve(config);
    final listener = ImageStreamListener(
      (ImageInfo info, bool synchronousCall) {
        if (!mounted || gen != _resolveGeneration) return;
        final disableAnim = MediaQuery.disableAnimationsOf(context);
        final cloned = info.clone();
        final hadCurrent = _currentInfo != null;
        final isFirstFrameForUrl = !_hasResolvedForCurrentUrl;
        _hasResolvedForCurrentUrl = true;
        final oldPrev = _previousInfo;

        if (hadCurrent && isFirstFrameForUrl && _keepPrevious && !disableAnim) {
          _previousInfo = _currentInfo;
          _currentInfo = cloned;
          _disposeImageInfoSafely(oldPrev);
          _fadeController.forward(from: 0.0);
        } else {
          final oldCurr = _currentInfo;
          _previousInfo = null;
          _currentInfo = cloned;
          _fadeController.value = 1.0;
          _disposeImageInfoSafely(oldPrev);
          _disposeImageInfoSafely(oldCurr);
        }

        if (!synchronousCall && !_inLifecycleSync && mounted) {
          setState(() {});
        }
      },
      onError: (Object error, StackTrace? stackTrace) {
        if (!mounted || gen != _resolveGeneration) return;
        _detachStream();
        _candidateIndex++;
        scheduleMicrotask(() {
          if (!mounted || gen != _resolveGeneration) return;
          _resolveCurrentCandidate();
        });
      },
    );

    _activeStream = stream;
    _activeListener = listener;
    stream.addListener(listener);
  }

  @override
  Widget build(BuildContext context) {
    final w = _w;
    final h = _h;
    final filterQuality = _isLargeCover
        ? FilterQuality.high
        : FilterQuality.medium;

    Widget content;
    final current = _currentInfo;
    final previous = _previousInfo;
    if (current == null) {
      content = _PlaceholderArt(size: h, icon: widget.fallbackIcon);
    } else if (previous == null) {
      content = RawImage(
        image: current.image,
        scale: current.scale,
        width: w,
        height: h,
        fit: BoxFit.cover,
        filterQuality: filterQuality,
      );
    } else {
      content = Stack(
        fit: StackFit.expand,
        children: [
          RawImage(
            image: previous.image,
            scale: previous.scale,
            width: w,
            height: h,
            fit: BoxFit.cover,
            filterQuality: filterQuality,
          ),
          FadeTransition(
            opacity: _fadeCurve,
            child: RawImage(
              image: current.image,
              scale: current.scale,
              width: w,
              height: h,
              fit: BoxFit.cover,
              filterQuality: filterQuality,
            ),
          ),
        ],
      );
    }

    return Container(
      width: w,
      height: h,
      decoration: BoxDecoration(
        color: AppColors.card,
        borderRadius: BorderRadius.circular(widget.borderRadius),
        border: widget.showBorder
            ? Border.all(color: AppColors.border, width: 1)
            : null,
        boxShadow: widget.glowColor == null
            ? null
            : [
                BoxShadow(
                  color: widget.glowColor!.withValues(alpha: 0.30),
                  blurRadius: 42,
                  spreadRadius: -6,
                  offset: const Offset(0, 18),
                ),
              ],
      ),
      clipBehavior: Clip.antiAlias,
      child: content,
    );
  }
}

final class _PlaceholderArt extends StatelessWidget {
  const _PlaceholderArt({required this.size, required this.icon});

  final double size;
  final IconData icon;

  @override
  Widget build(BuildContext context) {
    final iconSize = (size * 0.38).clamp(16.0, 64.0);
    return ColoredBox(
      color: AppColors.card,
      child: Center(
        child: Icon(icon, size: iconSize, color: AppColors.textDim),
      ),
    );
  }
}
