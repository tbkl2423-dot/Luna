import 'dart:async';

import 'package:ytmusic_client/core/playback/audio_engine.dart';

final class FakeAudioEngine implements AudioEngine {
  final StreamController<bool> _playingController =
      StreamController<bool>.broadcast();
  final StreamController<bool> _bufferingController =
      StreamController<bool>.broadcast();
  final StreamController<Duration> _positionController =
      StreamController<Duration>.broadcast();
  final StreamController<Duration> _durationController =
      StreamController<Duration>.broadcast();
  final StreamController<Duration> _bufferedController =
      StreamController<Duration>.broadcast();
  final StreamController<void> _completedController =
      StreamController<void>.broadcast();
  final StreamController<String> _errorController =
      StreamController<String>.broadcast();
  final StreamController<String> _logController =
      StreamController<String>.broadcast();
  final StreamController<AudioTrackTransition> _trackChangedController =
      StreamController<AudioTrackTransition>.broadcast();
  final StreamController<List<AudioDevice>> _audioDevicesController =
      StreamController<List<AudioDevice>>.broadcast();

  final List<String> _recentLogs = [];

  int _instanceId = 0;
  double _volume = 1.0;
  double _loudnessTrimDb = 0.0;
  String _activeAudioFilter = '';
  String _selectedAudioDeviceId = AudioDevice.auto.id;
  List<AudioDevice> _devices = const [
    AudioDevice.auto,
    AudioDevice(id: 'wasapi/headphones', description: 'USB Headphones'),
  ];

  Uri? _currentUri;
  Uri? _preloadedUri;
  int _activeIndex = -1;

  /// Optional error string emitted during [open] to simulate async mpv `Failed to open`.
  String? errorDuringNextOpen;

  final List<Uri> openedUris = [];
  final List<Map<String, String>?> openedHeaders = [];
  final List<Duration?> openStartPositions = [];
  final List<Uri> preloadedUris = [];
  final List<Map<String, String>?> preloadedHeaders = [];
  final List<Uri> advancedPreloadedUris = [];
  final List<String> appliedFilters = [];
  final List<double> appliedLoudnessTrims = [];
  final List<Duration> seekPositions = [];
  final List<String> selectedDevicesHistory = [];
  final List<double> volumeHistory = [];
  final List<String> controlEvents = [];
  int playCalls = 0;
  int pauseCalls = 0;
  int stopCalls = 0;
  int recreateCalls = 0;
  bool disposed = false;

  @override
  int get instanceId => _instanceId;

  @override
  String get activeAudioFilter => _activeAudioFilter;

  @override
  double get volume => _volume;

  @override
  double get loudnessTrimDb => _loudnessTrimDb;

  @override
  String get selectedAudioDeviceId => _selectedAudioDeviceId;

  @override
  List<AudioDevice> get currentAudioDevices => _devices;

  @override
  List<String> get recentLogs => List<String>.unmodifiable(_recentLogs);

  @override
  Stream<bool> get playingStream => _playingController.stream;

  @override
  Stream<bool> get bufferingStream => _bufferingController.stream;

  @override
  Stream<Duration> get positionStream => _positionController.stream;

  @override
  Stream<Duration> get durationStream => _durationController.stream;

  @override
  Stream<Duration> get bufferedStream => _bufferedController.stream;

  @override
  Stream<void> get completedStream => _completedController.stream;

  @override
  Stream<String> get errorStream => _errorController.stream;

  @override
  Stream<String> get logStream => _logController.stream;

  @override
  Stream<AudioTrackTransition> get trackChangedStream =>
      _trackChangedController.stream;

  @override
  Stream<List<AudioDevice>> audioDevices() => _audioDevicesController.stream;

  @override
  Future<void> initialize() async {
    if (_instanceId == 0) {
      _instanceId = 1;
    }
  }

  @override
  Future<void> open(
    Uri streamUri, {
    Map<String, String>? httpHeaders,
    Duration? startPosition,
    bool autoPlay = true,
  }) async {
    if (_instanceId == 0) _instanceId = 1;
    _currentUri = streamUri;
    _preloadedUri = null;
    _activeIndex = 0;
    openedUris.add(streamUri);
    openedHeaders.add(
      httpHeaders == null ? null : Map<String, String>.from(httpHeaders),
    );
    openStartPositions.add(startPosition);
    if (autoPlay) {
      _playingController.add(true);
    }
    final err = errorDuringNextOpen;
    if (err != null) {
      errorDuringNextOpen = null;
      _errorController.add(err);
      await Future<void>.delayed(Duration.zero);
    }
  }

