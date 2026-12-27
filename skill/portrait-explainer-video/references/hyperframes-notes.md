# HyperFrames 竖屏工程要点（实测笔记）

适用于 hyperframes 0.10.x、1080×1920、30fps、9 镜硬切结构。完整官方规范以 `C:\Users\<user>\.agents\skills\hyperframes\references\format.md` 为准；下面是这套竖屏工作流里踩过的坑。

## 1. 目录

```
<project>/
├── index.html                  # 根 main + 各镜 .clip 宿主，引 vendor/gsap.min.js
├── compositions/
│   ├── shared.css              # 共用令牌、档案框、字幕条、剪影蒙版
│   ├── s01-hook.html … s09-ending.html
├── assets/                     # 剪影 SVG、照片
├── vendor/gsap.min.js          # 本机下载，不用 CDN
├── voiceover/{narration.json, audio/, samples/, voice_track.wav}
└── renders/
```

初始化：

```bash
hyperframes init <name> --example blank --resolution portrait --non-interactive --skip-skills --skill=hyperframes
```

GSAP 从 npmmirror 取：`https://registry.npmmirror.com/gsap/3.15.0/files/dist/gsap.min.js`，放进 `vendor/gsap.min.js`，只在 `index.html` 里 `<script src="vendor/gsap.min.js"></script>`。

## 2. 宿主与根

```html
<div id="root" data-composition-id="main" data-start="0" data-duration="85" data-width="1080" data-height="1920">
  <div id="s01" class="clip" data-composition-id="s01" data-composition-src="compositions/s01-hook.html"
       data-start="0" data-duration="5" data-track-index="1" data-width="1080" data-height="1920"></div>
  ...
</div>
<script>
  window.__timelines = window.__timelines || {};
  window.__timelines["main"] = gsap.timeline({ paused: true });
</script>
```

- 全局时间为绝对秒数：`s0X` 的 `data-start` 是它在片中的起点；场景内动画 / 字幕 cue 的时间都从 0 算。
- 根 `data-duration`、各宿主时长、`narration.json` 的 `start / format.duration` 四者必须一致；删镜或改时长要一起改。
- 宿主 id、场景 `#root data-composition-id`、`window.__timelines["s0X"]` 三处同名。

## 3. 场景文件骨架

```html
<template>
  <style>
    @import url("compositions/shared.css");   /* 实测在组装页里可解析 */
    #root{position:absolute;inset:0}          /* 场景根只能内联设，不能靠 class */
    .my-el{...}                               /* 不写被 GSAP 动画的 transform */
  </style>

  <div id="root" data-composition-id="s01" data-width="1080" data-height="1920">
    <div class="scene" data-layout-allow-safe-zone data-layout-allow-overflow>
      ... 页眉 .top / 内容 / .cap 字幕条 / 页脚 .foot ...
    </div>
  </div>

  <script>
    const tl = gsap.timeline({ paused: true });
    const cues = gsap.utils.toArray(".cue");
    gsap.set(cues, { autoAlpha: 0 });
    tl.fromTo(".eyebrow", { autoAlpha: 0, x: -30 }, { autoAlpha: 1, x: 0, duration: 0.45, ease: "power3.out" }, 0.08);
    ...
    tl.fromTo(cues[0], { autoAlpha: 0, y: 10 }, { autoAlpha: 1, y: 0, duration: 0.3, immediateRender: false }, 0.35);
    tl.to(cues[0], { autoAlpha: 0, duration: 0.18 }, 4.2);
    window.__timelines["s01"] = tl;
    tl.seek(0);
  </script>
</template>
```

- 模板外的 `<style>` / `<script>` 会被丢弃；共用样式用 `@import url("compositions/shared.css")`，素材路径相对 shared.css 写 `../assets/x.svg`。
- 每个动画元素只声明一次出现（`fromTo`，带 `immediateRender: false` 的后续 cue 用同样写法）；结束用 `tl.to(..., {autoAlpha:0})`。
- 场景时间线保持 `paused: true` + 结尾 `tl.seek(0)`；不要挂到主时间线上。
- 剪影重上色：`-webkit-mask / mask: url(...) center/contain no-repeat; background: var(--bone)`，容器给宽高即可。
- 字体用本机字体 + `@font-face { src: local(...) }`（如 "Microsoft YaHei" / "Microsoft YaHei Bold" 400/700/900、"Bahnschrift"、"Consolas"），否则 lint 报 `font_family_without_font_face`。
- 装饰小字（< 22px 的等宽角标）加 `data-layout-ignore` 避免安全区/字号类告警；整块装饰容器可加 `data-layout-ignore`。
- 需要两行字幕就手动 `<br />`，别依赖自动换行（会出现"不散架。"这类孤行）；`.cap .cue` 是 flex 居中，`<br />` 能正常断行。

## 4. lint / check 常踩规则

| 规则 | 含义 | 处理 |
|---|---|---|
| `gsap_css_transform_conflict` | 被动画元素的 transform 写在了 CSS 里 | 删掉 CSS transform，位移/旋转/缩放全交给 `fromTo` |
| `gsap_animates_clip_element` | 直接动画 `.clip` 宿主 | 只动场景内部元素 |
| `font_family_without_font_face` | 用了未声明 `@font-face` 的字体族 | shared.css 里补 `src: local()` |
| `film_silent` | 无音轨 | 静音版预期告警，可保留；带配音版靠 ffmpeg 后期混入 |
| 字号类 warning | 极小装饰字 | 上加 `data-layout-ignore`（如果能接受）或接受告警并在交付时说明 |

`hyperframes check` 必须 0 error；`hyperframes snapshot --at <秒,...>` 抓帧自查（画面 + 字幕行数）；快照落在 `.hyperframes/artifacts/snapshots/<uuid>/frame-NN-at-Xs.png`。

## 5. 沙箱与路径

- Windows 下 `hyperframes` / `curl` / headless chrome 命令会因沙箱拦截文件或网络失败，需用非沙箱方式执行。
- Python 临时目录写 `C:/Users/<user>/AppData/Local/Temp/...`，不要 `/tmp`。
- 抽帧核对字幕可用 ffmpeg 把多帧 `.cap` 条裁出来 `vstack` 拼一张长图后一次看完：`crop=1080:100:0:1698`（1920 高、bottom 128、高 92 时）。

## 6. 素材下载备忘

- Wikimedia Commons：`https://commons.wikimedia.org/w/api.php?action=query&titles=File:<文件名>&prop=imageinfo&iiprop=url|extmetadata|size&format=json`（搜索接口常不稳）；文件直链在 `upload.wikimedia.org`。
- Openclipart：搜索页 HTML 里找 `/detail/<id>/...`，再下 `https://openclipart.org/download/<id>/`（CC0）。
- 被墙源（YouTube / archive.org / Pexels / Pixabay）别硬试；mixkit.co、bilibili、openclipart、wikimedia、npmmirror 可达。
- 下载后重命名成 ASCII 短名，并与 CSS `url()` 完全一致；删素材前全项目 grep 一遍（含 shared.css 的公共类）。
