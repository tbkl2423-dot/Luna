/// InnerTube HTTP transport, headers, `visitorData` persistence, retries, 429 handling, and auth headers.
///
/// Ownership: `lib/core/innertube/`. Pure Dart; never imports Flutter plugins or UI libraries.
/// Does not interpret endpoint payloads beyond `responseContext.visitorData` and transport errors.
library;

import 'dart:async';
import 'dart:convert';
import 'dart:io';
import 'dart:math';

import 'package:http/http.dart' as http;
import 'package:ytmusic_client/core/config/app_config.dart';
import 'package:ytmusic_client/core/config/client_identity.dart';
import 'package:ytmusic_client/core/innertube/auth.dart';

sealed class InnerTubeException implements Exception {
  const InnerTubeException(this.message);

  final String message;

  @override
  String toString() => '$runtimeType: $message';
}

final class InnerTubeAuthException extends InnerTubeException {
  const InnerTubeAuthException(super.message, {this.statusCode});

  final int? statusCode;
}

final class InnerTubeNetworkException extends InnerTubeException {
  const InnerTubeNetworkException(
    super.message, {
    this.retryAfter,
    this.statusCode,
  });

  final Duration? retryAfter;
  final int? statusCode;
}

final class InnerTubeShapeException extends InnerTubeException {
  const InnerTubeShapeException(super.message);
}

final class InnerTubeUnavailableException extends InnerTubeException {
  const InnerTubeUnavailableException(
    this.videoId,
    super.message, {
    this.playabilityStatus,
  });

  final String videoId;
  final String? playabilityStatus;
}

final class InnerTubeClient {
  InnerTubeClient({
    required this._httpClient,
    required this.config,
    required this.auth,
    required this.credentialStore,
    Future<void> Function(Duration delay)? sleep,
    double Function()? randomDouble,
  }) : _sleep = sleep ?? Future<void>.delayed,
       _randomDouble = randomDouble ?? Random().nextDouble,
       _hl = config.hl,
       _gl = config.gl;

  final http.Client _httpClient;
  final AppConfig config;
  final AuthStrategy auth;
  final CredentialStore credentialStore;
  final Future<void> Function(Duration delay) _sleep;
  final double Function() _randomDouble;

  String _hl;
  String _gl;
  String? _cachedVisitorData;
  bool _visitorDataLoaded = false;
  bool _visitorDataFromWebClient = false;
  ({int revision, String data})? _publicVisitor;
  ({int revision, DateTime at})? _lastMusicConfigAttempt;

  Future<String?> _visitorForPublicPlayer(ClientIdentity identity) async {
    if (!identity.requiresVisitorData || !config.bootstrapVisitorData) {
      return null;
    }
    final revision = sessionRevision;
    final cached = _publicVisitor;
    if (cached != null && cached.revision == revision) return cached.data;
    final data = await _bootstrapVisitorData(identity, persist: false);
    if (revision == sessionRevision && data != null) {
      _publicVisitor = (revision: revision, data: data);
    }
    return data;
  }

  int get sessionRevision =>
      auth is SapisidHashAuth ? (auth as SapisidHashAuth).sessionRevision : 0;

  // Reload the public Music client configuration without forwarding cookies.
  ({int revision, String version, int? timestamp})? _musicConfig;
  Future<bool> refreshMusicConfig(String videoId) async {
    final revision = sessionRevision;
    final now = DateTime.now();
    final lastAttempt = _lastMusicConfigAttempt;
    if (lastAttempt != null &&
        lastAttempt.revision == revision &&
        now.difference(lastAttempt.at) < const Duration(minutes: 10)) {
      return false;
    }
    _lastMusicConfigAttempt = (revision: revision, at: now);
    try {
      final request =
          http.Request(
              'GET',
              Uri.https('music.youtube.com', '/watch', {'v': videoId}),
            )
            ..followRedirects = false
            ..headers.addAll({
              'User-Agent': ClientIdentities.webRemix.userAgent,
              'Accept-Language': '$_hl-$_gl',
            });
      final response = await _httpClient
          .send(request)
          .timeout(const Duration(seconds: 4));
      if (response.statusCode != 200) {
        await response.stream.listen((_) {}).cancel();
        return false;
      }
      final html = utf8.decode(
        await response.stream.toBytes().timeout(const Duration(seconds: 4)),
        allowMalformed: true,
      );
      final version = RegExp(
        r'"INNERTUBE_CLIENT_VERSION"\s*:\s*"([0-9.]{5,30})"',
      ).firstMatch(html)?.group(1);
      if (version == null || sessionRevision != revision) return false;
      final timestamp = int.tryParse(
        RegExp(r'"STS"\s*:\s*(\d{4,7})').firstMatch(html)?.group(1) ?? '',
      );
      _musicConfig = (
        revision: revision,
        version: version,
        timestamp: timestamp,
      );
      return true;
    } on Exception {
      return false;
    }
  }

