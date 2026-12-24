/// Luna: el motor de Sona, y la app oficial de Apple Music cuando le toca sonar a ella.
///
/// El audio de Apple lleva proteccion: no se toca ni se copia. Suena su app, con la sesion de la persona, y Sona la maneja
/// como un control remoto. Si no puede con una cancion, esa la pone el motor de Sona.
library;

import 'dart:async';

import 'package:ytmusic_client/core/playback/audio_engine.dart';

enum AvisoApple { sonando, pausa, fin, fallo }

typedef PedidoApple = ({
  String pais,
  String album,
  String cancion,
  int segundos,
  String titulo,
});

/// El control remoto de la app.
abstract interface class AppDeApple {
  bool get instalada;
  Stream<({AvisoApple que, int n, String motivo})> get avisos;
  Stream<({int n, Duration va, Duration dura, double nivel})> get marcha;

  /// La deja lista, sin que se vea. Repetirlo no hace nada.
  void abre();
  void prepara(PedidoApple p);
  void pon(int n, PedidoApple p, {required Duration desde, required bool toca});
  void sigue();
  void pausa();
  void ve(Duration a);
  void volumen(double v);
  void suelta();

  /// En la cuenta de la persona, cuando ella lo pide. Devuelve el motivo si no se pudo; vacio si quedo.
  Future<String> favorita(PedidoApple p, {required bool si});
  Future<String> agrega(PedidoApple p, String lista);
  Future<void> cerrar();
}

final class MotorConApple implements AudioEngine {
  MotorConApple(this.base, this.app) {
    _oye = [
      app.avisos.listen(_aviso),
      app.marcha.listen((m) {
        if (!_enApp || m.n != _n) return;
        nivel = m.nivel;
        _ultima = m.va;
        if (m.dura > Duration.zero) _dura.add(m.dura);
        _va.add(m.va);
      }),
      base.playingStream.listen((v) => _enApp ? null : _toca.add(v)),
      base.bufferingStream.listen((v) => _enApp ? null : _carga.add(v)),
      base.positionStream.listen((v) => _enApp ? null : _va.add(v)),
      base.durationStream.listen((v) => _enApp ? null : _dura.add(v)),
      base.bufferedStream.listen((v) => _enApp ? null : _listo.add(v)),
      base.completedStream.listen((v) => _enApp ? null : _acabo.add(v)),
      base.errorStream.listen((v) => _enApp ? null : _error.add(v)),
      base.trackChangedStream.listen((v) => _enApp ? null : _cambio.add(v)),
    ];
  }

  static const esquema = 'appleapp';

  static Uri direccion(PedidoApple p) => Uri(
    scheme: esquema,
    host: 'pon',
    queryParameters: {
      'pais': p.pais,
      'album': p.album,
      'cancion': p.cancion,
      'segundos': '${p.segundos}',
      'titulo': p.titulo,
    },
  );

  static PedidoApple? pedido(Uri u) {
    if (u.scheme != esquema) return null;
    final q = u.queryParameters;
    return (
      pais: q['pais'] ?? 'us',
      album: q['album'] ?? '',
      cancion: q['cancion'] ?? '',
      segundos: int.tryParse(q['segundos'] ?? '') ?? 0,
      titulo: q['titulo'] ?? '',
    );
  }

  final AudioEngine base;
  final AppDeApple app;

  /// La app no pudo con esa: el audio de Sona para la misma cancion.
  Future<({Uri uri, Map<String, String>? cabeceras})?> Function(
    Uri uri,
    String motivo,
  )?
  respaldo;

  /// Ya no se eligio Apple: al poner otra cosa, la app se cierra.
  bool Function()? sigueApple;

  late final List<StreamSubscription<Object?>> _oye;
  final _toca = StreamController<bool>.broadcast();
  final _carga = StreamController<bool>.broadcast();
  final _va = StreamController<Duration>.broadcast();
  final _dura = StreamController<Duration>.broadcast();
  final _listo = StreamController<Duration>.broadcast();
  final _acabo = StreamController<void>.broadcast();
  final _error = StreamController<String>.broadcast();
  final _cambio = StreamController<AudioTrackTransition>.broadcast();

  bool _enApp = false;
  bool _caida = false;
  Duration _ultima = Duration.zero;
  int _n = 0;
  Uri? _esta;
  Completer<String?>? _abriendo;

  /// Que tan fuerte suena la app, de 0 a 1.
  double nivel = 0;
  bool get enApp => _enApp;

  void _aviso(({AvisoApple que, int n, String motivo}) a) {
    if (a.n != _n || !_enApp) return;
    final abriendo = _abriendo;
    if (abriendo != null) {
      if (a.que == AvisoApple.sonando || a.que == AvisoApple.pausa) {
        _abriendo = null;
        abriendo.complete(null);
        _carga.add(false);
        _toca.add(a.que == AvisoApple.sonando);
      } else {
        _abriendo = null;
        abriendo.complete(a.motivo.isEmpty ? 'fallo' : a.motivo);
      }
      return;
    }
    switch (a.que) {
      case AvisoApple.sonando || AvisoApple.pausa:
        nivel = 0;
        _toca.add(a.que == AvisoApple.sonando);
      case AvisoApple.fin:
        nivel = 0;
        _acabo.add(null);
      case AvisoApple.fallo:
        // Alguien cerro la app: queda en pausa, y al seguir se abre otra vez.
        _caida = true;
        nivel = 0;
        _toca.add(false);
    }
  }

