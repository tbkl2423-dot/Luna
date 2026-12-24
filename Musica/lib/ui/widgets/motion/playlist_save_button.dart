import 'dart:async';
import 'dart:math' as math;

import 'package:material_ui/material_ui.dart';
import 'package:ytmusic_client/ui/i18n/app_strings.dart';
import 'package:ytmusic_client/ui/theme/sona_icons.dart';
import 'package:ytmusic_client/ui/widgets/beat_indicator.dart';

/// A single confirmation pulse after the playlist write succeeds.
final class PlaylistSaveButton extends StatefulWidget {
  const PlaylistSaveButton({
    super.key,
    required this.strings,
    required this.accent,
    required this.onSave,
  });

  final AppStrings strings;
  final Color accent;
  final Future<bool> Function()? onSave;

  @override
  State<PlaylistSaveButton> createState() => _PlaylistSaveButtonState();
}

final class _PlaylistSaveButtonState extends State<PlaylistSaveButton>
    with SingleTickerProviderStateMixin {
  late final _pulse = AnimationController(
    vsync: this,
    duration: const Duration(milliseconds: 680),
    value: 1,
  );
  bool _busy = false;
  bool _added = false;
  Timer? _reset;

  @override
  void dispose() {
    _reset?.cancel();
    _pulse.dispose();
    super.dispose();
  }

  Future<void> _save() async {
    final save = widget.onSave;
    if (_busy || save == null) return;
    _reset?.cancel();
    setState(() {
      _added = false;
      _busy = true;
    });
    var accepted = false;
    try {
      accepted = await save();
    } finally {
      if (mounted) {
        setState(() {
          _busy = false;
          _added = accepted;
        });
      }
    }
    if (!mounted || !accepted) return;
    if (!MediaQuery.disableAnimationsOf(context)) _pulse.forward(from: 0);
    _reset = Timer(const Duration(milliseconds: 1900), () {
      setState(() => _added = false);
    });
  }

  @override
  Widget build(BuildContext context) {
    final reduced = MediaQuery.disableAnimationsOf(context);
    final duration = reduced
        ? Duration.zero
        : const Duration(milliseconds: 180);
    final color = _added ? widget.accent : Colors.white;
    final label = _added
        ? widget.strings.queueTrackAdded
        : widget.strings.saveQueueButton;
    return Semantics(
      liveRegion: _added,
      button: true,
      label: label,
      child: InkWell(
        borderRadius: BorderRadius.circular(999),
        onTap: _busy || widget.onSave == null ? null : _save,
        child: ExcludeSemantics(
          child: AnimatedBuilder(
            animation: _pulse,
            builder: (_, child) {
              final t = reduced || !_added ? 1.0 : _pulse.value;
              final wave = math.sin(t * math.pi) * (1 - t);
              return Transform.scale(
                scale: 1 + .095 * wave,
                child: AnimatedContainer(
                  duration: duration,
                  padding: const EdgeInsets.symmetric(
                    horizontal: 14,
                    vertical: 7,
                  ),
                  decoration: BoxDecoration(
                    color: color.withValues(alpha: _added ? .17 : .10),
                    borderRadius: BorderRadius.circular(999),
                    border: Border.all(
                      color: color.withValues(alpha: _added ? .60 : .14),
                    ),
                    boxShadow: [
                      BoxShadow(
                        color: color.withValues(alpha: .35 * wave),
                        blurRadius: 16,
                      ),
                    ],
                  ),
                  child: Row(
                    mainAxisSize: MainAxisSize.min,
                    children: [
                      if (_busy)
                        const BeatIndicator.compact(size: 17)
                      else if (_added)
                        CustomPaint(
                          key: const Key('playlist-save-confirmed'),
                          painter: _SaveBurst(t, color),
                          child: Transform.scale(
                            scale: Curves.easeOutBack.transform(
                              (t * 1.9).clamp(0.0, 1.0),
                            ),
                            child: Icon(
                              SonaIcons.checkCircleFill,
                              size: 17,
                              color: color,
                            ),
                          ),
                        )
                      else
                        const Icon(
                          SonaIcons.addToPlaylist,
                          size: 17,
                          color: Colors.white,
                        ),
                      const SizedBox(width: 6),
                      child!,
                    ],
                  ),
                ),
              );
            },
            child: AnimatedSwitcher(
              duration: duration,
              transitionBuilder: (child, animation) => FadeTransition(
                opacity: animation,
                child: SlideTransition(
                  position: Tween<Offset>(
                    begin: const Offset(0, .32),
                    end: Offset.zero,
                  ).animate(animation),
                  child: child,
                ),
              ),
              child: Text(
                label,
                key: ValueKey(label),
                style: TextStyle(
                  fontSize: 13,
                  fontWeight: FontWeight.w600,
                  color: color,
                ),
              ),
            ),
          ),
        ),
      ),
    );
  }
}

final class _SaveBurst extends CustomPainter {
  const _SaveBurst(this.t, this.color);
  final double t;
  final Color color;

  @override
  void paint(Canvas canvas, Size size) {
    if (t >= 1) return;
    final center = size.center(Offset.zero);
    final paint = Paint()
      ..strokeCap = StrokeCap.round
      ..strokeWidth = 1.6
      ..color = color.withValues(alpha: (1 - t) * .95);
    final radius = 7 + 8 * Curves.easeOutCubic.transform(t);
    for (var i = 0; i < 6; i++) {
      final angle = math.pi / 6 + i * math.pi / 3;
      canvas.drawLine(
        center + Offset.fromDirection(angle, radius),
        center + Offset.fromDirection(angle, radius + 3.5 * (1 - t)),
        paint,
      );
    }
  }

  @override
  bool shouldRepaint(_SaveBurst old) => old.t != t || old.color != color;
}
