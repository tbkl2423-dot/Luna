# ARCHITECTURE — Cross-Platform YouTube Music Client

Status: planning artifact. All implementers (coding agents) read this first. It is the
source of truth for folder layout, dependency direction and where responsibility lives.

Stack: Flutter (Dart 3), single codebase, targets Windows 10/11 x64 and Android 10+ (API 29+).
Audio: libmpv through `media_kit` (fact: package `media_kit` 1.2.6 supports Windows and
Android; native backend exposes `Player.setProperty` / `NativePlayer.setProperty(property, value)`
for raw mpv properties).

---

## 1. The one rule

**Dependencies point one way only:**

```
lib/ui/  ──imports──▶  lib/state/  ──imports──▶  lib/core/
lib/ui_debug/ ───────▶  lib/state/  ──imports──▶  lib/core/
```

- `lib/core/` imports: `dart:*`, third-party packages (http, `sqflite_common_ffi` + `sqlite3_flutter_libs`, media_kit, pocketbase SDK…). **Never** `package:flutter/widgets.dart`, `package:flutter/material.dart`, or anything importing them.
- `lib/state/` imports `lib/core/` and Flutter's foundation layer (`ChangeNotifier`, `ValueListenable`, `Stream`) — no `material.dart`, no `widgets.dart`, no theme, no rendering.
- `lib/ui/` and `lib/ui_debug/` import `lib/state/` only. **Never** `lib/core/`.

Enforcement (mechanical, not convention):
- A zero-dependency Dart script `tool/check_layers.dart` (plain `dart:io`, no packages) walks
  every `.dart` file under `lib/`, extracts `import`/`export`/`part` URIs with a simple line
  scanner, and enforces:
  - files under `lib/core/**` and `lib/state/**` must not import `package:flutter/material.dart`,
    `package:flutter/widgets.dart`, `package:flutter/cupertino.dart`, or `package:material_ui/**`;
  - files under `lib/ui/**` and `lib/ui_debug/**` must not import `package:ytmusic_client/core/**`
    (directly or transitively via relative paths into `lib/core/`).
  It prints each violation as `path:line: rule` and exits non-zero. Run with
  `dart run tool/check_layers.dart`; Phase 0 wires it into CI so a violation fails the build.
- `analysis_options.yaml` keeps standard `flutter_lints`; the layering rule lives in the script,
  not in a third-party linter (no deprecated/commercial rule packages).

State layer decides *what* the UI may do. Core decides *how*. UI decides *how it looks*.

---

## 2. Folder layout

```
ytmusic_client/
  pubspec.yaml
  analysis_options.yaml          # dependency-direction rules are in tool/check_layers.dart
  tool/
    check_layers.dart            # zero-dependency import-direction checker (CI gate)
  lib/
    main.dart                    # platform bootstrap: DI wiring, runApp(ui or ui_debug)
    core/
      config/
        app_config.dart          # environment, client versions, endpoints, feature flags
        client_identity.dart     # InnerTube client identity per request type (see §4)
      innertube/
        innertube_client.dart    # transport: HTTP, headers, retries, visitorData cookie
        models/                  # response models (Track, BrowseSection, StreamInfo, Lyrics…)
        home_adapter.dart        # browse "FEmusic_home" → domain HomeFeed
        radio_adapter.dart       # next "RDAMVM…" + params wAEB → domain Queue
        player_adapter.dart      # player endpoint → StreamInfo (+ loudnessDb, playbackTracking)
        playback_reporter.dart   # watchtime/reporting pings (playbackTracking + cpn)
        watchtime_urls.dart      # pure: build/validate/append params to tracking URLs
        lyrics_adapter.dart      # internal YT lyrics browseId → LyricsData
        browse_adapter.dart      # continue/next for queues, artist, album pages
      playback/
        audio_engine.dart        # abstract AudioEngine interface (see CONTRACTS)
        mpv_audio_engine.dart    # media_kit implementation (admin path)
        equalizer.dart           # EQ preset model + mpv af chain mapping
        loudness.dart            # pure fn: loudnessDb → mpv volume trim offset
        queue_source.dart        # infinite queue: refills via radio_adapter when near end
      downloads/
        download_service.dart    # download to raw stream file, never transcode
        cache_manager.dart       # bounded LRU auto-cache
      analytics/
        analytics_service.dart   # append-only event log writer
        session_timer.dart       # active-listening-timer (pure, see §6)
      db/
        database.dart            # sqflite_common_ffi open, migrations (Win+Android)
        dao/                     # one DAO per table group
      sync/
        sync_service.dart        # push/pull loop against PocketBase
        pocketbase_client.dart   # thin wrapper over SDK (0.26.x)
      lyrics/
        lyrics_provider.dart     # interface LyricsProvider
        yt_lyrics_provider.dart  # tier 1: InnerTube internal lyrics
        lrclib_provider.dart     # tier 2: LRCLIB timed lrc
        cached_lyrics_provider.dart # tier 3: SQLite cache decorator
      links/
        link_router.dart         # listens clipboard/protocol/share → resolves link
        yt_link_parser.dart      # YouTube/YT Music URL & short-link parsing
      util/
    state/
      app_state.dart             # root: wires services, exposes child state objects
      playback_state.dart        # playback session + commands
      queue_state.dart
      home_state.dart            # home feed, pagination
      lyrics_state.dart
      palette_state.dart         # album-art-derived DynamicPalette (state, not widget calc)
      analytics_state.dart
      downloads_state.dart
      links_state.dart           # incoming link prompt (see §8)
      settings_state.dart        # EQ, loudness, cache budget
      sync_state.dart            # PocketBase sync status + syncNow
      commands.dart              # CommandResult, errors union
    ui/                          # final designed UI — starts empty in Phase 1–5
      shell/ ...
    ui_debug/                    # debug harness, owns every core feature check
      debug_app.dart
      screens/...                # one screen per capability
```