  String get hl => _hl;
  String get gl => _gl;

  void setLocale({required String hl, required String gl}) {
    final cleanHl = hl.trim();
    final cleanGl = gl.trim();
    if (cleanHl.isNotEmpty) _hl = cleanHl;
    if (cleanGl.isNotEmpty) _gl = cleanGl;
  }

  Future<Map<String, dynamic>> post(
    String endpoint,
    Map<String, dynamic> body, {
    ClientIdentity? identity,
    Map<String, String>? queryParams,
    int? maxAttempts,
    Duration? timeout,
  }) async {
    final activeIdentity = identity ?? config.browseIdentity;
    final strategy = auth;
    final managed = strategy is SapisidHashAuth && strategy.managesAccounts
        ? strategy
        : null;
    final revision = managed?.sessionRevision;
    final account = managed?.activeAccount;
    final visitorData = account == null
        ? (activeIdentity.requiresVisitorData &&
                  !activeIdentity.sendAuthCookies &&
                  _visitorDataFromWebClient
              ? await _visitorForPublicPlayer(activeIdentity)
              : await _ensureVisitorData(activeIdentity))
        : activeIdentity.sendAuthCookies
        ? account.visitorData
        : await _visitorForPublicPlayer(activeIdentity);
    void requireCurrentSession() {
      if (managed?.sessionRevision != revision) {
        throw const InnerTubeAuthException('The active account changed.');
      }
    }

    final uri = _buildEndpointUri(
      endpoint,
      queryParams,
      baseUrlOverride: activeIdentity.endpointBaseUrl,
    );
    final payload = _buildRequestBody(
      body: body,
      identity: activeIdentity,
      visitorData: visitorData,
    );
    final music = _musicConfig;
    final useFreshConfig =
        music != null &&
        music.revision == sessionRevision &&
        identical(activeIdentity, ClientIdentities.webRemix) &&
        endpoint == 'player';
    if (useFreshConfig) {
      payload['context']['client']['clientVersion'] = music.version;
      if (music.timestamp != null &&
          payload['playbackContext']?['contentPlaybackContext'] is Map) {
        payload['playbackContext']['contentPlaybackContext']['signatureTimestamp'] =
            music.timestamp;
      }
    }
    final encodedBody = jsonEncode(payload);

    // A timed-out create may already have committed on the server.
    final effectiveTimeout = timeout ?? config.requestTimeout;
    final effectiveMaxAttempts =
        maxAttempts ??
        (endpoint == 'playlist/create' || endpoint == 'playlist/delete'
            ? 1
            : config.maxRetries + 1);
    Duration? lastRetryAfter;
    int? lastStatusCode;
    String lastErrorMessage = 'Request failed.';

    for (var attempt = 0; attempt < effectiveMaxAttempts; attempt++) {
      requireCurrentSession();
      final headers = _buildHeaders(
        identity: activeIdentity,
        visitorData: visitorData,
      );

      if (useFreshConfig) headers['X-YouTube-Client-Version'] = music.version;
      try {
        final response = await _httpClient
            .post(uri, headers: headers, body: encodedBody)
            .timeout(effectiveTimeout);

        final statusCode = response.statusCode;
        lastStatusCode = statusCode;

        if (statusCode == 401 || statusCode == 403) {
          throw InnerTubeAuthException(
            'InnerTube rejected credentials (HTTP $statusCode).',
            statusCode: statusCode,
          );
        }

        if (statusCode == 429) {
          final retryAfter = parseRetryAfterHeader(
            response.headers['retry-after'],
          );
          lastRetryAfter = retryAfter;
          lastErrorMessage = 'InnerTube rate limited request (HTTP 429).';
          if (attempt + 1 < effectiveMaxAttempts) {
            final delay = _retryDelayForAttempt(
              attempt: attempt,
              retryAfter: retryAfter,
            );
            await _sleep(delay);
            continue;
          }
          throw InnerTubeNetworkException(
            lastErrorMessage,
            retryAfter: retryAfter,
            statusCode: 429,
          );
        }

        if (statusCode >= 500 && statusCode < 600) {
          lastErrorMessage = 'InnerTube server error (HTTP $statusCode).';
          if (attempt + 1 < effectiveMaxAttempts) {
            await _sleep(_retryDelayForAttempt(attempt: attempt));
            continue;
          }
          throw InnerTubeNetworkException(
            lastErrorMessage,
            statusCode: statusCode,
          );
        }

        if (statusCode < 200 || statusCode >= 300) {
          throw InnerTubeNetworkException(
            'Unexpected InnerTube HTTP status $statusCode.',
            statusCode: statusCode,
          );
        }

        final bodyText = utf8.decode(response.bodyBytes, allowMalformed: true);
        final decoded = _decodeJsonMap(bodyText);
        _throwIfApiErrorPayload(decoded);
        requireCurrentSession();
        if (account == null) {
          await _persistVisitorDataIfPresent(
            decoded,
            fromWebClient: activeIdentity.sendAuthCookies,
          );
        }
        requireCurrentSession();
        return decoded;
      } on InnerTubeAuthException {
        rethrow;
      } on InnerTubeShapeException {
        rethrow;
      } on InnerTubeNetworkException {
        rethrow;
      } on TimeoutException {
        lastErrorMessage =
            'InnerTube request timed out after ${effectiveTimeout.inSeconds}s.';
        if (attempt + 1 < effectiveMaxAttempts) {
          await _sleep(_retryDelayForAttempt(attempt: attempt));
          continue;
        }
        throw InnerTubeNetworkException(
          lastErrorMessage,
          retryAfter: lastRetryAfter,
          statusCode: lastStatusCode,
        );
      } on http.ClientException catch (e) {
        lastErrorMessage = 'Network error: ${e.message}';
        if (attempt + 1 < effectiveMaxAttempts) {
          await _sleep(_retryDelayForAttempt(attempt: attempt));
          continue;
        }
        throw InnerTubeNetworkException(
          lastErrorMessage,
          retryAfter: lastRetryAfter,
          statusCode: lastStatusCode,
        );
      } on SocketException catch (e) {
        lastErrorMessage = 'Socket error: ${e.message}';
        if (attempt + 1 < effectiveMaxAttempts) {
          await _sleep(_retryDelayForAttempt(attempt: attempt));
          continue;
        }
        throw InnerTubeNetworkException(
          lastErrorMessage,
          retryAfter: lastRetryAfter,
          statusCode: lastStatusCode,
        );
      }
    }

    throw InnerTubeNetworkException(
      lastErrorMessage,
      retryAfter: lastRetryAfter,
      statusCode: lastStatusCode,
    );
  }

