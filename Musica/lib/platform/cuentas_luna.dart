/// Las listas de otras cuentas de musica (Apple Music, Spotify...) dentro de la Biblioteca de Sona.
///
/// Luna las copia de la pagina oficial a `luna_cuentas_musica.json`: solo nombres de listas, canciones y artistas.
/// Aqui se busca cada cancion en el catalogo de Sona, y desde ahi todo es de Sona: audio, letra, video y fila. Lo ya
/// encontrado se guarda para no buscarlo dos veces.
library;

import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:ytmusic_client/core/playback/motor_con_apple.dart';
import 'package:ytmusic_client/platform/registro_luna.dart';
import 'package:ytmusic_client/state/analytics_state.dart';
import 'package:ytmusic_client/state/app_state.dart';
import 'package:ytmusic_client/state/apple_state.dart';
import 'package:ytmusic_client/state/models/models.dart';
import 'package:ytmusic_client/ui/escritorio.dart';

typedef CancionAjena = ({String titulo, String artista});
typedef ListaAjena = ({String id, String nombre, List<CancionAjena> canciones});
typedef CuentaAjena = ({
  String id,
  String nombre,
  String aviso,
  List<ListaAjena> listas,
  RepasoAjeno? repaso,
  List<SeccionDeApple> inicio,
});

final class CuentasLuna {
  CuentasLuna(this._app);

  final AppState _app;
  static File _archivo(String n) =>
      File('${Escritorio.archivo.parent.path}\\$n');
  final File _origen = _archivo('luna_cuentas_musica.json');
  final File _guardado = _archivo('luna_cuentas_halladas.json');

  List<CuentaAjena> _cuentas = const [];

  /// null: ya se busco y Sona no la tiene de ese artista (se vuelve a intentar la proxima vez que se abra).
  final Map<String, Track?> _halladas = {};
  DateTime? _leido;
  bool _buscando = false;
  bool _segunda = false;

  static String clave(CancionAjena c) =>
      '${c.titulo.trim().toLowerCase()}|${c.artista.trim().toLowerCase()}';

  void seguir() {
    try {
      (jsonDecode(_guardado.readAsStringSync()) as Map).forEach(
        (k, v) => _halladas['$k'] = v is Map ? cancionDe(v) : null,
      );
    } catch (_) {} // todavia no hay nada guardado
    _app.apple.alCambiar = _anota;
    Escritorio.cuenta.addListener(_publica);
    _publica();
    _mira();
    Timer.periodic(const Duration(seconds: 2), (_) => _mira());
  }

  /// Lo que se acaba de guardar en Apple Music se ve de una vez, sin volver a leer la pagina.
  void _anota(Track t, {String? lista, required bool pon}) {
    try {
      final todo = jsonDecode(_origen.readAsStringSync()) as Map;
      anotaEn(
        ((todo['apple'] as Map)['listas'] ??= <Object?>[]) as List,
        t,
        lista: lista,
        pon: pon,
        misma: (c) => _halladas[clave(c)]?.videoId == t.videoId,
      );
      if (pon && !AppleMusica.pendiente(t)) {
        _halladas[clave((titulo: t.title, artista: t.artistLabel))] = t;
        _guarda();
      }
      final texto = jsonEncode(todo);
      (File(
        '${_origen.path}.sona',
      )..writeAsStringSync(texto)).renameSync(_origen.path);
      _cuentas = cuentasDe(texto);
      _leido = _origen.statSync().modified;
    } catch (e) {
      RegistroLuna.error('cuentas', '$e');
    }
    _publica();
    if (!_buscando) unawaited(_busca());
  }

