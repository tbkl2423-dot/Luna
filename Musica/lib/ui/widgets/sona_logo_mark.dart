import 'package:material_ui/material_ui.dart';

final class SonaLogoMark extends StatelessWidget {
  const SonaLogoMark({
    super.key,
    this.size = 24,
    this.color = const Color(0xFFF4F4F6),
  });

  final double size;
  final Color color;

  @override
  Widget build(BuildContext context) {
    return CustomPaint(
      size: Size.square(size),
      painter: _SonaLogoMarkPainter(color),
    );
  }
}

final class _SonaLogoMarkPainter extends CustomPainter {
  const _SonaLogoMarkPainter(this.color);

  final Color color;

  static const double _viewBoxSize = 1024;
  static const double _emblemScale = 0.88;
  static const Offset _rotationCenter = Offset(453, 364);

  // The official SVG draws this lobe twice, rotating the second by 180°.
  static final Path _wave = Path()
    ..moveTo(286, 397)
    ..cubicTo(312, 328, 345, 227, 393, 151)
    ..cubicTo(450.6, 59.8, 527, 10.5, 610, 10.5)
    ..cubicTo(727, 10.5, 814, 113, 896, 296)
    ..cubicTo(900.1, 305.15, 899, 309, 890, 309)
    ..lineTo(845, 309)
    ..cubicTo(830, 309, 824, 303, 814, 291)
    ..cubicTo(744, 207, 679, 164.5, 610, 164.5)
    ..cubicTo(529, 164.5, 468, 224, 410, 293)
    ..cubicTo(357.8, 355.1, 322, 394, 294, 402)
    ..cubicTo(287, 404, 283.4, 403.9, 286, 397)
    ..close();

  @override
  void paint(Canvas canvas, Size size) {
    if (size.isEmpty) return;

    final scale = size.shortestSide / _viewBoxSize * _emblemScale;
    final paint = Paint()..color = color;
    canvas.save();
    canvas.translate(size.width / 2, size.height / 2);
    canvas.scale(scale);
    canvas.translate(-_rotationCenter.dx, -_rotationCenter.dy);
    canvas.drawPath(_wave, paint);
    canvas.translate(2 * _rotationCenter.dx, 2 * _rotationCenter.dy);
    canvas.scale(-1, -1);
    canvas.drawPath(_wave, paint);
    canvas.restore();
  }

  @override
  bool shouldRepaint(covariant _SonaLogoMarkPainter oldDelegate) =>
      oldDelegate.color != color;
}
