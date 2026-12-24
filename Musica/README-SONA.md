<div align="center">
  <img src="docs/sona-mark.svg" width="94" height="94" alt="Sona wave mark">
  <h1>Sona</h1>
  <p><strong>A native YouTube Music player for Windows with album-inspired themes and visuals that move to the beat.</strong></p>
  <p>
    <a href="LICENSE"><img alt="GPL-3.0-only" src="https://img.shields.io/badge/GPL--3.0-only-7956b7?style=flat-square"></a>
    <img alt="Windows x64" src="https://img.shields.io/badge/Windows-x64-1769ac?style=flat-square">
    <a href="https://github.com/icbelle/sona/releases/tag/v1.1.1"><img alt="v1.1.1" src="https://img.shields.io/badge/release-v1.1.1-207966?style=flat-square"></a>
  </p>
  <p>
    <strong><a href="https://github.com/icbelle/sona/releases/download/v1.1.1/Sona-Setup-1.1.1.exe">Download v1.1.1</a></strong>
    &nbsp; &middot; &nbsp; <a href="#install-and-verify">Verify the installer</a>
    &nbsp; &middot; &nbsp; <a href="CHANGELOG.md">Release notes</a>
    &nbsp; &middot; &nbsp; <a href="#build-from-source">Build from source</a>
  </p>
</div>

<p align="center">
  <img src="docs/media/sona-preview.gif" alt="Sona desktop player preview" width="820" />
</p>

## A player that takes its colors from the record

Album art sets the colors across Home, the player and the queue. Choose one of **16 static themes** if you prefer a consistent palette.

Pin up to nine tracks to the **3×3 Quick Access** grid on Home. Use **Pin to sidebar** to keep favorite playlists at the top.

<!-- clip: 01-home.mp4 | https://github.com/user-attachments/assets/REPLACE-01 -->

### Find your next track

Search with live suggestions, revisit your account's search history or paste a YouTube link. Browse **Explore** for new releases and select **Follow** on an artist's page to keep up with their music.

### From the first note to full screen

Open **Now Playing** to watch Resonance follow the beat in full screen. The wave holds still when you pause and picks up where it left off when you resume.

Live shader backgrounds target 30 FPS to keep motion smooth and GPU use low. For lighter playback, choose **Performance mode** or turn off live effects.

<!-- clip: 02-resonance.mp4 | https://github.com/user-attachments/assets/REPLACE-02 -->

### Choose where the controls live

The default **YouTube Music layout** keeps repeat and shuffle beside the volume control. The **Centered layout** groups them around Play and adds a lyrics shortcut. Pair either layout with a compact text sidebar or cover thumbnails.

The player bar appears when playback starts, stays visible on pause and hides when you clear the queue or sign out. Control playback from other apps with the Windows media panel (SMTC) or your keyboard's media keys.

<!-- clip: 03-layouts.mp4 | https://github.com/user-attachments/assets/REPLACE-03 -->

| Key | Action | Key | Action |
| --- | --- | --- | --- |
| **Space** | Play, pause, or resume last played track | **Ctrl + K** | Search |
| **Left / Right** | Seek five seconds | **Ctrl + Left / Right** | Previous or next track |
| **Up / Down** | Adjust volume (hold Shift for 0.5% steps at low volume) | **M** | Mute or unmute |
| **F11** | Toggle full screen | **Esc** | Close Now Playing or dismiss search |

## Listen closely

**Synced lyrics** highlight the current line as the song plays. Turn on **Lyrics preview** in the right-hand queue panel and click the live card to open the full lyrics. You can hide the card with the same toggle.

Switch between a song and its music video without leaving the player. Lyrics and videos vary by track, region and account.

<!-- clip: 04-lyrics.mp4 | https://github.com/user-attachments/assets/REPLACE-04 -->

**Audio output.** Switch between speakers and headphones in **Settings > Audio Output Device**. The logarithmic volume control gives you finer adjustments at low levels.

**Equalizer.** Pick a preset or tune ten bands from 31 Hz to 16 kHz in real time. Optional loudness normalization evens out volume changes between tracks.

<!-- clip: 05-equalizer.mp4 | https://github.com/user-attachments/assets/REPLACE-05 -->

## Build a playlist, then change your mind

Right-click tracks, playlists and cards to see available actions, or use the **⋮** menu. Add the current track to a playlist by dragging its cover onto the playlist.

**Playlist editor.** Choose **Private**, **Unlisted** or **Public** and copy the playlist link to share it. Drop an image or animated GIF onto the cover to personalize it in Sona. Your custom artwork stays on this device.

<!-- clip: 06-playlists.mp4 | https://github.com/user-attachments/assets/REPLACE-06 -->

