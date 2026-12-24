/// Una app de Apple Music de mentira: anota lo que se le pide.
library;

import 'dart:async';

import 'package:ytmusic_client/core/playback/motor_con_apple.dart';

final class AppFalsa implements AppDeApple {
  final a =
      StreamController<({AvisoApple que, int n, String motivo})>.broadcast(
        sync: true,
      );
  final m =
      StreamController<
        ({int n, Duration va, Duration dura, double nivel})
      >.broadcast(sync: true);
  final dicho = <String>[];
  int n = 0;

  void avisa(AvisoApple que, [String motivo = '']) =>
      a.add((que: que, n: n, motivo: motivo));

  @override
  bool get instalada => true;
  @override
  Stream<({AvisoApple que, int n, String motivo})> get avisos => a.stream;
  @override
  Stream<({int n, Duration va, Duration dura, double nivel})> get marcha =>
      m.stream;
  @override
  void abre() => dicho.add('abre');
  @override
  void prepara(PedidoApple p) => dicho.add('prepara ${p.album}');
  @override
  void pon(
    int n,
    PedidoApple p, {
    required Duration desde,
    required bool toca,
  }) {
    this.n = n;
    dicho.add('pon ${p.titulo} ${p.segundos} ${desde.inSeconds} $toca');
  }

  @override
  void sigue() => dicho.add('sigue');
  @override
  void pausa() => dicho.add('pausa');
  @override
  void ve(Duration a) => dicho.add('ve ${a.inSeconds}');
  @override
  void volumen(double v) {}
  @override
  void suelta() => dicho.add('suelta');
  String contesta = '';
  @override
  Future<String> favorita(PedidoApple p, {required bool si}) async {
    dicho.add('favorita ${p.titulo} $si');
    return contesta;
  }

  @override
  Future<String> agrega(PedidoApple p, String lista) async {
    dicho.add('agrega ${p.titulo} a $lista');
    return contesta;
  }

  @override
  Future<void> cerrar() async {}
}
