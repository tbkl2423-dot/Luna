# Sona Notices

Copyright (C) 2026 Sona Contributors

Sona's own source code is licensed under the GNU General Public License, version 3 only (`GPL-3.0-only`). See [LICENSE](LICENSE). This program is distributed in the hope that it will be useful, but WITHOUT ANY WARRANTY; without even the implied warranty of MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.

## Additional Permission (GPL-3.0 Section 7 — Windows Platform Components)

As a special exception to GPL-3.0-only, the copyright holders of Sona grant permission to link, combine, and distribute Sona with the Microsoft Edge WebView2 SDK loader (`WebView2Loader.dll`), the Microsoft Windows SDK, and the Microsoft .NET desktop runtime (used by the standalone Windows installer), as well as to convey the resulting executables, provided that the remaining terms of GPL-3.0-only are obeyed for all other parts of the work.

## Third-Party Components & Corresponding Source

Third-party components retain their respective licenses:

- **Inter Font Family:** Distributed under the SIL Open Font License 1.1. See [assets/fonts/OFL.txt](assets/fonts/OFL.txt) in the source tree or `data/licenses/OFL.txt` in Windows builds.
- **Dart & Flutter Packages:** Full package notices are bundled in `data/flutter_assets/NOTICES.Z` and viewable inside the app via **Settings → About and updates → Open-source licenses**. Exact resolved versions are locked in `pubspec.lock`.
- **media_kit / libmpv / FFmpeg:** Windows builds bundle `libmpv-2.dll` (and `zlib.dll`) via `media_kit_libs_windows_video`. Corresponding upstream sources for the bundled libmpv/FFmpeg builds are published by the respective upstream projects:
  - `media_kit`: <https://github.com/media-kit/media-kit>
  - `mpv`: <https://github.com/mpv-player/mpv>
  - `FFmpeg`: <https://ffmpeg.org/download.html>
- **SQLite:** Public domain (`sqlite3.dll` via `sqlite3_flutter_libs`).
- **Microsoft Edge WebView2 & .NET 8 Runtime:** Separate Microsoft components governed by Microsoft's applicable redistributable terms.

The application license does not grant rights to third-party service content, recordings, or trademarks. YouTube, YouTube Music, and Google are trademarks of Google LLC.
