<#
.SYNOPSIS
  Validate and submit Sona's generated WinGet manifests to microsoft/winget-pkgs.

.DESCRIPTION
  Validates dist\winget\manifests\i\icbelle\Sona\<Version>\ with `winget validate`
  and submits the manifests either via `wingetcreate submit` (when available) or
  by printing the exact fork/PR steps for microsoft/winget-pkgs.

.PARAMETER Version
  Release version matching the generated folder under dist\winget\manifests\i\icbelle\Sona\.

.PARAMETER Submit
  Execute `wingetcreate submit` after local validation succeeds. Omit for validation & preview only.

.PARAMETER Token
  Optional GitHub PAT for `wingetcreate submit --token`. Falls back to `$env:GITHUB_TOKEN` or `gh auth token`.

.EXAMPLE
  powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\submit_winget.ps1 -Version 1.0.5

.EXAMPLE
  powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\submit_winget.ps1 -Version 1.0.5 -Submit
#>

[CmdletBinding()]
param(
  [Parameter(Mandatory = $true)]
  [string]$Version,

  [switch]$Submit,
  [string]$Token
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

$repoRoot = Split-Path -Parent $PSScriptRoot
$cleanVersion = $Version.Trim().TrimStart('v', 'V')
$manifestDir = Join-Path $repoRoot "dist\winget\manifests\i\icbelle\Sona\$cleanVersion"

if (-not (Test-Path -LiteralPath $manifestDir -PathType Container)) {
  throw "WinGet manifest directory not found: $manifestDir`nRun scripts\release.ps1 first to generate manifests."
}

Write-Host "==> Checking generated WinGet manifests in $manifestDir" -ForegroundColor Cyan
$requiredFiles = @(
  'icbelle.Sona.yaml',
  'icbelle.Sona.installer.yaml',
  'icbelle.Sona.locale.en-US.yaml'
)
foreach ($name in $requiredFiles) {
  $path = Join-Path $manifestDir $name
  if (-not (Test-Path -LiteralPath $path -PathType Leaf)) {
    throw "Missing required WinGet manifest file: $path"
  }
  Write-Host "  [PASS] $name" -ForegroundColor Green
}

$wingetCmd = Get-Command winget -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
if ($wingetCmd) {
  Write-Host "`n==> Running winget validate" -ForegroundColor Cyan
  & $wingetCmd.Source validate --manifest $manifestDir
  if ($LASTEXITCODE -ne 0) {
    throw "winget validate failed with exit code $LASTEXITCODE."
  }
}
else {
  Write-Host '  [WARN] winget CLI not found on PATH; skipped winget validate.' -ForegroundColor Yellow
}

if (-not $Submit) {
  Write-Host "`nValidation complete. To submit to microsoft/winget-pkgs:" -ForegroundColor Green
  Write-Host "  wingetcreate submit `"$manifestDir`""
  Write-Host 'Or re-run this script with -Submit.'
  exit 0
}

$wingetCreate = Get-Command wingetcreate -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
if (-not $wingetCreate) {
  throw "wingetcreate is not installed. Install it via:`n  winget install --id Microsoft.WingetCreate -e"
}

$resolvedToken = $Token
if ([string]::IsNullOrWhiteSpace($resolvedToken)) {
  $resolvedToken = $env:GITHUB_TOKEN
}
if ([string]::IsNullOrWhiteSpace($resolvedToken)) {
  $ghCmd = Get-Command gh -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
  if ($ghCmd) {
    $prevPref = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    $ghTok = (& $ghCmd.Source auth token 2>$null)
    $ghExit = $LASTEXITCODE
    $ErrorActionPreference = $prevPref
    if ($ghExit -eq 0 -and -not [string]::IsNullOrWhiteSpace($ghTok)) {
      $resolvedToken = $ghTok.Trim()
    }
  }
}

Write-Host "`n==> Submitting manifests with wingetcreate" -ForegroundColor Cyan
$submitArgs = @('submit', $manifestDir)
if (-not [string]::IsNullOrWhiteSpace($resolvedToken)) {
  $submitArgs += @('--token', $resolvedToken)
}
& $wingetCreate.Source @submitArgs
if ($LASTEXITCODE -ne 0) {
  throw "wingetcreate submit failed with exit code $LASTEXITCODE."
}
Write-Host "`nWinGet PR submitted successfully." -ForegroundColor Green
