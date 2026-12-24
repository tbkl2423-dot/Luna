/// El puente entre Sona y Moon, sin nadie en medio: Moon le pide las cosas a Sona directamente.
///
/// Solo escucha en esta PC (127.0.0.1) y solo atiende a quien trae la clave de `luna_musica_motor.json`, que
/// cambia cada vez que se abre. Sirve tambien el video de la cancion para que Moon lo ponga de fondo: lo pasa tal
/// cual, sin guardarlo.
library;

import 'dart:async';
import 'dart:convert';
import 'dart:io';
import 'dart:math';
import 'dart:typed_data';
import 'dart:ui' as ui;

import 'package:ytmusic_client/state/commands.dart';
import 'package:ytmusic_client/platform/registro_luna.dart';
import 'package:ytmusic_client/state/app_state.dart';
import 'package:ytmusic_client/state/models/models.dart';
import 'package:ytmusic_client/ui/escritorio.dart';

final class PuenteMoon {
  PuenteMoon(this._app);

  final AppState _app;
  final HttpClient _cliente = HttpClient()
    ..connectionTimeout = const Duration(seconds: 12)
    ..autoUncompress = false;
  final String _clave = List.generate(
    24,
    (_) => 'abcdefghijkmnpqrstuvwxyz23456789'[Random.secure().nextInt(32)],
  ).join();
  final Map<String, ({Uri uri, Map<String, String> cabeceras})> _fuentes = {};
  final Map<String, ({String url, Map<String, String> headers})?> _hallados =
      {};
  final Map<Uri, String> _nombres = {};
  HttpServer? _servidor;
  int _siguiente = 0;
  String _de = '';
  String? _video;

  String? get base =>
      _servidor == null ? null : 'http://127.0.0.1:${_servidor!.port}/$_clave';

  Future<void> abrir() async {
    final s = await HttpServer.bind(InternetAddress.loopbackIPv4, 0);
    _servidor = s;
    s.listen((r) => unawaited(_atiende(r)), onError: (Object _) {});
  }

  Future<void> cerrar() async {
    await _servidor?.close(force: true);
    _servidor = null;
    _cliente.close(force: true);
  }

  /// Donde puede leer Moon el video de lo que suena, o null si no tiene.
  String? get video {
    final p = _app.playback.snapshot;
    final id = p.track?.videoId;
    final suyo = (p.videoStreamUrl ?? '').isNotEmpty
        ? (url: p.videoStreamUrl!, headers: p.videoHttpHeaders)
        : _hallados[id];
    if (base == null || suyo == null) return null;
    if (_app.apple.activa && !_deApple(suyo.url)) return null;
    final url = suyo.url;
    if (url != _de) {
      final uri = Uri.tryParse(url);
      _de = url;
      _fuentes.clear();
      _nombres.clear();
      _video = uri == null || !(uri.isScheme('https') || uri.isScheme('file'))
          ? null
          : _registra(uri, suyo.headers);
    }
    return _video;
  }

  static bool _deApple(String? url) =>
      Uri.tryParse(url ?? '')?.host.endsWith('.itunes.apple.com') ?? false;

  /// Con la cuenta de Apple puesta el video es el de Apple; si no lo tiene, no se pone otro.
  Future<void> _buscaEnApple(Track t, void Function() alHallar) async {
    final k = 'apple:${t.videoId}';
    if (_deApple(_app.playback.snapshot.videoStreamUrl)) return;
    if (!_hallados.containsKey(k)) {
      if (_hallados.length > 60) _hallados.clear();
      _hallados[k] = null;
      try {
        final url = await _app.apple.video(t);
        if (url != null) _hallados[k] = (url: url, headers: const {});
      } catch (_) {
        _hallados.remove(k); // sin red: a la proxima
      }
    }
    final url = _hallados[k]?.url;
    if (url == null || !_app.apple.activa) return;
    _app.playback.ponerVideo(t.videoId, url);
    alHallar();
  }

