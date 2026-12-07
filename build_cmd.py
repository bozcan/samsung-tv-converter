# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (c) 2026 bozcan
"""Turn a Plan into an ffmpeg argument list."""
from __future__ import annotations

import subprocess
import sys
from functools import lru_cache
from pathlib import Path

import rules
import tools
from rules import Plan, VideoPlan

HW_ENCODERS = ["hevc_nvenc", "hevc_qsv", "hevc_amf"]


@lru_cache(maxsize=1)
def detect_encoder() -> str:
    """Pick the first HEVC encoder that actually works on this PC (10-bit)."""
    try:
        ff = tools.ffmpeg()
    except FileNotFoundError:
        return "libx265"
    encoders = ["hevc_videotoolbox"] if sys.platform == "darwin" else HW_ENCODERS
    for enc in encoders:
        cmd = [ff, "-hide_banner", "-v", "error", "-f", "lavfi", "-i",
               "color=c=black:s=640x360:d=0.2", "-pix_fmt", "p010le",
               "-c:v", enc]
        if enc == "hevc_videotoolbox":
            cmd += ["-profile:v", "main10", "-allow_sw", "0"]
        cmd += ["-f", "null", "-"]
        try:
            r = subprocess.run(cmd, capture_output=True, timeout=20,
                               creationflags=tools.CREATE_NO_WINDOW)
            if r.returncode == 0:
                return enc
        except (OSError, subprocess.TimeoutExpired):
            pass
    return "libx265"


def output_path(src: str, out_dir: str | None, container: str) -> str:
    p = Path(src)
    folder = Path(out_dir) if out_dir else p.parent / "TV"
    return str(folder / f"{p.stem}.tv.{container}")


# What NVIDIA's decoder (NVDEC) handles on every card from GTX 10-series up.
# 10-bit H.264, AV1 on older cards, 4:2:2 etc. fall back to CPU decoding.
CUDA_DECODE = {"h264": {"yuv420p", "yuvj420p"},
               "hevc": {"yuv420p", "yuvj420p", "yuv420p10le"},
               "vp9": {"yuv420p"},
               "mpeg2video": {"yuv420p"}, "mpeg1video": {"yuv420p"},
               "vc1": {"yuv420p"}, "wmv3": {"yuv420p"}}


def use_cuda_decode(vp: VideoPlan | None, encoder: str) -> bool:
    """Full GPU pipeline (NVDEC → scale_cuda → NVENC) when the whole chain can run on the GPU."""
    if not vp or not vp.encode or encoder != "hevc_nvenc" or vp.apply_dv5:
        return False
    s = vp.stream
    return s.pix_fmt in CUDA_DECODE.get(s.codec, set()) and s.bit_depth <= 10


# HDR10 brightness info for Dolby Vision profile 5 conversions. The source has none, and without it
# Samsung TVs assume a 4000-nit master and dim the whole picture. DV P5 releases are graded on
# ~1000-nit P3 monitors (the RPU says so), so describe exactly that.
DV5_HDR10 = ("master-display=G(13250,34500)B(7500,3000)R(34000,16000)WP(15635,16450)L(10000000,50)"
             ":max-cll=1000,400")


def _video_args(vp: VideoPlan, encoder: str, cuda: bool = False) -> list[str]:
    if not vp.encode:
        args = ["-c:v:0", "copy"]
        if vp.strip_dv:
            args += ["-bsf:v:0", "dovi_rpu=strip=1"]
        return args

    filters: list[str] = []
    hw = encoder != "libx265"
    pix = "p010le" if hw else "yuv420p10le"
    if cuda:
        size = f"w={vp.scale_width}:h=-2:interp_algo=lanczos:" if vp.scale_width else ""
        filters.append(f"scale_cuda={size}format=p010le")
    elif vp.apply_dv5:
        # libplacebo reads the Dolby Vision RPU and outputs proper HDR10 (PQ / BT.2020)
        lp = ("libplacebo=apply_dolbyvision=1:colorspace=bt2020nc:color_primaries=bt2020"
              f":color_trc=smpte2084:range=tv:format={pix}")
        if vp.dv5_gamma != 1.0:
            lp += f":gamma={vp.dv5_gamma:g}"
        if vp.scale_width:
            lp += f":w={vp.scale_width}:h=-2"
        filters.append(lp)
    else:
        if vp.scale_width:
            filters.append(f"scale={vp.scale_width}:-2:flags=lanczos")
        filters.append(f"format={pix}")

    args = ["-vf", ",".join(filters), "-c:v:0", encoder]
    rate = vp.target_mbps
    maxrate = f"{rate * 1.5:.2f}M"
    bufsize = f"{rate * 2:.2f}M"
    if encoder == "libx265":
        params = [f"crf={vp.crf}", f"vbv-maxrate={int(rate * 1500)}", f"vbv-bufsize={int(rate * 2000)}"]
        if vp.hdr or vp.apply_dv5:
            params += ["hdr10=1", "repeat-headers=1"]
        if vp.apply_dv5:
            params += ["colorprim=bt2020", "transfer=smpte2084", "colormatrix=bt2020nc", DV5_HDR10]
        args += ["-preset", "fast" if vp.apply_dv5 else "medium", "-x265-params", ":".join(params)]
    else:
        args += ["-b:v:0", f"{rate:.2f}M", "-maxrate:v:0", maxrate, "-bufsize:v:0", bufsize]
        if encoder == "hevc_nvenc":
            args += ["-preset", "p5", "-rc", "vbr", "-profile:v", "main10"]
        elif encoder == "hevc_qsv":
            args += ["-preset", "medium", "-profile:v", "main10"]
        elif encoder == "hevc_amf":
            args += ["-quality", "quality", "-rc", "vbr_peak", "-profile:v", "main10"]
        elif encoder == "hevc_videotoolbox":
            args += ["-profile:v", "main10", "-allow_sw", "0", "-tag:v", "hvc1"]
    if vp.hdr or vp.apply_dv5:
        args += ["-color_primaries", "bt2020", "-color_trc",
                 vp.stream.color_transfer if vp.stream.color_transfer == "arib-std-b67" else "smpte2084",
                 "-colorspace", "bt2020nc"]
    return args


