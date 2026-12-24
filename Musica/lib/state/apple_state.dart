/// Luna: con la cuenta de Apple puesta, lo que Sona enseña y pone sale de Apple Music: busqueda, Inicio, Explorar,
/// artistas, albumes, la fila que sigue sola y el video.
///
/// Usuario (2026-12-23): «deben sacar las canciones de Apple Music, no de YT» y «tambien el modo video». El audio completo
/// de Apple lleva proteccion: cada cancion se elige con lo de Apple y se escucha con el motor de Sona.
library;

import 'dart:async';
import 'dart:math';

import 'package:ytmusic_client/core/apple/catalogo_apple.dart';
import 'package:ytmusic_client/core/innertube/models/models.dart';
import 'package:ytmusic_client/core/playback/motor_con_apple.dart';
import 'package:ytmusic_client/state/queue_state.dart';
import 'package:ytmusic_client/state/search_state.dart';

typedef ListaDeApple = ({LibraryPlaylist lista, List<Track> canciones});
typedef SeccionDeApple = ({String nombre, List<String> albumes});

final class AppleMusica {
  AppleMusica({
    required this.catalogo,
    required this._busqueda,
    required this._fila,
    Random? azar,
  }) : _azar = azar ?? Random() {
    _fila.addListener(_prepara);
  }

  final CatalogoApple catalogo;
  final SearchState _busqueda;
  final QueueState _fila;
  final Random _azar;

  bool activa = false;
  List<ListaDeApple> listas = const [];
  List<Track> repaso = const [];
  List<SeccionDeApple> secciones = const [];

  /// Ya listas para sonar, por su id de Apple. null: no se encontro.
  final Map<String, Track?> _listas = {};
  final Map<String, Future<Track?>> _buscando = {};
  final Set<String> _vestidas = {};
  final Map<String, String?> _videos = {};

  /// Luna: la app oficial de Apple Music esta instalada y se quiere oir en ella.
  bool conSuApp = false;

  /// Las que la app no pudo tocar: esas las pone Sona.
  final Set<String> sinApp = {};

  /// El numero de Apple de cada una ya lista, para abrir la app justo en ella.
  static final Map<String, String> _numeros = {};

  /// Donde esta [t] en la app de Apple Music; null si la toca Sona.
  Future<PedidoApple?> enSuApp(Track t) async =>
      !activa || !conSuApp || sinApp.contains(t.videoId) ? null : _donde(t);

  Future<PedidoApple?> _donde(Track t) async {
    var a = t;
    bool conDisco(Track x) =>
        x.album?.id?.startsWith(CatalogoApple.albumId) ?? false;
    if (!conDisco(a)) {
      final suya = await deCatalogo(
        t.title,
        t.artistLabel,
        urge: true,
      ).timeout(const Duration(seconds: 5)).catchError((Object _) => null);
      if (suya == null || !conDisco(suya)) return null;
      a = suya;
    }
    return (
      pais: catalogo.pais,
      album: a.album!.id!.substring(CatalogoApple.albumId.length),
      cancion: pendiente(a)
          ? a.videoId.substring(CatalogoApple.cancionId.length)
          : _numeros[a.videoId] ?? '',
      // La duracion guardada puede ser la del audio de Sona, que varia un poco.
      segundos: a.duration.inSeconds,
      titulo: a.title,
    );
  }

  // ---------------------------------------------------------------- guardar en la cuenta

  /// La app oficial, si esta instalada: es quien guarda en la cuenta de la persona.
  AppDeApple? app;

  /// Deja anotado el cambio en lo que Sona enseña de la cuenta. Sin [lista]: las favoritas.
  void Function(Track t, {String? lista, required bool pon})? alCambiar;
  final Map<String, bool> _cambiando = {};
  int _guardando = 0;

