import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:crypto/crypto.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:path/path.dart' as p;
import 'package:ytmusic_client/core/playback/queue_source.dart';
import 'package:ytmusic_client/state/downloads_state.dart';
import 'package:ytmusic_client/core/config/app_config.dart';
import 'package:ytmusic_client/core/config/client_identity.dart';
import 'package:ytmusic_client/core/downloads/download_manager.dart';
import 'package:ytmusic_client/core/downloads/download_models.dart';
import 'package:ytmusic_client/core/innertube/auth.dart';
import 'package:ytmusic_client/core/innertube/innertube_client.dart';
import 'package:ytmusic_client/core/innertube/models/models.dart';
import 'package:ytmusic_client/core/innertube/player_adapter.dart';
import 'package:ytmusic_client/core/storage/app_database.dart';
import 'package:ytmusic_client/core/storage/download_dao.dart';
import 'package:ytmusic_client/core/storage/track_dao.dart';

final class _FakeRangeHttpClient extends http.BaseClient {
  _FakeRangeHttpClient({
    required this.payloadBytes,
    this.m4a = false,
    this.hlsOnly = false,
    this.pauseAfterChunkIndex,
    this.onPausedChunkReached,
  });

  final List<int> payloadBytes;
  final bool m4a;
  final bool hlsOnly;
  int? pauseAfterChunkIndex;
  Completer<void>? onPausedChunkReached;
  Completer<void>? resumeGate;

  final List<String> requestedRanges = [];
  int playerCalls = 0;
  Future<void> Function()? beforePlayer;

  @override
  Future<http.StreamedResponse> send(http.BaseRequest request) async {
    if (request.url.path.endsWith('/player')) {
      playerCalls++;
      await beforePlayer?.call();
      final body = jsonDecode((request as http.Request).body) as Map;
      final vid = body['videoId'] as String;
      final jsonPayload = hlsOnly
          ? {
              'playabilityStatus': {'status': 'OK'},
              'streamingData': {
                'expiresInSeconds': '21600',
                'hlsManifestUrl':
                    'https://manifest.googlevideo.com/api/manifest/hls_variant/id/$vid/index.m3u8',
                'adaptiveFormats': [
                  {
                    'itag': 251,
                    'signatureCipher': 's=cipher&url=https%3A%2F%2Fexample.com',
                    'mimeType': 'audio/webm; codecs="opus"',
                    'bitrate': 142000,
                  },
                ],
              },
            }
          : {
              'playabilityStatus': {'status': 'OK'},
              'playerConfig': {
                'audioConfig': {'loudnessDb': -3.25},
              },
              'streamingData': {
                'expiresInSeconds': '21600',
                'adaptiveFormats': [
                  {
                    'itag': 251,
                    'url':
                        'https://rr1.googlevideo.com/videoplayback?id=$vid&itag=251',
                    'mimeType': m4a
                        ? 'audio/mp4; codecs="mp4a.40.2"'
                        : 'audio/webm; codecs="opus"',
                    'bitrate': 142000,
                    'audioSampleRate': '48000',
                    'audioChannels': 2,
                    'contentLength': '${payloadBytes.length}',
                    'loudnessDb': -3.25,
                  },
                ],
              },
            };
      final encoded = utf8.encode(jsonEncode(jsonPayload));
      return http.StreamedResponse(
        Stream<List<int>>.value(encoded),
        200,
        headers: {'content-type': 'application/json; charset=utf-8'},
      );
    }

    if (request.url.host.endsWith('googlevideo.com')) {
      if (hlsOnly) {
        final hlsBytes = utf8.encode('#EXTM3U\n#EXT-X-VERSION:3\n');
        return http.StreamedResponse(Stream<List<int>>.value(hlsBytes), 200);
      }

      final range = request.headers['Range']!;
      requestedRanges.add(range);

      // PlayerAdapter probe uses 'bytes=0-' or 'bytes=524288-589823'.
      if (range == 'bytes=0-') {
        return http.StreamedResponse(const Stream<List<int>>.empty(), 206);
      }

      final match = RegExp(r'^bytes=(\d+)-(\d+)$').firstMatch(range);
      final start = int.parse(match!.group(1)!);
      final rawEnd = int.parse(match.group(2)!);
      final end = rawEnd >= payloadBytes.length
          ? payloadBytes.length - 1
          : rawEnd;
      final slice = payloadBytes.sublist(start, end + 1);

      final chunkIdx = requestedRanges.length;
      if (pauseAfterChunkIndex != null && chunkIdx == pauseAfterChunkIndex) {
        pauseAfterChunkIndex = null;
        final controller = StreamController<List<int>>();
        controller.add(slice);
        onPausedChunkReached?.complete();
        // Hold stream open until resume/pause cancels subscription cleanly.
        unawaited(
          (resumeGate?.future ??
                  Future<void>.delayed(const Duration(seconds: 1)))
              .then((_) {
                if (!controller.isClosed) controller.close();
              }),
        );
        return http.StreamedResponse(
          controller.stream,
          206,
          headers: {
            'content-range': 'bytes $start-$end/${payloadBytes.length}',
          },
        );
      }

      return http.StreamedResponse(
        Stream<List<int>>.value(slice),
        206,
        headers: {'content-range': 'bytes $start-$end/${payloadBytes.length}'},
      );
    }

    return http.StreamedResponse(const Stream<List<int>>.empty(), 404);
  }
}

