# SPDX-License-Identifier: GPL-3.0-or-later
# One-click setup from the source ZIP (started by Install.bat / Uninstall.bat).
# Installs Python if needed, then copies the app to %LOCALAPPDATA%\TVConverter with its own
# Python packages and FFmpeg, and adds Desktop + Start menu shortcuts. No admin rights needed.
param([switch]$Uninstall)

$ErrorActionPreference = "Stop"
$Home_   = Join-Path $env:LOCALAPPDATA "TVConverter"
$AppDir  = Join-Path $Home_ "app"
$Venv    = Join-Path $Home_ "venv"
$Src     = Split-Path $PSScriptRoot -Parent
$Links   = @((Join-Path ([Environment]::GetFolderPath("Desktop")) "TV Converter.lnk"),
             (Join-Path ([Environment]::GetFolderPath("Programs")) "TV Converter.lnk"))

function Step($text) { Write-Host "`n== $text" -ForegroundColor Cyan }

if ($Uninstall) {
    Step "Removing TV Converter"
    Remove-Item $Home_ -Recurse -Force -ErrorAction SilentlyContinue
    foreach ($l in $Links) {
        # only remove our own shortcut, not one made by the Setup.exe installer
        if ((Test-Path $l) -and ((New-Object -ComObject WScript.Shell).CreateShortcut($l).TargetPath -like "$Venv*")) {
            Remove-Item $l -Force
        }
    }
    Write-Host "Done. Your converted videos were not touched."
    return
}

# ---- 1. Python 3.10 or newer
function Find-Python {
    $candidates = @()
    foreach ($v in "313", "312", "311", "310") {
        $candidates += Join-Path $env:LOCALAPPDATA "Programs\Python\Python$v\python.exe"
        $candidates += Join-Path $env:ProgramFiles "Python$v\python.exe"
    }
    foreach ($cmd in "py", "python") {
        $c = Get-Command $cmd -ErrorAction SilentlyContinue
        # skip the Microsoft Store placeholder, which only opens the Store
        if ($c -and $c.Source -notlike "*WindowsApps*") { $candidates += $c.Source }
    }
    foreach ($p in $candidates) {
        if (-not (Test-Path $p)) { continue }
        $args_ = if ((Split-Path $p -Leaf) -eq "py.exe") { @("-3", "-c") } else { @("-c") }
        $exe = & $p @args_ "import sys; print(sys.executable if sys.version_info >= (3, 10) else '')" 2>$null
        if ($LASTEXITCODE -eq 0 -and $exe) { return $exe.Trim() }
    }
    return $null
}

Step "Checking for Python"
$py = Find-Python
if (-not $py) {
    if (-not (Get-Command winget -ErrorAction SilentlyContinue)) {
        throw "Python is not installed. Install it from https://www.python.org/downloads/ (tick 'Add python.exe to PATH'), then run Install.bat again."
    }
    Write-Host "Installing Python 3.12 (this can take a few minutes)..."
    winget install --id Python.Python.3.12 -e --scope user --silent --accept-package-agreements --accept-source-agreements
    $py = Find-Python
    if (-not $py) { throw "Python was installed but could not be found. Restart the PC and run Install.bat again." }
}
Write-Host "Using $py"

# ---- 2. Copy the app
Step "Copying TV Converter to $Home_"
New-Item -ItemType Directory -Force $AppDir | Out-Null
Get-ChildItem -Path "$Src\*" -File -Include *.py, LICENSE, THIRD_PARTY_NOTICES.md, README.md, requirements.txt |
    Copy-Item -Destination $AppDir -Force

# ---- 3. Python packages in a private environment (doesn't touch other Python programs)
Step "Installing Python packages (PySide6, about 150 MB)"
if (-not (Test-Path "$Venv\Scripts\python.exe")) {
    & $py -m venv $Venv
    if ($LASTEXITCODE -ne 0) { throw "Could not create the Python environment." }
}
& "$Venv\Scripts\python.exe" -m pip install --quiet --disable-pip-version-check --upgrade -r "$AppDir\requirements.txt"
if ($LASTEXITCODE -ne 0) { throw "Installing the Python packages failed. Check the internet connection and try again." }

# ---- 4. FFmpeg
Step "Getting FFmpeg"
& (Join-Path $PSScriptRoot "get-ffmpeg.ps1") -Dest (Join-Path $AppDir "bin")

# ---- 5. Shortcuts
Step "Adding shortcuts"
$shell = New-Object -ComObject WScript.Shell
foreach ($l in $Links) {
    $s = $shell.CreateShortcut($l)
    $s.TargetPath = "$Venv\Scripts\pythonw.exe"
    $s.Arguments = "`"$AppDir\app.py`""
    $s.WorkingDirectory = $AppDir
    $s.Description = "TV Converter"
    $s.Save()
}

Write-Host "`nTV Converter is installed. Start it with the 'TV Converter' icon on your Desktop." -ForegroundColor Green