  static void anotaEn(
    List<Object?> listas,
    Track t, {
    required String? lista,
    required bool pon,
    required bool Function(CancionAjena c) misma,
  }) {
    var esa = listas
        .cast<Map<Object?, Object?>>()
        .where(
          (l) => lista == null
              ? AppleMusica.esDeFavoritas('${l['nombre']}')
              : l['nombre'] == lista,
        )
        .firstOrNull;
    if (esa == null) {
      if (!pon) return;
      esa = {
        'nombre': lista ?? 'Canciones favoritas',
        'canciones': <Object?>[],
      };
      listas.add(esa);
    }
    final canciones = esa['canciones']! as List
      ..removeWhere(
        (x) =>
            misma((titulo: '${x[0]}', artista: '${x[1]}')) ||
            AppleMusica.exacta('${x[0]}', '${x[1]}') ==
                AppleMusica.exacta(t.title, t.artistLabel),
      );
    if (!pon) return;
    final esta = [t.title, t.artistLabel];
    // Como las enseña Apple: las favoritas nuevas arriba, en una playlist al final.
    lista == null ? canciones.insert(0, esta) : canciones.add(esta);
  }

  void _mira() {
    // En el escritorio Musica la app de Apple espera ya abierta: en frio tarda mas de 6 s en sonar.
    if (_app.playback.motor case final MotorConApple m
        when _app.apple.conSuApp && Escritorio.estilo.value.visible) {
      m.app.abre();
    }
    try {
      final f = _origen.statSync();
      if (f.type == FileSystemEntityType.notFound) return;
      if (f.modified != _leido) {
        _cuentas = cuentasDe(_origen.readAsStringSync());
        _leido = f.modified;
        _publica();
      }
    } catch (_) {
      return; // Luna lo esta escribiendo: en dos segundos se vuelve a mirar
    }
    if (!_buscando && Escritorio.estilo.value.visible) unawaited(_busca());
  }

  static List<CuentaAjena> cuentasDe(String texto) => [
    for (final MapEntry(key: id, value: c)
        in (jsonDecode(texto) as Map).entries)
      (
        id: '$id',
        nombre: '${c['nombre']}',
        aviso: '${c['aviso'] ?? ''}',
        listas: [
          for (final (n, l) in ((c['listas'] ?? const []) as List).indexed)
            (
              id: 'LUNA:$id:$n:${l['nombre']}',
              nombre: '${l['nombre']}',
              canciones: [
                for (final x in l['canciones'] as List)
                  (titulo: '${x[0]}', artista: '${x[1]}'),
              ],
            ),
        ],
        repaso: _repasoDe(c['repaso']),
        inicio: [
          for (final s in (c['inicio'] ?? const []) as List)
            (nombre: '${s[0]}', albumes: [for (final a in s[1] as List) '$a']),
        ],
      ),
  ];

  static RepasoAjeno? _repasoDe(Object? r) => r is! Map || r['anio'] == null
      ? null
      : (
          anio: '${r['anio']}',
          leido: '${r['leido'] ?? ''}',
          artistas: [
            for (final x in r['artistas'] as List)
              (nombre: '${x[0]}', minutos: x[1] as int),
          ],
          canciones: [
            for (final x in r['canciones'] as List)
              (
                titulo: '${x[0]}',
                artista: '${x[1]}',
                veces: x[2] as int,
                track: null,
              ),
          ],
          listas: [
            for (final x in r['playlists'] as List)
              (nombre: '${x[0]}', minutos: x[1] as int),
          ],
          generos: [for (final x in r['generos'] as List) '$x'],
        );

  static List<CancionAjena> _delRepaso(CuentaAjena? c) => [
    for (final x in c?.repaso?.canciones ?? const [])
      (titulo: x.titulo, artista: x.artista),
  ];

  /// Las Estadisticas: cada cuenta conectada, con lo que ella misma conto del año.
  void _publicaEstadisticas() {
    final puesta = _elegida;
    _app.ponerCuentasDeMusica([
      for (final c in [
        ..._cuentas,
        if (puesta != null && !_cuentas.any((c) => c.id == puesta.id)) puesta,
      ])
        (
          id: c.id,
          nombre: c.nombre,
          repaso: switch (c.repaso) {
            null => null,
            final r => (
              anio: r.anio,
              leido: r.leido,
              artistas: r.artistas,
              canciones: [
                for (final x in r.canciones)
                  (
                    titulo: x.titulo,
                    artista: x.artista,
                    veces: x.veces,
                    track:
                        _halladas[clave((
                          titulo: x.titulo,
                          artista: x.artista,
                        ))],
                  ),
              ],
              listas: r.listas,
              generos: r.generos,
            ),
          },
        ),
    ], puesta?.id);
  }

