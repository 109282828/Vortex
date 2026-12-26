from __future__ import annotations
import hashlib, math, random
from pathlib import Path
from typing import Optional
from PIL import Image, ImageDraw, ImageFont, ImageFilter
from core.logger import get_logger

log = get_logger("vortex.avatar")

AVATAR_SIZE = 512


def _rng(seed: str) -> random.Random:
    return random.Random(hashlib.sha256(seed.encode()).digest())


def _lerp(a, b, t):
    return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))


def _palette(r: random.Random) -> tuple[tuple[int, int, int],
                                         tuple[int, int, int]]:
    palettes = [
        ((255, 47, 191), (122, 60, 255)),
        ((255, 90, 160), (60, 200, 255)),
        ((180, 60, 255), (255, 140, 60)),
        ((60, 255, 200), (120, 60, 255)),
    ]
    return r.choice(palettes)


def _font(size: int):
    for f in ("C:/Windows/Fonts/arialbd.ttf",
              "C:/Windows/Fonts/segoeuib.ttf",
              "C:/Windows/Fonts/impact.ttf"):
        if Path(f).exists():
            return ImageFont.truetype(f, size)
    return ImageFont.load_default()


def generate_avatar(seed: str, out_path: Path,
                    nickname: Optional[str] = None) -> Path:
    r = _rng(seed)
    c1, c2 = _palette(r)
    size = AVATAR_SIZE
    img = Image.new("RGB", (size, size), (8, 6, 16))
    d = ImageDraw.Draw(img)

    for y in range(size):
        t = y / size
        col = _lerp(c1, c2, t)
        d.line([(0, y), (size, y)], fill=col)

    cx = cy = size // 2
    rmax = size * 0.42
    turns = r.uniform(2.0, 3.5)
    phase = r.uniform(0, math.pi * 2)
    steps = 500
    pts = []
    for i in range(steps):
        t = i / steps
        ang = t * turns * 2 * math.pi + phase
        rad = t * rmax
        pts.append((cx + rad * math.cos(ang),
                    cy + rad * math.sin(ang)))
    for i in range(len(pts) - 1):
        t = i / len(pts)
        w = max(1, int((1 - t) * size * 0.04))
        d.line([pts[i], pts[i + 1]], fill=(255, 255, 255), width=w)

    core = size * 0.08
    d.ellipse([cx - core, cy - core, cx + core, cy + core],
              fill=(255, 240, 255))

    text = (nickname or seed)[:2].upper()
    f = _font(int(size * 0.28))
    tw = d.textlength(text, font=f)
    th = f.size
    tx = (size - tw) / 2
    ty = size - th - int(size * 0.08)
    d.text((tx + 3, ty + 3), text, font=f, fill=(0, 0, 0))
    d.text((tx, ty), text, font=f, fill=(255, 255, 255))

    glow = img.filter(ImageFilter.GaussianBlur(size * 0.015))
    out = Image.blend(img, glow, 0.35)
    out = out.resize((size, size), Image.LANCZOS)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out.save(out_path, "PNG")
    log.info("avatar generated: %s", out_path)
    return out_path


def _gradient_frame(t: float, c1, c2, w: int, h: int) -> Image.Image:
    img = Image.new("RGB", (w, h), (6, 4, 12))
    px = img.load()
    phase = t * 1.4
    step = 4
    for y in range(0, h, step):
        for x in range(0, w, step):
            u, v = x / w, y / h
            k = 0.5 + 0.5 * math.sin(phase + u * 3.1 + v * 2.3)
            r = int(c1[0] * k + c2[0] * (1 - k) * 0.7)
            g = int(c1[1] * k + c2[1] * (1 - k) * 0.7)
            b = int(c1[2] * k + c2[2] * (1 - k) * 0.7)
            for dy in range(step):
                for dx in range(step):
                    if x + dx < w and y + dy < h:
                        px[x + dx, y + dy] = (r, g, b)
    return img


def generate_banner(seed: str, out_path: Path, topic: str = "",
                    duration: float = 3.0, fps: int = 30,
                    w: int = 1080, h: int = 1920) -> Path:
    try:
        from moviepy.editor import VideoClip
    except Exception as e:
        log.warning("generate_banner: moviepy unavailable: %s", e)
        return out_path
    r = _rng(seed)
    c1, c2 = _palette(r)
    f_big = _font(120)
    f_sm = _font(56)

    def frame(t: float):
        im = _gradient_frame(t, c1, c2, w, h)
        d = ImageDraw.Draw(im)
        txt = "VORTEX"
        tw = d.textlength(txt, font=f_big)
        d.text(((w - tw) / 2, h / 2 - 140), txt, font=f_big,
               fill=(255, 255, 255))
        sub = f"@{topic} • смотри до конца" if topic \
            else "смотри до конца"
        tw2 = d.textlength(sub, font=f_sm)
        d.text(((w - tw2) / 2, h / 2 + 30), sub, font=f_sm,
               fill=(255, 220, 250))
        bar_w = int(w * 0.6 * (0.5 + 0.5 * math.sin(t * 6)))
        d.rectangle([(w - bar_w) / 2, h / 2 + 150,
                     (w + bar_w) / 2, h / 2 + 168],
                    fill=(255, 47, 191))
        return im

    clip = VideoClip(frame, duration=duration)
    try:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        clip.write_videofile(str(out_path), fps=fps,
                             codec="libx264",
                             audio_codec="aac", logger=None,
                             threads=2)
        log.info("banner generated: %s", out_path)
    except Exception as e:
        log.warning("generate_banner failed: %s", e)
    finally:
        try:
            clip.close()
        except Exception:
            pass
    return out_path
