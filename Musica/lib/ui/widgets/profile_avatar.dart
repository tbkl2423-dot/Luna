/// Circular user profile avatar supporting local file paths, `http(s)` URLs, and initials fallback.
///
/// Ownership: `lib/ui/widgets/`. Uses `package:material_ui/material_ui.dart` only; NEVER imports `lib/core/`.
library;

import 'dart:io';

import 'package:material_ui/material_ui.dart';
import 'package:ytmusic_client/ui/theme/app_theme.dart';

/// Computes 1–2 uppercase initials from a display name or email address.
String computeProfileInitials({
  String? displayName,
  String? email,
  bool authenticated = false,
}) {
  final cleanName = displayName?.trim() ?? '';
  if (cleanName.isNotEmpty) {
    final parts = cleanName
        .split(RegExp(r'\s+'))
        .where((p) => p.isNotEmpty)
        .toList();
    if (parts.length >= 2) {
      return '${parts.first[0]}${parts.last[0]}'.toUpperCase();
    }
    if (parts.first.length >= 2) {
      return parts.first.substring(0, 2).toUpperCase();
    }
    return parts.first.toUpperCase();
  }
  final cleanEmail = email?.trim() ?? '';
  if (cleanEmail.isNotEmpty) {
    final local = cleanEmail.split('@').first;
    if (local.length >= 2) {
      return local.substring(0, 2).toUpperCase();
    }
    return local.toUpperCase();
  }
  return authenticated ? 'YT' : 'SO';
}

final class ProfileAvatar extends StatelessWidget {
  const ProfileAvatar({
    super.key,
    required this.initials,
    this.source,
    this.size = 30,
    this.borderColor,
  });

  /// Local image file path or `http(s)://` URL.
  final String? source;
  final String initials;
  final double size;
  final Color? borderColor;

  @override
  Widget build(BuildContext context) {
    final cleanSource = source?.trim() ?? '';
    Widget fallback() => Container(
      width: size,
      height: size,
      decoration: BoxDecoration(
        shape: BoxShape.circle,
        color: AppColors.card,
        border: borderColor != null
            ? Border.all(color: borderColor!, width: 1)
            : null,
      ),
      alignment: Alignment.center,
      child: Text(
        initials,
        style: TextStyle(
          fontSize: (size * 0.38).clamp(10.0, 20.0),
          fontWeight: FontWeight.w700,
          color: AppColors.textPrimary,
        ),
      ),
    );

    if (cleanSource.isEmpty) {
      return fallback();
    }

    Widget image;
    if (cleanSource.startsWith('http://') ||
        cleanSource.startsWith('https://')) {
      image = Image.network(
        cleanSource,
        width: size,
        height: size,
        fit: BoxFit.cover,
        errorBuilder: (_, _, _) => fallback(),
      );
    } else {
      final file = File(cleanSource);
      if (!file.existsSync()) {
        return fallback();
      }
      image = Image.file(
        file,
        width: size,
        height: size,
        fit: BoxFit.cover,
        errorBuilder: (_, _, _) => fallback(),
      );
    }

    return Container(
      width: size,
      height: size,
      decoration: BoxDecoration(
        shape: BoxShape.circle,
        color: AppColors.card,
        border: borderColor != null
            ? Border.all(color: borderColor!, width: 1)
            : null,
      ),
      child: ClipOval(child: image),
    );
  }
}
