#!/usr/bin/env python3
"""拼接视频片段 + 旁白 + 字幕 + BGM → 成片。

用法:
    python render.py --clips clip_01.mp4 clip_02.mp4 ... \
        --audio build/voice.mp3 --subs build/subtitles.srt \
        [--bgm bgm.mp3] [--out final.mp4]

依赖: ffmpeg（libx264/aac/overlay）
字幕烧录降级链:
    1) ffmpeg 自带 libass（subtitles filter）→ 优先，画质最好
    2) 否则若装有 Pillow → 渲染字幕 PNG + overlay 烧录
    3) 否则 → 明确警告"字幕未烧录"，保留 SRT 供剪映加载（不静默失败）
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile

CONFIG_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "config.json")

CANDIDATE_FONTS = [
    "/System/Library/Fonts/STHeiti Medium.ttc",
    "/System/Library/Fonts/Hiragino Sans GB.ttc",
    "/System/Library/Fonts/STHeiti Light.ttc",
    "/System/Library/Fonts/PingFang.ttc",
    "/Library/Fonts/Arial Unicode.ttf",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc",
]

DEFAULT_SUBTITLE = {
    "font_file": "",
    "font_size": 44,
    "color": "#FFFFFF",
    "accent_color": "#FFC24B",
    "keywords": [],
    "stroke_color": "#000000",
    "stroke_width": 2,
    "plate_color": "#0A0E1E",
    "plate_opacity": 0.55,
    "plate_radius": 20,
    "plate_padding_x": 36,
    "plate_padding_y": 14,
    "margin_bottom": 96,
    "max_width_ratio": 0.84,
    "max_lines": 2,
}


def load_config() -> dict:
    if os.path.exists(CONFIG_PATH):
        with open(CONFIG_PATH, encoding="utf-8") as f:
            return json.load(f)
    return {}


def run(cmd: list[str]) -> None:
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"命令失败: {' '.join(cmd[:6])}…\n{r.stderr[-800:]}")


def has_filter(name: str) -> bool:
    r = subprocess.run(["ffmpeg", "-hide_banner", "-filters"],
                       capture_output=True, text=True)
    for line in r.stdout.splitlines():
        parts = line.split()
        if name in parts:
            return True
    return False


def find_default_font() -> str:
    for p in CANDIDATE_FONTS:
        if os.path.exists(p):
            return p
    return ""


def concat_video(clips: list[str], out: str, res: str) -> None:
    tmp = tempfile.mkdtemp()
    list_file = os.path.join(tmp, "concat.txt")
    with open(list_file, "w", encoding="utf-8") as f:
        for c in clips:
            f.write(f"file '{os.path.abspath(c)}'\n")
    w, h = res.split("x")
    vf = (f"scale={w}:{h}:force_original_aspect_ratio=decrease,"
          f"pad={w}:{h}:(ow-iw)/2:(oh-ih)/2,setsar=1")
    run(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", list_file,
         "-vf", vf, "-c:v", "libx264", "-preset", "medium", "-crf", "18",
         "-pix_fmt", "yuv420p", out])


def probe_duration(path: str) -> float:
    r = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "default=noprint_wrappers=1:nokey=1", path],
        capture_output=True, text=True, check=True)
    return float(r.stdout.strip())


def build_voice_track(voice: str, lead_silence: float,
                      trail_silence: float, tmpdir: str) -> str:
    """片头/片尾卡是无声的：按卡片时长给旁白前后补静音，拼成单条音轨。
    返回拼接后的 wav 路径；两侧都为 0 时直接返回 voice。

    注意：concat demuxer 要求各段采样率/声道一致，先把 voice 归一化成
    44100 立体声 wav，静音也用同规格，否则拼接会静默出错。"""
    if lead_silence <= 0 and trail_silence <= 0:
        return voice

    def silence(path: str, dur: float) -> None:
        run(["ffmpeg", "-y", "-f", "lavfi", "-i",
             "anullsrc=r=44100:cl=stereo", "-t", f"{dur:.3f}",
             "-c:a", "pcm_s16le", path])

    voice_wav = os.path.join(tmpdir, "voice_norm.wav")
    run(["ffmpeg", "-y", "-i", os.path.abspath(voice),
         "-ar", "44100", "-ac", "2", "-c:a", "pcm_s16le", voice_wav])

    parts: list[str] = []
    if lead_silence > 0:
        sil = os.path.join(tmpdir, "sil_lead.wav")
        silence(sil, lead_silence)
        parts.append(sil)
    parts.append(voice_wav)
    if trail_silence > 0:
        sil = os.path.join(tmpdir, "sil_trail.wav")
        silence(sil, trail_silence)
        parts.append(sil)

    list_file = os.path.join(tmpdir, "audio_concat.txt")
    with open(list_file, "w", encoding="utf-8") as f:
        for p in parts:
            f.write(f"file '{p}'\n")
    # 用 WAV 而非 mp3：mp3 封装时长元数据不可靠，-shortest 会误裁尾部
    out = os.path.join(tmpdir, "voice_padded.wav")
    run(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", list_file,
         "-c:a", "pcm_s16le", out])
    return out


def audio_chain(has_bgm: bool, bgm_volume: float) -> str:
    if has_bgm:
        return (f"[1:a]volume=1.0[voice];"
                f"[2:a]volume={bgm_volume}[bgm];"
                f"[voice][bgm]amix=inputs=2:duration=first:dropout_transition=0[aout]")
    return "[1:a]volume=1.0[aout]"


# ---------- 字幕方式 1：libass ----------

def ffmpeg_escape_path(p: str) -> str:
    return p.replace("\\", "\\\\").replace(":", "\\:").replace("'", "\\'")


def _quote_filter_value(v: str) -> str:
    """含空格等字符时用单引号包裹，内部单引号转义。"""
    v = v.replace("\\", "\\\\").replace("'", "\\'")
    if any(c in v for c in " :,"):
        return f"'{v}'"
    return v


def _hex_rgb(h: str) -> tuple[int, int, int]:
    h = h.lstrip("#")
    return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))


def _ass_color(h: str) -> str:
    """#RRGGBB → ASS &HBBGGRR& 色值（不含 &H 与 &）。"""
    r, g, b = _hex_rgb(h)
    return f"{b:02X}{g:02X}{r:02X}"


