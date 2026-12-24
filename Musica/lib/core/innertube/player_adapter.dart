/// InnerTube `player` endpoint adapter resolving [StreamInfo], `loudnessDb`, and `playbackTracking`.
///
/// Supports an ordered `ClientIdentity` fallback chain (`VISIONOS` first), dual-point stream
/// reachability verification (`Range: bytes=0-` plus mid-file `Range: bytes=524288-589823`
/// when `contentLength > 600000`), and `streamingData.hlsManifestUrl` fallback before handing
/// URLs to `AudioEngine`.
///
/// Ownership: `lib/core/innertube/`. Confines player JSON shape knowledge to this file.
library;

import 'dart:async';
import 'dart:math';

import 'package:ytmusic_client/core/config/client_identity.dart';
import 'package:ytmusic_client/core/innertube/browse_adapter.dart';
import 'package:ytmusic_client/core/innertube/innertube_client.dart';
import 'package:ytmusic_client/core/innertube/models/models.dart';
import 'package:ytmusic_client/core/innertube/watchtime_urls.dart'
    as watchtime_urls;

final class PlayerAdapter {
  PlayerAdapter(
    this._client, {
    String Function()? cpnGenerator,
    DateTime Function()? now,
  }) : _cpnGenerator = cpnGenerator ?? generateCpn,
       _now = now ?? DateTime.now;

  static const int cpnLength = watchtime_urls.kCpnLength;
  static const int _maxFormatsProbedPerIdentity = 3;
  static const int midFileProbeThresholdBytes = 600000;
  static const String boundedStartProbeRange = 'bytes=0-65535';
  static const String midFileProbeRange = 'bytes=524288-589823';
  static const String hlsMimeType = 'application/x-mpegURL';
  static const double minWidescreenAspectRatio = 1.22;
  static const Duration playerResolveTimeout = Duration(seconds: 8);
  static const Duration videoProbeTimeout = Duration(seconds: 4);
  static const Duration hlsManifestProbeTimeout = Duration(seconds: 8);
  static const Duration _videoCacheTtl = Duration(minutes: 25);

  final InnerTubeClient _client;
  final String Function() _cpnGenerator;
  final DateTime Function() _now;
  final Map<
    String,
    ({
      List<({String url, bool isHls})> candidates,
      Map<String, String> headers,
      DateTime expiresAt,
    })
  >
  _rawVideoCandidatesCache = {};
  final Map<
    String,
    ({String? url, Map<String, String> headers, DateTime expiresAt})
  >
  _videoStreamCache = {};
  final Map<String, Future<({String url, Map<String, String> headers})?>>
  _videoProbeInFlight = {};
  String? _preferredClientName;
  int _preferredClientSessionRevision = -1;

  void invalidateVideoCache(String videoId) {
    final key = videoId.trim();
    _rawVideoCandidatesCache.remove(key);
    _videoStreamCache.remove(key);
    _videoProbeInFlight.remove(key);
  }

  /// Launches a deduplicated background video candidate probe so audio playback
  /// never stalls waiting for slow HLS `.m3u8` master manifest downloads.
  void _scheduleBackgroundVideoProbe(
    String videoId,
    List<({String url, bool isHls})> candidates, {
    required Map<String, String> headers,
    bool skipDirectWhenHlsPresent = false,
    bool verifyUnboundedRange = false,
  }) {
    final cleanId = videoId.trim();
    if (cleanId.isEmpty || candidates.isEmpty) return;
    if (_videoProbeInFlight.containsKey(cleanId)) return;
    final future = () async {
      try {
        final verifiedUrl = await _probeVideoCandidates(
          candidates,
          headers: headers,
          allowSquare: false,
          skipDirectWhenHlsPresent: skipDirectWhenHlsPresent,
          verifyUnboundedRange: verifyUnboundedRange,
        );
        final nowUtc = _now().toUtc();
        _videoStreamCache[cleanId] = (
          url: verifiedUrl,
          headers: verifiedUrl != null ? headers : const {},
          expiresAt: nowUtc.add(
            verifiedUrl != null ? _videoCacheTtl : const Duration(minutes: 5),
          ),
        );
        if (verifiedUrl == null || verifiedUrl.isEmpty) return null;
        return (url: verifiedUrl, headers: headers);
      } catch (_) {
        return null;
      } finally {
        _videoProbeInFlight.remove(cleanId);
      }
    }();
    _videoProbeInFlight[cleanId] = future;
    unawaited(future);
  }

  /// Parses [Track] metadata (`title`, `author`, `channelId`, `duration`,
  /// `thumbnails`, `videoType`, `isVideo`) from an InnerTube `/player` JSON payload.
  static Track? parseTrackFromPlayerJson(
    Map<String, dynamic> json, {
    required String fallbackVideoId,
  }) {
    final details = asJsonMap(json['videoDetails']);
    if (details == null) return null;
    final videoId = asNonEmptyString(details['videoId']) ?? fallbackVideoId;
    final title = asNonEmptyString(details['title']);
    if (title == null) return null;

    final author = asNonEmptyString(details['author']);
    final channelId = asNonEmptyString(details['channelId']);
    final artists = author != null
        ? List<ArtistRef>.unmodifiable([ArtistRef(id: channelId, name: author)])
        : const <ArtistRef>[];

    final lengthSeconds = asIntValue(details['lengthSeconds']) ?? 0;
    final duration = lengthSeconds > 0
        ? Duration(seconds: lengthSeconds)
        : Duration.zero;
    final thumbnails = extractThumbnails(details['thumbnail']);
    final musicVideoType = asNonEmptyString(details['musicVideoType']);

    final streamingData = asJsonMap(json['streamingData']);
    final directInspection = streamingData != null
        ? _inspectDirectVideoFormats(streamingData, allowSquare: false)
        : null;
    final hasWidescreenStream = directInspection?.sawWidescreenVideo ?? false;
    final onlySquareStream =
        directInspection != null &&
        directInspection.sawAnyDimensionedVideo &&
        !directInspection.sawWidescreenVideo;
    final hasWidescreenThumb = thumbnails.any(
      (t) => t.height > 0 && (t.width / t.height) >= 1.25,
    );

    final isVideo = switch (musicVideoType) {
      'MUSIC_VIDEO_TYPE_OMV' || 'MUSIC_VIDEO_TYPE_UGC' => true,
      'MUSIC_VIDEO_TYPE_ATV' => false,
      _ => !onlySquareStream && (hasWidescreenStream || hasWidescreenThumb),
    };
    final effectiveVideoType =
        musicVideoType ?? (isVideo ? 'MUSIC_VIDEO_TYPE_UGC' : null);

    return Track(
      videoId: videoId,
      title: title,
      artists: artists,
      duration: duration,
      thumbnails: thumbnails,
      videoType: effectiveVideoType,
      isVideo: isVideo,
    );
  }

