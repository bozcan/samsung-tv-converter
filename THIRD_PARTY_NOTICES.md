# Third-party software

The TV Converter source code is licensed under the GNU GPL v3 (see `LICENSE`).
The built app and installer also contain the following software, each under its own license.

| Component | License | Source |
|---|---|---|
| **FFmpeg** (`ffmpeg.exe`, `ffprobe.exe`), "full" build by gyan.dev, including libplacebo, libx265 and other libraries | GNU GPL v3 | https://ffmpeg.org/download.html · build: https://www.gyan.dev/ffmpeg/builds/ (each release links its exact source) |
| **Qt 6 / PySide6** | GNU LGPL v3 | https://code.qt.io · https://pypi.org/project/PySide6/ |
| **Python** runtime (bundled by PyInstaller) | PSF License | https://www.python.org/downloads/source/ |
| **PyInstaller** bootloader | GPL v2 with a bootloader exception | https://github.com/pyinstaller/pyinstaller |

FFmpeg is run as a separate program. It isn't linked into the app.
Anyone who publishes the installer must also make the matching FFmpeg source available, as the GPL requires.
The simplest way is to link the exact gyan.dev release in the release notes.