  static bool sonFavoritas(LibraryPlaylist l) => esDeFavoritas(l.title);
  static bool esDeFavoritas(String nombre) => const {
    'canciones favoritas',
    'favorite songs',
    'favourite songs',
  }.contains(nombre.trim().toLowerCase());

  /// Titulo entero y primer artista: otra version de la cancion es otra.
  static String exacta(String titulo, String artista) =>
      '${SearchState.llano(titulo)}|${SearchState.llano(artista.split(RegExp(r',| & ')).first)}';
  static bool _misma(Track a, Track b) =>
      a.videoId == b.videoId ||
      exacta(a.title, a.artistLabel) == exacta(b.title, b.artistLabel);

  /// Sus ids y nombres, sacados una vez por cada lectura de la cuenta: se pregunta por cada renglon que se ve.
  List<ListaDeApple>? _deCuales;
  Set<String> _favoritas = const {};

  bool esFavorita(Track t) {
    if (!identical(_deCuales, listas)) {
      _deCuales = listas;
      _favoritas = {
        for (final l in listas)
          if (sonFavoritas(l.lista))
            for (final c in l.canciones) ...[
              c.videoId,
              exacta(c.title, c.artistLabel),
            ],
      };
    }
    final k = exacta(t.title, t.artistLabel);
    return _cambiando[k] ??
        (_favoritas.contains(t.videoId) || _favoritas.contains(k));
  }

  static String _porque(String motivo) => switch (motivo) {
    'pantalla completa' =>
      'Hay algo a pantalla completa: inténtalo cuando salgas.',
    'no esta en el album' ||
    'no esta' => 'Apple Music no tiene esa canción en tu país.',
    'no esta esa playlist' =>
      'Apple Music no deja agregar canciones a esa playlist.',
    'ya esta' => 'Esa canción ya está en la playlist.',
    'sin app' =>
      'Para guardar en tu cuenta hace falta la app de Apple Music instalada.',
    _ => 'La app de Apple Music no lo guardó. Inténtalo otra vez.',
  };

  Future<String?> _pide(
    Track t,
    Future<String> Function(AppDeApple app, PedidoApple p) que,
  ) async {
    final a = app;
    if (a == null) return _porque('sin app');
    _guardando++;
    try {
      final p = await _donde(t);
      final motivo = p == null ? 'no esta' : await que(a, p);
      return motivo.isEmpty ? null : _porque(motivo);
    } catch (_) {
      return _porque('');
    } finally {
      // Si el sonido es de Sona, la app solo se abrio para esto.
      if (--_guardando == 0 && !conSuApp) a.suelta();
    }
  }

  /// Agrega o quita de las favoritas de la cuenta. null: quedo; si no, por que no.
  Future<String?> favorita(Track t, bool si, void Function() avisa) async {
    final k = exacta(t.title, t.artistLabel);
    if (_cambiando.containsKey(k))
      return null; // el clic anterior sigue en camino
    _cambiando[k] = si; // el corazon cambia de una vez
    avisa();
    final mal = await _pide(t, (a, p) => a.favorita(p, si: si));
    if (mal == null) alCambiar?.call(t, pon: si);
    _cambiando.remove(k);
    avisa();
    return mal;
  }

  Future<String?> agregaA(Track t, LibraryPlaylist lista) async {
    final suyas = listas.where((l) => l.lista.browseId == lista.browseId);
    if (suyas.any((l) => l.canciones.any((c) => _misma(c, t)))) {
      return _porque('ya esta');
    }
    final mal = await _pide(t, (a, p) => a.agrega(p, lista.title));
    if (mal == null) alCambiar?.call(t, lista: lista.title, pon: true);
    return mal;
  }

  static bool pendiente(Track t) => t.videoId.startsWith('apple:');
  static bool deApple(Track t) =>
      t.thumbnails.any((f) => f.url.contains('.mzstatic.com/'));
  static String clave(String titulo, String artista) =>
      '${SearchState.llano(sencillo(titulo))}|${SearchState.llano(artista.split(RegExp(r',| & | y | x | feat\.? ')).first)}';
  static String _clave(Track t) => clave(t.title, t.artistLabel);

