/// Luna: el fragmento oficial de un video de Apple, sin sonido y repitiendose mientras suena la cancion.
///
/// No va a la par de la cancion como `SyncedVideoViewport`: dura medio minuto.
library;

import 'dart:async';

import 'package:material_ui/material_ui.dart';
import 'package:media_kit/media_kit.dart' as mk;
import 'package:media_kit_video/media_kit_video.dart' as mk_video;

final class VideoEnBucle extends StatefulWidget {
  const VideoEnBucle({
    super.key,
    required this.url,
    required this.suena,
    this.alEstarListo,
  });

  final String url;
  final bool suena;
  final ValueChanged<bool>? alEstarListo;

  static bool es(String? url) =>
      Uri.tryParse(url ?? '')?.host.endsWith('.itunes.apple.com') ?? false;

  @override
  State<VideoEnBucle> createState() => _VideoEnBucleState();
}

final class _VideoEnBucleState extends State<VideoEnBucle> {
  mk.Player? _player;
  mk_video.VideoController? _controller;
  StreamSubscription<int?>? _ancho;

  @override
  void initState() {
    super.initState();
    if (WidgetsBinding.instance is WidgetsFlutterBinding) unawaited(_abre());
  }

  Future<void> _abre() async {
    final p = mk.Player(
      configuration: const mk.PlayerConfiguration(
        title: 'Sona Video',
        muted: true,
      ),
    );
    if (p.platform case final mk.NativePlayer n) {
      await n.setProperty('aid', 'no');
      await n.setProperty('hwdec', 'no');
    }
    final c = mk_video.VideoController(
      p,
      configuration: const mk_video.VideoControllerConfiguration(
        enableHardwareAcceleration: true,
        hwdec: 'no',
      ),
    );
    if (!mounted) return p.dispose();
    setState(() {
      _player = p;
      _controller = c;
    });
    _ancho = p.stream.width.listen((w) {
      if (mounted) widget.alEstarListo?.call((w ?? 0) > 0);
    });
    await p.setPlaylistMode(mk.PlaylistMode.single);
    await p.open(mk.Media(widget.url), play: widget.suena);
  }

  @override
  void didUpdateWidget(VideoEnBucle antes) {
    super.didUpdateWidget(antes);
    final p = _player;
    if (p == null) return;
    if (antes.url != widget.url) {
      unawaited(p.open(mk.Media(widget.url), play: widget.suena));
    } else if (antes.suena != widget.suena) {
      unawaited(widget.suena ? p.play() : p.pause());
    }
  }

  @override
  void dispose() {
    unawaited(_ancho?.cancel());
    unawaited(_player?.dispose());
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final c = _controller;
    return ColoredBox(
      color: Colors.black,
      child: c == null
          ? null
          : mk_video.Video(
              controller: c,
              fit: BoxFit.cover,
              controls: mk_video.NoVideoControls,
            ),
    );
  }
}