  /// Lightweight streaming reachability probe for a candidate `googlevideo` or HLS URL.
  ///
  /// Sends a `GET` request with optional [rangeHeader] (default `'bytes=0-'` to match
  /// libmpv/FFmpeg's open request; pass `null` for HLS `.m3u8` manifests), reads only the
  /// HTTP status code, and immediately cancels the response stream so the body is never downloaded.
  Future<int> probeStreamUrl(
    Uri streamUri, {
    required Map<String, String> headers,
    String? rangeHeader = 'bytes=0-',
    Duration timeout = const Duration(seconds: 5),
  }) async {
    final request = http.Request('GET', streamUri)
      ..followRedirects = true
      ..headers.addAll(headers);
    if (rangeHeader != null && rangeHeader.isNotEmpty) {
      request.headers['Range'] = rangeHeader;
    }

    final response = await _httpClient.send(request).timeout(timeout);
    final sub = response.stream.listen((_) {});
    await sub.cancel().timeout(const Duration(seconds: 2), onTimeout: () {});
    return response.statusCode;
  }

  /// Fetches a small text resource (such as an HLS master `.m3u8` manifest) with
  /// [headers] and [timeout]. Returns `null` on non-2xx or network error.
  Future<String?> fetchText(
    Uri uri, {
    required Map<String, String> headers,
    Duration timeout = const Duration(seconds: 4),
  }) async {
    try {
      final response = await _httpClient
          .get(uri, headers: headers)
          .timeout(timeout);
      if (response.statusCode == 200 || response.statusCode == 206) {
        return response.body;
      }
      return null;
    } catch (_) {
      return null;
    }
  }