  /// Sin «(feat. …)», «(Remastered)» ni «- Single».
  static String sencillo(String t) {
    final s = t
        .replaceAll('’', "'")
        .replaceAll(RegExp(r'\s*[(\[][^)\]]*[)\]]'), '')
        .replaceAll(
          RegExp(
            r'\s+-\s+.*(remaster|version|versión|single|ep$).*',
            caseSensitive: false,
          ),
          '',
        )
        .trim();
    return s.isEmpty ? t : s;
  }

  // ---------------------------------------------------------------- de Apple a algo que suena

  /// El audio de [con] con los datos de [apple].
  static Track vestir(Track con, Track apple) {
    if (pendiente(apple)) {
      _numeros[con.videoId] = apple.videoId.substring(
        CatalogoApple.cancionId.length,
      );
    }
    return Track(
      videoId: con.videoId,
      title: apple.title,
      artists: apple.artists,
      album: apple.album,
      duration: con.duration > Duration.zero ? con.duration : apple.duration,
      thumbnails: apple.thumbnails.isEmpty ? con.thumbnails : apple.thumbnails,
      explicit: apple.explicit,
      // Asi Sona no le busca video en YouTube: el de Apple se pone aparte.
      videoType: 'MUSIC_VIDEO_TYPE_ATV',
      likeStatus: con.likeStatus,
    );
  }

  /// Lista para sonar, con nombre y portada de Apple; null si no hay audio de esa cancion y ese artista.
  Future<Track?> alista(Track t, {bool urge = true}) {
    if (!pendiente(t)) return _viste(t, urge: urge);
    if (_listas.containsKey(t.videoId)) {
      return Future.value(_listas[t.videoId]);
    }
    return _buscando[t.videoId] ??= () async {
      try {
        final artista = t.artistLabel;
        final uno = artista.split(RegExp(r',| & | x ')).first.trim();
        var hallada = await _busqueda.cancion(
          t.title,
          artista,
          soloSuya: true,
          dura: t.duration,
        );
        if (hallada == null &&
            (sencillo(t.title) != t.title || uno != artista)) {
          hallada = await _busqueda.cancion(
            sencillo(t.title),
            uno,
            soloSuya: true,
            dura: t.duration,
          );
        }
        return _listas[t.videoId] = hallada == null ? null : vestir(hallada, t);
      } finally {
        unawaited(_buscando.remove(t.videoId));
      }
    }();
  }

  /// Una de tus listas que todavia trae la portada de otro lado.
  Future<Track> _viste(Track t, {required bool urge}) async {
    if (!activa || deApple(t) || !_vestidas.add(t.videoId)) return t;
    try {
      final suya = await deCatalogo(t.title, t.artistLabel, urge: urge);
      return suya == null ? t : vestir(t, suya);
    } catch (_) {
      _vestidas.remove(t.videoId);
      return t;
    }
  }

  /// Como la tiene Apple, o null si no esta esa cancion de ese artista.
  Future<Track?> deCatalogo(
    String titulo,
    String artista, {
    bool urge = false,
  }) async {
    final r = CatalogoApple.cancionesDe(
      await catalogo.buscar(
        '${sencillo(titulo)} $artista',
        'song',
        limite: 10,
        urge: urge,
      ),
    );
    return SearchState.laPedida(r, titulo, artista, otras: false) ??
        SearchState.laPedida(r, sencillo(titulo), artista, otras: false);
  }

  bool _preparando = false;

