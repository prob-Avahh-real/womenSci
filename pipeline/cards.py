#!/usr/bin/env python3
"""片头/片尾卡：手机样式边框 + 系列品牌 + 集数信息 → mp4。

布局（1920x1080）:
    顶部   womenSci 字标 + 《她，改变了世界》
    中央   手机 mockup（灵动岛 + 状态栏 + 集数画面）
    底部   系列 tagline
    背景   深色渐变 + accent 光晕 + 漂浮粒子 + 巨型 EP ghost 字

用法:
    python cards.py --kind intro --ep 1 --name 吴健雄 \
        --title "被诺奖遗忘的核物理女王" --out build/intro.mp4
    python cards.py --kind outro --ep 1 --next 屠呦呦 --out build/outro.mp4

产出可作为 render.py 的 --clips 首/尾段；更方便的是直接
    python render.py ... --intro build/intro.mp4 --outro build/outro.mp4
render.py 会按卡片时长自动给旁白前后补静音，避免 -shortest 裁掉片尾。
"""
from __future__ import annotations

import argparse
import json
import math
import os
import random
import subprocess
import sys
import tempfile

from PIL import Image, ImageDraw, ImageFont

CONFIG_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                           "config.json")

DEFAULT_PALETTE = {
    "bg_dark": "#0A0E1E",
    "ink": "#F2F5FF",
    "muted": "#8899BB",
    "accent": "#FFC24B",
    "accent2": "#6B8CFF",
}

FONT_CANDIDATES = [
    "/System/Library/Fonts/STHeiti Medium.ttc",
    "/System/Library/Fonts/Hiragino Sans GB.ttc",
    "/System/Library/Fonts/STHeiti Light.ttc",
    "/System/Library/Fonts/PingFang.ttc",
    "/Library/Fonts/Arial Unicode.ttf",
]

# 手机 mockup 几何（1920x1080 画布）
PHONE_H = 860
PHONE_W = 400          # ≈ 9:19.4 竖屏比例
PHONE_X = (1920 - PHONE_W) // 2
PHONE_Y = 112
BEZEL = 13             # 边框厚度
SCR_R = 44             # 屏幕圆角
OUT_R = 56             # 整机圆角


def _hex_rgb(h: str) -> tuple[int, int, int]:
    h = h.lstrip("#")
    return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))


def load_config() -> dict:
    if os.path.exists(CONFIG_PATH):
        with open(CONFIG_PATH, encoding="utf-8") as f:
            return json.load(f)
    return {}


def load_palette(cfg: dict) -> dict[str, tuple[int, int, int]]:
    pal = dict(DEFAULT_PALETTE)
    pal.update(cfg.get("palette", {}) or {})
    return {k: _hex_rgb(v) for k, v in pal.items()}


def find_font(bold: bool = True) -> str | None:
    for p in FONT_CANDIDATES:
        if os.path.exists(p):
            return p
    return None


def run(cmd: list[str]) -> None:
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"命令失败: {' '.join(cmd[:6])}…\n{r.stderr[-600:]}")


# ---------- 背景 ----------

def make_background(W: int, H: int, pal) -> Image.Image:
    """竖直渐变 bg_dark → 近黑。"""
    top = pal["bg_dark"]
    bot = tuple(max(0, c - 14) for c in pal["bg_dark"])
    img = Image.new("RGB", (W, H))
    px = img.load()
    for y in range(H):
        k = y / max(1, H - 1)
        c = tuple(int(top[i] + (bot[i] - top[i]) * k) for i in range(3))
        for x in range(0, W, 4):
            px[x, y] = c
    return img


def draw_ambient(overlay: Image.Image, t: float, pal,
                 W: int, H: int) -> None:
    """光晕 + 漂浮粒子 + 巨型 EP ghost 字（半透明层）。"""
    d = ImageDraw.Draw(overlay)
    # 手机后方 accent2 光晕
    cx, cy = W // 2, PHONE_Y + PHONE_H // 2
    for i, (rx, ry, a) in enumerate([(560, 560, 10), (430, 430, 14),
                                     (300, 300, 20)]):
        d.ellipse([cx - rx, cy - ry, cx + rx, cy + ry],
                  fill=pal["accent2"] + (a,))
    # 漂浮粒子（确定性伪随机 + 正弦漂移）
    rng = random.Random(7)
    colors = [pal["accent"], pal["accent2"], pal["muted"], pal["ink"]]
    for i in range(36):
        bx = rng.uniform(0, W)
        by = rng.uniform(0, H)
        ph = rng.uniform(0, math.tau)
        sp = rng.uniform(0.3, 0.9)
        amp = rng.uniform(8, 26)
        x = bx + math.sin(t * sp + ph) * amp
        y = by + math.cos(t * sp * 0.8 + ph * 1.7) * amp * 0.7
        r = rng.uniform(1.5, 3.6)
        a = rng.randint(40, 110)
        d.ellipse([x - r, y - r, x + r, y + r],
                  fill=colors[i % len(colors)] + (a,))