def failed_subtitle(plan: Plan, err_lines: list[str]) -> int | None:
    """If ffmpeg failed on one subtitle track, return that track's input stream index.

    ffmpeg names the failing output stream like "[sost#0:35/srt ...]". Output order is:
    video, audio tracks, kept embedded subtitles, external subtitles.
    """
    import re
    for line in reversed(err_lines):
        m = re.search(r"sost#0:(\d+)", line)
        if m:
            n = int(m.group(1)) - (1 if plan.video else 0) - len(plan.audio)
            kept = [sp for sp in plan.subs if sp.action != "drop"]
            if 0 <= n < len(kept):
                return kept[n].stream.index
            return None
    return None


def _lang3(code: str) -> str:
    """MKV/MP4 language tags are 3-letter ISO 639-2 codes."""
    code = (code or "").lower()
    if len(code) == 2 and code in rules._LANG:
        return rules._LANG[code].split()[0]
    return code if len(code) == 3 else ""


def build(info_path: str, plan: Plan, out: str, encoder: str | None = None,
          hw_decode: bool = True, start: float | None = None, length: float | None = None) -> list[str]:
    """ffmpeg command for a plan. start/length make a short test clip."""
    encoder = encoder or (detect_encoder() if plan.video and plan.video.encode else "libx265")
    if plan.video and plan.video.encode and plan.video.apply_dv5:
        # GPU encoders can't write HDR10 brightness info that isn't in the source, so P5 uses x265
        encoder = "libx265"
    cuda = hw_decode and use_cuda_decode(plan.video, encoder)
    seek = ["-ss", f"{start:.3f}"] if start else []
    cmd = [tools.ffmpeg(), "-hide_banner", "-nostdin", "-y"]
    if cuda:
        cmd += ["-hwaccel", "cuda", "-hwaccel_output_format", "cuda"]
    if plan.video and plan.video.encode and plan.video.apply_dv5:
        # libplacebo's own Vulkan setup crashes on some PCs (seen on a GTX 1080);
        # handing it an explicit Vulkan device works reliably.
        cmd += ["-init_hw_device", "vulkan=vk:0", "-filter_hw_device", "vk"]
    cmd += seek + ["-i", info_path]
    for n, es in enumerate(plan.ext_subs, start=1):
        cmd += ["-sub_charenc", es.charset] + seek + ["-i", es.sub.path]

    if plan.video:
        cmd += ["-map", f"0:{plan.video.stream.index}"]
    for ap in plan.audio:
        cmd += ["-map", f"0:{ap.stream.index}"]
    kept_subs = [sp for sp in plan.subs if sp.action != "drop"]
    for sp in kept_subs:
        cmd += ["-map", f"0:{sp.stream.index}"]
    for n, _ in enumerate(plan.ext_subs, start=1):
        cmd += ["-map", f"{n}:0"]
    if plan.container == "mkv":
        cmd += ["-map", "0:t?"]          # fonts for ASS subtitles
    cmd += ["-map_metadata", "0", "-map_chapters", "0"]
    if length:
        cmd += ["-t", f"{length:.3f}"]

    if plan.video:
        cmd += _video_args(plan.video, encoder, cuda)
        will_be_hevc = plan.video.encode or plan.video.stream.codec == "hevc"
        keeps_dv_tag = not plan.video.encode and plan.video.stream.dv_profile is not None             and not plan.video.strip_dv
        if plan.container == "mp4" and will_be_hevc and not keeps_dv_tag:
            cmd += ["-tag:v", "hvc1"]

    for i, ap in enumerate(plan.audio):
        if ap.convert:
            cmd += [f"-c:a:{i}", ap.codec, f"-b:a:{i}", f"{ap.bitrate_k}k", f"-ac:a:{i}", str(ap.channels)]
        else:
            cmd += [f"-c:a:{i}", "copy"]
    if plan.dropped_langs and plan.audio:
        # the original default track may have been removed: make the first kept track the default
        for i in range(len(plan.audio)):
            cmd += [f"-disposition:a:{i}", "default" if i == 0 else "0"]

    for i, sp in enumerate(kept_subs):
        codec = {"copy": "copy", "srt": "srt", "mov_text": "mov_text"}[sp.action]
        cmd += [f"-c:s:{i}", codec]
    for j, es in enumerate(plan.ext_subs, start=len(kept_subs)):
        cmd += [f"-c:s:{j}", es.codec]
        lang = _lang3(es.sub.language)
        if lang:
            cmd += [f"-metadata:s:s:{j}", f"language={lang}"]
        cmd += [f"-metadata:s:s:{j}", f"title={Path(es.sub.path).name}"]
        if es.sub.forced:
            cmd += [f"-disposition:s:{j}", "forced"]
    if plan.container == "mkv":
        cmd += ["-c:t", "copy"]
    else:
        cmd += ["-movflags", "+faststart"]

    cmd += ["-max_muxing_queue_size", "4096", "-progress", "pipe:1", "-nostats", out]
    return cmd