  /// Fetches canonical YouTube video metadata (`title`, channel/artist, duration,
  /// thumbnails, and video-type flags) via InnerTube `/player` without throwing.
  Future<Track?> fetchTrackMetadata(String videoId) async {
    final cleanId = videoId.trim();
    if (cleanId.isEmpty) return null;
    final identities = _client.config.playerIdentities;
    final ordered = <ClientIdentity>[
      ...identities.where((c) => !c.sendAuthCookies),
      ...identities.where((c) => c.sendAuthCookies),
    ];
    for (final candidate in ordered.take(3)) {
      try {
        final json = await _client.post('player', {
          'videoId': cleanId,
          'cpn': _cpnGenerator(),
          'contentCheckOk': true,
          'racyCheckOk': true,
          if (candidate.includePlaybackContext)
            'playbackContext': {
              'contentPlaybackContext': <String, dynamic>{
                'html5Preference': 'HTML5_PREF_WANTS',
              },
            },
        }, identity: candidate);
        final parsed = parseTrackFromPlayerJson(json, fallbackVideoId: cleanId);
        if (parsed != null) return parsed;
      } catch (_) {
        continue;
      }
    }
    return null;
  }

  /// Returns `true` when video dimensions indicate a square or near-square static
  /// cover-art video (e.g. `720x720`, `1080x1080`, `width / height < 1.22`).
  static bool isSquareArtVideo({required int width, required int height}) {
    if (width <= 0 || height <= 0) return false;
    return (width / height) < minWidescreenAspectRatio;
  }

  /// Extracts `videoDetails.musicVideoType` from a `/player` JSON payload if present.
  static String? extractMusicVideoTypeFromPlayer(Map<String, dynamic> json) {
    final details = asJsonMap(json['videoDetails']);
    return asNonEmptyString(details?['musicVideoType']);
  }

  static String generateCpn([Random? random]) =>
      watchtime_urls.generateCpn(random);

  static bool isHlsFormat(AudioFormat format) =>
      format.mime.toLowerCase() == 'application/x-mpegurl';

  static AudioFormat _buildHlsAudioFormat(String url) => AudioFormat(
    itag: 0,
    mime: hlsMimeType,
    codec: 'hls',
    bitrate: 0,
    sampleRate: 0,
    channels: 2,
    url: url,
  );

