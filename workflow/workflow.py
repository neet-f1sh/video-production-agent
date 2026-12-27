"""竖屏解说视频 · 一键工作流（HyperFrames + 阿里云百炼 CosyVoice）

把 "写好的 narration.json + 分镜工程" 变成 "带配音成片并自动验收"：
  check → tts → track → render → mux → verify

工程约定（--project 指向视频工程根目录）：
  <project>/index.html、compositions/、assets/、vendor/      HyperFrames 竖屏工程
  <project>/voiceover/narration.json                         逐镜/逐句时间轴与文案（必需）
  <project>/voiceover/audio/<scene>_c<n>.wav                 逐句音频（tts 阶段产出）
  <project>/.dashscope_key(.txt) 或环境变量 DASHSCOPE_API_KEY  百炼 Key（仅 tts 阶段需要）

用法：
  python workflow.py --project <目录>                        # 全流程
  python workflow.py --project <目录> --dry-run              # 只体检并打印计划，不调用 API / 不渲染 / 不写文件
  python workflow.py --project <目录> --skip tts,render      # 跳过指定阶段
  python workflow.py --project <目录> --voice longxiaochun_v2 --tag v3 --force-tts
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

STAGES = ["check", "tts", "track", "render", "mux", "verify"]
RATE_LADDER = [1.0, 1.05, 1.08, 1.12, 1.15, 1.18]   # 逐句对字幕窗时尝试的语速梯度
CUES_PER_SEC = 5.5                                  # CosyVoice v2 默认语速参考（字/秒）
LOUD_I, LOUD_TP, LOUD_LRA = -16.0, -1.5, 11.0       # 旁白轨响度目标

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass


def say(msg=""):
    print(msg, flush=True)


def hr():
    say("-" * 66)


def run(cmd, cwd=None, timeout=None):
    return subprocess.run(cmd, cwd=cwd, capture_output=True, text=True,
                          encoding="utf-8", errors="replace", timeout=timeout)


def find_hyperframes():
    """返回可直接 subprocess 调用的 hyperframes 命令前缀（list）；找不到返回 None。
    兼顾 Windows：npm 全局目录里的 hyperframes.cmd / .local/bin 里的批处理或 sh 启动器。"""
    w = shutil.which("hyperframes")
    if w:
        return [w]
    home = Path.home()
    dirs = []
    if os.environ.get("APPDATA"):
        dirs.append(Path(os.environ["APPDATA"]) / "npm")
    dirs.append(home / ".local" / "bin")
    for d in dirs:
        for ext in (".cmd", ".exe", ".bat"):
            c = d / ("hyperframes" + ext)
            if c.exists():
                return [str(c)]
    sh = home / ".local" / "bin" / "hyperframes"
    if sh.exists() and shutil.which("bash"):
        return ["bash", str(sh)]
    return None


def ffprobe_duration(path):
    r = run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)], timeout=30)
    try:
        return float(r.stdout.strip())
    except ValueError:
        return None


# --------------------------------------------------------------------------- 工程读取

class Project:
    def __init__(self, arg):
        self.root = Path(arg).resolve()
        self.vo = self.root / "voiceover"
        nj = self.vo / "narration.json"
        if not nj.exists():
            raise SystemExit("✗ 找不到 %s（--project 应指向含 voiceover/narration.json 的视频工程根目录）" % nj)
        self.data = json.loads(nj.read_text(encoding="utf-8"))
        fmt = self.data.get("format", {})
        self.total = fmt.get("duration")
        self.audio_dir = self.vo / "audio"
        self.meta_path = self.audio_dir / "_tts_meta.json"
        self.meta = json.loads(self.meta_path.read_text(encoding="utf-8")) if self.meta_path.exists() else {}
        self.cues = []   # (name, scene, cue)
        for sc in self.data["scenes"]:
            for i, cue in enumerate(sc["cues"], 1):
                self.cues.append(("%s_c%d" % (sc["id"], i), sc, cue))

    def wav(self, name):
        return self.audio_dir / (name + ".wav")

    def key(self):
        k = os.environ.get("DASHSCOPE_API_KEY", "").strip()
        for fn in (".dashscope_key", ".dashscope_key.txt"):
            f = self.root / fn
            if not k and f.exists():
                k = f.read_text(encoding="utf-8").strip()
        return k

    def key_source(self):
        if os.environ.get("DASHSCOPE_API_KEY", "").strip():
            return "环境变量 DASHSCOPE_API_KEY"
        for fn in (".dashscope_key", ".dashscope_key.txt"):
            if (self.root / fn).exists():
                return fn
        return ""


# --------------------------------------------------------------------------- 1 check

def stage_check(p, args):
    say("[1/6 check] 环境与文案体检")
    tools = {t: shutil.which(t) for t in ("ffmpeg", "ffprobe")}
    hf = find_hyperframes()
    tools["hyperframes"] = " ".join(hf) if hf else None
    for t, path in tools.items():
        say("  %-12s %s" % (t + ":", path or "✗ 未找到"))
    if not (tools["ffmpeg"] and tools["ffprobe"]):
        raise SystemExit("✗ 缺少 ffmpeg / ffprobe，无法混音与验收")
    say("  %-12s %s" % ("python:", sys.version.split()[0]))
    say("  %-12s %s" % ("project:", p.root.name))
    say("  %-12s %d 镜 / %d 句 / 总长 %ss" % ("narration:", len(p.data["scenes"]), len(p.cues), p.total))

    voice = args.voice or p.data.get("audio", {}).get("voice", {}).get("voice_id")
    say("  %-12s %s" % ("voice:", voice or "（未指定，--voice 必填）"))
    ks = p.key_source()
    say("  %-12s %s" % ("api key:", ("已找到（%s）" % ks) if ks else "未找到（仅 tts 阶段需要）"))

    # 逐句：已有音频是否可复用（需文本、音色一致且不超窗）
    todo, stale, over = [], [], []
    for name, sc, cue in p.cues:
        win = cue["end"] - cue["start"]
        chars = len(cue["tts"])
        wav = p.wav(name)
        d = ffprobe_duration(wav) if wav.exists() else None
        m = p.meta.get(name, {})
        same = (not m) or (m.get("text") == cue["tts"] and (voice is None or m.get("voice") in (None, voice)))
        if args.force_tts:
            todo.append((name, cue, "强制重做"))
        elif d is None:
            todo.append((name, cue, "缺音频"))
        elif not same:
            todo.append((name, cue, "文本/音色已变"))
        elif d > win:
            todo.append((name, cue, "超窗 %.2fs>%.2fs" % (d, win)))
        budget_flag = "" if chars <= win * CUES_PER_SEC else "  [字数超预算]"
        if d is not None and d > win and same and not args.force_tts:
            over.append(name)
        say("  %-8s 窗 %.2f-%.2f (%4.2fs 约%2.0f字) %2d字  音频 %s %s%s" % (
            name, cue["start"], cue["end"], win, win * CUES_PER_SEC, chars,
            ("%5.2fs" % d) if d is not None else "  —  ",
            ("OK" if d is not None and d <= win else ("超窗" if d is not None else "缺失")), budget_flag))

    say("  → 需要合成/重做：%d 句%s" % (len(todo), ("（%s）" % "、".join(t[0] for t in todo)) if todo else ""))
    if todo and not ks:
        say("  ! 有 %d 句待合成但未找到百炼 Key：写入 <project>/.dashscope_key.txt 或设 DASHSCOPE_API_KEY" % len(todo))
    html_ok = (p.root / "index.html").exists() and (p.root / "compositions").is_dir()
    say("  %-12s %s" % ("工程文件:", "index.html + compositions/ 存在" if html_ok else "✗ 缺少 index.html 或 compositions/（仅影响 render 阶段）"))
    return {"tools": tools, "todo": todo, "voice": voice, "has_key": bool(ks), "html_ok": html_ok}


# --------------------------------------------------------------------------- 2 tts

def make_synth(key, voice, model, rate, fmt_name):
    import dashscope
    from dashscope.audio.tts_v2 import AudioFormat, SpeechSynthesizer
    dashscope.api_key = key
    kwargs = dict(model=model, voice=voice, format=getattr(AudioFormat, fmt_name))
    if rate != 1.0:
        kwargs["speech_rate"] = rate
    try:
        return SpeechSynthesizer(**kwargs)
    except TypeError:
        kwargs.pop("speech_rate", None)
        return SpeechSynthesizer(**kwargs)


def stage_tts(p, args, st):
    say("[2/6 tts] 逐句合成并对齐字幕窗")
    todo = st["todo"]
    voice = st["voice"]
    if not voice:
        raise SystemExit("✗ 未指定音色：加 --voice <voice_id>，或在 narration.json 写 audio.voice.voice_id")
    if not todo:
        say("  %d 句音频均已就绪（文本一致且不超窗），跳过合成；需要重做加 --force-tts 或指定新 --voice" % len(p.cues))
    else:
        key = p.key()
        if not key:
            raise SystemExit("✗ 缺少百炼 API Key：写入 %s 或设置环境变量 DASHSCOPE_API_KEY" % (p.root / ".dashscope_key.txt"))
        p.audio_dir.mkdir(exist_ok=True)
        fmt = os.environ.get("TTS_FMT", "WAV_24000HZ_MONO_16BIT")
        for name, cue, reason in todo:
            win = cue["end"] - cue["start"]
            wav = p.wav(name)
            ok, best = False, None
            for rate in RATE_LADDER:
                syn = make_synth(key, voice, args.model, rate, fmt)
                audio = syn.call(cue["tts"])
                if not audio:
                    raise SystemExit("✗ %s 合成失败：%s" % (name, getattr(syn, "last_response", None) or "无返回"))
                wav.write_bytes(audio)
                d = ffprobe_duration(wav) or 0.0
                best = (rate, d)
                if d <= win:
                    ok = True
                    break
            p.meta[name] = {"text": cue["tts"], "voice": voice, "rate": best[0], "dur": round(best[1], 3)}
            say("  %-8s %-14s → 语速 %.2f×  音频 %.2fs  窗 %.2fs  %s" % (
                name, reason, best[0], best[1], win, "OK" if ok else "✗ 仍超窗（语速已到上限 %.2f×）" % RATE_LADDER[-1]))
            if not ok:
                raise SystemExit("✗ %s 在语速 %.2f× 下仍超窗，请缩短文案或放宽 cue" % (name, RATE_LADDER[-1]))
        p.meta_path.write_text(json.dumps(p.meta, ensure_ascii=False, indent=2), encoding="utf-8")

    # 汇总（含复用句子）
    bad = 0
    for name, sc, cue in p.cues:
        d = ffprobe_duration(p.wav(name)) if p.wav(name).exists() else None
        win = cue["end"] - cue["start"]
        if d is None:
            bad += 1
            say("  ✗ %s 缺音频" % name)
        elif d > win:
            bad += 1
            say("  ✗ %s 超窗 %.2fs > %.2fs" % (name, d, win))
    say("  → 逐句对窗：%d 句全部落窗" % len(p.cues) if bad == 0 else "  → ✗ %d 句未落窗" % bad)
    if bad:
        raise SystemExit(1)


# --------------------------------------------------------------------------- 3 track

def stage_track(p, args, st):
    say("[3/6 track] 按时间轴拼轨 + 两遍响度归一")
    if not (shutil.which("ffmpeg") and shutil.which("ffprobe")):
        raise SystemExit("✗ 缺少 ffmpeg / ffprobe")
    total = p.total
    inputs, delays = [], []
    for name, sc, cue in p.cues:
        wav = p.wav(name)
        if not wav.exists():
            raise SystemExit("✗ 缺少音频 %s（先跑 tts 阶段）" % wav)
        inputs += ["-i", str(wav)]
        delays.append(round((sc["start"] + cue["start"]) * 1000))
    n = len(delays)
    parts = ["[%d:a]aresample=48000,adelay=%d:all=1[a%d]" % (i, ms, i) for i, ms in enumerate(delays)]
    mix = "".join("[a%d]" % i for i in range(n)) + "amix=inputs=%d:normalize=0:dropout_transition=0," % n
    tail = "apad,atrim=0:%s" % total
    raw, out = p.vo / "voice_raw.wav", p.vo / "voice_track.wav"
    r = run(["ffmpeg", "-hide_banner", "-y", *inputs, "-filter_complex", ";".join(parts) + ";" + mix + tail,
             "-ar", "48000", "-ac", "2", str(raw)])
    if r.returncode:
        raise SystemExit("✗ ffmpeg 拼轨失败：\n" + r.stderr[-600:])

    tmpl = "loudnorm=I=%s:TP=%s:LRA=%s" % (LOUD_I, LOUD_TP, LOUD_LRA)
    m = run(["ffmpeg", "-hide_banner", "-i", str(raw), "-af", tmpl + ":print_format=json", "-f", "null", "-"]).stderr
    j = json.loads(re.search(r"\{[^{}]+\}", m[m.rfind("{"):]).group(0))
    ln = (tmpl + ":measured_I=%s:measured_TP=%s:measured_LRA=%s:measured_thresh=%s:offset=%s:linear=true" % (
        j["input_i"], j["input_tp"], j["input_lra"], j["input_thresh"], j["target_offset"]))
    r = run(["ffmpeg", "-hide_banner", "-y", "-i", str(raw), "-af", ln + ",aresample=48000",
             "-ar", "48000", "-ac", "2", "-c:a", "pcm_s16le", str(out)])
    if r.returncode:
        raise SystemExit("✗ ffmpeg 响度归一失败：\n" + r.stderr[-600:])
    raw.unlink(missing_ok=True)
    say("  → %s（%d 句 / %.2fs）" % (out.relative_to(p.root), n, ffprobe_duration(out) or 0))


# --------------------------------------------------------------------------- 4 render

def stage_render(p, args, st):
    say("[4/6 render] HyperFrames 渲染静音画面")
    hf = find_hyperframes()
    if not hf:
        raise SystemExit("✗ 未找到 hyperframes 命令（npm i -g hyperframes）")
    if not st["html_ok"]:
        raise SystemExit("✗ 工程缺少 index.html 或 compositions/，无法渲染")
    (p.root / "renders").mkdir(exist_ok=True)
    out = p.root / "renders" / ("%s_%s_silent.mp4" % (p.root.name, args.tag))
    say("  $ hyperframes render -o %s" % out.relative_to(p.root))
    t0 = time.time()
    r = run([*hf, "render", "-o", str(out)], cwd=str(p.root))
    lines = [re.sub(r"\x1b\[[0-9;]*m", "", x) for x in (r.stdout + "\n" + r.stderr).splitlines() if x.strip()]
    for x in lines[-4:]:
        say("    " + x.strip())
    if r.returncode or not out.exists():
        raise SystemExit("✗ 渲染失败（退出码 %s）" % r.returncode)
    say("  → %s  %.2f MB  耗时 %.0fs" % (out.relative_to(p.root), out.stat().st_size / 1e6, time.time() - t0))
    return out


# --------------------------------------------------------------------------- 5 mux

def stage_mux(p, args, st):
    say("[5/6 mux] 混入旁白轨")
    silent = p.root / "renders" / ("%s_%s_silent.mp4" % (p.root.name, args.tag))
    track = p.vo / "voice_track.wav"
    if not silent.exists():
        raise SystemExit("✗ 找不到 %s（先跑 render 阶段）" % silent)
    if not track.exists():
        raise SystemExit("✗ 找不到 %s（先跑 track 阶段）" % track)
    out = p.root / "renders" / ("%s_%s_voice.mp4" % (p.root.name, args.tag))
    r = run(["ffmpeg", "-hide_banner", "-y", "-i", str(silent), "-i", str(track), "-map", "0:v", "-map", "1:a",
             "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2",
             "-movflags", "+faststart", "-shortest", str(out)])
    if r.returncode or not out.exists():
        raise SystemExit("✗ 混音失败：\n" + r.stderr[-600:])
    say("  → %s  %.2f MB" % (out.relative_to(p.root), out.stat().st_size / 1e6))
    return out


# --------------------------------------------------------------------------- 6 verify

def speech_onsets(path, total):
    """用静音检测反推每段语音的开口时间（-38 dB / 0.45s 以上算静音）。"""
    r = run(["ffmpeg", "-hide_banner", "-i", str(path), "-af", "silencedetect=n=-38dB:d=0.45", "-f", "null", "-"])
    starts = [float(x) for x in re.findall(r"silence_start: ([\d.]+)", r.stderr)]
    ends = [float(x) for x in re.findall(r"silence_end: ([\d.]+)", r.stderr)]
    segs, prev = [], 0.0
    for s, e in zip(starts, ends):
        if s - prev > 0.08:
            segs.append((prev, s))
        prev = e
    if total - prev > 0.08:
        segs.append((prev, total))
    return [s for s, e in segs if e - s >= 0.2]


def stage_verify(p, args, st):
    say("[6/6 verify] 成片自动验收")
    out = p.root / "renders" / ("%s_%s_voice.mp4" % (p.root.name, args.tag))
    if not out.exists():
        raise SystemExit("✗ 找不到成片 %s" % out)
    checks = []   # (项目, 通过?, 详情)

    pr = json.loads(run(["ffprobe", "-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(out)]).stdout)
    v = next((s for s in pr["streams"] if s["codec_type"] == "video"), {})
    a = next((s for s in pr["streams"] if s["codec_type"] == "audio"), {})
    dur = float(pr["format"]["duration"])
    checks.append(("视频编码", v.get("codec_name") == "h264", "%s %s×%s %s fps" % (
        v.get("codec_name"), v.get("width"), v.get("height"), v.get("r_frame_rate"))))
    checks.append(("竖屏 1080×1920", (v.get("width"), v.get("height")) == (1080, 1920), "要求 1080×1920"))
    checks.append(("帧率 30", v.get("r_frame_rate") == "30/1", str(v.get("r_frame_rate"))))
    checks.append(("音轨 AAC 48k 立体声", (a.get("codec_name"), a.get("sample_rate"), a.get("channels")) == ("aac", "48000", 2),
                   "%s %s Hz %s ch" % (a.get("codec_name"), a.get("sample_rate"), a.get("channels"))))
    checks.append(("时长与旁白轨一致", abs(dur - p.total) <= 0.15, "成片 %.2fs / 目标 %ss" % (dur, p.total)))

    ln = run(["ffmpeg", "-hide_banner", "-i", str(out), "-af", "ebur128=peak=true", "-f", "null", "-"]).stderr
    i_m = re.findall(r"I:\s+(-?[\d.]+) LUFS", ln)
    p_m = re.findall(r"Peak:\s+(-?[\d.]+) dBFS", ln)
    lufs = float(i_m[-1]) if i_m else None
    peak = float(p_m[-1]) if p_m else None
    checks.append(("整片响度 ≈ %.0f LUFS" % LOUD_I, lufs is not None and abs(lufs - LOUD_I) <= 1.5, "实测 %s LUFS" % lufs))
    checks.append(("真峰值 ≤ %.1f dBFS" % (LOUD_TP + 0.5), peak is not None and peak <= LOUD_TP + 0.5, "实测 %s dBFS" % peak))

    onsets = speech_onsets(out, dur)
    rows, bad, used = [], 0, set()
    for name, sc, cue in p.cues:
        expect = sc["start"] + cue["start"]
        idx = next((i for i, o in enumerate(onsets) if i not in used and o >= expect - 0.25), None)
        if idx is None:
            rows.append((name, expect, None, None, False))
            bad += 1
            continue
        used.add(idx)
        delta = onsets[idx] - expect
        ok = -0.05 <= delta <= 0.45
        bad += 0 if ok else 1
        rows.append((name, expect, onsets[idx], delta, ok))
    checks.append(("旁白开口点贴合字幕入点（%d 句）" % len(p.cues), bad == 0,
                   "容差 0 ~ +0.45s（TTS 句首换气约 0.1s）" + ("" if bad == 0 else "，%d 句越界" % bad)))

    say("")
    for item, ok, detail in checks:
        say("  [%s] %-28s %s" % ("PASS" if ok else "FAIL", item, detail))
    say("")
    say("  逐句落点（期望 = 镜起点 + cue 起点）：")
    for name, expect, actual, delta, ok in rows:
        say("    %-8s 期望 %6.2fs  开口 %s  偏差 %s  %s" % (
            name, expect, ("%6.2fs" % actual) if actual is not None else "  —   ",
            ("%+.2fs" % delta) if delta is not None else " —  ", "OK" if ok else "✗"))
    if len(onsets) > len(used):
        say("  （另有 %d 个语音片段未能对应到 cue，检查是否有句内长停顿）" % (len(onsets) - len(used)))

    report = p.root / "renders" / ("%s_%s_verify.txt" % (p.root.name, args.tag))
    with report.open("w", encoding="utf-8") as f:
        f.write("成片：%s\n规格：%s×%s %s %s fps · %s %s %sHz %sch · %.2fs · %.2f MB\n\n" % (
            out.name, v.get("width"), v.get("height"), v.get("codec_name"), v.get("r_frame_rate"),
            a.get("codec_name"), a.get("sample_rate"), a.get("channels"), a.get("channels"), dur, out.stat().st_size / 1e6))
        for item, ok, detail in checks:
            f.write("[%s] %s — %s\n" % ("PASS" if ok else "FAIL", item, detail))
        f.write("\n逐句落点：\n")
        for name, expect, actual, delta, ok in rows:
            f.write("  %-8s 期望 %.2fs  开口 %s  偏差 %s  %s\n" % (
                name, expect, ("%.2fs" % actual) if actual is not None else "-", ("%+.2fs" % delta) if delta is not None else "-",
                "OK" if ok else "FAIL"))
    say("  验收报告：%s" % report.relative_to(p.root))
    passed = all(ok for _, ok, _ in checks)
    say("")
    say("✅ 验收通过：%s" % out.relative_to(p.root) if passed else "❌ 验收未通过，见上表")
    return passed


# --------------------------------------------------------------------------- main

def main():
    ap = argparse.ArgumentParser(description="竖屏解说视频一键工作流（check → tts → track → render → mux → verify）")
    ap.add_argument("--project", required=True, help="视频工程根目录（含 voiceover/narration.json）")
    ap.add_argument("--voice", default=None, help="CosyVoice 音色 id，缺省取 narration.json 的 audio.voice.voice_id")
    ap.add_argument("--model", default="cosyvoice-v2")
    ap.add_argument("--tag", default="wf", help="输出文件后缀：renders/<project>_<tag>_{silent,voice}.mp4（默认 wf）")
    ap.add_argument("--skip", default="", help="跳过的阶段，逗号分隔，如 tts,render")
    ap.add_argument("--force-tts", action="store_true", help="忽略已有音频，全部重新合成")
    ap.add_argument("--dry-run", action="store_true", help="只做 check 并打印计划，不调用 API、不渲染、不写文件")
    args = ap.parse_args()

    p = Project(args.project)
    skip = {s.strip() for s in args.skip.split(",") if s.strip()}
    bad_skip = skip - set(STAGES)
    if bad_skip:
        raise SystemExit("✗ 未知阶段：%s（可选 %s）" % ("、".join(bad_skip), "、".join(STAGES)))

    say("=" * 66)
    say("竖屏解说视频一键工作流 · %s · tag=%s" % (p.root.name, args.tag))
    say("=" * 66)
    st = stage_check(p, args)
    hr()
    if args.dry_run:
        say("（dry-run：仅体检与计划，未调用 API / 未渲染 / 未写文件）")
        say("  计划：")
        say("   · tts    %s" % (("合成/重做 %d 句：%s" % (len(st["todo"]), "、".join(t[0] for t in st["todo"]))) if st["todo"] else "复用现有音频，无需调用 API"))
        say("   · track  拼 %d 句 → voiceover/voice_track.wav（%.0f LUFS / TP %.1f）" % (len(p.cues), LOUD_I, LOUD_TP))
        say("   · render hyperframes render -o renders/%s_%s_silent.mp4" % (p.root.name, args.tag))
        say("   · mux    混 AAC 192k → renders/%s_%s_voice.mp4" % (p.root.name, args.tag))
        say("   · verify 规格 / 响度 / 开口点对位 / 输出 %s_%s_verify.txt" % (p.root.name, args.tag))
        say("跳过阶段：%s" % ("、".join(sorted(skip)) if skip else "无"))
        return 0

    t0 = time.time()
    if "tts" not in skip:
        hr(); stage_tts(p, args, st)
    if "track" not in skip:
        hr(); stage_track(p, args, st)
    if "render" not in skip:
        hr(); stage_render(p, args, st)
    if "mux" not in skip:
        hr(); stage_mux(p, args, st)
    passed = True
    if "verify" not in skip:
        hr(); passed = stage_verify(p, args, st)
    say("")
    say("总耗时 %.0fs" % (time.time() - t0))
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
