# Changelog

All notable changes to **Sona** are documented in this file.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [1.1.1] - 2026-12-23

### Added
- **Privacy-safe diagnostic logs**: added a one-click **Copy diagnostic logs** button in Settings (next to Restart Engine) that copies app version, OS, audio device, playback state, failed download summaries, and the last 80 sanitized playback/stream events while stripping cookies, tokens, signed stream parameters, emails, and local user paths.
- **Buffering stall watchdog**: automatically detects streams stuck in buffering for 15 seconds—reloading the audio engine when audio is already buffered (WASAPI/device stalls) or force-refreshing the stream URL when no bytes arrive—and cleanly reports an actionable error instead of spinning indefinitely at `0:00`.

### Improved
- **Faster & more resilient stream probing**: capped per-client `/player` fallback attempts (`2 attempts`, `8s` timeout), tightened stream reachability probe timeouts (`5s` + `2s` cancel guard), and added an automatic bounded `Range: bytes=0-65535` timeout fallback (while keeping the 512 KB mid-file check active) for networks behind antivirus HTTPS scanners or transparent proxies.
- **`libmpv` automatic stream reconnect**: enabled FFmpeg reconnect options (`reconnect=1,reconnect_streamed=1,reconnect_delay_max=3`) with a `12s` network timeout to recover cleanly from transient connection drops.
- **Clearer download failure feedback**: failed download rows in `Downloads` now display concise privacy-safe failure reasons (such as `Network timeout`, `Stream unavailable or blocked`, or `Sign in required`) and record details to diagnostics.

## [1.1.0] - 2026-12-23

### Added
- **Smooth pause/resume fade & gapless playback**: smooth ~150 ms audio gain fade on pause/resume (enabled by default in General settings, hardened against rapid toggling and track switches) paired with `mpv` gapless audio and ~15–20 s next-track stream pre-resolution.
- **Discord Rich Presence**: lightweight zero-DLL Win32 named-pipe IPC (`\\.\pipe\discord-ipc-0..9`) with Sona's bundled official Discord Application ID, live "Listening" status with cover art and timestamps, silent reconnect backoff, optional paused state, and "Listen on YouTube Music" button.
- **ListenBrainz scrobbling**: profile-isolated token validation and secure credential storage, custom API base URL support (for self-hosted/Maloja servers), standard scrobble rules (`>= 30s` track and `>= 50%` or `>= 4 min` active listen time with seek-abuse protection and `" - Topic"` cleanup), and a profile-scoped SQLite offline retry queue.
- **Customizable Global Hotkeys**: native Win32 `RegisterHotKey` support (works unfocused and inside fullscreen games) for 8 actions (Play/Pause, Next, Previous, Volume Up, Volume Down, Mute, Like/Unlike, Show/Hide Sona) with an interactive shortcut recorder, duplicate/OS conflict warnings, and one-click reset.
- **WinGet packaging & unattended installer flags**: added silent install/uninstall switches (`--silent`, `/S`, `/SILENT`, `/VERYSILENT`) and `QuietUninstallString` to the Windows installer plus automated WinGet 1.9.0 manifest generation in `scripts/release.ps1` and `scripts/submit_winget.ps1`.

### Improved
- **Frameless transparent Lyrics preview**: removed the card box and border from the right sidebar's `Lyrics preview`, extended Sona's dynamic/ambient desktop backdrop seamlessly behind the transparent right sidebar, and added a soft top/bottom `ShaderMask` edge fade.
- **Settings organization**: reordered integration cards directly below General into **Global Hotkeys**, **Discord Rich Presence**, and **Integrations & Scrobbling**, and hid the redundant custom Discord App ID field when the bundled ID is active.
- **Settings storage reliability**: batched SQLite settings writes and coalesced concurrent reads to prevent cross-zone persistence stalls.

### Fixed
- **YouTube Music listening history**: preserved authenticated `WEB_REMIX` `playbackTracking` across anonymous `VISIONOS` audio fallbacks, added background authenticated tracking hydration (and fresh CPN refresh on cached replays), and normalized `s.youtube.com/api/stats/*` beacons to `music.youtube.com/api/stats/*` with full `WEB_REMIX` headers and resolved track duration.
- **Search bar first-Enter navigation**: stopped the global search bar from live-filtering `Home` (and other screens) into a partial filtered view while typing, added `NumpadEnter` support for dropdown suggestions, and ensured the first `Enter` navigates straight to `Search`.
- **Synced lyrics resolution (LRCLIB)**: prevented plain-only `/api/get` matches from short-circuiting synced `/api/search` lookups, stripped edition/soundtrack suffixes like `(From "...")` during fallback search, and automatically upgraded stale plain-only cached entries to synced lyrics once per session.

## [1.0.4] - 2026-12-23

### Added
- Hybrid fast-patch update system (`Sona-AppPatch-<version>.zip`, `Sona-Manifest-<version>.json`, and native rollback-safe `sona_updater.exe`): eligible updates download only the ~6 MB app payload instead of the full installer, verify every file's SHA-256 via Windows CNG, clean up stale assets, and automatically roll back if any check fails.
- Added a **Skip this version** action to the in-app update banner so a specific release stays skipped across restarts while newer future versions still notify normally.
- Added a post-update confirmation toast and a non-intrusive patch-failure recovery banner with one-click fallback to the full installer.

