[CmdletBinding()]
param(
  [switch]$SkipFlutterBuild,
  [switch]$LegacyInno
)

$ErrorActionPreference = 'Stop'
$repoRoot = Split-Path -Parent $PSScriptRoot

function Add-PayloadFiles($Archive, [string]$Root, [string]$Directory) {
  foreach ($item in Get-ChildItem -LiteralPath $Directory -Force) {
    if ($item.Attributes -band [IO.FileAttributes]::ReparsePoint) {
      throw "Unexpected link in Flutter release bundle: $($item.FullName)"
    }
    if ($item.PSIsContainer) {
      if ($Directory -eq $Root -and $item.Name -like '*.WebView2') {
        continue
      }
      Add-PayloadFiles $Archive $Root $item.FullName
    }
    else {
      $relative = $item.FullName.Substring($Root.Length + 1).Replace('\', '/')
      # Exclude legacy executable names and the build machine's native asset map.
      # Flutter reads the relocatable NativeAssetsManifest.json from data/flutter_assets.
      if ($relative -eq 'native_assets.json' -or $relative -eq 'ytmusic_client.exe') { continue }
      if ($relative -match '^data/flutter_assets/(shaders/[^/]+\.frag)$') {
        $shader = $Matches[1]
        if ($shader -notin @('shaders/ink_sparkle.frag', 'shaders/stretch_effect.frag') -and
            $shader -notin $appShaders) { continue }
      }
      if ($relative -match '(^|/)(Cookies|Login Data|IndexedDB|User Data|Session Storage|Local Storage|[^/]*Profiles|[^/]+\.WebView2)(/|$)|\.(log|har|db|db-shm|db-wal|sqlite3?|pdb|jsonl|env|dmp)$') {
        throw "Private or diagnostic file in release tree: $relative"
      }
      [void][IO.Compression.ZipFileExtensions]::CreateEntryFromFile(
        $Archive, $item.FullName, $relative, [IO.Compression.CompressionLevel]::Optimal)
    }
  }
}

Push-Location -LiteralPath $repoRoot
try {
  $pubspec = Get-Content -LiteralPath (Join-Path $repoRoot 'pubspec.yaml') -Raw
  if ($pubspec -notmatch '(?m)^version:[ \t]*([0-9]+\.[0-9]+\.[0-9]+(?:-[0-9A-Za-z.-]+)?)(\+[0-9A-Za-z.-]+)?[ \t]*(?:#[^\r\n]*)?\r?$') {
    throw 'Could not read the application version from pubspec.yaml.'
  }
  $installerVersion = $Matches[1]
  $appShaders = @([regex]::Matches($pubspec, '(?m)^\s*-\s+(shaders/[\w.-]+\.frag)\s*$') | ForEach-Object { $_.Groups[1].Value })
  if ($appShaders.Count -eq 0) { throw 'No application shaders declared.' }

  if (-not $SkipFlutterBuild) {
    $flutter = Get-Command flutter -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
    if (-not $flutter) {
      throw 'Flutter was not found on PATH or configured for this shell.'
    }

    & $flutter.Source build windows --release "--dart-define=SONA_APP_VERSION=$installerVersion"
    if ($LASTEXITCODE -ne 0) {
      throw "flutter build windows --release failed with exit code $LASTEXITCODE."
    }
  }

  $releaseExe = Join-Path $repoRoot 'build\windows\x64\runner\Release\Sona.exe'
  if (-not (Test-Path -LiteralPath $releaseExe -PathType Leaf)) {
    throw "Windows release executable not found at $releaseExe."
  }

  $meter = Join-Path (Split-Path -Parent $releaseExe) 'SonaAudioMeter.exe'
  if (-not (Test-Path -LiteralPath $meter -PathType Leaf) -or (Get-Item -LiteralPath $meter).Length -eq 0) {
    throw 'SonaAudioMeter.exe is missing or empty. Rebuild the Windows release.'
  }

  $updater = Join-Path (Split-Path -Parent $releaseExe) 'sona_updater.exe'
  if (-not (Test-Path -LiteralPath $updater -PathType Leaf) -or (Get-Item -LiteralPath $updater).Length -eq 0) {
    throw 'sona_updater.exe is missing or empty. Rebuild the Windows release.'
  }

  if (-not $LegacyInno) {
    $dotnet = Get-Command dotnet.exe -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
    if (-not $dotnet) {
      throw 'Install the .NET SDK with winget install --id Microsoft.DotNet.SDK.8 -e'
    }
    $project = Join-Path $repoRoot 'installer\sona_installer'
    $payload = Join-Path $project 'payload.zip'
    $dist = Join-Path $repoRoot 'dist'
    $null = New-Item -Type Directory -Path $dist -Force
    $stage = Join-Path $dist ('.publish-' + [Guid]::NewGuid().ToString('N'))
    $null = New-Item -Type Directory -Path $stage
    try {
      Add-Type -AssemblyName System.IO.Compression
      Add-Type -AssemblyName System.IO.Compression.FileSystem
      $zip = Join-Path $stage 'payload.zip'
      $archive = [IO.Compression.ZipFile]::Open($zip, [IO.Compression.ZipArchiveMode]::Create)
      try {
        $release = Split-Path -Parent $releaseExe
        Add-PayloadFiles $archive $release $release
      }
      finally {
        $archive.Dispose()
      }
      $bundle = [IO.Compression.ZipFile]::OpenRead($zip)
      try {
        foreach ($asset in @('Sona.exe', 'data/app.so', 'data/licenses/LICENSE', 'data/licenses/OFL.txt', 'data/licenses/NOTICE.md') + @($appShaders | ForEach-Object { "data/flutter_assets/$_" })) {
          $required = $bundle.GetEntry($asset)
          if (-not $required -or $required.Length -eq 0) { throw "Missing or empty release asset: $asset" }
        }
        $entry = $bundle.GetEntry('SonaAudioMeter.exe')
        if (-not $entry -or $entry.Length -ne (Get-Item -LiteralPath $meter).Length) {
          throw 'The installer payload does not contain the Release audio meter.'
        }
        $updaterEntry = $bundle.GetEntry('sona_updater.exe')
        if (-not $updaterEntry -or $updaterEntry.Length -ne (Get-Item -LiteralPath $updater).Length) {
          throw 'The installer payload does not contain the Release patch updater.'
        }
      }
      finally { $bundle.Dispose() }
      Move-Item -LiteralPath $zip -Destination $payload -Force

      & $dotnet.Source publish (Join-Path $project 'SonaInstaller.csproj') -c Release -o $stage "/p:Version=$installerVersion"
      if ($LASTEXITCODE -ne 0) {
        throw "dotnet publish failed with exit code $LASTEXITCODE."
      }

      $standalone = Get-Item -LiteralPath (Join-Path $stage 'SonaInstaller.exe')
      if ($standalone.Length -le 0 -or @(Get-ChildItem -LiteralPath $stage -Force).Count -ne 1) {
        throw 'dotnet publish did not produce exactly one standalone installer.'
      }
      Move-Item -LiteralPath $standalone.FullName -Destination (Join-Path $dist "Sona-Setup-$installerVersion.exe") -Force
    }
    finally {
      $resolved = (Resolve-Path -LiteralPath $stage).ProviderPath
      if ([IO.Path]::GetDirectoryName($resolved) -eq $dist) {
        Remove-Item -LiteralPath $resolved -Recurse -Force
      }
    }
  }
  else {
    $compiler = Get-Command ISCC.exe -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
    $compilerPath = $compiler.Source
    if (-not $compilerPath) {
      $installRoots = @(
        ${env:ProgramFiles(x86)}
        $env:ProgramFiles
        $(if ($env:LOCALAPPDATA) { Join-Path $env:LOCALAPPDATA 'Programs' })
      )
      $compilerPath = $installRoots |
        Where-Object { $_ } |
        ForEach-Object { Join-Path $_ 'Inno Setup 6\ISCC.exe' } |
        Where-Object { Test-Path -LiteralPath $_ -PathType Leaf } |
        Select-Object -First 1
    }
    if (-not $compilerPath) {
      Write-Host 'Install Inno Setup 6 with: winget install --id JRSoftware.InnoSetup -e'
      exit 1
    }

    & $compilerPath "/DMyAppVersion=$installerVersion" (Join-Path $repoRoot 'installer\sona_setup.iss')
    if ($LASTEXITCODE -ne 0) {
      throw "ISCC.exe failed with exit code $LASTEXITCODE."
    }
  }

  $installer = Get-Item -LiteralPath (Join-Path $repoRoot "dist\Sona-Setup-$installerVersion.exe")
  if ($installer.Length -le 0) {
    throw "The installer is empty: $($installer.FullName)"
  }
  Write-Host ('{0} ({1:F2} MB)' -f $installer.FullName, ($installer.Length / 1000000))
}
finally {
  Pop-Location
}
