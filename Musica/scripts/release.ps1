<#
.SYNOPSIS
  Deterministic end-to-end release pipeline for Sona (Windows x64).

.DESCRIPTION
  Automates Sona releases from version synchronization through verification,
  Windows release compilation, installer packaging, SHA-256 generation,
  VirusTotal API v3 malware scanning (supporting files > 32 MB via upload_url),
  README/checksum updates, Git commit & tag, and GitHub Release creation.

  Requires environment variable VT_API_KEY (never hardcode or commit API keys).
  Creates a Draft GitHub Release by default unless -Publish is specified.

.PARAMETER Version
  Explicit semantic version to release (e.g. "1.0.1" or "1.1.0-beta.1").
  Mutually exclusive with -Bump.

.PARAMETER Bump
  Automatic semantic version increment derived from pubspec.yaml:
  "patch", "minor", or "major". Mutually exclusive with -Version.

.PARAMETER NotesFile
  Path to a Markdown file containing the user-facing release notes (e.g.
  Added / Improved / Fixed). Required for live runs; optional with -DryRun.

.PARAMETER Publish
  Publish the GitHub Release immediately instead of creating a Draft release.

.PARAMETER DryRun
  Validate prerequisites, verify version file patterns, and print every planned
  action and release-notes preview without mutating files, building, calling
  VirusTotal, committing, tagging, or touching GitHub.

.PARAMETER LegacyInno
  Package the installer with Inno Setup 6 (ISCC.exe + installer\sona_setup.iss)
  instead of Sona's default custom .NET 8 single-file installer.

.PARAMETER SkipTests
  Skip running tool\check.ps1 after syncing version files.

.PARAMETER AllowDirty
  Allow uncommitted working-tree changes outside CHANGELOG.md.

.PARAMETER ForceRescan
  Upload the installer to VirusTotal even if a completed report already exists
  for the same SHA-256 hash.

.PARAMETER VtPollIntervalSeconds
  Seconds between VirusTotal analysis status polls (default: 20, safely under
  the free API 4 requests/minute quota).

.PARAMETER VtTimeoutSeconds
  Maximum seconds to wait for VirusTotal analysis completion (default: 900).

.EXAMPLE
  powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\release.ps1 -Version 1.0.1 -DryRun

.EXAMPLE
  powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\release.ps1 -Bump patch -NotesFile .\dist\notes.md

.EXAMPLE
  powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\release.ps1 -Version 1.0.1 -NotesFile .\dist\notes.md -Publish
#>

