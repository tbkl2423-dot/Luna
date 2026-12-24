/// `media_kit` / libmpv implementation of [AudioEngine].
///
/// Ownership: `lib/core/playback/`. Uses mpv's native playlist queue for gapless transitions,
/// `NativePlayer.setProperty('af', ...)` for `format=floatp,lavfi=[equalizer=...]`,
/// native mpv `volume` (`volume-max=300`) via [effectiveMpvVolume] for loudness trim,
/// `NativePlayer.setProperty('user-agent', ...)` so `User-Agent` is never duplicated in
/// `http-header-fields`, and captures filtered `libmpv` log messages into a 25-line ring buffer.
library;

import 'dart:async';

import 'package:media_kit/media_kit.dart' as mk;
import 'package:ytmusic_client/core/playback/audio_engine.dart';
import 'package:ytmusic_client/core/playback/diagnostics_formatter.dart';
import 'package:ytmusic_client/core/playback/loudness.dart';

final class MpvAudioEngine implements AudioEngine {
  MpvAudioEngine({this.maxRecentLogs = 80, this.tlsCaFile});

  final int maxRecentLogs;

  /// Optional CA bundle path for mpv's mbedTLS layer.
  ///
  /// Bundled `libmpv` (`media_kit_libs_audio` on Windows/Android) links mbedTLS without
  /// OS root-store integration, so forcing `tls-verify=yes` without a CA file fails with
  /// `mbedtls_ssl_handshake returned -0x2700`. When [tlsCaFile] is null, mpv keeps its
  /// default (`tls-verify=no`) after `InnerTubeClient` / `PlayerAdapter` have already
  /// verified OS-trusted HTTPS reachability on the stream URL.
  final String? tlsCaFile;

  mk.Player? _player;
  final List<StreamSubscription<dynamic>> _subs = [];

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
  bool _initialized = false;
  Future<void>? _initFuture;
  bool _disposed = false;
  double _volume = 1.0;
  double _loudnessTrimDb = 0.0;
  String _activeAudioFilter = '';
  String _selectedAudioDeviceId = AudioDevice.auto.id;
  List<AudioDevice> _currentAudioDevices = const [AudioDevice.auto];