void main() {
  group('DownloadManager', () {
    late Directory tempDir;
    late AppDatabase db;
    late DownloadDao downloadDao;
    late TrackDao trackDao;

    setUp(() async {
      tempDir = await Directory.systemTemp.createTemp('ytm_dlmgr_test_');
      db = await AppDatabase.openInMemory(
        deviceId: '01900000000070008000abcdef012345',
      );
      downloadDao = DownloadDao(db);
      trackDao = TrackDao(db);
    });

    tearDown(() async {
      await db.close();
      if (await tempDir.exists()) {
        await tempDir.delete(recursive: true);
      }
    });

    test(
      'profile-scoped downloads isolate progress, offline reads and clear all',
      () async {
        final a = DownloadDao(db, profileScope: 'yt1');
        final b = DownloadDao(db, profileScope: 'yt2');
        final c = DownloadDao(db, profileScope: 'yt3');
        for (final dao in [a, b]) {
          await dao.upsert(
            DownloadItem(
              videoId: 'same',
              deviceId: db.deviceId,
              title: 'Same song',
              status: DownloadStatus.completed,
              createdAtMs: 1,
              updatedAtMs: 2,
              totalBytes: 42,
            ),
          );
        }
        await a.upsert(
          DownloadItem(
            videoId: 'legacy:track:old',
            deviceId: db.deviceId,
            title: 'Unsupported legacy entry',
            status: DownloadStatus.completed,
            createdAtMs: 1,
            updatedAtMs: 2,
            totalBytes: 500,
          ),
        );
        expect(await a.findCompletedByVideoId('legacy:track:old'), isNull);
        await b.updateStatus('same', status: DownloadStatus.failed);
        expect(await a.findCompletedByVideoId('same'), isNotNull);
        expect(await b.findCompletedByVideoId('same'), isNull);
        expect(await c.listAll(), isEmpty);
        expect(await downloadDao.listAll(), isEmpty);
        expect(await c.deleteAll(), 0);
        expect(await b.deleteAll(), 1);
        expect(await a.totalCompletedBytes(), 42);
        expect((await a.listAll()).single.deviceId, a.deviceId);
        expect(await a.deleteAll(), 1);
        expect(await a.listAll(), isEmpty);
      },
    );

    PlayerAdapter makeAdapter(_FakeRangeHttpClient httpClient) {
      final credStore = InMemoryCredentialStore();
      final client = InnerTubeClient(
        httpClient: httpClient,
        config: AppConfig(
          playerIdentities: const [ClientIdentities.visionOs],
          verifyStreamReachability: false,
          bootstrapVisitorData: false,
        ),
        auth: SapisidHashAuth(store: credStore),
        credentialStore: credStore,
      );
      return PlayerAdapter(client);
    }

    test('Playlist batch limits concurrent downloads to two and supports pause, resume, skip and cancel', () async {
      final http = _FakeRangeHttpClient(
        payloadBytes: List.filled(1024, 1),
        m4a: true,
      );
      var active = 0, peak = 0, calls = 0;
      final gate = Completer<void>();
      final ready = Completer<void>();
      http.beforePlayer = () async {
        calls++;
        active++;
        if (active > peak) peak = active;
        if (active == 2 && !ready.isCompleted) ready.complete();
        await gate.future;
        active--;
      };
      final manager = DownloadManager(
        downloadDao: downloadDao,
        trackDao: trackDao,
        playerAdapter: makeAdapter(http),
        httpClient: http,
        downloadsDirectory: tempDir.path,
        maxConcurrent: 5,
      );
      final state = DownloadsState()
        ..attachManager(downloadDao: downloadDao, manager: manager);
      addTearDown(manager.dispose);
      addTearDown(state.dispose);
      final songs = [
        for (var i = 0; i < 5; i++)
          Track(videoId: 'batchTrack$i', title: 'Song $i'),
      ];
      state.downloadTracks([...songs, songs.first]);
      await ready.future;
      expect(state.batchTotal, 5);
      expect(calls, 2);
      await state.pauseBatch();
      gate.complete();
      await manager.waitForIdle();
      expect(calls, 2);
      state.resumeBatch();
      while (state.batchBusy) {
        await Future<void>.delayed(const Duration(milliseconds: 15));
      }
      expect(peak, 2);
      expect(state.batchDone, 5);
      expect(state.batchFailed, 0);
      final completedCalls = calls;
      state.downloadTracks(songs);
      while (state.batchBusy) {
        await Future<void>.delayed(const Duration(milliseconds: 15));
      }
      expect(state.batchSkipped, 5);
      expect(calls, completedCalls);
      state.downloadTracks([
        const Track(videoId: 'cancelTrack', title: 'Cancel'),
      ]);
      await state.cancelBatch();
      expect(state.batchTotal, 0);
      expect(state.batchBusy, isFalse);
    });

    test('downloads bounded Range chunks, verifies sha256, and atomically renames .part -> final', () async {
      final bytes = List<int>.generate(3500, (i) => (i * 31) % 256);
      final fakeHttp = _FakeRangeHttpClient(payloadBytes: bytes);
      final mgr = DownloadManager(
        downloadDao: downloadDao,
        trackDao: trackDao,
        playerAdapter: makeAdapter(fakeHttp),
        httpClient: fakeHttp,
        downloadsDirectory: tempDir.path,
        chunkSizeBytes: 1024,
      );
      addTearDown(mgr.dispose);

      final track = const Track(
        videoId: 'v_chunk_1',
        title: 'Chunked Song',
        artists: [ArtistRef(name: 'Test Artist')],
        duration: Duration(minutes: 3),
      );
      await mgr.enqueue(track);
      await mgr.waitForIdle();

      expect(fakeHttp.requestedRanges, [
        'bytes=0-1023',
        'bytes=1024-2047',
        'bytes=2048-3071',
        'bytes=3072-3499',
      ]);

      final saved = await downloadDao.findCompletedByVideoId('v_chunk_1');
      expect(saved, isNotNull);
      expect(saved!.downloadedBytes, 3500);
      expect(saved.totalBytes, 3500);
      expect(saved.loudnessDb, closeTo(-3.25, 1e-6));
      expect(saved.sha256, sha256.convert(bytes).toString());

      final finalFile = File(saved.filePath!);
      expect(await finalFile.exists(), isTrue);
      expect(await finalFile.readAsBytes(), bytes);
      expect(await File('${saved.filePath!}.part').exists(), isFalse);
      expect(
        (await trackDao.findByVideoId('v_chunk_1'))?.loudnessDb,
        closeTo(-3.25, 1e-6),
      );

      // Delete removes both local audio file and DB row cleanly.
      await mgr.delete('v_chunk_1');
      expect(await finalFile.exists(), isFalse);
      expect(await downloadDao.findByVideoId('v_chunk_1'), isNull);
    });

    test('pause preserves .part file and resume continues from existing .part byte offset', () async {
      final bytes = List<int>.generate(4096, (i) => (i * 17) % 256);
      final firstChunkDone = Completer<void>();
      final fakeHttp = _FakeRangeHttpClient(
        payloadBytes: bytes,
        pauseAfterChunkIndex:
            2, // Pause mid-stream after second 1024B chunk (2048B written).
        onPausedChunkReached: firstChunkDone,
      );

      final mgr = DownloadManager(
        downloadDao: downloadDao,
        trackDao: trackDao,
        playerAdapter: makeAdapter(fakeHttp),
        httpClient: fakeHttp,
        downloadsDirectory: tempDir.path,
        chunkSizeBytes: 1024,
      );
      addTearDown(mgr.dispose);

      await mgr.enqueue(
        const Track(videoId: 'v_resume_1', title: 'Resumable Song'),
      );
      await firstChunkDone.future;
      await Future<void>.delayed(const Duration(milliseconds: 20));
      await mgr.pause('v_resume_1');
      await mgr.waitForIdle();

      final pausedRow = await downloadDao.findByVideoId('v_resume_1');
      expect(pausedRow!.status, DownloadStatus.paused);
      expect(pausedRow.downloadedBytes, 2048);

      final partPath = p.join(tempDir.path, 'v_resume_1.webm.part');
      expect(await File(partPath).length(), 2048);

      // Resume -> must start from bytes=2048-3071 (NOT bytes=0-1023!)
      fakeHttp.requestedRanges.clear();
      await mgr.resume('v_resume_1');
      await mgr.waitForIdle();

      expect(fakeHttp.requestedRanges, ['bytes=2048-3071', 'bytes=3072-4095']);

      final doneRow = await downloadDao.findCompletedByVideoId('v_resume_1');
      expect(doneRow, isNotNull);
      expect(await File(doneRow!.filePath!).readAsBytes(), bytes);
      expect(await File(partPath).exists(), isFalse);
    });

    test('cancel cleans up .part file and marks canceled', () async {
      final bytes = List<int>.generate(4096, (i) => i % 256);
      final chunkReached = Completer<void>();
      final fakeHttp = _FakeRangeHttpClient(
        payloadBytes: bytes,
        pauseAfterChunkIndex: 1,
        onPausedChunkReached: chunkReached,
      );

      final mgr = DownloadManager(
        downloadDao: downloadDao,
        trackDao: trackDao,
        playerAdapter: makeAdapter(fakeHttp),
        httpClient: fakeHttp,
        downloadsDirectory: tempDir.path,
        chunkSizeBytes: 1024,
      );
      addTearDown(mgr.dispose);

      await mgr.enqueue(const Track(videoId: 'v_cancel_1', title: 'Cancel Me'));
      await chunkReached.future;
      await Future<void>.delayed(const Duration(milliseconds: 20));
      await mgr.cancel('v_cancel_1');
      await mgr.waitForIdle();

      final row = await downloadDao.findByVideoId('v_cancel_1');
      expect(row!.status, DownloadStatus.canceled);
      expect(row.downloadedBytes, 0);
      expect(row.filePath, isNull);
      expect(
        await File(p.join(tempDir.path, 'v_cancel_1.webm.part')).exists(),
        isFalse,
      );
    });

    test(
      'rejects HLS-only streams cleanly and never saves .m3u8 text',
      () async {
        final fakeHttp = _FakeRangeHttpClient(
          payloadBytes: const [],
          hlsOnly: true,
        );

        final mgr = DownloadManager(
          downloadDao: downloadDao,
          trackDao: trackDao,
          playerAdapter: makeAdapter(fakeHttp),
          httpClient: fakeHttp,
          downloadsDirectory: tempDir.path,
        );
        addTearDown(mgr.dispose);

        await mgr.enqueue(
          const Track(videoId: 'v_hls_only', title: 'HLS Only'),
        );
        await mgr.waitForIdle();

        final row = await downloadDao.findByVideoId('v_hls_only');
        expect(row!.status, DownloadStatus.failed);
        expect(row.errorMessage, contains('HLS'));
        expect(await tempDir.list().toList(), isEmpty);
      },
    );

    test('downloads companion direct MP4 video alongside audio, exposes it offline via QueueSource, and deletes both on delete()', () async {
      final audioBytes = List<int>.generate(2500, (i) => (i * 11) % 256);
      final videoBytes = List<int>.generate(3200, (i) => (i * 29 + 7) % 256);
      final httpClient = _CompanionVideoTestHttpClient(
        audioBytes: audioBytes,
        videoBytesById: {'v_with_mp4': videoBytes},
      );
      final adapter = _makeVideoAdapter(httpClient);
      final mgr = DownloadManager(
        downloadDao: downloadDao,
        trackDao: trackDao,
        playerAdapter: adapter,
        httpClient: httpClient,
        downloadsDirectory: tempDir.path,
        chunkSizeBytes: 1024,
      );
      addTearDown(mgr.dispose);

      await mgr.enqueue(
        const Track(
          videoId: 'v_with_mp4',
          title: 'Track With Official Video',
          artists: [ArtistRef(name: 'Artist')],
          duration: Duration(minutes: 3),
        ),
      );
      await mgr.waitForIdle();

      final saved = await downloadDao.findCompletedByVideoId('v_with_mp4');
      expect(saved, isNotNull);
      expect(saved!.status, DownloadStatus.completed);
      expect(saved.sha256, sha256.convert(audioBytes).toString());
      expect(saved.totalBytes, audioBytes.length + videoBytes.length);
      expect(saved.downloadedBytes, audioBytes.length + videoBytes.length);

      final audioFile = File(saved.filePath!);
      final videoPath = p.join(tempDir.path, 'v_with_mp4.video.mp4');
      final videoFile = File(videoPath);
      expect(await audioFile.exists(), isTrue);
      expect(await audioFile.readAsBytes(), audioBytes);
      expect(await videoFile.exists(), isTrue);
      expect(await videoFile.readAsBytes(), videoBytes);
      expect(await File('$videoPath.part').exists(), isFalse);

      // QueueSource serves both offline audio and offline companion video with ZERO network calls.
      final offlineSource = QueueSource(
        playerAdapter: adapter,
        downloadDao: downloadDao,
      );
      final callsBeforeOffline = httpClient.playerCalls;
      final resolved = await offlineSource.resolveForPlay(saved.toTrack());
      expect(httpClient.playerCalls, callsBeforeOffline);
      expect(resolved.origin, StreamOrigin.download);
      expect(resolved.hasVideo, isTrue);
      expect(resolved.videoStreamUrl, Uri.file(videoPath).toString());
      expect(resolved.videoHttpHeaders, isEmpty);

      // Deleting the download removes BOTH the audio file and the companion video file.
      await mgr.delete('v_with_mp4');
      expect(await audioFile.exists(), isFalse);
      expect(await videoFile.exists(), isFalse);
      expect(await downloadDao.findByVideoId('v_with_mp4'), isNull);
    });

    test('falls back to downloading HLS MPEG-TS companion video when direct video formats are absent', () async {
      final audioBytes = List<int>.generate(2048, (i) => (i * 5) % 256);
      final seg1 = List<int>.generate(512, (i) => 0x47 ^ (i & 0xff));
      final seg2 = List<int>.generate(768, (i) => 0x19 ^ (i & 0xff));
      final httpClient = _CompanionVideoTestHttpClient(
        audioBytes: audioBytes,
        hlsSegmentsById: {
          'v_with_hls': [seg1, seg2],
        },
      );
      final mgr = DownloadManager(
        downloadDao: downloadDao,
        trackDao: trackDao,
        playerAdapter: _makeVideoAdapter(httpClient),
        httpClient: httpClient,
        downloadsDirectory: tempDir.path,
        chunkSizeBytes: 1024,
      );
      addTearDown(mgr.dispose);

      await mgr.enqueue(
        const Track(videoId: 'v_with_hls', title: 'HLS Video Track'),
      );
      await mgr.waitForIdle();

      final saved = await downloadDao.findCompletedByVideoId('v_with_hls');
      expect(saved, isNotNull);
      expect(saved!.status, DownloadStatus.completed);
      final tsFile = File(p.join(tempDir.path, 'v_with_hls.video.ts'));
      expect(await tsFile.exists(), isTrue);
      expect(await tsFile.readAsBytes(), [...seg1, ...seg2]);
      expect(saved.totalBytes, audioBytes.length + seg1.length + seg2.length);
    });

    test('skips square 1:1 cover-art videos and ATV tracks without pairedVideoId, but downloads paired official video for ATV tracks', () async {
      final audioBytes = List<int>.generate(1500, (i) => (i * 3) % 256);
      final pairedVideoBytes = List<int>.generate(2200, (i) => (i * 19) % 256);
      final httpClient = _CompanionVideoTestHttpClient(
        audioBytes: audioBytes,
        videoBytesById: {
          'v_square': List<int>.filled(1000, 1),
          'v_atv_only': List<int>.filled(1000, 2),
          'v_official_mv': pairedVideoBytes,
        },
        squareVideoIds: {'v_square'},
      );
      final mgr = DownloadManager(
        downloadDao: downloadDao,
        trackDao: trackDao,
        playerAdapter: _makeVideoAdapter(httpClient),
        httpClient: httpClient,
        downloadsDirectory: tempDir.path,
        chunkSizeBytes: 1024,
      );
      addTearDown(mgr.dispose);

      // 1. Square 720x720 art-track video must NOT be downloaded.
      await mgr.enqueue(
        const Track(videoId: 'v_square', title: 'Square Cover Track'),
      );
      // 2. Explicit MUSIC_VIDEO_TYPE_ATV without pairedVideoId must NOT download video.
      await mgr.enqueue(
        const Track(
          videoId: 'v_atv_only',
          title: 'Audio-Only ATV Track',
          videoType: 'MUSIC_VIDEO_TYPE_ATV',
        ),
      );
      // 3. ATV track WITH pairedVideoId MUST download the paired official video under the audio track stem.
      await mgr.enqueue(
        const Track(
          videoId: 'v_atv_paired',
          title: 'ATV Track With Official MV',
          videoType: 'MUSIC_VIDEO_TYPE_ATV',
          pairedVideoId: 'v_official_mv',
        ),
      );
      await mgr.waitForIdle();

      for (final ext in kCompanionVideoExtensions) {
        expect(
          await File(p.join(tempDir.path, 'v_square.video$ext')).exists(),
          isFalse,
        );
        expect(
          await File(p.join(tempDir.path, 'v_atv_only.video$ext')).exists(),
          isFalse,
        );
      }

      final pairedVideoFile = File(
        p.join(tempDir.path, 'v_atv_paired.video.mp4'),
      );
      expect(await pairedVideoFile.exists(), isTrue);
      expect(await pairedVideoFile.readAsBytes(), pairedVideoBytes);
    });

    test('completes audio download cleanly when companion video fails with HTTP 500', () async {
      final audioBytes = List<int>.generate(1800, (i) => (i * 13) % 256);
      final httpClient = _CompanionVideoTestHttpClient(
        audioBytes: audioBytes,
        videoBytesById: {'v_broken_vid': List<int>.filled(2000, 9)},
        failingVideoIds: {'v_broken_vid'},
      );
      final mgr = DownloadManager(
        downloadDao: downloadDao,
        trackDao: trackDao,
        playerAdapter: _makeVideoAdapter(httpClient),
        httpClient: httpClient,
        downloadsDirectory: tempDir.path,
        chunkSizeBytes: 1024,
      );
      addTearDown(mgr.dispose);

      await mgr.enqueue(
        const Track(videoId: 'v_broken_vid', title: 'Audio Still Succeeds'),
      );
      await mgr.waitForIdle();

      final saved = await downloadDao.findCompletedByVideoId('v_broken_vid');
      expect(saved, isNotNull);
      expect(saved!.status, DownloadStatus.completed);
      expect(saved.sha256, sha256.convert(audioBytes).toString());
      expect(saved.totalBytes, audioBytes.length);
      expect(await File(saved.filePath!).readAsBytes(), audioBytes);
      for (final ext in kCompanionVideoExtensions) {
        expect(
          await File(p.join(tempDir.path, 'v_broken_vid.video$ext')).exists(),
          isFalse,
        );
        expect(
          await File(p.join(tempDir.path, 'v_broken_vid.video$ext.part'))
              .exists(),
          isFalse,
        );
      }
    });
  });
}

