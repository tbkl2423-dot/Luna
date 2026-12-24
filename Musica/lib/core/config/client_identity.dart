/// InnerTube client identity definitions per request type (`VISIONOS`, `WEB_REMIX`, `ANDROID`, `IOS`, `ANDROID_VR`, `ANDROID_MUSIC`, `TVHTML5`).
///
/// Ownership: `lib/core/config/`. Pure Dart; never imports Flutter UI libraries.
/// Every `clientName`, `clientVersion`, endpoint base URL, and live observation date lives here —
/// adapters must never hardcode client version strings.
library;

final class ClientIdentity {
  const ClientIdentity({
    required this.clientName,
    required this.clientIdHeader,
    required this.clientVersion,
    required this.userAgent,
    required this.observedDate,
    this.endpointBaseUrl,
    this.origin,
    this.referer,
    this.sendAuthCookies = false,
    this.includePlaybackContext = false,
    this.includeUserAgentInContext = false,
    this.requiresVisitorData = false,
    this.deviceMake,
    this.deviceModel,
    this.osName,
    this.osVersion,
    this.androidSdkVersion,
    this.observationNote,
  });

  final String clientName;
  final String clientIdHeader;
  final String clientVersion;
  final String userAgent;

  /// ISO-8601 UTC date (`YYYY-MM-DD`) when this client identity was last observed/probed.
  final String observedDate;

  /// Optional InnerTube base URL override (e.g. `https://www.youtube.com/youtubei/v1/`).
  /// When null, `AppConfig.innertubeBaseUrl` (`https://music.youtube.com/youtubei/v1/`) is used.
  final String? endpointBaseUrl;

  final String? origin;
  final String? referer;

  /// Whether `WEB_REMIX` account cookies (`Authorization`/`Cookie`) should be attached.
  /// Must stay `false` for anonymous-only native player clients (`VISIONOS`, `ANDROID`, `IOS`, `ANDROID_VR`).
  final bool sendAuthCookies;
  final bool includePlaybackContext;

  /// When true, emits `context.client.userAgent` alongside the HTTP `User-Agent` header.
  final bool includeUserAgentInContext;

  /// When true, `InnerTubeClient` lazily bootstraps anonymous `visitorData` if none is cached yet.
  final bool requiresVisitorData;
  final String? deviceMake;
  final String? deviceModel;
  final String? osName;
  final String? osVersion;
  final int? androidSdkVersion;
  final String? observationNote;

  Map<String, dynamic> toContextClientJson({
    required String hl,
    required String gl,
    String? visitorData,
  }) {
    final map = <String, dynamic>{
      'clientName': clientName,
      'clientVersion': clientVersion,
      'hl': hl,
      'gl': gl,
    };
    if (deviceMake != null) map['deviceMake'] = deviceMake;
    if (deviceModel != null) map['deviceModel'] = deviceModel;
    if (osName != null) map['osName'] = osName;
    if (osVersion != null) map['osVersion'] = osVersion;
    if (androidSdkVersion != null) {
      map['androidSdkVersion'] = androidSdkVersion;
    }
    if (includeUserAgentInContext) {
      map['userAgent'] = userAgent;
    }
    if (visitorData != null && visitorData.isNotEmpty) {
      map['visitorData'] = visitorData;
    }
    return map;
  }

  /// Exact HTTP headers passed both to the stream reachability probe and `MpvAudioEngine.open()`.
  ///
  /// Deliberately excludes `Cookie` / `Authorization` so account cookies are never leaked to
  /// third-party CDN edge hosts (`*.googlevideo.com`).
  Map<String, String> toStreamHttpHeaders() {
    return Map<String, String>.unmodifiable({
      'User-Agent': userAgent,
      'Origin': ?origin,
      'Referer': ?referer,
    });
  }
}

abstract final class ClientIdentities {
  static const String _ytMusicBaseUrl =
      'https://music.youtube.com/youtubei/v1/';
  static const String _youtubeBaseUrl = 'https://www.youtube.com/youtubei/v1/';

