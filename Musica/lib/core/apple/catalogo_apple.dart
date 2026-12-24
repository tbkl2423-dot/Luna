/// Luna: el catalogo publico de Apple Music (iTunes Search y las listas de exitos), sin cuenta ni clave.
///
/// De aqui salen los nombres, portadas, albumes, artistas y el fragmento oficial de cada video. El audio completo de Apple
/// lleva proteccion y no se toca.
library;

import 'dart:async';
import 'dart:convert';

import 'package:http/http.dart' as http;
import 'package:ytmusic_client/core/innertube/models/models.dart';

final class CatalogoApple {
  CatalogoApple(this._cliente, {this.pais = 'us', DateTime Function()? ahora})
    : _ahora = ahora ?? DateTime.now;

  static const cancionId = 'apple:cancion:';
  static const albumId = 'apple:album:';
  static const artistaId = 'apple:artista:';

  final http.Client _cliente;
  final DateTime Function() _ahora;
  String pais;

  /// Apple pide no pasar de unas 20 preguntas por minuto: lo que no urge deja lugar a lo que la persona toca.
  final List<DateTime> _hechas = [];
  final Map<Uri, Future<List<Map<String, dynamic>>>> _sabidas = {};

  Future<void> _turno(bool urge) async {
    while (true) {
      final t = _ahora();
      _hechas.removeWhere((h) => t.difference(h).inSeconds >= 60);
      if (_hechas.length < (urge ? 19 : 12)) break;
      await Future<void>.delayed(
        Duration(seconds: 61 - t.difference(_hechas.first).inSeconds),
      );
    }
    _hechas.add(_ahora());
  }

  Future<List<Map<String, dynamic>>> _pide(Uri u, {bool urge = true}) {
    final ya = _sabidas[u];
    if (ya != null) return ya;
    if (_sabidas.length > 300) _sabidas.clear();
    final nueva = _sabidas[u] = () async {
      if (u.host == 'itunes.apple.com') await _turno(urge);
      final r = await _cliente.get(u).timeout(const Duration(seconds: 15));
      if (r.statusCode != 200) {
        throw http.ClientException('Apple contesto ${r.statusCode}', u);
      }
      final d = jsonDecode(utf8.decode(r.bodyBytes)) as Map<String, dynamic>;
      final lista = (d['feed'] is Map ? (d['feed'] as Map)['results'] : null);
      return ((lista ?? d['results'] ?? const []) as List)
          .cast<Map<String, dynamic>>();
    }();
    nueva.then<void>((_) {}, onError: (Object _) => _sabidas.remove(u));
    return nueva;
  }

  Future<List<Map<String, dynamic>>> buscar(
    String que,
    String tipo, {
    int limite = 25,
    bool urge = true,
  }) => _pide(
    Uri.https('itunes.apple.com', '/search', {
      'term': que,
      'country': pais,
      'media': 'music',
      'entity': tipo,
      'limit': '$limite',
    }),
    urge: urge,
  );

  Future<List<Map<String, dynamic>>> ver(
    String ids, {
    String? tipo,
    int limite = 50,
    bool urge = true,
  }) => _pide(
    Uri.https('itunes.apple.com', '/lookup', {
      'id': ids,
      'country': pais,
      'entity': ?tipo,
      if (tipo != null) 'limit': '$limite',
    }),
    urge: urge,
  );

  /// Lo mas escuchado del pais: «songs», «albums» o «music-videos».
  Future<List<Map<String, dynamic>>> exitos(String que, {int cuantos = 50}) =>
      _pide(
        Uri.https(
          'rss.marketingtools.apple.com',
          '/api/v2/$pais/music/most-played/$cuantos/$que.json',
        ),
      );

  static List<Thumbnail> fotos(Map<String, dynamic> r) {
    final url = '${r['artworkUrl100'] ?? ''}';
    if (!url.startsWith('https://')) return const [];
    final video = url.endsWith('mv.jpg');
    return [
      Thumbnail(
        url: url.replaceFirst(
          RegExp(r'/\d+x\d+(bb|mv)\.\w+$'),
          video ? '/640x360mv.jpg' : '/600x600bb.jpg',
        ),
        width: video ? 640 : 600,
        height: video ? 360 : 600,
      ),
    ];
  }

  static String _n(Object? id) => id == null ? '' : '$id';

  static ArtistRef artistaDe(Map<String, dynamic> r) => ArtistRef(
    name: '${r['artistName'] ?? ''}',
    id: _n(r['artistId']).isEmpty ? null : '$artistaId${_n(r['artistId'])}',
  );

  /// Una cancion de Apple. Su `videoId` todavia no se puede tocar: `AppleMusica.alista` le busca el audio.
  static Track? cancionDe(Map<String, dynamic> r) {
    final id = _n(r['trackId'] ?? r['id']);
    final titulo = '${r['trackName'] ?? r['name'] ?? ''}';
    if (id.isEmpty || titulo.isEmpty) return null;
    final album = '${r['collectionName'] ?? ''}';
    final deAlbum = _n(r['collectionId']);
    final esVideo = '${r['kind']}'.contains('ideo');
    return Track(
      videoId: '$cancionId$id',
      title: titulo,
      artists: [artistaDe(r)],
      album: album.isEmpty
          ? null
          : AlbumRef(
              name: album,
              id: deAlbum.isEmpty ? null : '$albumId$deAlbum',
              year: int.tryParse('${r['releaseDate'] ?? ''}'.split('-').first),
            ),
      duration: Duration(
        milliseconds: (r['trackTimeMillis'] as num?)?.toInt() ?? 0,
      ),
      thumbnails: fotos(r),
      explicit: r['trackExplicitness'] == 'explicit',
      isVideo: esVideo,
      videoType: esVideo ? null : 'MUSIC_VIDEO_TYPE_ATV',
    );
  }

  static List<Track> cancionesDe(List<Map<String, dynamic>> r) => [
    for (final x in r)
      if (x['wrapperType'] == null || x['wrapperType'] == 'track')
        ?cancionDe(x),
  ];

  static FeedAlbum? albumDe(Map<String, dynamic> r) {
    final id = _n(r['collectionId'] ?? r['id']);
    final nombre = '${r['collectionName'] ?? r['name'] ?? ''}';
    if (id.isEmpty || nombre.isEmpty) return null;
    final anio = int.tryParse('${r['releaseDate'] ?? ''}'.split('-').first);
    final quien = artistaDe(r);
    return FeedAlbum(
      browseId: '$albumId$id',
      album: AlbumRef(name: nombre, id: '$albumId$id', year: anio),
      thumbnails: fotos(r),
      subtitle: [quien.name, if (anio != null) '$anio'].join(' · '),
      artistName: quien.name,
      artistBrowseId: quien.id,
    );
  }

  static List<FeedAlbum> albumesDe(List<Map<String, dynamic>> r) => [
    for (final x in r)
      if (x['wrapperType'] == null || x['wrapperType'] == 'collection')
        ?albumDe(x),
  ];
}
