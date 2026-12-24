/// Application configuration, InnerTube endpoints, client identities, retry settings, and flags.
///
/// Ownership: `lib/core/config/`. Pure Dart; never imports Flutter UI libraries.
library;

import 'package:ytmusic_client/core/config/client_identity.dart';

final class AppConfig {
  AppConfig({
    Uri? innertubeBaseUrl,
    Uri? musicOrigin,
    this.hl = 'en',
    this.gl = 'US',
    this.browseIdentity = ClientIdentities.webRemix,
    List<ClientIdentity>? playerIdentities,
    ClientIdentity? playerIdentity,
    this.verifyStreamReachability = true,
    this.bootstrapVisitorData = true,
    this.requestTimeout = const Duration(seconds: 15),
    this.maxRetries = 3,
    this.initialRetryDelay = const Duration(milliseconds: 300),
    this.maxRetryDelay = const Duration(seconds: 8),
    this.watchtimeBuildFlagEnabled = false,
  }) : innertubeBaseUrl =
           innertubeBaseUrl ??
           Uri.parse('https://music.youtube.com/youtubei/v1/'),
       musicOrigin = musicOrigin ?? Uri.parse('https://music.youtube.com'),
       playerIdentities = List<ClientIdentity>.unmodifiable(
         playerIdentities ??
             (playerIdentity != null
                 ? [playerIdentity]
                 : ClientIdentities.defaultPlayerFallbackChain),
       );

  final Uri innertubeBaseUrl;
  final Uri musicOrigin;
  final String hl;
  final String gl;
  final ClientIdentity browseIdentity;

  /// Ordered player client identities tried by `PlayerAdapter` with fallback on 403/unplayable.
  final List<ClientIdentity> playerIdentities;

  ClientIdentity get playerIdentity => playerIdentities.first;

  /// When true, `PlayerAdapter` probes candidate stream URLs before returning them to `AudioEngine`.
  final bool verifyStreamReachability;

  /// When true, `InnerTubeClient` lazily bootstraps anonymous `visitorData` from
  /// `https://www.youtube.com/sw.js_data` before calling clients that require it (e.g. `VISIONOS`).
  final bool bootstrapVisitorData;

  final Duration requestTimeout;
  final int maxRetries;
  final Duration initialRetryDelay;
  final Duration maxRetryDelay;

  /// Compile-time `--dart-define=WATCHTIME=on` gate for YouTube watchtime beacons.
  /// Remains disabled by default until Phase 2 live-capture parity verification completes.
  final bool watchtimeBuildFlagEnabled;
}
