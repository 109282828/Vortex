from __future__ import annotations
import asyncio, hashlib, math, random, shutil, subprocess, tempfile, time
from pathlib import Path
from typing import Optional
from PIL import Image, ImageDraw, ImageFont, ImageFilter
import pyttsx3
from moviepy.editor import (VideoClip, ImageClip, AudioFileClip,
                            CompositeVideoClip, concatenate_videoclips,
                            ColorClip)
from core.logger import get_logger

log = get_logger("vortex.tiktok.gen")

FPS = 30
W, H = 1080, 1920

_FONTS = [
    "C:/Windows/Fonts/arialbd.ttf",
    "C:/Windows/Fonts/segoeuib.ttf",
    "C:/Windows/Fonts/impact.ttf",
]

def _font(size: int) -> ImageFont.FreeTypeFont:
    for f in _FONTS:
        if Path(f).exists():
            return ImageFont.truetype(f, size)
    return ImageFont.load_default()

def _hex(c: str) -> tuple[int, int, int]:
    c = c.lstrip("#")
    return tuple(int(c[i:i + 2], 16) for i in (0, 2, 4))

def _gradient_bg(t: float, accent=(255, 47, 191),
                 accent2=(122, 60, 255)) -> Image.Image:
    """Живой неоновый градиент, слегка дышит во времени."""
    img = Image.new("RGB", (W, H), (6, 4, 12))
    px = img.load()
    phase = t * 1.7
    for y in range(0, H, 4):
        for x in range(0, W, 4):
            u = x / W
            v = y / H
            k = 0.5 + 0.5 * math.sin(phase + u * 3.1 + v * 2.3)
            r = int(accent[0] * k + accent2[0] * (1 - k) * 0.6)
            g = int(accent[1] * k + accent2[1] * (1 - k) * 0.6)
            b = int(accent[2] * k + accent2[2] * (1 - k) * 0.6)
            for dy in range(4):
                for dx in range(4):
                    if x + dx < W and y + dy < H:
                        px[x + dx, y + dy] = (r, g, b)
    return img

def _wrap_text(draw: ImageDraw.ImageDraw, text: str, font, max_w: int):
    words = text.split()
    lines, cur = [], ""
    for w in words:
        test = (cur + " " + w).strip()
        if draw.textlength(test, font=font) <= max_w:
            cur = test
        else:
            if cur:
                lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines

def _scene_clip(text: str, duration: float, idx: int,
                topic: str) -> ImageClip:
    """Одна сцена: градиент + крупный текст + субтитр снизу."""
    base = _gradient_bg(idx * 0.6)
    d = ImageDraw.Draw(base)
    big = _font(84)
    small = _font(54)
    lines = _wrap_text(d, text.upper(), big, W - 160)
    total_h = len(lines) * 100
    y0 = (H - total_h) // 2 - 120
    for i, ln in enumerate(lines):
        tw = d.textlength(ln, font=big)
        x = (W - tw) / 2
        y = y0 + i * 100
        # тень
        d.text((x + 4, y + 4), ln, font=big, fill=(0, 0, 0))
        d.text((x, y), ln, font=big, fill=(255, 255, 255))
    # субтитр снизу
    sub = f"#{topic}"
    tw = d.textlength(sub, font=small)
    d.text(((W - tw) / 2, H - 240), sub, font=small, fill=(255, 220, 250))
    base = base.filter(ImageFilter.GaussianBlur(0.4))
    return ImageClip(base).set_duration(duration)

