# SPDX-License-Identifier: GPL-3.0-or-later
# Downloads the FFmpeg 7.1.1 "full" build (gyan.dev) and puts ffmpeg.exe + ffprobe.exe in a bin folder.
# 7.1.x is used on purpose: FFmpeg 8+ needs a newer NVIDIA driver API than many older cards get.
param([string]$Dest = (Join-Path (Split-Path $PSScriptRoot -Parent) "bin"))

$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"          # makes Invoke-WebRequest much faster on PowerShell 5
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12

$Url    = "https://github.com/GyanD/codexffmpeg/releases/download/7.1.1/ffmpeg-7.1.1-full_build.zip"
$Sha256 = "d760e1b3574402ed18b4865851f87d87e73965a982e6453212df8621fed1c508"   # same as the winget package

if ((Test-Path "$Dest\ffmpeg.exe") -and (Test-Path "$Dest\ffprobe.exe")) {
    Write-Host "FFmpeg is already in $Dest"
    return
}

$tmp = Join-Path $env:TEMP "tvconverter-ffmpeg"
Remove-Item $tmp -Recurse -Force -ErrorAction SilentlyContinue
New-Item -ItemType Directory -Force $tmp | Out-Null
$zip = Join-Path $tmp "ffmpeg.zip"
try {
    Write-Host "Downloading FFmpeg 7.1.1 (about 170 MB)..."
    Invoke-WebRequest -Uri $Url -OutFile $zip -UseBasicParsing
    $hash = (Get-FileHash $zip -Algorithm SHA256).Hash
    if ($hash -ne $Sha256.ToUpper()) { throw "FFmpeg download is damaged or changed (SHA256 $hash). Please try again." }

    Write-Host "Unpacking FFmpeg..."
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    New-Item -ItemType Directory -Force $Dest | Out-Null
    $archive = [IO.Compression.ZipFile]::OpenRead($zip)
    try {
        foreach ($name in "ffmpeg.exe", "ffprobe.exe") {
            $entry = $archive.Entries | Where-Object { $_.FullName -like "*/bin/$name" } | Select-Object -First 1
            if (-not $entry) { throw "$name not found in the FFmpeg download" }
            [IO.Compression.ZipFileExtensions]::ExtractToFile($entry, (Join-Path $Dest $name), $true)
        }
    } finally { $archive.Dispose() }
    Write-Host "FFmpeg installed in $Dest"
} finally {
    Remove-Item $tmp -Recurse -Force -ErrorAction SilentlyContinue
}
