# SPDX-License-Identifier: GPL-3.0-or-later
# Builds dist\TVConverter\TVConverter.exe with ffmpeg/ffprobe bundled in bin\, then the installer.
# Usage: .\build.ps1 [-Version 1.2.0]
param([string]$Version = "")
Set-Location $PSScriptRoot

function Assert-Ok($what) { if ($LASTEXITCODE -ne 0) { Write-Error "$what failed (exit $LASTEXITCODE)"; exit 1 } }

python -m pip install --quiet --disable-pip-version-check -r requirements-build.txt
Assert-Ok "pip install"

# FFmpeg 7.1.1 into .\bin (downloaded and checksum-verified once)
& .\scripts\get-ffmpeg.ps1 -Dest (Join-Path $PSScriptRoot "bin")

python -m PyInstaller --noconfirm --log-level WARN build.spec
Assert-Ok "PyInstaller"
Write-Host "`nBuilt: $PSScriptRoot\dist\TVConverter\TVConverter.exe"

# Installer (optional): needs Inno Setup 6 -> winget install JRSoftware.InnoSetup
$iscc = @("$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe", "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe",
          "$env:ProgramFiles\Inno Setup 6\ISCC.exe") | Where-Object { Test-Path $_ } | Select-Object -First 1
if ($iscc) {
    # Inno Setup can't read files past the 260-char path limit: compile through a short junction
    $short = Join-Path $env:TEMP "tvc-build"
    if (Test-Path $short) { cmd /c rmdir "$short" }
    New-Item -ItemType Junction -Path $short -Target $PSScriptRoot | Out-Null
    $isccArgs = @("/Q")
    if ($Version) { $isccArgs += "/DAppVersion=$Version" }
    $isccArgs += "$short\installer.iss"
    try { & $iscc $isccArgs; Assert-Ok "Inno Setup" }
    finally { cmd /c rmdir "$short" }
    Write-Host "Installer: $(Get-ChildItem dist\TVConverter-Setup-*.exe | Sort-Object LastWriteTime | Select-Object -Last 1 -ExpandProperty FullName)"
} else {
    Write-Host "Inno Setup not found: skipped the installer (winget install JRSoftware.InnoSetup)"
}
