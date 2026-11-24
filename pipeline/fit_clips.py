#!/usr/bin/env python3
"""把 AI 素材片段对齐到目标时长（来自 shots.json 的 target_duration_sec）。

智能策略（按片段逐个决策）:
    - 素材 >= 目标        → 截断到目标
    - 目标/素材 <= max_slow → 慢放填充（平滑，适合氛围空镜）
    - 否则                 → 循环 + 截断（适合纯静态画面）

用法:
    python fit_clips.py --shots ../episodes/ep01-wu-jianxiong-shots.json \
        --clips shot_01.mp4 shot_02.mp4 ... --out-dir fitted
    # 或不用 json，直接单段:
    python fit_clips.py --clips shot.mp4 --targets 12 --out-dir fitted

依赖: ffmpeg
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys


def run(cmd: list[str]) -> None:
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"命令失败: {' '.join(cmd[:6])}…\n{r.stderr[-600:]}")


def duration_of(path: str) -> float:
    r = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "default=noprint_wrappers=1:nokey=1", path],
        capture_output=True, text=True, check=True,
    )
    return float(r.stdout.strip())


def fit(src: str, target: float, out: str, max_slow: float, fps: int) -> str:
    d = duration_of(src)
    if d >= target:
        run(["ffmpeg", "-y", "-i", src, "-t", f"{target:.3f}",
             "-c:v", "libx264", "-preset", "medium", "-crf", "18",
             "-pix_fmt", "yuv420p", "-an", out])
        return f"trim  {d:.1f}s→{target:.1f}s"
    ratio = target / d
    if ratio <= max_slow:
        run(["ffmpeg", "-y", "-i", src,
             "-filter:v", f"setpts={ratio:.4f}*PTS,fps={fps}",
             "-c:v", "libx264", "-preset", "medium", "-crf", "18",
             "-pix_fmt", "yuv420p", "-an", out])
        return f"slow  {d:.1f}s→{target:.1f}s ({ratio:.2f}x)"
    run(["ffmpeg", "-y", "-stream_loop", "-1", "-i", src,
         "-t", f"{target:.3f}",
         "-c:v", "libx264", "-preset", "medium", "-crf", "18",
         "-pix_fmt", "yuv420p", "-an", out])
    return f"loop  {d:.1f}s→{target:.1f}s"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--shots", help="shots.json（读 target_duration_sec）")
    ap.add_argument("--clips", nargs="+", required=True, help="素材片段（按镜头顺序）")
    ap.add_argument("--targets", nargs="+", type=float,
                    help="目标时长（不用 --shots 时逐个指定）")
    ap.add_argument("--out-dir", default="fitted")
    ap.add_argument("--max-slow", type=float, default=1.8,
                    help="最大慢放倍率，超过则改用循环")
    ap.add_argument("--fps", type=int, default=25)
    args = ap.parse_args()

    targets: list[float] | None = None
    if args.shots:
        with open(args.shots, encoding="utf-8") as f:
            data = json.load(f)
        targets = [s["target_duration_sec"] for s in data["shots"]]
    elif args.targets:
        targets = args.targets

    os.makedirs(args.out_dir, exist_ok=True)
    for i, clip in enumerate(args.clips):
        target = targets[i] if targets and i < len(targets) else None
        if target is None:
            print(f"[{i + 1:02d}] 跳过 {clip}: 无目标时长", file=sys.stderr)
            continue
        out = os.path.join(args.out_dir, f"fit_shot_{i + 1:02d}.mp4")
        mode = fit(os.path.abspath(clip), target, out, args.max_slow, args.fps)
        got = duration_of(out)
        print(f"[{i + 1:02d}/{len(args.clips)}] {mode:26s} 实得 {got:.2f}s")
    print(f"完成: {os.path.abspath(args.out_dir)}/")
    return 0


if __name__ == "__main__":
    sys.exit(main())