  @override
  Future<void> preloadNext(
    Uri streamUri, {
    Map<String, String>? httpHeaders,
  }) async {
    _preloadedUri = streamUri;
    preloadedUris.add(streamUri);
    preloadedHeaders.add(
      httpHeaders == null ? null : Map<String, String>.from(httpHeaders),
    );
  }

  @override
  Future<bool> advanceToPreloaded({Uri? expectedUri}) async {
    final nextUri = _preloadedUri;
    if (nextUri == null || _activeIndex < 0) {
      return false;
    }
    if (expectedUri != null && nextUri != expectedUri) {
      return false;
    }
    _activeIndex++;
    _currentUri = nextUri;
    _preloadedUri = null;
    advancedPreloadedUris.add(nextUri);
    _playingController.add(true);
    return true;
  }

  @override
  Future<void> clearPreloadedNext() async {
    _preloadedUri = null;
  }

  @override
  Future<void> play() async {
    playCalls++;
    controlEvents.add('play');
    _playingController.add(true);
  }

  @override
  Future<void> pause() async {
    pauseCalls++;
    controlEvents.add('pause');
    _playingController.add(false);
  }

  @override
  Future<void> stop() async {
    stopCalls++;
    controlEvents.add('stop');
    _currentUri = null;
    _preloadedUri = null;
    _activeIndex = -1;
    _playingController.add(false);
  }

  @override
  Future<void> seek(Duration position) async {
    seekPositions.add(position);
    _positionController.add(position);
  }

  @override
  Future<void> setVolume(double volume01) async {
    _volume = volume01.clamp(0.0, 1.0).toDouble();
    volumeHistory.add(_volume);
    controlEvents.add('vol:${_volume.toStringAsFixed(2)}');
  }

  @override
  Future<void> setLoudnessTrimDb(double trimDb) async {
    _loudnessTrimDb = trimDb.isFinite ? trimDb : 0.0;
    appliedLoudnessTrims.add(_loudnessTrimDb);
  }

  @override
  Future<void> setAudioFilter(String afString) async {
    _activeAudioFilter = afString;
    appliedFilters.add(afString);
  }

  @override
  Future<void> setAudioDevice(String deviceId) async {
    _selectedAudioDeviceId = deviceId;
    selectedDevicesHistory.add(deviceId);
  }

  @override
  Future<void> recreate({Duration? resumePosition, bool? autoPlay}) async {
    recreateCalls++;
    _instanceId++;
    final savedUri = _currentUri;
    _preloadedUri = null;
    appliedFilters.add(_activeAudioFilter);
    if (savedUri != null) {
      await open(
        savedUri,
        startPosition: resumePosition,
        autoPlay: autoPlay ?? false,
      );
    }
  }

  void emitPosition(Duration position) => _positionController.add(position);
  void emitDuration(Duration duration) => _durationController.add(duration);
  void emitBuffered(Duration buffered) => _bufferedController.add(buffered);
  void emitBuffering(bool buffering) => _bufferingController.add(buffering);
  void emitPlaying(bool playing) => _playingController.add(playing);
  void emitCompleted() => _completedController.add(null);
  void emitError(String error) => _errorController.add(error);

  void emitLog(String line) {
    _recentLogs.add(line);
    if (_recentLogs.length > 25) {
      _recentLogs.removeRange(0, _recentLogs.length - 25);
    }
    _logController.add(line);
  }

  void emitAudioDevices(List<AudioDevice> devices) {
    _devices = List.unmodifiable(devices);
    _audioDevicesController.add(_devices);
  }

  void emitGaplessAdvance() {
    final nextUri = _preloadedUri;
    _activeIndex++;
    _currentUri = nextUri;
    _preloadedUri = null;
    _trackChangedController.add(
      AudioTrackTransition(index: _activeIndex, uri: nextUri, gapless: true),
    );
  }

  @override
  Future<void> dispose() async {
    if (disposed) return;
    disposed = true;
    await _playingController.close();
    await _bufferingController.close();
    await _positionController.close();
    await _durationController.close();
    await _bufferedController.close();
    await _completedController.close();
    await _errorController.close();
    await _logController.close();
    await _trackChangedController.close();
    await _audioDevicesController.close();
  }
}