  Future<StreamInfo> resolveStream(
    String videoId, {
    ClientIdentity? identity,
    List<ClientIdentity>? identities,
    bool? verifyReachability,
  }) async {
    final session = _client.sessionRevision;
    final configured = identity != null
        ? [identity]
        : (identities ?? _client.config.playerIdentities);
    final baseChain =
        _client.auth.isAuthenticated && identity == null && identities == null
        ? [
            ...configured.where((c) => c.sendAuthCookies),
            ...configured.where((c) => !c.sendAuthCookies),
          ]
        : configured;
    // Promote the last proven working client for this session to index 0 so
    // subsequent tracks avoid repeating known-failing fallback round-trips,
    // while keeping the full fallback chain intact right behind it.
    final preferredName =
        identity == null &&
            identities == null &&
            _preferredClientSessionRevision == session
        ? _preferredClientName
        : null;
    final chain =
        preferredName != null &&
            baseChain.any((c) => c.clientName == preferredName)
        ? [
            ...baseChain.where((c) => c.clientName == preferredName),
            ...baseChain.where((c) => c.clientName != preferredName),
          ]
        : baseChain;
    final shouldProbe =
        verifyReachability ?? _client.config.verifyStreamReachability;

    final logs = <String>[];
    InnerTubeAuthException? lastAuthFailure;
    InnerTubeException? lastOtherFailure;
    PlaybackTrackingInfo? authenticatedTracking;

    for (final candidate in chain) {
      if (_client.sessionRevision != session) {
        throw const InnerTubeAuthException('The active account changed.');
      }
      final cpn = _cpnGenerator();
      final body = <String, dynamic>{
        'videoId': videoId,
        'cpn': cpn,
        'contentCheckOk': true,
        'racyCheckOk': true,
        if (candidate.includePlaybackContext)
          'playbackContext': {
            'contentPlaybackContext': <String, dynamic>{
              'html5Preference': 'HTML5_PREF_WANTS',
            },
          },
      };

      StreamInfo parsed;
      String? extraHlsManifestUrl;
      List<({String url, bool isHls})> candidateVideoStreams = const [];
      try {
        var json = await _client.post(
          'player',
          body,
          identity: candidate,
          maxAttempts: 2,
          timeout: playerResolveTimeout,
        );
        final status = asJsonMap(json['playabilityStatus']);
        if (identical(candidate, ClientIdentities.webRemix) &&
            status?['status'] == 'UNPLAYABLE' &&
            RegExp(
              r'reload|refresh',
              caseSensitive: false,
            ).hasMatch(status.toString()) &&
            await _client.refreshMusicConfig(videoId) &&
            _client.sessionRevision == session) {
          json = await _client.post(
            'player',
            body,
            identity: candidate,
            maxAttempts: 2,
            timeout: playerResolveTimeout,
          );
        }
        // Preserve authenticated WEB_REMIX playbackTracking even if its audio
        // streams are ciphered or fail reachability probing and we fall back to
        // an anonymous player client (e.g. VISIONOS) for media delivery.
        final isAuthClient =
            candidate.sendAuthCookies && _client.auth.isAuthenticated;
        if (isAuthClient && authenticatedTracking == null) {
          final extracted = _parsePlaybackTracking(
            asJsonMap(json['playbackTracking']),
            cpn: cpn,
            authenticated: true,
          );
          if (extracted != null &&
              (extracted.videostatsPlaybackUrl != null ||
                  extracted.videostatsWatchtimeUrl != null)) {
            authenticatedTracking = extracted;
          }
        }
        extraHlsManifestUrl = asNonEmptyString(
          asJsonMap(json['streamingData'])?['hlsManifestUrl'],
        );
        // For VISIONOS/IOS, empirically verified against bundled libmpv-2.dll:
        // direct video adaptive itags hit HTTP 403 in libmpv's TLS stack, whereas
        // resolving a single 720p H.264 HLS variant sub-playlist from hlsManifestUrl
        // loads in ~1.3s with instant seeking and zero 403s.
        final preferHls =
            candidate.clientName == 'VISIONOS' || candidate.clientName == 'IOS';
        candidateVideoStreams = extractPlayableVideoCandidates(
          json,
          preferHls: preferHls,
        );
        final downloadOrderedVideos = extractPlayableVideoCandidates(
          json,
          preferHls: false,
        );
        _rawVideoCandidatesCache[videoId] = (
          candidates: downloadOrderedVideos,
          headers: candidate.toStreamHttpHeaders(),
          expiresAt: _now().toUtc().add(_videoCacheTtl),
        );
        parsed = parsePlayerResponse(
          json,
          requestedVideoId: videoId,
          cpn: cpn,
          resolvedAt: _now().toUtc(),
          resolvedByClient: candidate.clientName,
          httpHeaders: candidate.toStreamHttpHeaders(),
          trackingAuthenticated: isAuthClient,
        );
      } on InnerTubeAuthException catch (e) {
        logs.add(
          '[player] ${candidate.clientName}: AUTH_REQUIRED (${e.message})',
        );
        lastAuthFailure = e;
        continue;
      } on InnerTubeUnavailableException catch (e) {
        logs.add(
          '[player] ${candidate.clientName}: ${e.playabilityStatus ?? "UNAVAILABLE"} (${e.message})',
        );
        lastOtherFailure = e;
        continue;
      } on InnerTubeException catch (e) {
        logs.add(
          '[player] ${candidate.clientName}: ${e.runtimeType} (${e.message})',
        );
        lastOtherFailure = e;
        continue;
      }

      final effectiveTracking =
          (parsed.playbackTracking?.authenticated ?? false)
          ? parsed.playbackTracking
          : (authenticatedTracking ?? parsed.playbackTracking);

      if (!shouldProbe) {
        _preferredClientName = candidate.clientName;
        _preferredClientSessionRevision = session;
        logs.add(
          '[player] ${candidate.clientName}: resolved itag=${parsed.preferredFormat?.itag} (probe skipped)',
        );
        return parsed.copyWith(
          playbackTracking: effectiveTracking,
          resolutionLogs: List.unmodifiable(logs),
        );
      }

      final streamHeaders = candidate.toStreamHttpHeaders();
      final formatsToProbe = <AudioFormat>[
        ...parsed.audioFormats.take(_maxFormatsProbedPerIdentity),
      ];
      if (extraHlsManifestUrl != null &&
          !formatsToProbe.any(isHlsFormat) &&
          !parsed.audioFormats.any(isHlsFormat)) {
        formatsToProbe.add(_buildHlsAudioFormat(extraHlsManifestUrl));
      }

      for (final fmt in formatsToProbe) {
        final uri = Uri.tryParse(fmt.url);
        if (uri == null) continue;

        try {
          final preferHls =
              candidate.clientName == 'VISIONOS' ||
              candidate.clientName == 'IOS';
          // Cookie-authenticated web clients (WEB_REMIX/TVHTML5) emit direct
          // video URLs without HLS that often 403 in libmpv when Cookie headers
          // are stripped; defer their video lookup to VISIONOS HLS via
          // resolveVideoStreamUrl instead of handing raw web video URLs to mpv.
          final deferVideoToHlsClient = candidate.sendAuthCookies;

          if (isHlsFormat(fmt)) {
            final hlsStatus = await _client.probeStreamUrl(
              uri,
              headers: streamHeaders,
              rangeHeader: null,
            );
            if (hlsStatus == 200 || hlsStatus == 206) {
              _preferredClientName = candidate.clientName;
              _preferredClientSessionRevision = session;
              logs.add(
                '[probe] ${candidate.clientName} hlsManifestUrl ($hlsMimeType) GET -> HTTP $hlsStatus (OK)',
              );
              // Luna: la lista maestra trae unas 20 pistas y libmpv las abre todas: se quedaba «cargando». Solo el sonido.
              final maestra = await _client.fetchText(
                uri,
                headers: streamHeaders,
                timeout: hlsManifestProbeTimeout,
              );
              final sonido = maestra == null ? null : sonidoDeHls(maestra);
              if (sonido != null)
                logs.add('[probe] HLS: solo la pista de audio');
              final reordered = <AudioFormat>[
                sonido == null ? fmt : _buildHlsAudioFormat(sonido),
                for (final other in parsed.audioFormats)
                  if (other != fmt) other,
              ];
              final nowUtc = _now().toUtc();
              final cachedVideo = _videoStreamCache[videoId];
              final hasValidCachedVideo =
                  cachedVideo != null && nowUtc.isBefore(cachedVideo.expiresAt);
              String? verifiedVideoUrl;
              Map<String, String> verifiedVideoHeaders = const {};
              var videoProbePending = false;
              if (hasValidCachedVideo) {
                verifiedVideoUrl = cachedVideo.url;
                verifiedVideoHeaders = cachedVideo.url != null
                    ? cachedVideo.headers
                    : const {};
              } else if (candidateVideoStreams.isNotEmpty) {
                videoProbePending = true;
                if (!deferVideoToHlsClient) {
                  _scheduleBackgroundVideoProbe(
                    videoId,
                    candidateVideoStreams,
                    headers: streamHeaders,
                    skipDirectWhenHlsPresent: preferHls,
                    verifyUnboundedRange: candidate.clientName != 'VISIONOS',
                  );
                }
              }
              return parsed.copyWith(
                audioFormats: List.unmodifiable(reordered),
                playbackTracking: effectiveTracking,
                resolvedByClient: candidate.clientName,
                httpHeaders: streamHeaders,
                resolutionLogs: List.unmodifiable(logs),
                videoStreamUrl: verifiedVideoUrl,
                videoHttpHeaders: verifiedVideoHeaders,
                clearVideoStream: verifiedVideoUrl == null,
                videoProbePending: videoProbePending,
              );
            }
            logs.add(
              '[probe] ${candidate.clientName} hlsManifestUrl ($hlsMimeType) GET -> HTTP $hlsStatus',
            );
            continue;
          }

          final needsMidProbe =
              fmt.contentLength != null &&
              fmt.contentLength! > midFileProbeThresholdBytes;

          // Check cached video first; if uncached direct (non-HLS) video candidates exist
          // and this is the primary audio format, probe direct video in parallel with the
          // audio probes (0 extra RTT). Slow HLS manifest downloads and cookie-web video
          // lookups are deferred to the background so audio starts immediately.
          final nowUtc = _now().toUtc();
          final cachedVideo = _videoStreamCache[videoId];
          final hasValidCachedVideo =
              cachedVideo != null && nowUtc.isBefore(cachedVideo.expiresAt);
          final shouldParallelProbeDirectVideo =
              !hasValidCachedVideo &&
              !deferVideoToHlsClient &&
              fmt == formatsToProbe.first &&
              candidateVideoStreams.isNotEmpty &&
              !candidateVideoStreams.first.isHls;

          final startProbeFuture = _client.probeStreamUrl(
            uri,
            headers: streamHeaders,
            rangeHeader: 'bytes=0-',
          );
          final midProbeFuture = needsMidProbe
              ? _client
                    .probeStreamUrl(
                      uri,
                      headers: streamHeaders,
                      rangeHeader: midFileProbeRange,
                    )
                    .catchError((_) => 0)
              : null;
          final directVideoProbeFuture = shouldParallelProbeDirectVideo
              ? _probeVideoCandidates(
                  candidateVideoStreams,
                  headers: streamHeaders,
                  allowSquare: false,
                  skipDirectWhenHlsPresent: preferHls,
                  verifyUnboundedRange: candidate.clientName != 'VISIONOS',
                ).catchError((_) => null)
              : null;

          int status;
          var usedBoundedStartProbe = false;
          try {
            status = await startProbeFuture;
          } on TimeoutException {
            // Some antivirus HTTPS scanners or transparent proxies buffer an
            // unbounded `Range: bytes=0-` response until timeout. Fall back
            // once to a bounded 64 KB start range while keeping the 512 KB
            // mid-file check active.
            usedBoundedStartProbe = true;
            status = await _client.probeStreamUrl(
              uri,
              headers: streamHeaders,
              rangeHeader: boundedStartProbeRange,
            );
          }
          final startRangeLabel = usedBoundedStartProbe
              ? 'Range:$boundedStartProbeRange (timeout fallback)'
              : 'Range:bytes=0-';
          if (status == 200 || status == 206) {
            if (midProbeFuture != null) {
              final midStatus = await midProbeFuture;
              if (midStatus != 200 && midStatus != 206) {
                if (directVideoProbeFuture != null) {
                  unawaited(directVideoProbeFuture.catchError((_) => null));
                }
                logs.add(
                  '[probe] ${candidate.clientName} itag=${fmt.itag} (${fmt.codec}) '
                  '$startRangeLabel -> HTTP $status, mid($midFileProbeRange) -> HTTP $midStatus (blocked past 512KB)',
                );
                continue;
              }
              logs.add(
                '[probe] ${candidate.clientName} itag=${fmt.itag} (${fmt.codec}) '
                '$startRangeLabel -> HTTP $status, mid($midFileProbeRange) -> HTTP $midStatus (OK)',
              );
            } else {
              logs.add(
                '[probe] ${candidate.clientName} itag=${fmt.itag} (${fmt.codec}) $startRangeLabel -> HTTP $status (OK)',
              );
            }

            _preferredClientName = candidate.clientName;
            _preferredClientSessionRevision = session;

            final reordered = <AudioFormat>[
              fmt,
              for (final other in parsed.audioFormats)
                if (other != fmt) other,
            ];

            String? verifiedVideoUrl;
            Map<String, String> verifiedVideoHeaders = const {};
            var videoProbePending = false;
            if (hasValidCachedVideo) {
              verifiedVideoUrl = cachedVideo.url;
              verifiedVideoHeaders = cachedVideo.url != null
                  ? cachedVideo.headers
                  : const {};
            } else if (directVideoProbeFuture != null) {
              verifiedVideoUrl = await directVideoProbeFuture;
              if (verifiedVideoUrl != null) {
                verifiedVideoHeaders = streamHeaders;
                _videoStreamCache[videoId] = (
                  url: verifiedVideoUrl,
                  headers: streamHeaders,
                  expiresAt: _now().toUtc().add(_videoCacheTtl),
                );
              } else if (candidateVideoStreams.isNotEmpty) {
                videoProbePending = true;
              }
            } else if (candidateVideoStreams.isNotEmpty) {
              // Defer HLS manifest fetch/variant selection (typically 500–1500ms)
              // or cross-client VISIONOS HLS lookup to the background so audio
              // starts immediately without stalling.
              videoProbePending = true;
              if (!deferVideoToHlsClient) {
                _scheduleBackgroundVideoProbe(
                  videoId,
                  candidateVideoStreams,
                  headers: streamHeaders,
                  skipDirectWhenHlsPresent: preferHls,
                  verifyUnboundedRange: candidate.clientName != 'VISIONOS',
                );
              }
            }

            return parsed.copyWith(
              audioFormats: List.unmodifiable(reordered),
              playbackTracking: effectiveTracking,
              resolvedByClient: candidate.clientName,
              httpHeaders: streamHeaders,
              resolutionLogs: List.unmodifiable(logs),
              videoStreamUrl: verifiedVideoUrl,
              videoHttpHeaders: verifiedVideoHeaders,
              clearVideoStream: verifiedVideoUrl == null,
              videoProbePending: videoProbePending,
            );
          }

          if (midProbeFuture != null) {
            unawaited(midProbeFuture.catchError((_) => 0));
          }
          if (directVideoProbeFuture != null) {
            unawaited(directVideoProbeFuture.catchError((_) => null));
          }

          final detail = 'HTTP $status';
          logs.add(
            '[probe] ${candidate.clientName} itag=${fmt.itag} (${fmt.codec}) -> $detail',
          );
        } catch (e) {
          logs.add(
            '[probe] ${candidate.clientName} itag=${fmt.itag} -> error ($e)',
          );
        }
      }

      lastOtherFailure = InnerTubeUnavailableException(
        videoId,
        'Stream URLs from ${candidate.clientName} failed reachability probe.',
        playabilityStatus: 'PROBE_FAILED',
      );
    }

    final summary = logs.isEmpty
        ? 'no candidates configured'
        : logs.join(' | ');
    if (lastAuthFailure != null &&
        (lastOtherFailure == null ||
            logs.any(
              (line) =>
                  line.contains('AUTH_REQUIRED') &&
                  RegExp('sign in|login', caseSensitive: false).hasMatch(line),
            ))) {
      throw InnerTubeAuthException(
        '${lastAuthFailure.message} [$summary]',
        statusCode: lastAuthFailure.statusCode,
      );
    }
    throw InnerTubeUnavailableException(
      videoId,
      'No reachable audio stream across player clients: $summary',
      playabilityStatus: 'ALL_CLIENTS_FAILED',
    );
  }

