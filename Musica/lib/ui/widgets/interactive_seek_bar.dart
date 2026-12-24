/// Smooth scrub bar (4px track, white fill turning accent on hover, hover knob, monospace timestamps).
///
/// Ownership: `lib/ui/widgets/`. NEVER imports `lib/core/`.
library;

import 'package:material_ui/material_ui.dart';
import 'package:ytmusic_client/ui/theme/app_theme.dart';
import 'package:ytmusic_client/ui/theme/formatters.dart';

final class InteractiveSeekBar extends StatefulWidget {
  const InteractiveSeekBar({
    super.key,
    required this.position,
    required this.duration,
    required this.buffered,
    required this.accentColor,
    required this.onSeek,
    this.compact = false,
    this.showTimestamps = true,
    this.horizontalPadding = 12.0,
    this.trackBoxHeight = 24.0,
    this.enabled = true,
  });

  final Duration position;
  final Duration duration;
  final Duration buffered;
  final Color accentColor;
  final ValueChanged<Duration> onSeek;
  final bool compact;
  final bool showTimestamps;
  final double horizontalPadding;
  final double trackBoxHeight;
  final bool enabled;

  @override
  State<InteractiveSeekBar> createState() => _InteractiveSeekBarState();
}

final class _InteractiveSeekBarState extends State<InteractiveSeekBar> {
  double? _dragFraction;
  double? _hoverFraction;

  bool get _canSeek => widget.enabled && widget.duration.inMilliseconds > 0;

  @override
  void didUpdateWidget(covariant InteractiveSeekBar oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (!_canSeek) {
      _dragFraction = null;
      _hoverFraction = null;
    }
  }

