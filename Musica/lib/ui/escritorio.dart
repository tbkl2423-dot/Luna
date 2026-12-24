/// Modo escritorio de Luna: cada parte de Sona es una pieza suelta sobre el escritorio de Moon.
///
/// Los estilos y lugares salen de `luna_musica_piezas.json`, que escribe Moon. Sona solo lo lee.
library;

import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';

enum Pieza { buscador, pantalla, sonando, reproductor, cola }

/// Como se ven y donde van las piezas. Lo que falte o este mal escrito se queda como viene de fabrica.
final class EstiloPiezas {
  const EstiloPiezas([this._datos = const {}]);

  final Map<String, dynamic> _datos;

  static double? _num(Object? v, double min, double max) =>
      v is num && v.isFinite ? v.toDouble().clamp(min, max) : null;

  Color get cristal {
    final hex = _datos['color'];
    final rgb = hex is String && RegExp(r'^#[0-9a-fA-F]{6}$').hasMatch(hex)
        ? int.parse(hex.substring(1), radix: 16)
        : 0x0B0B0E;
    final opaco = _num(_datos['opaco'], 0, 100) ?? 85;
    return Color(0xFF000000 | rgb).withValues(alpha: opaco / 100);
  }

  /// Moon la esconde en los escritorios que no son el de musica.
  bool get visible => _datos['visible'] != false;

  double get radio => _num(_datos['radio'], 0, 46) ?? 18;
  double get texto => _num(_datos['texto'], 70, 160) ?? 100;

  Map<String, dynamic> _de(Pieza p) {
    final todas = _datos['piezas'];
    final una = todas is Map ? todas[p.name] : null;
    return una is Map ? una.cast<String, dynamic>() : const {};
  }

  bool ver(Pieza p) => _de(p)['ver'] != false;

  /// Inicio, Explorar, Biblioteca... van repartidos en el buscador y el reproductor; Moon los puede esconder.
  bool get verOpciones {
    final todas = _datos['piezas'];
    final menu = todas is Map ? todas['menu'] : null;
    return menu is! Map || menu['ver'] != false;
  }

  /// El lugar de una pieza, siempre dentro de [area].
  Rect lugar(Pieza p, Size area) {
    final centro = area.width / 2;
    final abajo = area.height - 24;
    final fabrica = switch (p) {
      Pieza.buscador => Rect.fromLTWH(centro - 480, 20, 960, 72),
      Pieza.pantalla => Rect.fromLTWH(
        centro - 480,
        104,
        960,
        area.height - 244,
      ),
      Pieza.sonando => Rect.fromLTWH(
        centro - 620,
        104,
        1240,
        area.height - 244,
      ),
      Pieza.reproductor => Rect.fromLTWH(centro - 620, abajo - 92, 1240, 92),
      Pieza.cola => Rect.fromLTWH(
        area.width - 364,
        104,
        340,
        area.height - 244,
      ),
    };
    final d = _de(p);
    final minimo = switch (p) {
      Pieza.buscador => const Size(480, 72),
      Pieza.reproductor => const Size(720, 92),
      Pieza.cola => const Size(300, 260),
      _ => const Size(480, 320),
    };
    final fijo = p == Pieza.buscador || p == Pieza.reproductor;
    final ancho = _num(d['ancho'], 0, 9999) ?? fabrica.width;
    final alto = fijo
        ? fabrica.height
        : (_num(d['alto'], 0, 9999) ?? fabrica.height);
    double cabe(double v, double min, double max) =>
        max <= min ? max : v.clamp(min, max);
    final w = cabe(ancho, minimo.width, area.width);
    final h = cabe(alto, minimo.height, area.height);
    // `dx` y `dy`: cuanto la corrio Moon de su lugar, en centesimas de la pantalla.
    final dx = (_num(d['dx'], -100, 100) ?? 0) / 100 * area.width;
    final dy = (_num(d['dy'], -100, 100) ?? 0) / 100 * area.height;
    return Rect.fromLTWH(
      ((_num(d['x'], 0, 9999) ?? fabrica.left) + dx).clamp(0.0, area.width - w),
      ((_num(d['y'], 0, 9999) ?? fabrica.top) + dy).clamp(0.0, area.height - h),
      w,
      h,
    );
  }
}

abstract final class Escritorio {
  static const MethodChannel _canal = MethodChannel('luna/escritorio');

  /// Se decide una vez al arrancar, con `--escritorio`.
  static bool activo = false;

  static final ValueNotifier<EstiloPiezas> estilo = ValueNotifier(
    const EstiloPiezas(),
  );

  /// Ventanas emergentes abiertas (cuentas, menus, playlists): se ven en todo el escritorio.
  static final ValueNotifier<int> emergentes = ValueNotifier<int>(0);

  /// Arrastrando algo de una pieza a otra.
  static final ValueNotifier<bool> arrastre = ValueNotifier<bool>(false);

  /// El buscador, encima de los programas: lo pide la barra musical de Moon fuera del escritorio Musica.
  static final ValueNotifier<bool> encima = ValueNotifier<bool>(false);

  /// Sube cada vez que Moon pide escribir en el buscador.
  static final ValueNotifier<int> pideBuscar = ValueNotifier<int>(0);

  /// De que cuenta es la Biblioteca: vacio, la de YouTube de Sona; si no, «apple», «spotify»...
  static final ValueNotifier<String> cuenta = ValueNotifier<String>('');

  /// Se eligio una cuenta: a la Biblioteca.
  static final ValueNotifier<int> pideBiblioteca = ValueNotifier<int>(0);

  /// Moon pide el menu de cuentas.
  static final ValueNotifier<int> pideCuentas = ValueNotifier<int>(0);

  static File get _cuentaElegida =>
      File('${archivo.parent.path}\\luna_cuenta_elegida.json');

