# 管线说明（pipeline）

一条「口播稿 → 成片」的自动化流水线，副产品可独立复用。

```
episodes/xxx.txt ──tts.py──▶ build/voice.mp3 + build/subtitles.srt
可灵/即梦素材 ────────────▶ shot_01.mp4 … shot_13.mp4
cards.py ─────────────────▶ build/intro.mp4 + build/outro.mp4（手机样式卡）
以上 ──render.py──────────▶ final.mp4（--intro/--outro 自动补静音）
```

## 1. 生成配音 + 字幕

```bash
cd pipeline
pip install edge-tts Pillow      # 首次（edge-tts 配音，Pillow 字幕烧录）
python tts.py ../episodes/ep01-wu-jianxiong.txt
# → build/voice.mp3 + build/subtitles.srt
```

> 若 `edge-tts` 报 ModuleNotFoundError（例如它已通过 pipx 装在其他 Python），
> 二选一：① `pip install edge-tts` 到当前 python；② 用 pipx 的 python 跑：
> `~/.local/pipx/venvs/edge-tts/bin/python tts.py ...`

- 逐句合成，句间停顿 0.35s（`config.json → sentence_gap_sec` 可调）。
  停顿是真实写进音频的静音段。逐段 mp3 先解码成 wav 再拼接（消除
  mp3 分段编码 padding 的累积漂移），静音也是 wav（sample 级精确），
  SRT 按 wav 实测时长书写——音画零漂移。
- 换音色：`--voice zh-CN-XiaoyiNeural`（小艺）或 `zh-CN-YunxiNeural`（男声云希）。
- 离线兜底（无网时）：macOS 自带 `say -v Tingting -o out.aiff`。
- 口播稿里写 `# keywords: 词1,词2`（注释行，不进 TTS），tts.py 会生成
  `build/subtitles.keywords.txt` 旁车文件，render.py 据此把关键词渲染成
  强调色。每集重跑 tts.py 会重写该文件，不会串集。

## 2. 生成分镜素材

对照 `episodes/ep01-wu-jianxiong-shots.json`，在可灵/即梦逐条用 `prompt` 生成，
命名 `shot_01.mp4` … `shot_13.mp4`。

### 对齐旁白时长（自动化）

AI 单段常为 5–10s，而成片按旁白约 150s。用 `fit_clips.py` 一键对齐：

```bash
python fit_clips.py --shots ../episodes/ep01-wu-jianxiong-shots.json \
    --clips shot_01.mp4 shot_02.mp4 ... --out-dir fitted
# → fitted/fit_shot_XX.mp4，时长与 shots.json 的 target_duration_sec 一致
```

策略（逐段自动决策）：素材过长→截断；慢放倍率 ≤1.8→慢放（平滑）；否则→循环+截断。

### 第 9 镜物理动画

"镜面左右破裂"（宇称不守恒）抽象意象 AI 常翻车，用 `canvas_mirror.py` 逐帧渲染：

```bash
python canvas_mirror.py --out build/canvas_mirror.mp4
# → 10s 1920x1080 25fps，可直接当 shot_09 进 render.py
```

把处理后的 fitted 片段（含 canvas_mirror.mp4）交给 render.py 即可。

## 3. 片头/片尾卡（手机样式边框）

```bash
python cards.py --kind intro --ep 1 --name 吴健雄 \
    --title "被诺奖遗忘的核物理女王" --out build/intro.mp4     # 默认 3s
python cards.py --kind outro --ep 1 --next 屠呦呦 --out build/outro.mp4  # 默认 4s
```

- 手机 mockup：灵动岛 + 状态栏 + 侧边按键 + 屏幕内集数信息
  （EP.XX 大字、科学家姓名、12 集进度点、当前集 accent 高亮）。
- 背景：palette 深色渐变 + accent2 光晕 + 漂浮粒子 + 巨型 EP ghost 字，
  全部读 `config.json → palette`。
- `--total` 默认取 `config.json → season_episodes`（十二集一季）。

合成时直接挂到 render.py，**无需手动对静音**——render.py 按卡片时长
自动给旁白前后补静音（内部把 voice 归一化成 44.1kHz 立体声 wav 再拼接）：

```bash
python render.py --clips shot_*.mp4 --audio build/voice.mp3 \
    --subs build/subtitles.srt --intro build/intro.mp4 \
    --outro build/outro.mp4 --out ../final.mp4
```

## 4. 合成成片

```bash
python render.py \
  --clips shot_01.mp4 shot_02.mp4 ... shot_13.mp4 \
  --audio build/voice.mp3 \
  --subs  build/subtitles.srt \
  --bgm   bgm.mp3 \
  --out   ../final.mp4
```

- `--subs` 省略则不烧字幕；`--bgm` 省略则纯旁白。
- BGM 音量默认 0.15（`config.json → bgm_volume`）。
- 字幕关键词高亮优先级：`--keywords a,b` > `subtitles.keywords.txt` 旁车 >
  `config.json → subtitle.keywords`。

### 字幕样式（config.json → subtitle）

| 键 | 默认 | 说明 |
|----|------|------|
| `font_size` | 48 | 字号（超 `max_lines` 行时自动缩到 60%） |
| `color` / `accent_color` | `#F2F5FF` / `#FFC24B` | 正文 / 关键词强调色 |
| `keywords` | `[]` | 全局兜底关键词（一般用旁车文件按集覆盖） |
| `stroke_color` / `stroke_width` | `#000000` / 2 | 描边（压画面时保可读） |
| `plate_*` | `#0A0E1E` / 0.55 / r20 / 36×14 | 圆角底板颜色、透明度、圆角、内边距；`plate_opacity: 0` 关底板 |
| `margin_bottom` | 96 | 底板距画面底边的像素（避开平台 UI 安全区） |
| `max_width_ratio` / `max_lines` | 0.84 / 2 | 换行宽度占比 / 最大行数 |

`config.json → palette` 是全片统一色板（`bg_dark/ink/muted/accent/accent2`
为品牌中性色，`cobalt/beta_*/trail_*` 为第 9 镜等物理动画场景色），
`canvas_mirror.py` 等逐帧动画直接读它，改色只动这一处。

### 字幕烧录降级链（自动选择，失败可观测）

1. ffmpeg 自带 `subtitles` filter（libass）→ 画质最好，优先用。
2. 否则若有 `Pillow` → 渲染字幕 PNG + `overlay` 烧录（本机即此路径）。
3. 都没有 → 打印明确警告，跳过烧录并保留 SRT（供剪映加载），不静默产出无字幕成片。

> 中文字体自动探测（STHeiti Medium/Hiragino/STHeiti Light/PingFang/Noto，
> 字幕优先 Medium 字重）；乱码或方框时 `--font /path/to/font.ttf` 指定。
> libass 路径同样读取 `subtitle.*` 样式（颜色/描边/底边距），但无底板与
> 关键词分色（Pillow 路径专属）。

## 失败可观测

- tts.py 每句打印时长，末尾输出总时长；任何一句失败会抛异常并停止。
- render.py 中 ffmpeg 失败会打印 stderr 末尾 800 字符，不会静默产出坏片。

## 新增一集

1. 写 `episodes/epXX-xxx.txt`（每行一句；可加 `# keywords:` 行做字幕高亮）。
2. 写 `episodes/epXX-xxx-shots.json`（照抄结构，换 prompt）。
3. `python tts.py ...` → `cards.py --kind intro/outro --ep XX ...` →
   `render.py --intro ... --outro ...`。核心管线零改动。