**Up Next** offers mood filters such as **All**, **Deep Cuts**, **Popular**, **Familiar** and **Discover**. Drag tracks to reorder them, swipe to remove one or select **Undo** to bring it back. Use **+ Save** to turn the current queue into a playlist.

<!-- clip: 07-queue.mp4 | https://github.com/user-attachments/assets/REPLACE-07 -->

### Listen offline

Download a single track or choose **Download All** for an album or playlist. Pause, resume, cancel or retry transfers in the download queue. Play saved tracks and available companion videos offline.

## Keep each account separate

Switch between Google accounts with separate preferences and listening statistics. Give each profile a local display name and photo, or reset both to the Google defaults. Signing back in on the same device restores your settings and listening totals as long as you keep the local data.

**Statistics.** Rank tracks by listening time or play count, compare artists and explore daily and hourly patterns. Filter by account, view combined totals or browse **Recent Sessions** page by page.

**Clear all data** asks for confirmation before erasing local listening history and statistics across accounts. Your downloads, playlists and preferences stay in place.

<!-- clip: 08-statistics.mp4 | https://github.com/user-attachments/assets/REPLACE-08 -->

## Install and verify

1. On **Windows 10 or 11 x64**, make sure the [Microsoft Edge WebView2 Runtime](https://developer.microsoft.com/microsoft-edge/webview2/) is installed.
2. Download [Sona-Setup-1.1.1.exe](https://github.com/icbelle/sona/releases/download/v1.1.1/Sona-Setup-1.1.1.exe). In the download folder, run this PowerShell check.

```powershell
$expected = 'D30A381997EC0F9099DC684D37C629DB649198AB718B78E659BCF05CC28FA69D'
$actual = (Get-FileHash -Algorithm SHA256 -LiteralPath '.\Sona-Setup-1.1.1.exe').Hash
if ($actual -ne $expected) { throw 'Checksum mismatch. Do not run this installer.' }
'Checksum matches Sona v1.1.1'
```

**VirusTotal:** [Scan report](https://www.virustotal.com/gui/file/d30a381997ec0f9099dc684d37c629db649198ab718b78e659bcf05cc28fa69d)

3. If the checksum matches and you trust the source, run the installer. This build is **unsigned**. If Windows SmartScreen flags it as an unrecognized app, select **More info → Run anyway** to continue.
4. Open Sona and select **Continue with Google**.



**Updates.** Sona checks GitHub Releases automatically and lets you decide when to install. It verifies downloads against GitHub's SHA-256 digest when available and rejects mismatches. If the digest is missing, check the installer manually against the release notes.

## Privacy and feedback

- **On your PC.** Sona stores preferences, statistics, cached lyrics, custom covers and offline media in `%LOCALAPPDATA%\ytmusic_client` by default. Windows protects sign-in credentials through secure storage. Diagnostic logs may appear under `%LOCALAPPDATA%\Sona\Logs`.
- **Online.** Google sign-in uses WebView2, and search, streaming and library changes contact YouTube Music. Lyrics may come from LRCLIB. Update checks contact GitHub.
- **Listening history.** Control playback reporting in **Settings > Report to YouTube watch history**. Clearing local statistics leaves your YouTube history intact.
- **Feedback** is optional. In **Settings > Feedback**, leave the contact field blank to send an anonymous report. Sona never attaches account data, access tokens or listening history.

<a name="build-from-source"></a>
<details>
<summary><strong>Build from source</strong></summary>

On Windows x64, install Git, the Flutter SDK (Dart `^3.14.2`), Visual Studio with **Desktop development with C++**, the Windows SDK and WebView2. The `smtc_windows` plugin also requires Rust with the MSVC toolchain. The first build downloads native dependencies.

```powershell
git clone https://github.com/icbelle/sona.git
cd sona
git switch --detach v1.1.1
flutter doctor -v
flutter pub get
powershell -NoProfile -ExecutionPolicy Bypass -File .\tool\check.ps1
flutter build windows --release
```

Run `build\windows\x64\runner\Release\Sona.exe` with its support files in place. To produce `dist\Sona-Setup-1.1.1.exe`, install the .NET 8 SDK and run

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\tool\build_installer.ps1
```

See the [architecture](ARCHITECTURE.md), [contribution guide](CONTRIBUTING.md) and [security policy](SECURITY.md).

</details>

## License

Copyright (C) 2026 Sona Contributors. Sona is distributed under [GPL-3.0-only](LICENSE). [NOTICE.md](NOTICE.md) lists third-party licenses and the additional Windows platform permissions under Section 7.

Sona is an independent project unaffiliated with Google or YouTube. Use the service and its content in accordance with the applicable terms and your rights.