def subtitle_chain_libass(subs: str, font: str, style: dict) -> str:
    opts = [f"subtitles={ffmpeg_escape_path(os.path.abspath(subs))}"]
    ass_style = (
        f"FontSize={int(style['font_size'])},"
        f"PrimaryColour=&H00{_ass_color(style['color'])},"
        f"OutlineColour=&H00{_ass_color(style['stroke_color'])},"
        f"BorderStyle=1,Outline={int(style['stroke_width'])},Shadow=0,"
        f"Alignment=2,MarginV={int(style['margin_bottom'])}"
    )
    if font:
        opts.append(f"fontsdir={_quote_filter_value(os.path.dirname(os.path.abspath(font)))}")
    opts.append(f"force_style={_quote_filter_value(ass_style)}")
    return f"[0:v]{':'.join(opts)}[vout]"


# ---------- 字幕方式 2：Pillow + overlay ----------

def parse_srt(path: str) -> list[tuple[float, float, str]]:
    """解析 SRT → [(start_sec, end_sec, text), ...]"""
    out = []
    with open(path, encoding="utf-8") as f:
        blocks = f.read().strip().split("\n\n")
    for blk in blocks:
        lines = blk.strip().splitlines()
        if len(lines) < 2:
            continue
        time_line = lines[1]
        start_s, end_s = time_line.split(" --> ")
        out.append((_ts_to_sec(start_s), _ts_to_sec(end_s),
                    "\n".join(lines[2:])))
    return out


def _ts_to_sec(ts: str) -> float:
    h, m, rest = ts.split(":")
    s, ms = rest.split(",")
    return int(h) * 3600 + int(m) * 60 + int(s) + int(ms) / 1000


def _split_atoms(text: str, keywords: list[str]) -> list[tuple[str, bool]]:
    """把文本切成 [(片段, 是否关键词), ...]；关键词最长优先、不可重叠。"""
    kws = sorted({k.strip() for k in keywords if k.strip()},
                 key=len, reverse=True)
    atoms: list[tuple[str, bool]] = []
    i, n = 0, len(text)
    while i < n:
        hit = next((k for k in kws if text.startswith(k, i)), None)
        if hit:
            atoms.append((hit, True))
            i += len(hit)
            continue
        j = i + 1
        while j < n and not any(text.startswith(k, j) for k in kws):
            j += 1
        atoms.append((text[i:j], False))
        i = j
    return atoms


