# 视频制作智能体 · 霸王龙体检报告

一套「从选题到带配音成片」的竖屏科普短视频制作方案，以 85 秒竖屏短片《霸王龙体检报告》为示例，全部过程资产公开在此仓库：

- **`skill/portrait-explainer-video/`** — 可复用的 Agent Skill（怎么做）：六阶段方法论、HyperFrames 工程规范与踩坑、去 AI 味文案清单、可复用脚本。
- **`workflow/`** — 可执行的一键工作流（怎么落地）：`python workflow.py --project <工程>` 一条命令完成 体检 → 配音对窗 → 拼轨混音 → 渲染 → 混入音轨 → 自动验收。
- **`example/`** — 完整示例：分镜概念图（`storyboard/`）、HyperFrames 竖屏工程（`trex-report/`）、旁白稿与字幕时间轴（`voiceover/narration.json`）、成片 `renders/trex-report_final_voice.mp4`（1080×1920 · 30fps · 85.0s · H.264 + AAC）。

## 成片

| 项 | 值 |
|---|---|
| 成片 | `example/trex-report/renders/trex-report_final_voice.mp4` |
| 规格 | 1080×1920 竖屏 · 30 fps · 85.0 s · H.264 + AAC 48 kHz 立体声 · 约 25 MB |
| 视觉 | 档案 / 测量风格，页岩墨绿 + 骨白 + 琥珀黄，9 镜硬切 |
| 配音 | 龙小淳（阿里云百炼 CosyVoice `longxiaochun_v2`），21 句逐句对齐字幕窗 |
| 响度 | -16 LUFS / 真峰值 -1.5 dBFS |

分镜（每镜硬切，画面带动效，底部字幕条逐句出现）：

| 镜 | 时间 | 内容 | 主要动效 |
|---|---|---|---|
| 01 | 0–5s | 3.5 吨 · 咬合力 | 大数字弹入、咬合力标尺 18,014–34,522 N 拉出、剪影滑入 |
| 02 | 5–16s | 身份档案 | 扫描光束揭开剪影、四项数据登记 |
| 03 | 16–29s | 60 颗锯齿牙 | 60 计数动画、头骨照片标注、咬合力弹出镜头轻震 |
| 04 | 29–42s | 感官 | 反色"伪 CT"头骨、三处标记依次点亮、感官列表逐行变亮 |
| 05 | 42–50s | 速度 22 km/h | 5 / 10 / 22 km/h 对比条依次拉长、剪影跑过跑道 |
| 06 | 50–61s | 小短手 ≈200 kg | 数字滚动到 200、圈出前肢 + ≈1 m 引线、用途猜想弹出 |
| 07 | 61–74s | 38 岁成年 / ≈36°C | 38 条骨龄细环逐条长出、温度计水银升到 36 |
| 08 | 74–80s | 66 Ma 灭绝 | 小行星光点俯冲 → 撞击闪光 → 变暗 → 结论浮现 |
| 09 | 80–85s | 片尾落版 | 扫描线扫出全身剪影 → 片名 → 三数字回顾 → 素材署名 |

## 仓库结构

```text
.
├── README.md
├── skill/
│   └── portrait-explainer-video/
│       ├── SKILL.md                     # 六阶段工作流说明（环境→素材→分镜→工程→文案→配音→渲染验收）
│       ├── scripts/tts.py               # 逐句合成 / 对窗 / 单句提速重做
│       ├── scripts/build_track.py       # 拼轨 + 两遍 loudnorm
│       └── references/
│           ├── hyperframes-notes.md     # 工程骨架、lint 规则、素材下载、抽帧核对
│           └── script-polish.md         # 去 AI 味清单 + 18 组改写对照
├── workflow/
│   ├── README.md                        # 一键工作流说明（阶段、参数、验收标准）
│   └── workflow.py                      # check → tts → track → render → mux → verify
└── example/
    ├── storyboard/                      # 9 镜概念图（00-overview.png 联系表 + frames-png/ + 源 HTML）
    └── trex-report/                     # HyperFrames 竖屏工程
        ├── index.html  compositions/  assets/  vendor/
        ├── voiceover/narration.json     # 逐镜/逐句时间轴与两版文案（text / tts）
        └── renders/trex-report_final_voice.mp4
```

## 怎么用

**1. 作为 Skill 使用**：把 `skill/portrait-explainer-video/` 复制到 Trae 的 `~/.trae-cn/skills/`（全局）或任意项目的 `.trae/skills/` 下，新开会话后直接说"用竖屏解说视频的流程做一个 XX 主题的视频"。

**2. 作为工作流使用**（需要 Python 3.9+、FFmpeg、Node + `npm i -g hyperframes`，配音另需 `pip install dashscope` 与百炼 API Key）：

```bash
# 干跑：只体检 + 打印计划，不调 API、不渲染、不写文件
python workflow/workflow.py --project example/trex-report --dry-run

# 全流程（已有音频会直接复用；文本或音色变了才重新调用 TTS）
python workflow/workflow.py --project example/trex-report --voice longxiaochun_v2
```

Key 通过环境变量 `DASHSCOPE_API_KEY` 或工程根目录 `.dashscope_key.txt` 提供，不会写入任何产物。细节见 [`workflow/README.md`](workflow/README.md)。

**3. 只重新出片**：工程已带齐 `voiceover/narration.json` 与画面源文件，装好 HyperFrames 后 `cd example/trex-report && hyperframes render` 即可重渲画面（逐句音频与旁白轨未纳入仓库，可用 `workflow/` 重新生成）。

## 制作流程（六阶段）

```text
 选题资料与素材 → 分镜概念图（先确认） → HyperFrames 竖屏工程 → 字幕与旁白稿（润色） → 配音（试听→定型→对窗） → 渲染混音与验收
```

- 文案经过一版"去 AI 味"润色：口语连接词、具体动作与量词、短句留白，删去排比对仗；第二版 21 句全部按字幕窗校验时长。
- 配音先做 5 个音色同句试听，选定龙小淳后合成全片；19 句默认语速落窗，2 句超窗句自动提速（1.15× / 1.07×）重做。
- 验收由 `workflow.py` 自动完成：编码/分辨率/帧率、时长一致、-16 LUFS / 真峰值、每句开口点与字幕入点偏差（0 ~ +0.45 s），报告落盘。

## 素材与数据来源

- 霸王龙剪影：`Tyrannosaurus rex silhouette.svg`，Wikimedia Commons，CC BY 4.0
- 头骨照片：`Tyrannosaurus Rex Skull (cast).jpg`，Wikimedia Commons，CC0
- 其余图形、图表与动态效果为自制 SVG / CSS
- 事实参考：AMNH · Smithsonian · 科普中国 · NHM London · PMC 相关研究