  /// Lightweight secondary lookup strictly to obtain a direct playable video stream URL
  /// (preferring direct non-ciphered H.264 MP4 `360p–720p`, with HLS fallback) for a paired
  /// official music video ID (`counterpart`) or explicit OMV/UGC video track.
  /// Results are cached in-memory per `videoId` so toggling Song <-> Video is instant.
  /// Never throws; returns `null` when unavailable or square art-only.
  Future<({String url, Map<String, String> headers})?> resolveVideoStreamUrl(
    String videoId, {
    bool isCounterpart = false,
    bool forceRefresh = false,
  }) async {
    final cleanId = videoId.trim();
    if (cleanId.isEmpty) return null;

    final nowUtc = _now().toUtc();
    if (forceRefresh) {
      invalidateVideoCache(cleanId);
    } else {
      final cached = _videoStreamCache[cleanId];
      if (cached != null && nowUtc.isBefore(cached.expiresAt)) {
        if (cached.url == null || cached.url!.isEmpty) return null;
        return (url: cached.url!, headers: cached.headers);
      }
      final inFlight = _videoProbeInFlight[cleanId];
      if (inFlight != null) {
        return inFlight;
      }
    }

    final candidates = _client.config.playerIdentities;
    final shouldProbe = _client.config.verifyStreamReachability;

    for (final candidate in candidates) {
      try {
        final cpn = _cpnGenerator();
        final json = await _client.post('player', {
          'videoId': cleanId,
          'cpn': cpn,
          'contentCheckOk': true,
          'racyCheckOk': true,
          if (candidate.includePlaybackContext)
            'playbackContext': {
              'contentPlaybackContext': <String, dynamic>{
                'html5Preference': 'HTML5_PREF_WANTS',
              },
            },
        }, identity: candidate);
        final preferHls =
            candidate.clientName == 'VISIONOS' || candidate.clientName == 'IOS';
        final videoCandidates = extractPlayableVideoCandidates(
          json,
          preferHls: preferHls,
          allowCounterpartOrExplicitVideo: isCounterpart,
        );
        if (videoCandidates.isEmpty) continue;

        final headers = candidate.toStreamHttpHeaders();
        if (!shouldProbe) {
          final firstUrl = videoCandidates.first.url;
          _videoStreamCache[cleanId] = (
            url: firstUrl,
            headers: headers,
            expiresAt: nowUtc.add(_videoCacheTtl),
          );
          return (url: firstUrl, headers: headers);
        }
        final winningUrl = await _probeVideoCandidates(
          videoCandidates,
          headers: headers,
          allowSquare: isCounterpart,
          skipDirectWhenHlsPresent: preferHls,
          verifyUnboundedRange: candidate.clientName != 'VISIONOS',
        );
        if (winningUrl != null) {
          _videoStreamCache[cleanId] = (
            url: winningUrl,
            headers: headers,
            expiresAt: nowUtc.add(_videoCacheTtl),
          );
          return (url: winningUrl, headers: headers);
        }
      } catch (_) {
        continue;
      }
    }
    _videoStreamCache[cleanId] = (
      url: null,
      headers: const {},
      expiresAt: nowUtc.add(const Duration(minutes: 5)),
    );
    return null;
  }