  static void elegirCuenta(String id) {
    cuenta.value = id;
    pideBiblioteca.value++;
    try {
      _cuentaElegida.writeAsStringSync(jsonEncode({'id': id}));
    } catch (_) {}
  }

  static bool get seVe => estilo.value.visible || encima.value;
  static final NavigatorObserver observador = _Observador();

  static final File archivo = File(
    '${Platform.environment['LOCALAPPDATA'] ?? '.'}\\Norbanner\\luna_musica_piezas.json',
  );
  static DateTime? _leido;

  /// Las otras plataformas que Luna sabe manejar en esta PC, y si ya tienen cuenta. Solo en el escritorio.
  static List<({String id, String nombre, bool conectada})> otrasCuentas([
    String? texto,
  ]) {
    if (texto == null && !activo) return const [];
    try {
      final d = jsonDecode(
        texto ??
            File('${archivo.parent.path}\\luna_explorar.json')
                .readAsStringSync(),
      );
      return [
        for (final p in (d as Map)['plataformas'] as List)
          if (p case {'id': final String id, 'nombre': final String nombre}
              // «ytmusic» es la misma cuenta de Google que ya usa Sona.
              when id != 'sona' && id != 'ytmusic')
            (id: id, nombre: nombre, conectada: p['sesion'] == true),
      ];
    } catch (_) {
      return const [];
    }
  }

  /// Moon se lo pasa a Luna: la pagina oficial para entrar si falta, y luego copia sus listas a la Biblioteca de Sona.
  static void otraCuenta(String id, {required bool conectada}) {
    elegirCuenta(id);
    try {
      final f = File('${archivo.parent.path}\\luna_musica_pide.json');
      (File('${f.path}.tmp')..writeAsStringSync(
            jsonEncode({
              'n': DateTime.now().millisecondsSinceEpoch,
              'orden': conectada ? 'plataforma' : 'cuenta',
              'id': id,
            }),
          ))
          .renameSync(f.path);
    } catch (_) {}
  }

  static void iniciar() {
    activo = true;
    leer();
    try {
      cuenta.value =
          '${(jsonDecode(_cuentaElegida.readAsStringSync()) as Map)['id']}';
    } catch (_) {} // nunca se ha elegido otra
    encima.addListener(() => _canal.invokeMethod<void>('encima', encima.value));
    // Al llegar al escritorio Musica ya no hace falta que tape nada.
    estilo.addListener(() {
      if (estilo.value.visible) encima.value = false;
    });
    Timer.periodic(const Duration(seconds: 1), (_) => leer());
  }

  static void leer() {
    try {
      final info = archivo.statSync();
      if (info.type == FileSystemEntityType.notFound) {
        if (_leido != null) estilo.value = const EstiloPiezas();
        _leido = null;
        return;
      }
      if (info.modified == _leido) return;
      final datos = jsonDecode(
        archivo.readAsStringSync().replaceFirst('\uFEFF', ''),
      );
      _leido = info.modified;
      if (datos is Map<String, dynamic>) estilo.value = EstiloPiezas(datos);
    } catch (_) {
      // A medio escribir: se vuelve a intentar en la siguiente vuelta.
    }
  }

  /// Que la ventana reciba lo que se escribe.
  static Future<void> enfocar() => _canal.invokeMethod<void>('enfocar');

  static List<int>? _zonas;

  /// Las partes de la ventana que existen; por lo demas pasan los clics al escritorio.
  static void zonas(List<Rect> partes) {
    final todo = seVe && (emergentes.value > 0 || arrastre.value);
    final nuevas = [
      if (!todo) ...[
        estilo.value.radio.round(),
        for (final r in partes) ...[
          r.left.floor(),
          r.top.floor(),
          r.right.ceil(),
          r.bottom.ceil(),
        ],
      ],
    ];
    final antes = _zonas;
    if (antes != null &&
        antes.length == nuevas.length &&
        Iterable<int>.generate(antes.length)
            .every((i) => antes[i] == nuevas[i])) {
      return;
    }
    _zonas = nuevas;
    _canal.invokeMethod<void>('zonas', nuevas);
  }
}

final class _Observador extends NavigatorObserver {
  void _suma(int n) => WidgetsBinding.instance.addPostFrameCallback(
    (_) => Escritorio.emergentes.value += n,
  );

  @override
  void didPush(Route<dynamic> route, Route<dynamic>? previousRoute) {
    if (previousRoute != null) _suma(1);
  }

  @override
  void didPop(Route<dynamic> route, Route<dynamic>? previousRoute) => _suma(-1);

  @override
  void didRemove(Route<dynamic> route, Route<dynamic>? previousRoute) =>
      _suma(-1);
}

/// Una parte de Sona suelta en el escritorio, con el cristal de Moon.
final class PiezaSuelta extends StatelessWidget {
  const PiezaSuelta({super.key, required this.lugar, required this.child});

  final Rect lugar;
  final Widget child;

  @override
  Widget build(BuildContext context) {
    final e = Escritorio.estilo.value;
    return Positioned.fromRect(
      rect: lugar,
      child: MediaQuery(
        data: MediaQuery.of(context).copyWith(
          size: lugar.size,
          textScaler: TextScaler.linear(e.texto / 100),
        ),
        child: Container(
          decoration: BoxDecoration(
            // Encima de un programa, el cristal dejaria leer lo de atras.
            color: Escritorio.encima.value
                ? e.cristal.withValues(alpha: 0.98)
                : e.cristal,
            borderRadius: BorderRadius.circular(e.radio),
            border: Border.all(color: const Color(0x14FFFFFF)),
          ),
          clipBehavior: Clip.antiAlias,
          child: child,
        ),
      ),
    );
  }
}
