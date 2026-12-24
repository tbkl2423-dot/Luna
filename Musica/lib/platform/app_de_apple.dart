/// Luna: `LunaApple.exe`, el programita que maneja la app oficial de Apple Music.
///
/// Va aparte para que un tropiezo con esa app no tumbe a Sona. Se abre con la primera cancion.
library;

import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:ytmusic_client/core/playback/motor_con_apple.dart';
import 'package:ytmusic_client/platform/registro_luna.dart';

final class AppDeAppleWindows implements AppDeApple {
  final _avisos =
      StreamController<({AvisoApple que, int n, String motivo})>.broadcast();
  final _marcha =
      StreamController<
        ({int n, Duration va, Duration dura, double nivel})
      >.broadcast();

  Process? _proceso;
  Future<void>? _abriendo;
  final List<String> _faltan = [];
  int _ultima = 0;
  double _volumen = 1;
  bool _cerrada = false;

  /// La que instala la tienda de Windows.
  @override
  bool get instalada =>
      Platform.isWindows &&
      Directory(
        '${Platform.environment['LOCALAPPDATA'] ?? '.'}\\Packages\\AppleInc.AppleMusicWin_nzyj5cx40ttqa',
      ).existsSync();

  @override
  Stream<({AvisoApple que, int n, String motivo})> get avisos => _avisos.stream;
  @override
  Stream<({int n, Duration va, Duration dura, double nivel})> get marcha =>
      _marcha.stream;

  static String limpia(String s) => s.replaceAll(RegExp(r'[\t\r\n]'), ' ');

  void _di(List<Object> partes) {
    if (_cerrada) return;
    _faltan.add(partes.map((p) => limpia('$p')).join('\t'));
    if (_proceso != null) return _manda();
    _abriendo ??= _abre();
  }

  void _manda() {
    final p = _proceso;
    if (p == null) return;
    for (final l in _faltan) {
      p.stdin.add(utf8.encode('$l\n'));
    }
    _faltan.clear();
  }

  Future<void> _abre() async {
    try {
      final p = await Process.start(
        '${File(Platform.resolvedExecutable).parent.path}\\LunaApple.exe',
        const [],
      );
      _proceso = p;
      p.stdin.done.ignore();
      p.stderr.drain<void>().ignore();
      p.stdout
          .transform(const Utf8Decoder(allowMalformed: true))
          .transform(const LineSplitter())
          .listen(lee, onDone: () => _seFue(p));
      if (_volumen != 1) _faltan.insert(0, 'vol\t$_volumen');
      _manda();
    } catch (e) {
      RegistroLuna.error('app de Apple', '$e');
      _faltan.clear();
      _nadieGuarda('sin ayudante');
      _avisos.add((que: AvisoApple.fallo, n: _ultima, motivo: 'sin ayudante'));
    } finally {
      _abriendo = null;
    }
  }

  final Map<int, Completer<String>> _guardando = {};
  int _guardada = 0;

  Future<String> _guarda(PedidoApple p, String que, String valor) {
    final n = ++_guardada;
    final listo = _guardando[n] = Completer<String>();
    _di([
      'guarda',
      n,
      p.pais,
      p.album,
      p.cancion,
      p.segundos,
      p.titulo,
      que,
      valor,
    ]);
    return listo.future
        .timeout(const Duration(seconds: 60), onTimeout: () => 'no contesto')
        .whenComplete(() => _guardando.remove(n));
  }

  @override
  Future<String> favorita(PedidoApple p, {required bool si}) =>
      _guarda(p, 'favorita', si ? '1' : '0');
  @override
  Future<String> agrega(PedidoApple p, String lista) =>
      _guarda(p, 'lista', lista);

  void _nadieGuarda(String motivo) {
    for (final c in _guardando.values) {
      if (!c.isCompleted) c.complete(motivo);
    }
  }

  void _seFue(Process p) {
    if (_proceso != p) return;
    _proceso = null;
    _nadieGuarda('se cerro');
    if (_cerrada) return;
    RegistroLuna.error('app de Apple', 'LunaApple se cerro solo');
    _avisos.add((que: AvisoApple.fallo, n: _ultima, motivo: 'se cerro'));
  }

  void lee(String linea) {
    final p = linea.split('\t');
    final n = p.length > 1 ? int.tryParse(p[1]) : null;
    if (n == null || _avisos.isClosed) return;
    if (p[0] == 'hecho') {
      final motivo = p.length > 2 ? p[2] : '';
      if (motivo.isNotEmpty) RegistroLuna.error('app de Apple', motivo);
      final c = _guardando[n];
      if (c != null && !c.isCompleted) c.complete(motivo);
      return;
    }
    if (p[0] == 'va' && p.length == 5) {
      Duration d(String s) =>
          Duration(milliseconds: ((double.tryParse(s) ?? 0) * 1000).round());
      _marcha.add((
        n: n,
        va: d(p[2]),
        dura: d(p[3]),
        nivel: double.tryParse(p[4]) ?? 0,
      ));
      return;
    }
    final que = AvisoApple.values.asNameMap()[p[0]];
    if (que == null) return;
    final motivo = p.length > 2 ? p[2] : '';
    if (que == AvisoApple.fallo &&
        motivo != 'otra' &&
        motivo != 'pantalla completa') {
      RegistroLuna.error('app de Apple', motivo.isEmpty ? 'se cerro' : motivo);
    }
    _avisos.add((que: que, n: n, motivo: motivo));
  }

  bool _lista = false;

  @override
  void abre() {
    if (_lista) return;
    _lista = true;
    _di(['abre']);
  }

  @override
  void prepara(PedidoApple p) => _di(['prepara', p.pais, p.album, p.cancion]);

  @override
  void pon(
    int n,
    PedidoApple p, {
    required Duration desde,
    required bool toca,
  }) {
    _ultima = n;
    _lista = true;
    _di([
      'pon',
      n,
      p.pais,
      p.album,
      p.cancion,
      p.segundos,
      desde.inMilliseconds / 1000,
      toca ? 1 : 0,
      p.titulo,
    ]);
  }

  // Sin el ayudante abierto no hay nada que pausar ni cerrar.
  void _siHay(List<Object> partes) {
    if (_proceso != null || _abriendo != null) _di(partes);
  }

  @override
  void sigue() => _siHay(['sigue']);
  @override
  void pausa() => _siHay(['pausa']);
  @override
  void ve(Duration a) => _siHay(['ve', a.inMilliseconds / 1000]);
  @override
  void volumen(double v) {
    if ((v - _volumen).abs() < 0.001) return;
    _volumen = v;
    _siHay(['vol', v.toStringAsFixed(3)]);
  }

  @override
  void suelta() {
    _lista = false;
    _siHay(['suelta']);
  }

  @override
  Future<void> cerrar() async {
    _cerrada = true;
    _nadieGuarda('se cerro');
    final p = _proceso;
    if (p != null) {
      // Al quedarse sin entrada, pausa la app, la devuelve a su lugar y termina.
      try {
        await p.stdin.close();
        await p.exitCode.timeout(const Duration(seconds: 2));
      } catch (_) {}
    }
    await _avisos.close();
    await _marcha.close();
  }
}
