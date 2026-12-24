/// Feedback submission endpoint and validation bounds (`lib/core/feedback/`).
///
/// Ownership: `lib/core/feedback/`. Pure Dart; never imports Flutter UI.
library;

/// Public HTTPS endpoint for Sona Desktop feedback intake (`*.workers.dev/feedback`).
/// Can be overridden at build time via `--dart-define=SONA_FEEDBACK_ENDPOINT=...`.
const String kFeedbackEndpoint = String.fromEnvironment(
  'SONA_FEEDBACK_ENDPOINT',
  defaultValue: 'https://sona-feedback.icbelle-infini.workers.dev/feedback',
);

const String kFeedbackGitHubIssuesUrl =
    'https://github.com/icbelle/sona/issues/new';

const String kFeedbackClientHeaderName = 'X-Sona-Client';
const String kFeedbackClientHeaderValue = 'sona-desktop';

const Duration kFeedbackCooldown = Duration(minutes: 30);
const int kFeedbackMinMessageLength = 10;
const int kFeedbackMaxMessageLength = 1500;
const int kFeedbackMaxContactLength = 120;
const int kFeedbackMaxAppVersionLength = 40;
const int kFeedbackMaxOsVersionLength = 80;