[CmdletBinding(DefaultParameterSetName = 'ByVersion')]
param(
  [Parameter(ParameterSetName = 'ByVersion', Mandatory = $true)]
  [string]$Version,

  [Parameter(ParameterSetName = 'ByBump', Mandatory = $true)]
  [ValidateSet('patch', 'minor', 'major')]
  [string]$Bump,

  [string]$NotesFile,
  [switch]$Publish,
  [switch]$DryRun,
  [switch]$LegacyInno,
  [switch]$SkipTests,
  [switch]$AllowDirty,
  [switch]$ForceRescan,
  [int]$VtPollIntervalSeconds = 20,
  [int]$VtTimeoutSeconds = 900
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

# Ensure TLS 1.2 for VirusTotal API v3 on Windows PowerShell 5.1.
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12

$repoRoot = Split-Path -Parent $PSScriptRoot
$utf8NoBom = New-Object System.Text.UTF8Encoding($false)
$invariant = [System.Globalization.CultureInfo]::InvariantCulture

function Format-Inv {
  param(
    [string]$Format,
    [object[]]$Values
  )
  return [string]::Format($invariant, $Format, $Values)
}

function Write-Step {
  param([string]$Message)
  Write-Host "`n==> $Message" -ForegroundColor Cyan
}

function Write-CheckLine {
  param(
    [ValidateSet('PASS', 'FAIL', 'WARN', 'INFO')][string]$Status,
    [string]$Label,
    [string]$Detail
  )
  $color = switch ($Status) {
    'PASS' { 'Green' }
    'FAIL' { 'Red' }
    'WARN' { 'Yellow' }
    default { 'Gray' }
  }
  Write-Host ("  [{0}] {1}: {2}" -f $Status, $Label, $Detail) -ForegroundColor $color
}

function Write-Utf8NoBom {
  param(
    [string]$Path,
    [string]$Content
  )
  [System.IO.File]::WriteAllText($Path, $Content, $utf8NoBom)
}

function Resolve-InnoCompiler {
  $cmd = Get-Command ISCC.exe -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
  if ($cmd) { return $cmd.Source }

  $roots = @(
    ${env:ProgramFiles(x86)},
    $env:ProgramFiles,
    $(if ($env:LOCALAPPDATA) { Join-Path $env:LOCALAPPDATA 'Programs' })
  )
  foreach ($root in $roots) {
    if (-not $root) { continue }
    $candidate = Join-Path $root 'Inno Setup 6\ISCC.exe'
    if (Test-Path -LiteralPath $candidate -PathType Leaf) {
      return $candidate
    }
  }
  return $null
}

function Parse-SemVer {
  param([string]$Raw)
  $clean = $Raw.Trim()
  if ($clean.StartsWith('v') -or $clean.StartsWith('V')) {
    $clean = $clean.Substring(1)
  }
  if ($clean -notmatch '^([0-9]+)\.([0-9]+)\.([0-9]+)(?:-([0-9A-Za-z.-]+))?$') {
    throw "Invalid semantic version '$Raw'. Expected format: MAJOR.MINOR.PATCH (optional -prerelease), e.g. 1.0.1."
  }
  return [PSCustomObject]@{
    Full       = $clean
    Major      = [int]$Matches[1]
    Minor      = [int]$Matches[2]
    Patch      = [int]$Matches[3]
    PreRelease = $(if ($Matches[4]) { $Matches[4] } else { $null })
    IsPre      = [bool]$Matches[4]
  }
}

function Read-CurrentPubspecVersion {
  param([string]$PubspecPath)
  $raw = [System.IO.File]::ReadAllText($PubspecPath)
  if ($raw -notmatch '(?m)^version:[ \t]*([0-9]+\.[0-9]+\.[0-9]+(?:-[0-9A-Za-z.-]+)?)(?:\+([0-9]+))?[ \t]*(?:#[^\r\n]*)?\r?$') {
    throw "Could not parse version from $PubspecPath."
  }
  $sem = Parse-SemVer $Matches[1]
  $build = if ($Matches[2]) { [int]$Matches[2] } else { 0 }
  return [PSCustomObject]@{
    Version = $sem.Full
    Major   = $sem.Major
    Minor   = $sem.Minor
    Patch   = $sem.Patch
    Build   = $build
    RawLine = $Matches[0].Trim()
  }
}

function Resolve-TargetVersion {
  param(
    [PSCustomObject]$Current,
    [string]$ExplicitVersion,
    [string]$BumpKind
  )
  if ($ExplicitVersion) {
    $parsed = Parse-SemVer $ExplicitVersion
  }
  else {
    $maj = $Current.Major
    $min = $Current.Minor
    $pat = $Current.Patch
    switch ($BumpKind) {
      'major' { $maj++; $min = 0; $pat = 0 }
      'minor' { $min++; $pat = 0 }
      'patch' { $pat++ }
      default { throw "Unsupported bump kind: $BumpKind" }
    }
    $parsed = Parse-SemVer ("$maj.$min.$pat")
  }

  $nextBuild = $Current.Build + 1
  return [PSCustomObject]@{
    Version    = $parsed.Full
    Major      = $parsed.Major
    Minor      = $parsed.Minor
    Patch      = $parsed.Patch
    PreRelease = $parsed.PreRelease
    IsPre      = $parsed.IsPre
    Build      = $nextBuild
    PubspecVer = "$($parsed.Full)+$nextBuild"
    Tag        = "v$($parsed.Full)"
  }
}

function Replace-StrictRegex {
  param(
    [string]$Content,
    [string]$Pattern,
    [string]$Replacement,
    [string]$FileLabel
  )
  $regex = New-Object System.Text.RegularExpressions.Regex($Pattern, [System.Text.RegularExpressions.RegexOptions]::Multiline)
  $matchesFound = $regex.Matches($Content)
  if ($matchesFound.Count -lt 1) {
    throw "Version sync pattern did not match in ${FileLabel}: $Pattern"
  }
  return $regex.Replace($Content, $Replacement)
}

function Update-VersionedFiles {
  param(
    [string]$Root,
    [PSCustomObject]$Target,
    [switch]$CheckOnly
  )

  $targets = @(
    @{
      RelPath = 'pubspec.yaml'
      Edits   = @(
        @{
          Pattern     = '^version:[ \t]*[0-9]+\.[0-9]+\.[0-9]+(?:-[0-9A-Za-z.-]+)?(?:\+[0-9A-Za-z.-]+)?'
          Replacement = "version: $($Target.PubspecVer)"
        }
      )
    },
    @{
      RelPath = 'lib\core\update\update_config.dart'
      Edits   = @(
        @{
          Pattern     = "(?<=const kAppVersion = String\.fromEnvironment\(\r?\n\s*'SONA_APP_VERSION',\r?\n\s*defaultValue: ')[^']+(?=',)"
          Replacement = $Target.Version
        }
      )
    },
    @{
      RelPath = 'installer\sona_setup.iss'
      Edits   = @(
        @{
          Pattern     = '(#define\s+MyAppVersion\s+")[^"]+(")'
          Replacement = "`${1}$($Target.Version)`${2}"
        }
      )
    },
    @{
      RelPath = 'windows\runner\Runner.rc'
      Edits   = @(
        @{
          Pattern     = '(#define\s+VERSION_AS_NUMBER\s+)[0-9]+,[0-9]+,[0-9]+,[0-9]+'
          Replacement = "`${1}$($Target.Major),$($Target.Minor),$($Target.Patch),$($Target.Build)"
        },
        @{
          Pattern     = '(#define\s+VERSION_AS_STRING\s+")[^"]+(")'
          Replacement = "`${1}$($Target.Version)`${2}"
        }
      )
    },
    @{
      RelPath = 'test\core\update\update_service_test.dart'
      Edits   = @(
        @{
          Pattern     = "(test\('Default updater config targets icbelle/sona at )[^']+(')"
          Replacement = "`${1}$($Target.Version)`${2}"
        },
        @{
          Pattern     = "(expect\(kAppVersion,\s*')[^']+('\);)"
          Replacement = "`${1}$($Target.Version)`${2}"
        }
      )
    }
  )

  $modified = New-Object System.Collections.Generic.List[string]
  foreach ($entry in $targets) {
    $fullPath = Join-Path $Root $entry.RelPath
    if (-not (Test-Path -LiteralPath $fullPath -PathType Leaf)) {
      throw "Expected versioned file not found: $($entry.RelPath)"
    }
    $original = [System.IO.File]::ReadAllText($fullPath)
    $updated = $original
    foreach ($edit in $entry.Edits) {
      $updated = Replace-StrictRegex -Content $updated -Pattern $edit.Pattern -Replacement $edit.Replacement -FileLabel $entry.RelPath
    }
    if ($CheckOnly) {
      Write-CheckLine -Status 'PASS' -Label $entry.RelPath -Detail "Ready to sync -> $($Target.Version)"
    }
    else {
      if ($updated -ne $original) {
        Write-Utf8NoBom -Path $fullPath -Content $updated
        $modified.Add($entry.RelPath)
      }
      Write-CheckLine -Status 'PASS' -Label $entry.RelPath -Detail "Updated -> $($Target.Version)"
    }
  }
  return $modified
}

function Update-ReadmeVerification {
  param(
    [string]$Root,
    [PSCustomObject]$Target,
    [string]$Sha256Upper,
    [string]$VtUrl,
    [switch]$CheckOnly
  )

  $readmePath = Join-Path $Root 'README.md'
  if (-not (Test-Path -LiteralPath $readmePath -PathType Leaf)) {
    return $false
  }
  $original = [System.IO.File]::ReadAllText($readmePath)
  $updated = $original
  $ver = $Target.Version
  $tag = $Target.Tag
  $shaLower = $Sha256Upper.ToLowerInvariant()

  $badgeTag = $tag.Replace('-', '--')
  $updated = [regex]::Replace($updated, 'releases/tag/v[0-9]+\.[0-9]+\.[0-9]+(?:-[0-9A-Za-z.-]+)?', "releases/tag/$tag")
  $updated = [regex]::Replace($updated, 'alt="v[0-9]+\.[0-9]+\.[0-9]+(?:-[0-9A-Za-z.-]+)?"', "alt=""$tag""")
  $updated = [regex]::Replace($updated, 'badge/release-v[0-9]+\.[0-9]+\.[0-9]+(?:--?[0-9A-Za-z.-]+)?-(?=[0-9A-Fa-f]{6}\b)', "badge/release-$badgeTag-")
  $updated = [regex]::Replace($updated, 'releases/download/v[0-9]+\.[0-9]+\.[0-9]+(?:-[0-9A-Za-z.-]+)?/Sona-Setup-[0-9]+\.[0-9]+\.[0-9]+(?:-[0-9A-Za-z.-]+)?\.exe', "releases/download/$tag/Sona-Setup-$ver.exe")
  $updated = [regex]::Replace($updated, 'Download v[0-9]+\.[0-9]+\.[0-9]+(?:-[0-9A-Za-z.-]+)?', "Download $tag")
  $updated = [regex]::Replace($updated, 'Sona-Setup-[0-9]+\.[0-9]+\.[0-9]+(?:-[0-9A-Za-z.-]+)?\.exe', "Sona-Setup-$ver.exe")
  $updated = [regex]::Replace($updated, "Checksum matches Sona v[0-9]+\.[0-9]+\.[0-9]+(?:-[0-9A-Za-z.-]+)?", "Checksum matches Sona $tag")
  $updated = [regex]::Replace($updated, 'git switch --detach v[0-9]+\.[0-9]+\.[0-9]+(?:-[0-9A-Za-z.-]+)?', "git switch --detach $tag")
  $updated = [regex]::Replace($updated, 'href="RELEASE_NOTES_v[0-9]+\.[0-9]+\.[0-9]+(?:-[0-9A-Za-z.-]+)?\.md"', 'href="CHANGELOG.md"')
  if ($Sha256Upper) {
    $updated = [regex]::Replace($updated, "\`$expected = '[0-9A-Fa-f]{64}'", "`$expected = '$Sha256Upper'")
  }
  if ($VtUrl) {
    $updated = [regex]::Replace($updated, 'https://www\.virustotal\.com/gui/file/[0-9a-fA-F]{64}(?:\?[^\)\s"]+)?', "https://www.virustotal.com/gui/file/$shaLower")
  }

  if ($CheckOnly) {
    Write-CheckLine -Status 'PASS' -Label 'README.md' -Detail "Ready to sync badge, download links, SHA-256, and VirusTotal link -> $tag"
    return $true
  }

  if ($updated -ne $original) {
    Write-Utf8NoBom -Path $readmePath -Content $updated
    Write-CheckLine -Status 'PASS' -Label 'README.md' -Detail "Updated download links, SHA-256, and VirusTotal report -> $tag"
    return $true
  }
  return $false
}

function Convert-VtStats {
  param(
    [object]$StatsObject,
    [string]$Sha256Lower
  )
  $malicious = 0
  $suspicious = 0
  $undetected = 0
  $harmless = 0
  $timeout = 0
  $failure = 0

  if ($StatsObject) {
    if ($StatsObject.PSObject.Properties['malicious']) { $malicious = [int]$StatsObject.malicious }
    if ($StatsObject.PSObject.Properties['suspicious']) { $suspicious = [int]$StatsObject.suspicious }
    if ($StatsObject.PSObject.Properties['undetected']) { $undetected = [int]$StatsObject.undetected }
    if ($StatsObject.PSObject.Properties['harmless']) { $harmless = [int]$StatsObject.harmless }
    if ($StatsObject.PSObject.Properties['timeout']) { $timeout = [int]$StatsObject.timeout }
    if ($StatsObject.PSObject.Properties['failure']) { $failure = [int]$StatsObject.failure }
  }

  $totalEngines = $malicious + $suspicious + $undetected + $harmless
  return [PSCustomObject]@{
    Malicious    = $malicious
    Suspicious   = $suspicious
    Undetected   = $undetected
    Harmless     = $harmless
    Timeout      = $timeout
    Failure      = $failure
    TotalEngines = $totalEngines
    Score        = "$malicious/$totalEngines"
    ReportUrl    = "https://www.virustotal.com/gui/file/$Sha256Lower"
  }
}

function Invoke-VtApiGet {
  param(
    [System.Net.Http.HttpClient]$Client,
    [string]$Url,
    [string]$ApiKey
  )
  $req = New-Object System.Net.Http.HttpRequestMessage([System.Net.Http.HttpMethod]::Get, $Url)
  $req.Headers.Add('x-apikey', $ApiKey)
  $req.Headers.Add('Accept', 'application/json')
  try {
    $resp = $Client.SendAsync($req).GetAwaiter().GetResult()
    $statusCode = [int]$resp.StatusCode
    $body = $resp.Content.ReadAsStringAsync().GetAwaiter().GetResult()
    $resp.Dispose()
    return [PSCustomObject]@{
      StatusCode = $statusCode
      Body       = $body
    }
  }
  finally {
    $req.Dispose()
  }
}

function Invoke-VirusTotalScan {
  param(
    [string]$FilePath,
    [string]$Sha256Lower,
    [string]$ApiKey,
    [switch]$ForceNewScan,
    [int]$PollIntervalSeconds = 20,
    [int]$TimeoutSeconds = 900
  )

  Add-Type -AssemblyName System.Net.Http
  $client = New-Object System.Net.Http.HttpClient
  $client.Timeout = [TimeSpan]::FromMinutes(15)

  try {
    $fileInfo = Get-Item -LiteralPath $FilePath
    $sizeBytes = $fileInfo.Length
    $directLimitBytes = 32 * 1024 * 1024
    $maxVtBytes = 650 * 1024 * 1024

    if ($sizeBytes -gt $maxVtBytes) {
      throw "Installer size ($sizeBytes bytes) exceeds VirusTotal API v3 650 MB maximum."
    }

    # Reuse existing completed scan when the exact SHA-256 was already analyzed.
    if (-not $ForceNewScan) {
      Write-Host "  Checking VirusTotal for existing report ($Sha256Lower)..."
      $existing = Invoke-VtApiGet -Client $client -Url "https://www.virustotal.com/api/v3/files/$Sha256Lower" -ApiKey $ApiKey
      if ($existing.StatusCode -eq 200) {
        $parsed = $existing.Body | ConvertFrom-Json
        $stats = $parsed.data.attributes.last_analysis_stats
        $converted = Convert-VtStats -StatsObject $stats -Sha256Lower $Sha256Lower
        if ($converted.TotalEngines -gt 0) {
          Write-Host "  Found existing completed VirusTotal report: $($converted.Score) detections."
          return $converted
        }
      }
      elseif ($existing.StatusCode -eq 401 -or $existing.StatusCode -eq 403) {
        throw "VirusTotal rejected VT_API_KEY (HTTP $($existing.StatusCode)). Verify your API key."
      }
    }

    $uploadUrl = 'https://www.virustotal.com/api/v3/files'
    if ($sizeBytes -gt $directLimitBytes) {
      Write-Host (Format-Inv '  Installer is {0:F2} MiB (> 32 MiB); requesting VirusTotal large-file upload URL...' @($sizeBytes / 1MB))
      $urlResp = Invoke-VtApiGet -Client $client -Url 'https://www.virustotal.com/api/v3/files/upload_url' -ApiKey $ApiKey
      if ($urlResp.StatusCode -lt 200 -or $urlResp.StatusCode -ge 300) {
        throw "Failed to obtain VirusTotal large-file upload URL (HTTP $($urlResp.StatusCode)): $($urlResp.Body)"
      }
      $urlJson = $urlResp.Body | ConvertFrom-Json
      $uploadUrl = [string]$urlJson.data
      if ([string]::IsNullOrWhiteSpace($uploadUrl)) {
        throw 'VirusTotal returned an empty upload_url.'
      }
    }

    Write-Host (Format-Inv '  Uploading {0} ({1:F2} MiB) to VirusTotal...' @($fileInfo.Name, ($sizeBytes / 1MB)))
    # Use unbuffered HttpWebRequest with an explicit Content-Length and clean
    # unquoted multipart boundary: VirusTotal's App Engine large-file endpoint
    # rejects chunked transfer-encoding and .NET MultipartFormDataContent's
    # quoted boundary / RFC-5987 filename* headers with HTTP 400.
    $boundary = '----SonaVtUpload' + [Guid]::NewGuid().ToString('N')
    $headerText = "--$boundary`r`n" +
      "Content-Disposition: form-data; name=`"file`"; filename=`"$($fileInfo.Name)`"`r`n" +
      "Content-Type: application/octet-stream`r`n`r`n"
    $footerText = "`r`n--$boundary--`r`n"
    $headerBytes = [System.Text.Encoding]::ASCII.GetBytes($headerText)
    $footerBytes = [System.Text.Encoding]::ASCII.GetBytes($footerText)

    $webReq = [System.Net.HttpWebRequest]([System.Net.WebRequest]::Create($uploadUrl))
    $webReq.Method = 'POST'
    $webReq.Timeout = 15 * 60 * 1000
    $webReq.ReadWriteTimeout = 15 * 60 * 1000
    $webReq.AllowWriteStreamBuffering = $false
    $webReq.SendChunked = $false
    $webReq.Headers.Add('x-apikey', $ApiKey)
    $webReq.Accept = 'application/json'
    $webReq.ContentType = "multipart/form-data; boundary=$boundary"
    $webReq.ContentLength = [int64]$headerBytes.Length + [int64]$sizeBytes + [int64]$footerBytes.Length

    $fileStream = [System.IO.File]::OpenRead($FilePath)
    try {
      $reqStream = $webReq.GetRequestStream()
      try {
        $reqStream.Write($headerBytes, 0, $headerBytes.Length)
        $fileStream.CopyTo($reqStream, 1048576)
        $reqStream.Write($footerBytes, 0, $footerBytes.Length)
        $reqStream.Flush()
      }
      finally {
        $reqStream.Dispose()
      }
    }
    finally {
      $fileStream.Dispose()
    }

    $uploadStatus = 0
    $uploadBody = ''
    try {
      $webResp = [System.Net.HttpWebResponse]$webReq.GetResponse()
      try {
        $uploadStatus = [int]$webResp.StatusCode
        $reader = New-Object System.IO.StreamReader($webResp.GetResponseStream(), [System.Text.Encoding]::UTF8)
        try {
          $uploadBody = $reader.ReadToEnd()
        }
        finally {
          $reader.Dispose()
        }
      }
      finally {
        $webResp.Dispose()
      }
    }
    catch [System.Net.WebException] {
      $errResp = $_.Exception.Response
      if ($errResp -is [System.Net.HttpWebResponse]) {
        $uploadStatus = [int]$errResp.StatusCode
        $reader = New-Object System.IO.StreamReader($errResp.GetResponseStream(), [System.Text.Encoding]::UTF8)
        try {
          $uploadBody = $reader.ReadToEnd()
        }
        finally {
          $reader.Dispose()
          $errResp.Dispose()
        }
      }
      else {
        throw
      }
    }
    if ($uploadStatus -lt 200 -or $uploadStatus -ge 300) {
      throw "VirusTotal upload failed (HTTP $uploadStatus): $uploadBody"
    }

    $uploadParsed = $uploadBody | ConvertFrom-Json
    $analysisId = [string]$uploadParsed.data.id
    if ([string]::IsNullOrWhiteSpace($analysisId)) {
      throw 'VirusTotal upload succeeded without returning an analysis ID.'
    }
    Write-Host "  Upload accepted. Polling analysis $analysisId..."

    $deadline = (Get-Date).AddSeconds($TimeoutSeconds)
    $startedAt = Get-Date
    while ((Get-Date) -lt $deadline) {
      Start-Sleep -Seconds $PollIntervalSeconds
      $elapsed = [int]((Get-Date) - $startedAt).TotalSeconds
      $poll = Invoke-VtApiGet -Client $client -Url "https://www.virustotal.com/api/v3/analyses/$analysisId" -ApiKey $ApiKey
      if ($poll.StatusCode -eq 429) {
        Write-Host "  [VT] Rate-limited (HTTP 429) at ${elapsed}s; waiting 30s..." -ForegroundColor Yellow
        Start-Sleep -Seconds 30
        continue
      }
      if ($poll.StatusCode -lt 200 -or $poll.StatusCode -ge 300) {
        throw "VirusTotal poll failed (HTTP $($poll.StatusCode)): $($poll.Body)"
      }

      $pollJson = $poll.Body | ConvertFrom-Json
      $status = [string]$pollJson.data.attributes.status
      Write-Host "  [VT] Status: $status (${elapsed}s elapsed)"
      if ($status -eq 'completed') {
        $result = Convert-VtStats -StatsObject $pollJson.data.attributes.stats -Sha256Lower $Sha256Lower
        if ($result.TotalEngines -le 0) {
          # Occasionally /analyses completes before stats finish propagating; read /files/{sha256}.
          Start-Sleep -Seconds 5
          $fallback = Invoke-VtApiGet -Client $client -Url "https://www.virustotal.com/api/v3/files/$Sha256Lower" -ApiKey $ApiKey
          if ($fallback.StatusCode -eq 200) {
            $fbJson = $fallback.Body | ConvertFrom-Json
            $result = Convert-VtStats -StatsObject $fbJson.data.attributes.last_analysis_stats -Sha256Lower $Sha256Lower
          }
        }
        return $result
      }
    }

    throw "Timed out waiting for VirusTotal analysis after $TimeoutSeconds seconds. Check manually: https://www.virustotal.com/gui/file/$Sha256Lower"
  }
  finally {
    $client.Dispose()
  }
}

function Build-CombinedReleaseNotes {
  param(
    [string]$BaseNotes,
    [PSCustomObject]$Target,
    [string]$InstallerName,
    [long]$InstallerSizeBytes,
    [string]$Sha256Upper,
    [PSCustomObject]$VtResult,
    [string]$PatchName = '',
    [long]$PatchSizeBytes = 0,
    [string]$PatchSha256Upper = '',
    [string]$ManifestName = ''
  )

  $sizeMb = Format-Inv '{0:N2}' @($InstallerSizeBytes / 1MB)
  $sizeBytesFormatted = Format-Inv '{0:N0}' @($InstallerSizeBytes)
  $vtSummary = if ($VtResult.Suspicious -gt 0) {
    "$($VtResult.Score) malicious ($($VtResult.Suspicious) suspicious)"
  }
  else {
    "$($VtResult.Score) detections"
  }

  $patchLines = ''
  if ($PatchName -and $PatchSizeBytes -gt 0 -and $PatchSha256Upper) {
    $patchMb = Format-Inv '{0:N2}' @($PatchSizeBytes / 1MB)
    $patchBytesFormatted = Format-Inv '{0:N0}' @($PatchSizeBytes)
    $patchLines = "`n- **Fast Patch:** ``$PatchName`` ($patchMb MiB / $patchBytesFormatted bytes)`n- **Fast Patch SHA-256:** ``$PatchSha256Upper``"
    if ($ManifestName) {
      $patchLines += "`n- **Update Manifest:** ``$ManifestName``"
    }
  }

  $securitySection = @"
## Verification & Security

- **Installer:** ``$InstallerName`` ($sizeMb MiB / $sizeBytesFormatted bytes)
- **SHA-256:** ``$Sha256Upper``$patchLines
- **VirusTotal:** $vtSummary — [View full scan report]($($VtResult.ReportUrl))

Verify the downloaded installer in PowerShell before running it:

``````powershell
`$expected = '$Sha256Upper'
`$actual = (Get-FileHash -Algorithm SHA256 -LiteralPath '.\$InstallerName').Hash
if (`$actual -ne `$expected) { throw 'Checksum mismatch. Do not run this installer.' }
'Checksum matches Sona $($Target.Tag)'
``````

> **Note:** This Windows build is unsigned. If Windows SmartScreen displays a warning after the SHA-256 checksum matches, choose **More info -> Run anyway**. Requires the [Microsoft Edge WebView2 Runtime](https://developer.microsoft.com/microsoft-edge/webview2/).
"@

  return ($BaseNotes.Trim() + "`n`n" + $securitySection.Trim() + "`n")
}

function Test-IsPatchScopedFile {
  param([string]$RelativeSlash)
  $lower = $RelativeSlash.ToLowerInvariant()
  if ($lower -eq 'sona.exe' -or
      $lower -eq 'sonaaudiometer.exe' -or
      $lower -eq 'sona_updater.exe' -or
      $lower -eq 'data/app.so') {
    return $true
  }
  if ($lower.StartsWith('data/flutter_assets/') -or $lower.StartsWith('data/licenses/')) {
    return $true
  }
  return $false
}

function Get-ReleaseBundleFiles {
  param(
    [string]$ReleaseDir,
    [string[]]$AppShaders
  )

  $resolvedRoot = (Resolve-Path -LiteralPath $ReleaseDir).ProviderPath.TrimEnd('\', '/')
  $results = New-Object System.Collections.Generic.List[PSCustomObject]

  function Visit-Dir([string]$Dir) {
    foreach ($item in Get-ChildItem -LiteralPath $Dir -Force) {
      if ($item.Attributes -band [IO.FileAttributes]::ReparsePoint) {
        throw "Unexpected link in Flutter release bundle: $($item.FullName)"
      }
      if ($item.PSIsContainer) {
        if ($Dir -eq $resolvedRoot -and $item.Name -like '*.WebView2') {
          continue
        }
        Visit-Dir $item.FullName
      }
      else {
        $relative = $item.FullName.Substring($resolvedRoot.Length + 1).Replace('\', '/')
        if ($relative -eq 'native_assets.json' -or $relative -eq 'ytmusic_client.exe') {
          continue
        }
        if ($relative -match '^data/flutter_assets/(shaders/[^/]+\.frag)$') {
          $shader = $Matches[1]
          if ($shader -notin @('shaders/ink_sparkle.frag', 'shaders/stretch_effect.frag') -and
              $shader -notin $AppShaders) {
            continue
          }
        }
        if ($relative -match '(^|/)(Cookies|Login Data|IndexedDB|User Data|Session Storage|Local Storage|[^/]*Profiles|[^/]+\.WebView2)(/|$)|\.(log|har|db|db-shm|db-wal|sqlite3?|pdb|jsonl|env|dmp)$') {
          throw "Private or diagnostic file in release tree: $relative"
        }
        $results.Add([PSCustomObject]@{
          FullPath      = $item.FullName
          RelativeSlash = $relative
          Size          = [int64]$item.Length
        })
      }
    }
  }

  Visit-Dir $resolvedRoot
  return @($results | Sort-Object -Property RelativeSlash)
}

function Build-HybridPatchArtifacts {
  param(
    [string]$ReleaseDir,
    [string]$PubspecPath,
    [PSCustomObject]$Target,
    [string]$DistDir,
    [string]$FullInstallerName,
    [string]$FullInstallerSha256Lower,
    [int64]$FullInstallerSizeBytes
  )

  if (-not (Test-Path -LiteralPath $ReleaseDir -PathType Container)) {
    throw "Windows release bundle directory not found: $ReleaseDir"
  }

  $pubspecRaw = [System.IO.File]::ReadAllText($PubspecPath)
  $appShaders = @([regex]::Matches($pubspecRaw, '(?m)^\s*-\s+(shaders/[\w.-]+\.frag)\s*$') | ForEach-Object { $_.Groups[1].Value })
  if ($appShaders.Count -eq 0) {
    throw 'No application shaders declared in pubspec.yaml.'
  }

  $bundleFiles = Get-ReleaseBundleFiles -ReleaseDir $ReleaseDir -AppShaders $appShaders
  if ($bundleFiles.Count -eq 0) {
    throw "No release files found in $ReleaseDir."
  }

  $null = New-Item -ItemType Directory -Path $DistDir -Force
  $patchName = "Sona-AppPatch-$($Target.Version).zip"
  $manifestName = "Sona-Manifest-$($Target.Version).json"
  $patchZipPath = Join-Path $DistDir $patchName
  $patchChecksumPath = "$patchZipPath.sha256"
  $manifestPath = Join-Path $DistDir $manifestName
  $tempZipPath = "$patchZipPath.tmp-$([Guid]::NewGuid().ToString('N'))"

  Add-Type -AssemblyName System.IO.Compression
  Add-Type -AssemblyName System.IO.Compression.FileSystem

  $runtimeFilesMap = [ordered]@{}
  $patchFilesMap = [ordered]@{}

  $archive = [IO.Compression.ZipFile]::Open($tempZipPath, [IO.Compression.ZipArchiveMode]::Create)
  try {
    foreach ($entry in $bundleFiles) {
      $shaLower = (Get-FileHash -Algorithm SHA256 -LiteralPath $entry.FullPath).Hash.ToLowerInvariant()
      $meta = [ordered]@{
        sha256 = $shaLower
        size   = [int64]$entry.Size
      }
      if (Test-IsPatchScopedFile -RelativeSlash $entry.RelativeSlash) {
        $patchFilesMap[$entry.RelativeSlash] = $meta
        [void][IO.Compression.ZipFileExtensions]::CreateEntryFromFile(
          $archive,
          $entry.FullPath,
          $entry.RelativeSlash,
          [IO.Compression.CompressionLevel]::Optimal
        )
      }
      else {
        $runtimeFilesMap[$entry.RelativeSlash] = $meta
      }
    }
  }
  catch {
    $archive.Dispose()
    Remove-Item -LiteralPath $tempZipPath -Force -ErrorAction SilentlyContinue
    throw
  }
  $archive.Dispose()

  foreach ($requiredPatch in @('Sona.exe', 'SonaAudioMeter.exe', 'sona_updater.exe', 'data/app.so')) {
    if (-not $patchFilesMap.Contains($requiredPatch)) {
      Remove-Item -LiteralPath $tempZipPath -Force -ErrorAction SilentlyContinue
      throw "Required patch file missing from release bundle: $requiredPatch"
    }
  }
  foreach ($requiredRuntime in @('flutter_windows.dll', 'libmpv-2.dll', 'data/icudtl.dat')) {
    if (-not $runtimeFilesMap.Contains($requiredRuntime)) {
      Remove-Item -LiteralPath $tempZipPath -Force -ErrorAction SilentlyContinue
      throw "Required runtime file missing from release bundle: $requiredRuntime"
    }
  }

  Move-Item -LiteralPath $tempZipPath -Destination $patchZipPath -Force
  $patchItem = Get-Item -LiteralPath $patchZipPath
  $patchShaUpper = (Get-FileHash -Algorithm SHA256 -LiteralPath $patchZipPath).Hash.ToUpperInvariant()
  $patchShaLower = $patchShaUpper.ToLowerInvariant()
  Write-Utf8NoBom -Path $patchChecksumPath -Content ("$patchShaLower  $patchName`n")

  $manifestObj = [ordered]@{
    schemaVersion      = 1
    version            = $Target.Version
    runtimeFiles       = $runtimeFilesMap
    patchFiles         = $patchFilesMap
    patchAsset         = [ordered]@{
      name   = $patchName
      sha256 = $patchShaLower
      size   = [int64]$patchItem.Length
    }
    fullInstallerAsset = [ordered]@{
      name   = $FullInstallerName
      sha256 = $FullInstallerSha256Lower
      size   = [int64]$FullInstallerSizeBytes
    }
  }
  $manifestJson = ($manifestObj | ConvertTo-Json -Depth 6) + "`n"
  Write-Utf8NoBom -Path $manifestPath -Content $manifestJson

  return [PSCustomObject]@{
    PatchName          = $patchName
    PatchZipPath       = $patchZipPath
    PatchChecksumPath  = $patchChecksumPath
    PatchSizeBytes     = [int64]$patchItem.Length
    PatchSha256Upper   = $patchShaUpper
    PatchSha256Lower   = $patchShaLower
    ManifestName       = $manifestName
    ManifestPath       = $manifestPath
    RuntimeFileCount   = $runtimeFilesMap.Count
    PatchFileCount     = $patchFilesMap.Count
  }
}

function Build-WinGetManifests {
  param(
    [PSCustomObject]$Target,
    [string]$DistDir,
    [string]$InstallerName,
    [string]$Sha256Upper
  )

  $schemaVersion = '1.9.0'
  $pkgId = 'icbelle.Sona'
  $manifestDir = Join-Path $DistDir ("winget\manifests\i\icbelle\Sona\$($Target.Version)")
  $null = New-Item -ItemType Directory -Path $manifestDir -Force

  $installerUrl = "https://github.com/icbelle/sona/releases/download/$($Target.Tag)/$InstallerName"
  $releaseNotesUrl = "https://github.com/icbelle/sona/releases/tag/$($Target.Tag)"

  $versionYaml = @"
# Created using scripts/release.ps1
# yaml-language-server: `$schema=https://aka.ms/winget-manifest.version.$schemaVersion.schema.json

PackageIdentifier: $pkgId
PackageVersion: $($Target.Version)
DefaultLocale: en-US
ManifestType: version
ManifestVersion: $schemaVersion
"@

  $installerYaml = @"
# Created using scripts/release.ps1
# yaml-language-server: `$schema=https://aka.ms/winget-manifest.installer.$schemaVersion.schema.json

PackageIdentifier: $pkgId
PackageVersion: $($Target.Version)
Platform:
- Windows.Desktop
MinimumOSVersion: 10.0.19041.0
InstallerType: exe
Scope: user
InstallModes:
- interactive
- silent
InstallerSwitches:
  Silent: /VERYSILENT /CLOSEAPPLICATIONS
  SilentWithProgress: /SILENT /CLOSEAPPLICATIONS
  Upgrade: /VERYSILENT /CLOSEAPPLICATIONS
UpgradeBehavior: install
AppsAndFeaturesEntries:
- DisplayName: Sona
  Publisher: Sona
  DisplayVersion: $($Target.Version)
  InstallerType: exe
Installers:
- Architecture: x64
  InstallerUrl: $installerUrl
  InstallerSha256: $Sha256Upper
ManifestType: installer
ManifestVersion: $schemaVersion
"@

  $localeYaml = @"
# Created using scripts/release.ps1
# yaml-language-server: `$schema=https://aka.ms/winget-manifest.defaultLocale.$schemaVersion.schema.json

PackageIdentifier: $pkgId
PackageVersion: $($Target.Version)
PackageLocale: en-US
Publisher: icbelle
PublisherUrl: https://github.com/icbelle/sona
PublisherSupportUrl: https://github.com/icbelle/sona/issues
PackageName: Sona
PackageUrl: https://github.com/icbelle/sona
License: GPL-3.0-only
LicenseUrl: https://github.com/icbelle/sona/blob/main/LICENSE
ShortDescription: Native Windows desktop client for YouTube Music with gapless playback, synced lyrics, 10-band EQ, Discord RPC, and scrobbling.
Tags:
- music
- youtube-music
- audio-player
- media-player
- lyrics
- equalizer
- scrobbling
ReleaseNotesUrl: $releaseNotesUrl
ManifestType: defaultLocale
ManifestVersion: $schemaVersion
"@

  $versionFile = Join-Path $manifestDir "$pkgId.yaml"
  $installerFile = Join-Path $manifestDir "$pkgId.installer.yaml"
  $localeFile = Join-Path $manifestDir "$pkgId.locale.en-US.yaml"

  Write-Utf8NoBom -Path $versionFile -Content ($versionYaml.Replace("`r`n", "`n").TrimEnd() + "`n")
  Write-Utf8NoBom -Path $installerFile -Content ($installerYaml.Replace("`r`n", "`n").TrimEnd() + "`n")
  Write-Utf8NoBom -Path $localeFile -Content ($localeYaml.Replace("`r`n", "`n").TrimEnd() + "`n")

  return [PSCustomObject]@{
    ManifestDir   = $manifestDir
    VersionFile   = $versionFile
    InstallerFile = $installerFile
    LocaleFile    = $localeFile
    SchemaVersion = $schemaVersion
  }
}

function Invoke-WinGetManifestValidation {
  param(
    [string]$ManifestDir,
    [switch]$FatalOnError
  )

  $wingetCmd = Get-Command winget -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
  if (-not $wingetCmd) {
    Write-CheckLine -Status 'WARN' -Label 'winget validate' -Detail 'winget CLI not found on PATH; skipping local schema validation.'
    return $true
  }

  $prevPref = $ErrorActionPreference
  $ErrorActionPreference = 'Continue'
  $validateOut = @(& $wingetCmd.Source validate --manifest $ManifestDir 2>&1)
  $validateExit = $LASTEXITCODE
  $ErrorActionPreference = $prevPref

  if ($validateExit -eq 0) {
    Write-CheckLine -Status 'PASS' -Label 'winget validate' -Detail "Manifests valid ($ManifestDir)"
    return $true
  }

  $joined = ($validateOut | ForEach-Object { $_.ToString() }) -join ' | '
  Write-CheckLine -Status 'FAIL' -Label 'winget validate' -Detail $joined
  if ($FatalOnError) {
    throw "winget validate failed with exit code ${validateExit}: $joined"
  }
  return $false
}

Push-Location -LiteralPath $repoRoot
try {
  $pubspecPath = Join-Path $repoRoot 'pubspec.yaml'
  $current = Read-CurrentPubspecVersion -PubspecPath $pubspecPath
  $target = Resolve-TargetVersion -Current $current -ExplicitVersion $Version -BumpKind $Bump

  Write-Step ("Sona Release Pipeline ({0} -> {1}, build +{2}, mode: {3}{4})" -f `
    $current.Version, `
    $target.Version, `
    $target.Build, `
    $(if ($Publish) { 'Publish' } else { 'Draft' }), `
    $(if ($DryRun) { ', DRY-RUN' } else { '' }))

  # ---------------------------------------------------------------------------
  # 1. Pre-flight checks
  # ---------------------------------------------------------------------------
  Write-Step 'Pre-flight checks'
  $blockers = New-Object System.Collections.Generic.List[string]

  # 1a. Git
  $gitCmd = Get-Command git -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
  if ($gitCmd) {
    Write-CheckLine -Status 'PASS' -Label 'git' -Detail $gitCmd.Source
  }
  else {
    Write-CheckLine -Status 'FAIL' -Label 'git' -Detail 'Not found on PATH.'
    $blockers.Add('Install Git and ensure git.exe is on PATH.')
  }

  # 1b. Flutter
  $flutterCmd = Get-Command flutter -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
  if ($flutterCmd) {
    Write-CheckLine -Status 'PASS' -Label 'flutter' -Detail $flutterCmd.Source
  }
  else {
    Write-CheckLine -Status 'FAIL' -Label 'flutter' -Detail 'Not found on PATH.'
    $blockers.Add('Install Flutter SDK and ensure flutter is on PATH.')
  }

  # 1c. Installer toolchain (.NET 8 SDK for Sona custom installer + Inno Setup 6 ISCC.exe)
  $dotnetCmd = Get-Command dotnet -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
  $isccPath = Resolve-InnoCompiler
  if (-not $LegacyInno) {
    if ($dotnetCmd) {
      Write-CheckLine -Status 'PASS' -Label 'dotnet' -Detail "$($dotnetCmd.Source) (custom Sona installer)"
    }
    else {
      Write-CheckLine -Status 'FAIL' -Label 'dotnet' -Detail 'Not found on PATH (required for tool\build_installer.ps1).'
      $blockers.Add('Install .NET 8 SDK: winget install --id Microsoft.DotNet.SDK.8 -e')
    }
    if ($isccPath) {
      Write-CheckLine -Status 'PASS' -Label 'Inno Setup (ISCC.exe)' -Detail "$isccPath (optional fallback ready)"
    }
    else {
      Write-CheckLine -Status 'WARN' -Label 'Inno Setup (ISCC.exe)' -Detail 'Not found (only required if -LegacyInno is passed).'
    }
  }
  else {
    if ($isccPath) {
      Write-CheckLine -Status 'PASS' -Label 'Inno Setup (ISCC.exe)' -Detail $isccPath
    }
    else {
      Write-CheckLine -Status 'FAIL' -Label 'Inno Setup (ISCC.exe)' -Detail 'Not found on PATH or standard Inno Setup 6 directories.'
      $blockers.Add('Install Inno Setup 6: winget install --id JRSoftware.InnoSetup -e')
    }
  }

  # 1d. GitHub CLI (gh) + authentication
  $ghCmd = Get-Command gh -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
  if (-not $ghCmd) {
    Write-CheckLine -Status 'FAIL' -Label 'GitHub CLI (gh)' -Detail 'Not found on PATH.'
    $blockers.Add('Install GitHub CLI: winget install --id GitHub.cli -e')
  }
  else {
    $prevPref = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    $ghOut = & $ghCmd.Source auth status 2>&1
    $ghExit = $LASTEXITCODE
    $ErrorActionPreference = $prevPref
    if ($ghExit -eq 0) {
      Write-CheckLine -Status 'PASS' -Label 'GitHub CLI (gh)' -Detail "$($ghCmd.Source) (authenticated)"
    }
    else {
      Write-CheckLine -Status 'FAIL' -Label 'GitHub CLI (gh)' -Detail 'Not authenticated. Run: gh auth login'
      $blockers.Add('Authenticate GitHub CLI before releasing: gh auth login')
    }
  }

  # 1e. VirusTotal API key (environment only — never hardcoded)
  $vtApiKey = $env:VT_API_KEY
  if ([string]::IsNullOrWhiteSpace($vtApiKey)) {
    $vtApiKey = [System.Environment]::GetEnvironmentVariable('VT_API_KEY', 'User')
  }
  if (-not [string]::IsNullOrWhiteSpace($vtApiKey)) {
    Write-CheckLine -Status 'PASS' -Label 'VT_API_KEY' -Detail 'Present in environment (redacted)'
  }
  else {
    Write-CheckLine -Status 'FAIL' -Label 'VT_API_KEY' -Detail 'Missing. Set $env:VT_API_KEY in your shell session before releasing.'
    $blockers.Add('Set VirusTotal API key in your shell: $env:VT_API_KEY = "<your-virustotal-api-key>"')
  }

  # 1f. Git branch, remote, tag uniqueness, and clean working tree
  $branchOut = @(& git rev-parse --abbrev-ref HEAD 2>$null)
  $branchExit = $LASTEXITCODE
  $currentBranch = if ($branchOut.Count -gt 0) { ([string]$branchOut[0]).Trim() } else { '' }
  if ($branchExit -ne 0 -or [string]::IsNullOrWhiteSpace($currentBranch) -or $currentBranch -eq 'HEAD') {
    Write-CheckLine -Status 'FAIL' -Label 'git branch' -Detail 'Detached HEAD or invalid git repository.'
    $blockers.Add('Checkout a branch (e.g. main) before releasing.')
  }
  else {
    Write-CheckLine -Status 'PASS' -Label 'git branch' -Detail $currentBranch
  }

  $originOut = @(& git remote get-url origin 2>$null)
  $originExit = $LASTEXITCODE
  $originUrl = if ($originOut.Count -gt 0) { ([string]$originOut[0]).Trim() } else { '' }
  if ($originExit -ne 0 -or [string]::IsNullOrWhiteSpace($originUrl)) {
    Write-CheckLine -Status 'FAIL' -Label 'git origin' -Detail 'No origin remote configured.'
    $blockers.Add('Configure git remote origin pointing to the GitHub repository.')
  }
  else {
    Write-CheckLine -Status 'PASS' -Label 'git origin' -Detail $originUrl
  }

  & git rev-parse --verify --quiet "refs/tags/$($target.Tag)" *> $null
  if ($LASTEXITCODE -eq 0) {
    Write-CheckLine -Status 'FAIL' -Label 'git tag' -Detail "Tag $($target.Tag) already exists locally."
    $blockers.Add("Tag $($target.Tag) already exists. Choose a newer version.")
  }
  else {
    Write-CheckLine -Status 'PASS' -Label 'git tag' -Detail "$($target.Tag) is available"
  }

  $porcelain = @(& git status --porcelain)
  $unexpectedDirty = @($porcelain | Where-Object {
      $_ -and ($_.Substring(3).Trim() -ne 'CHANGELOG.md')
    })
  if ($unexpectedDirty.Count -gt 0 -and -not $AllowDirty) {
    Write-CheckLine -Status $(if ($DryRun) { 'WARN' } else { 'FAIL' }) -Label 'git working tree' -Detail "$($unexpectedDirty.Count) uncommitted change(s) outside CHANGELOG.md (use -AllowDirty to override)."
    if (-not $DryRun) {
      $blockers.Add('Commit or stash pending changes (only CHANGELOG.md may be pre-edited) or pass -AllowDirty.')
    }
  }
  else {
    $dirtyNote = if ($porcelain.Count -eq 0) { 'Clean' } else { 'Only CHANGELOG.md modified (expected)' }
    Write-CheckLine -Status 'PASS' -Label 'git working tree' -Detail $dirtyNote
  }

  # 1g. Release notes file
  $baseNotes = ''
  if ($NotesFile) {
    if (-not (Test-Path -LiteralPath $NotesFile -PathType Leaf)) {
      Write-CheckLine -Status 'FAIL' -Label 'NotesFile' -Detail "Not found: $NotesFile"
      $blockers.Add("Provide an existing Markdown file via -NotesFile.")
    }
    else {
      $baseNotes = [System.IO.File]::ReadAllText((Resolve-Path -LiteralPath $NotesFile).ProviderPath).Trim()
      if ([string]::IsNullOrWhiteSpace($baseNotes)) {
        Write-CheckLine -Status 'FAIL' -Label 'NotesFile' -Detail "File is empty: $NotesFile"
        $blockers.Add('Release notes file must not be empty.')
      }
      else {
        Write-CheckLine -Status 'PASS' -Label 'NotesFile' -Detail "$NotesFile ($($baseNotes.Length) chars)"
      }
    }
  }
  elseif ($DryRun) {
    $baseNotes = "### Added`n- Placeholder release notes preview for $($target.Tag)."
    Write-CheckLine -Status 'INFO' -Label 'NotesFile' -Detail 'Not provided (using placeholder text for -DryRun preview)'
  }
  else {
    Write-CheckLine -Status 'FAIL' -Label 'NotesFile' -Detail 'Missing. Pass -NotesFile <path> containing generated Markdown release notes.'
    $blockers.Add('Pass -NotesFile <path> with the drafted release notes.')
  }

  # ---------------------------------------------------------------------------
  # 2. Validate / sync version files
  # ---------------------------------------------------------------------------
  Write-Step 'Version synchronization check'
  $null = Update-VersionedFiles -Root $repoRoot -Target $target -CheckOnly
  $null = Update-ReadmeVerification -Root $repoRoot -Target $target -Sha256Upper ('0' * 64) -VtUrl '' -CheckOnly

  $distDir = Join-Path $repoRoot 'dist'
  $releaseDir = Join-Path $repoRoot 'build\windows\x64\runner\Release'
  $installerName = "Sona-Setup-$($target.Version).exe"
  $installerPath = Join-Path $distDir $installerName
  $checksumPath = "$installerPath.sha256"
  $patchName = "Sona-AppPatch-$($target.Version).zip"
  $patchZipPath = Join-Path $distDir $patchName
  $patchChecksumPath = "$patchZipPath.sha256"
  $manifestName = "Sona-Manifest-$($target.Version).json"
  $manifestPath = Join-Path $distDir $manifestName
  $combinedNotesPath = Join-Path $distDir "release-notes-$($target.Tag).md"

  if ($DryRun) {
    Write-Step 'DRY-RUN Execution Plan (no git-tracked files modified, nothing uploaded or pushed)'
    Write-Host "  1. Sync version -> $($target.Version) (pubspec: $($target.PubspecVer)) across:"
    Write-Host '       - pubspec.yaml'
    Write-Host '       - lib\core\update\update_config.dart'
    Write-Host '       - installer\sona_setup.iss'
    Write-Host '       - windows\runner\Runner.rc'
    Write-Host '       - test\core\update\update_service_test.dart'
    if (-not $SkipTests) {
      Write-Host '  2. Run quality gate: powershell -NoProfile -ExecutionPolicy Bypass -File .\tool\check.ps1'
    }
    else {
      Write-Host '  2. Quality gate skipped (-SkipTests)'
    }
    $pkgCmd = if ($LegacyInno) {
      'powershell -NoProfile -ExecutionPolicy Bypass -File .\tool\build_installer.ps1 -LegacyInno'
    }
    else {
      'powershell -NoProfile -ExecutionPolicy Bypass -File .\tool\build_installer.ps1'
    }
    Write-Host "  3. Build Windows release & package installer: $pkgCmd"
    Write-Host "       -> $installerPath"
    Write-Host "  4. Compute SHA-256 checksum -> $checksumPath"
    Write-Host "  5. Build hybrid fast-patch artifacts:"
    Write-Host "       -> $patchZipPath"
    Write-Host "       -> $patchChecksumPath"
    Write-Host "       -> $manifestPath"
    Write-Host '  6. Scan full installer via VirusTotal API v3:'
    Write-Host '       - Check GET /api/v3/files/<sha256> first (unless -ForceRescan)'
    Write-Host '       - If > 32 MB: GET /api/v3/files/upload_url -> stream multipart upload'
    Write-Host '       - If <= 32 MB: POST /api/v3/files -> stream multipart upload'
    Write-Host "       - Poll GET /api/v3/analyses/{id} every ${VtPollIntervalSeconds}s (timeout ${VtTimeoutSeconds}s)"
    Write-Host '       - Abort before committing/publishing if malicious > 0'
    Write-Host '  7. Update README.md links/checksum/VirusTotal URL & write combined release notes:'
    Write-Host "       -> $combinedNotesPath"
    Write-Host "  8. Git commit ('Release $($target.Tag)'), annotated tag $($target.Tag), push origin $currentBranch + $($target.Tag)"
    $draftFlag = if ($Publish) { '' } else { ' --draft' }
    $preFlag = if ($target.IsPre) { ' --prerelease' } else { '' }
    Write-Host "  9. gh release create $($target.Tag) `"$installerPath`" `"$checksumPath`" `"$patchZipPath`" `"$patchChecksumPath`" `"$manifestPath`" --title `"Sona $($target.Tag)`" --notes-file `"$combinedNotesPath`"$draftFlag$preFlag"
    Write-Host "  10. Generate & validate WinGet manifests under dist\winget\manifests\i\icbelle\Sona\$($target.Version)\"

    $dryWingetSha = '0' * 64
    if (Test-Path -LiteralPath $installerPath -PathType Leaf) {
      $dryWingetSha = (Get-FileHash -Algorithm SHA256 -LiteralPath $installerPath).Hash.ToUpperInvariant()
    }
    Write-Step 'DRY-RUN WinGet Manifest Generation (into gitignored dist\winget\)'
    $dryWinget = Build-WinGetManifests `
      -Target $target `
      -DistDir $distDir `
      -InstallerName $installerName `
      -Sha256Upper $dryWingetSha
    Write-CheckLine -Status 'PASS' -Label 'WinGet manifests' -Detail "$($dryWinget.ManifestDir) (schema $($dryWinget.SchemaVersion))"
    $null = Invoke-WinGetManifestValidation -ManifestDir $dryWinget.ManifestDir -FatalOnError

    $dryPatchResult = $null
    $dryUpdaterExe = Join-Path $releaseDir 'sona_updater.exe'
    $drySonaExe = Join-Path $releaseDir 'Sona.exe'
    if ((Test-Path -LiteralPath $drySonaExe -PathType Leaf) -and (Test-Path -LiteralPath $dryUpdaterExe -PathType Leaf)) {
      Write-Step 'DRY-RUN Hybrid Patch Artifact Preview (generated into gitignored dist\)'
      $dryFullSha = '0' * 64
      $dryFullSize = [int64]0
      if (Test-Path -LiteralPath $installerPath -PathType Leaf) {
        $dryFullItem = Get-Item -LiteralPath $installerPath
        $dryFullSha = (Get-FileHash -Algorithm SHA256 -LiteralPath $installerPath).Hash.ToLowerInvariant()
        $dryFullSize = [int64]$dryFullItem.Length
      }
      $dryPatchResult = Build-HybridPatchArtifacts `
        -ReleaseDir $releaseDir `
        -PubspecPath $pubspecPath `
        -Target $target `
        -DistDir $distDir `
        -FullInstallerName $installerName `
        -FullInstallerSha256Lower $dryFullSha `
        -FullInstallerSizeBytes $dryFullSize
      Write-CheckLine -Status 'PASS' -Label $dryPatchResult.PatchName -Detail (Format-Inv '{0:N2} MiB ({1} patch files, {2} runtime files excluded)' @(($dryPatchResult.PatchSizeBytes / 1MB), $dryPatchResult.PatchFileCount, $dryPatchResult.RuntimeFileCount))
      Write-CheckLine -Status 'PASS' -Label $dryPatchResult.ManifestName -Detail $dryPatchResult.ManifestPath
    }
    else {
      Write-CheckLine -Status 'WARN' -Label 'Hybrid patch dry-run' -Detail 'Skipped generating dist\ patch artifacts because Release bundle (Sona.exe / sona_updater.exe) is not built yet.'
    }

    $previewVt = [PSCustomObject]@{
      Malicious    = 0
      Suspicious   = 0
      TotalEngines = 60
      Score        = '0/60'
      ReportUrl    = 'https://www.virustotal.com/gui/file/<sha256-lowercase>'
    }
    $previewNotes = Build-CombinedReleaseNotes `
      -BaseNotes $baseNotes `
      -Target $target `
      -InstallerName $installerName `
      -InstallerSizeBytes 115490000 `
      -Sha256Upper '<COMPUTED-SHA256-UPPERCASE>' `
      -VtResult $previewVt `
      -PatchName $patchName `
      -PatchSizeBytes $(if ($dryPatchResult) { $dryPatchResult.PatchSizeBytes } else { 6200000 }) `
      -PatchSha256Upper $(if ($dryPatchResult) { $dryPatchResult.PatchSha256Upper } else { '<COMPUTED-PATCH-SHA256-UPPERCASE>' }) `
      -ManifestName $manifestName

    Write-Step 'DRY-RUN Combined Release Notes Preview'
    Write-Host $previewNotes

    if ($blockers.Count -gt 0) {
      Write-Step 'Pre-flight items required before a LIVE release'
      foreach ($item in $blockers) {
        Write-Host "  - $item" -ForegroundColor Yellow
      }
    }
    else {
      Write-Host "`nAll live-release prerequisites passed." -ForegroundColor Green
    }
    Write-Host "`nDRY-RUN COMPLETE (zero git-tracked files modified)." -ForegroundColor Green
    exit 0
  }

  if ($blockers.Count -gt 0) {
    Write-Host "`nRelease aborted due to failed pre-flight checks:" -ForegroundColor Red
    foreach ($item in $blockers) {
      Write-Host "  - $item" -ForegroundColor Red
    }
    exit 1
  }

  # ---------------------------------------------------------------------------
  # 3. Sync version across all versioned files
  # ---------------------------------------------------------------------------
  Write-Step "Syncing version files to $($target.Version)"
  $null = Update-VersionedFiles -Root $repoRoot -Target $target

  # ---------------------------------------------------------------------------
  # 4. Run repository verification gate (tool/check.ps1)
  # ---------------------------------------------------------------------------
  if (-not $SkipTests) {
    Write-Step 'Running verification gate (tool\check.ps1)'
    & powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $repoRoot 'tool\check.ps1')
    if ($LASTEXITCODE -ne 0) {
      throw "tool\check.ps1 failed with exit code $LASTEXITCODE. Release aborted before build."
    }
  }

  # ---------------------------------------------------------------------------
  # 5. Build Windows release & package installer
  # ---------------------------------------------------------------------------
  Write-Step "Building Windows release & packaging $installerName"
  # Stop only dev executables running out of this repo's build\ folder so file locks never block compilation.
  $buildPrefix = (Join-Path $repoRoot 'build\')
  Get-CimInstance Win32_Process | Where-Object {
    $_.ExecutablePath -and $_.ExecutablePath.StartsWith($buildPrefix, [System.StringComparison]::OrdinalIgnoreCase)
  } | ForEach-Object {
    Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue
  }
  Start-Sleep -Milliseconds 300

  $buildArgs = @('-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', (Join-Path $repoRoot 'tool\build_installer.ps1'))
  if ($LegacyInno) {
    $buildArgs += '-LegacyInno'
  }
  & powershell @buildArgs
  if ($LASTEXITCODE -ne 0) {
    throw "Installer build failed with exit code $LASTEXITCODE."
  }

  if (-not (Test-Path -LiteralPath $installerPath -PathType Leaf)) {
    throw "Expected installer was not produced: $installerPath"
  }
  $installerItem = Get-Item -LiteralPath $installerPath
  if ($installerItem.Length -lt 1048576) {
    throw "Installer size ($($installerItem.Length) bytes) looks unexpectedly small."
  }
  # Verify PE magic header ('MZ').
  $mz = New-Object byte[] 2
  $fs = [System.IO.File]::OpenRead($installerPath)
  try {
    $null = $fs.Read($mz, 0, 2)
  }
  finally {
    $fs.Dispose()
  }
  if ($mz[0] -ne 0x4D -or $mz[1] -ne 0x5A) {
    throw "Installer is not a valid Windows PE executable: $installerPath"
  }

  # ---------------------------------------------------------------------------
  # 6. Compute SHA-256 checksum & build hybrid fast-patch artifacts
  # ---------------------------------------------------------------------------
  Write-Step 'Computing SHA-256 checksum & building hybrid patch artifacts'
  $sha256Upper = (Get-FileHash -Algorithm SHA256 -LiteralPath $installerPath).Hash.ToUpperInvariant()
  $sha256Lower = $sha256Upper.ToLowerInvariant()
  Write-Utf8NoBom -Path $checksumPath -Content ("$sha256Lower  $installerName`n")
  Write-Host (Format-Inv '  Installer : {0} ({1:N2} MiB)' @($installerPath, ($installerItem.Length / 1MB)))
  Write-Host "  SHA-256   : $sha256Upper"
  Write-Host "  Checksum  : $checksumPath"

  $patchResult = Build-HybridPatchArtifacts `
    -ReleaseDir $releaseDir `
    -PubspecPath $pubspecPath `
    -Target $target `
    -DistDir $distDir `
    -FullInstallerName $installerName `
    -FullInstallerSha256Lower $sha256Lower `
    -FullInstallerSizeBytes ([int64]$installerItem.Length)

  Write-Host (Format-Inv '  Patch ZIP : {0} ({1:N2} MiB, {2} patch files, {3} runtime files)' @($patchResult.PatchZipPath, ($patchResult.PatchSizeBytes / 1MB), $patchResult.PatchFileCount, $patchResult.RuntimeFileCount))
  Write-Host "  Patch SHA : $($patchResult.PatchSha256Upper)"
  Write-Host "  Manifest  : $($patchResult.ManifestPath)"

  Write-Step 'Generating & validating WinGet manifests'
  $wingetResult = Build-WinGetManifests `
    -Target $target `
    -DistDir $distDir `
    -InstallerName $installerName `
    -Sha256Upper $sha256Upper
  Write-Host "  WinGet Dir: $($wingetResult.ManifestDir)"
  $null = Invoke-WinGetManifestValidation -ManifestDir $wingetResult.ManifestDir -FatalOnError

  # ---------------------------------------------------------------------------
  # 7. Automated VirusTotal API v3 scan
  # ---------------------------------------------------------------------------
  Write-Step 'Scanning installer with VirusTotal API v3'
  $vtResult = Invoke-VirusTotalScan `
    -FilePath $installerPath `
    -Sha256Lower $sha256Lower `
    -ApiKey $vtApiKey `
    -ForceNewScan:$ForceRescan `
    -PollIntervalSeconds $VtPollIntervalSeconds `
    -TimeoutSeconds $VtTimeoutSeconds

  Write-Host ("  Result    : {0} malicious, {1} suspicious ({2} total engines)" -f $vtResult.Malicious, $vtResult.Suspicious, $vtResult.TotalEngines)
  Write-Host "  Report    : $($vtResult.ReportUrl)"

  if ($vtResult.Malicious -gt 0) {
    Write-Host "`nABORTING RELEASE: VirusTotal reported $($vtResult.Malicious) malicious detection(s)." -ForegroundColor Red
    Write-Host "Inspect the report before deciding how to proceed: $($vtResult.ReportUrl)" -ForegroundColor Yellow
    Write-Host 'No commit, tag, or GitHub Release was created. Revert version file edits with git checkout -- if needed.' -ForegroundColor Yellow
    exit 2
  }
  if ($vtResult.Suspicious -gt 0) {
    Write-Host "  [WARN] VirusTotal reported $($vtResult.Suspicious) suspicious flag(s); review $($vtResult.ReportUrl)" -ForegroundColor Yellow
  }

  # ---------------------------------------------------------------------------
  # 8. Update README verification details & compose final release notes
  # ---------------------------------------------------------------------------
  Write-Step 'Finalizing README.md & combined release notes'
  $readmeUpdated = Update-ReadmeVerification `
    -Root $repoRoot `
    -Target $target `
    -Sha256Upper $sha256Upper `
    -VtUrl $vtResult.ReportUrl

  $combinedNotes = Build-CombinedReleaseNotes `
    -BaseNotes $baseNotes `
    -Target $target `
    -InstallerName $installerName `
    -InstallerSizeBytes $installerItem.Length `
    -Sha256Upper $sha256Upper `
    -VtResult $vtResult `
    -PatchName $patchResult.PatchName `
    -PatchSizeBytes $patchResult.PatchSizeBytes `
    -PatchSha256Upper $patchResult.PatchSha256Upper `
    -ManifestName $patchResult.ManifestName
  Write-Utf8NoBom -Path $combinedNotesPath -Content $combinedNotes
  Write-Host "  Release notes saved: $combinedNotesPath"

  # ---------------------------------------------------------------------------
  # 9. Git commit, annotated tag, and push
  # ---------------------------------------------------------------------------
  Write-Step "Committing release files and pushing tag $($target.Tag)"
  $filesToStage = @(
    'pubspec.yaml',
    'lib/core/update/update_config.dart',
    'installer/sona_setup.iss',
    'windows/runner/Runner.rc',
    'test/core/update/update_service_test.dart'
  )
  if (Test-Path -LiteralPath (Join-Path $repoRoot 'CHANGELOG.md') -PathType Leaf) {
    $filesToStage += 'CHANGELOG.md'
  }
  if ($readmeUpdated) {
    $filesToStage += 'README.md'
  }

  & git add -- @filesToStage
  if ($LASTEXITCODE -ne 0) { throw 'git add failed.' }

  & git commit -m "Release $($target.Tag)" -- @filesToStage
  if ($LASTEXITCODE -ne 0) { throw 'git commit failed.' }

  & git tag -a $target.Tag -m "Sona $($target.Tag)"
  if ($LASTEXITCODE -ne 0) { throw "git tag $($target.Tag) failed." }

  $prevPref = $ErrorActionPreference
  $ErrorActionPreference = 'Continue'
  & git push origin $currentBranch
  $pushBranchExit = $LASTEXITCODE
  $ErrorActionPreference = $prevPref
  if ($pushBranchExit -ne 0) { throw "git push origin $currentBranch failed." }

  $prevPref = $ErrorActionPreference
  $ErrorActionPreference = 'Continue'
  & git push origin $target.Tag
  $pushTagExit = $LASTEXITCODE
  $ErrorActionPreference = $prevPref
  if ($pushTagExit -ne 0) { throw "git push origin $($target.Tag) failed." }

  # ---------------------------------------------------------------------------
  # 10. Create GitHub Release via gh CLI
  # ---------------------------------------------------------------------------
  Write-Step ("Creating GitHub Release {0} ({1})" -f $target.Tag, $(if ($Publish) { 'Published' } else { 'Draft' }))
  $ghArgs = @(
    'release', 'create', $target.Tag,
    $installerPath,
    $checksumPath,
    $patchResult.PatchZipPath,
    $patchResult.PatchChecksumPath,
    $patchResult.ManifestPath,
    '--title', "Sona $($target.Tag)",
    '--notes-file', $combinedNotesPath
  )
  if (-not $Publish) {
    $ghArgs += '--draft'
  }
  if ($target.IsPre) {
    $ghArgs += '--prerelease'
  }

  $prevPref = $ErrorActionPreference
  $ErrorActionPreference = 'Continue'
  $ghCreateOut = @(& $ghCmd.Source @ghArgs)
  $ghCreateExit = $LASTEXITCODE
  $ErrorActionPreference = $prevPref
  if ($ghCreateExit -ne 0) {
    throw "gh release create failed with exit code $ghCreateExit."
  }
  $releaseUrl = ([string]($ghCreateOut | Where-Object { $_ -match '^https?://' } | Select-Object -Last 1)).Trim()
  if ([string]::IsNullOrWhiteSpace($releaseUrl)) {
    $releaseUrl = ([string]($ghCreateOut | Select-Object -Last 1)).Trim()
  }

  # ---------------------------------------------------------------------------
  # Final summary
  # ---------------------------------------------------------------------------
  Write-Step 'Release Complete'
  Write-Host "  Version        : $($target.Tag) (pubspec $($target.PubspecVer))"
  Write-Host ("  Release Status : {0}" -f $(if ($Publish) { 'Published' } else { 'Draft' }))
  Write-Host "  GitHub Release : $releaseUrl"
  Write-Host (Format-Inv '  Installer      : {0} ({1:N2} MiB)' @($installerPath, ($installerItem.Length / 1MB)))
  Write-Host "  SHA-256        : $sha256Upper"
  Write-Host (Format-Inv '  Fast Patch     : {0} ({1:N2} MiB)' @($patchResult.PatchZipPath, ($patchResult.PatchSizeBytes / 1MB)))
  Write-Host "  Patch SHA-256  : $($patchResult.PatchSha256Upper)"
  Write-Host "  Manifest       : $($patchResult.ManifestPath)"
  Write-Host "  WinGet Dir     : $($wingetResult.ManifestDir)"
  Write-Host "  VirusTotal     : $($vtResult.Score) ($($vtResult.Suspicious) suspicious)"
  Write-Host "  VT Report URL  : $($vtResult.ReportUrl)"
}
finally {
  Pop-Location
}
