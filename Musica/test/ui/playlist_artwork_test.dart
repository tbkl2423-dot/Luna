import 'dart:async';
import 'dart:convert';
import 'dart:io';
import 'dart:ui' as ui;

import 'package:flutter/foundation.dart';
import 'package:flutter/services.dart';
import 'package:image/image.dart' as img;
import 'package:ytmusic_client/state/playlist_cover_store.dart';
import 'package:ytmusic_client/ui/theme/sona_icons.dart';
import 'package:ytmusic_client/ui/widgets/file_drop_zone.dart';
import 'package:ytmusic_client/ui/widgets/motion/notice_stack.dart';
import 'package:ytmusic_client/ui/widgets/playlist_editor.dart';

import 'package:material_ui/material_ui.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:ytmusic_client/ui/i18n/app_strings.dart';
import 'package:ytmusic_client/ui/widgets/beat_indicator.dart';
import 'package:ytmusic_client/ui/widgets/motion/playlist_save_button.dart';
import 'package:ytmusic_client/ui/widgets/track_artwork.dart';

void main() {
  test(
    'Imported covers survive moving the source and stay profile-local',
    () async {
      final dir = await Directory.systemTemp.createTemp('sona_cover_test');
      addTearDown(() => dir.delete(recursive: true));
      final file = File.fromUri(dir.uri.resolve('source.png'));
      await file.writeAsBytes(img.encodePng(img.Image(width: 16, height: 12)));
      final first = PlaylistCoverStore('first', 'playlist', root: dir.path);
      final second = PlaylistCoverStore('second', 'playlist', root: dir.path);
      final uri = await first.importFile(file.uri.toString());
      await file.delete();
      await second.discard(uri);
      final copy = File.fromUri(Uri.parse(uri));
      expect(img.decodeJpg(await copy.readAsBytes())!.width, 12);
      await first.discard(uri);
      expect(await copy.exists(), isFalse);
    },
  );

  test('PlaylistCoverStore preserves animated multi-frame GIF covers losslessly and rejects invalid GIFs', () async {
    final dir = await Directory.systemTemp.createTemp('sona_gif_cover_test');
    addTearDown(() => dir.delete(recursive: true));

    final anim = img.Image(width: 8, height: 8);
    img.fill(anim, color: img.ColorRgb8(255, 0, 0));
    final frame2 = img.Image(width: 8, height: 8);
    img.fill(frame2, color: img.ColorRgb8(0, 255, 0));
    anim.addFrame(frame2);

    final gifBytes = img.encodeGif(anim);
    final gifFile = File.fromUri(dir.uri.resolve('loop.gif'));
    await gifFile.writeAsBytes(gifBytes);

    final store = PlaylistCoverStore('acct', 'pl_gif', root: dir.path);
    final savedUri = await store.importFile(gifFile.uri.toString());
    expect(savedUri.endsWith('.gif'), isTrue);

    await gifFile.delete();
    final savedFile = File.fromUri(Uri.parse(savedUri));
    final savedBytes = await savedFile.readAsBytes();
    expect(savedBytes, equals(gifBytes));
    final decoded = img.decodeGif(savedBytes);
    expect(decoded, isNotNull);
    expect(decoded!.numFrames, greaterThanOrEqualTo(2));

    // Corrupt GIF header must be rejected.
    final corrupt = File.fromUri(dir.uri.resolve('broken.gif'));
    await corrupt.writeAsBytes(const [0x47, 0x49, 0x46, 0x38, 0x39, 0x61, 0]);
    await expectLater(
      () => store.importFile(corrupt.uri.toString()),
      throwsA(isA<FormatException>()),
    );
  });

  testWidgets(
    'Edit playlist dialog exposes Privacy selector, Copy link bar, and native GIF drag-and-drop',
    (tester) async {
      tester.view.physicalSize = const Size(1440, 900);
      tester.view.devicePixelRatio = 1.0;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);

      final dir = Directory.systemTemp.createTempSync('sona_drop_ui_test');
      addTearDown(() => dir.deleteSync(recursive: true));
      final anim = img.Image(width: 4, height: 4);
      img.fill(anim, color: img.ColorRgb8(120, 200, 90));
      final gifFile = File.fromUri(dir.uri.resolve('cover.gif'));
      gifFile.writeAsBytesSync(img.encodeGif(anim));

      String? copiedText;
      tester.binding.defaultBinaryMessenger.setMockMethodCallHandler(
        SystemChannels.platform,
        (call) async {
          if (call.method == 'Clipboard.setData') {
            copiedText = (call.arguments as Map)['text'] as String?;
          }
          return null;
        },
      );
      addTearDown(
        () => tester.binding.defaultBinaryMessenger.setMockMethodCallHandler(
          SystemChannels.platform,
          null,
        ),
      );

      final toasts = AppToastController();
      addTearDown(toasts.dispose);
      PlaylistEdit? result;
      const url = 'https://music.youtube.com/playlist?list=PL_DEMO_123';

      await tester.pumpWidget(
        MaterialApp(
          home: AppToastHost(
            controller: toasts,
            child: Scaffold(
              body: Builder(
                builder: (context) => TextButton(
                  onPressed: () async {
                    result = await showPlaylistEditor(
                      context,
                      AppStrings.en,
                      title: 'Late Night',
                      description: 'Vibes',
                      showPrivacy: true,
                      initialPrivacy: 'UNLISTED',
                      playlistUrl: url,
                    );
                  },
                  child: const Text('Open Edit'),
                ),
              ),
            ),
          ),
        ),
      );

      await tester.tap(find.text('Open Edit'));
      await tester.pumpAndSettle();

      // Privacy selector and Playlist link bar are present in Edit Playlist.
      expect(find.byKey(const Key('playlist-edit-privacy')), findsOneWidget);
      expect(find.text(AppStrings.en.privacyPrivate), findsOneWidget);
      expect(find.text(AppStrings.en.privacyUnlisted), findsOneWidget);
      expect(find.text(AppStrings.en.privacyPublic), findsOneWidget);
      expect(find.byKey(const Key('playlist-link-box')), findsOneWidget);
      expect(find.text(url), findsOneWidget);

      // Copy link button copies URL to clipboard and shows Copied confirmation.
      await tester.tap(find.byKey(const ValueKey('playlist-copy-link')));
      await tester.pump();
      expect(copiedText, url);
      expect(find.text(AppStrings.en.copiedAction), findsOneWidget);

      // Change privacy to Public.
      await tester.tap(find.text(AppStrings.en.privacyPublic));
      await tester.pumpAndSettle();

      // Simulate native Windows OS drag-over & drop of a GIF onto the dialog.
      final dropCenter = tester.getCenter(
        find.byKey(const Key('playlist-cover-drop-surface')),
      );
      NativeFileDropDispatcher.debugDispatchDragEnter(dropCenter, [
        gifFile.path,
      ]);
      await tester.pump();
      expect(find.text(AppStrings.en.dropCoverHint), findsOneWidget);

      await tester.runAsync(() async {
        NativeFileDropDispatcher.debugDispatchDrop(dropCenter, [gifFile.path]);
        await Future<void>.delayed(const Duration(milliseconds: 60));
      });
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 200));
      expect(find.text(AppStrings.en.dropCoverHint), findsNothing);

      // Save and verify returned edit carries Public privacy + dropped GIF cover.
      await tester.tap(find.byKey(const ValueKey('playlist-edit-submit')));
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 300));

      expect(result, isNotNull);
      expect(result!.privacy, 'PUBLIC');
      expect(result!.privacyChanged, isTrue);
      expect(result!.cover, gifFile.uri.toString());

      // Dismiss active toast cleanly before test teardown.
      toasts.dismissAll();
      await tester.pump();
    },
  );

  testWidgets(
    'Create playlist accepts window-wide drops including JFIF files and browser data:image URIs',
    (tester) async {
      tester.view.physicalSize = const Size(1440, 900);
      tester.view.devicePixelRatio = 1.0;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);

      final dir = Directory.systemTemp.createTempSync('sona_create_drop_test');
      addTearDown(() => dir.deleteSync(recursive: true));
      final pngBytes = img.encodePng(img.Image(width: 6, height: 6));
      final dataUri = 'data:image/png;base64,${base64Encode(pngBytes)}';
      final jfifFile = File.fromUri(dir.uri.resolve('photo.jfif'));
      jfifFile.writeAsBytesSync(img.encodeJpg(img.Image(width: 6, height: 6)));

      expect(isSupportedCoverFilePath(jfifFile.path), isTrue);
      expect(isSupportedCoverDropCandidate(dataUri), isTrue);

      final toasts = AppToastController();
      addTearDown(toasts.dispose);
      PlaylistEdit? result;

      await tester.pumpWidget(
        MaterialApp(
          home: AppToastHost(
            controller: toasts,
            child: Scaffold(
              body: Builder(
                builder: (context) => TextButton(
                  onPressed: () async {
                    result = await showPlaylistEditor(
                      context,
                      AppStrings.en,
                      youtubeCreate: true,
                    );
                  },
                  child: const Text('Open Create'),
                ),
              ),
            ),
          ),
        ),
      );

      await tester.tap(find.text('Open Create'));
      await tester.pumpAndSettle();

      // Drop near the outer corner of the window (outside the small cover box):
      // modal acceptWindowDrop must still accept it cleanly.
      const cornerPoint = Offset(12, 12);
      NativeFileDropDispatcher.debugDispatchDragEnter(cornerPoint, [dataUri]);
      await tester.pump();
      expect(find.text(AppStrings.en.dropCoverHint), findsOneWidget);

      await tester.runAsync(() async {
        NativeFileDropDispatcher.debugDispatchDrop(cornerPoint, [dataUri]);
        await Future<void>.delayed(const Duration(milliseconds: 80));
      });
      await tester.pumpAndSettle();
      expect(find.text(AppStrings.en.dropCoverHint), findsNothing);

      // Now replace with a .jfif dropped onto the dialog and submit.
      await tester.runAsync(() async {
        NativeFileDropDispatcher.debugDispatchDrop(cornerPoint, [
          jfifFile.path,
        ]);
        await Future<void>.delayed(const Duration(milliseconds: 60));
      });
      await tester.pumpAndSettle();

      await tester.enterText(
        find.byKey(const ValueKey('playlist-edit-title')),
        'Dropped Cover List',
      );
      await tester.pump();
      await tester.tap(find.byKey(const ValueKey('playlist-edit-submit')));
      await tester.pumpAndSettle();

      expect(result, isNotNull);
      expect(result!.name, 'Dropped Cover List');
      expect(result!.cover, jfifFile.uri.toString());
      toasts.dismissAll();
      await tester.pump();
    },
  );
  testWidgets('Cover selection appears for new and existing playlists', (
    tester,
  ) async {
    for (final title in [null, 'Example']) {
      await tester.pumpWidget(
        MaterialApp(
          home: Builder(
            builder: (context) => TextButton(
              onPressed: () => showPlaylistEditor(
                context,
                AppStrings.ofCode('en'),
                title: title,
                youtubeCreate: title == null,
              ),
              child: const Text('Open'),
            ),
          ),
        ),
      );
      await tester.tap(find.text('Open'));
      await tester.pumpAndSettle();
      expect(find.byKey(const Key('playlist-cover-pick')), findsOneWidget);
      expect(tester.takeException(), isNull);
      Navigator.pop(tester.element(find.byType(AlertDialog)));
      await tester.pumpAndSettle();
    }
  });
  Widget button(
    Future<bool> Function() save, {
    String id = 'A',
    bool reduced = false,
  }) => MaterialApp(
    home: MediaQuery(
      data: MediaQueryData(disableAnimations: reduced),
      child: Material(
        child: Center(
          child: PlaylistSaveButton(
            key: ValueKey(id),
            strings: AppStrings.ofCode('en'),
            accent: Colors.cyanAccent,
            onSave: save,
          ),
        ),
      ),
    ),
  );

  testWidgets('Save animates once after success and rejects duplicate taps', (
    tester,
  ) async {
    final pending = Completer<bool>();
    var calls = 0;
    await tester.pumpWidget(
      button(() {
        calls++;
        return pending.future;
      }),
    );
    await tester.tap(find.text('Save'));
    await tester.pump();
    expect(find.byType(BeatIndicator), findsOneWidget);
    await tester.tap(find.text('Save'));
    expect(calls, 1);
    expect(find.text('Added'), findsNothing);
    pending.complete(true);
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 220));
    expect(find.byKey(const Key('playlist-save-confirmed')), findsOneWidget);
    expect(find.text('Added'), findsOneWidget);
    await tester.pump(const Duration(seconds: 2));
    await tester.pumpAndSettle();
    expect(find.text('Save'), findsOneWidget);
    expect(find.text('Added'), findsNothing);
  });

  testWidgets('Dismissed write and old song completion do not pulse', (
    tester,
  ) async {
    await tester.pumpWidget(button(() async => false));
    await tester.tap(find.text('Save'));
    await tester.pumpAndSettle();
    expect(find.text('Added'), findsNothing);
    final pending = Completer<bool>();
    await tester.pumpWidget(button(() => pending.future));
    await tester.tap(find.text('Save'));
    await tester.pumpWidget(button(() async => true, id: 'B', reduced: true));
    pending.complete(true);
    await tester.pump();
    expect(find.text('Added'), findsNothing);
    await tester.tap(find.text('Save'));
    await tester.pumpAndSettle();
    expect(find.text('Added'), findsOneWidget);
    await tester.pump(const Duration(seconds: 2));
    expect(find.text('Save'), findsOneWidget);
  });

  test(
    'Small rows request compact CDN artwork and retain the original fallback',
    () {
      const yt = 'https://lh3.googleusercontent.com/art=w1080-h1080';
      expect(TrackArtwork.imageCandidates(yt, 48), [
        yt.replaceAll('1080', '192'),
        yt,
      ]);
    },
  );
  test('Large YouTube artwork uses native variants with the original last', () {
    const signed =
        'https://yt3.googleusercontent.com/cover=w120-h120-l90-rj?x=123';
    expect(TrackArtwork.imageCandidates(signed, 560), [
      signed.replaceFirst('w120-h120', 'w1080-h1080'),
      signed.replaceFirst('w120-h120', 'w640-h640'),
      signed,
    ]);
    const scaled = 'https://lh3.googleusercontent.com/art=s180-c';
    expect(
      TrackArtwork.imageCandidates(scaled, 450).first,
      scaled.replaceFirst('s180', 's1080'),
    );
    const video =
        'https://i.ytimg.com/vi_webp/G7461Gf60ug/mqdefault.webp?sqp=123';
    const base = 'https://i.ytimg.com/vi/G7461Gf60ug';
    expect(TrackArtwork.imageCandidates(video, 540), [
      '$base/maxresdefault.jpg',
      '$base/sddefault.jpg',
      '$base/hqdefault.jpg',
      video,
    ]);
    expect(TrackArtwork.imageCandidates(signed, 48), [signed]);
    for (final url in [
      'file:///covers/cover.jpg',
      'https://other.example/image=s48',
      'https://lh3.googleusercontent.com/art=w1440-h1440',
    ]) {
      expect(TrackArtwork.imageCandidates(url, 640), [url]);
    }
  });

  testWidgets(
    'TrackArtwork keeps previous cover visible while next track loads and crossfades with zero placeholder flash',
    (tester) async {
      final imageA = await tester.runAsync(
        () => createTestImage(width: 4, height: 4),
      );
      final imageB = await tester.runAsync(
        () => createTestImage(width: 6, height: 6),
      );
      addTearDown(() {
        imageA?.dispose();
        imageB?.dispose();
      });
      final trackBGate = Completer<void>();

      ImageProvider<Object> providerFor(String url) {
        if (url.contains('track_a')) {
          return _ImmediateTestImageProvider(keyId: url, image: imageA!);
        }
        if (url.contains('maxresdefault')) {
          // Simulate YouTube maxresdefault 404 triggering fallback to sddefault.
          return _FailingTestImageProvider(url);
        }
        return _DeferredTestImageProvider(
          keyId: url,
          image: imageB!,
          gate: trackBGate.future,
        );
      }

      Widget buildSubject(String? url, {double size = 420}) => MaterialApp(
        home: Scaffold(
          body: Center(
            child: TrackArtwork(
              key: const ValueKey('now_playing_song_art'),
              url: url,
              size: size,
              imageProviderOverride: providerFor,
            ),
          ),
        ),
      );

      // 1. Load Track A cover -> renders decoded RawImage without placeholder.
      await tester.pumpWidget(
        buildSubject('https://i.ytimg.com/vi/track_a0001/hqdefault.jpg'),
      );
      await tester.pumpAndSettle();
      expect(find.byType(RawImage), findsOneWidget);
      expect(find.byIcon(SonaIcons.musicNote), findsNothing);

      // 2. Switch to Track B whose maxresdefault 404s and sddefault is still downloading:
      //    Track A's RawImage MUST stay visible with ZERO dark placeholder flash!
      await tester.pumpWidget(
        buildSubject('https://i.ytimg.com/vi/track_b0002/hqdefault.jpg'),
      );
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 50));
      expect(find.byType(RawImage), findsOneWidget);
      expect(find.byIcon(SonaIcons.musicNote), findsNothing);

      // 3. Complete Track B -> crossfades cleanly (2 RawImage layers mid-fade -> 1 settled) with zero placeholder!
      trackBGate.complete();
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 60));
      expect(find.byType(RawImage), findsNWidgets(2));
      expect(find.byIcon(SonaIcons.musicNote), findsNothing);

      await tester.pumpAndSettle();
      expect(find.byType(RawImage), findsOneWidget);
      expect(find.byIcon(SonaIcons.musicNote), findsNothing);
    },
  );
}

