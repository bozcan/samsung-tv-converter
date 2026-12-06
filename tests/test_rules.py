# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (c) 2026 bozcan
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import build_cmd  # noqa: E402
import probe  # noqa: E402
import rules  # noqa: E402


def video(codec="hevc", w=3840, h=2160, pix="yuv420p10le", profile="Main 10", level=153,
          trc="smpte2084", dv=None, br=40_000_000):
    s = {"index": 0, "codec_type": "video", "codec_name": codec, "profile": profile, "pix_fmt": pix,
         "width": w, "height": h, "level": level, "color_transfer": trc, "bit_rate": str(br)}
    if dv is not None:
        s["side_data_list"] = [{"side_data_type": "DOVI configuration record", "dv_profile": dv}]
    return s


def audio(idx, codec, ch=6, profile="", lang="eng"):
    return {"index": idx, "codec_type": "audio", "codec_name": codec, "channels": ch,
            "profile": profile, "tags": {"language": lang}}


def sub(idx, codec):
    return {"index": idx, "codec_type": "subtitle", "codec_name": codec}


def media(*streams, duration=3600):
    return probe.parse({"format": {"filename": "in.mkv", "duration": str(duration),
                                   "bit_rate": "45000000", "size": "20000000000"},
                        "streams": list(streams)})


FFMPEG = "ffmpeg"


