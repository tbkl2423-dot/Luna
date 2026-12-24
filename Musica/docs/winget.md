# WinGet Distribution (`icbelle.Sona`)

Sona ships a single-file x64 per-user Windows installer (`Sona-Setup-<version>.exe`) with unattended silent installation and upgrade switches compatible with Windows Package Manager (`winget`).

## End-User Installation

Once published to `microsoft/winget-pkgs`, users can install or upgrade Sona with:

```powershell
winget install --id icbelle.Sona -e
winget upgrade --id icbelle.Sona -e
winget uninstall --id icbelle.Sona -e
```

## Supported Unattended Installer Switches

Both Sona's default `.NET 8` installer (`installer/sona_installer/Program.cs`) and the legacy Inno Setup fallback (`installer/sona_setup.iss`) support silent execution without interactive prompts or unexpected app relaunch:

- `/SILENT` / `/VERYSILENT` / `--silent` / `/S`: install or upgrade silently in the background (`%LOCALAPPDATA%\Programs\Sona`).
- `/CLOSEAPPLICATIONS`: close any running `Sona.exe` before upgrading.
- `/RESTARTAPPLICATIONS`: explicitly relaunch `Sona.exe` after upgrading (used by Sona's in-app updater; omitted by WinGet).
- Uninstall: `Sona-Uninstall.exe --uninstall --silent` (registered under `HKCU\...\Uninstall\Sona\QuietUninstallString`).

## Generating & Submitting Manifests

Every run of `scripts/release.ps1` (including `-DryRun`) automatically generates schema `1.9.0` multi-file manifests under:

```text
dist/winget/manifests/i/icbelle/Sona/<version>/
  icbelle.Sona.yaml
  icbelle.Sona.installer.yaml
  icbelle.Sona.locale.en-US.yaml
```

and runs `winget validate --manifest` automatically whenever `winget` is installed.

### One-Command Submission to `microsoft/winget-pkgs`

1. Install Microsoft's WingetCreate tool once (if not installed):
   ```powershell
   winget install --id Microsoft.WingetCreate -e
   ```
2. After publishing the GitHub Release (so the `Sona-Setup-<version>.exe` download URL is live), validate and open the PR automatically:
   ```powershell
   powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\submit_winget.ps1 -Version <version> -Submit
   ```
   To update an already-accepted package directly from the GitHub Release URL, you can also run:
   ```powershell
   wingetcreate update icbelle.Sona --version <version> --urls https://github.com/icbelle/sona/releases/download/v<version>/Sona-Setup-<version>.exe --submit
   ```
