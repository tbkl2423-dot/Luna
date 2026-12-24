/// Feedback submission controller with persistent 30-minute cooldown (`lib/state/`).
///
/// Ownership: `lib/state/`. Foundation-only reactivity (`ChangeNotifier`).
library;

import 'package:flutter/foundation.dart';
import 'package:ytmusic_client/core/config/settings_store.dart';
import 'package:ytmusic_client/core/feedback/feedback_config.dart';
import 'package:ytmusic_client/core/feedback/feedback_models.dart';
import 'package:ytmusic_client/core/feedback/feedback_service.dart';
import 'package:ytmusic_client/core/update/update_config.dart';
import 'package:ytmusic_client/state/commands.dart';

final class FeedbackState extends ChangeNotifier {
  FeedbackState({
    required this._service,
    required this._settingsStore,
    DateTime Function()? now,
    this._cooldown = kFeedbackCooldown,
    this._appVersion = kAppVersion,
    String? osVersion,
  }) : _now = now ?? DateTime.now,
       _osVersion = osVersion ?? detectFeedbackOsVersion();

  static const String cooldownStorageKey = 'feedbackLastSubmittedAtMs';

  final FeedbackService _service;
  final SettingsStore _settingsStore;
  final DateTime Function() _now;
  final Duration _cooldown;
  final String _appVersion;
  final String _osVersion;

  int? _lastSubmittedAtMs;
  bool _restored = false;
  bool _isSubmitting = false;
  bool _disposed = false;

  bool get isConfigured => _service.isConfigured;
  bool get isSubmitting => _isSubmitting;
  String get appVersion => _appVersion;
  String get osVersion => _osVersion;

  Future<void> restore() async {
    try {
      final stored = await _settingsStore.readAll();
      if (_disposed) return;
      _lastSubmittedAtMs = _parseTimestampMs(stored[cooldownStorageKey]);
      _restored = true;
      notifyListeners();
    } catch (_) {
      _restored = true;
    }
  }

  Duration remainingCooldown() {
    final lastMs = _lastSubmittedAtMs;
    if (lastMs == null) return Duration.zero;
    final nowMs = _now().toUtc().millisecondsSinceEpoch;
    final elapsedMs = nowMs - lastMs;
    if (elapsedMs < 0) {
      // Clock moved backward relative to persisted timestamp; cap at cooldown.
      return _cooldown;
    }
    final remainingMs = _cooldown.inMilliseconds - elapsedMs;
    if (remainingMs <= 0) return Duration.zero;
    return Duration(milliseconds: remainingMs);
  }

  int remainingCooldownMinutes() {
    final remaining = remainingCooldown();
    if (remaining <= Duration.zero) return 0;
    return (remaining.inSeconds + 59) ~/ 60;
  }

  bool get isOnCooldown => remainingCooldown() > Duration.zero;

  Future<CommandResult> submit({
    required FeedbackType type,
    required String message,
    String? contact,
  }) async {
    if (_disposed) {
      return const CommandFailure(
        InvalidState('Feedback controller disposed.'),
      );
    }
    if (_isSubmitting) {
      return const CommandFailure(
        InvalidState('Feedback is already being sent.'),
      );
    }

    if (!_restored) {
      await restore();
      if (_disposed) {
        return const CommandFailure(
          InvalidState('Feedback controller disposed.'),
        );
      }
    }

    final remainingMinutes = remainingCooldownMinutes();
    if (remainingMinutes > 0) {
      return CommandFailure(
        InvalidState(
          remainingMinutes == 1
              ? 'Please wait 1 minute before sending feedback again.'
              : 'Please wait $remainingMinutes minutes before sending feedback again.',
        ),
      );
    }

    final trimmedMessage = message.trim();
    if (trimmedMessage.length < kFeedbackMinMessageLength) {
      return const CommandFailure(
        InvalidState('Please enter at least 10 characters.'),
      );
    }
    if (trimmedMessage.length > kFeedbackMaxMessageLength) {
      return const CommandFailure(
        InvalidState('Message must be 1500 characters or fewer.'),
      );
    }

    final trimmedContact = contact?.trim();
    if (trimmedContact != null &&
        trimmedContact.length > kFeedbackMaxContactLength) {
      return const CommandFailure(
        InvalidState('Contact must be 120 characters or fewer.'),
      );
    }

    _isSubmitting = true;
    notifyListeners();

    try {
      await _service.submit(
        FeedbackPayload(
          type: type,
          message: trimmedMessage,
          contact: trimmedContact == null || trimmedContact.isEmpty
              ? null
              : trimmedContact,
          appVersion: _appVersion,
          osVersion: _osVersion,
        ),
      );
      final submittedAtMs = _now().toUtc().millisecondsSinceEpoch;
      _lastSubmittedAtMs = submittedAtMs;
      _restored = true;
      try {
        await _settingsStore.writeAll(<String, dynamic>{
          cooldownStorageKey: submittedAtMs,
        });
      } catch (_) {
        // Keep in-memory cooldown active even if settings storage fails.
      }
      return const CommandSuccess<void>(null);
    } on FeedbackException catch (e) {
      return CommandFailure(switch (e.code) {
        FeedbackErrorCode.network => NetworkFailure(e.message),
        FeedbackErrorCode.server => NetworkFailure(e.message),
        FeedbackErrorCode.rateLimited => NetworkFailure(e.message),
        FeedbackErrorCode.notConfigured => InvalidState(e.message),
        FeedbackErrorCode.invalidInput => InvalidState(e.message),
      });
    } catch (_) {
      return const CommandFailure(
        NetworkFailure(
          'Could not reach the feedback service. Check your connection and try again.',
        ),
      );
    } finally {
      _isSubmitting = false;
      if (!_disposed) {
        notifyListeners();
      }
    }
  }

  static int? _parseTimestampMs(Object? raw) {
    if (raw is int && raw > 0) return raw;
    if (raw is num && raw > 0) return raw.toInt();
    if (raw is String) {
      final parsed = int.tryParse(raw.trim());
      if (parsed != null && parsed > 0) return parsed;
    }
    return null;
  }

  @override
  void dispose() {
    _disposed = true;
    super.dispose();
  }
}