  @override
  Widget build(BuildContext context) {
    final totalMs = widget.duration.inMilliseconds;
    final safeTotalMs = totalMs > 0 ? totalMs : 1;
    final liveFraction = (widget.position.inMilliseconds / safeTotalMs).clamp(
      0.0,
      1.0,
    );
    final fraction = totalMs > 0 ? _dragFraction ?? liveFraction : 0.0;
    final displayMs = fraction * totalMs;
    final bufferedFraction = (widget.buffered.inMilliseconds / safeTotalMs)
        .clamp(0.0, 1.0);
    final canSeek = _canSeek;

    final elapsedText = formatClockDuration(
      Duration(milliseconds: displayMs.round()),
    );
    final totalText = formatClockDuration(widget.duration);

    final previewFraction = canSeek ? _dragFraction ?? _hoverFraction : null;
    final isHot = previewFraction != null;
    final activeColor = isHot ? widget.accentColor : AppColors.textPrimary;
    final trackHeight = isHot ? 6.0 : 4.0;
    final thumbRadius = (isHot || !widget.compact) ? 6.5 : 0.0;
    final horizontalPad = widget.horizontalPadding;

    final pct = (fraction * 100).round();
    final incPct = (pct + 5).clamp(0, 100);
    final decPct = (pct - 5).clamp(0, 100);
    final slider = Semantics(
      container: true,
      slider: true,
      enabled: canSeek,
      value: '$pct%',
      increasedValue: canSeek ? '$incPct%' : null,
      decreasedValue: canSeek ? '$decPct%' : null,
      onIncrease: canSeek
          ? () {
              final next = (displayMs + safeTotalMs * 0.05)
                  .clamp(0.0, safeTotalMs.toDouble())
                  .round();
              widget.onSeek(Duration(milliseconds: next));
            }
          : null,
      onDecrease: canSeek
          ? () {
              final next = (displayMs - safeTotalMs * 0.05)
                  .clamp(0.0, safeTotalMs.toDouble())
                  .round();
              widget.onSeek(Duration(milliseconds: next));
            }
          : null,
      child: SizedBox(
        height: widget.trackBoxHeight,
        child: LayoutBuilder(
          builder: (context, constraints) {
            final boxWidth = constraints.maxWidth;
            final trackWidth = (boxWidth - horizontalPad * 2).clamp(
              0.0,
              double.infinity,
            );
            final fillWidth = trackWidth * fraction;
            final bufWidth = totalMs > 0 ? trackWidth * bufferedFraction : 0.0;
            final thumbCenterX = horizontalPad + fillWidth;

            final canPointSeek = canSeek && trackWidth > 0;
            double fractionAt(double dx) =>
                ((dx - horizontalPad) / trackWidth).clamp(0.0, 1.0);

            void updateHover(double dx) {
              final next = fractionAt(dx);
              if (next != _hoverFraction) {
                setState(() => _hoverFraction = next);
              }
            }

            void updateDrag(double dx) {
              final next = fractionAt(dx);
              setState(() {
                _dragFraction = next;
                if (_hoverFraction != null) _hoverFraction = next;
              });
            }

            return MouseRegion(
              cursor: canPointSeek
                  ? SystemMouseCursors.click
                  : SystemMouseCursors.basic,
              onEnter: canPointSeek
                  ? (event) => updateHover(event.localPosition.dx)
                  : null,
              onHover: canPointSeek
                  ? (event) => updateHover(event.localPosition.dx)
                  : null,
              onExit: (_) {
                if (_hoverFraction != null) {
                  setState(() => _hoverFraction = null);
                }
              },
              child: GestureDetector(
                behavior: HitTestBehavior.opaque,
                onTap: () {},
                onTapDown: canPointSeek
                    ? (d) => widget.onSeek(
                        Duration(
                          milliseconds:
                              (fractionAt(d.localPosition.dx) * totalMs)
                                  .round(),
                        ),
                      )
                    : null,
                onHorizontalDragStart: canPointSeek
                    ? (d) => updateDrag(d.localPosition.dx)
                    : null,
                onHorizontalDragUpdate: canPointSeek
                    ? (d) => updateDrag(d.localPosition.dx)
                    : null,
                onHorizontalDragEnd: canPointSeek
                    ? (_) {
                        final targetMs = ((_dragFraction ?? fraction) * totalMs)
                            .round();
                        setState(() => _dragFraction = null);
                        widget.onSeek(Duration(milliseconds: targetMs));
                      }
                    : null,
                onHorizontalDragCancel: canPointSeek
                    ? () => setState(() => _dragFraction = null)
                    : null,
                child: Stack(
                  clipBehavior: Clip.none,
                  alignment: Alignment.centerLeft,
                  children: [
                    // Background track
                    Positioned(
                      left: horizontalPad,
                      right: horizontalPad,
                      child: Container(
                        height: trackHeight,
                        decoration: BoxDecoration(
                          color: AppColors.border,
                          borderRadius: BorderRadius.circular(999),
                        ),
                      ),
                    ),
                    // Buffered segment
                    if (bufWidth > 0)
                      Positioned(
                        left: horizontalPad,
                        child: Container(
                          width: bufWidth,
                          height: trackHeight,
                          decoration: BoxDecoration(
                            color: AppColors.textDim.withValues(alpha: 0.45),
                            borderRadius: BorderRadius.circular(999),
                          ),
                        ),
                      ),
                    // Active played segment
                    if (fillWidth > 0)
                      Positioned(
                        left: horizontalPad,
                        child: Container(
                          width: fillWidth,
                          height: trackHeight,
                          decoration: BoxDecoration(
                            color: activeColor,
                            borderRadius: BorderRadius.circular(999),
                          ),
                        ),
                      ),
                    // Hover/active thumb
                    if (thumbRadius > 0)
                      Positioned(
                        left: (thumbCenterX - thumbRadius).clamp(
                          0.0,
                          (boxWidth - thumbRadius * 2).clamp(
                            0.0,
                            double.infinity,
                          ),
                        ),
                        child: Container(
                          width: thumbRadius * 2,
                          height: thumbRadius * 2,
                          decoration: BoxDecoration(
                            shape: BoxShape.circle,
                            color: AppColors.textPrimary,
                            boxShadow: [
                              BoxShadow(
                                color: widget.accentColor.withValues(
                                  alpha: isHot ? 0.35 : 0.0,
                                ),
                                blurRadius: 8,
                              ),
                            ],
                          ),
                        ),
                      ),
                    if (previewFraction != null && trackWidth > 0) ...[
                      Positioned(
                        left: horizontalPad + trackWidth * previewFraction - 1,
                        child: IgnorePointer(
                          child: SizedBox(
                            width: 2,
                            height: 10,
                            child: ColoredBox(
                              color: Colors.white.withValues(alpha: 0.40),
                            ),
                          ),
                        ),
                      ),
                      Positioned.fill(
                        left: horizontalPad,
                        right: horizontalPad,
                        // The local stack paints above the track without adding
                        // a hit target or a node to the accessibility tree.
                        child: IgnorePointer(
                          child: ExcludeSemantics(
                            child: CustomSingleChildLayout(
                              delegate: _SeekPreviewPosition(
                                fraction: previewFraction,
                                trackHeight: trackHeight,
                              ),
                              child: DecoratedBox(
                                decoration: BoxDecoration(
                                  color: const Color(0xFF16161B),
                                  borderRadius: BorderRadius.circular(8),
                                  border: Border.all(
                                    color: AppColors.borderHover,
                                  ),
                                  boxShadow: const [
                                    BoxShadow(
                                      color: Colors.black38,
                                      blurRadius: 6,
                                      offset: Offset(0, 2),
                                    ),
                                  ],
                                ),
                                child: Padding(
                                  padding: const EdgeInsets.symmetric(
                                    horizontal: 7,
                                    vertical: 4,
                                  ),
                                  child: Text(
                                    formatClockDuration(
                                      Duration(
                                        milliseconds:
                                            (totalMs * previewFraction).round(),
                                      ),
                                      showHours: widget.duration.inHours >= 1,
                                    ),
                                    maxLines: 1,
                                    overflow: TextOverflow.ellipsis,
                                    style: const TextStyle(
                                      fontFamily: AppTheme.fontFamily,
                                      fontSize: 11,
                                      fontWeight: FontWeight.w600,
                                      fontFeatures: AppTheme.tabularNums,
                                      color: AppColors.textPrimary,
                                    ),
                                  ),
                                ),
                              ),
                            ),
                          ),
                        ),
                      ),
                    ],
                  ],
                ),
              ),
            );
          },
        ),
      ),
    );

    if (!widget.showTimestamps) {
      return RepaintBoundary(child: slider);
    }

    if (widget.compact) {
      return RepaintBoundary(
        child: Row(
          children: [
            SizedBox(
              width: 38,
              child: Text(
                elapsedText,
                textAlign: TextAlign.right,
                style: const TextStyle(
                  fontSize: 11,
                  fontFeatures: AppTheme.tabularNums,
                  color: AppColors.textMuted,
                ),
              ),
            ),
            Expanded(child: slider),
            SizedBox(
              width: 38,
              child: Text(
                totalText,
                style: const TextStyle(
                  fontSize: 11,
                  fontFeatures: AppTheme.tabularNums,
                  color: AppColors.textMuted,
                ),
              ),
            ),
          ],
        ),
      );
    }

    return RepaintBoundary(
      child: Column(
        mainAxisSize: MainAxisSize.min,
        children: [
          slider,
          Padding(
            padding: const EdgeInsets.symmetric(horizontal: 12),
            child: Row(
              mainAxisAlignment: MainAxisAlignment.spaceBetween,
              children: [
                Text(
                  elapsedText,
                  style: const TextStyle(
                    fontSize: 12,
                    fontFeatures: AppTheme.tabularNums,
                    color: AppColors.textMuted,
                  ),
                ),
                Text(
                  totalText,
                  style: const TextStyle(
                    fontSize: 12,
                    fontFeatures: AppTheme.tabularNums,
                    color: AppColors.textMuted,
                  ),
                ),
              ],
            ),
          ),
        ],
      ),
    );
  }
}

final class _SeekPreviewPosition extends SingleChildLayoutDelegate {
  const _SeekPreviewPosition({
    required this.fraction,
    required this.trackHeight,
  });

  final double fraction;
  final double trackHeight;

  @override
  BoxConstraints getConstraintsForChild(BoxConstraints constraints) =>
      BoxConstraints(maxWidth: constraints.maxWidth);

  @override
  Offset getPositionForChild(Size size, Size childSize) => Offset(
    (size.width * fraction - childSize.width / 2).clamp(
      0.0,
      size.width - childSize.width,
    ),
    (size.height - trackHeight) / 2 - 10 - childSize.height,
  );

  @override
  bool shouldRelayout(covariant _SeekPreviewPosition oldDelegate) =>
      oldDelegate.fraction != fraction ||
      oldDelegate.trackHeight != trackHeight;
}
