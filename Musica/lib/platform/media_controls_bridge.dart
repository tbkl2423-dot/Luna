/// Platform OS media-controls lifecycle interface (Windows SMTC & Android `audio_service`).
///
/// Ownership: `lib/platform/`. Wired at `lib/main.dart`; all controls funnel directly into
/// `PlaybackState` and `QueueState` commands.
library;

abstract interface class MediaControlsBridge {
  Future<void> initialize();
  Future<void> dispose();
}

final class NoopMediaControlsBridge implements MediaControlsBridge {
  const NoopMediaControlsBridge();

  @override
  Future<void> initialize() async {}

  @override
  Future<void> dispose() async {}
}
