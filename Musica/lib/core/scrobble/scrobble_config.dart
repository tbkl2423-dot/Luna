/// Compile-time configuration constants for ListenBrainz scrobbling.
///
/// Ownership: `lib/core/scrobble/`. Pure Dart; never imports Flutter UI libraries.
library;

const String kDefaultListenBrainzBaseUrl = 'https://api.listenbrainz.org';
const Duration kScrobbleMinTrackDuration = Duration(seconds: 30);
const Duration kScrobbleMaxListenThreshold = Duration(minutes: 4);
const double kScrobbleDurationRatio = 0.50;
const int kScrobbleMaxRetryAttempts = 10;
