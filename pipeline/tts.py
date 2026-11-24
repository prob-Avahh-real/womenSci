#!/usr/bin/env python3
"""口播稿(.txt，每行一句) → 逐句 TTS → 拼接旁白 mp3 + 生成句子级 SRT 字幕。

依赖: edge-tts（免费微软神经语音）、ffmpeg/ffprobe
用法:
    python tts.py ../episodes/ep01-wu-jianxiong.txt [--voice zh-CN-XiaoxiaoNeural] [--out-dir build]

产出:
    build/voice.mp3       完整旁白
    build/subtitles.srt   句子级字幕（时间轴逐句精确对齐）
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
import subprocess
import sys
import tempfile

import edge_tts

CONFIG_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "config.json")


def load_config() -> dict:
    if os.path.exists(CONFIG_PATH):
        with open(CONFIG_PATH, encoding="utf-8") as f:
            return json.load(f)
    return {}


def parse_script(path: str) -> tuple[list[str], list[str]]:
    """每行一句；跳过空行与 # 注释行。
    返回 (口播句子, 关键词)：# keywords: 词1,词2 行供 render.py 字幕高亮。"""
    lines: list[str] = []
    keywords: list[str] = []
    kw_re = re.compile(r"^#\s*keywords?\s*[:：]\s*(.+)$", re.IGNORECASE)
    with open(path, encoding="utf-8") as f:
        for raw in f:
            line = raw.strip()
            if not line:
                continue
            m = kw_re.match(line)
            if m:
                keywords.extend(
                    k.strip() for k in re.split(r"[,，、]", m.group(1)) if k.strip())
                continue
            if line.startswith("#"):
                continue
            lines.append(line)
    return lines, keywords


async def synth(text: str, voice: str, out_mp3: str) -> None:
    tts = edge_tts.Communicate(text, voice)
    await tts.save(out_mp3)


def duration_of(path: str) -> float:
    r = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "default=noprint_wrappers=1:nokey=1", path],
        capture_output=True, text=True, check=True,
    )
    return float(r.stdout.strip())


def fmt_ts(sec: float) -> str:
    ms = int(round(sec * 1000))
    h, ms = divmod(ms, 3600000)
    m, ms = divmod(ms, 60000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def concat_audio(parts: list[str], out_mp3: str, workdir: str) -> None:
    """concat demuxer 拼接 wav 段 → 单次编码 mp3。
    全部输入已是 wav（同格式），直接重编码，避免 mp3 分段拼接的
    编码器 padding 在每段边界累积造成的音画漂移。"""
    list_file = os.path.join(workdir, "concat.txt")
    with open(list_file, "w", encoding="utf-8") as f:
        for p in parts:
            f.write(f"file '{p}'\n")
    cmd = ["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", list_file,
           "-c:a", "libmp3lame", "-q:a", "2", out_mp3]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"音频拼接失败: {r.stderr[-500:]}")


def decode_to_wav(mp3_path: str, wav_path: str) -> None:
    """mp3 → pcm wav（保留源采样率/声道），供精确时长测量与拼接。"""
    subprocess.run(
        ["ffmpeg", "-y", "-i", mp3_path, "-c:a", "pcm_s16le", wav_path],
        capture_output=True, check=True)


def stream_params(path: str) -> tuple[int, int]:
    """返回 (sample_rate, channels)，用于生成同规格静音。"""
    r = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "a:0",
         "-show_entries", "stream=sample_rate,channels",
         "-of", "csv=p=0", path],
        capture_output=True, text=True, check=True)
    rate, ch = r.stdout.strip().split(",")[:2]
    return int(rate), int(ch)


