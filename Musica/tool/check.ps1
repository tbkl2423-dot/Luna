# Repeatable verification pipeline for ytmusic_client (Phase 0+).
# Runs:
#   1. dart format --set-exit-if-changed .
#   2. dart run tool/check_layers.dart
#   3. flutter analyze
#   4. flutter test

$ErrorActionPreference = 'Stop'

$repoRoot = Split-Path -Parent $PSScriptRoot
Set-Location $repoRoot



function Invoke-Step {
  param(
    [Parameter(Mandatory = $true)][string]$Label,
    [Parameter(Mandatory = $true)][scriptblock]$Command
  )
  Write-Host "==> $Label"
  & $Command
  if ($LASTEXITCODE -ne 0) {
    Write-Error "$Label failed with exit code $LASTEXITCODE"
    exit $LASTEXITCODE
  }
}

Invoke-Step 'dart format --set-exit-if-changed lib test tool' { dart format --set-exit-if-changed lib test tool }
Invoke-Step 'dart run tool/check_layers.dart'     { dart run tool/check_layers.dart }
Invoke-Step 'flutter analyze'                     { flutter analyze }
Invoke-Step 'flutter test'                        { flutter test }

Write-Host 'ALL CHECKS PASSED'
exit 0