  /// Sin video propio y con el escritorio Musica a la vista: se busca el de esta cancion, una sola vez.
  Future<void> buscaVideo(void Function() alHallar) async {
    final cancion = _app.playback.snapshot.track;
    if (cancion != null &&
        _app.apple.activa &&
        Escritorio.estilo.value.visible) {
      return _buscaEnApple(cancion, alHallar);
    }
    if (cancion == null ||
        !Escritorio.estilo.value.visible ||
        _app.playback.snapshot.hasVideo ||
        _hallados.containsKey(cancion.videoId)) {
      return;
    }
    if (_hallados.length > 60) _hallados.clear();
    _hallados[cancion.videoId] = null;
    try {
      Track? v;
      for (final uno in (await _app.search.videosDe(cancion)).take(4)) {
        if (await _seMueve(uno.videoId)) {
          v = uno;
          break;
        }
      }
      final d = v == null ? null : await _app.direccionDeVideo(v.videoId);
      if (d == null) return;
      _hallados[cancion.videoId] = d;
      if (_app.playback.snapshot.track?.videoId == cancion.videoId) alHallar();
    } catch (_) {
      _hallados.remove(
        cancion.videoId,
      ); // sin red: se intenta la proxima vez que suene
    }
  }

  /// Muchos «videos» oficiales son la portada quieta. YouTube tiene tres cuadros de cada uno: si son iguales, no sirve.
  Future<bool> _seMueve(String id) async {
    try {
      final c = await Future.wait([
        for (final n in [1, 2, 3]) _cuadro(id, n),
      ]);
      return max(diferencia(c[0], c[1]), diferencia(c[0], c[2])) > 3;
    } catch (_) {
      return true; // sin los cuadros no se sabe: mejor intentar
    }
  }

  Future<Uint8List> _cuadro(String id, int n) async {
    final r = await (await _cliente.getUrl(
      Uri.https('i.ytimg.com', '/vi/$id/$n.jpg'),
    )).close();
    if (r.statusCode != 200) throw HttpException('cuadro ${r.statusCode}');
    final b = BytesBuilder(copy: false);
    await r.forEach(b.add);
    final codec = await ui.instantiateImageCodec(b.takeBytes());
    final imagen = (await codec.getNextFrame()).image;
    final datos = await imagen.toByteData();
    imagen.dispose();
    codec.dispose();
    return datos!.buffer.asUint8List();
  }

  /// Cuanto cambia el verde (0 a 255) entre dos cuadros RGBA, en promedio.
  static double diferencia(Uint8List a, Uint8List b) {
    if (a.length != b.length || a.isEmpty) return 255;
    var suma = 0;
    for (var i = 1; i < a.length; i += 4) {
      suma += (a[i] - b[i]).abs();
    }
    return suma / (a.length ~/ 4);
  }

  String _registra(Uri uri, Map<String, String> cabeceras) {
    // La misma direccion lleva siempre el mismo nombre: Moon vuelve a pedir la lista.
    final ya = _nombres[uri];
    if (ya != null) return '$base/v/$ya';
    final n = _siguiente++;
    // Los pedazos de una lista tambien traen «.m3u8» a media direccion: cuenta en que termina.
    final fin = uri.path.toLowerCase();
    final tipo = fin.endsWith('.m3u8') || fin.contains('/hls_variant')
        ? 'm3u8'
        : fin.endsWith('.ts')
        ? 'ts'
        : 'mp4';
    final nombre = '$n.$tipo';
    _nombres[uri] = nombre;
    _fuentes[nombre] = (uri: uri, cabeceras: cabeceras);
    return '$base/v/$nombre';
  }

