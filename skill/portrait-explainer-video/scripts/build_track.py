"""竖屏解说视频 · 把逐句旁白拼成对齐整轨

用法：
  python build_track.py --project <project> [--target-i -16] [--tp -1.5] [--lra 11]

输入：<project>/voiceover/narration.json（scenes[].start + cues[].start 决定每句落点，format.duration 为总长）
      <project>/voiceover/audio/<scene>_c<n>.wav（由 tts.py cues 生成，24k 单声道）
输出：<project>/voiceover/voice_track.wav（48k 立体声，两遍 loudnorm 线性归一，默认 -16 LUFS / -1.5 dBFS）
"""
import argparse
import json
import re
import subprocess
from pathlib import Path


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--project", required=True)
    ap.add_argument("--target-i", type=float, default=-16.0)
    ap.add_argument("--tp", type=float, default=-1.5)
    ap.add_argument("--lra", type=float, default=11.0)
    a = ap.parse_args()

    vo = Path(a.project).resolve() / "voiceover"
    data = json.loads((vo / "narration.json").read_text(encoding="utf-8"))
    total = data["format"]["duration"]

    inputs, delays = [], []
    for sc in data["scenes"]:
        for i, cue in enumerate(sc["cues"], 1):
            wav = vo / "audio" / ("%s_c%d.wav" % (sc["id"], i))
            if not wav.exists():
                raise SystemExit("缺少音频：%s（先跑 tts.py cues）" % wav)
            inputs += ["-i", str(wav)]
            delays.append(round((sc["start"] + cue["start"]) * 1000))

    n = len(inputs) // 2
    parts = ["[%d:a]aresample=48000,adelay=%d:all=1[a%d]" % (i, ms, i) for i, ms in enumerate(delays)]
    mix = "".join("[a%d]" % i for i in range(n)) + "amix=inputs=%d:normalize=0:dropout_transition=0," % n
    tail = "apad,atrim=0:%s" % total

    raw = vo / "voice_raw.wav"
    out = vo / "voice_track.wav"
    p = subprocess.run(
        ["ffmpeg", "-hide_banner", "-y", *inputs, "-filter_complex", ";".join(parts) + ";" + mix + tail,
         "-ar", "48000", "-ac", "2", str(raw)], capture_output=True, text=True)
    if p.returncode:
        raise SystemExit(p.stderr[-800:])

    tmpl = "loudnorm=I=%s:TP=%s:LRA=%s" % (a.target_i, a.tp, a.lra)
    m = subprocess.run(
        ["ffmpeg", "-hide_banner", "-i", str(raw), "-af", tmpl + ":print_format=json", "-f", "null", "-"],
        capture_output=True, text=True).stderr
    j = json.loads(re.search(r"\{[^{}]+\}", m[m.rfind("{"):]).group(0))
    ln = (tmpl + ":measured_I=%s:measured_TP=%s:measured_LRA=%s:measured_thresh=%s:offset=%s:linear=true" % (
        j["input_i"], j["input_tp"], j["input_lra"], j["input_thresh"], j["target_offset"]))
    p = subprocess.run(
        ["ffmpeg", "-hide_banner", "-y", "-i", str(raw), "-af", ln + ",aresample=48000",
         "-ar", "48000", "-ac", "2", "-c:a", "pcm_s16le", str(out)], capture_output=True, text=True)
    if p.returncode:
        raise SystemExit(p.stderr[-800:])
    raw.unlink(missing_ok=True)
    print("已输出 %s（%d 句，总长 %ss）" % (out, n, total))


if __name__ == "__main__":
    main()