  /// Resolves the best downloadable companion video stream for offline saving.
  ///
  /// Strictly prefers direct single-file H.264 MP4 / WebM formats (verified via
  /// bounded `Range: bytes=0-65535`) so `DownloadManager` can save a resumable
  /// `.video.mp4` / `.video.webm` file, and falls back to a verified 720p H.264
  /// HLS variant sub-playlist (`.video.ts`) if direct video formats are unavailable.
  /// Rejects static square 1:1 album cover art (`MUSIC_VIDEO_TYPE_ATV` / square video)
  /// unless [isCounterpart] is true. Never throws; returns `null` when audio-only.
  Future<
    ({String url, String extension, bool isHls, Map<String, String> headers})?
  >
  resolveDownloadableVideo(String videoId, {bool isCounterpart = false}) async {
    final cleanId = videoId.trim();
    if (cleanId.isEmpty) return null;

    final shouldProbe = _client.config.verifyStreamReachability;
    final nowUtc = _now().toUtc();

    Future<
      ({String url, String extension, bool isHls, Map<String, String> headers})?
    >
    pickFromCandidates(
      List<({String url, bool isHls})> candidates,
      Map<String, String> headers,
    ) async {
      for (final vc in candidates.take(4)) {
        final uri = Uri.tryParse(vc.url);
        if (uri == null) continue;
        try {
          if (vc.isHls) {
            if (!shouldProbe) {
              return (
                url: vc.url,
                extension: '.ts',
                isHls: true,
                headers: headers,
              );
            }
            final manifest = await _client.fetchText(
              uri,
              headers: headers,
              timeout: videoProbeTimeout,
            );
            if (manifest == null || !manifest.contains('#EXTM3U')) {
              continue;
            }
            final selection = selectBestHlsVideoVariant(
              manifest,
              allowSquare: isCounterpart,
            );
            if (selection.onlySquareArt) {
              continue;
            }
            return (
              url: selection.variantUrl ?? vc.url,
              extension: '.ts',
              isHls: true,
              headers: headers,
            );
          }

          if (shouldProbe) {
            final status = await _client.probeStreamUrl(
              uri,
              headers: headers,
              rangeHeader: 'bytes=0-65535',
              timeout: videoProbeTimeout,
            );
            if (status != 200 && status != 206) {
              continue;
            }
          }
          final ext = _videoExtensionForUrl(vc.url);
          return (url: vc.url, extension: ext, isHls: false, headers: headers);
        } catch (_) {
          continue;
        }
      }
      return null;
    }

    // Reuse direct video candidates already extracted during audio resolveStream()
    // so we avoid an unnecessary duplicate POST /player call (including for audio-only tracks).
    final cachedRaw = _rawVideoCandidatesCache[cleanId];
    if (cachedRaw != null && nowUtc.isBefore(cachedRaw.expiresAt)) {
      if (cachedRaw.candidates.isEmpty && !isCounterpart) {
        return null;
      }
      if (cachedRaw.candidates.isNotEmpty) {
        final picked = await pickFromCandidates(
          cachedRaw.candidates,
          cachedRaw.headers,
        );
        if (picked != null) return picked;
      }
    }

    // If this track was NOT just resolved with video candidates (e.g. paired counterpart
    // videoId), query /player with direct MP4 preferred first.
    final configured = _client.config.playerIdentities;
    final session = _client.sessionRevision;
    final preferredName = _preferredClientSessionRevision == session
        ? _preferredClientName
        : null;
    final candidates =
        preferredName != null &&
            configured.any((c) => c.clientName == preferredName)
        ? [
            ...configured.where((c) => c.clientName == preferredName),
            ...configured.where((c) => c.clientName != preferredName),
          ]
        : configured;

    for (final candidate in candidates) {
      try {
        final cpn = _cpnGenerator();
        final json = await _client.post('player', {
          'videoId': cleanId,
          'cpn': cpn,
          'contentCheckOk': true,
          'racyCheckOk': true,
          if (candidate.includePlaybackContext)
            'playbackContext': {
              'contentPlaybackContext': <String, dynamic>{
                'html5Preference': 'HTML5_PREF_WANTS',
              },
            },
        }, identity: candidate);
        final videoCandidates = extractPlayableVideoCandidates(
          json,
          preferHls: false,
          allowCounterpartOrExplicitVideo: isCounterpart,
        );
        if (videoCandidates.isEmpty) continue;
        final headers = candidate.toStreamHttpHeaders();
        final picked = await pickFromCandidates(videoCandidates, headers);
        if (picked != null) return picked;
      } catch (_) {
        continue;
      }
    }
    return null;
  }

  static String _videoExtensionForUrl(String url) {
    final uri = Uri.tryParse(url);
    final mime = (uri?.queryParameters['mime'] ?? '').toLowerCase();
    if (mime.contains('webm') || url.toLowerCase().contains('.webm')) {
      return '.webm';
    }
    return '.mp4';
  }

  /// Probes video candidates in order. For HLS master manifests, fetches the `.m3u8`
  /// text and selects the single best widescreen H.264 (`avc1`) `720p -> 480p -> 360p -> 1080p`
  /// variant sub-playlist URL so `libmpv` opens in ~1.3s without probing 16+ subtitle/variant playlists.
  /// Returns `null` if an HLS master playlist only contains square cover-art resolutions.
  Future<String?> _probeVideoCandidates(
    List<({String url, bool isHls})> candidates, {
    required Map<String, String> headers,
    required bool allowSquare,
    bool skipDirectWhenHlsPresent = false,
    bool verifyUnboundedRange = false,
  }) async {
    final hasHlsCandidate = candidates.any((c) => c.isHls);
    for (final vc in candidates.take(4)) {
      if (!vc.isHls && skipDirectWhenHlsPresent && hasHlsCandidate) {
        // VISIONOS/IOS direct adaptive video URLs frequently fail with HTTP 403
        // inside libmpv's TLS stack; never fall back to them when HLS was
        // advertised on the same player response.
        continue;
      }
      final uri = Uri.tryParse(vc.url);
      if (uri == null) continue;
      try {
        if (vc.isHls) {
          var manifest = await _client.fetchText(
            uri,
            headers: headers,
            timeout: hlsManifestProbeTimeout,
          );
          manifest ??= await _client.fetchText(
            uri,
            headers: headers,
            timeout: hlsManifestProbeTimeout,
          );
          if (manifest == null || !manifest.contains('#EXTM3U')) {
            continue;
          }
          final selection = selectBestHlsVideoVariant(
            manifest,
            allowSquare: allowSquare,
          );
          if (selection.onlySquareArt) {
            // Master manifest contains only square album-cover variants (e.g. 480x480).
            return null;
          }
          if (selection.variantUrl != null) {
            return selection.variantUrl;
          }
          // Minimal / single-level HLS playlist without child variant URLs -> use master URL.
          return vc.url;
        }

        final status = await _client.probeStreamUrl(
          uri,
          headers: headers,
          rangeHeader: 'bytes=0-0',
          timeout: videoProbeTimeout,
        );
        if (status == 200 || status == 206) {
          if (verifyUnboundedRange) {
            final openStatus = await _client.probeStreamUrl(
              uri,
              headers: headers,
              rangeHeader: 'bytes=0-',
              timeout: videoProbeTimeout,
            );
            if (openStatus != 200 && openStatus != 206) {
              continue;
            }
          }
          return vc.url;
        }
      } catch (_) {
        continue;
      }
    }
    return null;
  }

