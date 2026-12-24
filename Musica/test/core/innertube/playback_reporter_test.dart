import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:ytmusic_client/core/config/app_config.dart';
import 'package:ytmusic_client/core/innertube/auth.dart';
import 'package:ytmusic_client/core/innertube/models/models.dart';
import 'package:ytmusic_client/core/innertube/playback_reporter.dart';
import 'package:ytmusic_client/core/innertube/watchtime_urls.dart';

StreamInfo _makeStreamInfo({
  String cpn = 'AbCdEfGhIjKlMnOp',
  String? playbackUrl = 'https://s.youtube.com/api/stats/playback?cl=1&ver=2',
  String? watchtimeUrl = 'https://s.youtube.com/api/stats/watchtime?cl=1&ver=2',
}) {
  return StreamInfo(
    videoId: 'vid_test_01',
    audioFormats: const [
      AudioFormat(
        itag: 251,
        mime: 'audio/webm; codecs="opus"',
        codec: 'opus',
        bitrate: 140000,
        sampleRate: 48000,
        channels: 2,
        url: 'https://rr1.googlevideo.com/videoplayback?itag=251',
      ),
    ],
    loudness: const LoudnessInfo(trackLoudnessDb: -2.0),
    origin: StreamOrigin.stream,
    resolvedAt: DateTime.utc(2026, 12, 10, 12, 0),
    playbackTracking: PlaybackTrackingInfo(
      cpn: cpn,
      videostatsPlaybackUrl: playbackUrl,
      videostatsWatchtimeUrl: watchtimeUrl,
    ),
  );
}