  Future<void> _atiende(HttpRequest r) async {
    final partes = r.uri.pathSegments;
    try {
      // Una pagina web no puede mandarle nada: los navegadores siempre dicen de donde vienen.
      if (partes.length < 2 ||
          partes[0] != _clave ||
          r.headers.value('origin') != null) {
        r.response.statusCode = HttpStatus.notFound;
        return;
      }
      if (partes[1] == 'v' && partes.length == 3) {
        await _pasaVideo(r, partes[2]);
        return;
      }
      final bien = await _hace(partes[1], r.uri.queryParameters);
      r.response.statusCode = bien ? HttpStatus.ok : HttpStatus.notFound;
    } catch (e, pila) {
      // Moon corta el video al cambiar de cancion: eso no es un fallo.
      if (partes.length < 2 || partes[1] != 'v') {
        RegistroLuna.error('puente', '$e', pila);
      }
      try {
        r.response.statusCode = HttpStatus.badGateway;
      } catch (_) {}
    } finally {
      try {
        await r.response.close();
      } catch (_) {}
    }
  }

  Future<bool> _hace(String orden, Map<String, String> d) async {
    final p = _app.playback;
    switch (orden) {
      case 'ir':
        final f = double.tryParse(d['f'] ?? '');
        final dura = p.snapshot.duration;
        if (f == null || !f.isFinite || dura <= Duration.zero) return false;
        // Recien puesta todavia no puede saltar: el salto se perderia.
        for (var i = 0; i < 25; i++) {
          final s = p.snapshot;
          if (s.position > Duration.zero || s.phase == PlaybackPhase.paused)
            break;
          await Future<void>.delayed(const Duration(milliseconds: 200));
        }
        final id = p.snapshot.track?.videoId;
        final meta = dura * f.clamp(0.0, 1.0);
        // A veces el salto se pierde mientras carga: se revisa que haya quedado y, si no, se repite.
        for (var i = 0; i < 5; i++) {
          if ((await p.seek(meta)) is! CommandSuccess) return false;
          await Future<void>.delayed(const Duration(milliseconds: 400));
          final s = p.snapshot;
          if (s.track?.videoId != id ||
              (s.position - meta).abs() < const Duration(seconds: 3)) {
            return true;
          }
        }
        return false;
      case 'pausa':
        return (await p.pause()) is CommandSuccess;
      case 'seguir':
        return _sigue();
      case 'poner':
        return _pone(
          d['titulo'] ?? '',
          d['artista'] ?? '',
          int.tryParse(d['n'] ?? '') ?? 0,
        );
      case 'buscar':
        Escritorio.encima.value =
            d['encima'] == '1' && !Escritorio.encima.value;
        if (d['encima'] != '1' || Escritorio.encima.value) {
          Escritorio.pideBuscar.value++;
        }
        return true;
      case 'cuentas':
        // El menu es de Sona; fuera de su escritorio sale encima de los programas.
        if (d['encima'] == '1') Escritorio.encima.value = true;
        Escritorio.pideCuentas.value++;
        return true;
      default:
        return false;
    }
  }

  Future<bool> _sigue() async {
    if (_app.playback.snapshot.track != null) {
      return (await _app.playback.resume()) is CommandSuccess;
    }
    final item = _app.queue.snapshot.currentItem;
    if (item == null) return false;
    return (await _app.playback.play(item.track, origin: item.origin))
        is CommandSuccess;
  }

  /// La de la fila mas cercana a donde Moon la enseño; si ya no esta en la fila, se busca.
  Future<bool> _pone(String titulo, String artista, int n) async {
    final q = _app.queue.snapshot;
    final i = cercana(
      q.items.map((x) => x.track).toList(),
      titulo,
      artista,
      q.currentIndex + n,
    );
    if (i != null) return (await _app.queue.jumpTo(i)) is CommandSuccess;
    if (titulo.trim().isEmpty) return false;
    final hallada = await _app.search.cancion(titulo, artista);
    if (hallada == null) return false;
    // La fila de ahora se queda: la pedida entra justo despues de la que suena.
    if (_app.queue.snapshot.items.isNotEmpty) {
      await _app.queue.playNext(hallada);
      return (await _app.queue.jumpTo(_app.queue.snapshot.currentIndex + 1))
          is CommandSuccess;
    }
    // Sin fila: arranca con las que se le parecen detras, como al tocarla en Sona.
    return (await _app.queue.startRadio(hallada, origin: QueueOrigin.search))
        is CommandSuccess;
  }