  /// Las que siguen en la fila se dejan listas antes de que les toque.
  void _prepara() {
    if (!activa || _preparando) return;
    final q = _fila.snapshot;
    final faltan = q.items
        .skip(max(0, q.currentIndex + 1))
        .take(3)
        .map((i) => i.track)
        .where(
          (t) =>
              (pendiente(t) && !(conSuApp && _listas.containsKey(t.videoId))) ||
              !(deApple(t) || _vestidas.contains(t.videoId)),
        )
        .firstOrNull;
    if (faltan == null) return;
    _preparando = true;
    unawaited(() async {
      var bien = false;
      try {
        final lista = await alista(faltan, urge: false);
        bien = true;
        if (lista == null && conSuApp) {
          // Sona no la tiene, pero la app de Apple si.
        } else if (lista == null) {
          await _fila.removeByVideoId(
            faltan.videoId,
          ); // no hay audio de esa: no estorba
        } else if (!identical(lista, faltan)) {
          await _fila.cambia(faltan.videoId, lista);
        }
      } catch (_) {
        // Sin red: se intenta otra vez cuando cambie la fila.
      } finally {
        _preparando = false;
      }
      if (bien) _prepara();
    }());
  }

  // ---------------------------------------------------------------- lo que sigue

  Iterable<Track> get _mias => [
    for (final l in listas) ...l.canciones,
    ...repaso,
  ];

  /// Lo que sigue despues de [semilla]: tus canciones de Apple (primero las de la misma lista) y lo del artista en Apple.
  Future<RadioPage> radio(Track semilla) async => RadioPage(
    tracks: [
      semilla,
      ...await _parecidas(semilla, {_clave(semilla)}),
    ],
    continuation: 'apple:mas',
  );

  Future<RadioPage> mas() async {
    final q = _fila.snapshot;
    final ya = {for (final i in q.items) _clave(i.track)};
    final candidatas = [..._mias]..shuffle(_azar);
    final semilla =
        candidatas.where((t) => !ya.contains(_clave(t))).firstOrNull ??
        q.items.lastOrNull?.track;
    if (semilla == null) return const RadioPage(tracks: []);
    final nuevas = await _parecidas(semilla, ya);
    return RadioPage(
      tracks: nuevas,
      continuation: nuevas.isEmpty ? null : 'apple:mas',
    );
  }

  Future<List<Track>> _parecidas(Track semilla, Set<String> ya) async {
    final quien = semilla.artists.firstOrNull?.name ?? semilla.artistLabel;
    bool conElla(ListaDeApple l) =>
        l.canciones.any((t) => _clave(t) == _clave(semilla));
    final cerca = [
      for (final l in listas)
        if (conElla(l)) ...l.canciones,
      ..._mias.where((t) => SearchState.mismoArtista(t.artistLabel, quien)),
    ]..shuffle(_azar);
    final lejos = [..._mias]..shuffle(_azar);
    var suyas = const <Track>[];
    try {
      suyas = await _delArtista(semilla);
    } catch (_) {} // sin el catalogo siguen las tuyas
    if (suyas.isEmpty && lejos.isEmpty) {
      suyas = CatalogoApple.cancionesDe(await catalogo.exitos('songs'));
    }
    // Dos del mismo artista por cada una de lo demas que oyes: que siga pareciendose a lo que pusiste.
    final media = suyas.length ~/ 2;
    return mezcla([
      suyas.sublist(0, media),
      suyas.sublist(media),
      cerca,
      lejos,
    ], ya);
  }

  /// Una de cada una, sin repetir. [ya] trae las que no deben salir.
  static List<Track> mezcla(
    List<List<Track>> grupos,
    Set<String> ya, {
    int cuantas = 30,
  }) {
    final salen = <Track>[];
    final vistas = {...ya};
    final largo = grupos.fold(0, (n, g) => max(n, g.length));
    for (var i = 0; i < largo && salen.length < cuantas; i++) {
      for (final g in grupos) {
        if (i < g.length && vistas.add(_clave(g[i]))) salen.add(g[i]);
      }
    }
    return salen;
  }

  Future<List<Track>> _delArtista(Track t) async {
    final id = await _idDeArtista(t.artists.firstOrNull);
    if (id == null) return const [];
    return CatalogoApple.cancionesDe(
      await catalogo.ver(id, tipo: 'song', limite: 25),
    );
  }

