/// Command result, typed failure union, and InnerTube error mapping (`CONTRACTS.md` §1).
///
/// Ownership: `lib/state/`.
/// Allowed imports: `dart:*`, `package:flutter/foundation.dart`, `lib/core/**`, `lib/state/**`.
library;

import 'package:flutter/foundation.dart';
import 'package:ytmusic_client/core/innertube/innertube_client.dart';

@immutable
sealed class CommandResult {
  const CommandResult();

  bool get ok => this is CommandSuccess;
}

final class CommandSuccess<T> extends CommandResult {
  const CommandSuccess([this.value]);

  final T? value;
}

final class CommandFailure extends CommandResult {
  const CommandFailure(this.failure);

  final AppFailure failure;
}

@immutable
sealed class AppFailure {
  const AppFailure(this.userMessage);

  final String userMessage;
}

final class NetworkFailure extends AppFailure {
  const NetworkFailure(super.userMessage, {this.retryAfter});

  final Duration? retryAfter;
}

final class AuthRequired extends AppFailure {
  const AuthRequired([super.userMessage = 'Authentication required.']);
}

final class TrackUnavailable extends AppFailure {
  const TrackUnavailable(
    this.videoId, [
    super.userMessage = 'Track unavailable.',
  ]);

  final String videoId;
}

final class NotFound extends AppFailure {
  const NotFound([super.userMessage = 'Resource not found.']);
}

final class StorageFailure extends AppFailure {
  const StorageFailure([super.userMessage = 'Local storage error.']);
}

final class EngineFailure extends AppFailure {
  const EngineFailure([super.userMessage = 'Audio engine error.']);
}

final class InvalidState extends AppFailure {
  const InvalidState(this.details) : super(details);

  final String details;
}

final class SyncUnavailable extends AppFailure {
  const SyncUnavailable([super.userMessage = 'Sync server unavailable.']);
}

final class Unsupported extends AppFailure {
  const Unsupported([super.userMessage = 'Feature not implemented yet.']);
}

/// Maps typed core [InnerTubeException]s into UI-facing [AppFailure] values.
AppFailure mapInnerTubeException(Object error) {
  return switch (error) {
    InnerTubeAuthException(:final message) => AuthRequired(message),
    InnerTubeNetworkException(:final message, :final retryAfter) =>
      NetworkFailure(message, retryAfter: retryAfter),
    InnerTubeUnavailableException(:final videoId, :final message) =>
      TrackUnavailable(videoId, message),
    InnerTubeShapeException(:final message) => InvalidState(message),
    FormatException(:final message) => InvalidState(message),
    _ => InvalidState('Unexpected error: $error'),
  };
}