  Uri _buildEndpointUri(
    String endpoint,
    Map<String, String>? queryParams, {
    String? baseUrlOverride,
  }) {
    final cleanEndpoint = endpoint.startsWith('/')
        ? endpoint.substring(1)
        : endpoint;
    final baseUri = baseUrlOverride != null
        ? Uri.parse(baseUrlOverride)
        : config.innertubeBaseUrl;
    final resolved = baseUri.resolve(cleanEndpoint);
    final mergedQuery = <String, String>{
      ...resolved.queryParameters,
      'prettyPrint': 'false',
      ...?queryParams,
    };
    return resolved.replace(queryParameters: mergedQuery);
  }

  Map<String, dynamic> _buildRequestBody({
    required Map<String, dynamic> body,
    required ClientIdentity identity,
    required String? visitorData,
  }) {
    final existingContext = body['context'] is Map<String, dynamic>
        ? Map<String, dynamic>.from(body['context'] as Map<String, dynamic>)
        : <String, dynamic>{};

    final existingClient = existingContext['client'] is Map<String, dynamic>
        ? Map<String, dynamic>.from(
            existingContext['client'] as Map<String, dynamic>,
          )
        : <String, dynamic>{};

    final mergedClient = <String, dynamic>{
      ...identity.toContextClientJson(
        hl: _hl,
        gl: _gl,
        visitorData: visitorData,
      ),
      ...existingClient,
    };

    existingContext['client'] = mergedClient;

    if (identity.sendAuthCookies && auth.isAuthenticated) {
      final authRef = auth;
      if (authRef is SapisidHashAuth) {
        final pageId = authRef.activePageId;
        if (pageId != null && pageId.isNotEmpty) {
          final existingUser = existingContext['user'] is Map<String, dynamic>
              ? Map<String, dynamic>.from(
                  existingContext['user'] as Map<String, dynamic>,
                )
              : <String, dynamic>{};
          existingUser.putIfAbsent('onBehalfOfUser', () => pageId);
          existingContext['user'] = existingUser;
        }
      }
    }

    return <String, dynamic>{...body, 'context': existingContext};
  }

  Map<String, String> _buildHeaders({
    required ClientIdentity identity,
    required String? visitorData,
  }) {
    final headers = <String, String>{
      'Content-Type': 'application/json',
      'Accept': 'application/json',
      'Accept-Language': '$_hl-$_gl,$_hl;q=0.9',
      'User-Agent': identity.userAgent,
      'X-YouTube-Client-Name': identity.clientIdHeader,
      'X-YouTube-Client-Version': identity.clientVersion,
    };

    if (identity.origin != null) {
      headers['Origin'] = identity.origin!;
    }
    if (identity.referer != null) {
      headers['Referer'] = identity.referer!;
    }
    if (visitorData != null && visitorData.isNotEmpty) {
      headers['X-Goog-Visitor-Id'] = visitorData;
    }

    if (identity.sendAuthCookies && auth.isAuthenticated) {
      final authOrigin = identity.origin != null
          ? Uri.parse(identity.origin!)
          : config.musicOrigin;
      headers.addAll(auth.buildHeaders(origin: authOrigin));
    }

    return headers;
  }

  Future<String?> _ensureVisitorData(ClientIdentity identity) async {
    final existing = await _loadVisitorData();
    if (existing != null && existing.isNotEmpty) {
      return existing;
    }
    if (!identity.requiresVisitorData || !config.bootstrapVisitorData) {
      return existing;
    }
    return _bootstrapVisitorData(identity);
  }

