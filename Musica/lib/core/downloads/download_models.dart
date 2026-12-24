/// Immutable download status and metadata models (`CONTRACTS.md` §5, `SCHEMA.sql`).
///
/// Ownership: `lib/core/downloads/`. Pure Dart; never imports Flutter UI libraries.
library;

import 'package:path/path.dart' as p;
import 'package:ytmusic_client/core/innertube/models/models.dart';

/// Ordered file extensions checked for co-located offline companion videos
/// (`<audioBase>.video.mp4`, `.video.webm`, `.video.ts`).
const List<String> kCompanionVideoExtensions = ['.mp4', '.webm', '.ts'];

/// Returns candidate disk paths for an offline companion video stored alongside
/// [audioFilePath] (e.g. `.../abc123.webm` -> `.../abc123.video.mp4`).
List<String> companionVideoCandidatePaths(String audioFilePath) {
  final trimmed = audioFilePath.trim();
  if (trimmed.isEmpty) return const [];
  final stem = p.withoutExtension(trimmed);
  return [for (final ext in kCompanionVideoExtensions) '$stem.video$ext'];
}

enum DownloadStatus {
  queued,
  downloading,
  paused,
  completed,
  failed,
  canceled,
  deleted;

  static DownloadStatus fromDbValue(String? raw) {
    return switch (raw?.trim().toLowerCase()) {
      'queued' => DownloadStatus.queued,
      'downloading' => DownloadStatus.downloading,
      'paused' => DownloadStatus.paused,
      'completed' || 'ready' => DownloadStatus.completed,
      'failed' => DownloadStatus.failed,
      'canceled' => DownloadStatus.canceled,
      'deleted' => DownloadStatus.deleted,
      _ => DownloadStatus.failed,
    };
  }
}

final class DownloadItem {
  const DownloadItem({
    required this.videoId,
    required this.deviceId,
    required this.title,
    this.artistLabel = 'Unknown artist',
    this.albumName,
    this.durationMs = 0,
    required this.status,
    this.filePath,
    this.itag,
    this.mimeType,
    this.codec,
    this.bitrate,
    this.sampleRate,
    this.channels,
    this.totalBytes,
    this.downloadedBytes = 0,
    this.sha256,
    this.loudnessDb,
    this.errorMessage,
    required this.createdAtMs,
    required this.updatedAtMs,
    this.completedAtMs,
    this.deleted = false,
  });

  final String videoId;
  final String deviceId;
  final String title;
  final String artistLabel;
  final String? albumName;
  final int durationMs;
  final DownloadStatus status;
  final String? filePath;
  final int? itag;
  final String? mimeType;
  final String? codec;
  final int? bitrate;
  final int? sampleRate;
  final int? channels;
  final int? totalBytes;
  final int downloadedBytes;
  final String? sha256;
  final double? loudnessDb;
  final String? errorMessage;
  final int createdAtMs;
  final int updatedAtMs;
  final int? completedAtMs;
  final bool deleted;

  bool get isCompleted => status == DownloadStatus.completed;
  bool get isActive =>
      status == DownloadStatus.queued || status == DownloadStatus.downloading;

  double get progress {
    if (status == DownloadStatus.completed) return 1.0;
    final total = totalBytes;
    if (total == null || total <= 0) return 0.0;
    return (downloadedBytes / total).clamp(0.0, 1.0).toDouble();
  }

  Track toTrack() {
    return Track(
      videoId: videoId,
      title: title.isNotEmpty ? title : 'Video $videoId',
      artists: artistLabel.isNotEmpty && artistLabel != 'Unknown artist'
          ? [ArtistRef(name: artistLabel)]
          : const [],
      album: albumName == null ? null : AlbumRef(name: albumName!),
      duration: Duration(milliseconds: durationMs < 0 ? 0 : durationMs),
      itagHint: itag,
    );
  }

  DownloadItem copyWith({
    String? title,
    String? artistLabel,
    int? durationMs,
    DownloadStatus? status,
    String? filePath,
    bool clearFilePath = false,
    int? itag,
    String? mimeType,
    String? codec,
    int? bitrate,
    int? sampleRate,
    int? channels,
    int? totalBytes,
    int? downloadedBytes,
    String? sha256,
    double? loudnessDb,
    String? errorMessage,
    bool clearError = false,
    int? createdAtMs,
    int? updatedAtMs,
    int? completedAtMs,
    bool? deleted,
  }) {
    return DownloadItem(
      videoId: videoId,
      deviceId: deviceId,
      title: title ?? this.title,
      artistLabel: artistLabel ?? this.artistLabel,
      albumName: albumName,
      durationMs: durationMs ?? this.durationMs,
      status: status ?? this.status,
      filePath: clearFilePath ? null : (filePath ?? this.filePath),
      itag: itag ?? this.itag,
      mimeType: mimeType ?? this.mimeType,
      codec: codec ?? this.codec,
      bitrate: bitrate ?? this.bitrate,
      sampleRate: sampleRate ?? this.sampleRate,
      channels: channels ?? this.channels,
      totalBytes: totalBytes ?? this.totalBytes,
      downloadedBytes: downloadedBytes ?? this.downloadedBytes,
      sha256: sha256 ?? this.sha256,
      loudnessDb: loudnessDb ?? this.loudnessDb,
      errorMessage: clearError ? null : (errorMessage ?? this.errorMessage),
      createdAtMs: createdAtMs ?? this.createdAtMs,
      updatedAtMs: updatedAtMs ?? this.updatedAtMs,
      completedAtMs: completedAtMs ?? this.completedAtMs,
      deleted: deleted ?? this.deleted,
    );
  }

  @override
  bool operator ==(Object other) =>
      other is DownloadItem &&
      other.videoId == videoId &&
      other.deviceId == deviceId &&
      other.title == title &&
      other.artistLabel == artistLabel &&
      other.albumName == albumName &&
      other.durationMs == durationMs &&
      other.status == status &&
      other.filePath == filePath &&
      other.itag == itag &&
      other.mimeType == mimeType &&
      other.codec == codec &&
      other.bitrate == bitrate &&
      other.sampleRate == sampleRate &&
      other.channels == channels &&
      other.totalBytes == totalBytes &&
      other.downloadedBytes == downloadedBytes &&
      other.sha256 == sha256 &&
      other.loudnessDb == loudnessDb &&
      other.errorMessage == errorMessage &&
      other.createdAtMs == createdAtMs &&
      other.updatedAtMs == updatedAtMs &&
      other.completedAtMs == completedAtMs &&
      other.deleted == deleted;

  @override
  int get hashCode => Object.hashAll([
    videoId,
    deviceId,
    title,
    artistLabel,
    albumName,
    durationMs,
    status,
    filePath,
    itag,
    mimeType,
    codec,
    bitrate,
    sampleRate,
    channels,
    totalBytes,
    downloadedBytes,
    sha256,
    loudnessDb,
    errorMessage,
    createdAtMs,
    updatedAtMs,
    completedAtMs,
    deleted,
  ]);
}

final class DownloadReconcileResult {
  const DownloadReconcileResult({
    this.missingFilesReconciled = 0,
    this.interruptedPaused = 0,
  });

  final int missingFilesReconciled;
  final int interruptedPaused;
}
