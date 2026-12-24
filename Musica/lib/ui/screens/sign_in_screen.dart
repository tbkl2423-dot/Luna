/// Minimalist first-launch and signed-out Sign In view rendered over the
/// full-screen Shore wave backdrop.
///
/// Ownership: `lib/ui/screens/`. Uses `package:material_ui/material_ui.dart` and
/// `lib/state/` only; NEVER imports `lib/core/`.
library;

import 'dart:math' as math;

import 'package:material_ui/material_ui.dart';
import 'package:ytmusic_client/state/app_state.dart';
import 'package:ytmusic_client/state/commands.dart';
import 'package:ytmusic_client/ui/i18n/app_strings.dart';
import 'package:ytmusic_client/ui/theme/app_theme.dart';
import 'package:ytmusic_client/ui/widgets/cookie_import_dialog.dart';

final class SignInScreen extends StatefulWidget {
  const SignInScreen({
    super.key,
    required this.appState,
    required this.strings,
  });

  final AppState appState;
  final AppStrings strings;

  @override
  State<SignInScreen> createState() => _SignInScreenState();
}

final class _SignInScreenState extends State<SignInScreen> {
  String? _errorMessage;

  Future<void> _continueWithGoogle() async {
    final settings = widget.appState.settings;
    final strings = widget.strings;
    setState(() => _errorMessage = null);

    if (!settings.supportsGoogleSignIn) {
      final raw = await showCookieImportDialog(
        context,
        strings,
        addAccount: true,
      );
      if (!mounted || raw == null || raw.isEmpty) return;
      final res = await settings.importCookieHeader(raw);
      if (!mounted) return;
      if (!res.ok) {
        setState(() => _errorMessage = strings.cookiesFailed);
      }
      return;
    }

    final result = await settings.signInWithGoogle(
      windowTitle: strings.googleSignInWindowTitle,
    );
    if (!mounted) return;
    if (result case CommandFailure(:final failure)) {
      setState(
        () => _errorMessage = failure.userMessage.isNotEmpty
            ? failure.userMessage
            : strings.googleSignInFailed,
      );
    }
  }

  @override
  Widget build(BuildContext context) {
    final settings = widget.appState.settings;
    final strings = widget.strings;

    return AnimatedBuilder(
      animation: settings,
      builder: (context, _) {
        final signingInGoogle = settings.isSigningInWithGoogle;
        final signingOut = settings.isSigningOutLastAccount;
        final showBusyIndicator =
            signingInGoogle || (settings.isSwitchingAccount && !signingOut);
        final interactive = !showBusyIndicator && !signingOut;
        final isCompact = MediaQuery.sizeOf(context).width < 600;

        return Scaffold(
          key: const ValueKey('sign-in-screen'),
          backgroundColor: Colors.transparent,
          body: SafeArea(
            child: Center(
              child: SingleChildScrollView(
                padding: EdgeInsets.symmetric(
                  horizontal: isCompact ? 24 : 32,
                  vertical: 32,
                ),
                child: ConstrainedBox(
                  constraints: const BoxConstraints(maxWidth: 340),
                  child: Column(
                    mainAxisSize: MainAxisSize.min,
                    crossAxisAlignment: CrossAxisAlignment.stretch,
                    children: [
                      Text(
                        strings.signInTitle,
                        textAlign: TextAlign.center,
                        style: TextStyle(
                          fontSize: isCompact ? 38 : 48,
                          fontWeight: FontWeight.w700,
                          letterSpacing: -1.4,
                          height: 1.1,
                          color: AppColors.textPrimary,
                        ),
                      ),
                      const SizedBox(height: 30),
                      _GoogleSignInButton(
                        key: const ValueKey('sign-in-google'),
                        label: strings.continueWithGoogle,
                        enabled: interactive,
                        onPressed: _continueWithGoogle,
                      ),
                      if (showBusyIndicator) ...[
                        const SizedBox(height: 20),
                        Text(
                          signingInGoogle
                              ? strings.waitingForGoogleSignIn
                              : strings.switchingAccount,
                          textAlign: TextAlign.center,
                          style: const TextStyle(
                            fontSize: 13,
                            color: AppColors.textMuted,
                          ),
                        ),
                        const SizedBox(height: 10),
                        ClipRRect(
                          borderRadius: BorderRadius.circular(999),
                          child: const LinearProgressIndicator(minHeight: 2),
                        ),
                      ],
                      if (_errorMessage != null) ...[
                        const SizedBox(height: 16),
                        Text(
                          _errorMessage!,
                          textAlign: TextAlign.center,
                          style: const TextStyle(
                            fontSize: 13,
                            color: AppColors.danger,
                          ),
                        ),
                      ],
                    ],
                  ),
                ),
              ),
            ),
          ),
        );
      },
    );
  }
}