`main.dart` chooses `DebugApp` or `RealApp` via `--dart-define=UI=debug|real` (default `debug`
until Phase 7). Both shells receive the same `AppState` via constructor; no global singletons.

---

## 3. `lib/state/` as the single contract boundary

The UI never touches a core class. UI holds an `AppState` obtained from `main.dart` (either via
constructor injection or, when convenient, `InheritedNotifier`). From it, the UI reads:

- plain immutable snapshot objects (exposed as getters)
- `Listenable`/`ValueListenable`/`Stream` for changes (see CONTRACTS.md for exact surface)
- async command methods that return `CommandResult`

Hard requirements enforced here, not in UI:

1. **Playback/session lifetime survives UI.** The playback session owns the engine instance.
   UI rebuild, resize, rotation, theme change never constructs/destroys the engine.
2. **Analytics timing lives in `state/`.** The active-listening timer runs inside
   `PlaybackState` (driven by engine position stream + window/app lifecycle callbacks).
   Analytics is counted once per real play step — not once per UI listener. If two UI widgets
   subscribe, no second count occurs. The exact rule is in §6 and CONTRACTS.md.
3. **Palette computed once per track in `state/`.** `PaletteState` derives from album-art
   bytes (default primary key), exposes a `DynamicPalette` value object. UI widgets only render
   the palette — never run a color-quantizer on build.
4. **Commands are the only mutations.** UI calls e.g. `playbackState.playTrack(track)`. State
   calls core. Core emits events. State updates its snapshot. UI rebuilds from the snapshot.
   No callbacks from core directly into widget code.

---

## 4. InnerTube isolation (one adapter for API drift)

YouTube changes its web/`WEB_REMIX` interface regularly. Strategy — **one transport, several
adapters that are the only code allowed to know endpoint shapes**:

- `innertube/innertube_client.dart`
  - Single place holding: base URL `https://music.youtube.com/youtubei/v1/`, client identity
    headers (`X-YouTube-Client-Name`, `X-YouTube-Client-Version`, `X-Goog-Api-Key`, cookies for
    `visitorData`/`SAPISID`, Auth header), HTTP transport, retry with exponential backoff and
    jitter, 429 `Retry-After`, request signing hooks.
  - Provides `Future<Map<String, dynamic>> post(String endpoint, Map body)`. It does not
    interpret responses.
- Adapters (`home_adapter.dart`, `radio_adapter.dart`, `player_adapter.dart`,
  `lyrics_adapter.dart`, `browse_adapter.dart`) are the **only** files that contain:
  - InnerTube endpoint name (`browse`, `next`, `player`);
  - request body shape (context, `browseId: "FEmusic_home"`, `playlistId: "RDAMVM" + videoId`,
    `params: "wAEB"` for radio, `additionalParams` for continuations);
  - response JSON path libs.
- Everything downstream of an adapter sees **domain models only** (`models/`): `Track`,
  `AlbumRef`, `StreamInfo`, `AudioFormat`, `LoudnessInfo`, `LyricsData`, `HomeFeed`,
  `BrowseRow`. Nothing above `core/innertube/models/` reads raw JSON keys.
- When YouTube changes: update the affected adapter + model parser only. Because ALL network
  shape knowledge is confined to these files, a compiler error or a failing adapter unit test
  points at the single file to fix. No UI or state code changes.