void main() {
  group('watchtime_urls pure helpers', () {
    test('generateCpn produces valid 16-char URL-safe nonces', () {
      for (var i = 0; i < 20; i++) {
        final cpn = generateCpn();
        expect(cpn.length, 16);
        expect(isValidCpn(cpn), isTrue);
      }
      expect(isValidCpn('short'), isFalse);
      expect(isValidCpn('invalid+slash/=='), isFalse);
    });

    test(
      'rejects malformed, non-HTTPS, and non-Google/YouTube tracking URLs',
      () {
        expect(parseValidTrackingUrl(null), isNull);
        expect(parseValidTrackingUrl(''), isNull);
        expect(
          parseValidTrackingUrl('http://s.youtube.com/api/stats/watchtime'),
          isNull,
        );
        expect(
          parseValidTrackingUrl('https://evil.example.com/api/stats/watchtime'),
          isNull,
        );
        expect(
          parseValidTrackingUrl('https://youtube.com.evil.org/watchtime'),
          isNull,
        );
        expect(
          parseValidTrackingUrl(
            'https://s.youtube.com/api/stats/watchtime?a=1#frag',
          ),
          isNull,
        );

        final ok = parseValidTrackingUrl(
          'https://s.youtube.com/api/stats/watchtime?cl=123',
        );
        expect(ok, isNotNull);
        expect(ok!.host, 's.youtube.com');
      },
    );

    test('builds playback and watchtime URLs with expected parameters', () {
      final tracking = _makeStreamInfo().playbackTracking!;
      final playUri = buildPlaybackPingUrl(
        tracking: tracking,
        videoId: 'vid_test_01',
        clientVersion: '1.20261208.11.00',
      );
      expect(playUri, isNotNull);
      expect(playUri!.queryParameters['cpn'], 'AbCdEfGhIjKlMnOp');
      expect(playUri.queryParameters['docid'], 'vid_test_01');
      expect(playUri.queryParameters['ver'], '2');
      expect(playUri.queryParameters['el'], 'detailpage');

      final wtUri = buildWatchtimePingUrl(
        tracking: tracking,
        videoId: 'vid_test_01',
        segmentStart: const Duration(seconds: 5),
        segmentEnd: const Duration(seconds: 35, milliseconds: 500),
        currentMediaTime: const Duration(seconds: 35, milliseconds: 500),
        realTimeElapsed: const Duration(seconds: 36),
        isFinal: true,
        clientVersion: '1.20261208.11.00',
      );
      expect(wtUri, isNotNull);
      expect(wtUri!.queryParameters['st'], '5');
      expect(wtUri.queryParameters['et'], '35.5');
      expect(wtUri.queryParameters['cmt'], '35.5');
      expect(wtUri.queryParameters['rt'], '36');
      expect(wtUri.queryParameters['final'], '1');
      expect(wtUri.queryParameters['state'], 'paused');
    });
  });

  group('PlaybackReporter', () {
    test('emits ZERO HTTP requests when gate is OFF', () async {
      final requestedUris = <Uri>[];
      final mockHttp = MockClient((req) async {
        requestedUris.add(req.url);
        return http.Response('', 204);
      });

      final reporter = PlaybackReporter(
        httpClient: mockHttp,
        auth: SapisidHashAuth(store: InMemoryCredentialStore()),
        config: AppConfig(),
        isEnabled: () => false,
        pingInterval: const Duration(seconds: 30),
        sleep: (_) async {},
      );

      const track = Track(videoId: 'vid_test_01', title: 'Test');
      await reporter.onTrackStart(track: track, streamInfo: _makeStreamInfo());
      for (var s = 1; s <= 65; s++) {
        await reporter.onPositionTick(Duration(seconds: s), playing: true);
      }
      await reporter.onSeek(
        const Duration(seconds: 65),
        const Duration(seconds: 10),
      );
      await reporter.onPause(const Duration(seconds: 20));
      await reporter.onTrackEnd(const Duration(seconds: 20));

      expect(requestedUris, isEmpty);
      expect(reporter.status.enabled, isFalse);
      expect(reporter.status.emittedCount, 0);
      expect(reporter.status.droppedCount, 0);
    });

    test('schedules start, periodic 30s, seek, and final watchtime pings when gate is ON', () async {
      final requestedUris = <Uri>[];
      final mockHttp = MockClient((req) async {
        requestedUris.add(req.url);
        return http.Response('', 204);
      });

      var now = DateTime.utc(2026, 12, 10, 12, 0, 0);
      final reporter = PlaybackReporter(
        httpClient: mockHttp,
        auth: SapisidHashAuth(store: InMemoryCredentialStore()),
        config: AppConfig(),
        isEnabled: () => true,
        now: () => now,
        pingInterval: const Duration(seconds: 30),
        sleep: (_) async {},
      );

      const track = Track(videoId: 'vid_test_01', title: 'Test');
      await reporter.onTrackStart(track: track, streamInfo: _makeStreamInfo());
      expect(requestedUris, hasLength(1));
      expect(requestedUris.last.path, '/api/stats/playback');

      for (var s = 1; s <= 30; s++) {
        now = now.add(const Duration(seconds: 1));
        await reporter.onPositionTick(Duration(seconds: s), playing: true);
      }
      expect(requestedUris, hasLength(2));
      expect(requestedUris.last.path, '/api/stats/watchtime');
      expect(requestedUris.last.queryParameters['st'], '0');
      expect(requestedUris.last.queryParameters['et'], '30');

      // Advance to 40s then seek to 90s -> flushes 30..40 segment.
      for (var s = 31; s <= 40; s++) {
        now = now.add(const Duration(seconds: 1));
        await reporter.onPositionTick(Duration(seconds: s), playing: true);
      }
      await reporter.onSeek(
        const Duration(seconds: 40),
        const Duration(seconds: 90),
      );
      expect(requestedUris, hasLength(3));
      expect(requestedUris.last.queryParameters['st'], '30');
      expect(requestedUris.last.queryParameters['et'], '40');

      // Advance 90..105 then pause -> flushes final watchtime segment.
      for (var s = 91; s <= 105; s++) {
        now = now.add(const Duration(seconds: 1));
        await reporter.onPositionTick(Duration(seconds: s), playing: true);
      }
      await reporter.onPause(const Duration(seconds: 105));
      expect(requestedUris, hasLength(4));
      expect(requestedUris.last.queryParameters['st'], '90');
      expect(requestedUris.last.queryParameters['et'], '105');
      expect(requestedUris.last.queryParameters['final'], '1');
      expect(reporter.status.emittedCount, 4);
      expect(
        reporter.status.recentBeacons.first.sanitizedUrl,
        contains('cpn=REDACTED'),
      );
    });

    test('retries transient HTTP 500 at most once then drops silently without throwing', () async {
      var calls = 0;
      final mockHttp = MockClient((req) async {
        calls++;
        return http.Response('server error', 500);
      });

      final reporter = PlaybackReporter(
        httpClient: mockHttp,
        auth: SapisidHashAuth(store: InMemoryCredentialStore()),
        config: AppConfig(),
        isEnabled: () => true,
        sleep: (_) async {},
      );

      await reporter.onTrackStart(
        track: const Track(videoId: 'vid_test_01', title: 'Test'),
        streamInfo: _makeStreamInfo(),
      );

      expect(calls, 2); // 1 initial + 1 retry max.
      expect(reporter.status.emittedCount, 0);
      expect(reporter.status.droppedCount, 1);
      expect(reporter.status.errorCount, 1);
      expect(reporter.status.recentBeacons.first.succeeded, isFalse);
      expect(reporter.status.recentBeacons.first.statusCode, 500);
    });
  });
}
