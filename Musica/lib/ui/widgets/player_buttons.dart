import 'package:material_ui/material_ui.dart';
import 'package:ytmusic_client/ui/theme/app_theme.dart';
import 'package:ytmusic_client/ui/theme/sona_icons.dart';
import 'package:ytmusic_client/ui/widgets/beat_indicator.dart';

final class PlayPauseHoverButton extends StatefulWidget {
  const PlayPauseHoverButton({
    super.key,
    required this.tooltip,
    required this.isPlaying,
    required this.isBusy,
    required this.onTap,
  });

  final String tooltip;
  final bool isPlaying;
  final bool isBusy;
  final VoidCallback onTap;

  @override
  State<PlayPauseHoverButton> createState() => _PlayPauseHoverButtonState();
}

final class _PlayPauseHoverButtonState extends State<PlayPauseHoverButton> {
  bool _hovered = false;
  bool _pressed = false;

  @override
  Widget build(BuildContext context) {
    final disableAnim = MediaQuery.disableAnimationsOf(context);
    final bgColor = _pressed
        ? AppColors.textPrimary.withValues(alpha: 0.85)
        : (_hovered ? Colors.white : AppColors.textPrimary);

    return Tooltip(
      message: widget.tooltip,
      child: MouseRegion(
        cursor: SystemMouseCursors.click,
        onEnter: (_) => setState(() => _hovered = true),
        onExit: (_) => setState(() {
          _hovered = false;
          _pressed = false;
        }),
        child: GestureDetector(
          onTapDown: (_) => setState(() => _pressed = true),
          onTapCancel: () => setState(() => _pressed = false),
          onTapUp: (_) => setState(() => _pressed = false),
          child: InkWell(
            onTap: widget.onTap,
            borderRadius: BorderRadius.circular(999),
            child: AnimatedContainer(
              duration: disableAnim
                  ? Duration.zero
                  : const Duration(milliseconds: 120),
              curve: Curves.easeOutCubic,
              width: 44,
              height: 44,
              decoration: BoxDecoration(
                shape: BoxShape.circle,
                color: bgColor,
                boxShadow: _hovered && !_pressed
                    ? [
                        BoxShadow(
                          color: Colors.white.withValues(alpha: 0.16),
                          blurRadius: 12,
                        ),
                      ]
                    : null,
              ),
              child: widget.isBusy
                  ? const Center(
                      child: BeatIndicator.compact(
                        size: 18,
                        color: AppColors.onOffWhite,
                      ),
                    )
                  : AnimatedSwitcher(
                      duration: disableAnim
                          ? Duration.zero
                          : const Duration(milliseconds: 140),
                      switchInCurve: Curves.easeOutCubic,
                      switchOutCurve: Curves.easeInCubic,
                      child: Icon(
                        widget.isPlaying ? SonaIcons.pause : SonaIcons.play,
                        key: ValueKey<bool>(widget.isPlaying),
                        size: 20,
                        color: AppColors.onOffWhite,
                      ),
                    ),
            ),
          ),
        ),
      ),
    );
  }
}

final class PlayerBarIconButton extends StatefulWidget {
  const PlayerBarIconButton({
    super.key,
    required this.tooltip,
    required this.icon,
    required this.onPressed,
    this.size = 38,
    this.height,
    this.iconSize = 20,
    this.color,
    this.active = false,
    this.showActiveDot = true,
    this.accentColor = AppColors.defaultAccent,
  });

  final String tooltip;
  final IconData icon;
  final VoidCallback? onPressed;
  final double size;
  final double? height;
  final double iconSize;
  final Color? color;
  final bool active;
  final bool showActiveDot;
  final Color accentColor;

  @override
  State<PlayerBarIconButton> createState() => _PlayerBarIconButtonState();
}

final class _PlayerBarIconButtonState extends State<PlayerBarIconButton> {
  bool _hovered = false;
  bool _pressed = false;

  @override
  Widget build(BuildContext context) {
    final enabled = widget.onPressed != null;
    final resolvedColor = widget.active
        ? widget.accentColor
        : (widget.color ??
              (_hovered && enabled
                  ? AppColors.iconHover
                  : AppColors.iconMuted));

    return Semantics(
      container: true,
      button: true,
      enabled: enabled,
      child: Tooltip(
        message: widget.tooltip,
        child: MouseRegion(
          cursor: enabled ? SystemMouseCursors.click : SystemMouseCursors.basic,
          onEnter: (_) => setState(() => _hovered = true),
          onExit: (_) => setState(() {
            _hovered = false;
            _pressed = false;
          }),
          child: GestureDetector(
            behavior: HitTestBehavior.opaque,
            onTap: enabled ? null : () {},
            onTapDown: enabled ? (_) => setState(() => _pressed = true) : null,
            onTapCancel: () => setState(() => _pressed = false),
            onTapUp: (_) => setState(() => _pressed = false),
            child: Stack(
              alignment: Alignment.bottomCenter,
              children: [
                InkWell(
                  onTap: widget.onPressed,
                  borderRadius: BorderRadius.circular(999),
                  child: AnimatedContainer(
                    duration: const Duration(milliseconds: 120),
                    width: widget.size,
                    height: widget.height ?? widget.size,
                    decoration: BoxDecoration(
                      borderRadius: BorderRadius.circular(999),
                      color: enabled && _pressed
                          ? Colors.white.withValues(alpha: 0.14)
                          : (enabled && _hovered
                                ? Colors.white.withValues(alpha: 0.09)
                                : Colors.transparent),
                    ),
                    child: TweenAnimationBuilder<Color?>(
                      tween: ColorTween(end: resolvedColor),
                      duration: MediaQuery.disableAnimationsOf(context)
                          ? Duration.zero
                          : const Duration(milliseconds: 180),
                      builder: (_, color, _) => Icon(
                        widget.icon,
                        size: widget.iconSize,
                        color: color,
                      ),
                    ),
                  ),
                ),
                if (widget.active && widget.showActiveDot)
                  Positioned(
                    bottom: 3,
                    child: Container(
                      width: 4,
                      height: 4,
                      decoration: BoxDecoration(
                        shape: BoxShape.circle,
                        color: widget.accentColor,
                      ),
                    ),
                  ),
              ],
            ),
          ),
        ),
      ),
    );
  }
}