  /// Luna: la pista que solo trae sonido, la de mejor calidad («234» suena mejor que «233»).
  static String? sonidoDeHls(String maestra) {
    var mejor = -1;
    String? url;
    for (final l in maestra.split('\n')) {
      if (!l.startsWith('#EXT-X-MEDIA:') || !l.contains('TYPE=AUDIO')) continue;
      final u = RegExp(r'URI="(https?://[^"]+)"').firstMatch(l)?[1];
      final g = int.tryParse(
        RegExp(r'GROUP-ID="(\d+)"').firstMatch(l)?[1] ?? '',
      );
      // Si viene doblada a otros idiomas, la original.
      final n = (g ?? 0) + (l.contains('DEFAULT=YES') ? 100000 : 0);
      if (u != null && n > mejor) {
        mejor = n;
        url = u;
      }
    }
    return url;
  }

  /// Pure parser for a YouTube HLS master `.m3u8` playlist.
  ///
  /// Selects the single best **H.264 (`avc1`)** variant sub-playlist (`720p -> 480p -> 360p -> 1080p`),
  /// rejecting square cover-art resolutions (`width / height < 1.22`) unless [allowSquare] is true.
  static ({String? variantUrl, bool onlySquareArt}) selectBestHlsVideoVariant(
    String masterM3u8, {
    bool allowSquare = false,
  }) {
    final lines = masterM3u8
        .split(RegExp(r'\r?\n'))
        .map((l) => l.trim())
        .where((l) => l.isNotEmpty)
        .toList(growable: false);

    final resRe = RegExp(r'RESOLUTION=(\d+)x(\d+)');
    final codecsRe = RegExp(r'CODECS="([^"]+)"');
    final fpsRe = RegExp(r'FRAME-RATE=([0-9]+(?:\.[0-9]+)?)');

    final variants =
        <
          ({
            String url,
            int width,
            int height,
            double fps,
            bool isAvc1,
            bool isVp9,
          })
        >[];
    var sawAnyDimensioned = false;
    var sawWidescreen = false;

    for (var i = 0; i < lines.length; i++) {
      final line = lines[i];
      if (!line.startsWith('#EXT-X-STREAM-INF:')) continue;
      String? url;
      for (var j = i + 1; j < lines.length; j++) {
        if (!lines[j].startsWith('#')) {
          url = lines[j];
          break;
        }
      }
      if (url == null || !url.startsWith('http')) continue;

      final resMatch = resRe.firstMatch(line);
      final w = resMatch != null ? (int.tryParse(resMatch.group(1)!) ?? 0) : 0;
      final h = resMatch != null ? (int.tryParse(resMatch.group(2)!) ?? 0) : 0;
      if (w > 0 && h > 0) {
        sawAnyDimensioned = true;
        if (!isSquareArtVideo(width: w, height: h)) {
          sawWidescreen = true;
        } else if (!allowSquare) {
          continue;
        }
      }

      final codecs = (codecsRe.firstMatch(line)?.group(1) ?? '').toLowerCase();
      final fps = double.tryParse(fpsRe.firstMatch(line)?.group(1) ?? '') ?? 30;
      variants.add((
        url: url,
        width: w,
        height: h,
        fps: fps,
        isAvc1: codecs.contains('avc1'),
        isVp9: codecs.contains('vp09') || codecs.contains('vp9'),
      ));
    }

    if (!allowSquare && sawAnyDimensioned && !sawWidescreen) {
      return (variantUrl: null, onlySquareArt: true);
    }
    if (variants.isEmpty) {
      return (variantUrl: null, onlySquareArt: false);
    }

    int rankHeight(int h) {
      if (h >= 700 && h <= 760) return 0; // 720p ideal
      if (h >= 460 && h < 700) return 1; // 480p
      if (h >= 340 && h < 460) return 2; // 360p
      if (h > 760 && h <= 1100) return 3; // 1080p
      if (h > 0 && h < 340) return 4;
      return 5;
    }

    int codecRank(({bool isAvc1, bool isVp9}) v) {
      if (v.isAvc1) return 0;
      if (v.isVp9) return 1;
      return 2;
    }

    variants.sort((a, b) {
      final cA = codecRank((isAvc1: a.isAvc1, isVp9: a.isVp9));
      final cB = codecRank((isAvc1: b.isAvc1, isVp9: b.isVp9));
      if (cA != cB) return cA.compareTo(cB);
      final rA = rankHeight(a.height);
      final rB = rankHeight(b.height);
      if (rA != rB) return rA.compareTo(rB);
      // Prefer <= 30fps over 60fps at matching height/codec to keep GPU upload smooth.
      final highFpsA = a.fps > 31.0 ? 1 : 0;
      final highFpsB = b.fps > 31.0 ? 1 : 0;
      if (highFpsA != highFpsB) return highFpsA.compareTo(highFpsB);
      return b.height.compareTo(a.height);
    });

    return (variantUrl: variants.first.url, onlySquareArt: false);
  }

  /// Extracts playable video stream candidates for `libmpv`, preferring direct non-ciphered
  /// H.264 (`avc1`) MP4 (`360p–720p`) first and `streamingData.hlsManifestUrl` as fallback
  /// (or HLS first when [preferHls] is explicitly true).
  ///
  /// Rejects static square art-track videos (`MUSIC_VIDEO_TYPE_ATV` or `width / height < 1.22`)
  /// unless [allowCounterpartOrExplicitVideo] is true (e.g. a paired `/next` counterpart video).
  static List<({String url, bool isHls})> extractPlayableVideoCandidates(
    Map<String, dynamic> json, {
    bool preferHls = false,
    bool allowCounterpartOrExplicitVideo = false,
  }) {
    final streamingData = asJsonMap(json['streamingData']);
    if (streamingData == null) return const [];

    final musicVideoType = extractMusicVideoTypeFromPlayer(json);
    final isExplicitVideo =
        allowCounterpartOrExplicitVideo ||
        musicVideoType == 'MUSIC_VIDEO_TYPE_OMV' ||
        musicVideoType == 'MUSIC_VIDEO_TYPE_UGC';

    if (!isExplicitVideo && musicVideoType == 'MUSIC_VIDEO_TYPE_ATV') {
      return const [];
    }

    final inspection = _inspectDirectVideoFormats(
      streamingData,
      allowSquare: isExplicitVideo,
    );

    // If every video stream in streamingData has square/near-square dimensions (e.g., 720x720 /
    // 1080x1080 Topic cover-art video), reject HLS too so audio-only tracks never show Video.
    final onlySquareArt =
        !isExplicitVideo &&
        inspection.sawAnyDimensionedVideo &&
        !inspection.sawWidescreenVideo;
    if (onlySquareArt) {
      return const [];
    }

    final hlsUrl = asNonEmptyString(streamingData['hlsManifestUrl']);
    final directUrls = inspection.urls;
    final result = <({String url, bool isHls})>[];

    if (preferHls && hlsUrl != null) {
      result.add((url: hlsUrl, isHls: true));
    }
    for (final u in directUrls) {
      result.add((url: u, isHls: false));
    }
    if (!preferHls && hlsUrl != null) {
      result.add((url: hlsUrl, isHls: true));
    }
    return List.unmodifiable(result);
  }

  /// Extracts the best directly playable (non-ciphered) H.264/MP4 or VP9 video stream URL
  /// from `/player` JSON, excluding static square cover-art tracks (`width / height < 1.22`
  /// or `MUSIC_VIDEO_TYPE_ATV`).
  static String? extractBestVideoStreamUrl(
    Map<String, dynamic> json, {
    bool allowCounterpartOrExplicitVideo = false,
  }) {
    final candidates = extractPlayableVideoCandidates(
      json,
      preferHls: false,
      allowCounterpartOrExplicitVideo: allowCounterpartOrExplicitVideo,
    );
    return candidates.isEmpty ? null : candidates.first.url;
  }

