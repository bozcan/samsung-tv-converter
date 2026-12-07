# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (c) 2026 bozcan
"""Locate the bundled ffmpeg / ffprobe executables."""
from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path


def _app_dir() -> Path:
    if getattr(sys, "frozen", False):
        # PyInstaller: data files live in _MEIPASS (onefile) or next to the exe (onedir)
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
    return Path(__file__).resolve().parent


def find_tool(name: str) -> str:
    exe = name + (".exe" if os.name == "nt" else "")
    executable_dir = Path(sys.executable).parent
    candidates = [_app_dir() / "bin" / exe, executable_dir / "bin" / exe]
    if sys.platform == "darwin" and getattr(sys, "frozen", False):
        candidates.insert(0, executable_dir.parent / "Helpers" / exe)
    for candidate in candidates:
        if candidate.is_file():
            return str(candidate)
    found = shutil.which(name)
    if found:
        return found
    raise FileNotFoundError(
        f"{name} not found. Put {exe} in the 'bin' folder next to the app, or install FFmpeg and add it to PATH."
    )


def ffmpeg() -> str:
    return find_tool("ffmpeg")


def ffprobe() -> str:
    return find_tool("ffprobe")


def vulkan_driver(ffmpeg_path: str) -> Path | None:
    """Find the private MoltenVK manifest alongside a packaged FFmpeg."""
    if sys.platform == "darwin":
        tool = Path(ffmpeg_path).resolve()
        manifest = tool.parent.parent / "Resources" / "TVConverter-MoltenVK.json"
        if tool.parent.name == "Helpers" and manifest.is_file():
            return manifest
    return None


# Hide console windows for child processes on Windows
CREATE_NO_WINDOW = 0x08000000 if os.name == "nt" else 0