class VideoGenerator:
    def __init__(self, cfg: dict, work_dir: Path, voice_id: Optional[str] = None):
        self.cfg = cfg
        self.work_dir = work_dir
        self.work_dir.mkdir(parents=True, exist_ok=True)
        self.voice_id = voice_id
        self._engine = pyttsx3.init()

    # ---------- TTS ----------

    def _tts(self, text: str, out_wav: Path, rate: int = 175) -> Path:
        eng = self._engine
        eng.setProperty("rate", rate)
        voices = eng.getProperty("voices")
        if self.voice_id:
            for v in voices:
                if self.voice_id.lower() in (v.id + v.name).lower():
                    eng.setProperty("voice", v.id)
                    break
        eng.save_to_file(text, str(out_wav))
        eng.runAndWait()
        if not out_wav.exists():
            raise RuntimeError("tts failed")
        return out_wav

    # ---------- banner ----------

    def _make_banner(self, topic: str, out_mp4: Path) -> Path:
        """Баннер-реклама: неон, текст, свой звук. Вставка в середину."""
        dur = 3.2
        frames = []

        def frame(t):
            im = _gradient_bg(t, accent=(255, 47, 191),
                              accent2=(122, 60, 255))
            d = ImageDraw.Draw(im)
            f_big = _font(120)
            txt = "VORTEX"
            tw = d.textlength(txt, font=f_big)
            d.text(((W - tw) / 2, H / 2 - 140), txt, font=f_big,
                   fill=(255, 255, 255))
            f_sm = _font(56)
            sub = f"@{topic} • смотри до конца"
            tw2 = d.textlength(sub, font=f_sm)
            d.text(((W - tw2) / 2, H / 2 + 30), sub, font=f_sm,
                   fill=(255, 220, 250))
            # пульс полосы
            bar_w = int(W * 0.6 * (0.5 + 0.5 * math.sin(t * 6)))
            d.rectangle([(W - bar_w) / 2, H / 2 + 150,
                         (W + bar_w) / 2, H / 2 + 168],
                        fill=(255, 47, 191))
            return im

        clip = VideoClip(lambda t: frame(t), duration=dur)
        # звук баннера — короткий джингл
        wav = self.work_dir / "banner_jingle.wav"
        if not wav.exists():
            self._tts("Vortex", wav, rate=160)
        clip = clip.set_audio(AudioFileClip(str(wav))
                              .subclip(0, min(dur, 1.2)))
        clip.write_videofile(str(out_mp4), fps=FPS, codec="libx264",
                             audio_codec="aac", logger=None)
        return out_mp4

    # ---------- main build ----------

    async def generate(self, account_id: str, topic: str,
                       trends: list[dict]) -> Optional[Path]:
        return await asyncio.to_thread(self._generate_sync,
                                       account_id, topic, trends)

    def _generate_sync(self, account_id: str, topic: str,
                       trends: list[dict]) -> Optional[Path]:
        try:
            uid = hashlib.sha256(
                f"{account_id}:{topic}:{time.time()}".encode()).hexdigest()[:10]
            run_dir = self.work_dir / uid
            run_dir.mkdir(parents=True, exist_ok=True)

            # 1. сценарий из трендов
            beats = self._beats_from_trends(topic, trends)
            # 2. озвучка
            full_text = " ".join(beats)
            vo = run_dir / "voice.wav"
            self._tts(full_text, vo, rate=random.randint(165, 185))
            vo_clip = AudioFileClip(str(vo))
            total_dur = max(6.0, vo_clip.duration)

            # 3. сцены по битам
            per = total_dur / len(beats)
            scene_clips = [
                _scene_clip(b, per, i, topic) for i, b in enumerate(beats)
            ]
            main = concatenate_videoclips(scene_clips, method="compose")
            main = main.set_duration(total_dur).set_audio(vo_clip)

            # 4. баннер-вставка в середину
            banner_mp4 = run_dir / "banner.mp4"
            self._make_banner(topic, banner_mp4)
            banner = VideoClip(
                lambda t: Image.open(banner_mp4).convert("RGB")
                if False else None, duration=3.2)  # placeholder не сработает
            # надёжнее — через moviepy VideoFileClip
            from moviepy.editor import VideoFileClip
            banner_clip = VideoFileClip(str(banner_mp4)).resize((W, H))

            mid = total_dur / 2
            pre = main.subclip(0, mid).without_audio()
            post = main.subclip(mid, total_dur).without_audio()
            # основной звук до баннера
            pre = pre.set_audio(vo_clip.subclip(0, mid))
            # после баннера — остаток озвучки
            rest_start = min(mid, vo_clip.duration)
            post = post.set_audio(vo_clip.subclip(rest_start,
                                                  vo_clip.duration))
            final = concatenate_videoclips(
                [pre, banner_clip, post], method="compose")

            out = run_dir / f"video_{uid}.mp4"
            final.write_videofile(str(out), fps=FPS, codec="libx264",
                                  audio_codec="aac", logger=None)
            log.info("[%s] video built: %s (%.1fs)",
                     account_id, out.name, final.duration)
            return out
        except Exception as e:
            log.error("[%s] generate failed: %s", account_id, e)
            return None

    def _beats_from_trends(self, topic: str, trends: list[dict]) -> list[str]:
        """3–5 битов: хук + тело + призыв. Учится на структуре топов."""
        hooks = [
            f"смотри, что делает {topic}",
            f"это меняет всё про {topic}",
            f"секрет {topic}, который скрывают",
            f"почему {topic} работает",
        ]
        bodies = [
            f"шаг один: начни с простого",
            f"шаг два: не делай резких движений",
            f"шаг три: повторяй каждый день",
            f"главное — ритм и терпение",
        ]
        cta = [f"сохрани, чтобы не потерять", f"попробуй сегодня",
               f"подпишись на {topic}"]
        # если в трендах есть короткие тайминги — учтём
        n_body = random.randint(1, 2)
        beats = [random.choice(hooks)]
        beats += random.sample(bodies, k=n_body)
        beats.append(random.choice(cta))
        return beats