def draw_ghost(d: ImageDraw.ImageDraw, ep: int, f_ghost,
               pal, W: int, H: int) -> None:
    """巨型 EP.XX 背景字（极低透明度，增加纵深）。"""
    txt = f"EP.{ep:02d}"
    d.text((W // 2, PHONE_Y + PHONE_H // 2), txt, font=f_ghost,
           fill=pal["ink"] + (22,), anchor="mm")


# ---------- 手机 mockup ----------

def draw_phone(frame: Image.Image, pal,
               f_status, f_label, f_ep, f_name, f_title,
               f_small, f_word,
               ep: int, total: int, kind: str,
               name: str, title: str, next_name: str,
               W: int, H: int) -> None:
    d = ImageDraw.Draw(frame)
    x0, y0 = PHONE_X, PHONE_Y
    x1, y1 = x0 + PHONE_W, y0 + PHONE_H
    scr_x0, scr_y0 = x0 + BEZEL, y0 + BEZEL
    scr_x1, scr_y1 = x1 - BEZEL, y1 - BEZEL

    # --- 整机边框 ---
    d.rounded_rectangle([x0, y0, x1, y1], radius=OUT_R,
                        fill=(13, 15, 22), outline=(44, 50, 66), width=3)
    # 边框高光内描边
    d.rounded_rectangle([x0 + 3, y0 + 3, x1 - 3, y1 - 3],
                        radius=OUT_R - 3, outline=(58, 66, 88), width=1)
    # 侧边按键
    d.rounded_rectangle([x0 - 3, y0 + 140, x0 + 1, y0 + 220],
                        radius=3, fill=(24, 27, 38))
    d.rounded_rectangle([x0 - 3, y0 + 240, x0 + 1, y0 + 330],
                        radius=3, fill=(24, 27, 38))
    d.rounded_rectangle([x1 + 2, y0 + 190, x1 + 4, y0 + 290],
                        radius=3, fill=(24, 27, 38))

    # --- 屏幕底色（纵向渐变，顶部向 accent2 微染） ---
    sbg_top = (14, 19, 38)
    sbg_bot = (6, 8, 18)
    glow = tuple(c // 3 for c in pal["accent2"])
    for i in range(24):
        yy0 = scr_y0 + (scr_y1 - scr_y0) * i // 24
        yy1 = scr_y0 + (scr_y1 - scr_y0) * (i + 1) // 24
        k = i / 24
        tint = max(0.0, 0.35 - i * 0.035)  # 顶部 ~10 段带 accent2 光晕
        c = tuple(int(sbg_top[j] + (sbg_bot[j] - sbg_top[j]) * k
                      + (glow[j] - sbg_top[j]) * tint) for j in range(3))
        d.rectangle([scr_x0, yy0, scr_x1, yy1], fill=c)

    # --- 灵动岛 ---
    iw, ih = 118, 30
    ix = (scr_x0 + scr_x1) // 2 - iw // 2
    iy = scr_y0 + 15
    d.rounded_rectangle([ix, iy, ix + iw, iy + ih], radius=ih // 2,
                        fill=(0, 0, 0))
    d.ellipse([ix + iw - 26, iy + 9, ix + iw - 14, iy + 21],
              fill=(22, 26, 38), outline=(50, 56, 76), width=1)

    # --- 状态栏 ---
    sy = iy + ih // 2
    d.text((scr_x0 + 30, sy), "20:00", font=f_status,
           fill=pal["ink"], anchor="lm")
    # 信号格 + 5G + 电池
    bx = scr_x1 - 30
    d.text((bx, sy), "5G", font=f_status, fill=pal["ink"], anchor="rm")
    bx -= 64
    d.rounded_rectangle([bx, sy - 11, bx + 46, sy + 11], radius=6,
                        outline=pal["ink"], width=2)
    d.rounded_rectangle([bx + 3, sy - 8, bx + 36, sy + 8], radius=3,
                        fill=pal["ink"])
    d.rounded_rectangle([bx + 49, sy - 5, bx + 53, sy + 5], radius=2,
                        fill=pal["ink"])
    for i, bh in enumerate((9, 13, 17, 21)):
        d.rounded_rectangle(
            [bx - 42 + i * 11, sy + 10 - bh, bx - 34 + i * 11, sy + 10],
            radius=2, fill=pal["ink"])

    # --- 屏幕内容 ---
    cy = scr_y0 + 120
    if kind == "intro":
        d.text(((scr_x0 + scr_x1) // 2, cy), f"EP.{ep:02d}",
               font=f_ep, fill=pal["accent"], anchor="mm")
        cy += 108
        d.text(((scr_x0 + scr_x1) // 2, cy), name,
               font=f_name, fill=pal["ink"], anchor="mm")
        cy += 92
        d.text(((scr_x0 + scr_x1) // 2, cy), title,
               font=f_title, fill=pal["muted"], anchor="mm")
        cy += 66
        d.line([(scr_x0 + 60, cy), (scr_x1 - 60, cy)],
               fill=pal["muted"], width=1)
        cy += 52
        d.text(((scr_x0 + scr_x1) // 2, cy),
               f"第 {ep} 集 / 共 {total} 集", font=f_label,
               fill=pal["muted"], anchor="mm")
        cy += 56
        draw_dots(d, scr_x0, scr_x1, cy, ep, total, pal)
        cy += 92
        d.text(((scr_x0 + scr_x1) // 2, cy), "即将开始",
               font=f_small, fill=pal["accent2"], anchor="mm")
    else:  # outro
        d.text(((scr_x0 + scr_x1) // 2, cy), "下集预告",
               font=f_label, fill=pal["accent"], anchor="mm")
        cy += 96
        d.text(((scr_x0 + scr_x1) // 2, cy), f"EP.{ep + 1:02d}",
               font=f_ep, fill=pal["accent"], anchor="mm")
        cy += 104
        if next_name:
            d.text(((scr_x0 + scr_x1) // 2, cy), next_name,
                   font=f_name, fill=pal["ink"], anchor="mm")
            cy += 88
            d.text(((scr_x0 + scr_x1) // 2, cy), "敬请期待",
                   font=f_title, fill=pal["muted"], anchor="mm")
        else:
            d.text(((scr_x0 + scr_x1) // 2, cy), "敬请期待",
                   font=f_name, fill=pal["ink"], anchor="mm")
        cy += 80
        draw_dots(d, scr_x0, scr_x1, cy, ep + 1, total, pal)
        cy += 96
        d.text(((scr_x0 + scr_x1) // 2, cy),
               "womenSci · 她，改变了世界", font=f_small,
               fill=pal["muted"], anchor="mm")


def draw_dots(d, x0, x1, y, current, total, pal) -> None:
    """集数进度点：当前集 accent 实心，其余 muted 描边。"""
    n = total
    spacing = 26
    start = (x0 + x1) // 2 - spacing * (n - 1) // 2
    cur = min(max(current, 1), n)
    for i in range(n):
        cx = start + i * spacing
        if i + 1 == cur:
            d.ellipse([cx - 7, y - 7, cx + 7, y + 7], fill=pal["accent"])
        elif i + 1 < cur:
            d.ellipse([cx - 5, y - 5, cx + 5, y + 5], fill=pal["accent2"])
        else:
            d.ellipse([cx - 5, y - 5, cx + 5, y + 5],
                      outline=pal["muted"], width=2)


# ---------- 顶部/底部品牌条 ----------

def draw_brand(d, pal, W: int, f_word, f_tag) -> None:
    cx = W // 2
    # womenSci 字标：women 用 ink，Sci 用 accent2
    word = "womenSci"
    sizes = [f_word.getlength(ch) if hasattr(f_word, "getlength")
             else d.textlength(ch, font=f_word) for ch in word]
    total = sum(sizes)
    x = cx - total / 2
    for ch, w in zip(word, sizes):
        col = pal["accent2"] if ch in "Sci" else pal["ink"]
        d.text((x, 66), ch, font=f_word, fill=col, anchor="lm")
        x += w
    d.text((cx, 116), "她，改变了世界 · 女性科学家短剧系列",
           font=f_tag, fill=pal["muted"], anchor="mm")


def draw_footer(d, pal, W: int, H: int, f_tag) -> None:
    d.text((W // 2, H - 52), "每周更新 · 十二集一季",
           font=f_tag, fill=pal["muted"], anchor="mm")


# ---------- 主流程 ----------

def render_card(kind: str, ep: int, total: int, name: str, title: str,
                next_name: str, duration: float, fps: int,
                out_path: str, cfg: dict) -> None:
    W, H = (int(v) for v in cfg.get("resolution", "1920x1080").split("x"))
    pal = load_palette(cfg)
    font_path = find_font()
    if font_path is None:
        print("警告: 未找到中文字体", file=sys.stderr)
        f_status = f_label = f_ep = f_name = f_title = f_small = \
            f_word = f_tag = f_ghost = ImageFont.load_default()
    else:
        f_ghost = ImageFont.truetype(font_path, 380)
        f_ep = ImageFont.truetype(font_path, 92)
        f_name = ImageFont.truetype(font_path, 84)
        f_title = ImageFont.truetype(font_path, 42)
        f_label = ImageFont.truetype(font_path, 32)
        f_small = ImageFont.truetype(font_path, 30)
        f_word = ImageFont.truetype(font_path, 46)
        f_tag = ImageFont.truetype(font_path, 30)
        f_status = ImageFont.truetype(font_path, 26)

    bg = make_background(W, H, pal)
    bg_dark_img = Image.new("RGB", (W, H), pal["bg_dark"])

    total_frames = int(round(duration * fps))
    out_abs = os.path.abspath(out_path)
    os.makedirs(os.path.dirname(out_abs), exist_ok=True)

    with tempfile.TemporaryDirectory() as tmp:
        for i in range(total_frames):
            t = i / fps
            frame = bg.convert("RGBA")
            overlay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
            draw_ambient(overlay, t, pal, W, H)
            draw_ghost(ImageDraw.Draw(overlay), ep, f_ghost, pal, W, H)
            frame.alpha_composite(overlay)

            d = ImageDraw.Draw(frame)
            draw_phone(frame, pal, f_status, f_label, f_ep, f_name,
                       f_title, f_small, f_word,
                       ep, total, kind, name, title, next_name, W, H)
            draw_brand(d, pal, W, f_word, f_tag)
            draw_footer(d, pal, W, H, f_tag)

            # 淡入淡出
            fade = min(t / 0.6, (duration - t) / 0.6, 1.0)
            if fade < 1.0:
                frame = Image.blend(frame.convert("RGB"), bg_dark_img,
                                    1.0 - fade)
            else:
                frame = frame.convert("RGB")
            frame.save(os.path.join(tmp, f"frame_{i:04d}.jpg"), quality=95)
            if i % 25 == 0:
                print(f"渲染 {i}/{total_frames}")

        run(["ffmpeg", "-y", "-framerate", str(fps),
             "-i", os.path.join(tmp, "frame_%04d.jpg"),
             "-c:v", "libx264", "-preset", "medium", "-crf", "18",
             "-pix_fmt", "yuv420p", "-an", out_abs])

    print(f"完成: {out_abs}  ({duration}s, {W}x{H}, {fps}fps)")


def main() -> int:
    cfg = load_config()
    ap = argparse.ArgumentParser()
    ap.add_argument("--kind", choices=["intro", "outro"], required=True)
    ap.add_argument("--ep", type=int, required=True, help="当前集数")
    ap.add_argument("--total", type=int,
                    default=int(cfg.get("season_episodes", 12)),
                    help="每季总集数（十二集一季）")
    ap.add_argument("--name", default="", help="本集科学家姓名（intro 用）")
    ap.add_argument("--title", default="", help="本集标题（intro 用）")
    ap.add_argument("--next", default="", help="下集科学家姓名（outro 用）")
    ap.add_argument("--duration", type=float, default=None,
                    help="默认 intro=3s outro=4s")
    ap.add_argument("--fps", type=int, default=25)
    ap.add_argument("--out", default=None)
    args = ap.parse_args()

    duration = args.duration or (3.0 if args.kind == "intro" else 4.0)
    out = args.out or os.path.join(
        cfg.get("out_dir", "build"), f"{args.kind}_ep{args.ep:02d}.mp4")

    render_card(args.kind, args.ep, args.total, args.name, args.title,
                args.next, duration, args.fps, out, cfg)
    return 0


if __name__ == "__main__":
    sys.exit(main())
