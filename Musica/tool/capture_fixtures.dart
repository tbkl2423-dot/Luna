// Pure Dart CLI tool to capture and anonymize live InnerTube fixtures.
//
// Usage (from repository root):
//   dart run tool/capture_fixtures.dart [seed_video_id]
//
// Optional environment variable:
//   YTM_COOKIE="SAPISID=...; __Secure-3PAPISID=...; ..."
//   Never hardcode or commit real cookies or account data.
import 'dart:convert';
import 'dart:io';

import 'package:http/http.dart' as http;
import 'package:ytmusic_client/core/config/app_config.dart';
import 'package:ytmusic_client/core/config/client_identity.dart';
import 'package:ytmusic_client/core/innertube/auth.dart';
import 'package:ytmusic_client/core/innertube/home_adapter.dart';
import 'package:ytmusic_client/core/innertube/innertube_client.dart';
import 'package:ytmusic_client/core/innertube/models/models.dart';
import 'package:ytmusic_client/core/innertube/player_adapter.dart';
import 'package:ytmusic_client/core/innertube/radio_adapter.dart';

const String _defaultSeedVideoId = 'fRyhqobl0sk';
const String _fixtureDir = 'test/fixtures/innertube';

Future<void> main(List<String> args) async {
  final requestedSeed = args.isNotEmpty ? args.first.trim() : null;
  final outDir = Directory(_fixtureDir);
  if (!outDir.existsSync()) {
    outDir.createSync(recursive: true);
  }

  final store = InMemoryCredentialStore();
  final auth = SapisidHashAuth(store: store);
  final envCookie = Platform.environment['YTM_COOKIE'];
  if (envCookie != null && envCookie.trim().isNotEmpty) {
    final status = await auth.importCookieHeader(envCookie);
    stdout.writeln('capture_fixtures: using YTM_COOKIE ($status)');
  } else {
    stdout.writeln('capture_fixtures: running anonymously (YTM_COOKIE unset)');
  }

  final httpClient = http.Client();
  final config = AppConfig();
  final client = InnerTubeClient(
    httpClient: httpClient,
    config: config,
    auth: auth,
    credentialStore: store,
  );

  try {
    // 1. Capture Home Feed (FEmusic_home)
    stdout.writeln('==> Capturing browse FEmusic_home...');
    final rawHome = await client.post('browse', {
      'browseId': HomeAdapter.homeBrowseId,
    });
    final parsedHome = HomeAdapter.parseHomeResponse(rawHome);
    _writeJson(outDir, 'home.json', sanitizeFixture(rawHome));
    stdout.writeln(
      '    home.json saved (rows=${parsedHome.rows.length}, '
      'continuation=${parsedHome.continuation != null})',
    );

    if (parsedHome.continuation != null) {
      stdout.writeln('==> Capturing browse FEmusic_home continuation...');
      final rawHomeCont = await client.post(
        'browse',
        {'continuation': parsedHome.continuation},
        queryParams: {
          'ctoken': parsedHome.continuation!,
          'continuation': parsedHome.continuation!,
          'type': 'next',
        },
      );
      final parsedHomeCont = HomeAdapter.parseHomeResponse(rawHomeCont);
      _writeJson(
        outDir,
        'home_continuation.json',
        sanitizeFixture(rawHomeCont),
      );
      stdout.writeln(
        '    home_continuation.json saved (rows=${parsedHomeCont.rows.length}, '
        'nextContinuation=${parsedHomeCont.continuation != null})',
      );
    }

    final seedVideoId =
        requestedSeed ?? _firstTrackVideoId(parsedHome) ?? _defaultSeedVideoId;
    stdout.writeln('==> Using seed videoId: $seedVideoId');

    // 2. Capture Radio initial (RDAMVM<seedVideoId>, params wAEB)
    stdout.writeln('==> Capturing next RDAMVM$seedVideoId...');
    final rawRadioInit = await client.post('next', {
      'videoId': seedVideoId,
      'playlistId': '${RadioAdapter.radioPlaylistPrefix}$seedVideoId',
      'params': RadioAdapter.radioParams,
      'isAudioOnly': true,
    });
    final parsedRadioInit = RadioAdapter.parseRadioResponse(rawRadioInit);
    _writeJson(outDir, 'radio_initial.json', sanitizeFixture(rawRadioInit));
    stdout.writeln(
      '    radio_initial.json saved (tracks=${parsedRadioInit.tracks.length}, '
      'lyricsBrowseId=${parsedRadioInit.lyricsBrowseId}, '
      'continuation=${parsedRadioInit.continuation != null})',
    );

    // 3. Capture Radio continuation
    if (parsedRadioInit.continuation != null) {
      stdout.writeln('==> Capturing next radio continuation...');
      final rawRadioCont = await client.post('next', {
        'continuation': parsedRadioInit.continuation,
        'isAudioOnly': true,
      });
      final parsedRadioCont = RadioAdapter.parseRadioResponse(rawRadioCont);
      _writeJson(
        outDir,
        'radio_continuation.json',
        sanitizeFixture(rawRadioCont),
      );
      stdout.writeln(
        '    radio_continuation.json saved (tracks=${parsedRadioCont.tracks.length}, '
        'nextContinuation=${parsedRadioCont.continuation != null})',
      );
    }

    // 4. Capture player (WEB_REMIX)
    stdout.writeln('==> Capturing player (WEB_REMIX)...');
    final cpn = PlayerAdapter.generateCpn();
    final rawPlayerWeb = await client.post('player', {
      'videoId': seedVideoId,
      'cpn': cpn,
      'contentCheckOk': true,
      'racyCheckOk': true,
      'playbackContext': {
        'contentPlaybackContext': {'html5Preference': 'HTML5_PREF_WANTS'},
      },
    }, identity: ClientIdentities.webRemix);
    final webStatus =
        (rawPlayerWeb['playabilityStatus'] as Map?)?['status']?.toString() ??
        'UNKNOWN';
    if (webStatus == 'OK') {
      _writeJson(outDir, 'player_ok.json', sanitizeFixture(rawPlayerWeb));
      stdout.writeln('    player_ok.json saved from LIVE WEB_REMIX capture');
    } else {
      _writeJson(
        outDir,
        'player_unplayable.json',
        sanitizeFixture(rawPlayerWeb),
      );
      stdout.writeln(
        '    WEB_REMIX player returned status=$webStatus; saved to player_unplayable.json',
      );
    }

    // 5. Capture player LOGIN_REQUIRED (ANDROID_MUSIC anonymous)
    if (!auth.isAuthenticated) {
      stdout.writeln('==> Capturing player LOGIN_REQUIRED (ANDROID_MUSIC)...');
      final rawPlayerAndroid = await client.post('player', {
        'videoId': seedVideoId,
        'cpn': PlayerAdapter.generateCpn(),
        'contentCheckOk': true,
        'racyCheckOk': true,
      }, identity: ClientIdentities.androidMusic);
      final androidStatus =
          (rawPlayerAndroid['playabilityStatus'] as Map?)?['status']
              ?.toString() ??
          'UNKNOWN';
      if (androidStatus == 'LOGIN_REQUIRED') {
        _writeJson(
          outDir,
          'player_login_required.json',
          sanitizeFixture(rawPlayerAndroid),
        );
        stdout.writeln(
          '    player_login_required.json saved from LIVE ANDROID_MUSIC capture',
        );
      } else {
        stdout.writeln('    ANDROID_MUSIC player status=$androidStatus');
      }
    }
  } finally {
    httpClient.close();
  }
}

