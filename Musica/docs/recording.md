# Sona v1.0.0 / Capture guide

Record one 1920 x 1080 desktop at 60 fps. The [cut list](clip-plan.csv) uses seconds from the start of the file. Its example timing leaves two seconds before the first clip and three seconds between takes. Record at least 87 seconds or edit the start times before exporting.

Use a demo account, original artwork and material you have permission to show. Hide personal names, browser tabs, desktop notifications, private links and file paths. Turn off microphone and desktop audio. Keep the app playing for the visualizer. Inspect the raw recording for identifying information before making clips.

## Shot list

Keep the cursor still for the first and last half-second of each shot. Aim for a similar composition at both ends. Record the interaction in real time and leave the small details to the viewer. No captions or callouts inside the frame.

| File stem | In | Length | Action |
| --- | ---: | ---: | --- |
| 01-home | 2 | 7 s | Start with a warm cover on Home. Switch to a cool track, let the palette settle and return to the first track. |
| 02-resonance | 12 | 8 s | Use a steady beat in full-screen Now Playing. Pause for one second, resume and hold on the same view. |
| 03-layouts | 23 | 7 s | Keep the player visible in Settings. Switch to Centered, show the cover sidebar, then return to the starting layout. |
| 04-lyrics | 33 | 8 s | Follow two timed lines on a demo track. Scroll back and return to the active line. |
| 05-equalizer | 44 | 7 s | Adjust a band, switch presets and return to Flat. Keep the graph and play bar visible. |
| 06-playlists | 54 | 9 s | Open a demo playlist, drag an animated cover into the editor, show the privacy choices and cancel. Keep links and local paths private. |
| 07-queue | 66 | 7 s | Hold and move one track, swipe another out of the queue, use Undo, then restore the original order. |
| 08-statistics | 76 | 9 s | Use demo data. Toggle Time and Plays, inspect a daily bar, advance Recent Sessions and return. |

## Export

Install FFmpeg with libx264 and ffprobe on PATH, or pass `-FFmpegDirectory` with the location of both executables. From the repository root in PowerShell, run

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\tool\make_clips.ps1 -Recording ".\recordings\Sona capture.mp4"
```

Change `StartSeconds` in the CSV to match your take. Fractional seconds use a decimal point. Use whole durations of 5 to 10 seconds. For just one take, save the header and that row to a separate CSV and pass `-Plan .\recordings\take.csv`. Use `-Force` to replace existing exports.

Each file lands in `dist/clips/`. The script strips audio and source metadata, encodes 1080p60 H.264 with yuv420p and fast start, retries busy scenes at a lower bitrate, and checks the frame count and size. Each clip must be strictly smaller than 10,000,000 bytes. It does not crop the recording or hide personal details for you.

## Place the clips

1. Preview every cut on repeat locally. Check the first and last frames, legibility, any private content and the absence of audio.
2. Use an attachment upload in the private repository's GitHub editor to obtain a URL for each MP4. Check the repository's attachment access rules before uploading anything sensitive.
3. Replace the entire matching `<!-- clip: ... -->` comment in README.md with the generated GitHub asset URL on its own line, surrounded by blank lines. Keep the files out of Git.
4. Check the rendered README on desktop and mobile before publishing. Playback and looping depend on the viewer. If access changes when the repository goes public, confirm each attachment loads for signed-out visitors.