  /// Apple visionOS player client identity (`www.youtube.com/youtubei/v1/player`).
  ///
  /// Observed live on `2026-12-10` anonymously (with `visitorData` and full Apple/visionOS
  /// device context, without `WEB_REMIX` cookies):
  /// - `RAut3N1uZuI` (`Black Sheep`), `YcxhmHEykPg` (`Execution Clap`), `fRyhqobl0sk`:
  ///   `playabilityStatus.status = OK`, 5 direct audio formats (`itag=251/250/249/140/...`) + `hlsManifestUrl`.
  /// - `itag=251` Opus returned HTTP `206` at both `Range: bytes=0-` AND `Range: bytes=524288-589823`;
  ///   `hlsManifestUrl` returned HTTP `200`.
  /// - Decoded past 60s (`cache=232.68s`, zero HTTP 403/warnings) in bundled `libmpv-2.dll`.
  static const ClientIdentity visionOs = ClientIdentity(
    clientName: 'VISIONOS',
    clientIdHeader: '101',
    clientVersion: '1.02',
    userAgent:
        'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) '
        'AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.0 Safari/605.1.15',
    observedDate: '2026-12-10',
    endpointBaseUrl: _youtubeBaseUrl,
    origin: 'https://www.youtube.com',
    referer: 'https://www.youtube.com/',
    sendAuthCookies: false,
    includeUserAgentInContext: true,
    requiresVisitorData: true,
    deviceMake: 'Apple',
    deviceModel: 'RealityDevice17,1',
    osName: 'visionOS',
    osVersion: '1.3.21O771',
    observationNote: '2026-12-10: anonymous player OK with visitorData; itag=251/250/249 HTTP 206 at bytes=0- and bytes=524288-589823; hlsManifestUrl HTTP 200; verified decode past 60s in libmpv-2.dll.',
  );

  /// Primary YouTube Music web client identity.
  ///
  /// Observed live from `https://music.youtube.com/` on `2026-12-10`:
  /// `INNERTUBE_CLIENT_NAME = "WEB_REMIX"`, `INNERTUBE_CONTEXT_CLIENT_NAME = 67`,
  /// `INNERTUBE_CLIENT_VERSION = "1.20261208.11.00"`.
  /// Verified anonymously on `browse` (`FEmusic_home`) and `next` (`RDAMVM...`, `wAEB`).
  /// Note: signed-in `player` returns direct `c=WEB_REMIX` URLs with `n=` or `signatureCipher`
  /// on licensed tracks which may fail without a solved JS `n`/poToken; anonymous returns `UNPLAYABLE`.
  static const ClientIdentity webRemix = ClientIdentity(
    clientName: 'WEB_REMIX',
    clientIdHeader: '67',
    clientVersion: '1.20261208.11.00',
    userAgent:
        'Mozilla/5.0 (Windows NT 10.0; Win64; x64) '
        'AppleWebKit/537.36 (KHTML, like Gecko) '
        'Chrome/131.0.0.0 Safari/537.36',
    observedDate: '2026-12-10',
    endpointBaseUrl: _ytMusicBaseUrl,
    origin: 'https://music.youtube.com',
    referer: 'https://music.youtube.com/',
    sendAuthCookies: true,
    includePlaybackContext: true,
    observationNote: '2026-12-10: browse/next OK anonymously; player returns UNPLAYABLE anonymously and may require solved n/poToken on googlevideo.',
  );

  /// Android YouTube client identity (`www.youtube.com/youtubei/v1/player`).
  ///
  /// Observed live on `2026-12-10`: anonymous `player` returns `status=OK` with 5 direct
  /// audio-only formats (`itag=251` Opus, `itag=140` AAC), `loudnessDb`, and `playbackTracking`.
  /// Note: anonymous bounded `Range: bytes=0-524287` returns HTTP 206 while unbounded
  /// `Range: bytes=0-` returns HTTP 403 without poToken on tested IPs.
  static const ClientIdentity android = ClientIdentity(
    clientName: 'ANDROID',
    clientIdHeader: '3',
    clientVersion: '20.10.38',
    userAgent:
        'com.google.android.youtube/20.10.38 (Linux; U; Android 14) gzip',
    observedDate: '2026-12-10',
    endpointBaseUrl: _youtubeBaseUrl,
    sendAuthCookies: false,
    osName: 'Android',
    osVersion: '14',
    androidSdkVersion: 34,
    observationNote: '2026-12-10: anonymous player OK (5 audio formats + loudnessDb + playbackTracking); Range 0-65535=206, Range 0-=403 anonymously.',
  );

