# Run from any directory with FFmpeg (libx264) and ffprobe on PATH.
[CmdletBinding()]
param(
  [Parameter(Mandatory = $true)][string]$Recording,
  [string]$FFmpegDirectory,
  [string]$Plan = (Join-Path $PSScriptRoot '..\docs\clip-plan.csv'),
  [string]$OutputDirectory = (Join-Path $PSScriptRoot '..\dist\clips'),
  [switch]$Force
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
if ($FFmpegDirectory) {
  $ffmpeg = (Get-Item -LiteralPath (Join-Path $FFmpegDirectory 'ffmpeg.exe')).FullName
  $ffprobe = (Get-Item -LiteralPath (Join-Path $FFmpegDirectory 'ffprobe.exe')).FullName
} else {
  $ffmpeg = (Get-Command ffmpeg -CommandType Application | Select-Object -First 1).Source
  $ffprobe = (Get-Command ffprobe -CommandType Application | Select-Object -First 1).Source
}
$source = (Get-Item -LiteralPath $Recording).FullName
$rows = @(Import-Csv -LiteralPath $Plan)
if (!$rows.Count) { throw 'Empty clip plan.' }
$directory = (New-Item -ItemType Directory -Force -Path $OutputDirectory).FullName
$names = @{}
foreach ($row in $rows) {
  if ($row.Name -notmatch '^[a-z0-9][a-z0-9_-]{0,63}$' -or $names.ContainsKey($row.Name)) {
    throw "Unsafe or repeated clip name: $($row.Name)"
  }
  if ($row.StartSeconds -notmatch '^\d+(\.\d{1,6})?$' -or $row.DurationSeconds -notmatch '^([5-9]|10)$') {
    throw "Use a nonnegative start and a whole duration of 5 to 10 seconds for $($row.Name)."
  }
  $dest = Join-Path $directory ($row.Name + '.mp4')
  if ($dest -eq $source -or ((Test-Path -LiteralPath $dest) -and !$Force)) {
    throw "Output conflicts with an existing file: $dest"
  }
  $names[$row.Name] = $dest
}

foreach ($row in $rows) {
  $dest = $names[$row.Name]
  $temp = Join-Path $directory ([guid]::NewGuid().ToString('N') + '.mp4')
  $frames = 60 * [int]$row.DurationSeconds
  try {
    # Cap the bitrate first. If a busy shot exceeds the limit, encode again.
    foreach ($rate in @(7200, 5800, 4400)) {
      & $ffmpeg -hide_banner -loglevel error -nostdin -y -ss $row.StartSeconds -i $source `
        -map 0:v:0 -map_chapters -1 -map_metadata -1 -an -sn -dn -t $row.DurationSeconds `
        -vf 'fps=60,scale=1920:1080:force_original_aspect_ratio=decrease:force_divisible_by=2:flags=lanczos,pad=1920:1080:(ow-iw)/2:(oh-ih)/2,setsar=1,format=yuv420p' `
        -c:v libx264 -preset fast -crf 18 -maxrate "$($rate)k" -bufsize "$($rate)k" `
        -pix_fmt yuv420p -movflags +faststart $temp
      if ($LASTEXITCODE -ne 0) { throw "FFmpeg failed for $($row.Name)." }
      $bytes = (Get-Item -LiteralPath $temp).Length
      if ($bytes -lt 10000000) { break }
    }
    if ($bytes -ge 10000000) { throw "Could not fit $($row.Name) under 10 MB." }
    $info = & $ffprobe -v error -show_entries stream=codec_name,pix_fmt,width,height,avg_frame_rate,nb_frames -of json $temp
    if ($LASTEXITCODE -ne 0) { throw "Cannot inspect $($row.Name)." }
    $streams = @((($info -join ' ') | ConvertFrom-Json).streams)
    if ($streams.Count -ne 1) { throw "Expected exactly one video stream in $($row.Name)." }
    $v = $streams[0]
    if ($v.codec_name -ne 'h264' -or $v.pix_fmt -ne 'yuv420p' -or
        $v.width -ne 1920 -or $v.height -ne 1080 -or
        $v.avg_frame_rate -ne '60/1' -or [int]$v.nb_frames -ne $frames) {
      throw "Invalid or incomplete clip: $($row.Name). Check the recording and time range."
    }
    Move-Item -LiteralPath $temp -Destination $dest -Force:$Force
    [pscustomobject]@{ Clip = $row.Name; Seconds = $row.DurationSeconds; Bytes = $bytes; Path = $dest }
  } finally {
    if (Test-Path -LiteralPath $temp) { Remove-Item -LiteralPath $temp -Force }
  }
}