class Rules(unittest.TestCase):
    def setUp(self):
        p = mock.patch("tools.ffmpeg", return_value=FFMPEG)
        p.start()
        self.addCleanup(p.stop)

    def cmd(self, info, settings=None, encoder="libx265"):
        plan = rules.decide(info, settings or rules.Settings())
        return plan, build_cmd.build("in.mkv", plan, "out.mkv", encoder=encoder)

    def test_dts_only_fixes_audio_and_copies_video(self):
        info = media(video(), audio(1, "dts", 8, "DTS-HD MA"), audio(2, "ac3", 6))
        plan, cmd = self.cmd(info)
        self.assertFalse(plan.video.encode)
        self.assertEqual(plan.action_label(), "Fix audio only")
        self.assertIn("-c:v:0", cmd)
        self.assertEqual(cmd[cmd.index("-c:v:0") + 1], "copy")
        self.assertEqual(cmd[cmd.index("-c:a:0") + 1], "eac3")
        self.assertEqual(cmd[cmd.index("-ac:a:0") + 1], "6")          # 7.1 -> 5.1
        self.assertEqual(cmd[cmd.index("-b:a:0") + 1], "640k")
        self.assertEqual(cmd[cmd.index("-c:a:1") + 1], "copy")
        self.assertNotIn("-vf", cmd)

    def test_truehd_and_ac3_option(self):
        info = media(video(), audio(1, "truehd", 8))
        plan, cmd = self.cmd(info, rules.Settings(audio_codec="ac3"))
        self.assertEqual(cmd[cmd.index("-c:a:0") + 1], "ac3")
        self.assertIn("TrueHD", plan.audio[0].reason)

    def test_stereo_dts_gets_stereo_bitrate(self):
        plan, cmd = self.cmd(media(video(), audio(1, "dts", 2)))
        self.assertEqual(cmd[cmd.index("-b:a:0") + 1], "224k")

    def test_compatible_file_is_skipped(self):
        info = media(video("h264", 1920, 1080, "yuv420p", "High", 41, ""), audio(1, "aac", 2))
        plan = rules.decide(info, rules.Settings())
        self.assertFalse(plan.needs_work)
        self.assertEqual(plan.action_label(), "Already compatible")

    def test_hi10p_is_reencoded(self):
        info = media(video("h264", 1920, 1080, "yuv420p10le", "High 10", 51, ""), audio(1, "aac", 2))
        plan, cmd = self.cmd(info)
        self.assertTrue(plan.video.encode)
        self.assertIn("Hi10P", plan.video.reason)
        self.assertEqual(cmd[cmd.index("-c:v:0") + 1], "libx265")
        self.assertEqual(cmd[cmd.index("-c:a:0") + 1], "copy")

    def test_av1_is_reencoded(self):
        plan = rules.decide(media(video("av1", profile="Main"), audio(1, "opus", 2)), rules.Settings())
        self.assertTrue(plan.video.encode)
        self.assertIn("AV1", plan.video.reason)

    def test_dv_profile5_uses_libplacebo(self):
        info = media(video(dv=5, trc=""), audio(1, "eac3"))
        plan, cmd = self.cmd(info)
        self.assertTrue(plan.video.apply_dv5)
        vf = cmd[cmd.index("-vf") + 1]
        self.assertIn("apply_dolbyvision=1", vf)
        self.assertIn("smpte2084", cmd)

    def test_dv_profile5_writes_hdr10_brightness_info(self):
        _, cmd = self.cmd(media(video(dv=5, trc=""), audio(1, "eac3")), encoder="hevc_nvenc")
        self.assertEqual(cmd[cmd.index("-c:v:0") + 1], "libx265")      # GPU can't add mastering SEI
        x265 = cmd[cmd.index("-x265-params") + 1]
        self.assertIn("hdr10=1", x265)
        self.assertIn("master-display=", x265)
        self.assertIn("max-cll=1000,400", x265)

    def test_dv_profile5_brightness_option(self):
        info = media(video(dv=5, trc=""), audio(1, "eac3"))
        _, cmd = self.cmd(info)
        self.assertNotIn("gamma=", cmd[cmd.index("-vf") + 1])               # Normal: untouched
        _, cmd = self.cmd(info, rules.Settings(dv5_brightness="Brighter"))
        self.assertIn(":gamma=1.15", cmd[cmd.index("-vf") + 1])
        plan = rules.decide(media(video(), audio(1, "eac3")), rules.Settings(dv5_brightness="Brightest"))
        self.assertEqual(plan.video.dv5_gamma, 1.0)                          # other files unaffected

    def test_dv_profile5_gets_explicit_vulkan_device(self):
        _, cmd = self.cmd(media(video(dv=5, trc=""), audio(1, "eac3")), encoder="hevc_nvenc")
        self.assertLess(cmd.index("-init_hw_device"), cmd.index("-i"))
        self.assertEqual(cmd[cmd.index("-init_hw_device") + 1], "vulkan=vk:0")
        self.assertNotIn("-hwaccel", cmd)                       # DV5 decodes on the CPU path
        _, cmd = self.cmd(media(video(), audio(1, "dts")))
        self.assertNotIn("-init_hw_device", cmd)                # only when libplacebo is used

    def test_failed_subtitle_maps_to_input_track(self):
        info = media(video(), audio(1, "eac3"), audio(2, "ac3"),
                     sub(3, "mov_text"), sub(4, "hdmv_pgs_subtitle"), sub(5, "mov_text"))
        plan = rules.decide(info, rules.Settings())
        err = ["[out#0/matroska @ 0] Could not write header",
               "[sost#0:5/srt @ 000002754c5e3640] Task finished with error code: -1094995529"]
        # output streams: 0 video, 1-2 audio, 3/4/5 = input subs 3/4/5
        self.assertEqual(build_cmd.failed_subtitle(plan, err), 5)
        self.assertIsNone(build_cmd.failed_subtitle(plan, ["some other error"]))

    def test_dv_profile8_copied_untouched_by_default(self):
        plan, cmd = self.cmd(media(video(dv=8), audio(1, "eac3")))
        self.assertFalse(plan.video.encode)
        self.assertNotIn("-bsf:v:0", cmd)
        self.assertFalse(plan.needs_work)

    def test_dv_profile8_strip_option(self):
        plan, cmd = self.cmd(media(video(dv=8), audio(1, "eac3")), rules.Settings(strip_dv=True))
        self.assertEqual(cmd[cmd.index("-bsf:v:0") + 1], "dovi_rpu=strip=1")
        self.assertEqual(cmd[cmd.index("-c:v:0") + 1], "copy")

    def test_downscale_1080p_medium(self):
        info = media(video(), audio(1, "eac3"))
        plan, cmd = self.cmd(info, rules.Settings(resolution="1080p", quality="Medium"))
        self.assertTrue(plan.video.encode)
        self.assertEqual(plan.video.scale_width, 1920)
        self.assertEqual(plan.video.target_mbps, 5.0)
        self.assertIn("scale=1920:-2", cmd[cmd.index("-vf") + 1])
        self.assertIn("crf=24", cmd[cmd.index("-x265-params") + 1])
        self.assertIn("hdr10=1", cmd[cmd.index("-x265-params") + 1])

    def test_never_upscales(self):
        info = media(video("h264", 1280, 720, "yuv420p", "High", 40, ""), audio(1, "aac", 2))
        plan = rules.decide(info, rules.Settings(resolution="1080p"))
        self.assertFalse(plan.video.encode)          # 720p source, 1080p limit -> nothing to do
        plan = rules.decide(info, rules.Settings(resolution="1080p", quality="Small"))
        self.assertTrue(plan.video.encode)
        self.assertIsNone(plan.video.scale_width)

    def test_bitrate_never_above_source(self):
        # Hi10P must be re-encoded; "High" (8 Mbps) is capped at the 3 Mbps source
        info = media(video("h264", 1920, 1080, "yuv420p10le", "High 10", 41, "", br=3_000_000), audio(1, "aac", 2))
        plan = rules.decide(info, rules.Settings(quality="High"))
        self.assertTrue(plan.video.encode)
        self.assertEqual(plan.video.target_mbps, 3.0)
        # A supported 3 Mbps file with "High" picked is simply kept
        info = media(video("h264", 1920, 1080, "yuv420p", "High", 41, "", br=3_000_000), audio(1, "aac", 2))
        self.assertFalse(rules.decide(info, rules.Settings(quality="High")).video.encode)

    def test_already_small_video_not_reencoded(self):
        # 1080p at ~2 Mbps, no stream bitrate (MKV): Medium (5 Mbps) would only bloat it
        v = video("h264", 1920, 1080, "yuv420p", "High", 41, "", br=0)
        info = probe.parse({"format": {"duration": "100", "bit_rate": "2200000", "size": "27500000"},
                            "streams": [v, audio(1, "aac", 2)]})
        plan = rules.decide(info, rules.Settings(quality="Medium"))
        self.assertFalse(plan.video.encode)
        self.assertTrue(plan.notes)
        plan = rules.decide(info, rules.Settings(quality="Small"))   # 3 Mbps target > 2 -> still kept
        self.assertFalse(plan.video.encode)
        plan = rules.decide(info, rules.Settings(resolution="720p"))  # downscale still happens
        self.assertTrue(plan.video.encode)
        self.assertLessEqual(plan.video.target_mbps, 2.1)

    def test_hw_encoder_args(self):
        info = media(video(), audio(1, "eac3"))
        _, cmd = self.cmd(info, rules.Settings(resolution="1080p"), encoder="hevc_nvenc")
        self.assertEqual(cmd[cmd.index("-c:v:0") + 1], "hevc_nvenc")
        self.assertEqual(cmd[cmd.index("-b:v:0") + 1], "8.00M")
        self.assertIn("p010le", cmd[cmd.index("-vf") + 1])

    def test_full_gpu_pipeline(self):
        info = media(video(), audio(1, "eac3"))
        s = rules.Settings(resolution="1080p")
        _, cmd = self.cmd(info, s, encoder="hevc_nvenc")
        self.assertLess(cmd.index("-hwaccel"), cmd.index("-i"))
        self.assertEqual(cmd[cmd.index("-vf") + 1], "scale_cuda=w=1920:h=-2:interp_algo=lanczos:format=p010le")
        # fallback / not eligible -> CPU decode
        plan = rules.decide(info, s)
        self.assertNotIn("-hwaccel", build_cmd.build("in.mkv", plan, "o.mkv", "hevc_nvenc", hw_decode=False))
        self.assertNotIn("-hwaccel", build_cmd.build("in.mkv", plan, "o.mkv", "libx265"))
        hi10 = media(video("h264", 1920, 1080, "yuv420p10le", "High 10", 51, ""), audio(1, "aac", 2))
        self.assertNotIn("-hwaccel", self.cmd(hi10, encoder="hevc_nvenc")[1])
        dv5 = media(video(dv=5, trc=""), audio(1, "eac3"))
        self.assertNotIn("-hwaccel", self.cmd(dv5, encoder="hevc_nvenc")[1])
        # audio-only fix never touches the GPU
        self.assertNotIn("-hwaccel", self.cmd(media(video(), audio(1, "dts")), encoder="hevc_nvenc")[1])

    def test_subtitles_mkv_and_mp4(self):
        info = media(video(), audio(1, "aac", 2), sub(2, "subrip"), sub(3, "hdmv_pgs_subtitle"), sub(4, "mov_text"))
        plan, cmd = self.cmd(info)
        self.assertEqual([s.action for s in plan.subs], ["copy", "copy", "srt"])
        plan = rules.decide(info, rules.Settings(container="mp4"))
        self.assertEqual([s.action for s in plan.subs], ["mov_text", "drop", "copy"])
        cmd = build_cmd.build("in.mkv", plan, "out.mp4", encoder="libx265")
        self.assertNotIn("0:3", cmd)
        self.assertIn("hvc1", cmd)

    def test_mp4_converts_flac(self):
        plan = rules.decide(media(video(), audio(1, "flac", 2)), rules.Settings(container="mp4"))
        self.assertTrue(plan.audio[0].convert)
        plan = rules.decide(media(video(), audio(1, "flac", 2)), rules.Settings())
        self.assertFalse(plan.audio[0].convert)

    def test_size_estimate_shrinks(self):
        info = media(video(), audio(1, "dts", 6))
        big = rules.estimate_size(info, rules.decide(info, rules.Settings()))
        small = rules.estimate_size(info, rules.decide(info, rules.Settings(resolution="1080p", quality="Small")))
        self.assertGreater(big, small * 5)