def make_silence_wav(ref_wav: str, dur: float, out_wav: str) -> None:
    """按 ref_wav 的采样率/声道生成等长静音 wav（sample 级精确，无 padding）。"""
    rate, ch = stream_params(ref_wav)
    layout = "mono" if ch == 1 else "stereo"
    subprocess.run(
        ["ffmpeg", "-y", "-f", "lavfi", "-i",
         f"anullsrc=r={rate}:cl={layout}", "-t", f"{dur:.3f}",
         "-c:a", "pcm_s16le", out_wav],
        capture_output=True, check=True)


async def main() -> int:
    cfg = load_config()
    ap = argparse.ArgumentParser()
    ap.add_argument("script", help="口播稿 txt 路径（每行一句）")
    ap.add_argument("--voice", default=cfg.get("voice", "zh-CN-XiaoxiaoNeural"))
    ap.add_argument("--out-dir", default=cfg.get("out_dir", "build"))
    ap.add_argument("--gap", type=float, default=cfg.get("sentence_gap_sec", 0.35),
                    help="句间停顿秒数")
    args = ap.parse_args()

    script_path = os.path.abspath(args.script)
    out_dir = os.path.abspath(args.out_dir)
    os.makedirs(out_dir, exist_ok=True)

    lines, keywords = parse_script(script_path)
    if not lines:
        print("错误: 口播稿为空", file=sys.stderr)
        return 1
    if keywords:
        print(f"关键词高亮: {', '.join(keywords)}")

    with tempfile.TemporaryDirectory() as tmp:
        # 逐段 mp3 → wav：mp3 每段都有编码器 padding，分段拼接会让
        # padding 在段边界累积（19 段 ≈ 1s 漂移）。解码成 wav 后
        # 时长是 sample 级精确的，SRT 按 wav 实测写，音画零漂移。
        segs: list[tuple[str, float]] = []  # (wav路径, 时长)
        for i, text in enumerate(lines, 1):
            mp3 = os.path.join(tmp, f"seg_{i:03d}.mp3")
            await synth(text, args.voice, mp3)
            wav = os.path.join(tmp, f"seg_{i:03d}.wav")
            decode_to_wav(mp3, wav)
            d = duration_of(wav)
            segs.append((wav, d))
            print(f"[{i:02d}/{len(lines)}] {d:5.2f}s  {text[:22]}…")

        # 句间停顿真实写进音频（wav 静音无 padding，时长精确）
        gap = args.gap
        sil_wav = os.path.join(tmp, "silence.wav")
        gap_actual = 0.0
        if gap > 0 and segs:
            try:
                make_silence_wav(segs[0][0], gap, sil_wav)
                gap_actual = duration_of(sil_wav)
            except Exception as e:
                print(f"警告: 静音段生成失败（{e}），按无停顿处理", file=sys.stderr)
                gap_actual = 0.0

        parts: list[str] = []
        srt_rows: list[str] = []
        t = 0.0
        for i, (wav, d) in enumerate(segs, 1):
            if i > 1 and gap_actual > 0:
                parts.append(sil_wav)
                t += gap_actual
            parts.append(wav)
            srt_rows.append(
                f"{i}\n{fmt_ts(t)} --> {fmt_ts(t + d)}\n{lines[i-1]}\n")
            t += d

        voice_mp3 = os.path.join(out_dir, "voice.mp3")
        concat_audio(parts, voice_mp3, tmp)

        srt_path = os.path.join(out_dir, "subtitles.srt")
        with open(srt_path, "w", encoding="utf-8") as f:
            f.write("\n".join(srt_rows))

        # 旁车文件：render.py 烧字幕时读取关键词做强调色高亮。
        # 每次运行都重写（含空），避免上一集的关键词串到本集。
        kw_path = os.path.join(out_dir, "subtitles.keywords.txt")
        with open(kw_path, "w", encoding="utf-8") as f:
            f.write("\n".join(keywords) + ("\n" if keywords else ""))

    total = duration_of(voice_mp3)
    print(f"\n完成: {voice_mp3}  总时长 {total:.2f}s")
    print(f"字幕: {srt_path}")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