  Future<void> _aSona(Uri uri, String motivo, Duration? desde) async {
    final n = _n;
    final r = await respaldo?.call(uri, motivo);
    if (n != _n) return;
    _enApp = false;
    nivel = 0;
    if (r == null) {
      _error.add('La app de Apple Music no pudo tocarla: $motivo');
      return;
    }
    await base.open(r.uri, httpHeaders: r.cabeceras, startPosition: desde);
  }

  @override
  Future<void> open(
    Uri streamUri, {
    Map<String, String>? httpHeaders,
    Duration? startPosition,
    bool autoPlay = true,
  }) async {
    final p = pedido(streamUri);
    // El que estaba abriendo ya no va: que nadie se quede esperando.
    _abriendo?.complete(null);
    _abriendo = null;
    _caida = false;
    _ultima = startPosition ?? Duration.zero;
    _n++;
    if (p == null) {
      if (_enApp) {
        _enApp = false;
        nivel = 0;
        sigueApple?.call() ?? false ? app.pausa() : app.suelta();
      }
      return base.open(
        streamUri,
        httpHeaders: httpHeaders,
        startPosition: startPosition,
        autoPlay: autoPlay,
      );
    }
    final n = _n;
    if (!_enApp) {
      _enApp = true;
      unawaited(base.stop().catchError((Object _) {}));
    }
    _esta = streamUri;
    _carga.add(true);
    final espera = _abriendo = Completer<String?>();
    app.pon(n, p, desde: startPosition ?? Duration.zero, toca: autoPlay);
    // La primera vez hay que abrir la app: tarda mas.
    final mal = await espera.future.timeout(
      const Duration(seconds: 40),
      onTimeout: () => 'no contesto',
    );
    if (n != _n) return;
    _abriendo = null;
    if (mal != null) await _aSona(streamUri, mal, startPosition);
  }

  /// Deja abierto el disco de la que sigue: asi empieza enseguida.
  @override
  Future<void> preloadNext(
    Uri streamUri, {
    Map<String, String>? httpHeaders,
  }) async {
    final p = pedido(streamUri);
    if (p != null) {
      if (_enApp) app.prepara(p);
      return;
    }
    if (!_enApp) await base.preloadNext(streamUri, httpHeaders: httpHeaders);
  }

  @override
  Future<bool> advanceToPreloaded({Uri? expectedUri}) async =>
      !_enApp &&
      expectedUri?.scheme != esquema &&
      await base.advanceToPreloaded(expectedUri: expectedUri);

  @override
  Future<void> play() async {
    if (_caida) return open(_esta!, startPosition: _ultima);
    _enApp ? app.sigue() : await base.play();
  }

  @override
  Future<void> pause() async => _enApp ? app.pausa() : await base.pause();

  @override
  Future<void> stop() async {
    if (!_enApp) return base.stop();
    _abriendo?.complete(null);
    _abriendo = null;
    _n++;
    _enApp = false;
    nivel = 0;
    app.pausa();
    _toca.add(false);
  }

  @override
  Future<void> seek(Duration position) async {
    if (!_enApp) return base.seek(position);
    _ultima = position;
    if (!_caida) app.ve(position);
    _va.add(position);
  }

  @override
  Future<void> setVolume(double volume01) async {
    app.volumen(volume01);
    await base.setVolume(volume01);
  }

  @override
  Future<void> recreate({Duration? resumePosition, bool? autoPlay}) async {
    final u = _esta;
    if (!_enApp || u == null) {
      return base.recreate(resumePosition: resumePosition, autoPlay: autoPlay);
    }
    await open(u, startPosition: resumePosition, autoPlay: autoPlay ?? true);
  }

  @override
  Future<void> dispose() async {
    for (final s in _oye) {
      await s.cancel();
    }
    await app.cerrar();
    await base.dispose();
    for (final StreamController<Object?> c in [
      _toca,
      _carga,
      _va,
      _dura,
      _listo,
      _acabo,
      _error,
      _cambio,
    ]) {
      unawaited(c.close());
    }
  }

  // Lo demas es del motor de Sona.
  @override
  int get instanceId => base.instanceId;
  @override
  String get activeAudioFilter => base.activeAudioFilter;
  @override
  double get volume => base.volume;
  @override
  double get loudnessTrimDb => base.loudnessTrimDb;
  @override
  String get selectedAudioDeviceId => base.selectedAudioDeviceId;
  @override
  List<AudioDevice> get currentAudioDevices => base.currentAudioDevices;
  @override
  List<String> get recentLogs => base.recentLogs;
  @override
  Future<void> initialize() => base.initialize();
  @override
  Future<void> clearPreloadedNext() => base.clearPreloadedNext();
  @override
  Future<void> setLoudnessTrimDb(double trimDb) =>
      base.setLoudnessTrimDb(trimDb);
  @override
  Future<void> setAudioFilter(String afString) => base.setAudioFilter(afString);
  @override
  Stream<List<AudioDevice>> audioDevices() => base.audioDevices();
  @override
  Future<void> setAudioDevice(String deviceId) => base.setAudioDevice(deviceId);
  @override
  Stream<bool> get playingStream => _toca.stream;
  @override
  Stream<bool> get bufferingStream => _carga.stream;
  @override
  Stream<Duration> get positionStream => _va.stream;
  @override
  Stream<Duration> get durationStream => _dura.stream;
  @override
  Stream<Duration> get bufferedStream => _listo.stream;
  @override
  Stream<void> get completedStream => _acabo.stream;
  @override
  Stream<String> get errorStream => _error.stream;
  @override
  Stream<String> get logStream => base.logStream;
  @override
  Stream<AudioTrackTransition> get trackChangedStream => _cambio.stream;
}
