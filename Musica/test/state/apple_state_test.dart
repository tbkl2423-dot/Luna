import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:material_ui/material_ui.dart';
import 'package:ytmusic_client/core/apple/catalogo_apple.dart';
import 'package:ytmusic_client/core/innertube/player_adapter.dart';
import 'package:ytmusic_client/platform/cuentas_luna.dart';
import 'package:ytmusic_client/state/app_state.dart';
import 'package:ytmusic_client/state/apple_state.dart';
import 'package:ytmusic_client/state/commands.dart';
import 'package:ytmusic_client/state/models/models.dart';
import 'package:ytmusic_client/state/search_state.dart';
import 'package:ytmusic_client/ui/i18n/app_strings.dart';
import 'package:ytmusic_client/ui/widgets/track_actions.dart';

import '../helpers/app_de_apple_falsa.dart';

Map<String, dynamic> cancion(int id, String t, String a) => {
  'wrapperType': 'track',
  'kind': 'song',
  'trackId': id,
  'trackName': t,
  'artistName': a,
  'artistId': 7,
  'collectionId': 70,
  'collectionName': 'Disco',
  'releaseDate': '2016-09-23T07:00:00Z',
  'trackTimeMillis': 200000,
  'artworkUrl100': 'https://is1-ssl.mzstatic.com/image/x.jpg/100x100bb.jpg',
};

Track mia(String id, String t, String a) => Track(
  videoId: id,
  title: t,
  artists: [ArtistRef(name: a)],
);

