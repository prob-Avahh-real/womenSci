#!/usr/bin/env python3
"""第 9 镜物理动画：宇称不守恒 —— 镜面左右破裂。

用 Pillow 逐帧渲染（等同 Canvas 2D 绘制，但直接产出视频帧，免录屏、免额外依赖）:
    0-2s   左右完美镜像对称    「宇宙的镜子：左右应该对称」
    2-4s   镜面出现裂纹        「可是，真的对称吗？」
    4-7s   右侧粒子分布偏转     「实验发现：左右并不对称」
    7-10s  定格                「宇称不守恒 —— 镜中左右不再相同」

物理内核：两个钴-60 核左右镜像对称，各自发射电子（β 粒子）；
若宇称守恒，镜中世界应与现实完全一致；实验发现右侧电子整体偏转
（shift 角随时间增大），左右不再镜像对称 —— 即"镜面破裂"。

输出: build/canvas_mirror.mp4 (10s, 1920x1080, 25fps)
用法: python canvas_mirror.py [--out build/canvas_mirror.mp4]
"""
from __future__ import annotations

import argparse
import json
import math
import os
import subprocess
import sys
import tempfile

from PIL import Image, ImageDraw, ImageFont

W, H = 1920, 1080
FPS = 25
DURATION = 10.0
MIRROR_X = W // 2
CONFIG_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                           "config.json")

# 默认值与 config.json → palette 保持一致；改色只动 config.json
DEFAULT_PALETTE = {
    "bg_dark": "#0A0E1E",
    "ink": "#F2F5FF",
    "muted": "#8899BB",
    "accent": "#FFC24B",
    "cobalt": "#C87828",
    "cobalt_edge": "#FFC878",
    "beta_cold": "#78C8FF",
    "beta_warm": "#FF78AA",
    "trail_cold": "#5AA0DC",
    "trail_warm": "#DC6E96",
}


def load_palette() -> dict[str, tuple[int, int, int]]:
    pal = dict(DEFAULT_PALETTE)
    if os.path.exists(CONFIG_PATH):
        with open(CONFIG_PATH, encoding="utf-8") as f:
            pal.update(json.load(f).get("palette", {}) or {})
    return {k: _hex_rgb(v) for k, v in pal.items()}


def _hex_rgb(h: str) -> tuple[int, int, int]:
    h = h.lstrip("#")
    return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))

FONT_CANDIDATES = [
    "/System/Library/Fonts/STHeiti Medium.ttc",
    "/System/Library/Fonts/STHeiti Light.ttc",
    "/System/Library/Fonts/Hiragino Sans GB.ttc",
    "/Library/Fonts/Arial Unicode.ttf",
]


def find_font() -> str | None:
    for p in FONT_CANDIDATES:
        if os.path.exists(p):
            return p
    return None


def run(cmd: list[str]) -> None:
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"命令失败: {' '.join(cmd[:6])}…\n{r.stderr[-600:]}")


def phase(t: float) -> tuple[float, float, str]:
    """返回 (裂纹强度 0-1, 右侧偏转角 deg, 底部文字)。"""
    if t < 2.0:
        return 0.0, 0.0, "宇宙的镜子：左右应该对称"
    if t < 4.0:
        k = (t - 2.0) / 2.0
        return k, 0.0, "可是，真的对称吗？"
    if t < 7.0:
        k = (t - 4.0) / 3.0
        return 0.4 + 0.6 * k, 42.0 * k, "实验发现：左右并不对称"
    return 1.0, 42.0, "宇称不守恒 —— 镜中左右不再相同"


def spin_arrow(d: ImageDraw.ImageDraw, cx: int, cy: int,
               ink: tuple[int, int, int]) -> None:
    """钴-60 核自旋箭头（垂直向上）。"""
    y_top, y_bot = cy - 70, cy + 70
    d.line([cx, y_bot, cx, y_top], fill=ink, width=5)
    # 箭头三角
    d.polygon([(cx, y_top - 16), (cx - 9, y_top + 2), (cx + 9, y_top + 2)],
              fill=ink)