String? _firstTrackVideoId(HomeFeed feed) {
  for (final row in feed.rows) {
    for (final item in row.items) {
      if (item is FeedTrack) {
        return item.track.videoId;
      }
    }
  }
  return null;
}

void _writeJson(Directory dir, String filename, Object? data) {
  final file = File('${dir.path}${Platform.pathSeparator}$filename');
  const encoder = JsonEncoder.withIndent('  ');
  file.writeAsStringSync('${encoder.convert(data)}\n');
}

const Set<String> _scrubExactKeys = {
  'visitorData',
  'trackingParams',
  'clickTrackingParams',
  'serializedShareEntity',
  'email',
  'accountName',
  'accountPhoto',
  'cookie',
  'cookies',
  'authorization',
  'token',
  'identityToken',
  'sessionIndex',
  'delegatedSessionId',
  'serviceTrackingParams',
  'adSignalsInfo',
  'loggingDirectives',
  'menu',
  'likeButton',
  'accessibility',
};

const Set<String> _scrubQueryParams = {
  'ip',
  'sig',
  'lsig',
  'n',
  'ei',
  'plid',
  'cpn',
  'pot',
  'mh',
  'mm',
  'mn',
  'ms',
  'mv',
  'mvi',
  'pl',
  'rm',
  'sparams',
  'signature',
  's',
};

/// Recursively removes/redacts personal, account, and tracking material from captured JSON.
Object? sanitizeFixture(Object? node) {
  if (node is Map) {
    final out = <String, Object?>{};
    for (final entry in node.entries) {
      final key = entry.key.toString();
      if (_scrubExactKeys.contains(key)) {
        if (key == 'visitorData') {
          out[key] = 'REDACTED_VISITOR_DATA';
        }
        continue;
      }
      final val = entry.value;
      if (val is String &&
          (key == 'url' || key == 'baseUrl') &&
          val.startsWith('http')) {
        out[key] = _sanitizeUrl(val);
      } else {
        out[key] = sanitizeFixture(val);
      }
    }
    return out;
  }
  if (node is List) {
    return node.map(sanitizeFixture).toList();
  }
  return node;
}

String _sanitizeUrl(String rawUrl) {
  final uri = Uri.tryParse(rawUrl);
  if (uri == null || uri.queryParameters.isEmpty) {
    return rawUrl;
  }
  final cleanParams = <String, String>{};
  for (final entry in uri.queryParameters.entries) {
    if (_scrubQueryParams.contains(entry.key.toLowerCase())) {
      cleanParams[entry.key] = 'REDACTED';
    } else {
      cleanParams[entry.key] = entry.value;
    }
  }
  return uri.replace(queryParameters: cleanParams).toString();
}
