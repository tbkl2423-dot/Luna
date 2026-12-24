import 'package:material_ui/material_ui.dart';
import 'package:ytmusic_client/ui/i18n/app_strings.dart';

final class ProviderBadge extends StatelessWidget {
  const ProviderBadge({super.key, required this.strings, this.compact = false});

  final AppStrings strings;
  final bool compact;

  static const Color youtubeAccent = Color(0xFFFF4E45);

  @override
  Widget build(BuildContext context) {
    final label = strings.providerYouTubeMusic;
    return Tooltip(
      message: label,
      excludeFromSemantics: true,
      child: Semantics(
        image: true,
        label: label,
        child: ExcludeSemantics(child: ProviderLogo(size: compact ? 20 : 24)),
      ),
    );
  }
}

final class ProviderLogo extends StatelessWidget {
  const ProviderLogo({super.key, required this.size});
  final double size;
  @override
  Widget build(BuildContext context) {
    return CustomPaint(
      size: Size.square(size),
      painter: const _YouTubeMusicMark(),
    );
  }
}

final class _YouTubeMusicMark extends CustomPainter {
  const _YouTubeMusicMark();
  @override
  void paint(Canvas canvas, Size size) {
    final center = size.center(Offset.zero);
    final radius = size.shortestSide / 2;
    canvas.drawCircle(center, radius, Paint()..color = const Color(0xFFFF0033));
    final white = Paint()..color = Colors.white;
    canvas.drawCircle(
      center,
      radius * 0.68,
      white
        ..style = PaintingStyle.stroke
        ..strokeWidth = radius * 0.075,
    );
    canvas.drawPath(
      Path()
        ..moveTo(radius * 0.8, radius * 0.61)
        ..lineTo(radius * 1.43, radius)
        ..lineTo(radius * 0.8, radius * 1.39)
        ..close(),
      white..style = PaintingStyle.fill,
    );
  }

  @override
  bool shouldRepaint(_YouTubeMusicMark oldDelegate) => false;
}