  Future<String?> _idDeArtista(ArtistRef? a) async {
    if (a == null || a.name.trim().isEmpty) return null;
    final id = a.id ?? '';
    if (id.startsWith(CatalogoApple.artistaId)) {
      return id.substring(CatalogoApple.artistaId.length);
    }
    final nombre = a.name.split(RegExp(r',| & ')).first.trim();
    final r = await catalogo.buscar(nombre, 'musicArtist', limite: 5);
    final suyo =
        r
            .where(
              (x) =>
                  SearchState.llano('${x['artistName']}') ==
                  SearchState.llano(nombre),
            )
            .firstOrNull ??
        r
            .where(
              (x) => SearchState.mismoArtista('${x['artistName']}', nombre),
            )
            .firstOrNull;
    return suyo == null ? null : '${suyo['artistId']}';
  }

  // ---------------------------------------------------------------- las pantallas

  FeedPlaylist _comoLista(ListaDeApple l) => FeedPlaylist(
    browseId: l.lista.browseId,
    title: l.lista.title,
    subtitle: l.lista.subtitle,
    thumbnails: l.lista.thumbnails,
  );

  /// Inicio: tus listas, lo que mas oiste y lo que Apple te recomienda en su pagina.
  Future<HomeFeed> inicio() async {
    final ids = {for (final s in secciones) ...s.albumes}.take(150).toList();
    final albumes = <String, FeedAlbum>{};
    if (ids.isNotEmpty) {
      try {
        for (final a in CatalogoApple.albumesDe(
          await catalogo.ver(ids.join(',')),
        )) {
          albumes[a.browseId] = a;
        }
      } catch (_) {} // lo tuyo sale de todos modos
    }
    final filas = [
      if (listas.isNotEmpty)
        FeedRow(
          title: 'Tus playlists de Apple Music',
          items: [for (final l in listas) _comoLista(l)],
        ),
      if (repaso.isNotEmpty)
        FeedRow(
          title: 'Lo que más escuchas',
          items: [for (final t in repaso) FeedTrack(track: t)],
        ),
      for (final s in secciones)
        FeedRow(
          title: s.nombre,
          items: [
            for (final id in s.albumes) ?albumes['${CatalogoApple.albumId}$id'],
          ],
        ),
    ].where((f) => f.items.isNotEmpty).toList();
    return HomeFeed(rows: filas.isEmpty ? (await explorar()).rows : filas);
  }

  Future<HomeFeed> explorar() async {
    final r = await Future.wait([
      catalogo.exitos('songs'),
      catalogo.exitos('albums', cuantos: 25),
      catalogo.exitos('music-videos', cuantos: 25),
    ]);
    return HomeFeed(
      rows: [
        FeedRow(
          title: 'Canciones más escuchadas',
          items: [
            for (final t in CatalogoApple.cancionesDe(r[0]))
              FeedTrack(track: t),
          ],
        ),
        FeedRow(
          title: 'Álbumes más escuchados',
          items: CatalogoApple.albumesDe(r[1]),
        ),
        FeedRow(
          title: 'Videos más vistos',
          items: [
            for (final x in r[2])
              if (CatalogoApple.cancionDe({...x, 'kind': 'music-video'})
                  case final t?)
                FeedTrack(track: t),
          ],
        ),
      ].where((f) => f.items.isNotEmpty).toList(),
    );
  }

