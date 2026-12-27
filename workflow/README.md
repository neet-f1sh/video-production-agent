# 竖屏解说视频 · 一键工作流

把「写好的分镜工程 + narration.json」一条命令做成「带配音成片 + 自动验收报告」。
本工作流是 skill `portrait-explainer-video` 的可执行版：skill 写"怎么做"，`workflow.py` 把六个阶段串成一条流水线。

```
 [1 check] ──► [2 tts] ──► [3 track] ──► [4 render] ──► [5 mux] ──► [6 verify]
  环境/文案体检   逐句合成并按     按时间轴拼轨       HyperFrames     混入旁白轨     规格/响度/落点
                字幕窗自动调速    两遍 loudnorm     渲染静音画面      AAC 192k      自动出报告
```

## 六个阶段做什么

| 阶段 | 输入 | 动作 | 产出 | 失败即停条件 |
|---|---|---|---|---|
| 1 check | 工程目录、narration.json | 检查 ffmpeg / ffprobe / hyperframes、逐句比对"已有音频是否可复用"、提示 Key 状态 | 体检表 + 待合成清单 | 缺 ffmpeg/ffprobe |
| 2 tts | 待合成清单、百炼 Key | CosyVoice v2 逐句合成；超过字幕窗的句子自动按 `1.0→1.05→1.08→1.12→1.15→1.18×` 提语速重试；写 `_tts_meta.json` 记录文本/音色/语速，文本或音色变了会自动重做 | `voiceover/audio/<scene>_c<n>.wav` | 缺 Key；1.18× 仍超窗 |
| 3 track | 逐句 wav + 时间轴 | 每句按 `镜起点 + cue 起点` 落位（adelay），amix 后两遍 loudnorm 线性归一 | `voiceover/voice_track.wav`（48k 立体声，-16 LUFS / -1.5 dBFS） | 缺音频、ffmpeg 报错 |
| 4 render | HyperFrames 工程 | `hyperframes render -o renders/<工程>_<tag>_silent.mp4` | 静音画面 mp4 | 无 hyperframes、渲染失败 |
| 5 mux | 静音 mp4 + 旁白轨 | `-c:v copy -c:a aac -b:a 192k -ar 48000 -ac 2 -movflags +faststart` | `renders/<工程>_<tag>_voice.mp4` | 缺上游文件 |
| 6 verify | 成片 | ffprobe 规格、ebur128 响度与真峰值、silencedetect 反推每句开口点与字幕入点比对 | `renders/<工程>_<tag>_verify.txt` + PASS/FAIL 表 | 任一检查 FAIL → 退出码 1 |

## 前置条件

- Python 3.9+、FFmpeg / ffprobe（6.x 实测）；做视频那几步另需 Node 与 `npm i -g hyperframes`（0.10.x 实测）。
- 配音需要百炼 API Key：写进 `<工程目录>/.dashscope_key.txt`（只放一行），或设环境变量 `DASHSCOPE_API_KEY`；再 `pip install dashscope`。
- 工程目录结构（`--project` 指向它）：

```text
<project>/
├── index.html  compositions/  assets/  vendor/      # HyperFrames 竖屏工程
├── voiceover/
│   ├── narration.json                               # 必需：逐镜/逐句时间轴与文案
│   ├── audio/<scene>_c<n>.wav                       # tts 阶段产出
│   └── voice_track.wav                              # track 阶段产出
└── renders/                                         # render / mux / verify 产出
```

`narration.json` 关键字段：`format.duration`（总秒数）、`audio.voice.voice_id`（缺省音色）、
`scenes[].start/duration`、`scenes[].cues[].{start,end,tts}`（`start/end` 为镜头内相对秒数，`tts` 为朗读文本）。

## 快速开始

```bash
# 0) 干跑：只体检 + 打印计划，不调 API、不渲染、不写任何文件
python workflow.py --project ../trex-report --dry-run

# 1) 全流程（音色缺省读 narration.json 的 audio.voice.voice_id）
python workflow.py --project ../trex-report --voice longxiaochun_v2

# 2) 只做配音对齐与拼轨（不出片）
python workflow.py --project ../trex-report --skip render,mux,verify

# 3) 只重新出片与验收（不碰音频）
python workflow.py --project ../trex-report --skip tts,track

# 4) 改了文案要全部重配
python workflow.py --project ../trex-report --force-tts
```

## 参数

| 参数 | 默认 | 说明 |
|---|---|---|
| `--project` | 必填 | 视频工程根目录（含 `voiceover/narration.json`） |
| `--voice` | narration.json 中的 `voice_id` | CosyVoice 音色，如 `longxiaochun_v2`、`longshu_v2` |
| `--model` | `cosyvoice-v2` | 百炼语音合成模型 |
| `--tag` | `wf` | 输出后缀：`renders/<工程>_<tag>_{silent,voice}.mp4` 与 `_verify.txt` |
| `--skip` | 空 | 跳过的阶段，逗号分隔：`tts,track,render,mux,verify` |
| `--force-tts` | 关 | 忽略已有音频与 `_tts_meta.json`，全部重新合成 |
| `--dry-run` | 关 | 只做 check 阶段并打印计划 |

## 验收标准（verify 阶段自动判定）

- 视频 H.264、1080×1920、30 fps；音轨 AAC、48 kHz、2 声道。
- 成片时长与 `format.duration` 相差 ≤ 0.15 s。
- 整片响度 ≈ -16 LUFS（±1.5）、真峰值 ≤ -1.0 dBFS。
- 每句旁白开口点相对字幕入点的偏差在 0 ~ +0.45 s 之间（TTS 句首换气约 0.1 s 属正常），且句句一一对应。
- 任一不满足 → 打印 FAIL 项、报告照常落盘、进程退出码为 1，可直接接 CI。

## 设计取舍

- **默认复用、按需重做**：check 阶段用 `_tts_meta.json` 比对"文本 + 音色 + 窗口"，只有变了或超窗的句子才调用 API，重复运行不浪费额度。
- **超窗自愈**：不改字幕节奏，先在语速梯度里找第一档能落窗的语速；到 1.18× 仍超窗才报错，提示改文案或放宽 cue。
- **验收靠证据**：响度用 ebur128、开口点用 silencedetect 反推，不靠"渲染成功"就当完成。
- **Key 不进产物**：Key 只从工程根目录的 key 文件或环境变量读取，不写入任何输出文件。
