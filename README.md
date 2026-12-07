# TV Converter for Samsung Q70 (2019)

A drag-and-drop Windows app that makes video files play on a 2019 Samsung QLED TV (tested on a QE75Q70R).
It **only changes what the TV can't play**. Supported video is copied untouched, so
most files take seconds, not hours.

![TV Converter window](docs/screenshot.png)

> **Not a programmer?** Download the installer from the [Releases](../../releases) page, or follow the
> step-by-step **[user guide](docs/USER_GUIDE.md)**. No programming needed.

| Problem on the TV | Cause | What the app does |
|---|---|---|
| No sound | DTS, DTS-HD, TrueHD (Samsung dropped these in 2018) | Audio → E-AC3 640k 5.1 (or AC3), video copied |
| Video won't play | 10-bit H.264, AV1, VC-1, H.264 > level 5.1 | Video → HEVC 10-bit |
| Purple/green colors | Dolby Vision profile 5 | Video → HDR10 HEVC via libplacebo |
| (Dolby Vision 7/8) | Has an HDR10 base layer | Copied. Optional lossless "Strip Dolby Vision metadata" checkbox |

**Make files smaller:** the *Resolution* (Original/2160p/1080p/720p/480p) and *Quality*
(Original/High/Medium/Small/Custom Mbps) drop-downs re-encode the video to HEVC. HDR stays HDR.
It never upscales, and it never re-encodes a file that is already smaller than the chosen quality.
Right-click files to give them their own setting. The *Est. size* column shows the result before you convert.

Output goes to a `TV` subfolder next to each file (or the folder you pick), as `name.tv.mkv`.
Hover a file's *Action* to see exactly what will happen to each track.

**More features**
- **30-second test clip.** Right-click a file to convert just 30 s from about a quarter of the way in (`name.test.mkv`). The second option re-encodes the video too, so you can compare against a stripped Dolby Vision file on the TV.
- **Scan report.** Shows which files play on the TV as they are, and why the others don't (no sound, won't play, wrong colors). It can be saved as CSV.
- **Languages.** For example `en, tr` keeps only those audio and subtitle tracks. Untagged tracks are always kept, and a file never loses all its audio.
- **Subtitle files.** `Movie.srt`, `Movie.tr.srt` or `Movie.en.forced.srt` next to the video are embedded. The text encoding is detected automatically (Turkish, Central European, Cyrillic, UTF-8), and *Encoding* overrides it.
- **Pause / Resume.** Pauses ffmpeg itself.
- **Copy unchanged files** to the output folder (on by default).
- **Speed and time left** are shown while converting, for example `53% · full GPU · 7.1x · 3 min left`.
- **When done:** do nothing, notify, or shut down the PC after a 60 s countdown you can cancel.
- **Remembered settings.** All settings are kept between runs, except "Shut down PC", which you pick each time.

**Dolby Vision profile 5.** These files show green/purple on TVs without Dolby Vision. They are re-encoded to HDR10
with HDR10 brightness info added (without it, Samsung TVs dim the picture). If a film still looks too dark,
pick *DV5 brightness: Brighter* or *Brightest*. Profile 5 always uses the CPU encoder (x265), because GPU encoders
can't write that brightness info.

**GPU.** An NVIDIA card uses the full GPU path (NVDEC decode → scale_cuda → NVENC). It falls back to CPU decoding when a format isn't supported.
A GTX 10-series card needs NVIDIA driver 570+ for the bundled FFmpeg 7.1.

## What the TV plays (tested on the real TV)

| Plays | Doesn't play |
|---|---|
| H.264 8-bit, HEVC 8/10-bit incl. HDR10, Dolby Vision 7/8 (as HDR10) | H.264 10-bit (Hi10P) in MKV and MP4, "not supported" |
| AAC, AC3, E-AC3, FLAC, Opus, PCM, MP3 | DTS, TrueHD, "audio not supported" |
| | Dolby Vision profile 5 plays with green/purple colors |

Other 2018–2019 Samsung models probably behave the same, but only the Q70R was tested.
If you test another model, please open an issue with the results.

## Install

- **Installer:** download `TVConverter-Setup-<version>.exe` from the [Releases](../../releases) page and run it. No admin rights needed.
- **Without the installer:** download the source ZIP (**Code → Download ZIP**), extract it, and double-click `Install.bat`.
  It installs Python if needed, the app's packages and FFmpeg 7.1.1 (checksum-verified), and adds Desktop and Start menu shortcuts.
  `Uninstall.bat` removes it again.

Windows 10/11, 64-bit. See the [user guide](docs/USER_GUIDE.md) for step-by-step help.

## Run from source
```powershell
winget install Gyan.FFmpeg      # or put ffmpeg.exe and ffprobe.exe in a .in folder
pip install -r requirements.txt
python app.py
```
Use FFmpeg **7.1.x**. FFmpeg 8+ needs a newer NVENC API, which older NVIDIA drivers and cards (such as GTX 10-series) may not support.

## macOS

The Intel and Apple Silicon builds targets macOS 14 or later. See the [macOS build and release guide](docs/MACOS_RELEASE.md) for local builds and maintainer publication.

## Build a standalone .exe
```powershell
.\build.ps1
```
This produces `dist\TVConverter\TVConverter.exe` with FFmpeg bundled.


### Installer

With Inno Setup 6 installed (`winget install JRSoftware.InnoSetup`), `build.ps1` also makes `dist\TVConverter-Setup-<version>.exe` from `installer.iss`. It installs per user without an admin prompt (all users can be chosen), adds Start menu and desktop shortcuts, and registers an uninstaller. `build.ps1` downloads FFmpeg 7.1.1 into `bin\` by itself (`scripts\get-ffmpeg.ps1`).

### Releases

Push a version tag to have GitHub build the installer and attach it to a release (`.github/workflows/release.yml`):
```powershell
git tag v1.0.0
git push origin v1.0.0
```

## Tests
```powershell
python -m unittest discover -s tests
```

## Project layout

| File | What it does |
|---|---|
| `app.py` | PySide6 window: queue, settings, jobs, test clips |
| `probe.py` | ffprobe → stream info, external subtitles, charset detection |
| `rules.py` | What the TV supports, and the per-file plan (copy / convert) |
| `build_cmd.py` | Plan → ffmpeg command, encoder detection |
| `runner.py` | Runs ffmpeg or a copy, with progress, pause and cancel |
| `report.py` | Scan report dialog |

## Notes
- A GPU encoder (NVIDIA NVENC, Intel QSV, AMD AMF) is used if one works. Otherwise it falls back to libx265 (slower, CPU).
- Dolby Vision profile 5 conversion uses libplacebo, which needs a Vulkan-capable GPU driver.

## Contributing

Issues and pull requests are welcome, especially test results from other TV models.
Please run the tests before sending a pull request.

## License

Copyright (c) 2026 bozcan

TV Converter is free software: you can redistribute it and/or modify it under the terms of the [GNU General Public License](LICENSE), version 3 or (at your option) any later version.
The installer bundles FFmpeg (GPL v3), Qt/PySide6 (LGPL v3) and other components. See [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
