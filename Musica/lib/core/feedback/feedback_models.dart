/// Feedback domain models, OS label helper, and typed errors (`lib/core/feedback/`).
///
/// Ownership: `lib/core/feedback/`. Pure Dart; never imports Flutter UI.
library;

import 'dart:io';

enum FeedbackType {
  bug,
  feature,
  suggestion,
  other;

  String get wireValue => switch (this) {
    FeedbackType.bug => 'bug',
    FeedbackType.feature => 'feature',
    FeedbackType.suggestion => 'suggestion',
    FeedbackType.other => 'other',
  };
}

enum FeedbackErrorCode {
  notConfigured,
  invalidInput,
  network,
  server,
  rateLimited,
}

final class FeedbackPayload {
  const FeedbackPayload({
    required this.type,
    required this.message,
    this.contact,
    required this.appVersion,
    required this.osVersion,
  });

  final FeedbackType type;
  final String message;
  final String? contact;
  final String appVersion;
  final String osVersion;

  Map<String, Object?> toJson() {
    final trimmedContact = contact?.trim();
    return <String, Object?>{
      'type': type.wireValue,
      'message': message.trim(),
      if (trimmedContact != null && trimmedContact.isNotEmpty)
        'contact': trimmedContact,
      'appVersion': appVersion.trim(),
      'osVersion': osVersion.trim(),
    };
  }
}

final class FeedbackException implements Exception {
  const FeedbackException(this.code, this.message, {this.statusCode});

  final FeedbackErrorCode code;
  final String message;
  final int? statusCode;

  @override
  String toString() => 'FeedbackException($code, status=$statusCode): $message';
}

/// Returns a concise, privacy-safe OS label (for example `Windows 11`) without
/// exposing hostnames, usernames, or full system build strings.
String detectFeedbackOsVersion({
  String? operatingSystem,
  String? operatingSystemVersion,
}) {
  final os = (operatingSystem ?? Platform.operatingSystem).toLowerCase();
  final rawVersion = operatingSystemVersion ?? Platform.operatingSystemVersion;

  if (os == 'windows') {
    final buildMatch =
        RegExp(r'10\.0\.(\d+)').firstMatch(rawVersion) ??
        RegExp(r'Build\s+(\d+)', caseSensitive: false).firstMatch(rawVersion);
    if (buildMatch != null) {
      final build = int.tryParse(buildMatch.group(1)!);
      if (build != null) {
        return build >= 22000 ? 'Windows 11' : 'Windows 10';
      }
    }
    return 'Windows';
  }

  return switch (os) {
    'macos' => 'macOS',
    'linux' => 'Linux',
    'android' => 'Android',
    'ios' => 'iOS',
    _ => 'Desktop',
  };
}
