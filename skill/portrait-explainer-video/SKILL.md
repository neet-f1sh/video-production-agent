---
name: portrait-explainer-video
description: Make a vertical narrated explainer video end to end with HyperFrames motion scenes and Bailian CosyVoice voiceover. Use when asked to produce a portrait explainer video or reuse this pipeline.
---

# 竖屏解说视频工作流（HyperFrames + 百炼 CosyVoice）

把"一个主题的科普解说竖屏短片"从选题做到带配音成片：1080×1920、30fps、约 85 秒、硬切 9 镜、档案/测量风格图文动效（剪影 + 图表 + 大字数字），解说配音，字幕内嵌在画面里。每个阶段先产出可看的东西给用户确认，再进下一阶段；不要一口气写完再给结果。

## 0. 环境自检

```bash
hyperframes --version && ffmpeg -version | head -1 && node -v
```

- 缺 HyperFrames 就全局装：`npm i -g hyperframes`（国内换 npmmirror 源）；缺 FFmpeg 让用户或装到 `~/.local/bin`。
- Windows 上这些命令在沙箱里常报文件/网络权限拒绝，统一用非沙箱方式执行；Python 临时目录写 `C:/Users/<user>/AppData/Local/Temp/...`，不要 `/tmp`。
- 不要往 C 盘系统目录装东西；Python 包用用户现有解释器装（`pip install dashscope` 即可）。

## 1. 选题资料与素材（先于一切）

- 定主题后先列"能上画面的硬信息"：每个数字/结论对应一个画面元素（大字数字、图表、剪影），并记来源（博物馆、论文/PMC、权威科普）。片尾署名要列数据来源，不编数字。
- 素材：优先 Wikimedia Commons（CC0/CC BY）与 Openclipart（CC0）的静态矢量/照片，其余讲解图形全部自制 SVG/CSS。记下每份素材的名称、许可、作者。
- 国内网络环境下 YouTube / archive.org / Pexels / Pixabay 基本不可达，直接换源，不要反复重试；可达的是 upload.wikimedia.org、openclipart.org、npmmirror、mixkit、bilibili。下载与 API 细节见 `references/hyperframes-notes.md` 第 6 节。
- 改问用户前先确认两件事：横屏还是竖屏、素材是否必须免费可商用（练习作业通常接受 CC BY/CC0 署名即可）。

## 2. 分镜概念图（先给用户看，再写工程）

- 在 `storyboard/` 用纯静态 HTML/CSS 把 9 镜各画一张 1080×1920 概念图（`style.css` + `frames/*.html` + `overview.html` 总览联系表），用本机 chrome-headless-shell 或 HyperFrames 截图成 PNG，交付联系表 + 每镜说明表（画面 / 屏上文字 / 动效 / 时长 / 旁白方向）。
- 视觉语言先定一套令牌并在后续场景里原样复用：底色、面板色、主文字色、点缀色（1 主 + 1 辅）、两条弱线；字体层级：DIN 超大字（数字 170–350px）、中文大标 90–110px、正文 28–38px、等宽角标 18–26px。
- 每镜固定骨架：页眉（档案编号 / 栏目名）+ 内容区 + 底部字幕条（left/right 110、bottom 128、高 92、38px 粗体、`rgba(底, .72)` 底）+ 页脚（`FRAME 0X / 09` · 本镜动效一句话 · `1080 × 1920 · 30 FPS`）。两侧可加刻度尺装饰。
- 用户对概念图逐镜确认（含剪影/照片替换）后再进入工程阶段；概念图里的字号、坐标、类名可直接搬到场景文件。

## 3. 搭 HyperFrames 竖屏工程

```bash
hyperframes init <name> --example blank --resolution portrait --non-interactive --skip-skills --skill=hyperframes
```

- 重写 `index.html`：根 `main`（`data-duration` = 总秒数），每镜一个 `class="clip"` 宿主（`data-composition-id/src/start/duration/track-index/width/height`），只 `<script src="vendor/gsap.min.js">`（从 npmmirror 下 GSAP 3.x 存本地）；根时间线 `gsap.timeline({paused:true})` 注册在 `window.__timelines["main"]`。
- `compositions/shared.css` 放字体 `@font-face src:local(...)`、配色令牌、`.scene`、`.top/.foot/.cap/.cue`、`.trex/.bird` 蒙版类、`.br/.panel` 等；各场景 `<style>` 首行 `@import url("compositions/shared.css");`，场景根 `#root{position:absolute;inset:0}`。
- 每镜一个 `compositions/sNN-<slug>.html`，`<template>` 包裹；动效、字幕 cue、页脚说明写在里面。硬规则（根 id 三处一致、`fromTo`、CSS 不写被动画元素的 transform、不动画 `.clip`、`tl.seek(0)`、字幕 `<br />` 手动断行等）与常见 lint 报错见 `references/hyperframes-notes.md`，写之前读一遍。
- 时长表先定死：每镜时长 ≈ 该镜旁白句数 × 3.5–4.5s，总和即 `format.duration`。删镜/改时长时同步 `index.html` 根与宿主、`narration.json`。

## 4. 字幕与旁白稿

