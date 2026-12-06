# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (c) 2026 bozcan
"""Run ffprobe and turn its JSON into simple stream descriptions."""
from __future__ import annotations

import json
import re
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

import tools


@dataclass
class Stream:
    index: int                 # absolute stream index in the input
    type: str                  # video / audio / subtitle / attachment / data
    codec: str
    profile: str = ""
    pix_fmt: str = ""
    width: int = 0
    height: int = 0
    level: int = -99
    bit_depth: int = 8
    channels: int = 0
    bit_rate: int = 0          # bits/s, 0 if unknown
    color_transfer: str = ""
    color_primaries: str = ""
    color_space: str = ""
    dv_profile: Optional[int] = None   # Dolby Vision profile, None if not DV
    codec_tag: str = ""
    language: str = ""
    title: str = ""
    attached_pic: bool = False

    @property
    def is_hdr(self) -> bool:
        return self.color_transfer in ("smpte2084", "arib-std-b67") or self.dv_profile is not None

    def short(self) -> str:
        if self.type == "video":
            s = f"{self.codec} {self.width}x{self.height}"
            if self.bit_depth > 8:
                s += f" {self.bit_depth}-bit"
            if self.dv_profile is not None:
                s += f" DV P{self.dv_profile}"
            elif self.color_transfer == "smpte2084":
                s += " HDR10"
            elif self.color_transfer == "arib-std-b67":
                s += " HLG"
            return s
        if self.type == "audio":
            name = self.codec
            if self.codec == "dts" and self.profile:
                name = "dts-hd" if "HD" in self.profile else "dts"
            return f"{name} {self.channels}ch"
        return self.codec


@dataclass
class ExternalSub:
    path: str
    language: str = ""         # from "Movie.en.srt" -> "en"
    codec: str = "subrip"      # subrip / ass / ssa
    charset: str = "UTF-8"     # text encoding for ffmpeg's -sub_charenc
    forced: bool = False


@dataclass
class MediaInfo:
    path: str
    format_name: str
    duration: float            # seconds
    bit_rate: int              # overall bits/s
    size: int                  # bytes
    streams: list[Stream] = field(default_factory=list)
    external_subs: list[ExternalSub] = field(default_factory=list)

    @property
    def video(self) -> Optional[Stream]:
        for s in self.streams:
            if s.type == "video" and not s.attached_pic:
                return s
        return None

    @property
    def audio(self) -> list[Stream]:
        return [s for s in self.streams if s.type == "audio"]

    @property
    def subtitles(self) -> list[Stream]:
        return [s for s in self.streams if s.type == "subtitle"]


def _int(v, default=0) -> int:
    try:
        return int(float(v))
    except (TypeError, ValueError):
        return default


def _bit_depth(raw: dict) -> int:
    if raw.get("bits_per_raw_sample"):
        d = _int(raw["bits_per_raw_sample"])
        if d:
            return d
    m = re.search(r"p(\d+)(le|be)?$", raw.get("pix_fmt", ""))
    return int(m.group(1)) if m else 8


def _stream_bitrate(raw: dict) -> int:
    br = _int(raw.get("bit_rate"))
    if br:
        return br
    tags = raw.get("tags", {}) or {}
    for k, v in tags.items():          # MKV stores it as BPS / BPS-eng
        if k.upper().startswith("BPS"):
            return _int(v)
    return 0


def parse(data: dict, path: str = "") -> MediaInfo:
    fmt = data.get("format", {})
    info = MediaInfo(
        path=path or fmt.get("filename", ""),
        format_name=fmt.get("format_name", ""),
        duration=float(fmt.get("duration") or 0),
        bit_rate=_int(fmt.get("bit_rate")),
        size=_int(fmt.get("size")),
    )
    for raw in data.get("streams", []):
        tags = {k.lower(): v for k, v in (raw.get("tags") or {}).items()}
        dv = None
        for sd in raw.get("side_data_list", []) or []:
            if "dv_profile" in sd:
                dv = _int(sd["dv_profile"], None)
        tag = (raw.get("codec_tag_string") or "").lower()
        if dv is None and tag in ("dvh1", "dvhe", "dva1", "dvav"):
            dv = 5 if raw.get("color_transfer") in (None, "", "unknown") else 8
        st = Stream(
            index=_int(raw.get("index")),
            type=raw.get("codec_type", ""),
            codec=raw.get("codec_name", "") or "unknown",
            profile=raw.get("profile", "") or "",
            pix_fmt=raw.get("pix_fmt", "") or "",
            width=_int(raw.get("width")),
            height=_int(raw.get("height")),
            level=_int(raw.get("level"), -99),
            channels=_int(raw.get("channels")),
            bit_rate=_stream_bitrate(raw),
            color_transfer=raw.get("color_transfer", "") or "",
            color_primaries=raw.get("color_primaries", "") or "",
            color_space=raw.get("color_space", "") or "",
            dv_profile=dv,
            codec_tag=tag,
            language=tags.get("language", ""),
            title=tags.get("title", ""),
            attached_pic=bool((raw.get("disposition") or {}).get("attached_pic")),
        )
        if st.type == "video":
            st.bit_depth = _bit_depth(raw)
        info.streams.append(st)
    return info


