/// Debug screen for `PlaybackState` — Phase 2 real libmpv playback, DSP diagnostics,
/// audio device switching, engine recreate, and `PlaybackReporter` telemetry (`CONTRACTS.md` §6.1, §8).
///
/// Ownership: `lib/ui_debug/screens/`. Never imports `lib/core/`.
library;

import 'package:material_ui/material_ui.dart';
import 'package:ytmusic_client/state/commands.dart';
import 'package:ytmusic_client/state/downloads_state.dart';
import 'package:ytmusic_client/state/models/models.dart';
import 'package:ytmusic_client/state/playback_state.dart';
import 'package:ytmusic_client/state/queue_state.dart';

final class PlaybackDebugScreen extends StatefulWidget {
  const PlaybackDebugScreen({
    super.key,
    required this.state,
    required this.queueState,
    this.downloadsState,
  });

  final PlaybackState state;
  final QueueState queueState;
  final DownloadsState? downloadsState;

  @override
  State<PlaybackDebugScreen> createState() => _PlaybackDebugScreenState();
}

final class _PlaybackDebugScreenState extends State<PlaybackDebugScreen> {
  final TextEditingController _videoIdController = TextEditingController();
  double? _draggingSeekMs;

  @override
  void dispose() {
    _videoIdController.dispose();
    super.dispose();
  }

  String _formatResult(CommandResult? result) {
    return switch (result) {
      null => 'none',
      CommandSuccess(:final value) => 'CommandSuccess($value)',
      CommandFailure(:final failure) =>
        'CommandFailure(${failure.runtimeType}: ${failure.userMessage})',
    };
  }

  String _fmtDuration(Duration d) {
    final totalSecs = d.inSeconds < 0 ? 0 : d.inSeconds;
    final hours = totalSecs ~/ 3600;
    final mins = (totalSecs % 3600) ~/ 60;
    final secs = (totalSecs % 60).toString().padLeft(2, '0');
    if (hours > 0) {
      return '$hours:${mins.toString().padLeft(2, '0')}:$secs';
    }
    return '$mins:$secs';
  }