final class _GoogleSignInButton extends StatefulWidget {
  const _GoogleSignInButton({
    super.key,
    required this.label,
    required this.enabled,
    required this.onPressed,
  });

  final String label;
  final bool enabled;
  final VoidCallback onPressed;

  @override
  State<_GoogleSignInButton> createState() => _GoogleSignInButtonState();
}

final class _GoogleSignInButtonState extends State<_GoogleSignInButton> {
  bool _hovered = false;

  @override
  Widget build(BuildContext context) {
    final disableAnim = MediaQuery.disableAnimationsOf(context);
    return MouseRegion(
      cursor: widget.enabled
          ? SystemMouseCursors.click
          : SystemMouseCursors.basic,
      onEnter: (_) => setState(() => _hovered = true),
      onExit: (_) => setState(() => _hovered = false),
      child: Opacity(
        opacity: widget.enabled ? 1.0 : 0.55,
        child: Material(
          color: Colors.transparent,
          borderRadius: BorderRadius.circular(14),
          child: InkWell(
            onTap: widget.enabled ? widget.onPressed : null,
            borderRadius: BorderRadius.circular(14),
            child: AnimatedContainer(
              duration: disableAnim
                  ? Duration.zero
                  : const Duration(milliseconds: 160),
              curve: Curves.easeOutCubic,
              height: 52,
              padding: const EdgeInsets.symmetric(horizontal: 18),
              decoration: BoxDecoration(
                color: _hovered
                    ? Colors.white.withValues(alpha: 0.12)
                    : Colors.black.withValues(alpha: 0.56),
                borderRadius: BorderRadius.circular(14),
                border: Border.all(
                  color: _hovered
                      ? Colors.white.withValues(alpha: 0.28)
                      : Colors.white.withValues(alpha: 0.14),
                ),
              ),
              child: Row(
                mainAxisAlignment: MainAxisAlignment.center,
                children: [
                  Container(
                    width: 26,
                    height: 26,
                    decoration: BoxDecoration(
                      color: Colors.white.withValues(alpha: 0.08),
                      shape: BoxShape.circle,
                    ),
                    alignment: Alignment.center,
                    child: const CustomPaint(
                      size: Size.square(15),
                      painter: _GoogleGMark(),
                    ),
                  ),
                  const SizedBox(width: 12),
                  Flexible(
                    child: Text(
                      widget.label,
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                      style: const TextStyle(
                        fontSize: 14.5,
                        fontWeight: FontWeight.w600,
                        letterSpacing: -0.1,
                        color: AppColors.textPrimary,
                      ),
                    ),
                  ),
                ],
              ),
            ),
          ),
        ),
      ),
    );
  }
}

final class _GoogleGMark extends CustomPainter {
  const _GoogleGMark();

  @override
  void paint(Canvas canvas, Size size) {
    final center = size.center(Offset.zero);
    final stroke = size.shortestSide * 0.21;
    final radius = (size.shortestSide - stroke) / 2;
    final rect = Rect.fromCircle(center: center, radius: radius);

    Paint arcPaint(Color color) => Paint()
      ..color = color
      ..style = PaintingStyle.stroke
      ..strokeWidth = stroke
      ..strokeCap = StrokeCap.butt;

    // Red top-left arc
    canvas.drawArc(
      rect,
      -math.pi * 0.80,
      math.pi * 0.57,
      false,
      arcPaint(const Color(0xFFEA4335)),
    );
    // Yellow bottom-left arc
    canvas.drawArc(
      rect,
      math.pi * 0.72,
      math.pi * 0.48,
      false,
      arcPaint(const Color(0xFFFBBC05)),
    );
    // Green bottom arc
    canvas.drawArc(
      rect,
      math.pi * 0.18,
      math.pi * 0.56,
      false,
      arcPaint(const Color(0xFF34A853)),
    );
    // Blue right arc + horizontal G crossbar (flush at 3 o'clock)
    canvas.drawArc(
      rect,
      0.0,
      math.pi * 0.20,
      false,
      arcPaint(const Color(0xFF4285F4)),
    );
    canvas.drawLine(
      Offset(center.dx - stroke * 0.05, center.dy + stroke * 0.04),
      Offset(center.dx + radius + stroke * 0.48, center.dy + stroke * 0.04),
      Paint()
        ..color = const Color(0xFF4285F4)
        ..style = PaintingStyle.stroke
        ..strokeWidth = stroke
        ..strokeCap = StrokeCap.butt,
    );
  }

  @override
  bool shouldRepaint(covariant _GoogleGMark oldDelegate) => false;
}
