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

## Apple Silicon macOS distribution

The macOS bundle builds FFmpeg and FFprobe 7.1.6 from upstream source with GPL version 3 or later enabled. Its separate media source archive contains the matching FFmpeg, x265, and libplacebo source tarballs, the build scripts, and the dependency recipes, patches, and license notices. The bundle includes those notices and a manifest recording the exact conda-forge packages used under `Contents/Resources/ThirdParty`.

Qt and PySide6 remain dynamically linked. Users may rebuild the app against a modified compatible copy of the libraries using the source and macOS build instructions. The same instructions can produce an ad hoc signed build for local use. [Qt 6.12.1 source](https://download.qt.io/official_releases/qt/6.12/6.12.1/single/) · [PySide6 and Shiboken 6.12.1 source](https://download.qt.io/official_releases/QtForPython/pyside6/PySide6-6.12.1-src/) · [Python 3.12.16 source](https://www.python.org/downloads/source/) · [PyInstaller 6.22.3 source](https://github.com/pyinstaller/pyinstaller/tree/v6.22.3)