class Features(unittest.TestCase):
    def setUp(self):
        p = mock.patch("tools.ffmpeg", return_value=FFMPEG)
        p.start()
        self.addCleanup(p.stop)

    def test_lang_set_aliases(self):
        self.assertTrue({"en", "eng", "tr", "tur"} <= rules.lang_set("en, tr"))
        self.assertTrue({"ger", "deu"} <= rules.lang_set("de"))
        self.assertEqual(rules.lang_set(""), set())

    def test_language_filter_keeps_wanted_and_untagged(self):
        info = media(video(), audio(1, "eac3", lang="eng"), audio(2, "ac3", lang="tur"),
                     audio(3, "ac3", lang="rus"), audio(4, "aac", 2, lang=""),
                     {"index": 5, "codec_type": "subtitle", "codec_name": "subrip", "tags": {"language": "fre"}},
                     {"index": 6, "codec_type": "subtitle", "codec_name": "subrip", "tags": {"language": "tur"}})
        plan = rules.decide(info, rules.Settings(keep_langs="en tr"))
        self.assertEqual([a.stream.index for a in plan.audio], [1, 2, 4])
        self.assertEqual([s.stream.index for s in plan.subs], [6])
        self.assertEqual(len(plan.dropped_langs), 2)
        self.assertTrue(plan.needs_work)
        self.assertEqual(plan.action_label(), "Remove extra tracks")
        cmd = build_cmd.build("in.mkv", plan, "o.mkv", encoder="libx265")
        self.assertNotIn("0:3", cmd)
        self.assertEqual(cmd[cmd.index("-disposition:a:0") + 1], "default")

    def test_language_filter_never_drops_all_audio(self):
        info = media(video(), audio(1, "eac3", lang="rus"))
        plan = rules.decide(info, rules.Settings(keep_langs="en"))
        self.assertEqual(len(plan.audio), 1)
        self.assertFalse(plan.dropped_langs)

    def test_external_subs_embedded(self):
        info = media(video("h264", 1920, 1080, "yuv420p", "High", 41, ""), audio(1, "aac", 2))
        info.external_subs = [probe.ExternalSub("Movie.tr.srt", "tr", "subrip", "CP1254"),
                              probe.ExternalSub("Movie.en.forced.srt", "en", "subrip", "UTF-8", forced=True),
                              probe.ExternalSub("Movie.de.srt", "de", "subrip", "UTF-8")]
        plan = rules.decide(info, rules.Settings(keep_langs="tr,en"))
        self.assertEqual(plan.action_label(), "Add subtitles")
        cmd = build_cmd.build("in.mkv", plan, "o.mkv", encoder="libx265")
        self.assertEqual(cmd.count("-sub_charenc"), 2)
        self.assertEqual(cmd[cmd.index("-sub_charenc") + 1], "CP1254")
        self.assertIn("1:0", cmd); self.assertIn("2:0", cmd); self.assertNotIn("3:0", cmd)
        self.assertEqual(cmd[cmd.index("-metadata:s:s:0") + 1], "language=tur")
        self.assertEqual(cmd[cmd.index("-disposition:s:1") + 1], "forced")
        self.assertEqual(cmd[cmd.index("-c:v:0") + 1], "copy")
        # switched off
        plan = rules.decide(info, rules.Settings(external_subs=False))
        self.assertFalse(plan.needs_work)

    def test_find_external_subs(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            (d / "Movie.mkv").write_bytes(b"")
            (d / "Movie.srt").write_text("1\n00:00:01,000 --> 00:00:02,000\nhello\n", encoding="utf-8")
            (d / "Movie.tr.srt").write_bytes("1\n00:00:01,000 --> 00:00:02,000\nŞişli ğüı\n".encode("cp1254"))
            (d / "Movie.eng.forced.srt").write_text("x", encoding="utf-8")
            (d / "Other.srt").write_text("x", encoding="utf-8")
            subs = {Path(s.path).name: s for s in probe.find_external_subs(str(d / "Movie.mkv"))}
            self.assertEqual(set(subs), {"Movie.srt", "Movie.tr.srt", "Movie.eng.forced.srt"})
            self.assertEqual(subs["Movie.tr.srt"].language, "tr")
            self.assertEqual(subs["Movie.tr.srt"].charset, "CP1254")
            self.assertEqual(subs["Movie.srt"].charset, "UTF-8")
            self.assertTrue(subs["Movie.eng.forced.srt"].forced)
            self.assertEqual(subs["Movie.eng.forced.srt"].language, "eng")

    def test_charset_detection(self):
        tr = "Şişli'de güzel bir gün. Işık, ağaç, çiçek, öğrenci, İstanbul.\n"
        self.assertEqual(probe.detect_charset(tr.encode("cp1254")), "CP1254")
        self.assertEqual(probe.detect_charset(tr.encode("utf-8")), "UTF-8")
        cz = "Příliš žluťoučký kůň úpěl ďábelské ódy. Łódź, gęś, źrebię.\n"
        self.assertEqual(probe.detect_charset(cz.encode("cp1250")), "CP1250")
        ru = "Съешь же ещё этих мягких французских булок, да выпей чаю.\n"
        self.assertEqual(probe.detect_charset(ru.encode("cp1251")), "CP1251")
        fr = "Le cœur déçu mais l'âme plutôt naïve, Louÿs rêva de crapaüter.\n"
        self.assertEqual(probe.detect_charset(fr.encode("cp1252")), "CP1252")
        self.assertEqual(probe.detect_charset(tr.encode("utf-8-sig")), "UTF-8")

    def test_charset_override(self):
        info = media(video(), audio(1, "aac", 2))
        info.external_subs = [probe.ExternalSub("Movie.srt", "", "subrip", "CP1252")]
        plan = rules.decide(info, rules.Settings(sub_charset="CP1254"))
        cmd = build_cmd.build("in.mkv", plan, "o.mkv", encoder="libx265")
        self.assertEqual(cmd[cmd.index("-sub_charenc") + 1], "CP1254")

    def test_test_clip_args(self):
        info = media(video(), audio(1, "dts"))
        plan = rules.decide(info, rules.Settings())
        cmd = build_cmd.build("in.mkv", plan, "o.mkv", encoder="libx265", start=900, length=30)
        self.assertLess(cmd.index("-ss"), cmd.index("-i"))
        self.assertEqual(cmd[cmd.index("-ss") + 1], "900.000")
        self.assertEqual(cmd[cmd.index("-t") + 1], "30.000")

    def test_force_video_encode_for_test(self):
        info = media(video(dv=8), audio(1, "eac3"))
        plan = rules.decide(info, rules.Settings())
        self.assertFalse(plan.video.encode)
        forced = rules.force_video_encode(plan, info)
        self.assertTrue(forced.video.encode)
        self.assertFalse(plan.video.encode)          # original plan untouched
        self.assertEqual(forced.video.target_mbps, 16.0)


class Report(unittest.TestCase):
    def test_verdicts(self):
        import report
        ok = media(video("h264", 1920, 1080, "yuv420p", "High", 41, ""), audio(1, "aac", 2))
        dts = media(video(), audio(1, "dts"))
        partial = media(video(), audio(1, "dts"), audio(2, "ac3"))
        dv5 = media(video(dv=5, trc=""), audio(1, "eac3"))
        hi10 = media(video("h264", 1920, 1080, "yuv420p10le", "High 10", 51, ""), audio(1, "aac", 2))
        dv8 = media(video(dv=8), audio(1, "eac3"))
        got = [report.assess(i).verdict for i in (ok, dts, partial, dv5, hi10, dv8)]
        self.assertEqual(got, [report.PLAYS, report.AUDIO, report.PARTIAL, report.COLORS, report.VIDEO,
                               report.PLAYS])
        self.assertIn("Dolby Vision P8", report.assess(dv8).details)


if __name__ == "__main__":
    unittest.main()
