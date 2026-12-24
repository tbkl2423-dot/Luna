/// Registros propios de Luna Musica: Sona anota aqui como va y que fallo, sin intermediarios.
///
/// `luna_musica_motor.json` es el estado de ahora; `luna_musica_errores.jsonl` guarda los fallos.
/// Nunca lleva cuentas, cookies ni direcciones de audio.
library;

import 'dart:async';
import 'dart:convert';
import 'dart:io';
import 'dart:ui' show PlatformDispatcher;

import 'package:flutter/foundation.dart';
import 'package:ytmusic_client/platform/puente_moon.dart';
import 'package:ytmusic_client/core/playback/motor_con_apple.dart';
import 'package:ytmusic_client/core/playback/mpv_audio_engine.dart';
import 'package:ytmusic_client/state/app_state.dart';
import 'package:ytmusic_client/state/models/models.dart';

abstract final class RegistroLuna {
  static final String _carpeta =
      '${Platform.environment['LOCALAPPDATA'] ?? '.'}\\Norbanner';
  static const int _tope = 512 * 1024;
  static int errores = 0;
  static Iterable<String> detalle = const [];
  static String _ultimo = '';
  static Timer? _reloj;

  static void capturar() {
    MpvAudioEngine.alAtorarse = (que) => error('motor de audio', que);
    final antes = FlutterError.onError;
    FlutterError.onError = (d) {
      error('interfaz', d.exceptionAsString(), d.stack);
      antes?.call(d);
    };
    PlatformDispatcher.instance.onError = (e, pila) {
      error('motor', '$e', pila);
      return true;
    };
  }

  /// Quita direcciones y claves: un error de red trae la direccion completa del audio.
  static String limpio(String t) => t
      .replaceAll(RegExp(r'https?://\S+'), '<direccion>')
      .replaceAll(RegExp(r'[\w.+-]+@[\w-]+\.[\w.]+'), '<correo>')
      .replaceAll(
        RegExp(
          r'(SAPISID|SID|cookie|token|authorization)\S*\s*[=:]\s*\S+',
          caseSensitive: false,
        ),
        '<clave>',
      );

  static void error(String donde, String texto, [StackTrace? pila]) {
    errores++;
    final t = limpio(texto);
    final corto = t.length > 400 ? t.substring(0, 400) : t;
    if ('$donde$corto' == _ultimo) return;
    _ultimo = '$donde$corto';
    try {
      final f = File('$_carpeta\\luna_musica_errores.jsonl');
      if (f.existsSync() && f.lengthSync() > _tope) {
        f.renameSync('${f.path}.1');
      }
      f.writeAsStringSync(
        '${jsonEncode({'cuando': DateTime.now().toIso8601String(), 'donde': donde, 'error': corto, if (detalle.isNotEmpty) 'detalle': detalle.toList(), 'pila': pila?.toString().split('\n').take(4).map(limpio).toList()})}\n',
        mode: FileMode.append,
      );
    } catch (_) {}
  }

  static void seguir(AppState app, {PuenteMoon? puente}) {
    PlaybackPhase? fase;
    Timer? tarda;
    String dicho = '', fila = '';
    void escribir() {
      final p = app.playback.snapshot;
      if (p.phase == PlaybackPhase.playing &&
          p.position > const Duration(seconds: 2)) {
        unawaited(puente?.buscaVideo(escribir));
      }
      if (p.phase != fase) {
        // Cargando mas de 6 s: se guarda que decia el motor, para saber por que.
        tarda?.cancel();
        tarda = p.phase == PlaybackPhase.buffering
            ? Timer(const Duration(seconds: 6), () {
                final l = app.playback.snapshot.diagnosticLogs;
                detalle = l.skip(l.length > 40 ? l.length - 40 : 0).map(limpio);
                error('motor de audio', 'Mas de 6 s cargando');
                detalle = const [];
              })
            : null;
        fase = p.phase;
        if (p.phase == PlaybackPhase.error) {
          error('reproduccion', p.lastFailure?.userMessage ?? 'sin detalle');
        }
      }
      try {
        final f = File('$_carpeta\\luna_musica_motor.json');
        final nuevo = File('${f.path}.tmp')
          ..writeAsStringSync(
            jsonEncode({
              'cuando': DateTime.now().millisecondsSinceEpoch,
              'pid': pid,
              'fase': p.phase.name,
              'titulo': p.track?.title,
              'artista': p.track?.artistLabel,
              'segundo': p.position.inSeconds,
              'dura': p.duration.inSeconds,
              'video': p.hasVideo || puente?.video != null,
              'cuenta': app.settings.hasSignedInSession,
              'memoria_mb': ProcessInfo.currentRss ~/ (1024 * 1024),
              'errores': errores,
              'puente': puente?.base,
              'video_url': puente?.video,
              // Con Apple puesta, Moon no debe poner un video de otro lado.
              'de': app.apple.activa ? 'apple' : '',
              // De donde sale el sonido: su volumen es el que mueve Moon.
              'suena': switch (app.playback.motor) {
                final MotorConApple m when m.enApp => 'apple',
                _ => '',
              },
            }),
          );
        nuevo.renameSync(f.path);
      } catch (_) {}
    }

    // La fila, para la lista de los diseños de Moon.
    void escribirFila() {
      final q = app.queue.snapshot;
      final desde = q.currentIndex < 12 ? 0 : q.currentIndex - 12;
      final texto = jsonEncode({
        'actual': q.currentIndex - desde,
        'canciones': [
          for (final i in q.items.skip(desde).take(40))
            {
              'titulo': i.track.title,
              'artista': i.track.artistLabel,
              'album': i.track.album?.name ?? '',
              'dura': i.track.duration.inSeconds,
            },
        ],
      });
      if (texto == fila) return;
      try {
        (File('$_carpeta\\luna_musica_cola.json.tmp')..writeAsStringSync(texto))
            .renameSync('$_carpeta\\luna_musica_cola.json');
        fila = texto;
      } catch (_) {}
    }

    // Al cambiar de cancion, de estado o al hallar su video, Moon lo sabe enseguida.
    app.playback.addListener(() {
      final p = app.playback.snapshot;
      final ahora = '${p.phase}${p.track?.videoId}${p.videoStreamUrl}';
      if (ahora == dicho) return;
      dicho = ahora;
      escribir();
    });
    app.queue.addListener(escribirFila);
    escribirFila();
    _reloj?.cancel();
    _reloj = Timer.periodic(const Duration(seconds: 3), (_) => escribir());
    escribir();
  }

  static void parar() => _reloj?.cancel();
}
