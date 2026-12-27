"""竖屏解说视频 · 旁白合成（阿里云百炼 CosyVoice）

前提：<project>/voiceover/narration.json 已写好，含 scenes[].start/duration 与 cues[].start/end/tts。
凭据：环境变量 DASHSCOPE_API_KEY，或 <project>/.dashscope_key(.txt)（只放一行 Key）。

用法（在任意目录执行，--project 指向视频工程根目录）：
  python tts.py plan   --project <project>
  python tts.py synth  --project <project> --voice longxiaochun_v2 --text "试听句子" --out voiceover/samples/a.wav [--rate 1.15]
  python tts.py cues   --project <project> --voice longxiaochun_v2 [--only s06_c1,s06_c2] [--rate 1.15]

说明：
  - plan  只读：列出每句字幕窗、可念字数、已合成音频时长与是否超窗（超窗就用 --only + --rate 单独重做）。
  - cues  按 narration.json 合成全部句子到 <project>/voiceover/audio/<scene>_c<n>.wav（--only 时只重做指定句子）。
  - 语速参考：CosyVoice v2 默认约 5.5 字/秒；超窗句一般 1.05–1.15 即可落回窗内，不要把语速推到 1.2 以上。
"""
import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

CUES_PER_SEC = 5.5


def project_paths(arg):
    root = Path(arg).resolve()
    vo = root / "voiceover"
    if not (vo / "narration.json").exists():
        sys.exit("找不到 %s（--project 应指向含 voiceover/narration.json 的视频工程根目录）" % (vo / "narration.json"))
    return root, vo


def load_key(root):
    key = os.environ.get("DASHSCOPE_API_KEY", "").strip()
    for name in (".dashscope_key", ".dashscope_key.txt"):
        f = root / name
        if not key and f.exists():
            key = f.read_text(encoding="utf-8").strip()
    if not key:
        sys.exit("缺少 Key：设置环境变量 DASHSCOPE_API_KEY，或写入 %s" % (root / ".dashscope_key.txt"))
    return key


def wav_seconds(path):
    try:
        out = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
            capture_output=True, text=True, timeout=20).stdout.strip()
        return float(out) if out else None
    except Exception:
        return None


def make_synth(key, voice, model, rate, fmt_name):
    import dashscope
    from dashscope.audio.tts_v2 import AudioFormat, SpeechSynthesizer

    dashscope.api_key = key
    fmt = getattr(AudioFormat, fmt_name)
    kwargs = dict(model=model, voice=voice, format=fmt)
    if rate != 1.0:
        kwargs["speech_rate"] = rate
    try:
        return SpeechSynthesizer(**kwargs)
    except TypeError:
        kwargs.pop("speech_rate", None)
        return SpeechSynthesizer(**kwargs)


def iter_cues(data):
    for sc in data["scenes"]:
        for i, cue in enumerate(sc["cues"], 1):
            yield "%s_c%d" % (sc["id"], i), sc, cue


def load_narration(vo):
    return json.loads((vo / "narration.json").read_text(encoding="utf-8"))


def cmd_plan(a):
    root, vo = project_paths(a.project)
    data = load_narration(vo)
    print("项目 %s · 总长 %ss · %d 镜" % (root.name, data["format"]["duration"], len(data["scenes"])))
    bad = 0
    for name, sc, cue in iter_cues(data):
        win = cue["end"] - cue["start"]
        chars = len(cue["tts"])
        f = vo / "audio" / (name + ".wav")
        d = wav_seconds(f) if f.exists() else None
        if d is None:
            state = "未合成"
        elif d <= win:
            state = "OK"
        else:
            state = "TOO LONG"
            bad += 1
        flag = "" if chars <= win * CUES_PER_SEC else "  [字数超预算]"
        print("%-8s 窗 %.2f-%.2f (%.2fs 约 %.0f 字)  %2d 字  音频 %s  %s%s" % (
            name, cue["start"], cue["end"], win, win * CUES_PER_SEC, chars,
            "%.2fs" % d if d is not None else " —  ", state, flag))
    print("超窗句数：%d" % bad)


def cmd_synth(a):
    root, vo = project_paths(a.project)
    syn = make_synth(load_key(root), a.voice, a.model, a.rate, a.fmt)
    audio = syn.call(a.text)
    if not audio:
        sys.exit("合成失败：%s" % (getattr(syn, "last_response", None) or "无返回"))
    out = Path(a.out)
    if not out.is_absolute():
        out = root / out
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(audio)
    print("saved %s  bytes=%d  dur=%s" % (out, len(audio), wav_seconds(out)))


def cmd_cues(a):
    root, vo = project_paths(a.project)
    data = load_narration(vo)
    outdir = vo / "audio"
    outdir.mkdir(exist_ok=True)
    only = set(x.strip() for x in a.only.split(",")) if a.only else None
    key = load_key(root)
    rows = []
    for name, sc, cue in iter_cues(data):
        out = outdir / (name + ".wav")
        if only is None or name in only:
            syn = make_synth(key, a.voice, a.model, a.rate, a.fmt)
            audio = syn.call(cue["tts"])
            if not audio:
                print("FAIL", name, getattr(syn, "last_response", None))
                continue
            out.write_bytes(audio)
        d = wav_seconds(out) if out.exists() else 0.0
        rows.append((name, cue, d or 0.0))
    for name, cue, d in rows:
        win = cue["end"] - cue["start"]
        state = "缺失" if d <= 0 else ("OK" if d <= win else "TOO LONG")
        print("%-8s 窗 %.2f-%.2f (%.2fs)  音频 %.2fs  %s" % (name, cue["start"], cue["end"], win, d, state))
    print("超窗句数：%d" % sum(1 for _, cue, d in rows if d > cue["end"] - cue["start"]))


def main():
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="cmd", required=True)
    for name in ("plan", "synth", "cues"):
        sp = sub.add_parser(name)
        sp.add_argument("--project", required=True)
        if name != "plan":
            sp.add_argument("--voice", required=True)
            sp.add_argument("--model", default="cosyvoice-v2")
            sp.add_argument("--rate", type=float, default=1.0)
            sp.add_argument("--fmt", default=os.environ.get("TTS_FMT", "WAV_24000HZ_MONO_16BIT"))
        if name == "synth":
            sp.add_argument("--text", required=True)
            sp.add_argument("--out", required=True)
        if name == "cues":
            sp.add_argument("--only", default=None, help="逗号分隔的句名，如 s06_c1,s06_c2")
    a = p.parse_args()
    {"plan": cmd_plan, "synth": cmd_synth, "cues": cmd_cues}[a.cmd](a)


if __name__ == "__main__":
    main()