  /// La que se eligio en el menu de cuentas; null si es la de YouTube.
  CuentaAjena? get _elegida {
    final id = Escritorio.cuenta.value;
    if (id.isEmpty) return null;
    return _cuentas.where((c) => c.id == id).firstOrNull ??
        (
          id: id,
          nombre:
              Escritorio.otrasCuentas()
                  .where((c) => c.id == id)
                  .firstOrNull
                  ?.nombre ??
              id,
          aviso: 'Conectando con tu cuenta…',
          listas: const [],
          repaso: null,
          inicio: const [],
        );
  }

  void _publica() {
    _publicaEstadisticas();
    final c = _elegida;
    if (c?.id != 'apple') _app.ponerApple(activa: false);
    if (c == null) return _app.library.ponerCuentaAjena(null, const {});
    final canciones = <String, List<Track>>{};
    final listas = <LibraryPlaylist>[];
    for (final l in c.listas) {
      final vistos = <String>{};
      final suyas = canciones[l.id] = [
        for (final x in l.canciones)
          if (_halladas[clave(x)] case final t? when vistos.add(t.videoId))
            c.id == 'apple' ? _conSuNombre(x, t) : t,
      ];
      final faltan = l.canciones.any((x) => !_halladas.containsKey(clave(x)));
      listas.add(
        LibraryPlaylist(
          browseId: l.id,
          title: l.nombre,
          subtitle: faltan
              ? 'Preparando: ${suyas.length} de ${l.canciones.length}'
              : '${suyas.length} canciones',
          thumbnails: suyas.firstOrNull?.thumbnails ?? const [],
          isEditable: false,
        ),
      );
    }
    _app.library.ponerCuentaAjena((
      cuenta: c.nombre,
      aviso: c.aviso,
      listas: listas,
    ), canciones);
    if (c.id != 'apple') return;
    _app.ponerApple(
      activa: true,
      listas: [
        for (final l in listas)
          if (canciones[l.browseId]!.isNotEmpty)
            (lista: l, canciones: canciones[l.browseId]!),
      ],
      repaso: [
        for (final x in _delRepaso(c))
          if (_halladas[clave(x)] case final t?) _conSuNombre(x, t),
      ],
      secciones: c.inicio,
      pais: pais(Platform.localeName),
    );
  }

  /// «es_MX» y «es-MX»: mx. La tienda de Apple es por pais.
  static String pais(String idioma) =>
      RegExp(r'[-_]([A-Za-z]{2})\b').firstMatch(idioma)?[1]?.toLowerCase() ??
      'us';

  /// Con el titulo y el artista que trae la cuenta, no los del video de YouTube.
  static Track _conSuNombre(CancionAjena x, Track t) => AppleMusica.deApple(t)
      ? t
      : AppleMusica.vestir(
          t,
          Track(
            videoId: t.videoId,
            title: x.titulo,
            artists: [ArtistRef(name: x.artista)],
          ),
        );

  final Set<String> _sinPortada = {};

  /// Las que todavia traen la portada de otro lado: de a poco, para no cansar a Apple.
  Future<bool> _viste() async {
    if (!_app.apple.activa) return false;
    for (final l in _elegida?.listas ?? const <ListaAjena>[]) {
      for (final x in l.canciones) {
        final k = clave(x);
        final t = _halladas[k];
        if (t == null || AppleMusica.deApple(t) || !_sinPortada.add(k))
          continue;
        try {
          final suya = await _app.apple.deCatalogo(x.titulo, x.artista);
          if (suya != null) _halladas[k] = AppleMusica.vestir(t, suya);
        } catch (_) {
          await Future<void>.delayed(const Duration(seconds: 30));
        }
        return true;
      }
    }
    return false;
  }

  /// La que sigue: primero las de la lista abierta.
  CancionAjena? _siguiente() {
    final abierta = _app.library.activePlaylist?.browseId;
    final listas = _elegida?.listas ?? const <ListaAjena>[];
    for (final l in [
      ...listas.where((l) => l.id == abierta),
      (id: '', nombre: '', canciones: _delRepaso(_elegida)),
      // Unas cuantas de cada una antes que una entera: todas sirven pronto.
      for (final l in listas)
        (id: l.id, nombre: l.nombre, canciones: l.canciones.take(8).toList()),
      ...listas,
    ]) {
      for (final x in l.canciones) {
        if (!_halladas.containsKey(clave(x))) return x;
      }
    }
    return null;
  }