PlayerAdapter _makeVideoAdapter(http.Client httpClient) {
  final credStore = InMemoryCredentialStore();
  final client = InnerTubeClient(
    httpClient: httpClient,
    config: AppConfig(
      playerIdentities: const [ClientIdentities.visionOs],
      verifyStreamReachability: true,
      bootstrapVisitorData: false,
    ),
    auth: SapisidHashAuth(store: credStore),
    credentialStore: credStore,
  );
  return PlayerAdapter(client);
}

final class _CompanionVideoTestHttpClient extends http.BaseClient {
  _CompanionVideoTestHttpClient({
    required this.audioBytes,
    this.videoBytesById = const {},
    this.hlsSegmentsById = const {},
    this.squareVideoIds = const {},
    this.failingVideoIds = const {},
  });

  final List<int> audioBytes;
  final Map<String, List<int>> videoBytesById;
  final Map<String, List<List<int>>> hlsSegmentsById;
  final Set<String> squareVideoIds;
  final Set<String> failingVideoIds;
  int playerCalls = 0;

  @override
  Future<http.StreamedResponse> send(http.BaseRequest request) async {
    if (request.url.path.endsWith('/player')) {
      playerCalls++;
      final body = jsonDecode((request as http.Request).body) as Map;
      final vid = body['videoId'] as String;
      final adaptiveFormats = <Map<String, dynamic>>[
        {
          'itag': 251,
          'url': 'https://rr1.googlevideo.com/audio?id=$vid&itag=251',
          'mimeType': 'audio/webm; codecs="opus"',
          'bitrate': 142000,
          'audioSampleRate': '48000',
          'audioChannels': 2,
          'contentLength': '${audioBytes.length}',
          'loudnessDb': -2.0,
        },
      ];
      final videoBytes = videoBytesById[vid];
      if (videoBytes != null) {
        final isSquare = squareVideoIds.contains(vid);
        adaptiveFormats.add({
          'itag': 136,
          'url': 'https://rr1.googlevideo.com/video?id=$vid&itag=136',
          'mimeType': 'video/mp4; codecs="avc1.4d401f"',
          'bitrate': 1200000,
          'width': isSquare ? 720 : 1280,
          'height': 720,
          'contentLength': '${videoBytes.length}',
        });
      }
      final streamingData = <String, dynamic>{
        'expiresInSeconds': '21600',
        'adaptiveFormats': adaptiveFormats,
      };
      if (hlsSegmentsById.containsKey(vid)) {
        streamingData['hlsManifestUrl'] =
            'https://manifest.googlevideo.com/master/$vid.m3u8';
      }
      final encoded = utf8.encode(
        jsonEncode({
          'playabilityStatus': {'status': 'OK'},
          'streamingData': streamingData,
        }),
      );
      return http.StreamedResponse(
        Stream<List<int>>.value(encoded),
        200,
        headers: {'content-type': 'application/json; charset=utf-8'},
      );
    }

    if (request.url.host == 'manifest.googlevideo.com') {
      final path = request.url.path;
      if (path.startsWith('/master/')) {
        final vid = path.substring('/master/'.length).replaceAll('.m3u8', '');
        final master =
            '#EXTM3U\n'
            '#EXT-X-STREAM-INF:BANDWIDTH=1800000,CODECS="avc1.4D401F,mp4a.40.2",RESOLUTION=1280x720\n'
            'https://manifest.googlevideo.com/variant/$vid.m3u8\n';
        return http.StreamedResponse(
          Stream<List<int>>.value(utf8.encode(master)),
          200,
        );
      }
      if (path.startsWith('/variant/')) {
        final vid = path.substring('/variant/'.length).replaceAll('.m3u8', '');
        final segs = hlsSegmentsById[vid] ?? const [];
        final buf = StringBuffer('#EXTM3U\n#EXT-X-TARGETDURATION:5\n');
        for (var i = 0; i < segs.length; i++) {
          buf.writeln('#EXTINF:5.0,');
          buf.writeln('https://manifest.googlevideo.com/seg/$vid/$i.ts');
        }
        buf.writeln('#EXT-X-ENDLIST\n');
        return http.StreamedResponse(
          Stream<List<int>>.value(utf8.encode(buf.toString())),
          200,
        );
      }
      if (path.startsWith('/seg/')) {
        final parts = path.split('/');
        final vid = parts[2];
        final idx = int.parse(parts[3].replaceAll('.ts', ''));
        final seg = hlsSegmentsById[vid]![idx];
        return http.StreamedResponse(Stream<List<int>>.value(seg), 200);
      }
    }

    if (request.url.host == 'rr1.googlevideo.com') {
      final vid = request.url.queryParameters['id'] ?? '';
      final isVideo = request.url.path == '/video';
      if (isVideo && failingVideoIds.contains(vid)) {
        return http.StreamedResponse(const Stream<List<int>>.empty(), 500);
      }
      final data = isVideo ? videoBytesById[vid]! : audioBytes;
      final range = request.headers['Range'] ?? 'bytes=0-${data.length - 1}';
      if (range == 'bytes=0-') {
        return http.StreamedResponse(const Stream<List<int>>.empty(), 206);
      }
      final match = RegExp(r'^bytes=(\d+)-(\d+)$').firstMatch(range);
      final start = int.parse(match!.group(1)!);
      final rawEnd = int.parse(match.group(2)!);
      final end = rawEnd >= data.length ? data.length - 1 : rawEnd;
      final slice = data.sublist(start, end + 1);
      return http.StreamedResponse(
        Stream<List<int>>.value(slice),
        206,
        headers: {'content-range': 'bytes $start-$end/${data.length}'},
      );
    }

    return http.StreamedResponse(const Stream<List<int>>.empty(), 404);
  }
}