final class _FailingTestImageProvider
    extends ImageProvider<_FailingTestImageProvider> {
  const _FailingTestImageProvider(this.url);
  final String url;

  @override
  Future<_FailingTestImageProvider> obtainKey(
    ImageConfiguration configuration,
  ) => SynchronousFuture(this);

  @override
  ImageStreamCompleter loadImage(
    _FailingTestImageProvider key,
    ImageDecoderCallback decode,
  ) => OneFrameImageStreamCompleter(
    Future<ImageInfo>.error(StateError('HTTP 404 for $url')),
  );

  @override
  bool operator ==(Object other) =>
      other is _FailingTestImageProvider && other.url == url;

  @override
  int get hashCode => url.hashCode;
}

final class _ImmediateTestImageProvider
    extends ImageProvider<_ImmediateTestImageProvider> {
  const _ImmediateTestImageProvider({required this.keyId, required this.image});

  final String keyId;
  final ui.Image image;

  @override
  Future<_ImmediateTestImageProvider> obtainKey(
    ImageConfiguration configuration,
  ) => SynchronousFuture(this);

  @override
  ImageStreamCompleter loadImage(
    _ImmediateTestImageProvider key,
    ImageDecoderCallback decode,
  ) => OneFrameImageStreamCompleter(
    SynchronousFuture(ImageInfo(image: image.clone())),
  );

  @override
  bool operator ==(Object other) =>
      other is _ImmediateTestImageProvider && other.keyId == keyId;

  @override
  int get hashCode => keyId.hashCode;
}

final class _DeferredTestImageProvider
    extends ImageProvider<_DeferredTestImageProvider> {
  const _DeferredTestImageProvider({
    required this.keyId,
    required this.image,
    required this.gate,
  });

  final String keyId;
  final ui.Image image;
  final Future<void> gate;

  @override
  Future<_DeferredTestImageProvider> obtainKey(
    ImageConfiguration configuration,
  ) => SynchronousFuture(this);

  @override
  ImageStreamCompleter loadImage(
    _DeferredTestImageProvider key,
    ImageDecoderCallback decode,
  ) => OneFrameImageStreamCompleter(() async {
    await gate;
    return ImageInfo(image: image.clone());
  }());

  @override
  bool operator ==(Object other) =>
      other is _DeferredTestImageProvider && other.keyId == keyId;

  @override
  int get hashCode => keyId.hashCode;
}