- 字幕直接内嵌在场景 `.cap .cue` 里（绝对堆叠 div，GSAP `autoAlpha` 逐句切换）；同时建立 `voiceover/narration.json`：

```json
{ "format": {"width":1080,"height":1920,"fps":30,"duration":85},
  "audio": {"status":"silent|script-polished|voiced","voice":{"model":"cosyvoice-v2","voice_id":"..."}},
  "scenes": [{"id":"s01","title":"钩子","start":0,"duration":5,"narration":"整段旁白",
              "cues":[{"start":0.35,"end":4.6,"text":"带 <em> 的字幕","tts":"给 TTS 的纯文本"}]}] }
```

- 字数预算：默认语速约 5.5 字/秒，可用字数 ≈ 窗长 × 5.5；字幕条单行约 21 个汉字（38px），超出就 `<br />` 手动平衡断行。
- 文案要按 `references/script-polish.md` 做一遍"去 AI 味"润色（口语连接词、具体动作和量词、短句留白、不排比对仗），给用户看"旧/新对照表"确认。数字口径与画面一致。用户可能要求删掉与主题无关的分支内容——删完检查其他镜的措辞是否还依赖被删概念。
- 文案每次改动三处同步：场景 `.cue` 文本、`narration.json` 的 `text`/`tts`、若有时间微调再改 GSAP 淡入淡出时间点。改完抓字幕帧核对换行，跑 `hyperframes check`。

## 5. 配音（百炼 CosyVoice）

- 要 API Key 时让用户自己写入 `<project>/.dashscope_key.txt`（一行）；对话里贴出的 Key 不要写盘、不要在回复里回显。缺 Key 时先交付静音成片 + 文案。
- 试听定型（用户明确要求"先试听再生成"时必做）：挑同一句代表性长句，合成 3–5 个音色（`longshu_v2` / `longxiaochun_v2` / `longxiaocheng_v2` / `longyuan_v2` / `longlaotie_v2`），存 `voiceover/samples/`，列表给用户选；选定后删掉其余样音，只留选中那条。
- 合成与对齐（在 skill 目录或任意目录执行，`--project` 指向视频工程根）：

```bash
python scripts/tts.py plan  --project <project>                      # 只看：窗长 / 字数预算 / 已合成是否超窗
python scripts/tts.py cues  --project <project> --voice longxiaochun_v2
python scripts/tts.py cues  --project <project> --voice longxiaochun_v2 --only s06_c1 --rate 1.15
```

  超窗句只用 `--only` 单独提语速重做（一般 1.05–1.15），不改字幕节奏、不把语速推到 1.2 以上；重跑 `plan` 确认全部 OK。
- 拼整轨：`python scripts/build_track.py --project <project>` → `voiceover/voice_track.wav`（48k 立体声、两遍 loudnorm、-16 LUFS / -1.5 dBFS）。脚本按 `scenes[].start + cues[].start` 计算每句落点并 `adelay`。
- 「先出画面、配音后补」的两段式交付：静音成片先交（`renders/<name>_v1_silent.mp4`），拿到选定音色后再出带配音版。

## 6. 渲染、混音、验收

```bash
hyperframes check                                  # 必须 0 error；film_silent 等预期 warning 可保留并说明
hyperframes snapshot --at 2,10.5,25.5,83.4         # 抽帧看画面与字幕
hyperframes render -o renders/<name>_v2_silent.mp4
ffmpeg -hide_banner -y -i renders/<name>_v2_silent.mp4 -i voiceover/voice_track.wav \
  -map 0:v -map 1:a -c:v copy -c:a aac -b:a 192k -ar 48000 -ac 2 -movflags +faststart -shortest \
  renders/<name>_v2_voice.mp4
```

验收（逐项做，别只看渲染成功）：

- `ffprobe` 核对编码（h264/aac）、1080×1920、30fps、时长与旁白轨一致、大小。
- 响度：`ffmpeg -i voiceover/voice_track.wav -af ebur128=peak=true -f null -` 看 -16 LUFS / 峰值 ≤ -1.5 dBFS。
- 对齐：`ffmpeg -i renders/<name>_v2_voice.mp4 -af silencedetect=n=-38dB:d=0.45 -f null -`，语音开口点应贴在 cue 入点（TTS 句首约 0.1s 换气属正常），句尾不越到下一句字幕。
- 抽帧（成片 mp4 里抽 51.4 / 54.6 / 58.8 / 82.6 等改动点）看字幕、页脚、新镜收尾页是否正常，给出文件链接。
- 更新 `narration.json` 的 `audio.status = "voiced"` 与备注（音色、调过语速的句名）。
- 交付时说明：成片链接、规格、每镜表、配音对齐情况、旁白稿文件位置、没做的事（如未加 BGM）。旧版留档不要删。

## 交付物清单

- `renders/<name>_v2_voice.mp4`（成片）、`renders/<name>_v2_silent.mp4`（静音留档）
- `voiceover/narration.json`、`voiceover/audio/<scene>_c<n>.wav`、`voiceover/voice_track.wav`、`voiceover/samples/`（仅选定音色）
- `index.html`、`compositions/*.html`、`compositions/shared.css`、`assets/`、`vendor/`
- `storyboard/`（概念图 PNG + 源 HTML）
