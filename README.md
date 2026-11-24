# 《她，改变了世界》—— 女科学家小故事系列

2–3 分钟/集的 AI 科普短视频。口播稿 + 分镜 prompt + TTS/字幕/合成自动化管线。

## 目录

```
womenSci/
├── episodes/
│   ├── ep01-wu-jianxiong.txt        口播稿（每行一句，喂 TTS）
│   ├── ep01-wu-jianxiong.md         口播稿 + 分镜表 + prompt（人读版）
│   ├── ep01-wu-jianxiong-shots.json 可灵/即梦批量生成清单
│   ├── ep01-shot09-canvas.html      第9镜动画（浏览器可预览版）
│   └── ep02-selection.md            第 2 集选题（屠呦呦 + 备选）
└── pipeline/
    ├── config.json                  可覆盖参数（音色/分辨率/音量/字号）
    ├── tts.py                       口播稿 → 配音 mp3 + 字幕 srt
    ├── fit_clips.py                 素材对齐目标时长（截断/慢放/循环）
    ├── canvas_mirror.py             第9镜“镜面破裂”物理动画（逐帧渲染）
    ├── render.py                    素材 + 配音 + 字幕 + BGM → 成片
    └── README.md                    管线用法
```

## 快速开始

```bash
cd pipeline
pip install edge-tts Pillow
python tts.py ../episodes/ep01-wu-jianxiong.txt   # 配音 + 字幕
# 用 shots.json 的 prompt 在可灵/即梦生成素材后：
python render.py --clips shot_*.mp4 --audio build/voice.mp3 --subs build/subtitles.srt
```

## 已交付

- [x] EP01 吴健雄：口播稿（含母族信息）、13 镜分镜、批量生成清单
- [x] EP02 选题（推荐屠呦呦 + 5 个备选）
- [x] 自动化管线（TTS → 字幕 → ffmpeg 合成）

## 制作分工

| 环节 | 谁来做 |
|------|--------|
| 脚本/分镜/prompt | 本仓库（已写好） |
| 画面生成 | 你：可灵 Kling / 即梦 Seedance（性价比最高） |
| 配音/字幕/合成 | 本仓库 `pipeline/` 自动化 |
| 抽象物理可视化（镜像破裂等） | 可选：Canvas 动画补充 |