SUB_EXT = {".srt": "subrip", ".ass": "ass", ".ssa": "ssa"}


# Bytes that are letters only in one Windows code page (and rare symbols in the others)
_TURKISH = set(b"\xd0\xdd\xde\xf0\xfd\xfe")                 # Ğ İ Ş ğ ı ş   (cp1254)
_CENTRAL_EU = set(b"\x8a\x8e\x9a\x9e\xb3\xb9\xc8\xd8\xe8\xec\xf8\xa5\xa3\xbf")  # Š Ž š ž ł ą Č Ř č ě ř Ą Ł ż (cp1250)


def detect_charset(data: bytes) -> str:
    """UTF-8 / UTF-16, else guess the Windows code page from which letters appear.

    Subtitles made on Turkish PCs are usually Windows-1254, which looks like valid
    Western text (Þ instead of Ş), so we score the letters instead of trusting this PC's locale.
    """
    if data.startswith(b"\xef\xbb\xbf"):
        return "UTF-8"
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        return "UTF-16"
    try:
        data.decode("utf-8")
        return "UTF-8"
    except UnicodeDecodeError:
        pass
    high = [b for b in data if b >= 0x80]
    ascii_letters = sum(1 for b in data if 97 <= (b | 32) <= 122)
    if high and ascii_letters / (ascii_letters + len(high)) < 0.25:
        return "CP1251"                                   # hardly any Latin letters: Cyrillic
    tr = sum(1 for b in high if b in _TURKISH)
    ce = sum(1 for b in high if b in _CENTRAL_EU)
    if tr > ce:
        return "CP1254"
    if ce:
        return "CP1250"
    return "CP1252"


SUB_CHARSETS = {                                          # GUI label -> iconv name
    "Auto": "auto",
    "Turkish (Windows-1254)": "CP1254",
    "Western (Windows-1252)": "CP1252",
    "Central European (Windows-1250)": "CP1250",
    "Cyrillic (Windows-1251)": "CP1251",
    "Greek (Windows-1253)": "CP1253",
    "Arabic (Windows-1256)": "CP1256",
    "UTF-8": "UTF-8",
}


def find_external_subs(video_path: str) -> list[ExternalSub]:
    """Movie.srt, Movie.en.srt, Movie.tur.forced.srt ... next to Movie.mkv."""
    p = Path(video_path)
    stem = p.stem.lower()
    found: list[ExternalSub] = []
    try:
        siblings = sorted(p.parent.iterdir())
    except OSError:
        return found
    for f in siblings:
        codec = SUB_EXT.get(f.suffix.lower())
        if not codec or not f.is_file():
            continue
        name = f.stem.lower()
        if name != stem and not name.startswith(stem + "."):
            continue
        tags = name[len(stem):].strip(".").split(".") if name != stem else []
        forced = "forced" in tags
        tags = [t for t in tags if t not in ("forced", "sdh", "cc", "hi", "default")]
        lang = tags[-1] if tags and 2 <= len(tags[-1]) <= 3 and tags[-1].isalpha() else ""
        try:
            charset = detect_charset(f.read_bytes()[:200_000])
        except OSError:
            continue
        found.append(ExternalSub(str(f), lang, codec, charset, forced))
    return found


def probe(path: str) -> MediaInfo:
    cmd = [
        tools.ffprobe(), "-v", "error", "-print_format", "json",
        "-show_format", "-show_streams", path,
    ]
    out = subprocess.run(
        cmd, capture_output=True, check=True, creationflags=tools.CREATE_NO_WINDOW,
    ).stdout
    info = parse(json.loads(out.decode("utf-8", "replace")), path)
    info.external_subs = find_external_subs(path)
    return info
