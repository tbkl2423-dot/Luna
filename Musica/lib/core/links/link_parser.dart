/// Pure URL parser and normalizer for YouTube and YouTube Music links.
///
/// Ownership: `lib/core/links/`. Zero Flutter or I/O imports.
library;

enum ParsedLinkKind { track, playlist, channel, browse, unsupported }

final class ParsedLink {
  const ParsedLink({
    required this.kind,
    required this.rawInput,
    this.normalizedUrl,
    this.videoId,
    this.playlistId,
    this.browseId,
    this.startPosition,
    this.errorReason,
  });

  final ParsedLinkKind kind;
  final String rawInput;
  final String? normalizedUrl;
  final String? videoId;
  final String? playlistId;
  final String? browseId;
  final Duration? startPosition;
  final String? errorReason;

  bool get isSupported => kind != ParsedLinkKind.unsupported;

  @override
  bool operator ==(Object other) {
    return other is ParsedLink &&
        other.kind == kind &&
        other.rawInput == rawInput &&
        other.normalizedUrl == normalizedUrl &&
        other.videoId == videoId &&
        other.playlistId == playlistId &&
        other.browseId == browseId &&
        other.startPosition == startPosition &&
        other.errorReason == errorReason;
  }

  @override
  int get hashCode => Object.hash(
    kind,
    rawInput,
    normalizedUrl,
    videoId,
    playlistId,
    browseId,
    startPosition,
    errorReason,
  );
}

final class LinkParser {
  LinkParser._();

  static final RegExp _videoIdRegex = RegExp(r'^[A-Za-z0-9_-]{11}$');
  static final RegExp _playlistIdRegex = RegExp(r'^[A-Za-z0-9_-]{2,128}$');
  static final RegExp _browseIdRegex = RegExp(r'^[A-Za-z0-9_-]{2,128}$');

  static const Set<String> _youtubeHosts = {
    'music.youtube.com',
    'www.youtube.com',
    'youtube.com',
    'm.youtube.com',
    'youtu.be',
  };