**Builds/targets.** `client_identity.dart` records the client (`WEB_REMIX` for browsing and
radio; `WEB_REMIX`/`ANDROID_MUSIC` per stream-policy needs) with its current `clientVersion`
string, plus `loginRequired` handling. Every clientVersion is config, never a magic string in
an adapter.

**Authentication — one strategy for `WEB_REMIX`, stated once.** `WEB_REMIX` is a cookie-authenticated
web client: signed requests use `Authorization: SAPISIDHASH <ts>_<sha1(ts + " " + SAPISID + " " + origin)>`
computed from the account's `SAPISID` cookie, sent with `Cookie: SAPISID=…; __Secure-3PAPISID=…;
__Secure-3PSID=…; SID=…; HSID=…; SSID=…; APISID=…; CONSENT=…` (names as captured; the adapter
sends the whole captured cookie jar). No OAuth `Bearer` tokens are used against `WEB_REMIX` and
no OAuth flow is claimed to produce cookies — those are separate mechanisms and this plan uses
only the cookie one.
- `AuthStrategy` (in `core/innertube/`) has exactly two implementations, and they are
  interchangeable inputs to the same cookie jar:
  1. `GoogleAuthWindow` — a native Win32 WebView2 Google Account Chooser login to `music.youtube.com`;
     on successful load the cookie manager exports the jar (including `HttpOnly` cookies).
  2. `ManualCookieImport` — paste a cookie-header string exported from a browser; parsed and
     stored. Fallback for both platforms, and the escape hatch if WebView capture fails.
- Captured cookies live in `flutter_secure_storage`; the transport attaches them and computes
  `SAPISIDHASH` per request (hash is cheap, recompute every call so expiry is not tracked
  manually). Revocation shows up as a signed-out response; the transport maps that to
  `AuthRequired` and the state layer drops to anonymous mode if allowed.
- An `AuthStrategy` never emits `Bearer` tokens and the OAuth device-flow/`google_sign_in` paths
  are out of scope; if a future API requires `Bearer`, that would be a separate strategy with its
  own adapters, not mixed into this jar.

---

## 5. Playback architecture (admin path decides audio correctness)

- `AudioEngine` (in CONTRACTS.md) is an interface; `MpvAudioEngine` wraps `media_kit`.
  Implements: open format URL, per-track `loudnessDb` trim, gapless queue, EQ via a single mpv
  `af` filter string (see equalizer below), seeks, volume, audio-device selection,
  state/position streams.
- Gapless design: player opens one `Media` at a time and uses the native playlist queue
  (`add(Media)` supported by media_kit; `PlaylistMode`) so track transitions do not tear down
  the mpv instance. `QueueSource` keeps the playlist filled: it requests the next radio
  batch (`next` + `RDAMVM…` continuation) when the remaining playlist has fewer than N items,
  then appends through the engine’s queue interface. This is where "instant infinite radio /
  autoplay" lives; UI never sees a request.
- Loudness normalization: `core/playback/loudness.dart` is a pure function
  `double volumeTrimDbFromLoudness(double? loudnessDb)` mapping InnerTube `playerConfig.audioConfig.loudnessDb`
  (float, dB relative to full scale; note: per-format fields can be missing, fall back to
  `audioConfig`) to a mpv volume trim (`volume`/`af` gain), bounded (e.g. ±24 dB). Track's
  `loudnessDb` is carried on `StreamInfo`. This is an initial-value implementation: do NOT
  claim ITU-R BS.1770 conformance; the trim is defined, bounded, configurable, and tested as
  a pure function.
- Equalizer & loudness DSP: fixed 10-band (`31/62/125/250/500/1k/2k/4k/8k/16k` Hz, documented in
  `equalizer.dart`). Empirically verified against bundled `media_kit_libs_audio` `libmpv-2.dll`
  (`mpv v0.36.0`, `FFmpeg n6.0`) via live Opus decode and `ao=pcm` gain measurements:
  - `media_kit_libs_audio` compiles `libavfilter` with FFmpeg `equalizer` ONLY (omitting FFmpeg's
    `volume` and `aresample` filters). Therefore `equalizer.bandsToAf()` renders the 10-band EQ
    as `format=floatp,lavfi=[equalizer=f=31:t=q:w=1:g=<g0>,...,equalizer=f=16000:t=q:w=1:g=<g9>]`
    (eliding 0 dB bands, returning `""` when EQ is disabled or flat). Prefixing mpv's built-in
    `format=floatp,` ensures planar float input on both `s16` and `floatp` streams without
    needing `aresample`, delivering exact measured `±6.00 dB` response with zero warnings.
  - Per-track loudness trim (`volumeTrimDbFromLoudness`) is applied via mpv's native cubic
    `volume` property (`volume-max=300`, `effectiveMpvVolume = uiVolumeToMpvVolume(userVolume01) * 10^(trimDb/60)`,
    verified `-6.02 dB` / `+6.02 dB` in PCM output across the full `±24 dB` range).
  - Below 50%, a quadratic lift tapers to zero at the midpoint. It adds 5.88 dB
    at 15% before track normalization. Zero volume always mutes the output.
  - Presets are plain data. EQ and loudness state are settings, persisted in DB, and re-applied to
    each new engine instance — including after device loss/recreation.
- **Offline resolution order** in `QueueSource`/`DownloadService`, resolved by
  `video_id`: local downloaded file → local cache file → stream URL. Download is
  zero-transcode: pick one adaptive audio representation (Opus/AAC as advertised), save raw
  bytes to file, store format metadata in DB, play that exact container.
- Windows controls: `smtc_windows` 1.1.x (SystemMediaTransportControls) for metadata,
  play/pause/next/prev. Android controls: `audio_service` 0.18.x with `AudioHandler`
  delegating to the same engine (audio_service does not support Windows — known and handled
  by platform split). Android foreground service config: `foregroundServiceType="mediaPlayback"`,
  `WAKE_LOCK`, base activity `AudioServiceActivity`. Background playback is a Phase 2
  acceptance criterion checked on this build, not assumed.

---

## 6. Analytics timing (single counter, in state)

An "active listening event" is not browser wall-clock. Definition:
- Timer runs only while: engine state = playing AND app is foreground OR (background playback
  allowed by platform policy in Phase 2).
- Active milliseconds per play segment = sum of deltas from engine `position` stream where
  consecutive positions advanced 1..N ms and no seek occurred. On pause, background-under-policy
  stop, seek, track switch, or engine error, the segment closes and is written once.
- A new play segment starts on play. The state layer owns the timer; no widget code touches
  it. This guarantees: UI rebuild cannot double-count and state survives window resize.
- Skip detection: a "skip" is a track transition where active time < 30 s AND next action was
  explicit `skip()`/`next()` (not natural end). Discovery source is recorded at enqueue time
  (`home`/`radio`/`link`/`search`/`resume`/`download`). Offline flag from resolution path.
  Device is a stable UUID in settings.
- Persistence format = append-only `play_events` + `play_segments` rows (SCHEMA.sql). All
  summaries (monthly/yearly/all-time/range) are SQL aggregates over this log. Never store
  aggregates as the source of truth.

**Watchtime reporting back to YouTube (module `core/innertube/playback_reporter.dart`).**
The same `PlaybackState` events that drive local analytics also feed a small reporter that sends
YouTube's own playback telemetry, so the account's recommendation data stays accurate:
- The `player` response carries `playbackTracking` URLs (`videostatsPlaybackUrl`,
  `videostatsDelayplayUrl`, `videostatsWatchtimeUrl`, `ptrackingUrl`, `qoeUrl`) and the client
  generates a per-play `cpn` (client playback nonce) passed to `player` as `cpn=`; the reporter
  keeps `cpn` for the lifetime of one play episode.
- `watchtime_urls.dart` is a pure module: it parses a `playbackTracking` map into a typed object,
  validates that each URL is https on a YouTube/Google host, and appends the standard query
  parameters (`videoplayback`-style `cpn`, `el`/`pl` etc. as captured). Only this module formats
  URLs; the reporter is the only caller.
- Reporting logic: `player` beacon on start, periodic `videostatsWatchtimeUrl` pings on the
  analytics segment cadence while playing (with `st=`/`et=`/`cmt=`-style media timestamps taken
  from the engine position), and the `playback` beacon on stop/pause. Failures are swallowed into
  a `ReportingStatus` counter (best-effort — never blocks playback or surfaces as an error).
- **Gate:** reporting is disabled by default in settings (`SettingsState.watchtimeReportingEnabled`
  / persisted key `report_back_playback=false`) and additionally behind
  `--dart-define=WATCHTIME=on` until the URL/parameter shapes are verified against a recorded
  fixture captured from the web client (Phase 1 fixture; Phase 2 unit tests and live-capture
  parity verification). A malformed ping must never reach the account: the gate plus URL
  validation above is what keeps a bug from polluting watch history. Turned on only for
  verification runs, then per user choice.

---

## 7. Sync (SQLite ⇄ PocketBase)

- Local is authoritative for its own rows. PocketBase is a relay/log, not master.
- **Id format.** Local SQLite uses lowercase 32-char hex UUIDv7 row ids internally (UUIDv7
  with hyphens stripped, `^[0-9a-f]{32}$`, time-ordered — see `SCHEMA.sql` conventions).
  PocketBase's default `id` is a 15-char `[a-z0-9]` string and is not guaranteed
  configurable across versions, so every synced collection carries its own `client_id` text
  field (unique index) with that 32-char UUIDv7 hex id, and the PB record `id` is left as PB's auto id.
  Push sends only `client_id`; pull matches by `client_id`. Local tables never depend on PB ids.
- Every syncable table has client-generated `id` (UUIDv7), `updated_at_ms` (ms epoch),
  `deleted` (bool tombstone), `device_id`. Push = rows with `updated_at_ms > last_pushed`;
  pull = rows with server `updated` >= last pulled and `device_id != mine`. Last-write-wins on
  `updated_at_ms`, ties broken by `device_id` ordering; tombstones win over live rows with the
  same timestamp. Sync runs when the PocketBase health check succeeds; failure = full offline mode.
- Collections/fields: `SCHEMA.sql` §PocketBase. Conflicts: LWW only for settings/metadata;
  append-only logs (analytics events) cannot conflict (add-only). Downloads cache is local-only
  (never synced; files are not transferred between devices — only the `downloads` metadata
  row, with `device_id`, is synced for UI parity).
- Executed lightly: a single `SyncService` with `push()`, `pull()`, `status` stream; PB filters
  use `pb.filter(...)`; batches via `pb.createBatch()`/upsert (SDK 0.26.x supports both).

---

## 8. Practical failure modes (must be code paths, not assumptions)

| Failure | Handling |
|---|---|
| InnerTube HTTP 429 / 5xx | Transport retries with jitter; adapter returns `NetworkFailure(retryAfter)`; `CommandResult` surfaces; UI shows retry. No infinite retry loops in radio refill. |
| Login expired / cookie invalid | `PlayerAdapter` returns `AuthRequired`; state transitions to logged-out; playback falls back to anonymous client identity if allowed. |
| Stream URL expires (googlevideo TTL) | Engine must resolve at open time, never cache URLs beyond stream resolution; expired mid-play → error → re-resolve once. |
| Track unavailable / region blocked | `StreamInfo.playabilityStatus` mapped to `TrackUnavailable`; queue auto-skips with reason; no crash. |
| mpv init/device lost (Windows audio device change) | Engine re-creates with last volume/EQ; state emits `engineRestarted`; position preserved to last 1 s where possible. |
| App killed | Analytics segments flushed on pause/stop/`dispose`; each write is a committed transaction (no in-memory only stats). |
| PocketBase down | Sync status degraded; nothing blocks playback/analytics; retries at next lifecycle event. |
| Watchtime ping fails | Reporter swallows into a status counter; playback unaffected; gate keeps unverified shapes from reaching the account. |
| Lyrics none/partial | Provider chain returns `LyricsData.none()`; UI-state shows no-lyrics cleanly. LRCLIB 404/429 handled (Retry-After). |
| Link shared while app closed | Android intent filter on `vnd.youtube`/`music.youtube`; Windows protocol handler registration at first launch. A link arriving at cold start routes after state init. |
| Download disk full | DownloadService writes to `.part`, verifies length/size, atomically renames only on success; partial files never play. |
| Corrupt DB / migration | `database.dart` migration versioning with backup before upgrade; corrupt file detected → moves aside, starts fresh with a log; never silently deletes. |

---

## 9. Pure functions and where tests go

All of the following are **pure, no I/O**, and are unit-tested (see ROADMAP):
`loudness.dart` (trim math), `session_timer.dart` (segments), `equalizer.dart` (band→af string),
`watchtime_urls.dart` (tracking URL parse/validate/format),
`yt_link_parser.dart` (URL forms), LRC parser (LRCLIB → timed lines),
`home_adapter`/`radio_adapter`/`player_adapter` JSON parsers (fed fixed captured JSON
fixtures; fixtures recorded as data files in `test/fixtures/`, never live calls in tests).

---

## 10. Non-goals, stated to prevent scope creep

Local media library scanning is out of scope. No reimplementing YouTube’s cipher solving for
video; audio-only streams mirror the web client behavior we depend on via `player` endpoint and
the configured client identity. No recommendation algorithm reconstruction — the
`PlaybackReporter` replays your own playback/watchtime beacons (best-effort, gated, validated
URLs only) so YouTube's own algorithm remains the source and stays in sync with the account.