def render_frame(t: float, f_title, f_body, pal) -> Image.Image:
    img = Image.new("RGB", (W, H), pal["bg_dark"])
    d = ImageDraw.Draw(img)
    crack, shift, caption = phase(t)

    # 两个钴-60 核（镜像对称）
    lc = (int(W * 0.32), H // 2)
    rc = (int(W * 0.68), H // 2)
    for c in (lc, rc):
        d.ellipse([c[0] - 30, c[1] - 30, c[0] + 30, c[1] + 30],
                  fill=pal["cobalt"], outline=pal["cobalt_edge"], width=3)
    spin_arrow(d, lc[0], lc[1], pal["ink"])
    spin_arrow(d, rc[0], rc[1], pal["ink"])

    # 电子（β 粒子）：围绕核发射，右侧带 shift 偏转
    n = 14
    for i in range(n):
        base = i * (360 / n) + 18
        radius = (t * 70 + i * 34) % 170  # 发射-重置循环
        la = math.radians(base)
        lx = lc[0] + radius * math.cos(la)
        ly = lc[1] + radius * math.sin(la)
        ra = math.radians(180 - base + shift)
        rx = rc[0] + radius * math.cos(ra)
        ry = rc[1] + radius * math.sin(ra)
        # 发射轨迹线
        d.line([lc[0], lc[1], lx, ly], fill=pal["trail_cold"], width=1)
        d.line([rc[0], rc[1], rx, ry], fill=pal["trail_warm"], width=1)
        # 电子点
        d.ellipse([lx - 6, ly - 6, lx + 6, ly + 6], fill=pal["beta_cold"])
        d.ellipse([rx - 6, ry - 6, rx + 6, ry + 6], fill=pal["beta_warm"])

    # 镜面（竖线 + 边框）
    d.line([MIRROR_X, 0, MIRROR_X, H], fill=pal["muted"], width=4)
    # 裂纹：从镜面若干点向外裂开，长度随 crack 增长
    if crack > 0:
        seeds = [(-0.35, -0.28), (0.18, -0.12), (-0.25, 0.05), (0.15, 0.22)]
        for dy_n, dx_n in seeds:
            y = int(H * 0.5 + dy_n * H)
            x0 = MIRROR_X
            x1 = int(MIRROR_X + dx_n * W * crack)
            y1 = int(y + dy_n * H * crack * 0.5)
            d.line([x0, y, x1, y1], fill=pal["ink"], width=2)

    # 标签与说明：阶段文案放顶部居中（accent 色），避开底部烧录字幕区
    d.text((int(W * 0.16), 60), "现实世界", font=f_title,
           fill=pal["ink"], anchor="mm")
    d.text((int(W * 0.84), 60), "镜中世界", font=f_title,
           fill=pal["ink"], anchor="mm")
    d.text((W // 2, 60), caption, font=f_body,
           fill=pal["accent"], anchor="mm")

    return img


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="build/canvas_mirror.mp4")
    ap.add_argument("--fps", type=int, default=FPS)
    ap.add_argument("--duration", type=float, default=DURATION)
    args = ap.parse_args()

    font_path = find_font()
    if font_path is None:
        print("警告: 未找到中文字体，文字可能无法显示", file=sys.stderr)
        f_title = f_body = ImageFont.load_default()
    else:
        f_title = ImageFont.truetype(font_path, 54)
        f_body = ImageFont.truetype(font_path, 40)

    total_frames = int(args.fps * args.duration)
    out_abs = os.path.abspath(args.out)
    os.makedirs(os.path.dirname(out_abs), exist_ok=True)
    pal = load_palette()

    with tempfile.TemporaryDirectory() as tmp:
        for i in range(total_frames):
            t = i / args.fps
            img = render_frame(t, f_title, f_body, pal)
            img.save(os.path.join(tmp, f"frame_{i:04d}.jpg"), quality=95)
            if i % 50 == 0:
                print(f"渲染 {i}/{total_frames}")
        run(["ffmpeg", "-y", "-framerate", str(args.fps),
             "-i", os.path.join(tmp, "frame_%04d.jpg"),
             "-c:v", "libx264", "-preset", "medium", "-crf", "18",
             "-pix_fmt", "yuv420p", out_abs])

    print(f"完成: {out_abs}  ({args.duration}s, {W}x{H}, {args.fps}fps)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