  /// Extracts all directly playable (non-ciphered) video stream URLs ordered by Windows
  /// `libmpv` decode reliability: H.264 (`avc1`) MP4 first (720p -> 480p -> 360p -> 1080p),
  /// then VP9 WebM, then AV1 last. Strictly skips `signatureCipher`/`cipher`-only formats
  /// and rejects square (`width / height < 1.22`) art-track videos unless [allowSquare] is true.
  static List<String> extractVideoStreamUrls(
    Map<String, dynamic> json, {
    bool allowSquare = false,
  }) {
    final streamingData = asJsonMap(json['streamingData']);
    if (streamingData == null) return const [];
    final musicVideoType = extractMusicVideoTypeFromPlayer(json);
    final isExplicitVideo =
        allowSquare ||
        musicVideoType == 'MUSIC_VIDEO_TYPE_OMV' ||
        musicVideoType == 'MUSIC_VIDEO_TYPE_UGC';
    if (!isExplicitVideo && musicVideoType == 'MUSIC_VIDEO_TYPE_ATV') {
      return const [];
    }
    return _inspectDirectVideoFormats(
      streamingData,
      allowSquare: isExplicitVideo,
    ).urls;
  }

  static ({
    List<String> urls,
    bool sawAnyDimensionedVideo,
    bool sawWidescreenVideo,
  })
  _inspectDirectVideoFormats(
    Map<String, dynamic> streamingData, {
    required bool allowSquare,
  }) {
    final candidates =
        <
          ({
            String url,
            int width,
            int height,
            bool isAvc1,
            bool isMp4,
            bool isAv1,
            bool isProgressive,
          })
        >[];
    final seen = <String>{};
    var sawAnyDimensioned = false;
    var sawWidescreen = false;

    void inspectList(List<dynamic> list, {required bool isProgressive}) {
      for (final raw in list) {
        final fmt = asJsonMap(raw);
        if (fmt == null) continue;
        final mime = asNonEmptyString(fmt['mimeType'])?.toLowerCase();
        if (mime == null || !mime.startsWith('video/')) continue;

        final width = asIntValue(fmt['width']) ?? 0;
        final height = asIntValue(fmt['height']) ?? 0;
        if (width > 0 && height > 0) {
          sawAnyDimensioned = true;
          if (!isSquareArtVideo(width: width, height: height)) {
            sawWidescreen = true;
          } else if (!allowSquare) {
            continue;
          }
        }

        // Skip ciphered formats that cannot be played raw.
        final url = asNonEmptyString(fmt['url']);
        if (url == null || !seen.add(url)) continue;

        final isMp4 = mime.startsWith('video/mp4');
        final isAvc1 = mime.contains('avc1');
        final isAv1 = mime.contains('av01');
        candidates.add((
          url: url,
          width: width,
          height: height,
          isAvc1: isAvc1,
          isMp4: isMp4,
          isAv1: isAv1,
          isProgressive: isProgressive,
        ));
      }
    }

    inspectList(asJsonList(streamingData['formats']), isProgressive: true);
    inspectList(
      asJsonList(streamingData['adaptiveFormats']),
      isProgressive: false,
    );
    if (candidates.isEmpty) {
      return (
        urls: const [],
        sawAnyDimensionedVideo: sawAnyDimensioned,
        sawWidescreenVideo: sawWidescreen,
      );
    }

    int codecRank(({bool isAvc1, bool isMp4, bool isAv1}) c) {
      // Strictly prefer H.264 (avc1) MP4 first, then other MP4/VP9, AV1 last.
      if (c.isAvc1 && c.isMp4) return 0;
      if (c.isMp4 && !c.isAv1) return 1;
      if (!c.isAv1) return 2;
      return 3;
    }

    int rankHeight(int h) {
      if (h >= 700 && h <= 760) return 0; // 720p ideal
      if (h >= 460 && h < 700) return 1; // 480p
      if (h >= 340 && h < 460) return 2; // 360p
      if (h > 760 && h <= 1100) return 3; // 1080p
      if (h > 0 && h < 340) return 4;
      return 5;
    }

    candidates.sort((a, b) {
      final cA = codecRank((isAvc1: a.isAvc1, isMp4: a.isMp4, isAv1: a.isAv1));
      final cB = codecRank((isAvc1: b.isAvc1, isMp4: b.isMp4, isAv1: b.isAv1));
      if (cA != cB) return cA.compareTo(cB);
      final rA = rankHeight(a.height);
      final rB = rankHeight(b.height);
      if (rA != rB) return rA.compareTo(rB);
      if (a.isProgressive != b.isProgressive) return a.isProgressive ? -1 : 1;
      return b.height.compareTo(a.height);
    });

    return (
      urls: candidates.map((c) => c.url).toList(growable: false),
      sawAnyDimensionedVideo: sawAnyDimensioned,
      sawWidescreenVideo: sawWidescreen,
    );
  }

  /// Fetches fresh authenticated `WEB_REMIX` `playbackTracking` URLs for
  /// [videoId] without touching audio streaming or blocking playback startup.
  ///
  /// YouTube Music only credits listening history when `api/stats/playback` and
  /// `api/stats/watchtime` pings use `ei`/`plid`/`vm` tokens minted by an
  /// authenticated `WEB_REMIX` `/player` response for the active Google account.
  Future<PlaybackTrackingInfo?> fetchAuthenticatedPlaybackTracking(
    String videoId,
  ) async {
    final cleanId = videoId.trim();
    if (cleanId.isEmpty || !_client.auth.isAuthenticated) {
      return null;
    }
    final session = _client.sessionRevision;
    final cpn = _cpnGenerator();
    final body = <String, dynamic>{
      'videoId': cleanId,
      'cpn': cpn,
      'contentCheckOk': true,
      'racyCheckOk': true,
      'playbackContext': {
        'contentPlaybackContext': <String, dynamic>{
          'html5Preference': 'HTML5_PREF_WANTS',
        },
      },
    };
    try {
      var json = await _client.post(
        'player',
        body,
        identity: ClientIdentities.webRemix,
      );
      if (_client.sessionRevision != session) return null;
      final status = asJsonMap(json['playabilityStatus']);
      if (status?['status'] == 'UNPLAYABLE' &&
          RegExp(
            r'reload|refresh',
            caseSensitive: false,
          ).hasMatch(status.toString()) &&
          await _client.refreshMusicConfig(cleanId) &&
          _client.sessionRevision == session) {
        json = await _client.post(
          'player',
          body,
          identity: ClientIdentities.webRemix,
        );
      }
      if (_client.sessionRevision != session) return null;
      final tracking = _parsePlaybackTracking(
        asJsonMap(json['playbackTracking']),
        cpn: cpn,
        authenticated: true,
      );
      if (tracking == null ||
          (tracking.videostatsPlaybackUrl == null &&
              tracking.videostatsWatchtimeUrl == null)) {
        return null;
      }
      return tracking;
    } catch (_) {
      return null;
    }
  }