void main() {
  test('una cancion de Apple trae su portada, su album y su artista', () {
    final t = CatalogoApple.cancionDe(cancion(5, 'Ser Parte', 'Siddhartha'))!;
    expect(t.videoId, 'apple:cancion:5');
    expect(t.thumbnails.single.url, endsWith('/600x600bb.jpg'));
    expect((t.album!.id, t.album!.year), ('apple:album:70', 2016));
    expect(t.artists.single.id, 'apple:artista:7');
    expect(AppleMusica.pendiente(t) && AppleMusica.deApple(t), isTrue);

    // Con el audio de Sona sigue siendo la de Apple y no trae un video de YouTube.
    final lista = AppleMusica.vestir(
      mia('abcdefghijk', 'SER PARTE (Official Video)', 'x'),
      t,
    );
    expect(
      (lista.videoId, lista.title, lista.isWidescreenVideo),
      ('abcdefghijk', 'Ser Parte', false),
    );
    expect(AppleMusica.pendiente(lista), isFalse);
  });

  test('solo con Apple puesta y su app elegida suena la app', () async {
    final app = AppState(
      uiMode: UiMode.debug,
      httpClient: MockClient((_) async => http.Response('{}', 404)),
    );
    final t = CatalogoApple.cancionDe(cancion(5, 'Ser Parte', 'Siddhartha'))!;
    expect(await app.apple.enSuApp(t), isNull);
    app.apple
      ..activa = true
      ..conSuApp = true;
    final p = await app.apple.enSuApp(t);
    expect((p!.album, p.cancion, p.segundos), ('70', '5', 200));
    // Ya vestida conserva su numero de Apple.
    final lista = AppleMusica.vestir(mia('abcdefghijk', 'x', 'x'), t);
    expect((await app.apple.enSuApp(lista))!.cancion, '5');
    app.apple.sinApp.add(lista.videoId);
    expect(await app.apple.enSuApp(lista), isNull);
    await app.dispose();
  });

  test('con Apple, favoritos y playlists se guardan en su cuenta', () async {
    final app = AppState(
      uiMode: UiMode.debug,
      httpClient: MockClient((_) async => http.Response('{}', 200)),
    );
    final suya = AppFalsa();
    final cambios = <String>[];
    final t = CatalogoApple.cancionDe(cancion(5, 'Ser Parte', 'Siddhartha'))!;
    final otra = CatalogoApple.cancionDe(cancion(6, 'Únicos', 'Siddhartha'))!;
    const favoritas = LibraryPlaylist(
      browseId: 'LUNA:apple:0:f',
      title: 'Canciones favoritas',
    );
    const gym = LibraryPlaylist(browseId: 'LUNA:apple:1:Gym', title: 'Gym');
    app.library.ponerCuentaAjena((
      cuenta: 'Apple Music',
      aviso: '',
      listas: const [favoritas, gym],
    ), const {});
    app.ponerApple(
      activa: true,
      listas: [
        (lista: favoritas, canciones: [otra]),
        (lista: gym, canciones: [otra]),
      ],
    );
    app.apple
      ..conSuApp = true
      ..app = suya
      ..alCambiar = (t, {lista, required pon}) =>
          cambios.add('${t.title} ${lista ?? 'favoritas'} $pon');
    final lib = app.library;
    expect(lib.paraGuardar, [gym]);
    expect(lib.ratingOf(otra), TrackRating.liked);
    // La misma cancion con el audio de Sona tambien es favorita.
    expect(
      lib.ratingOf(mia('abcdefghijk', 'Unicos', 'Siddhartha')),
      TrackRating.liked,
    );
    expect(lib.ratingOf(t), TrackRating.none);

    final espera = lib.toggleLike(t);
    expect(lib.ratingOf(t), TrackRating.liked); // de una vez
    expect((await espera).ok, isTrue);
    await lib.toggleLike(otra);
    await lib.addTrackToPlaylist(playlist: gym, videoId: t.videoId, track: t);
    expect(suya.dicho, [
      'favorita Ser Parte true',
      'favorita Únicos false',
      'agrega Ser Parte a Gym',
    ]);
    expect(cambios, [
      'Ser Parte favoritas true',
      'Únicos favoritas false',
      'Ser Parte Gym true',
    ]);

    // Repetida no se manda; y si la app no pudo, el corazon regresa y se dice por que.
    final ya = await lib.addTrackToPlaylist(
      playlist: gym,
      videoId: otra.videoId,
      track: otra,
    );
    expect((ya as CommandFailure).failure.userMessage, contains('ya está'));
    expect(suya.dicho, hasLength(3));
    suya.contesta = 'no esta en el album';
    expect((await lib.toggleLike(t)).ok, isFalse);
    expect(lib.ratingOf(t), TrackRating.none);
    expect(lib.lastRatingError, contains('no tiene esa canción'));
    expect(cambios, hasLength(3));

    // Al volver a la cuenta de YouTube, todo es de ella otra vez.
    app.ponerApple(activa: false);
    expect(lib.guardaAjena, isNull);
    await app.dispose();
  });

  test('lo guardado queda anotado en las listas de la cuenta', () {
    final listas = <Object?>[
      {
        'nombre': 'Gym',
        'canciones': [
          ['Uno', 'A'],
        ],
      },
    ];
    void anota(Track t, String? lista, bool pon) => CuentasLuna.anotaEn(
      listas,
      t,
      lista: lista,
      pon: pon,
      misma: (_) => false,
    );
    anota(mia('x', 'Dos', 'B, C'), 'Gym', true);
    anota(mia('y', 'Tres', 'D'), null, true);
    anota(mia('z', 'Cuatro', 'E'), null, true);
    anota(mia('y', 'Tres', 'D'), null, false);
    expect(jsonDecode(jsonEncode(listas)), [
      {
        'nombre': 'Gym',
        'canciones': [
          ['Uno', 'A'],
          ['Dos', 'B, C'],
        ],
      },
      {
        'nombre': 'Canciones favoritas',
        'canciones': [
          ['Cuatro', 'E'],
        ],
      },
    ]);
  });

  testWidgets('con Apple se escoge entre sus playlists', (tester) async {
    final app = AppState(
      uiMode: UiMode.debug,
      httpClient: MockClient((_) async => http.Response('{}', 200)),
    );
    final suya = AppFalsa();
    final t = CatalogoApple.cancionDe(cancion(5, 'Ser Parte', 'Siddhartha'))!;
    app.library.ponerCuentaAjena((
      cuenta: 'Apple Music',
      aviso: '',
      listas: const [
        LibraryPlaylist(browseId: 'a', title: 'Canciones favoritas'),
        LibraryPlaylist(browseId: 'b', title: 'Gym'),
      ],
    ), const {});
    app.ponerApple(activa: true);
    app.apple
      ..conSuApp = true
      ..app = suya;
    late BuildContext aqui;
    await tester.pumpWidget(
      MaterialApp(
        home: Scaffold(
          body: Builder(
            builder: (c) {
              aqui = c;
              return const SizedBox();
            },
          ),
        ),
      ),
    );
    final listo = showAddToPlaylistPicker(
      context: aqui,
      appState: app,
      strings: AppStrings.es,
      track: t,
    );
    await tester.pumpAndSettle();
    expect(find.text('Canciones favoritas'), findsNothing);
    expect(find.text(AppStrings.es.newPlaylist), findsNothing);
    await tester.tap(find.text('Gym'));
    await tester.pumpAndSettle();
    expect(await listo, isTrue);
    expect(suya.dicho, ['agrega Ser Parte a Gym']);
    await tester.pumpWidget(const SizedBox());
    await tester.runAsync(app.dispose);
  });

  test('el video es el del artista y el oficial va antes que el en vivo', () {
    Map<String, dynamic> v(String t, String a, String u) => {
      'trackName': t,
      'artistName': a,
      'previewUrl': 'https://video-ssl.itunes.apple.com/$u',
    };
    final r = [
      v('Ser Parte (En Vivo)', 'Siddhartha', 'vivo'),
      v('Ser Parte', 'Otro', 'cover'),
      v('Ser Parte', 'Siddhartha', 'oficial'),
      v('Únicos', 'Siddhartha', 'otra'),
    ];
    expect(
      AppleMusica.elVideo(r, 'Ser Parte', 'Siddhartha'),
      endsWith('/oficial'),
    );
    expect(
      AppleMusica.elVideo(r.take(1).toList(), 'Ser Parte', 'Siddhartha'),
      endsWith('/vivo'),
    );
    expect(AppleMusica.elVideo(r, 'Tarde', 'Siddhartha'), isNull);
  });

  test('la mezcla alterna y no repite la misma cancion con otro nombre', () {
    final m = AppleMusica.mezcla(
      [
        [mia('1', 'Uno (feat. B)', 'A'), mia('2', 'Dos', 'A')],
        [mia('3', 'Uno', 'A, B'), mia('4', 'Tres', 'C')],
      ],
      {AppleMusica.clave('Dos', 'A')},
    );
    expect(m.map((t) => t.videoId), ['1', '4']);
  });

  test('entre dos iguales gana la que dura lo mismo', () {
    Track con(String id, int s) => Track(
      videoId: id,
      title: 'Uno',
      artists: const [ArtistRef(name: 'A')],
      duration: Duration(seconds: s),
    );
    final r = [con('larga', 400), con('buena', 201)];
    expect(SearchState.laPedida(r, 'Uno', 'A')!.videoId, 'larga');
    expect(
      SearchState.laPedida(
        r,
        'Uno',
        'A',
        dura: const Duration(seconds: 200),
      )!.videoId,
      'buena',
    );
  });

  test(
    'con Apple puesta, Inicio, Buscar y la fila no le preguntan nada a YouTube',
    () async {
      final preguntas = <Uri>[];
      final app = AppState(
        uiMode: UiMode.debug,
        httpClient: MockClient((r) async {
          preguntas.add(r.url);
          final u = r.url;
          final datos =
              u.path == '/lookup' && u.queryParameters['entity'] == null
              ? [
                  {
                    ...cancion(1, 'x', 'Zoé')..remove('trackId'),
                    'wrapperType': 'collection',
                  },
                ]
              : [
                  for (var i = 0; i < 4; i++)
                    cancion(100 + i, 'Cancion $i', 'Zoé'),
                ];
          return http.Response.bytes(
            utf8.encode(jsonEncode({'results': datos})),
            200,
          );
        }),
      );
      addTearDown(app.dispose);
      final lista = [
        mia('aaaaaaaaaaa', 'Labios Rotos', 'Zoé'),
        mia('bbbbbbbbbbb', 'Loco', 'Siddhartha'),
      ];
      app.ponerApple(
        activa: true,
        listas: [
          (
            lista: const LibraryPlaylist(
              browseId: 'LUNA:apple:0:Gym',
              title: 'Gym',
            ),
            canciones: lista,
          ),
        ],
        secciones: [
          (nombre: 'Rock', albumes: ['70']),
        ],
        pais: 'mx',
      );
      final inicio = await app.apple.inicio();
      expect(inicio.rows.map((f) => f.title), [
        'Tus playlists de Apple Music',
        'Rock',
      ]);

      await app.search.search('zoe', filter: SearchFilter.songs);
      expect(app.search.shelves.single.items, hasLength(4));

      final radio = await app.apple.radio(lista.first);
      expect(radio.tracks.first.videoId, 'aaaaaaaaaaa');
      expect(radio.tracks.map((t) => t.videoId), contains('bbbbbbbbbbb'));
      expect(radio.tracks.map((t) => t.videoId), contains('apple:cancion:100'));

      await Future<void>.delayed(const Duration(milliseconds: 50));
      expect(preguntas.where((u) => !u.host.endsWith('apple.com')), isEmpty);
      expect(preguntas.first.queryParameters['country'] ?? 'mx', 'mx');

      app.ponerApple(activa: false);
      expect(
        (app.home.ajeno, app.search.ajena, app.queue.radioAjena),
        (null, null, null),
      );
    },
  );

  test('Apple no recibe mas de 20 preguntas por minuto', () async {
    var hora = DateTime(2026);
    var n = 0;
    final c = CatalogoApple(
      MockClient((_) async => http.Response('{"results":[]}', 200)),
      ahora: () => hora = hora.add(Duration(milliseconds: ++n)),
    );
    for (var i = 0; i < 12; i++) {
      await c.buscar('q$i', 'song', urge: false);
    }
    var sale = false;
    c.buscar('otra', 'song', urge: false).then((_) => sale = true);
    await c.buscar('toque', 'song'); // lo que toca la persona no espera
    await Future<void>.delayed(const Duration(milliseconds: 20));
    expect(sale, isFalse);
  });

  test('de una lista HLS solo se toma el sonido, el mejor', () {
    const m =
        '#EXTM3U\n'
        '#EXT-X-MEDIA:URI="https://manifest.googlevideo.com/233",TYPE=AUDIO,GROUP-ID="233",NAME="Default",DEFAULT=YES\n'
        '#EXT-X-MEDIA:URI="https://manifest.googlevideo.com/234",TYPE=AUDIO,GROUP-ID="234",NAME="Default",DEFAULT=YES\n'
        '#EXT-X-MEDIA:URI="https://manifest.googlevideo.com/doblada",TYPE=AUDIO,GROUP-ID="234",NAME="en"\n'
        '#EXT-X-STREAM-INF:BANDWIDTH=1,AUDIO="234"\nhttps://manifest.googlevideo.com/video\n';
    expect(
      PlayerAdapter.sonidoDeHls(m),
      'https://manifest.googlevideo.com/234',
    );
    expect(PlayerAdapter.sonidoDeHls('#EXTM3U\n#EXTINF:5,\nx.ts'), isNull);
  });

  test('la cola cambia una cancion sin moverla de lugar', () async {
    final app = AppState(
      uiMode: UiMode.debug,
      httpClient: MockClient((_) async => http.Response('{}', 200)),
    );
    addTearDown(app.dispose);
    final t = [for (var i = 0; i < 3; i++) mia('apple:cancion:$i', 'C$i', 'A')];
    await app.queue.loadTracks(t, autoPlay: false);
    await app.queue.cambia('apple:cancion:1', mia('ccccccccccc', 'C1', 'A'));
    expect(app.queue.snapshot.items.map((i) => i.track.title), [
      'C0',
      'C1',
      'C2',
    ]);
    expect(app.queue.peekNextTrackForPreload()?.videoId, 'ccccccccccc');
    await app.queue.cambia('ccccccccccc', mia('apple:cancion:9', 'C1', 'A'));
    expect(app.queue.peekNextTrackForPreload(), isNull);
  });
}