  /// Parses YouTube / YouTube Music URLs (`watch`, `youtu.be`, `shorts`,
  /// `playlist`, `channel`, `browse`) or bare 11-char `videoId`s.
  static ParsedLink parse(String rawInput) {
    final trimmed = rawInput.trim();
    if (trimmed.isEmpty) {
      return ParsedLink(
        kind: ParsedLinkKind.unsupported,
        rawInput: rawInput,
        errorReason: 'URL or videoId cannot be empty.',
      );
    }

    // Convenience fallback: bare 11-character YouTube videoId.
    if (_videoIdRegex.hasMatch(trimmed) && !trimmed.contains('/')) {
      return ParsedLink(
        kind: ParsedLinkKind.track,
        rawInput: rawInput,
        videoId: trimmed,
        normalizedUrl: 'https://music.youtube.com/watch?v=$trimmed',
      );
    }

    var candidate = trimmed;
    if (!candidate.contains('://')) {
      final lower = candidate.toLowerCase();
      final startsWithYtHost = _youtubeHosts.any(
        (h) => lower == h || lower.startsWith('$h/'),
      );
      if (startsWithYtHost) {
        candidate = 'https://$candidate';
      }
    }

    final uri = Uri.tryParse(candidate);
    if (uri == null || !uri.hasAuthority || uri.host.isEmpty) {
      return ParsedLink(
        kind: ParsedLinkKind.unsupported,
        rawInput: rawInput,
        errorReason: 'Not a valid URL or 11-character YouTube videoId.',
      );
    }

    final scheme = uri.scheme.toLowerCase();
    if (scheme != 'http' && scheme != 'https') {
      return ParsedLink(
        kind: ParsedLinkKind.unsupported,
        rawInput: rawInput,
        errorReason: 'Unsupported URL scheme: ${uri.scheme}',
      );
    }

    final host = uri.host.toLowerCase();
    if (!_youtubeHosts.contains(host)) {
      return ParsedLink(
        kind: ParsedLinkKind.unsupported,
        rawInput: rawInput,
        errorReason: 'Unsupported host: $host',
      );
    }

    final segments = uri.pathSegments
        .where((s) => s.trim().isNotEmpty)
        .toList();
    final startPos = _parseTimestampParam(
      uri.queryParameters['t'] ?? uri.queryParameters['start'],
    );
    final rawList = uri.queryParameters['list']?.trim();
    final validList = (rawList != null && _playlistIdRegex.hasMatch(rawList))
        ? rawList
        : null;

    // 1. Short links: youtu.be/<id>
    if (host == 'youtu.be') {
      final id = segments.isNotEmpty ? segments.first.trim() : '';
      if (_videoIdRegex.hasMatch(id)) {
        return ParsedLink(
          kind: ParsedLinkKind.track,
          rawInput: rawInput,
          videoId: id,
          playlistId: validList,
          startPosition: startPos,
          normalizedUrl: _canonicalWatchUrl(
            id,
            listId: validList,
            start: startPos,
          ),
        );
      }
      return ParsedLink(
        kind: ParsedLinkKind.unsupported,
        rawInput: rawInput,
        errorReason: 'Missing or invalid videoId in youtu.be link.',
      );
    }

    // 2. /watch?v=<id>
    if (segments.isNotEmpty && segments.first == 'watch') {
      final rawV = uri.queryParameters['v']?.trim() ?? '';
      if (_videoIdRegex.hasMatch(rawV)) {
        return ParsedLink(
          kind: ParsedLinkKind.track,
          rawInput: rawInput,
          videoId: rawV,
          playlistId: validList,
          startPosition: startPos,
          normalizedUrl: _canonicalWatchUrl(
            rawV,
            listId: validList,
            start: startPos,
          ),
        );
      }
      return ParsedLink(
        kind: ParsedLinkKind.unsupported,
        rawInput: rawInput,
        errorReason: 'Missing or invalid v= videoId in watch URL.',
      );
    }

    // 3. /shorts/<id>, /live/<id>, /embed/<id>
    if (segments.length >= 2 &&
        (segments.first == 'shorts' ||
            segments.first == 'live' ||
            segments.first == 'embed')) {
      final id = segments[1].trim();
      if (_videoIdRegex.hasMatch(id)) {
        return ParsedLink(
          kind: ParsedLinkKind.track,
          rawInput: rawInput,
          videoId: id,
          playlistId: validList,
          startPosition: startPos,
          normalizedUrl: _canonicalWatchUrl(
            id,
            listId: validList,
            start: startPos,
          ),
        );
      }
      return ParsedLink(
        kind: ParsedLinkKind.unsupported,
        rawInput: rawInput,
        errorReason: 'Invalid ${segments.first} videoId.',
      );
    }

    // 4. /playlist?list=<id>
    if (segments.isNotEmpty && segments.first == 'playlist') {
      if (validList != null) {
        return ParsedLink(
          kind: ParsedLinkKind.playlist,
          rawInput: rawInput,
          playlistId: validList,
          normalizedUrl: 'https://music.youtube.com/playlist?list=$validList',
        );
      }
      return ParsedLink(
        kind: ParsedLinkKind.unsupported,
        rawInput: rawInput,
        errorReason: 'Missing or invalid list= playlistId.',
      );
    }

    // 5. /channel/<id>
    if (segments.length >= 2 && segments.first == 'channel') {
      final channelId = segments[1].trim();
      if (_browseIdRegex.hasMatch(channelId)) {
        return ParsedLink(
          kind: ParsedLinkKind.channel,
          rawInput: rawInput,
          browseId: channelId,
          normalizedUrl: 'https://music.youtube.com/channel/$channelId',
        );
      }
    }

    // 6. /browse/<id>
    if (segments.length >= 2 && segments.first == 'browse') {
      final browseId = segments[1].trim();
      if (_browseIdRegex.hasMatch(browseId)) {
        return ParsedLink(
          kind: ParsedLinkKind.browse,
          rawInput: rawInput,
          browseId: browseId,
          normalizedUrl: 'https://music.youtube.com/browse/$browseId',
        );
      }
    }

    return ParsedLink(
      kind: ParsedLinkKind.unsupported,
      rawInput: rawInput,
      errorReason: 'Unsupported YouTube path: ${uri.path}',
    );
  }

  static Duration? _parseTimestampParam(String? raw) {
    if (raw == null) return null;
    final trimmed = raw.trim().toLowerCase();
    if (trimmed.isEmpty) return null;

    final plainSeconds = int.tryParse(trimmed);
    if (plainSeconds != null) {
      return plainSeconds > 0 ? Duration(seconds: plainSeconds) : Duration.zero;
    }

    final compound = RegExp(r'^(?:(\d+)h)?(?:(\d+)m)?(?:(\d+)s?)?$');
    final match = compound.firstMatch(trimmed);
    if (match == null) {
      return null;
    }
    final h = int.tryParse(match.group(1) ?? '') ?? 0;
    final m = int.tryParse(match.group(2) ?? '') ?? 0;
    final s = int.tryParse(match.group(3) ?? '') ?? 0;
    if (match.group(1) == null &&
        match.group(2) == null &&
        match.group(3) == null) {
      return null;
    }
    return Duration(hours: h, minutes: m, seconds: s);
  }

  static String _canonicalWatchUrl(
    String videoId, {
    String? listId,
    Duration? start,
  }) {
    final params = <String, String>{
      'v': videoId,
      if (listId != null && listId.isNotEmpty) 'list': listId,
      if (start != null && start.inSeconds > 0) 't': '${start.inSeconds}',
    };
    return Uri(
      scheme: 'https',
      host: 'music.youtube.com',
      path: '/watch',
      queryParameters: params,
    ).toString();
  }
}