  Future<SearchResults> buscar(String que, SearchFilter filtro) async {
    Future<List<FeedItem>> halla(SearchFilter f, int n) async => switch (f) {
      SearchFilter.songs => [
        for (final t in CatalogoApple.cancionesDe(
          await catalogo.buscar(que, 'song', limite: n),
        ))
          FeedTrack(track: t),
      ],
      SearchFilter.videos => [
        for (final t in CatalogoApple.cancionesDe(
          await catalogo.buscar(que, 'musicVideo', limite: n),
        ))
          FeedTrack(track: t),
      ],
      SearchFilter.albums => CatalogoApple.albumesDe(
        await catalogo.buscar(que, 'album', limite: n),
      ),
      SearchFilter.artists => [
        for (final a in await catalogo.buscar(que, 'musicArtist', limite: n))
          FeedArtist(
            browseId: '${CatalogoApple.artistaId}${a['artistId']}',
            name: '${a['artistName']}',
            subtitle: a['primaryGenreName'] as String?,
          ),
      ],
      _ => [
        for (final l in listas)
          if (SearchState.llano(l.lista.title).contains(SearchState.llano(que)))
            _comoLista(l),
      ],
    };
    const nombres = {
      SearchFilter.songs: 'Canciones',
      SearchFilter.artists: 'Artistas',
      SearchFilter.albums: 'Álbumes',
      SearchFilter.videos: 'Videos',
      SearchFilter.playlists: 'Tus playlists',
    };
    if (filtro != SearchFilter.all) {
      final items = await halla(filtro, 50);
      return SearchResults(
        query: que,
        filter: filtro,
        shelves: [
          if (items.isNotEmpty)
            SearchShelf(
              title: nombres[filtro]!,
              items: items,
              isVideoShelf: filtro == SearchFilter.videos,
            ),
        ],
      );
    }
    final tipos = nombres.keys.toList();
    final r = await Future.wait([
      for (final f in tipos) halla(f, f == SearchFilter.songs ? 12 : 8),
    ]);
    final canciones = r[0];
    final artista = r[1].firstOrNull;
    // Si lo escrito es el nombre de un artista, va primero.
    final esArtista =
        artista is FeedArtist &&
        SearchState.llano(artista.name) == SearchState.llano(que);
    // El catalogo publico no trae la foto del artista: va la portada de una suya.
    final conFoto = esArtista
        ? FeedArtist(
            browseId: artista.browseId,
            name: artista.name,
            subtitle: artista.subtitle,
            thumbnails:
                canciones
                    .whereType<FeedTrack>()
                    .where(
                      (c) => SearchState.mismoArtista(
                        c.track.artistLabel,
                        artista.name,
                      ),
                    )
                    .firstOrNull
                    ?.track
                    .thumbnails ??
                const [],
          )
        : null;
    return SearchResults(
      query: que,
      filter: filtro,
      topResult: conFoto ?? canciones.firstOrNull,
      topResultSubItems: esArtista ? canciones.take(3).toList() : const [],
      shelves: [
        for (final (i, f) in tipos.indexed)
          if (r[i].isNotEmpty)
            SearchShelf(
              title: nombres[f]!,
              items: r[i],
              isVideoShelf: f == SearchFilter.videos,
              showAllFilter: f == SearchFilter.playlists ? null : f,
            ),
      ],
    );
  }

  /// Lo que se va sugiriendo al escribir: tus canciones y artistas, sin preguntarle a nadie.
  List<SearchSuggestionItem> sugerencias(String escrito) {
    final que = SearchState.llano(escrito);
    if (escrito.trim().isEmpty) return const [];
    final salen = <String, String>{};
    for (final t in _mias) {
      for (final texto in [t.artistLabel, '${t.title} ${t.artistLabel}']) {
        if (SearchState.llano(texto).contains(que)) {
          salen.putIfAbsent(texto.toLowerCase(), () => texto);
        }
      }
      if (salen.length > 40) break;
    }
    final orden = salen.values.toList()
      ..sort((a, b) => a.length.compareTo(b.length));
    return [
      for (final t in orden.take(8))
        SearchSuggestionItem(
          query: t,
          runs: [SearchSuggestionRun(text: t)],
        ),
    ];
  }