  Uri? _currentUri;
  Map<String, String>? _currentHeaders;
  String? _currentUserAgent;
  Uri? _preloadedUri;
  int _activePlaylistIndex = -1;
  bool _isPlaying = false;
  Duration _lastPosition = Duration.zero;
  bool _openingFresh = false;
  bool _advancingManually = false;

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
  List<AudioDevice> get currentAudioDevices => _currentAudioDevices;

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
    if (_disposed || _initialized) {
      return;
    }
    final existing = _initFuture;
    if (existing != null) {
      await existing;
      return;
    }
    final future = _createPlayerInstance().then((_) {
      if (!_disposed) _initialized = true;
    });
    _initFuture = future;
    try {
      await future;
    } finally {
      if (identical(_initFuture, future)) {
        _initFuture = null;
      }
    }
  }

  Future<void> _createPlayerInstance() async {
    mk.MediaKit.ensureInitialized();
    final player = mk.Player(
      configuration: const mk.PlayerConfiguration(
        title: 'ytmusic_client',
        osc: false,
        logLevel: mk.MPVLogLevel.v,
      ),
    );
    _player = player;
    _instanceId++;
    _activePlaylistIndex = -1;
    _preloadedUri = null;

    await _configureNativeProperties(player);
    await player.setPlaylistMode(mk.PlaylistMode.none);
    await _applyEffectiveVolume(player);
    await _applyDeviceToPlayer(player, _selectedAudioDeviceId);

    _wireStreams(player);
    _updateDevicesSnapshot(player.state.audioDevices);
  }

  Future<void> _configureNativeProperties(mk.Player player) async {
    if (_disposed) return;
    final platform = player.platform;
    if (platform is mk.NativePlayer) {
      Future<void> safeSet(String key, String value) async {
        if (_disposed) return;
        try {
          await platform.setProperty(key, value);
        } catch (e) {
          _recordLog('[mpv:warn/prop] setProperty($key) failed: $e');
        }
      }

      final caFile = tlsCaFile?.trim();
      final props = <Future<void>>[
        safeSet('vid', 'no'),
        safeSet('gapless-audio', 'yes'),
        safeSet('prefetch-playlist', 'yes'),
        safeSet('cache', 'yes'),
        safeSet('cache-pause-initial', 'no'),
        safeSet('cache-secs', '30'),
        safeSet('demuxer-readahead-secs', '20'),
        safeSet('demuxer-max-bytes', '16MiB'),
        safeSet('demuxer-max-back-bytes', '4MiB'),
        safeSet('network-timeout', '12'),
        safeSet('stream-lavf-o', _reconecta),
        if (caFile != null && caFile.isNotEmpty) ...[
          safeSet('tls-ca-file', caFile),
          safeSet('tls-verify', 'yes'),
        ] else
          safeSet('tls-verify', 'no'),
        safeSet('volume-max', '${kMaxMpvVolume.toInt()}'),
        safeSet('af', _activeAudioFilter),
        if (_currentUserAgent != null && _currentUserAgent!.isNotEmpty)
          safeSet('user-agent', _currentUserAgent!),
      ];
      await Future.wait<void>(props);
    }
  }

  Future<void> _applyEffectiveVolume(mk.Player player) async {
    if (_disposed) return;
    final mpvVolume = effectiveMpvVolume(
      userVolume01: _volume,
      loudnessTrimDb: _loudnessTrimDb,
    );
    try {
      await player.setVolume(mpvVolume);
    } catch (e) {
      _recordLog('[mpv:warn/volume] setVolume failed: $e');
    }
  }

  void _wireStreams(mk.Player player) {
    _subs.addAll([
      player.stream.playing.listen((playing) {
        _isPlaying = playing;
        if (!_playingController.isClosed) {
          _playingController.add(playing);
        }
      }),
      player.stream.buffering.listen((buffering) {
        if (!_bufferingController.isClosed) {
          _bufferingController.add(buffering);
        }
      }),
      player.stream.position.listen((position) {
        _lastPosition = position;
        if (!_positionController.isClosed) {
          _positionController.add(position);
        }
      }),
      player.stream.duration.listen((duration) {
        if (!_durationController.isClosed) {
          _durationController.add(duration);
        }
      }),
      player.stream.buffer.listen((buffered) {
        if (!_bufferedController.isClosed) {
          _bufferedController.add(buffered);
        }
      }),
      player.stream.playlist.listen((playlist) {
        if (_openingFresh || _advancingManually) {
          return;
        }
        final newIndex = playlist.index;
        if (newIndex >= 0 &&
            _activePlaylistIndex >= 0 &&
            newIndex > _activePlaylistIndex &&
            newIndex < playlist.medias.length) {
          final nextMedia = playlist.medias[newIndex];
          final nextUri = Uri.tryParse(nextMedia.uri);
          _activePlaylistIndex = newIndex;
          _currentUri = nextUri;
          _currentHeaders = nextMedia.httpHeaders;
          _preloadedUri = null;
          _lastPosition = Duration.zero;
          if (!_trackChangedController.isClosed) {
            _trackChangedController.add(
              AudioTrackTransition(
                index: newIndex,
                uri: nextUri,
                gapless: true,
              ),
            );
          }
        }
      }),
      player.stream.completed.listen((completed) {
        if (!completed) return;
        final playlist = player.state.playlist;
        final atEnd =
            playlist.medias.isEmpty ||
            playlist.index >= playlist.medias.length - 1;
        if (atEnd && !_completedController.isClosed) {
          _completedController.add(null);
        }
      }),
      player.stream.error.listen((error) {
        final cleaned = _sanitizeLogText(error);
        if (cleaned.isEmpty) return;
        if (cleaned.toLowerCase().startsWith('failed to open')) {
          _activePlaylistIndex = -1;
        }
        _recordLog('[mpv:error] $cleaned');
        if (!_errorController.isClosed) {
          _errorController.add(cleaned);
        }
      }),
      player.stream.log.listen(_handleMpvLog),
      player.stream.audioDevices.listen(_updateDevicesSnapshot),
    ]);
  }

  void _handleMpvLog(mk.PlayerLog log) {
    final level = log.level.trim().toLowerCase();
    final prefix = log.prefix.trim().toLowerCase();
    final text = _sanitizeLogText(log.text);
    if (text.isEmpty) return;

    final isErrorOrWarn =
        level == 'fatal' || level == 'error' || level == 'warn';
    final lowerText = text.toLowerCase();
    // Ignore media_kit's internal on_unload MPV_FORMAT_NONE header reset noise.
    if (lowerText.contains('http-header-fields=null')) {
      return;
    }
    final isRelevantDiagnostic =
        prefix == 'ffmpeg' ||
        prefix == 'af' ||
        prefix == 'lavfi' ||
        prefix == 'stream' ||
        prefix == 'ao' ||
        lowerText.contains('http') ||
        lowerText.contains('tls') ||
        lowerText.contains('tcp') ||
        lowerText.contains('lavfi') ||
        lowerText.contains('filter') ||
        lowerText.contains('403');

    if (!isErrorOrWarn && !isRelevantDiagnostic) {
      return;
    }

    _recordLog('[mpv:$level/$prefix] $text');
  }

  void _recordLog(String line) {
    _recentLogs.add(line);
    if (_recentLogs.length > maxRecentLogs) {
      _recentLogs.removeRange(0, _recentLogs.length - maxRecentLogs);
    }
    if (!_logController.isClosed) {
      _logController.add(line);
    }
  }

  static String _sanitizeLogText(String raw) => sanitizeDiagnosticLine(raw);

  void _updateDevicesSnapshot(List<mk.AudioDevice> rawDevices) {
    final mapped = <AudioDevice>[];
    var hasAuto = false;
    for (final d in rawDevices) {
      if (d.name.isEmpty) continue;
      final isAuto = d.name == 'auto';
      if (isAuto) hasAuto = true;
      mapped.add(
        AudioDevice(
          id: d.name,
          description: d.description.trim().isNotEmpty
              ? d.description.trim()
              : (isAuto ? 'System Default' : d.name),
          isDefault: isAuto,
        ),
      );
    }
    if (!hasAuto) {
      mapped.insert(0, AudioDevice.auto);
    }
    _currentAudioDevices = List<AudioDevice>.unmodifiable(mapped);
    if (!_audioDevicesController.isClosed) {
      _audioDevicesController.add(_currentAudioDevices);
    }
  }

  Future<mk.Player> _ensurePlayer() async {
    if (_disposed) {
      throw StateError('MpvAudioEngine has been disposed.');
    }
    if (!_initialized || _player == null) {
      await initialize();
    }
    return _player!;
  }

  /// Splits `User-Agent` into mpv's dedicated `user-agent` property so `media_kit`
  /// does not emit a duplicate `User-Agent` header via `http-header-fields`.
  /// Clears `http-header-fields` with `""` (never `null`) when no extra headers remain.
  Future<Map<String, String>?> _applyHeadersForNative(
    mk.Player player,
    Map<String, String>? httpHeaders, {
    bool touchGlobalHttpHeaders = true,
  }) async {
    final platform = player.platform;
    if (httpHeaders == null || httpHeaders.isEmpty) {
      if (touchGlobalHttpHeaders && platform is mk.NativePlayer) {
        await platform.setProperty('http-header-fields', '');
      }
      return null;
    }
    String? userAgent;
    final filtered = <String, String>{};
    for (final entry in httpHeaders.entries) {
      final key = entry.key.trim();
      final val = entry.value.trim();
      if (key.isEmpty || val.isEmpty) continue;
      if (key.toLowerCase() == 'user-agent') {
        userAgent = val;
      } else {
        filtered[key] = val;
      }
    }

    if (userAgent != null &&
        userAgent.isNotEmpty &&
        userAgent != _currentUserAgent) {
      _currentUserAgent = userAgent;
      if (platform is mk.NativePlayer) {
        await platform.setProperty('user-agent', userAgent);
      }
    }

    if (filtered.isEmpty) {
      if (touchGlobalHttpHeaders && platform is mk.NativePlayer) {
        await platform.setProperty('http-header-fields', '');
      }
      return null;
    }
    return filtered;
  }

  static String _resourceFromUri(Uri uri) =>
      uri.isScheme('file') ? uri.toFilePath() : uri.toString();

  /// Luna: a veces libmpv no contesta una orden y la cancion se quedaba «cargando» para siempre, y las que seguian tambien
  /// (medido el 2026-12-23: una de cada dos al recien abrir). Pasado este tiempo se hace otro motor y se abre ahi.
  static const _paciencia = Duration(seconds: 5);
  static const _reconecta =
      'reconnect=1,reconnect_streamed=1,reconnect_delay_max=3';
  static void Function(String que)? alAtorarse;
  String _paso = '';
  int _abriendo = 0;

  @override
  Future<void> open(
    Uri streamUri, {
    Map<String, String>? httpHeaders,
    Duration? startPosition,
    bool autoPlay = true,
  }) async {
    final esta = ++_abriendo;
    Future<void> abre() => _abre(
      streamUri,
      httpHeaders: httpHeaders,
      startPosition: startPosition,
      autoPlay: autoPlay,
    );
    try {
      await abre().timeout(_paciencia);
    } on TimeoutException {
      if (_disposed || esta != _abriendo) return;
      _recordLog('[mpv:warn/open] sin respuesta en «$_paso»; motor nuevo');
      alAtorarse?.call('Sin respuesta en «$_paso»; se hizo otro motor');
      await _sueltaAtorado();
      await _createPlayerInstance().timeout(_paciencia);
      _initialized = true;
      if (_disposed || esta != _abriendo) return;
      await abre().timeout(_paciencia * 2);
    }
  }

  /// El que no contesta tampoco se deja cerrar: se suelta sin esperarlo.
  Future<void> _sueltaAtorado() async {
    for (final sub in _subs) {
      unawaited(sub.cancel());
    }
    _subs.clear();
    final viejo = _player;
    _player = null;
    _initialized = false;
    _initFuture = null;
    if (viejo != null) unawaited(viejo.dispose().catchError((Object _) {}));
  }

  Future<void> _abre(
    Uri streamUri, {
    Map<String, String>? httpHeaders,
    Duration? startPosition,
    bool autoPlay = true,
  }) async {
    _paso = 'crear';
    final player = await _ensurePlayer();
    _paso = 'encabezados';
    _openingFresh = true;
    try {
      final effectiveStart =
          (startPosition != null && startPosition > Duration.zero)
          ? startPosition
          : null;
      _currentUri = streamUri;
      _currentHeaders = streamUri.isScheme('file') ? null : httpHeaders;
      _preloadedUri = null;
      _lastPosition = effectiveStart ?? Duration.zero;
      final remainingHeaders = streamUri.isScheme('file')
          ? await _applyHeadersForNative(player, null)
          : await _applyHeadersForNative(player, httpHeaders);
      // En una lista HLS el que vuelve a pedir los pedazos es el lector; «reconnect» se queda esperando al final de cada uno.
      if (player.platform case final mk.NativePlayer n) {
        await n.setProperty(
          'stream-lavf-o',
          streamUri.host.startsWith('manifest.') ||
                  streamUri.path.contains('m3u8')
              ? ''
              : _reconecta,
        );
      }
      _paso = 'abrir';
      await player.open(
        mk.Playlist([
          mk.Media(
            _resourceFromUri(streamUri),
            httpHeaders: remainingHeaders,
            start: effectiveStart,
          ),
        ]),
        play: autoPlay,
      );
      _activePlaylistIndex = 0;
    } finally {
      _openingFresh = false;
    }
  }

  @override
  Future<void> preloadNext(
    Uri streamUri, {
    Map<String, String>? httpHeaders,
  }) async {
    final player = await _ensurePlayer();
    if (_activePlaylistIndex < 0) {
      return;
    }
    if (_preloadedUri == streamUri) {
      return;
    }

    await clearPreloadedNext();
    final remainingHeaders = streamUri.isScheme('file')
        ? await _applyHeadersForNative(
            player,
            null,
            touchGlobalHttpHeaders: false,
          )
        : await _applyHeadersForNative(
            player,
            httpHeaders,
            touchGlobalHttpHeaders: false,
          );
    await player.add(
      mk.Media(_resourceFromUri(streamUri), httpHeaders: remainingHeaders),
    );
    _preloadedUri = streamUri;
  }

  @override
  Future<bool> advanceToPreloaded({Uri? expectedUri}) async {
    final player = _player;
    final preloaded = _preloadedUri;
    if (player == null ||
        _disposed ||
        preloaded == null ||
        _activePlaylistIndex < 0) {
      return false;
    }
    if (expectedUri != null && preloaded != expectedUri) {
      return false;
    }
    final medias = player.state.playlist.medias;
    final nextIndex = _activePlaylistIndex + 1;
    if (nextIndex >= medias.length) {
      return false;
    }

    _advancingManually = true;
    try {
      final nextMedia = medias[nextIndex];
      _activePlaylistIndex = nextIndex;
      _currentUri = preloaded;
      _currentHeaders = nextMedia.httpHeaders;
      _preloadedUri = null;
      _lastPosition = Duration.zero;
      await player.next();
      if (_activePlaylistIndex >= 8) {
        final toTrim = _activePlaylistIndex - 1;
        for (var i = 0; i < toTrim; i++) {
          await player.remove(0);
          _activePlaylistIndex--;
        }
      }
      return true;
    } catch (e) {
      _recordLog('[mpv:warn/next] advanceToPreloaded failed: $e');
      return false;
    } finally {
      _advancingManually = false;
    }
  }

  @override
  Future<void> clearPreloadedNext() async {
    final player = _player;
    if (player == null || _activePlaylistIndex < 0) {
      _preloadedUri = null;
      return;
    }
    final count = player.state.playlist.medias.length;
    for (var i = count - 1; i > _activePlaylistIndex; i--) {
      await player.remove(i);
    }
    _preloadedUri = null;
  }

  @override
  Future<void> play() async {
    final player = await _ensurePlayer();
    await player.play();
  }

  @override
  Future<void> pause() async {
    final player = await _ensurePlayer();
    await player.pause();
  }

  @override
  Future<void> stop() async {
    final player = _player;
    _currentUri = null;
    _currentHeaders = null;
    _preloadedUri = null;
    _activePlaylistIndex = -1;
    _lastPosition = Duration.zero;
    if (player != null) {
      await player.stop();
    }
  }

  @override
  Future<void> seek(Duration position) async {
    final player = _player;
    if (player == null || _activePlaylistIndex < 0 || _currentUri == null) {
      return;
    }
    final safePos = position.isNegative ? Duration.zero : position;
    _lastPosition = safePos;
    await player.seek(safePos);
  }

  @override
  Future<void> setVolume(double volume01) async {
    _volume = volume01.clamp(0.0, 1.0).toDouble();
    final player = _player;
    if (player != null) {
      await _applyEffectiveVolume(player);
    }
  }

  @override
  Future<void> setLoudnessTrimDb(double trimDb) async {
    _loudnessTrimDb = trimDb.isFinite
        ? trimDb
              .clamp(kDefaultLoudnessTrimMinDb, kDefaultLoudnessTrimMaxDb)
              .toDouble()
        : 0.0;
    final player = _player;
    if (player != null) {
      await _applyEffectiveVolume(player);
    }
  }

  @override
  Future<void> setAudioFilter(String afString) async {
    if (afString == _activeAudioFilter) {
      return;
    }
    _activeAudioFilter = afString;
    final player = _player;
    if (player != null && !_disposed) {
      final platform = player.platform;
      if (platform is mk.NativePlayer) {
        try {
          await platform.setProperty('af', _activeAudioFilter);
        } catch (e) {
          _recordLog('[mpv:warn/af] setProperty(af) failed: $e');
        }
      }
    }
  }

  @override
  Future<void> setAudioDevice(String deviceId) async {
    final normalized = deviceId.trim().isEmpty
        ? AudioDevice.auto.id
        : deviceId.trim();
    _selectedAudioDeviceId = normalized;
    final player = _player;
    if (player != null) {
      await _applyDeviceToPlayer(player, normalized);
    }
  }

  Future<void> _applyDeviceToPlayer(mk.Player player, String deviceId) async {
    final mkDevice = deviceId == AudioDevice.auto.id
        ? mk.AudioDevice.auto()
        : mk.AudioDevice(deviceId, '');
    await player.setAudioDevice(mkDevice);
  }

  @override
  Future<void> recreate({Duration? resumePosition, bool? autoPlay}) async {
    if (_disposed) {
      return;
    }
    final savedUri = _currentUri;
    final savedHeaders = _currentHeaders;
    final savedPos = resumePosition ?? _lastPosition;
    final shouldPlay = autoPlay ?? _isPlaying;

    await _teardownPlayerOnly();
    await _createPlayerInstance();
    _initialized = true;

    if (savedUri != null) {
      await open(
        savedUri,
        httpHeaders: savedHeaders,
        startPosition: savedPos > Duration.zero ? savedPos : null,
        autoPlay: shouldPlay,
      );
    }
  }

  Future<void> _teardownPlayerOnly() async {
    for (final sub in _subs) {
      await sub.cancel();
    }
    _subs.clear();
    final old = _player;
    _player = null;
    if (old != null) {
      await old.dispose();
    }
  }

  @override
  Future<void> dispose() async {
    if (_disposed) return;
    _disposed = true;
    await _teardownPlayerOnly();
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
