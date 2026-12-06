# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (c) 2026 bozcan
"""Samsung QE75Q70R (2019) compatibility rules.

decide() looks at a probed file plus the user's settings and returns a Plan
saying, for every stream, whether to copy it or convert it, and why.

Core rule: a video track the TV can play is copied untouched, unless the user
asked for a smaller resolution / bitrate.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

from probe import ExternalSub, MediaInfo, Stream

# ---------------------------------------------------------------- settings

RESOLUTIONS = {            # label -> max output width (None = keep original)
    "Original": None,
    "2160p (4K)": 3840,
    "1080p": 1920,
    "720p": 1280,
    "480p": 854,
}

QUALITIES = ["Original", "High", "Medium", "Small", "Custom"]

CRF = {"High": 20, "Medium": 24, "Small": 28}

# Dolby Vision profile 5 conversions: gamma lift (libplacebo) for dark-looking films.
# >1 lifts shadows and mid-tones; highlights move only a little, black stays black.
DV5_BRIGHTNESS = {"Normal": 1.0, "Brighter": 1.15, "Brightest": 1.3}

# Target video bitrate in Mbit/s, by output width bucket and quality
BITRATE_TABLE = {
    3840: {"High": 16.0, "Medium": 10.0, "Small": 6.0},
    1920: {"High": 8.0, "Medium": 5.0, "Small": 3.0},
    1280: {"High": 4.0, "Medium": 2.5, "Small": 1.5},
    854:  {"High": 2.0, "Medium": 1.2, "Small": 0.8},
}


@dataclass
class Settings:
    resolution: str = "Original"
    quality: str = "Original"
    custom_mbps: float = 5.0
    audio_codec: str = "eac3"          # eac3 or ac3
    container: str = "mkv"             # mkv or mp4
    strip_dv: bool = False             # lossless removal of DV metadata on copy
    keep_langs: str = ""               # e.g. "en, tr": keep only these audio/subtitle languages
    external_subs: bool = True         # add Movie.srt / Movie.en.srt found next to the video
    sub_charset: str = "auto"          # text encoding of external subtitles, "auto" = detect per file
    dv5_brightness: str = "Normal"     # picture lift for Dolby Vision profile 5 conversions


# ---------------------------------------------------------------- languages

# 2-letter code -> the 3-letter codes MKV files use (both ISO 639-2 B and T forms)
_LANG = {
    "en": "eng", "tr": "tur", "de": "ger deu", "fr": "fre fra", "es": "spa", "it": "ita", "pt": "por",
    "ru": "rus", "ja": "jpn", "ko": "kor", "zh": "chi zho", "ar": "ara", "nl": "dut nld", "pl": "pol",
    "sv": "swe", "no": "nor nob", "da": "dan", "fi": "fin", "el": "gre ell", "cs": "cze ces", "hu": "hun",
    "ro": "rum ron", "fa": "per fas", "he": "heb", "hi": "hin", "uk": "ukr", "bg": "bul", "hr": "hrv",
    "sr": "srp", "az": "aze", "ku": "kur",
}
_ALIASES = {}
for two, threes in _LANG.items():
    group = {two, *threes.split()}
    for code in group:
        _ALIASES[code] = group


def lang_set(text: str) -> set[str]:
    """'en, tr' -> {'en','eng','tr','tur'}; empty text -> empty set (= keep everything)."""
    out: set[str] = set()
    for tok in text.replace(";", ",").replace(" ", ",").split(","):
        tok = tok.strip().lower()
        if tok:
            out |= _ALIASES.get(tok, {tok})
    return out


def lang_matches(lang: str, wanted: set[str]) -> bool:
    lang = (lang or "").lower()
    return not wanted or lang in ("", "und", "zxx", "mul") or lang in wanted


# ---------------------------------------------------------------- TV support

# Verified on the real QE75Q70 with labeled test files (2026-12):
#   H.264 8-bit plays; H.264 10-bit (MKV, MP4, 4K) -> "not supported"; HEVC 10-bit HDR10 plays.
#   Audio: AAC, E-AC3, FLAC, Opus, PCM play; DTS and TrueHD -> "audio not supported".
def video_problem(v: Stream) -> Optional[str]:
    """Return why the TV cannot play this video stream, or None if it can."""
    c = v.codec
    if c == "h264":
        if v.bit_depth > 8:
            return f"H.264 {v.bit_depth}-bit (Hi10P) is not supported"
        if v.pix_fmt and v.pix_fmt not in ("yuv420p", "yuvj420p"):
            return f"H.264 {v.pix_fmt} chroma is not supported"
        if v.level > 51:
            return f"H.264 level {v.level / 10:.1f} is above 5.1"
        return None
    if c == "hevc":
        if v.dv_profile == 5:
            return "Dolby Vision profile 5 (wrong colors on Samsung)"
        if v.pix_fmt and v.pix_fmt not in ("yuv420p", "yuv420p10le", "yuvj420p"):
            return f"HEVC {v.pix_fmt} is not supported"
        if v.bit_depth > 10:
            return f"HEVC {v.bit_depth}-bit is not supported"
        return None
    if c == "vp9":
        if v.pix_fmt and v.pix_fmt not in ("yuv420p", "yuv420p10le"):
            return f"VP9 {v.pix_fmt} is not supported"
        return None
    if c in ("mpeg2video", "mpeg1video", "mpeg4"):
        return None
    if v.dv_profile == 5:
        return "Dolby Vision profile 5 (wrong colors on Samsung)"
    names = {"av1": "AV1 (needs a 2020+ TV)", "vc1": "VC-1", "wmv3": "WMV9"}
    return f"{names.get(c, c)} is not supported"


AUDIO_OK_MKV = {"aac", "ac3", "eac3", "mp3", "mp2", "flac", "opus", "vorbis",
                "pcm_s16le", "pcm_s24le", "pcm_s16be", "pcm_s24be"}
AUDIO_OK_MP4 = {"aac", "ac3", "eac3", "mp3"}


def audio_problem(a: Stream, container: str) -> Optional[str]:
    ok = AUDIO_OK_MP4 if container == "mp4" else AUDIO_OK_MKV
    if a.codec in ok:
        return None
    if a.codec == "dts":
        return "DTS-HD is not supported" if "HD" in a.profile else "DTS is not supported"
    if a.codec in ("truehd", "mlp"):
        return "Dolby TrueHD is not supported"
    return f"{a.codec} is not supported"


TEXT_SUBS = {"subrip", "srt", "ass", "ssa", "mov_text", "webvtt", "text"}
IMAGE_SUBS = {"hdmv_pgs_subtitle", "dvd_subtitle", "dvb_subtitle"}

# ---------------------------------------------------------------- plan


@dataclass
class VideoPlan:
    stream: Stream
    encode: bool = False
    reason: str = ""                 # why we encode (empty when copying)
    scale_width: Optional[int] = None
    crf: int = 20
    target_mbps: float = 8.0         # used for HW encoders and size estimates
    apply_dv5: bool = False          # convert DV profile 5 colors via libplacebo
    dv5_gamma: float = 1.0           # brightness lift for that conversion (DV5_BRIGHTNESS)
    strip_dv: bool = False           # copy + remove DV RPU (lossless)
    hdr: bool = False


@dataclass
class AudioPlan:
    stream: Stream
    convert: bool = False
    reason: str = ""
    codec: str = "eac3"
    channels: int = 0
    bitrate_k: int = 0


@dataclass
class SubPlan:
    stream: Stream
    action: str = "copy"             # copy / srt / mov_text / drop
    reason: str = ""


@dataclass
class ExtSubPlan:
    sub: ExternalSub
    codec: str = "copy"              # copy / mov_text / srt
    charset: str = "UTF-8"


@dataclass
class Plan:
    video: Optional[VideoPlan]
    audio: list[AudioPlan] = field(default_factory=list)
    subs: list[SubPlan] = field(default_factory=list)
    ext_subs: list[ExtSubPlan] = field(default_factory=list)
    dropped_langs: list[str] = field(default_factory=list)   # descriptions of removed tracks
    container: str = "mkv"
    notes: list[str] = field(default_factory=list)

    @property
    def needs_work(self) -> bool:
        return bool(
            (self.video and (self.video.encode or self.video.strip_dv))
            or any(a.convert for a in self.audio)
            or any(s.action != "copy" for s in self.subs)
            or self.ext_subs or self.dropped_langs
        )

    def action_label(self) -> str:
        if self.video and self.video.encode:
            return "Re-encode video" + (" + audio" if any(a.convert for a in self.audio) else "")
        if any(a.convert for a in self.audio):
            return "Fix audio only"
        if self.ext_subs and not self.dropped_langs:
            return "Add subtitles"
        if self.dropped_langs and not self.ext_subs:
            return "Remove extra tracks"
        if self.needs_work:
            return "Remux only"
        return "Already compatible"


def _bucket(width: int) -> int:
    for w in (3840, 1920, 1280, 854):
        if width >= w * 0.9:
            return w
    return 854


_AUDIO_GUESS_BPS = {"dts": 1_509_000, "truehd": 3_000_000, "mlp": 3_000_000, "flac": 1_000_000,
                    "pcm_s16le": 1_536_000, "pcm_s24le": 2_304_000, "eac3": 640_000, "ac3": 448_000}


def audio_bps(a: Stream) -> int:
    return a.bit_rate or _AUDIO_GUESS_BPS.get(a.codec, 192_000)


def source_video_bps(info: MediaInfo) -> int:
    """Video bitrate from the stream, or overall bitrate minus audio when missing (common in MKV)."""
    v = info.video
    if v is None:
        return 0
    if v.bit_rate:
        return v.bit_rate
    overall = info.bit_rate or (int(info.size * 8 / info.duration) if info.duration else 0)
    return max(overall - sum(audio_bps(a) for a in info.audio), 0)


def decide(info: MediaInfo, s: Settings) -> Plan:
    plan = Plan(video=None, container=s.container)
    v = info.video

    # ---- video
    if v is not None:
        vp = VideoPlan(stream=v, hdr=v.is_hdr)
        if v.dv_profile == 5:
            vp.dv5_gamma = DV5_BRIGHTNESS.get(s.dv5_brightness, 1.0)
        problem = video_problem(v)
        max_w = RESOLUTIONS.get(s.resolution)
        downscale = max_w is not None and v.width > max_w
        shrink = s.quality != "Original"
        src_mbps = source_video_bps(info) / 1e6

        if shrink and not problem and not downscale and src_mbps > 0.3:
            if s.quality == "Custom":
                target = float(s.custom_mbps)
            else:
                target = BITRATE_TABLE[_bucket(v.width)][s.quality]
            if target >= src_mbps * 0.9:   # already that small: re-encoding would only lose quality
                shrink = False
                plan.notes.append(f"Video is already {src_mbps:.1f} Mbps, smaller than {s.quality}; kept as is")

        if problem:
            vp.encode, vp.reason = True, problem
        elif downscale or shrink:
            vp.encode = True
            vp.reason = "Smaller size requested"

        if vp.encode:
            if downscale:
                vp.scale_width = max_w
            out_w = min(v.width, max_w) if max_w else v.width
            quality = s.quality if s.quality != "Original" else "High"
            if quality == "Custom":
                vp.target_mbps = max(0.3, float(s.custom_mbps))
                vp.crf = 22
            else:
                vp.target_mbps = BITRATE_TABLE[_bucket(out_w)][quality]
                vp.crf = CRF[quality]
            # Never re-encode to a higher bitrate than the source
            if src_mbps > 0.3 and vp.target_mbps > src_mbps:
                vp.target_mbps = round(src_mbps, 2)
            vp.apply_dv5 = v.dv_profile == 5
        elif s.strip_dv and v.dv_profile is not None:
            vp.strip_dv = True
        plan.video = vp

    # ---- audio (optionally only the wanted languages; never drop every track)
    wanted = lang_set(s.keep_langs)
    audio = [a for a in info.audio if lang_matches(a.language, wanted)]
    if not audio and info.audio:
        audio = info.audio
        plan.notes.append("No audio track in the chosen languages; kept all audio")
    for a in info.audio:
        if a not in audio:
            plan.dropped_langs.append(f"audio [{a.language}] {a.short()}")
    for a in audio:
        ap = AudioPlan(stream=a)
        problem = audio_problem(a, s.container)
        if problem:
            ap.convert, ap.reason = True, problem
            ap.codec = s.audio_codec
            ap.channels = min(a.channels or 2, 6)
            ap.bitrate_k = 640 if ap.channels > 2 else 224
        plan.audio.append(ap)
    if not info.audio:
        plan.notes.append("No audio track")

    # ---- subtitles
    for st in info.subtitles:
        if not lang_matches(st.language, wanted):
            plan.dropped_langs.append(f"subtitle [{st.language}] {st.codec}")
            continue
        sp = SubPlan(stream=st)
        c = st.codec
        if s.container == "mkv":
            if c in ("mov_text", "webvtt", "text"):
                sp.action, sp.reason = "srt", f"{c} -> SRT"
            elif c in TEXT_SUBS or c in IMAGE_SUBS:
                sp.action = "copy"
            else:
                sp.action, sp.reason = "drop", f"{c} subtitles not supported"
        else:  # mp4 only carries text subtitles as mov_text
            if c in TEXT_SUBS:
                sp.action = "copy" if c == "mov_text" else "mov_text"
                if c in ("ass", "ssa"):
                    sp.reason = "ASS styling is lost in MP4"
            else:
                sp.action, sp.reason = "drop", f"{c} subtitles can't go in MP4 (use MKV)"
        plan.subs.append(sp)

    # ---- external subtitle files next to the video
    if s.external_subs:
        for es in info.external_subs:
            if not lang_matches(es.language, wanted):
                continue
            charset = es.charset if s.sub_charset == "auto" else s.sub_charset
            if s.container == "mp4":
                codec = "mov_text"
            else:
                codec = "copy" if es.codec in ("ass", "ssa") else "srt"
            plan.ext_subs.append(ExtSubPlan(sub=es, codec=codec, charset=charset))

    return plan


def force_video_encode(plan: Plan, info: MediaInfo) -> Plan:
    """Copy of plan with the video re-encoded at High quality (for test-clip comparisons)."""
    from dataclasses import replace
    vp = plan.video
    if vp is None or vp.encode:
        return plan
    target = BITRATE_TABLE[_bucket(vp.stream.width)]["High"]
    src = source_video_bps(info) / 1e6
    if src > 0.3:
        target = min(target, round(src, 2))
    return replace(plan, video=replace(vp, encode=True, reason="Test re-encode", target_mbps=target,
                                       crf=CRF["High"], strip_dv=False,
                                       apply_dv5=vp.stream.dv_profile == 5))


def estimate_size(info: MediaInfo, plan: Plan) -> int:
    """Rough output size in bytes."""
    dur = info.duration or 0
    if dur <= 0:
        return 0
    total_bps = 0.0
    for ap in plan.audio:
        total_bps += ap.bitrate_k * 1000 if ap.convert else audio_bps(ap.stream)
    vp = plan.video
    if vp:
        total_bps += vp.target_mbps * 1e6 if vp.encode else source_video_bps(info)
    return int(total_bps * dur / 8 * 1.01)