  Future<List<Track>> album(String id) async => CatalogoApple.cancionesDe(
    await catalogo.ver(
      id.substring(CatalogoApple.albumId.length),
      tipo: 'song',
      limite: 200,
    ),
  );

  Future<ArtistPage?> artista(String? browseId, String nombre) async {
    final id = await _idDeArtista(ArtistRef(id: browseId, name: nombre));
    if (id == null) return null;
    final r = await Future.wait([
      catalogo.ver(id, tipo: 'song', limite: 25),
      catalogo.ver(id, tipo: 'album', limite: 100),
      catalogo.ver(id, tipo: 'musicVideo', limite: 20),
    ]);
    // La misma cancion sale una vez por cada disco en el que viene.
    final canciones = mezcla([CatalogoApple.cancionesDe(r[0])], {});
    final albumes = CatalogoApple.albumesDe(r[1])
      ..sort((a, b) => (b.album.year ?? 0).compareTo(a.album.year ?? 0));
    bool corto(FeedAlbum a) =>
        RegExp(r' - (Single|EP)$').hasMatch(a.album.name);
    return ArtistPage(
      browseId: '${CatalogoApple.artistaId}$id',
      name: '${r[0].firstOrNull?['artistName'] ?? nombre}',
      subtitle: r[0].firstOrNull?['primaryGenreName'] as String?,
      thumbnails:
          albumes.firstOrNull?.thumbnails ??
          canciones.firstOrNull?.thumbnails ??
          const [],
      topSongs: canciones,
      shelves: [
        FeedRow(
          title: 'Álbumes',
          items: albumes.where((a) => !corto(a)).toList(),
        ),
        FeedRow(title: 'Sencillos y EP', items: albumes.where(corto).toList()),
        FeedRow(
          title: 'Videos',
          items: [
            for (final t in CatalogoApple.cancionesDe(r[2]))
              FeedTrack(track: t),
          ],
        ),
      ].where((f) => f.items.isNotEmpty).toList(),
    );
  }

  /// Lo del artista, para «Relacionado».
  Future<HomeFeed> relacionado(Track t) async {
    final a = await artista(t.artists.firstOrNull?.id, t.artistLabel);
    return HomeFeed(
      rows: [
        if (a != null && a.topSongs.isNotEmpty)
          FeedRow(
            title: 'Más de ${a.name}',
            items: [for (final x in a.topSongs) FeedTrack(track: x)],
          ),
        ...?a?.shelves,
      ],
    );
  }

  // ---------------------------------------------------------------- el video

  /// El fragmento oficial del video en Apple (sin proteccion, para repetirlo de fondo); null si Apple no lo tiene.
  Future<String?> video(Track t) async {
    final k = _clave(t);
    if (_videos.containsKey(k)) return _videos[k];
    final r = await catalogo.buscar(
      '${sencillo(t.title)} ${t.artists.firstOrNull?.name ?? t.artistLabel}',
      'musicVideo',
      limite: 15,
    );
    return _videos[k] = elVideo(r, t.title, t.artistLabel);
  }

  static String? elVideo(
    List<Map<String, dynamic>> r,
    String titulo,
    String artista,
  ) {
    final nombre = SearchState.llano(sencillo(titulo));
    final otro = RegExp(
      r'lyric|letra|live|en vivo|directo|visuali[sz]er|remix|trailer|behind|making',
      caseSensitive: false,
    );
    final suyos = [
      for (final v in r)
        if ('${v['previewUrl'] ?? ''}'.startsWith('https://') &&
            SearchState.mismoArtista('${v['artistName']}', artista) &&
            SearchState.llano(sencillo('${v['trackName']}')) == nombre)
          v,
    ];
    // Primero el videoclip; en vivo o con letra, solo si no hay otro.
    final v =
        suyos.where((v) => !otro.hasMatch('${v['trackName']}')).firstOrNull ??
        suyos.firstOrNull;
    return v?['previewUrl'] as String?;
  }

  void dispose() => _fila.removeListener(_prepara);
}