def _wrap_atoms(draw, atoms: list[tuple[str, bool]], font,
                max_width: int) -> list[list[tuple[str, bool]]]:
    """按原子粒度换行；超宽原子（如长关键词）退化为逐字切分。"""
    flat: list[tuple[str, bool]] = []
    for seg, is_kw in atoms:
        if draw.textlength(seg, font=font) <= max_width:
            flat.append((seg, is_kw))
        else:
            flat.extend((ch, is_kw) for ch in seg)
    lines: list[list[tuple[str, bool]]] = []
    cur: list[tuple[str, bool]] = []
    cur_w = 0.0
    for seg, is_kw in flat:
        w = draw.textlength(seg, font=font)
        if cur and cur_w + w > max_width:
            lines.append(cur)
            cur, cur_w = [], 0.0
        cur.append((seg, is_kw))
        cur_w += w
    if cur:
        lines.append(cur)
    return lines


def _render_sub_png(text: str, font_path: str, font_size: int,
                    video_w: int, out_png: str, style: dict,
                    keywords: list[str]) -> int:
    """渲染圆角底板 + 关键词强调色的透明字幕 PNG，返回 PNG 高度。"""
    from PIL import Image, ImageDraw, ImageFont
    max_w = int(video_w * float(style["max_width_ratio"]))
    max_lines = int(style["max_lines"])
    min_size = max(20, int(font_size * 0.6))
    atoms = _split_atoms(text, keywords)

    size = int(font_size)
    while True:
        font = ImageFont.truetype(font_path, size)
        d0 = ImageDraw.Draw(Image.new("RGBA", (8, 8)))
        lines = _wrap_atoms(d0, atoms, font, max_w)
        if len(lines) <= max_lines or size <= min_size:
            break
        size = int(size * 0.9)

    pad_x = int(style["plate_padding_x"])
    pad_y = int(style["plate_padding_y"])
    line_h = int(size * 1.32)
    widths = [sum(d0.textlength(seg, font=font) for seg, _ in ln)
              for ln in lines]
    block_w = int(max(widths)) + pad_x * 2
    block_h = line_h * len(lines) + pad_y * 2

    img = Image.new("RGBA", (video_w, block_h), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    plate_rgb = _hex_rgb(style["plate_color"])
    plate_alpha = int(255 * max(0.0, min(1.0, float(style["plate_opacity"]))))
    if plate_alpha > 0:
        px = (video_w - block_w) // 2
        d.rounded_rectangle(
            [px, 0, px + block_w, block_h],
            radius=int(style["plate_radius"]),
            fill=plate_rgb + (plate_alpha,))

    ink = _hex_rgb(style["color"])
    accent = _hex_rgb(style["accent_color"])
    stroke_w = int(style["stroke_width"])
    stroke_c = _hex_rgb(style["stroke_color"]) + (255,)
    y = pad_y
    for ln, lw in zip(lines, widths):
        x = (video_w - lw) / 2
        for seg, is_kw in ln:
            w = d.textlength(seg, font=font)
            d.text((x, y), seg, font=font,
                   fill=accent if is_kw else ink,
                   stroke_width=stroke_w, stroke_fill=stroke_c)
            x += w
        y += line_h
    img.save(out_png)
    return block_h


def _load_keywords(sidecar: str, cli_keywords: str | None,
                   cfg_keywords: list) -> list[str]:
    """优先级: --keywords > <subs>.keywords.txt 旁车文件 > config 列表。"""
    if cli_keywords:
        return [k.strip() for k in cli_keywords.replace("，", ",").split(",")
                if k.strip()]
    if os.path.exists(sidecar):
        kws: list[str] = []
        with open(sidecar, encoding="utf-8") as f:
            for line in f:
                kws.extend(k.strip() for k in
                           line.replace("，", ",").split(",") if k.strip())
        if kws:
            return kws
    return [k for k in cfg_keywords if k]


def subtitle_chain_pillow(subs: str, font: str, res: str,
                          first_png_index: int, style: dict,
                          keywords: list[str]) -> tuple[list[str], str]:
    """渲染每句字幕 PNG，返回 (额外 input 列表, 视频 filter 链[输出 vout])。
    first_png_index: 第一个字幕 PNG 在 ffmpeg 输入里的索引。"""
    W, H = (int(x) for x in res.split("x"))
    items = parse_srt(subs)
    if not items:
        return [], "[0:v]copy[vout]"
    font_size = int(style["font_size"])
    margin_bottom = int(style["margin_bottom"])
    extra_inputs: list[str] = []
    chains: list[str] = []
    prev = "0:v"
    tmpdir = tempfile.mkdtemp()
    for i, (start, end, text) in enumerate(items, 1):
        png = os.path.join(tmpdir, f"sub_{i:03d}.png")
        h = _render_sub_png(text, font, font_size, W, png, style, keywords)
        extra_inputs += ["-i", png]
        y = max(0, H - h - margin_bottom)
        cur = f"v{i}"
        idx = first_png_index + i - 1
        chains.append(
            f"[{prev}][{idx}:v]overlay=x=0:y={y}:enable='between(t,{start},{end})'[{cur}]")
        prev = cur
    chains.append(f"[{prev}]copy[vout]")
    return extra_inputs, ";".join(chains)


# ---------- 主流程 ----------

def main() -> int:
    cfg = load_config()
    ap = argparse.ArgumentParser()
    ap.add_argument("--clips", nargs="+", required=True, help="视频片段（按顺序）")
    ap.add_argument("--audio", required=True, help="旁白 mp3")
    ap.add_argument("--subs", default=None, help="SRT 字幕（可选）")
    ap.add_argument("--bgm", default=None, help="背景音乐（可选）")
    ap.add_argument("--intro", default=None,
                    help="片头卡 mp4（cards.py 产出），自动拼在最前并补静音")
    ap.add_argument("--outro", default=None,
                    help="片尾卡 mp4（cards.py 产出），自动拼在最后并补静音")
    ap.add_argument("--out", default="final.mp4")
    ap.add_argument("--res", default=cfg.get("resolution", "1920x1080"))
    ap.add_argument("--bgm-volume", type=float, default=cfg.get("bgm_volume", 0.15))
    ap.add_argument("--font", default=None, help="字幕字体文件（默认 config/自动探测）")
    ap.add_argument("--font-size", type=int, default=None, help="字幕字号")
    ap.add_argument("--keywords", default=None,
                    help="高亮关键词，逗号分隔（默认读 <subs>.keywords.txt / config）")
    args = ap.parse_args()

    sub_style = dict(DEFAULT_SUBTITLE)
    sub_style.update(cfg.get("subtitle", {}) or {})
    if "font_size" not in (cfg.get("subtitle", {}) or {}) and cfg.get("font_size"):
        sub_style["font_size"] = cfg["font_size"]
    if args.font_size:
        sub_style["font_size"] = args.font_size
    sub_font = (args.font or sub_style.get("font_file")
                or cfg.get("font_file") or find_default_font())
    sub_keywords: list[str] = []

    if not args.clips:
        print("错误: 至少一个视频片段", file=sys.stderr)
        return 1

    clips = list(args.clips)
    if args.intro:
        clips.insert(0, os.path.abspath(args.intro))
    if args.outro:
        clips.append(os.path.abspath(args.outro))

    tmpdir = tempfile.mkdtemp()
    v_mp4 = os.path.join(tmpdir, "video.mp4")
    concat_video(clips, v_mp4, args.res)

    audio_path = build_voice_track(
        args.audio,
        probe_duration(args.intro) if args.intro else 0.0,
        probe_duration(args.outro) if args.outro else 0.0,
        tmpdir)
    inputs = ["-i", v_mp4, "-i", os.path.abspath(audio_path)]
    has_bgm = bool(args.bgm)
    if has_bgm:
        inputs += ["-i", os.path.abspath(args.bgm)]

    # 视频链（含可选字幕）
    if args.subs:
        sidecar = (os.path.splitext(os.path.abspath(args.subs))[0]
                   + ".keywords.txt")
        sub_keywords = _load_keywords(
            sidecar, args.keywords, sub_style.get("keywords", []))
        if has_filter("subtitles"):
            vchain = subtitle_chain_libass(args.subs, sub_font, sub_style)
            print("字幕烧录: libass")
        else:
            try:
                first_png = 2 + (1 if has_bgm else 0)
                extra, vchain = subtitle_chain_pillow(
                    args.subs, sub_font, args.res, first_png,
                    sub_style, sub_keywords)
                inputs += extra
                print(f"字幕烧录: Pillow+overlay（{len(extra)//2} 句"
                      f"{'，关键词高亮 ' + str(len(sub_keywords)) + ' 个' if sub_keywords else ''}）")
            except ImportError:
                vchain = "[0:v]copy[vout]"
                print("警告: 无 libass 且未装 Pillow，字幕未烧录，"
                      f"已保留 SRT：{args.subs}", file=sys.stderr)
    else:
        vchain = "[0:v]copy[vout]"

    chains = [vchain, audio_chain(has_bgm, args.bgm_volume)]
    filter_complex = ";".join(chains)

    run(["ffmpeg", "-y", *inputs, "-filter_complex", filter_complex,
         "-map", "[vout]", "-map", "[aout]",
         "-c:v", "libx264", "-preset", "medium", "-crf", "18",
         "-c:a", "aac", "-b:a", "192k", "-shortest", os.path.abspath(args.out)])
    print(f"完成: {os.path.abspath(args.out)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
