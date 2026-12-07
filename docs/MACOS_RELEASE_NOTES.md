## Samsung TV Converter for Apple Silicon

Requires Apple Silicon and macOS 27 or later. Download `TVConverter-macOS-arm64.zip`, extract it, and move `TVConverter.app` to Applications. The app includes FFmpeg and FFprobe.

- Converts Dolby Vision profile 5 to HDR10 and can strip Dolby Vision metadata from eligible HEVC streams.
- Converts incompatible audio, resizes video, and uses VideoToolbox for eligible HEVC encodes with a libx265 fallback.
- Supports pause and resume. Shutdown is a per-queue choice, with a cancellable countdown after a successful queue. macOS may ask for permission to control System Events.

The release is Developer ID signed and notarized. Check the ZIP against `SHA256SUMS.txt`. `TVConverter-macOS-media-source.tar.gz` contains the matching FFmpeg, x265 and libplacebo sources, build scripts, and dependency notices. The app source is available from this release’s Git tag. [Qt 6.12.1 source](https://download.qt.io/official_releases/qt/6.12/6.12.1/single/) · [Qt for Python 6.12.1 source](https://download.qt.io/official_releases/QtForPython/pyside6/PySide6-6.12.1-src/)
