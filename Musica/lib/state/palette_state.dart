/// Pure-Dart album-art-derived [TrackPalette] state (`CONTRACTS.md` §6.5).
///
/// Ownership: `lib/state/`. Off-thread color extraction; UI widgets convert ARGB ints to Colors.
library;

import 'dart:async';

import 'package:flutter/foundation.dart';
import 'package:ytmusic_client/core/palette/palette_service.dart';
import 'package:ytmusic_client/state/commands.dart';
import 'package:ytmusic_client/state/models/models.dart';
import 'package:ytmusic_client/state/playback_state.dart';

final class PaletteState extends ChangeNotifier {
  PaletteService? _service;
  PlaybackState? _playback;
  bool _disposed = false;

  TrackPalette _dynamicPalette = TrackPalette.fallback;
  TrackPalette? _staticOverride;
  bool _extracting = false;
  String? _currentVideoId;
  String? _currentThumbnailUrl;
  String? _lastObservedVideoId;
  int _generation = 0;
  CommandResult? _lastResult;

  TrackPalette get palette => _staticOverride ?? _dynamicPalette;
  TrackPalette get dynamicPalette => _dynamicPalette;
  bool get isStaticOverrideActive => _staticOverride != null;
  bool get extracting => _extracting;
  String? get currentVideoId => _currentVideoId;
  String? get currentThumbnailUrl => _currentThumbnailUrl;
  String get phaseLabel =>
      'Phase 6 (Pure-Dart cover-art palette extraction & SQLite cache)';
  CommandResult? get lastResult => _lastResult;

  void attach({
    required PaletteService service,
    required PlaybackState playback,
  }) {
    _playback?.removeListener(_onPlaybackChanged);
    _service = service;
    _playback = playback;
    _playback?.addListener(_onPlaybackChanged);
  }

  void _onPlaybackChanged() {
    if (_disposed) return;
    final track = _playback?.snapshot.track;
    if (track == null) {
      if (_lastObservedVideoId != null) {
        _lastObservedVideoId = null;
        resetDefault();
      }
      return;
    }
    if (track.videoId != _lastObservedVideoId) {
      _lastObservedVideoId = track.videoId;
      unawaited(updateFromTrack(track));
    }
  }

  Future<CommandResult> updateFromTrack(
    Track track, {
    bool forceRefresh = false,
  }) async {
    final service = _service;
    if (service == null || _disposed) {
      const result = CommandFailure(
        InvalidState('PaletteService is not initialized.'),
      );
      _lastResult = result;
      _notify();
      return result;
    }

    final gen = ++_generation;
    _currentVideoId = track.videoId;
    _currentThumbnailUrl = PaletteService.selectPreferredThumbnailUrl(track);
    _extracting = true;
    _notify();

    try {
      final extracted = await service.getPaletteForTrack(
        track,
        forceRefresh: forceRefresh,
      );
      if (_disposed || gen != _generation) {
        return CommandSuccess<TrackPalette>(extracted);
      }
      _dynamicPalette = extracted;
      _currentThumbnailUrl = extracted.sourceUrl ?? _currentThumbnailUrl;
      _extracting = false;
      final result = CommandSuccess<TrackPalette>(extracted);
      _lastResult = result;
      _notify();
      return result;
    } catch (e) {
      if (_disposed || gen != _generation) {
        return CommandFailure(InvalidState('$e'));
      }
      _extracting = false;
      _dynamicPalette = TrackPalette.fallback;
      final result = CommandFailure(
        InvalidState('Palette extraction failed: $e'),
      );
      _lastResult = result;
      _notify();
      return result;
    }
  }

  Future<CommandResult> extractForUrl(
    String url, {
    bool forceRefresh = false,
  }) async {
    final service = _service;
    if (service == null || _disposed) {
      const result = CommandFailure(
        InvalidState('PaletteService is not initialized.'),
      );
      _lastResult = result;
      _notify();
      return result;
    }

    final trimmed = url.trim();
    if (trimmed.isEmpty) {
      const result = CommandFailure(
        InvalidState('Thumbnail URL must not be empty.'),
      );
      _lastResult = result;
      _notify();
      return result;
    }

    final gen = ++_generation;
    _currentVideoId = null;
    _currentThumbnailUrl = trimmed;
    _extracting = true;
    _notify();

    try {
      final extracted = await service.extractForUrl(
        trimmed,
        forceRefresh: forceRefresh,
      );
      if (_disposed || gen != _generation) {
        return CommandSuccess<TrackPalette>(extracted);
      }
      _dynamicPalette = extracted;
      _extracting = false;
      final result = CommandSuccess<TrackPalette>(extracted);
      _lastResult = result;
      _notify();
      return result;
    } catch (e) {
      if (_disposed || gen != _generation) {
        return CommandFailure(InvalidState('$e'));
      }
      _extracting = false;
      _dynamicPalette = TrackPalette.fallback;
      final result = CommandFailure(
        InvalidState('Palette extraction failed: $e'),
      );
      _lastResult = result;
      _notify();
      return result;
    }
  }

  /// Locks the app palette to [override] (when non-null) or releases the lock
  /// back to the active dynamic album-art palette (when null).
  void setStaticOverride(TrackPalette? override) {
    if (_disposed || _staticOverride == override) return;
    _staticOverride = override;
    _notify();
  }

  void resetDefault() {
    _generation++;
    _extracting = false;
    _currentVideoId = null;
    _currentThumbnailUrl = null;
    _dynamicPalette = TrackPalette.fallback;
    _lastResult = const CommandSuccess<TrackPalette>(TrackPalette.fallback);
    _notify();
  }

  void _notify() {
    if (!_disposed) {
      notifyListeners();
    }
  }

  @override
  void dispose() {
    _disposed = true;
    _playback?.removeListener(_onPlaybackChanged);
    super.dispose();
  }
}