  static int? cercana(
    List<Track> fila,
    String titulo,
    String artista,
    int donde,
  ) {
    String igual(String t) => t.trim().toLowerCase();
    int? mejor;
    for (final conArtista in [true, false]) {
      for (var i = 0; i < fila.length; i++) {
        if (igual(fila[i].title) != igual(titulo)) continue;
        final de = igual(fila[i].artistLabel), quien = igual(artista);
        if (conArtista && de != quien) continue;
        // El artista puede venir mas corto o mas largo, pero no ser otro: eso es un cover.
        if (de.isNotEmpty && !de.contains(quien) && !quien.contains(de)) {
          continue;
        }
        if (mejor == null || (i - donde).abs() < (mejor - donde).abs())
          mejor = i;
      }
      if (mejor != null) return mejor;
    }
    return null;
  }

  Future<void> _pasaVideo(HttpRequest r, String nombre) async {
    final f = _fuentes[nombre];
    if (f == null) {
      r.response.statusCode = HttpStatus.notFound;
      return;
    }
    if (f.uri.isScheme('file')) {
      final archivo = File.fromUri(f.uri);
      final total = await archivo.length();
      final m = RegExp(r'^bytes=(\d+)-(\d*)$')
          .firstMatch(r.headers.value('range') ?? '');
      final desde = int.parse(m?.group(1) ?? '0');
      final hasta = min(
        int.tryParse(m?.group(2) ?? '') ?? total - 1,
        total - 1,
      );
      if (desde > hasta) {
        r.response.statusCode = HttpStatus.requestedRangeNotSatisfiable;
        return;
      }
      r.response
        ..statusCode = m == null ? HttpStatus.ok : HttpStatus.partialContent
        ..contentLength = hasta - desde + 1;
      r.response.headers
        ..set('content-type', 'video/mp4')
        ..set('accept-ranges', 'bytes');
      if (m != null) {
        r.response.headers.set('content-range', 'bytes $desde-$hasta/$total');
      }
      if (r.method != 'HEAD') {
        await r.response.addStream(archivo.openRead(desde, hasta + 1));
      }
      return;
    }
    final pide = await _cliente.openUrl(r.method, f.uri);
    f.cabeceras.forEach((k, v) => pide.headers.set(k, v));
    final rango = r.headers.value('range');
    if (rango != null) pide.headers.set('range', rango);
    final da = await pide.close();
    final tipo = da.headers.contentType?.mimeType ?? '';
    r.response.statusCode = da.statusCode;
    if (nombre.endsWith('.m3u8') || tipo.contains('mpegurl')) {
      final bytes = await da.fold<List<int>>([], (a, b) => a..addAll(b));
      final comprimido = da.headers.value('content-encoding') == 'gzip';
      final texto = utf8.decode(comprimido ? gzip.decode(bytes) : bytes);
      r.response.headers.set('content-type', 'application/vnd.apple.mpegurl');
      r.response.write(
        reescribe(texto, f.uri, (u) => _registra(u, f.cabeceras)),
      );
      return;
    }
    r.response.contentLength = da.contentLength;
    for (final k in ['content-type', 'content-range', 'accept-ranges']) {
      final v = da.headers.value(k);
      if (v != null) r.response.headers.set(k, v);
    }
    await r.response.addStream(da);
  }

  /// Una lista de reproduccion con todas sus direcciones pasando por el puente.
  static String reescribe(
    String lista,
    Uri de,
    String Function(Uri) registra,
  ) => const LineSplitter()
      .convert(lista)
      .map((l) {
        if (l.trim().isEmpty) return l;
        if (!l.startsWith('#')) return registra(de.resolve(l.trim()));
        return l.replaceAllMapped(
          RegExp('URI="([^"]+)"'),
          (m) => 'URI="${registra(de.resolve(m.group(1)!))}"',
        );
      })
      .join('\n');
}