  @override
  Widget build(BuildContext context) {
    return AnimatedBuilder(
      animation: Listenable.merge([
        widget.state,
        widget.queueState,
        if (widget.downloadsState != null) widget.downloadsState!,
      ]),
      builder: (context, _) {
        final snapshot = widget.state.snapshot;
        final stream = widget.state.lastResolvedStream;
        final tracking = stream?.playbackTracking;
        final reporting = widget.state.reportingStatus;
        final devices = widget.state.currentAudioDevices;

        if (_videoIdController.text.isEmpty && snapshot.track != null) {
          _videoIdController.text = snapshot.track!.videoId;
        }

        final durationMs = snapshot.duration.inMilliseconds;
        final maxSliderMs = durationMs > 0 ? durationMs.toDouble() : 1.0;
        final currentPosMs =
            (_draggingSeekMs ?? snapshot.position.inMilliseconds.toDouble())
                .clamp(0.0, maxSliderMs);
        final isPlaying = snapshot.phase == PlaybackPhase.playing;
        final isBuffering =
            snapshot.phase == PlaybackPhase.buffering ||
            snapshot.phase == PlaybackPhase.resolving;

        final selectedDeviceId =
            devices.any((d) => d.id == snapshot.audioDeviceId)
            ? snapshot.audioDeviceId
            : (devices.isNotEmpty ? devices.first.id : null);

        return ListView(
          padding: const EdgeInsets.all(16),
          children: [
            Text('Playback', style: Theme.of(context).textTheme.headlineSmall),
            const SizedBox(height: 4),
            Text(
              'Now Playing: ${snapshot.track?.title ?? "none"} '
              '(${snapshot.track?.artistLabel ?? "-"})',
              style: Theme.of(context).textTheme.titleMedium,
            ),
            Text(
              'Phase: ${snapshot.phase.name} | '
              'Engine instance #${snapshot.engineInstanceId} | '
              'Client: ${snapshot.resolvedByClient ?? "none"} | '
              'Origin: ${snapshot.originLabel}'
              '${isBuffering ? " | BUFFERING..." : ""}',
            ),
            const SizedBox(height: 12),
            // Transport Controls
            Wrap(
              spacing: 8,
              runSpacing: 8,
              crossAxisAlignment: WrapCrossAlignment.center,
              children: [
                OutlinedButton(
                  onPressed: widget.queueState.previous,
                  child: const Text('Previous'),
                ),
                FilledButton(
                  onPressed: widget.state.togglePlayPause,
                  child: Text(isPlaying ? 'Pause' : 'Play'),
                ),
                OutlinedButton(
                  onPressed: widget.queueState.next,
                  child: const Text('Next'),
                ),
                OutlinedButton(
                  onPressed: widget.state.stop,
                  child: const Text('Stop'),
                ),
                OutlinedButton(
                  onPressed: widget.state.recreateEngine,
                  child: const Text('Recreate Engine'),
                ),
                if (snapshot.track != null && widget.downloadsState != null)
                  OutlinedButton(
                    onPressed:
                        widget.downloadsState!.statusFor(
                              snapshot.track!.videoId,
                            ) ==
                            null
                        ? () => widget.downloadsState!.downloadTrack(
                            snapshot.track!,
                          )
                        : null,
                    child: Text(
                      widget.downloadsState!.isDownloaded(
                            snapshot.track!.videoId,
                          )
                          ? 'Downloaded'
                          : (widget.downloadsState!.statusFor(
                                      snapshot.track!.videoId,
                                    ) !=
                                    null
                                ? 'DL: ${widget.downloadsState!.statusFor(snapshot.track!.videoId)!.name}'
                                : 'Download'),
                    ),
                  ),
              ],
            ),
            const SizedBox(height: 8),
            // Seek bar
            Row(
              children: [
                Text(
                  _fmtDuration(Duration(milliseconds: currentPosMs.round())),
                ),
                Expanded(
                  child: Slider(
                    value: currentPosMs,
                    min: 0.0,
                    max: maxSliderMs,
                    onChanged: durationMs > 0
                        ? (v) {
                            setState(() {
                              _draggingSeekMs = v;
                            });
                          }
                        : null,
                    onChangeEnd: durationMs > 0
                        ? (v) {
                            setState(() {
                              _draggingSeekMs = null;
                            });
                            widget.state.seek(
                              Duration(milliseconds: v.round()),
                            );
                          }
                        : null,
                  ),
                ),
                Text(_fmtDuration(snapshot.duration)),
              ],
            ),
            Text(
              'Buffered: ${_fmtDuration(snapshot.bufferedPosition)} / ${_fmtDuration(snapshot.duration)}',
            ),
            const SizedBox(height: 8),
            // Volume slider
            Row(
              children: [
                Text('Volume: ${(snapshot.volume * 100).round()}%'),
                Expanded(
                  child: Slider(
                    value: snapshot.volume.clamp(0.0, 1.0),
                    min: 0.0,
                    max: 1.0,
                    onChanged: (v) {
                      widget.state.setVolume(v);
                    },
                  ),
                ),
              ],
            ),
            const Divider(height: 24),
            // DSP & Output Device Diagnostics
            Text(
              'DSP & Audio Output Diagnostics',
              style: Theme.of(context).textTheme.titleMedium,
            ),
            const SizedBox(height: 6),
            Text(
              'Track loudnessDb: ${stream?.loudness.trackLoudnessDb ?? "null"} '
              '(perFormat=${stream?.loudness.perFormatAvailable ?? false})',
            ),
            Text(
              'Loudness trim enabled: ${snapshot.loudnessNormalizationEnabled} | '
              'Applied trim: ${snapshot.appliedVolumeTrimDb.toStringAsFixed(2)} dB',
            ),
            Text(
              'EQ enabled: ${snapshot.equalizer.enabled} '
              '(preset=${snapshot.equalizer.presetName ?? "Custom"})',
            ),
            SelectableText(
              'Active mpv af: ${snapshot.activeAudioFilter.isEmpty ? "(empty / bypass)" : snapshot.activeAudioFilter}',
            ),
            Text('Resolved by client: ${snapshot.resolvedByClient ?? "none"}'),
            const SizedBox(height: 8),
            if (devices.isNotEmpty)
              Row(
                children: [
                  const Text('Audio Output Device: '),
                  const SizedBox(width: 8),
                  Expanded(
                    child: DropdownButton<String>(
                      isExpanded: true,
                      value: selectedDeviceId,
                      items: [
                        for (final dev in devices)
                          DropdownMenuItem<String>(
                            value: dev.id,
                            child: Text(
                              '${dev.description} (${dev.id})',
                              overflow: TextOverflow.ellipsis,
                            ),
                          ),
                      ],
                      onChanged: (id) {
                        if (id != null) {
                          widget.state.setAudioDevice(id);
                        }
                      },
                    ),
                  ),
                ],
              ),
            const Divider(height: 24),
            // Manual videoId Play / Resolve input
            Text(
              'Manual Stream Play / Inspect',
              style: Theme.of(context).textTheme.titleMedium,
            ),
            const SizedBox(height: 8),
            Row(
              children: [
                Expanded(
                  child: TextField(
                    controller: _videoIdController,
                    decoration: const InputDecoration(
                      isDense: true,
                      border: OutlineInputBorder(),
                      labelText: 'videoId',
                      hintText: 'Enter videoId or tap a track in Home/Queue',
                    ),
                  ),
                ),
                const SizedBox(width: 8),
                FilledButton(
                  onPressed: snapshot.phase == PlaybackPhase.resolving
                      ? null
                      : () {
                          widget.state.playByVideoId(_videoIdController.text);
                        },
                  child: const Text('Play'),
                ),
                const SizedBox(width: 6),
                OutlinedButton(
                  onPressed: snapshot.phase == PlaybackPhase.resolving
                      ? null
                      : () {
                          widget.state.resolveStreamByVideoId(
                            _videoIdController.text,
                          );
                        },
                  child: const Text('Resolve Only'),
                ),
              ],
            ),
            const SizedBox(height: 8),
            Text(
              'Last CommandResult: ${_formatResult(widget.state.lastResult)}',
            ),
            if (snapshot.lastFailure != null)
              Text(
                'Last Failure: ${snapshot.lastFailure.runtimeType}: '
                '${snapshot.lastFailure!.userMessage}',
              ),
            const Divider(height: 24),
            // Stream Probe & libmpv Diagnostics Log Buffer (last 25 lines)
            Text(
              'Stream Probe & libmpv Diagnostics (last ${snapshot.diagnosticLogs.length}/25 lines)',
              style: Theme.of(context).textTheme.titleMedium,
            ),
            const SizedBox(height: 6),
            Container(
              padding: const EdgeInsets.all(8),
              decoration: BoxDecoration(
                border: Border.all(
                  color: Theme.of(context).colorScheme.outlineVariant,
                ),
                borderRadius: BorderRadius.circular(4),
              ),
              child: snapshot.diagnosticLogs.isEmpty
                  ? const Text('No diagnostic log lines yet.')
                  : SelectableText(
                      snapshot.diagnosticLogs.join('\n'),
                      style: Theme.of(context).textTheme.bodySmall
                          ?.copyWith(fontFamily: 'monospace'),
                    ),
            ),
            const Divider(height: 24),
            // PlaybackReporter Telemetry Panel
            Text(
              'PlaybackReporter (Gated Watchtime Telemetry)',
              style: Theme.of(context).textTheme.titleMedium,
            ),
            const SizedBox(height: 4),
            Text(
              'Gate: ${reporting.enabled ? "ON" : "OFF (zero pings emitted)"} | '
              'Emitted: ${reporting.emittedCount} | '
              'Dropped: ${reporting.droppedCount} | '
              'Errors: ${reporting.errorCount}',
            ),
            Text('Active CPN: ${tracking?.cpn ?? "none"}'),
            const SizedBox(height: 6),
            if (reporting.recentBeacons.isEmpty)
              const Text('Recent beacons (last 5): none')
            else ...[
              const Text('Recent beacons (last 5, sanitized):'),
              for (final beacon in reporting.recentBeacons)
                Padding(
                  padding: const EdgeInsets.only(top: 4),
                  child: Text(
                    '[${beacon.kind}] ${beacon.succeeded ? "OK" : "FAIL"} '
                    '(${beacon.statusCode ?? beacon.error ?? "?"}) '
                    '${beacon.sanitizedUrl}',
                    style: Theme.of(context).textTheme.bodySmall,
                  ),
                ),
            ],
            if (stream != null) ...[
              const Divider(height: 24),
              Text(
                'Resolved Audio Formats (${stream.audioFormats.length}, expires=${stream.expiresAt?.toIso8601String() ?? "unknown"})',
                style: Theme.of(context).textTheme.titleSmall,
              ),
              const SizedBox(height: 4),
              for (var i = 0; i < stream.audioFormats.length; i++)
                Padding(
                  padding: const EdgeInsets.only(bottom: 4),
                  child: Text(
                    '${i == 0 ? "[SELECTED] " : "[$i] "}'
                    'itag=${stream.audioFormats[i].itag} | '
                    'codec=${stream.audioFormats[i].codec} | '
                    'bitrate=${stream.audioFormats[i].bitrate} bps | '
                    'sr=${stream.audioFormats[i].sampleRate} Hz | '
                    'loudnessDb=${stream.audioFormats[i].loudnessDb ?? "null"}',
                  ),
                ),
            ],
          ],
        );
      },
    );
  }
}