  /// Pure parser for InnerTube `player` JSON payloads.
  static StreamInfo parsePlayerResponse(
    Map<String, dynamic> json, {
    required String requestedVideoId,
    required String cpn,
    DateTime? resolvedAt,
    String? resolvedByClient,
    Map<String, String> httpHeaders = const {},
    bool trackingAuthenticated = false,
  }) {
    final timestamp = (resolvedAt ?? DateTime.now()).toUtc();
    final playability = asJsonMap(json['playabilityStatus']);
    final status = asNonEmptyString(playability?['status']) ?? 'ERROR';
    final reason =
        asNonEmptyString(playability?['reason']) ??
        _extractPlayabilitySubreason(playability) ??
        'Playback status: $status';

    if (status == 'LOGIN_REQUIRED') {
      throw InnerTubeAuthException(reason);
    }
    if (status != 'OK') {
      throw InnerTubeUnavailableException(
        requestedVideoId,
        reason,
        playabilityStatus: status,
      );
    }

    final streamingData = asJsonMap(json['streamingData']);
    final rawAdaptive = asJsonList(streamingData?['adaptiveFormats']);

    final audioFormats = <AudioFormat>[];
    for (final raw in rawAdaptive) {
      final fmt = asJsonMap(raw);
      if (fmt == null) continue;
      final parsed = _parseAudioFormat(fmt);
      if (parsed != null) {
        audioFormats.add(parsed);
      }
    }

    audioFormats.sort(_compareAudioFormats);

    if (audioFormats.isEmpty) {
      final hlsManifestUrl = asNonEmptyString(streamingData?['hlsManifestUrl']);
      if (hlsManifestUrl != null) {
        audioFormats.add(_buildHlsAudioFormat(hlsManifestUrl));
      }
    }

    if (audioFormats.isEmpty) {
      throw InnerTubeUnavailableException(
        requestedVideoId,
        'No directly playable audio-only adaptive formats or HLS manifest returned.',
        playabilityStatus: status,
      );
    }

    final playerConfig = asJsonMap(json['playerConfig']);
    final audioConfig = asJsonMap(playerConfig?['audioConfig']);
    final trackLoudnessDb = asDoubleValue(audioConfig?['loudnessDb']);
    final perFormatAvailable = audioFormats.any((f) => f.loudnessDb != null);

    final expiresAt = _extractExpiresAt(
      primaryUrl: audioFormats.first.url,
      expiresInSeconds: asIntValue(streamingData?['expiresInSeconds']),
      resolvedAt: timestamp,
    );

    final tracking = _parsePlaybackTracking(
      asJsonMap(json['playbackTracking']),
      cpn: cpn,
      authenticated: trackingAuthenticated,
    );

    final resolvedVideoId =
        asNonEmptyString(asJsonMap(json['videoDetails'])?['videoId']) ??
        requestedVideoId;
    final videoStreamUrl = extractBestVideoStreamUrl(json);

    return StreamInfo(
      videoId: resolvedVideoId,
      audioFormats: List.unmodifiable(audioFormats),
      loudness: LoudnessInfo(
        trackLoudnessDb: trackLoudnessDb,
        perFormatAvailable: perFormatAvailable,
      ),
      origin: StreamOrigin.stream,
      resolvedAt: timestamp,
      expiresAt: expiresAt,
      playbackTracking: tracking,
      resolvedByClient: resolvedByClient,
      httpHeaders: httpHeaders,
      videoStreamUrl: videoStreamUrl,
      videoHttpHeaders: videoStreamUrl != null ? httpHeaders : const {},
    );
  }

  static AudioFormat? _parseAudioFormat(Map<String, dynamic> fmt) {
    final mime = asNonEmptyString(fmt['mimeType']);
    if (mime == null || !mime.toLowerCase().startsWith('audio/')) {
      return null;
    }
    final url = asNonEmptyString(fmt['url']);
    if (url == null) {
      return null;
    }

    final itag = asIntValue(fmt['itag']);
    if (itag == null) {
      return null;
    }

    return AudioFormat(
      itag: itag,
      mime: mime,
      codec: _extractCodecFromMime(mime),
      bitrate:
          asIntValue(fmt['averageBitrate']) ?? asIntValue(fmt['bitrate']) ?? 0,
      sampleRate: asIntValue(fmt['audioSampleRate']) ?? 0,
      channels: asIntValue(fmt['audioChannels']) ?? 2,
      url: url,
      contentLength: asIntValue(fmt['contentLength']),
      loudnessDb: asDoubleValue(fmt['loudnessDb']),
    );
  }

  static String _extractCodecFromMime(String mime) {
    final match = RegExp(r'codecs="([^"]+)"').firstMatch(mime);
    if (match != null) {
      return match.group(1)!.trim();
    }
    final semi = mime.indexOf(';');
    return (semi > 0 ? mime.substring(0, semi) : mime).trim();
  }

  static int _formatRank(AudioFormat format) {
    final lowerMime = format.mime.toLowerCase();
    final lowerCodec = format.codec.toLowerCase();
    if (lowerMime.startsWith('audio/webm') || lowerCodec.contains('opus')) {
      return 0;
    }
    if (lowerMime.startsWith('audio/mp4') || lowerCodec.contains('mp4a')) {
      return 1;
    }
    return 2;
  }

  static int _compareAudioFormats(AudioFormat a, AudioFormat b) {
    final rankDiff = _formatRank(a).compareTo(_formatRank(b));
    if (rankDiff != 0) return rankDiff;
    final bitrateDiff = b.bitrate.compareTo(a.bitrate);
    if (bitrateDiff != 0) return bitrateDiff;
    return b.sampleRate.compareTo(a.sampleRate);
  }

  static DateTime? _extractExpiresAt({
    required String primaryUrl,
    required int? expiresInSeconds,
    required DateTime resolvedAt,
  }) {
    final parsedUri = Uri.tryParse(primaryUrl);
    final expireParam = parsedUri?.queryParameters['expire'];
    final expireSeconds = expireParam != null
        ? int.tryParse(expireParam)
        : null;
    if (expireSeconds != null && expireSeconds > 0) {
      return DateTime.fromMillisecondsSinceEpoch(
        expireSeconds * 1000,
        isUtc: true,
      );
    }
    if (expiresInSeconds != null && expiresInSeconds > 0) {
      return resolvedAt.add(Duration(seconds: expiresInSeconds));
    }
    return null;
  }

  static PlaybackTrackingInfo? _parsePlaybackTracking(
    Map<String, dynamic>? tracking, {
    required String cpn,
    bool authenticated = false,
  }) {
    if (tracking == null) {
      return PlaybackTrackingInfo(cpn: cpn, authenticated: authenticated);
    }
    String? readBaseUrl(String key) =>
        asNonEmptyString(asJsonMap(tracking[key])?['baseUrl']);

    return PlaybackTrackingInfo(
      cpn: cpn,
      videostatsPlaybackUrl: readBaseUrl('videostatsPlaybackUrl'),
      videostatsWatchtimeUrl: readBaseUrl('videostatsWatchtimeUrl'),
      videostatsDelayplayUrl: readBaseUrl('videostatsDelayplayUrl'),
      atrUrl: readBaseUrl('atrUrl'),
      ptrackingUrl: readBaseUrl('ptrackingUrl'),
      authenticated: authenticated,
    );
  }

  static String? _extractPlayabilitySubreason(
    Map<String, dynamic>? playability,
  ) {
    final errScreen = asJsonMap(playability?['errorScreen']);
    final errRenderer = asJsonMap(errScreen?['playerErrorMessageRenderer']);
    return extractRunsText(errRenderer?['subreason']) ??
        extractRunsText(errRenderer?['reason']);
  }
}