### Improved
- Cleaned up the in-app **What's new** dialog by stripping the `Verification & Security` section and everything below it so raw checksum blocks and PowerShell commands stay on GitHub Releases only.
- Added automatic zero-breakage fallback to the full `Sona-Setup-<version>.exe` installer whenever native runtime DLLs change, the install directory is not writable without elevation, or patch verification fails.

## [1.0.3] - 2026-12-23

### Improved
- Seamless `Song` / `Video` switching in Now Playing: while Now Playing is open on a video-capable track (outside Performance Mode), the muted video player now prewarms and plays in lockstep behind the album artwork so toggling to Video reveals the synced stream instantaneously without black loading delays.
- Kept the album cover smoothly visible beneath a subtle scrim during cold-start video frame lock (eliminating stark black loading screens) and reused the warm `libmpv` video player across track changes.
- Search `Videos` tab now displays results in a responsive vertical grid so loading additional pages reveals new videos immediately below rather than off-screen in a horizontal strip.
- Direct-link `Playing:` and link status banners now automatically dismiss after 5 seconds (while still supporting instant manual dismissal).

### Fixed
- Fixed `Load more results` in Search appearing broken or failing silently by ignoring non-pagination `reloadContinuationData` tokens, sending body-only continuation requests (avoiding double-encoded `%3D` tokens), and adding support for `continuationItemRenderer` and `onResponseReceivedCommands` pagination payloads.
- Fixed Search pagination deduplication, multi-shelf `All` continuation merging, empty intermediate page chaining, and inline error reporting when loading more results fails.
- Hardened `SettingsState.flushPendingPersistence()` against cross-zone shutdown stalls.

## [1.0.2] - 2026-12-23

### Added
- Home Quick Access now supports up to 3 pages of the 3x3 grid (up to 27 items) with top-right `<` and `>` navigation arrows matching Sona's shelf controls.

### Improved
- Removed pull-to-refresh gestures across Home, Explore, Library, Downloads, Statistics, and Playlist screens so manual refreshes happen exclusively via the top-right refresh button.
- Simplified the Settings Profile card by removing the redundant `Refresh Google Profile` button while keeping automatic Google profile synchronization active.
- Hardened the Windows installer against high-DPI scaling (125%-200%), multi-monitor DPI transitions, compact screens, and Chromium window occlusion.

### Fixed
- Fixed desktop player bar transport controls drifting off-center in fullscreen, when toggling Now Playing, and in Centered layout.
- Fixed a brief empty-state flash (`0s` / `0 sessions`) when switching between `All accounts` and an individual account in Listening Statistics.
- Fixed half of the Sona Windows installer window being clipped on high-DPI displays by scaling physical window bounds from logical DIPs and synchronizing WebView2 bounds and zoom factor.
- Fixed the installer's background silk-wave animation freezing or failing to start on Windows PCs with system animation effects disabled or Chromium native window occlusion active.

## [1.0.1] - 2026-12-23

### Improved
- Direct YouTube links (`youtu.be`, `/watch`, `/shorts`, `/live`, `/embed`, with tracking parameters such as `si=` stripped) now hydrate full track metadata (title, channel/artist, duration, artwork, and video flags) before playback via InnerTube with YouTube oEmbed fallback, and launch through the same queue and radio pipeline as Search results.
- Regular public YouTube videos opened via direct links now preserve start timestamps (`?t=`), refresh `UP NEXT` immediately, display the hydrated title in the link banner, and keep Windows media panel (SMTC) metadata in sync.

### Fixed
- Fixed direct YouTube links showing placeholder metadata (`Video <id>` / `Unknown artist`) and leaving `UP NEXT` stuck on the previous song's queue.
- Fixed `Song | Video` switching failing with `Video unavailable` (`Failed to open ... googlevideo.com`) on direct links and signed-in sessions by routing video playback cleanly through verified HLS streams and rejecting direct streams that fail unbounded range checks.
- Fixed the `Retry` button in Video mode to clear stale cached streams and fetch a fresh playable video URL instead of reopening a broken URL.
- Automatically upgraded previously cached local `'Video <id>'` placeholder entries in SQLite when hydrated metadata is resolved.

## [1.0.0] - 2026-12-21

### Added
- Native Windows x64 YouTube Music desktop player with custom obsidian UI, `Inter` typography, and Phosphor icons.
- Album-art dynamic accent theming plus 16 selectable static color themes, live beat-reactive Resonance visualizer, Shore home backdrop, and Performance mode.
- Switchable YouTube Music and Centered player bar layouts paired with compact text or cover-artwork sidebar layouts.
- Synchronized lyrics with optional queue-panel preview card, audio/video switching, 10-band real-time equalizer, calibrated low-volume curve, and loudness normalization.
- Playlist creation, privacy selection, shareable link copy, local image/animated GIF cover drag-and-drop, queue drag reordering, swipe-to-remove with Undo, and offline audio + companion video downloads.
- Multi-account Google Sign-In via Windows WebView2 with isolated preferences, local profile overrides, listening statistics, and per-account breakdown.
- Optional in-app Feedback modal backed by the `sona-feedback` Cloudflare Worker and automatic GitHub Releases update checker with SHA-256 verification.
- Custom self-contained Windows single-file installer (`Sona-Setup-1.0.0.exe`).
