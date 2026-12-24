/// Display formatting utilities for `lib/ui/`.
///
/// Ownership: `lib/ui/theme/`. Uses `lib/state/models/` only; NEVER imports `lib/core/`.
library;

import 'package:ytmusic_client/state/models/models.dart';

String formatClockDuration(Duration duration, {bool showHours = false}) {
  final totalSeconds = duration.inSeconds < 0 ? 0 : duration.inSeconds;
  final hours = totalSeconds ~/ 3600;
  final minutes = (totalSeconds % 3600) ~/ 60;
  final seconds = totalSeconds % 60;
  if (hours > 0 || showHours) {
    return '$hours:${minutes.toString().padLeft(2, '0')}:'
        '${seconds.toString().padLeft(2, '0')}';
  }
  return '$minutes:${seconds.toString().padLeft(2, '0')}';
}

String formatHumanDuration(Duration duration) {
  final totalSeconds = duration.inSeconds < 0 ? 0 : duration.inSeconds;
  final hours = totalSeconds ~/ 3600;
  final minutes = (totalSeconds % 3600) ~/ 60;
  final seconds = totalSeconds % 60;
  if (hours > 0) {
    return '${hours}h ${minutes}m';
  }
  if (minutes > 0) {
    return '${minutes}m ${seconds}s';
  }
  return '${seconds}s';
}

String formatFileBytes(int bytes, {bool allowKilobytes = true}) {
  if (bytes <= 0) return '0 MB';
  final kb = bytes / 1024;
  if (allowKilobytes && kb < 1024) {
    return '${kb.toStringAsFixed(1)} KB';
  }
  final mb = kb / 1024;
  if (mb < 0.1) return '<0.1 MB';
  if (mb < 1024) {
    final size = mb.toStringAsFixed(1);
    return '${size.endsWith('.0') ? size.substring(0, size.length - 2) : size} MB';
  }
  final gb = mb / 1024;
  return '${gb.toStringAsFixed(2)} GB';
}

String greetingForHour(int hour) {
  if (hour < 5) return 'Late night listening';
  if (hour < 12) return 'Good morning';
  if (hour < 18) return 'Good afternoon';
  return 'Good evening';
}

final RegExp _youtubeVideoIdPattern = RegExp(r'^[A-Za-z0-9_-]{11}$');

String? pickBestThumbnailUrl(List<Thumbnail> thumbnails, {String? videoId}) {
  Thumbnail? best;
  for (final thumb in thumbnails) {
    if (thumb.url.trim().isEmpty) continue;
    if (best == null || thumb.width > best.width) {
      best = thumb;
    }
  }
  if (best != null) {
    return best.url.trim();
  }
  final cleanId = videoId?.trim();
  if (cleanId != null && _youtubeVideoIdPattern.hasMatch(cleanId)) {
    return 'https://i.ytimg.com/vi/$cleanId/hqdefault.jpg';
  }
  return null;
}
