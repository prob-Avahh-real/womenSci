# womenSci

《她，改变了世界》女性科学家 AI 科普短视频剧集：分集口播稿与分镜清单（`episodes/`）+ Edge-TTS 配音、SRT 字幕与 FFmpeg 成片合成管线（`pipeline/`）。

## 用途与 Target 判定

| 平台 | 需要? | 方式 |
|------|-------|------|
| 移动端 | 不适用 | 视频内容剧集与本地 Python 出片管线 |
| 智能硬件 | 不适用 | 科普剧集制作仓库，非应用/硬件形态 |

## 命令

```bash
npm test
cd pipeline
pip install edge-tts Pillow
python3 tts.py ../episodes/ep01-wu-jianxiong.txt
```

## Harness / Loop（助手）

- 遵循根 `/Users/skat/AGENTS.md` Harness + Loop 规则
- Guide = 本文件与 `pipeline/README.md`；人物史实须可考证，禁止杜撰生平细节
- Sensor = `npm test`（12 集配置、分镜清单与口播稿完整性核验）+ `python3 -m py_compile pipeline/*.py`

## 验证环 / Done

```bash
npm test
python3 -m py_compile pipeline/tts.py pipeline/fit_clips.py pipeline/canvas_mirror.py pipeline/cards.py pipeline/render.py
```

**Done 示例**：管线脚本语法通过，口播稿可生成采样级对齐的音频与 SRT 字幕。
