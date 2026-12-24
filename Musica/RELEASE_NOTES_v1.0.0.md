# Sona v1.0.0

Sona brings YouTube Music to Windows in a native desktop player. Start with a song, open full-screen lyrics or build a queue for the rest of the day. Your library, sound settings and listening statistics follow the account you choose.

**[Download Sona-Setup-1.0.0.exe](https://github.com/icbelle/sona/releases/download/v1.0.0/Sona-Setup-1.0.0.exe)** · Windows 10/11 x64 · [Source at v1.0.0](https://github.com/icbelle/sona/tree/v1.0.0)

## What's in this release

- **Live visuals.** Let album artwork color the interface or choose one of 16 fixed themes. The full-screen visualizer follows the beat and freezes when you pause. Performance mode turns off live shaders.
- **Two player layouts.** Choose the default YouTube Music controls or the Centered layout. Pair either with text or cover thumbnails in the sidebar. The player bar appears with playback and hides when the queue is cleared.
- **Keyboard controls.** Press Space to play or pause, Ctrl + K to search, Left or Right to seek five seconds, and F11 to toggle full screen.
- **Lyrics and sound.** Follow synced lyrics, switch between audio and video, fine-tune ten EQ bands, and adjust low volumes with a calibrated curve and logarithmic dB trim. Optional loudness normalization smooths transitions between tracks.
- **Playlists and playback.** Reorder tracks by dragging, remove a queued track with a swipe and restore it with Undo. Edit privacy, copy playlist links, and drop a photo or animated GIF onto a local cover. Queue preloading prepares the next track. Offline playback includes companion videos when available.
- **Profiles and statistics.** Switch accounts and return to saved preferences and listening totals after signing back in on the same device. Compare time and play counts, review daily and hourly activity and page through Recent Sessions. Statistics > Clear all data asks for confirmation before deleting local listening history and statistics across accounts.
- **Optional feedback.** Settings > Feedback sends your category, message, optional contact details, app version and OS label via the feedback worker to Discord. It attaches no listening history, account credentials or logs.
- **Installation and updates.** The custom Windows installer bundles Sona and its audio meter. Sona checks GitHub Releases automatically, asks before installing and verifies downloads when GitHub supplies a SHA-256 digest.

## Install and verify

You need the Microsoft Edge WebView2 Runtime. Download the installer above and check the file in PowerShell before opening it.

```powershell
Get-FileHash -Algorithm SHA256 -LiteralPath .\Sona-Setup-1.0.0.exe
```

**SHA-256** for `Sona-Setup-1.0.0.exe` (115,466,897 bytes)

```text
0e25c9a28a4c31ac7c5e10d9fdc3f258e4a13b15c82bb939115afb22fcad6627
```

[View the VirusTotal report for this installer](https://www.virustotal.com/gui/file/0e25c9a28a4c31ac7c5e10d9fdc3f258e4a13b15c82bb939115afb22fcad6627?nocache=1)

If the hash differs, do not run the file. This build is unsigned and Windows SmartScreen may display a warning. After verifying the installer, run it and choose **Continue with Google** in Sona.

## Availability and license

Catalog access, synchronized lyrics and companion videos depend on the account, track and region. Custom covers and saved preferences are local to this device.

Sona is independent of Google and YouTube. See the [GPL-3.0-only license](https://github.com/icbelle/sona/blob/v1.0.0/LICENSE) and [third-party notices and platform permissions](https://github.com/icbelle/sona/blob/v1.0.0/NOTICE.md).
