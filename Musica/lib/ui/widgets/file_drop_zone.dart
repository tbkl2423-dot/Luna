import 'dart:async';

import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';

/// Supported image and animated GIF file extensions for local playlist covers.
const Set<String> kSupportedCoverFileExtensions = {
  '.png',
  '.jpg',
  '.jpeg',
  '.jfif',
  '.webp',
  '.gif',
  '.bmp',
  '.ico',
  '.tif',
  '.tiff',
};

/// Returns `true` when [path] ends with a supported local image/GIF extension.
bool isSupportedCoverFilePath(String path) {
  final trimmed = path.trim();
  if (trimmed.isEmpty) return false;
  final uri = Uri.tryParse(trimmed);
  final target = uri != null && uri.isScheme('file') ? uri.path : trimmed;
  final lower = target.toLowerCase();
  final dot = lower.lastIndexOf('.');
  if (dot < 0 || dot >= lower.length - 1) return false;
  return kSupportedCoverFileExtensions.contains(lower.substring(dot));
}

/// Returns `true` when [candidate] is either a supported local image/GIF path
/// or an `https://` URL dropped from a web browser/app.
bool isSupportedCoverDropCandidate(String candidate) {
  final trimmed = candidate.trim();
  if (trimmed.isEmpty) return false;
  if (isSupportedCoverFilePath(trimmed)) return true;
  if (trimmed.startsWith('data:image/') && trimmed.contains(';base64,')) {
    return true;
  }
  final uri = Uri.tryParse(trimmed);
  return uri != null && uri.isScheme('https') && uri.host.isNotEmpty;
}

/// Coordinates native Windows OLE file drag-and-drop events from
/// `ytmusic_client/window` to active [FileDropZone] widgets.
final class NativeFileDropDispatcher {
  NativeFileDropDispatcher._();

  static const MethodChannel _channel = MethodChannel('ytmusic_client/window');
  static final List<_FileDropZoneState> _zones = <_FileDropZoneState>[];
  static bool _handlerInstalled = false;

  static void _ensureHandler() {
    if (_handlerInstalled) return;
    _handlerInstalled = true;
    _channel.setMethodCallHandler(_handleNativeCall);
  }

  static Future<void> _syncEnabled() async {
    try {
      await _channel.invokeMethod<void>(
        'setFileDropEnabled',
        _zones.isNotEmpty,
      );
    } on MissingPluginException {
      // Headless tests or non-Windows platforms without native drop support.
    } on PlatformException {
      // Ignore transient platform channel errors cleanly.
    }
  }

  static void _register(_FileDropZoneState zone) {
    _ensureHandler();
    if (!_zones.contains(zone)) {
      _zones.add(zone);
    }
    unawaited(_syncEnabled());
  }

  static void _unregister(_FileDropZoneState zone) {
    _zones.remove(zone);
    unawaited(_syncEnabled());
  }

  static Future<dynamic> _handleNativeCall(MethodCall call) async {
    switch (call.method) {
      case 'onFileDragEnter':
        final args = call.arguments as Map<Object?, Object?>?;
        final pos = _readOffset(args);
        final paths = _readPaths(args);
        debugDispatchDragEnter(pos, paths);
      case 'onFileDragUpdate':
        final args = call.arguments as Map<Object?, Object?>?;
        debugDispatchDragUpdate(_readOffset(args));
      case 'onFileDragLeave':
        debugDispatchDragLeave();
      case 'onFileDrop':
        final args = call.arguments as Map<Object?, Object?>?;
        final pos = _readOffset(args);
        final paths = _readPaths(args);
        debugDispatchDrop(pos, paths);
    }
  }

  static Offset _readOffset(Map<Object?, Object?>? args) {
    final x = (args?['x'] as num?)?.toDouble() ?? 0.0;
    final y = (args?['y'] as num?)?.toDouble() ?? 0.0;
    return Offset(x, y);
  }

  static List<String> _readPaths(Map<Object?, Object?>? args) {
    final raw = args?['paths'];
    if (raw is! List) return const [];
    return [
      for (final item in raw)
        if (item is String && item.trim().isNotEmpty) item.trim(),
    ];
  }

  @visibleForTesting
  static void debugDispatchDragEnter(
    Offset globalPosition,
    List<String> paths,
  ) {
    for (final zone in List<_FileDropZoneState>.of(_zones)) {
      zone._onDragEnter(globalPosition, paths);
    }
  }

  @visibleForTesting
  static void debugDispatchDragUpdate(Offset globalPosition) {
    for (final zone in List<_FileDropZoneState>.of(_zones)) {
      zone._onDragUpdate(globalPosition);
    }
  }

  @visibleForTesting
  static void debugDispatchDragLeave() {
    for (final zone in List<_FileDropZoneState>.of(_zones)) {
      zone._onDragLeave();
    }
  }

  @visibleForTesting
  static void debugDispatchDrop(Offset globalPosition, List<String> paths) {
    for (final zone in List<_FileDropZoneState>.of(_zones.reversed)) {
      if (zone._onDrop(globalPosition, paths)) {
        break;
      }
    }
  }
}

/// Receives native OS image/GIF file drops within its rendered bounds
/// (or anywhere in the window when [acceptWindowDrop] is `true`, e.g. modal dialogs).
final class FileDropZone extends StatefulWidget {
  const FileDropZone({
    super.key,
    required this.onFileDropped,
    this.onUnsupportedFile,
    this.acceptWindowDrop = false,
    required this.builder,
  });

  final ValueChanged<String> onFileDropped;
  final VoidCallback? onUnsupportedFile;
  final bool acceptWindowDrop;
  final Widget Function(BuildContext context, bool isDragHovering) builder;

  @override
  State<FileDropZone> createState() => _FileDropZoneState();
}

final class _FileDropZoneState extends State<FileDropZone> {
  bool _hovering = false;
  bool _dragHasSupportedFile = false;

  @override
  void initState() {
    super.initState();
    NativeFileDropDispatcher._register(this);
  }

  @override
  void dispose() {
    NativeFileDropDispatcher._unregister(this);
    super.dispose();
  }

  bool _containsGlobalPoint(Offset globalPosition) {
    if (!mounted) return false;
    if (widget.acceptWindowDrop) return true;
    final renderObj = context.findRenderObject();
    if (renderObj is! RenderBox || !renderObj.hasSize) return false;
    final local = renderObj.globalToLocal(globalPosition);
    return renderObj.paintBounds.inflate(16).contains(local);
  }

  void _setHover(bool value) {
    if (!mounted || _hovering == value) return;
    setState(() => _hovering = value);
  }

  void _onDragEnter(Offset globalPosition, List<String> paths) {
    _dragHasSupportedFile = paths.any(isSupportedCoverDropCandidate);
    _setHover(_dragHasSupportedFile && _containsGlobalPoint(globalPosition));
  }

  void _onDragUpdate(Offset globalPosition) {
    _setHover(_dragHasSupportedFile && _containsGlobalPoint(globalPosition));
  }

  void _onDragLeave() {
    _dragHasSupportedFile = false;
    _setHover(false);
  }

  bool _onDrop(Offset globalPosition, List<String> paths) {
    final inside = _containsGlobalPoint(globalPosition);
    _dragHasSupportedFile = false;
    _setHover(false);
    if (!inside || paths.isEmpty) return false;
    final supported = paths.where(isSupportedCoverDropCandidate).firstOrNull;
    if (supported != null) {
      widget.onFileDropped(supported);
    } else {
      widget.onUnsupportedFile?.call();
    }
    return true;
  }

  @override
  Widget build(BuildContext context) => widget.builder(context, _hovering);
}