  /// Tal cual y, si no sale, sin los agregados: «(Remastered)», «(feat. ...)», el segundo artista.
  Future<Track?> _halla(CancionAjena x) async =>
      await _app.search.cancion(
        x.titulo,
        x.artista,
        soloSuya: true,
        artistaPrimero: _segunda,
      ) ??
      switch (sencilla(x)) {
        final s when s != x => await _app.search.cancion(
          s.titulo,
          s.artista,
          soloSuya: true,
          artistaPrimero: _segunda,
        ),
        _ => null,
      };

  static CancionAjena sencilla(CancionAjena x) {
    final t = x.titulo
        .replaceAll('’', "'")
        .replaceAll(RegExp(r'\s*[(\[][^)\]]*[)\]]'), '')
        .replaceAll(
          RegExp(
            r'\s+-\s+.*(remaster|version|versión|live|en vivo).*',
            caseSensitive: false,
          ),
          '',
        )
        .trim();
    final a = x.artista.split(RegExp(r',| & | y | feat\.? ')).first.trim();
    return (
      titulo: t.isEmpty ? x.titulo : t,
      artista: a.isEmpty ? x.artista : a,
    );
  }

  Future<void> _busca() async {
    _buscando = true;
    var nuevas = 0, espera = 20;
    try {
      while (Escritorio.estilo.value.visible) {
        final x = _siguiente();
        if (x == null) {
          // YouTube no siempre contesta igual: las que no salieron se buscan una vez mas, con el artista primero.
          if (_segunda) {
            if (!await _viste()) break;
            if (++nuevas % 10 == 0) {
              _publica();
              _guarda();
            }
            continue;
          }
          _segunda = true;
          _halladas.removeWhere((_, t) => t == null);
          continue;
        }
        try {
          _halladas[clave(x)] = await _halla(x);
          espera = 20;
        } catch (e) {
          // Sin red, o YouTube pide calma: se espera cada vez mas.
          if (espera == 20) RegistroLuna.error('cuentas', '$e');
          if (espera > 600) break;
          await Future<void>.delayed(Duration(seconds: espera));
          espera *= 2;
          continue;
        }
        if (++nuevas % 5 == 0) _publica();
        if (nuevas % 25 == 0) _guarda();
        await Future<void>.delayed(const Duration(milliseconds: 350));
      }
    } finally {
      if (nuevas > 0) {
        _publica();
        _guarda();
      }
      _buscando = false;
    }
  }

  void _guarda() {
    try {
      (File('${_guardado.path}.tmp')..writeAsStringSync(
            jsonEncode({
              for (final e in _halladas.entries)
                if (e.value case final t?) e.key: datosDe(t),
            }),
          ))
          .renameSync(_guardado.path);
    } catch (_) {}
  }

  static Map<String, Object?> datosDe(Track t) => {
    'id': t.videoId,
    'titulo': t.title,
    'artistas': [
      for (final a in t.artists) [a.name, a.id],
    ],
    'album': t.album == null ? null : [t.album!.name, t.album!.id],
    'dura': t.duration.inSeconds,
    'tipo': t.videoType,
    'fotos': [
      for (final f in t.thumbnails) [f.url, f.width, f.height],
    ],
  };

  static Track cancionDe(Map<Object?, Object?> d) => Track(
    videoId: d['id']! as String,
    title: d['titulo']! as String,
    artists: [
      for (final a in d['artistas']! as List)
        ArtistRef(name: a[0] as String, id: a[1] as String?),
    ],
    album: switch (d['album']) {
      [final String nombre, final String? id] => AlbumRef(name: nombre, id: id),
      _ => null,
    },
    duration: Duration(seconds: d['dura']! as int),
    videoType: d['tipo'] as String?,
    thumbnails: [
      for (final f in d['fotos']! as List)
        Thumbnail(url: f[0] as String, width: f[1] as int, height: f[2] as int),
    ],
  );
}
