import 'dart:typed_data';

import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:ytmusic_client/core/innertube/models/models.dart';
import 'package:ytmusic_client/platform/cuentas_luna.dart';
import 'package:ytmusic_client/platform/puente_moon.dart';
import 'package:ytmusic_client/platform/registro_luna.dart';
import 'package:ytmusic_client/state/search_state.dart';
import 'package:ytmusic_client/ui/escritorio.dart';
import 'package:ytmusic_client/ui/i18n/app_strings.dart';

void main() {
  const area = Size(1916, 1064);

  test('las piezas de fabrica caben y no se enciman', () {
    const e = EstiloPiezas();
    final r = {for (final p in Pieza.values) p: e.lugar(p, area)};
    for (final x in r.values) {
      expect((Offset.zero & area).intersect(x), x);
    }
    for (final otra in [
      Pieza.buscador,
      Pieza.reproductor,
      Pieza.cola,
    ]) {
      expect(r[Pieza.pantalla]!.overlaps(r[otra]!), isFalse, reason: otra.name);
    }
    expect(r[Pieza.sonando]!.overlaps(r[Pieza.reproductor]!), isFalse);
  });

  test('un estilo mal escrito nunca saca una pieza de la pantalla', () {
    const e = EstiloPiezas({
      'color': 'rojo',
      'opaco': 900,
      'radio': 'x',
      'piezas': {
        'menu': 7,
        'cola': {'x': 99999, 'y': -5, 'ancho': 1, 'alto': 99999},
      },
    });
    for (final chica in [area, const Size(1280, 700)]) {
      for (final p in Pieza.values) {
        final x = e.lugar(p, chica);
        expect((Offset.zero & chica).intersect(x), x, reason: p.name);
      }
    }
    expect(e.verOpciones, isTrue);
    expect(
      const EstiloPiezas({
        'piezas': {
          'menu': {'ver': false},
        },
      }).verOpciones,
      isFalse,
    );
    expect(e.cristal, const Color(0xFF0B0B0E));
    expect(e.radio, 18);
    expect(e.visible, isTrue);
  });

  test('Moon la corre de su lugar sin sacarla de la pantalla', () {
    Rect con(num dx, num dy) => EstiloPiezas({
      'piezas': {
        'buscador': {'dx': dx, 'dy': dy},
      },
    }).lugar(Pieza.buscador, area);
    expect(con(10, 0).left - con(0, 0).left, closeTo(191.6, .1));
    expect((Offset.zero & area).intersect(con(-100, 100)), con(-100, 100));
  });

  test('la lista de video pasa entera por el puente', () {
    final vistas = <Uri>[];
    final t = PuenteMoon.reescribe(
      '#EXTM3U\n#EXT-X-MAP:URI="ini.mp4"\nseg1.ts\nhttps://b.com/2.ts\n#EXT-X-ENDLIST',
      Uri.parse('https://a.com/x/lista.m3u8'),
      (u) {
        vistas.add(u);
        return 'P${vistas.length}';
      },
    );
    expect(t.split('\n'), [
      '#EXTM3U',
      '#EXT-X-MAP:URI="P1"',
      'P2',
      'P3',
      '#EXT-X-ENDLIST',
    ]);
    expect('${vistas[1]}', 'https://a.com/x/seg1.ts');
  });

  test('Moon pide una cancion y se toca la mas cercana de la fila', () {
    Track c(String t, String a) => Track(
      videoId: '$t$a',
      title: t,
      artists: [ArtistRef(name: a)],
    );
    final fila = [c('Uno', 'A'), c('Dos', 'B'), c('Uno', 'A'), c('Uno', 'C')];
    expect(PuenteMoon.cercana(fila, 'uno', 'a', 3), 2);
    expect(PuenteMoon.cercana(fila, 'Uno', 'C', 0), 3);
    expect(PuenteMoon.cercana(fila, 'Dos', 'otro', 0), isNull);
    expect(PuenteMoon.cercana(fila, 'Tres', 'A', 0), isNull);
  });

  test('el menu de cuentas ofrece las otras plataformas y si ya estan', () {
    final o = Escritorio.otrasCuentas(
      '{"plataformas":[{"id":"sona","nombre":"Sona"},{"id":"spotify","nombre":"Spotify","sesion":false},'
      '{"id":"ytmusic","nombre":"YouTube Music (web)"},{"id":"apple","nombre":"Apple Music","sesion":true}]}',
    );
    expect(o.map((p) => (p.id, p.conectada)), [('spotify', false), ('apple', true)]);
    expect(Escritorio.otrasCuentas('roto'), isEmpty);
  });

  test('un video que es la portada quieta se nota en sus cuadros', () {
    final a = Uint8List.fromList(List.filled(40, 100));
    final b = Uint8List.fromList(List.filled(40, 130));
    expect(PuenteMoon.diferencia(a, a), 0);
    expect(PuenteMoon.diferencia(a, b), 30);
  });

  test('el video de fondo es el videoclip oficial de esa cancion o ninguno', () {
    Track c(String t, String a, int s, [String? tipo]) => Track(
      videoId: '$t$s',
      title: t,
      artists: [ArtistRef(name: a)],
      duration: Duration(seconds: s),
      videoType: tipo == null ? null : 'MUSIC_VIDEO_TYPE_$tipo',
    );
    final cancion = c('Smells Like Teen Spirit', 'Nirvana', 301);
    final fans = [
      c('Smells Like Teen Spirit (Sub Español + Lyrics)', 'Bastideon', 300, 'UGC'),
      c('Nirvana - Smells Like Teen Spirit', 'Un fan', 301, 'UGC'),
      c('Smells Like Teen Spirit', 'Otra banda', 301, 'OMV'),
      c('Come As You Are', 'Nirvana', 301, 'OMV'),
      c('Smells Like Teen Spirit (Live)', 'Nirvana', 301, 'OMV'),
    ];
    expect(SearchState.videosBuenos(cancion, fans), isEmpty);
    final oficial = c('Smells Like Teen Spirit', 'Nirvana', 279, 'OMV');
    expect(SearchState.videosBuenos(cancion, [...fans, oficial]).first, same(oficial));
    final dice = c('Nirvana - Smells Like Teen Spirit (Official Music Video)', 'Un canal', 295, 'UGC');
    expect(SearchState.videosBuenos(cancion, [...fans, dice]).first, same(dice));
    expect(
      SearchState.videosBuenos(cancion, [c('Smells Like Teen Spirit', 'Nirvana', 700, 'OMV')]),
      isEmpty,
    );
  });

  test('al pedir una cancion se respeta su artista', () {
    Track c(String t, String a) =>
        Track(videoId: '$t$a', title: t, artists: [ArtistRef(name: a)]);
    final cover = c('Viento', 'Proyecto Delfín');
    final buena = c('Viento', 'Caifanes');
    expect(SearchState.laPedida([cover, buena], 'viento', 'Caifanes'), same(buena));
    final version = c('Viento (Remasterizado)', 'Caifanes');
    expect(SearchState.laPedida([cover, version], 'Viento', 'Caifanes'), same(version));
    expect(SearchState.laPedida([cover], 'Viento', ''), same(cover));
    expect(SearchState.laPedida([], 'Viento', 'Caifanes'), isNull);
    expect(
      SearchState.laPedida([cover], 'Viento', 'Caifanes', otras: false),
      isNull,
    );
    expect(PuenteMoon.cercana([cover], 'Viento', 'Caifanes', 0), isNull);
    expect(PuenteMoon.cercana([cover, buena], 'Viento', 'Caifanes, Otro', 0), 1);
    expect(PuenteMoon.cercana([cover], 'Viento', '', 0), 0);
  });

  test('los registros no guardan direcciones, correos ni claves', () {
    final t = RegistroLuna.limpio(
      'fallo https://a.googlevideo.com/x?sig=abc de juan@correo.com cookie: SAPISID=zzz',
    );
    for (final n in ['googlevideo', 'sig=abc', 'juan', 'zzz']) {
      expect(t, isNot(contains(n)));
    }
  });

  test('el mismo nombre escrito distinto es la misma cancion', () {
    expect(SearchState.llano('Mi Bello Ángel'), 'mi bello angel');
    expect(SearchState.llano('Mi Razo\u0301n'), 'mi razon');
    expect(SearchState.llano('ビッケブランカ'), 'ビッケブランカ');
    expect(
      SearchState.mismoArtista(
        'Banda Sinaloense MS de Sergio Lizárraga',
        'Banda MS de Sergio Lizárraga',
      ),
      isTrue,
    );
    expect(SearchState.mismoArtista('Banda El Recodo', 'Banda MS'), isFalse);
    expect(SearchState.mismoArtista('', 'Nirvana'), isFalse);
  });

  test('las listas de otra cuenta entran a Sona y sus canciones se guardan', () {
    final c = CuentasLuna.cuentasDe(
      '{"apple":{"nombre":"Apple Music","aviso":"","listas":[{"nombre":"Gym","canciones":[["Dumb","Nirvana"]]}]}}',
    ).single;
    expect((c.nombre, c.listas.single.nombre), ('Apple Music', 'Gym'));
    expect(CuentasLuna.clave(c.listas.single.canciones.single), 'dumb|nirvana');
    const t = Track(
      videoId: 'abc',
      title: 'Dumb',
      artists: [ArtistRef(name: 'Nirvana', id: 'UC1')],
      album: AlbumRef(name: 'In Utero'),
      duration: Duration(seconds: 152),
      thumbnails: [Thumbnail(url: 'https://x/y.jpg', width: 60, height: 60)],
    );
    expect(CuentasLuna.cancionDe(CuentasLuna.datosDe(t)), t);
    expect(
      CuentasLuna.sencilla((
        titulo: 'Numb (Remastered 2011)',
        artista: 'JAŸ-Z & LINKIN PARK',
      )),
      (titulo: 'Numb', artista: 'JAŸ-Z'),
    );
  });

  test('español solo en el escritorio', () {
    expect(AppStrings.ofCode('en').navHome, 'Home');
    AppStrings.espanol = true;
    addTearDown(() => AppStrings.espanol = false);
    final es = AppStrings.ofCode('en');
    expect(es.navHome, 'Inicio');
    expect(es.localizeShelfTitle('New releases'), 'Novedades');
    expect(es.trackCountLabel(1), '1 canción');
  });
}
