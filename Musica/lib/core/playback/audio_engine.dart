/// Abstract [AudioEngine] interface and [AudioDevice] model for playback, gapless queue,
/// `af` DSP filters, and output device management (`CONTRACTS.md`).
///
/// Ownership: `lib/core/playback/`. Pure Dart interface; never imports Flutter UI libraries.
library;

final class AudioDevice {
  const AudioDevice({
    required this.id,
    required this.description,
    this.isDefault = false,
  });

  static const AudioDevice auto = AudioDevice(
    id: 'auto',
    description: 'System Default',
    isDefault: true,
  );

  final String id;
  final String description;
  final bool isDefault;

  @override
  bool operator ==(Object other) =>
      other is AudioDevice &&
      other.id == id &&
      other.description == description &&
      other.isDefault == isDefault;

  @override
  int get hashCode => Object.hash(id, description, isDefault);

  @override
  String toString() =>
      'AudioDevice(id: $id, description: $description, default: $isDefault)';
}

final class AudioTrackTransition {
  const AudioTrackTransition({
    required this.index,
    required this.uri,
    required this.gapless,
  });

  final int index;
  final Uri? uri;
  final bool gapless;
}

abstract interface class AudioEngine {
  /// Monotonically increasing native backend instance identifier.
  /// Stays constant across gapless track transitions and increments on [recreate].
  int get instanceId;

  String get activeAudioFilter;
  double get volume;
  double get loudnessTrimDb;
  String get selectedAudioDeviceId;
  List<AudioDevice> get currentAudioDevices;
  List<String> get recentLogs;

  Future<void> initialize();
  Future<void> dispose();

  /// Re-creates the underlying engine instance while preserving volume,
  /// active `af` filter string, selected audio device, and optional resume position.
  Future<void> recreate({Duration? resumePosition, bool? autoPlay});

  Future<void> open(
    Uri streamUri, {
    Map<String, String>? httpHeaders,
    Duration? startPosition,
    bool autoPlay = true,
  });

  /// Stages the next stream URI inside the native playlist queue for gapless handoff.
  Future<void> preloadNext(Uri streamUri, {Map<String, String>? httpHeaders});

  /// Advances directly to the already-prefetched next item in the native playlist queue
  /// without tearing down and re-opening the stream. Returns `true` when the fast handoff
  /// succeeded and `false` when callers should fall back to [open].
  Future<bool> advanceToPreloaded({Uri? expectedUri});

  Future<void> clearPreloadedNext();

  Future<void> play();
  Future<void> pause();
  Future<void> stop();
  Future<void> seek(Duration position);
  Future<void> setVolume(double volume01);
  Future<void> setLoudnessTrimDb(double trimDb);
  Future<void> setAudioFilter(String afString);

  Stream<List<AudioDevice>> audioDevices();
  Future<void> setAudioDevice(String deviceId);

  Stream<bool> get playingStream;
  Stream<bool> get bufferingStream;
  Stream<Duration> get positionStream;
  Stream<Duration> get durationStream;
  Stream<Duration> get bufferedStream;
  Stream<void> get completedStream;
  Stream<String> get errorStream;
  Stream<String> get logStream;
  Stream<AudioTrackTransition> get trackChangedStream;
}
