/// Compile-time configuration for Discord Rich Presence (`lib/core/discord/`).
///
/// Ownership: `lib/core/discord/`. Pure Dart; never imports Flutter UI libraries.
library;

/// Discord Application ID injected via `--dart-define=SONA_DISCORD_APP_ID=...`,
/// defaulting to Sona's official public Discord Application ID.
/// Users may still override this in Settings if desired.
const String kDiscordAppId = String.fromEnvironment(
  'SONA_DISCORD_APP_ID',
  defaultValue: '1585314098680438999',
);

/// Asset key uploaded in the Discord Developer Portal for Sona's badge icon.
const String kDiscordSmallImageKey = 'sona_logo';