  /// iOS YouTube client identity (`www.youtube.com/youtubei/v1/player`).
  ///
  /// Observed live on `2026-12-10`: anonymous `player` returns `status=OK` with 5 direct
  /// audio-only formats (`itag=251`, `itag=140`); Range 0-65535=206, Range 0-=403 anonymously.
  static const ClientIdentity ios = ClientIdentity(
    clientName: 'IOS',
    clientIdHeader: '5',
    clientVersion: '20.10.4',
    userAgent: 'com.google.ios.youtube/20.10.4 (iPhone16,2; U; CPU iOS 18_3_2 like Mac OS X;)',
    observedDate: '2026-12-10',
    endpointBaseUrl: _youtubeBaseUrl,
    sendAuthCookies: false,
    deviceMake: 'Apple',
    deviceModel: 'iPhone16,2',
    osName: 'iPhone',
    osVersion: '18.3.2.22D82',
    observationNote: '2026-12-10: anonymous player OK (5 audio formats); Range 0-65535=206, Range 0-=403 anonymously.',
  );

  /// Android VR (Quest 3) client identity (`www.youtube.com/youtubei/v1/player`).
  ///
  /// Observed on `2026-12-10`: returned `LOGIN_REQUIRED` anonymously on tested host IP;
  /// retained in configurable fallback chain for networks where VR player passes bot check.
  static const ClientIdentity androidVr = ClientIdentity(
    clientName: 'ANDROID_VR',
    clientIdHeader: '28',
    clientVersion: '1.65.10',
    userAgent:
        'com.google.android.apps.youtube.vr.oculus/1.65.10 '
        '(Linux; U; Android 12L; eureka-user Build/SQ3A.220605.009.A1) gzip',
    observedDate: '2026-12-10',
    endpointBaseUrl: _youtubeBaseUrl,
    sendAuthCookies: false,
    deviceMake: 'Oculus',
    deviceModel: 'Quest 3',
    osName: 'Android',
    osVersion: '12L',
    androidSdkVersion: 32,
    observationNote:
        '2026-12-10: anonymous player returned LOGIN_REQUIRED on tested IP.',
  );

  /// Android Music client identity (`music.youtube.com/youtubei/v1/player`).
  ///
  /// Observed on `2026-12-10`: returned `LOGIN_REQUIRED` ("Please sign in") anonymously.
  static const ClientIdentity androidMusic = ClientIdentity(
    clientName: 'ANDROID_MUSIC',
    clientIdHeader: '21',
    clientVersion: '8.10.52',
    userAgent:
        'com.google.android.apps.youtube.music/8.10.52 '
        '(Linux; U; Android 14) gzip',
    observedDate: '2026-12-10',
    endpointBaseUrl: _ytMusicBaseUrl,
    sendAuthCookies: false,
    osName: 'Android',
    osVersion: '14',
    androidSdkVersion: 34,
    observationNote: '2026-12-10: anonymous player returned LOGIN_REQUIRED ("Please sign in").',
  );

  /// TV HTML5 client identity (`www.youtube.com/youtubei/v1/player`).
  ///
  /// Observed on `2026-12-10`: returned `UNPLAYABLE` anonymously; kept as cookie-capable
  /// web fallback behind `WEB_REMIX`.
  static const ClientIdentity tvHtml5 = ClientIdentity(
    clientName: 'TVHTML5',
    clientIdHeader: '7',
    clientVersion: '7.20250923.13.00',
    userAgent: 'Mozilla/5.0 (ChromiumStylePlatform) Cobalt/Version',
    observedDate: '2026-12-10',
    endpointBaseUrl: _youtubeBaseUrl,
    origin: 'https://www.youtube.com',
    referer: 'https://www.youtube.com/',
    sendAuthCookies: true,
    includePlaybackContext: true,
    observationNote:
        '2026-12-10: anonymous player returned UNPLAYABLE on tested IP.',
  );

  /// Ordered fallback chain tried by `PlayerAdapter` when resolving playable audio streams.
  static const List<ClientIdentity> defaultPlayerFallbackChain = [
    visionOs,
    webRemix,
    androidVr,
    android,
    ios,
    tvHtml5,
    androidMusic,
  ];
}