  Future<String?> _bootstrapVisitorData(
    ClientIdentity identity, {
    bool persist = true,
  }) async {
    try {
      final response = await _httpClient
          .get(
            Uri.parse('https://www.youtube.com/sw.js_data'),
            headers: {
              'User-Agent': identity.userAgent,
              'Accept-Language': '$_hl-$_gl,$_hl;q=0.9',
            },
          )
          .timeout(const Duration(seconds: 8));
      if (response.statusCode < 200 || response.statusCode >= 300) {
        return null;
      }
      final text = utf8.decode(response.bodyBytes, allowMalformed: true);
      final match = RegExp(r'"(Cg[A-Za-z0-9_%-]{20,})"').firstMatch(text);
      final extracted = match?.group(1);
      if (extracted != null && extracted.isNotEmpty) {
        if (!persist) return extracted;
        _cachedVisitorData = extracted;
        _visitorDataLoaded = true;
        await credentialStore.writeVisitorData(extracted);
        return extracted;
      }
    } catch (_) {
      // Best-effort anonymous visitorData bootstrap; proceed cleanly if unavailable.
    }
    return null;
  }

  Future<String?> _loadVisitorData() async {
    if (!_visitorDataLoaded) {
      _cachedVisitorData = await credentialStore.readVisitorData();
      _visitorDataLoaded = true;
    }
    return _cachedVisitorData;
  }

  Future<void> _persistVisitorDataIfPresent(
    Map<String, dynamic> json, {
    bool fromWebClient = false,
  }) async {
    final responseContext = json['responseContext'];
    if (responseContext is! Map<String, dynamic>) {
      return;
    }
    final newVisitorData = responseContext['visitorData'];
    if (newVisitorData is String &&
        newVisitorData.isNotEmpty &&
        newVisitorData != _cachedVisitorData) {
      _cachedVisitorData = newVisitorData;
      _visitorDataLoaded = true;
      _visitorDataFromWebClient = fromWebClient;
      await credentialStore.writeVisitorData(newVisitorData);
    }
  }

  Map<String, dynamic> _decodeJsonMap(String body) {
    try {
      final decoded = jsonDecode(body);
      if (decoded is Map<String, dynamic>) {
        return decoded;
      }
      throw const InnerTubeShapeException(
        'InnerTube response root is not a JSON object.',
      );
    } on FormatException catch (e) {
      throw InnerTubeShapeException(
        'Invalid JSON in InnerTube response: ${e.message}',
      );
    }
  }

  void _throwIfApiErrorPayload(Map<String, dynamic> json) {
    final error = json['error'];
    if (error is! Map<String, dynamic>) {
      return;
    }
    final code = error['code'] is num ? (error['code'] as num).toInt() : null;
    final status = error['status'] is String ? error['status'] as String : '';
    final message = error['message'] is String
        ? error['message'] as String
        : 'InnerTube API error';

    if (code == 401 ||
        code == 403 ||
        status == 'UNAUTHENTICATED' ||
        status == 'PERMISSION_DENIED') {
      throw InnerTubeAuthException(message, statusCode: code);
    }

    throw InnerTubeNetworkException(message, statusCode: code);
  }

  Duration _retryDelayForAttempt({required int attempt, Duration? retryAfter}) {
    if (retryAfter != null && retryAfter > Duration.zero) {
      return retryAfter <= config.maxRetryDelay
          ? retryAfter
          : config.maxRetryDelay;
    }
    final factor = 1 << attempt;
    final baseMs = config.initialRetryDelay.inMilliseconds * factor;
    final clampedMs = baseMs.clamp(0, config.maxRetryDelay.inMilliseconds);
    final jitterFraction = _randomDouble().clamp(0.0, 1.0) * 0.25;
    final totalMs = (clampedMs * (1.0 + jitterFraction)).round();
    return Duration(milliseconds: totalMs);
  }

  static Duration? parseRetryAfterHeader(String? headerValue, {DateTime? now}) {
    if (headerValue == null) {
      return null;
    }
    final trimmed = headerValue.trim();
    if (trimmed.isEmpty) {
      return null;
    }
    final seconds = int.tryParse(trimmed);
    if (seconds != null) {
      return Duration(seconds: seconds < 0 ? 0 : seconds);
    }
    try {
      final target = HttpDate.parse(trimmed);
      final diff = target.difference((now ?? DateTime.now()).toUtc());
      return diff.isNegative ? Duration.zero : diff;
    } on HttpException {
      return null;
    } on FormatException {
      return null;
    }
  }
}
