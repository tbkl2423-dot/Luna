import 'dart:async';

import 'package:flutter_test/flutter_test.dart';
import 'package:ytmusic_client/core/playback/motor_con_apple.dart';

import '../../helpers/app_de_apple_falsa.dart';
import '../../helpers/fake_audio_engine.dart';

void main() {
  late FakeAudioEngine sona;
  late AppFalsa app;
  late MotorConApple motor;
  final deApple = MotorConApple.direccion((
    pais: 'mx',
    album: '70',
    cancion: '5',
    segundos: 200,
    titulo: 'Únicos & más',
  ));
  final deSona = Uri.parse('https://audio.example/x');

  setUp(() {
    sona = FakeAudioEngine();
    app = AppFalsa();
    motor = MotorConApple(sona, app);
  });

  test('lo de Apple lo toca su app y lo demas Sona', () async {
    final toca = <bool>[], va = <int>[];
    var fines = 0;
    motor.playingStream.listen(toca.add);
    motor.positionStream.listen((d) => va.add(d.inSeconds));
    motor.completedStream.listen((_) => fines++);
    final abre = motor.open(deApple, startPosition: const Duration(seconds: 9));
    await pumpEventQueue();
    app.avisa(AvisoApple.sonando);
    await abre;
    expect(app.dicho, ['pon Únicos & más 200 9 true']);
    expect(motor.enApp, isTrue);

    app.m.add((
      n: app.n,
      va: const Duration(seconds: 12),
      dura: const Duration(seconds: 200),
      nivel: 0.4,
    ));
    await motor.pause();
    app.avisa(AvisoApple.pausa);
    await motor.play();
    app.avisa(AvisoApple.sonando);
    await motor.seek(const Duration(seconds: 30));
    app.avisa(AvisoApple.fin);
    await pumpEventQueue();
    expect(toca, [true, false, true]);
    expect(va, [12, 30]);
    expect((fines, motor.nivel), (1, 0.0));
    expect(app.dicho.skip(1), ['pausa', 'sigue', 've 30']);

    // Con otra cuenta la app ya no hace falta.
    await motor.open(deSona);
    expect((motor.enApp, app.dicho.last), (false, 'suelta'));
  });

  test('si la app no puede, esa misma cancion la pone Sona', () async {
    final motivos = <String>[];
    motor.respaldo = (uri, motivo) async {
      motivos.add(motivo);
      return (uri: deSona, cabeceras: null);
    };
    final abre = motor.open(deApple);
    await pumpEventQueue();
    app.avisa(AvisoApple.fallo, 'no esta en el album');
    await abre;
    expect(motivos, ['no esta en el album']);
    expect(motor.enApp, isFalse);
  });

  test('si se cierra la app queda en pausa y al seguir se abre ahi', () async {
    final toca = <bool>[];
    motor.playingStream.listen(toca.add);
    final abre = motor.open(deApple);
    await pumpEventQueue();
    app.avisa(AvisoApple.sonando);
    await abre;
    app.m.add((
      n: app.n,
      va: const Duration(seconds: 40),
      dura: const Duration(seconds: 200),
      nivel: 0,
    ));
    app.avisa(AvisoApple.fallo);
    await pumpEventQueue();
    expect(toca, [true, false]);
    unawaited(motor.play());
    await pumpEventQueue();
    expect(app.dicho.last, 'pon Únicos & más 200 40 true');
  });

  test('otra cancion encima no deja esperando a la primera', () async {
    final una = motor.open(deApple);
    await pumpEventQueue();
    final dos = motor.open(deApple);
    await una;
    app.avisa(AvisoApple.sonando);
    await dos;
    expect(app.dicho.where((d) => d.startsWith('pon')), hasLength(2));
  });
}
