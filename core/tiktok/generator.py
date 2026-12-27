from __future__ import annotations
import asyncio, hashlib, math, random, time
from pathlib import Path
from typing import Optional
from PIL import Image, ImageDraw, ImageFont, ImageFilter
from moviepy.editor import (VideoClip, ImageClip, AudioFileClip,
                            concatenate_videoclips)
from core.logger import get_logger
from core.voice import get_voice
from core.llm import LLM

log = get_logger("vortex.tiktok.gen")

FPS = 30
W, H = 1080, 1920

_FONTS = ["C:/Windows/Fonts/arialbd.ttf",
          "C:/Windows/Fonts/segoeuib.ttf",
          "C:/Windows/Fonts/impact.ttf"]


def _font(size: int):
    for f in _FONTS:
        if Path(f).exists():
            return ImageFont.truetype(f, size)
    return ImageFont.load_default()


def _gradient_bg(t: float, accent=(255, 47, 191),
                 accent2=(122, 60, 255)) -> Image.Image:
    img = Image.new("RGB", (W, H), (6, 4, 12))
    px = img.load()
    phase = t * 1.7
    for y in range(0, H, 4):
        for x in range(0, W, 4):
            u, v = x / W, y / H
            k = 0.5 + 0.5 * math.sin(phase + u * 3.1 + v * 2.3)
            r = int(accent[0] * k + accent2[0] * (1 - k) * 0.6)
            g = int(accent[1] * k + accent2[1] * (1 - k) * 0.6)
            b = int(accent[2] * k + accent2[2] * (1 - k) * 0.6)
            for dy in range(4):
                for dx in range(4):
                    if x + dx < W and y + dy < H:
                        px[x + dx, y + dy] = (r, g, b)
    return img


def _wrap(draw, text, font, max_w):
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


def _hook_clip(text: str, duration: float,
               topic: str) -> ImageClip:
    """Хук-карточка: крупный вопрос/обещание, яркий акцент."""
    base = _gradient_bg(0.4, accent=(255, 80, 200), accent2=(120, 40, 255))
    d = ImageDraw.Draw(base)
    big = _font(110)
    sm = _font(56)
    lines = _wrap(d, text.upper(), big, W - 140)
    y0 = (H - len(lines) * 130) // 2 - 160
    for i, ln in enumerate(lines):
        tw = d.textlength(ln, font=big)
        x, y = (W - tw) / 2, y0 + i * 130
        d.text((x + 6, y + 6), ln, font=big, fill=(0, 0, 0))
        d.text((x, y), ln, font=big, fill=(255, 255, 255))
    sub = f"#{topic}"
    tw = d.textlength(sub, font=sm)
    d.text(((W - tw) / 2, y0 + len(lines) * 130 + 40), sub,
           font=sm, fill=(255, 230, 250))
    base = base.filter(ImageFilter.GaussianBlur(0.3))
    return ImageClip(base).set_duration(max(2.5, duration))


def _scene_clip(text: str, duration: float, idx: int,
                topic: str) -> ImageClip:
    base = _gradient_bg(idx * 0.6)
    d = ImageDraw.Draw(base)
    big, small = _font(84), _font(54)
    lines = _wrap(d, text.upper(), big, W - 160)
    y0 = (H - len(lines) * 100) // 2 - 120
    for i, ln in enumerate(lines):
        tw = d.textlength(ln, font=big)
        x, y = (W - tw) / 2, y0 + i * 100
        d.text((x + 4, y + 4), ln, font=big, fill=(0, 0, 0))
        d.text((x, y), ln, font=big, fill=(255, 255, 255))
    sub = f"#{topic}"
    tw = d.textlength(sub, font=small)
    d.text(((W - tw) / 2, H - 240), sub, font=small,
           fill=(255, 220, 250))
    base = base.filter(ImageFilter.GaussianBlur(0.4))
    return ImageClip(base).set_duration(max(0.5, duration))


class VideoGenerator:
    def __init__(self, cfg: dict, work_dir: Path):
        self.cfg = cfg
        self.work_dir = work_dir
        self.work_dir.mkdir(parents=True, exist_ok=True)
        self.voice = get_voice(language="ru")
        self.llm = LLM(cfg.get("llm") or {})

    async def generate(self, account_id: str, topic: str,
                       trends: list[dict]) -> Optional[Path]:
        return await asyncio.to_thread(self._generate_sync,
                                       account_id, topic, trends)

    def _top_audio_from_trends(self,
                               trends: list[dict]) -> list[Path]:
        """Топ-3 аудио из трендов (по лайкам/длительности)."""
        if not trends:
            return []
        best = sorted(
            trends,
            key=lambda t: (int(t.get("likes", 0)),
                           float(t.get("duration", 0) or 0)),
            reverse=True)[:6]
        refs: list[Path] = []
        for t in best:
            url = (t.get("src") or t.get("url") or "").strip()
            if not url or url.startswith("blob:"):
                continue
            try:
                audio = self._download_audio(url)
                if audio:
                    ref = self.voice.add_reference(audio, tag="trend")
                    if ref:
                        refs.append(ref)
                        if len(refs) >= 3:
                            break
            except Exception:
                continue
        return refs

    def _download_audio(self, url: str) -> Optional[Path]:
        try:
            import yt_dlp  # noqa
        except Exception:
            return None
        out_dir = self.work_dir / "refs"
        out_dir.mkdir(parents=True, exist_ok=True)
        tpl = out_dir / f"ref_{int(time.time())}.%(ext)s"
        opts = {
            "format": "bestaudio/best",
            "outtmpl": str(tpl),
            "quiet": True, "noplaylist": True,
            "postprocessors": [{"key": "FFmpegExtractAudio",
                                "preferredcodec": "wav"}],
        }
        try:
            with yt_dlp.YoutubeDL(opts) as ydl:
                ydl.extract_info(url, download=True)
            for p in out_dir.glob("ref_*.wav"):
                return p
        except Exception:
            pass
        return None

    def _generate_sync(self, account_id: str, topic: str,
                       trends: list[dict]) -> Optional[Path]:
        vo_clip = None
        banner_clip = None
        main = None
        pre = None
        post = None
        final = None
        try:
            refs = self._top_audio_from_trends(trends)
            best_ref = random.choice(refs) if refs else None

            uid = hashlib.sha256(
                f"{account_id}:{topic}:{time.time()}".encode()
            ).hexdigest()[:10]
            run_dir = self.work_dir / uid
            run_dir.mkdir(parents=True, exist_ok=True)

            beats = self._llm_beats(topic) or \
                self._beats_from_trends(topic, trends)
            if not beats:
                log.error("[%s] no beats for video", account_id)
                return None

            hook = beats[0]
            body = beats[1:] if len(beats) > 1 else [beats[0]]
            full_text = " ".join(beats)

            vo = run_dir / "voice.wav"
            try:
                voice_path = self.voice.synth(
                    full_text, vo, rate=random.randint(165, 185),
                    speed=random.uniform(0.92, 1.08), ref=best_ref)
            except Exception as e:
                log.error("[%s] voice synth: %s", account_id, e)
                voice_path = None
            if not voice_path or not Path(voice_path).exists():
                log.error("[%s] voice synth failed", account_id)
                return None
            vo_clip = AudioFileClip(str(voice_path))
            total_dur = max(6.0, vo_clip.duration or 6.0)

            hook_dur = min(4.5, max(2.5, total_dur * 0.28))
            body_dur = max(0.5, total_dur - hook_dur)
            per = body_dur / max(1, len(body))

            hook_clip = _hook_clip(hook, hook_dur, topic)
            body_clips = [_scene_clip(b, per, i, topic)
                          for i, b in enumerate(body)]
            main = concatenate_videoclips(
                [hook_clip] + body_clips, method="compose")
            main = main.set_duration(total_dur).set_audio(vo_clip)

            banner_mp4 = run_dir / "banner.mp4"
            self._make_banner(topic, banner_mp4)
            from moviepy.editor import VideoFileClip
            if banner_mp4.exists():
                banner_clip = VideoFileClip(str(banner_mp4)).resize((W, H))

            mid = total_dur * 0.7
            pre = main.subclip(0, mid).without_audio().set_audio(
                vo_clip.subclip(0, mid))
            rest_start = min(mid, vo_clip.duration or total_dur)
            post = main.subclip(mid, total_dur).without_audio().set_audio(
                vo_clip.subclip(rest_start, vo_clip.duration or total_dur))

            if banner_clip is not None:
                final = concatenate_videoclips(
                    [pre, banner_clip, post], method="compose")
            else:
                final = concatenate_videoclips(
                    [pre, post], method="compose")

            out = run_dir / f"video_{uid}.mp4"
            final.write_videofile(str(out), fps=FPS, codec="libx264",
                                  audio_codec="aac", logger=None,
                                  threads=2)
            log.info("[%s] video built: %s (%.1fs)",
                     account_id, out.name, final.duration)
            return out
        except Exception as e:
            log.error("[%s] generate failed: %s", account_id, e)
            return None
        finally:
            for c in (final, post, pre, main, banner_clip, vo_clip):
                if c is not None:
                    try:
                        c.close()
                    except Exception:
                        pass

    def _llm_beats(self, topic: str) -> Optional[list[str]]:
        if not self.llm.available():
            return None
        scenes = self.llm.scenes(topic, duration=15)
        if not scenes:
            return None
        beats = [str(s.get("text") or "").strip()
                 for s in scenes if s.get("text")]
        beats = [b for b in beats if b]
        if not beats:
            return None
        log.info("[%s] LLM scenes: %d", "gen", len(beats))
        return beats

    def _beats_from_trends(self, topic: str,
                           trends: list[dict]) -> list[str]:
        hooks = [f"смотри, что делает {topic}",
                 f"это меняет всё про {topic}",
                 f"секрет {topic}, который скрывают",
                 f"почему {topic} работает"]
        bodies = ["шаг один: начни с простого",
                  "шаг два: не делай резких движений",
                  "шаг три: повторяй каждый день",
                  "главное — ритм и терпение"]
        cta = ["сохрани, чтобы не потерять", "попробуй сегодня",
               f"подпишись на {topic}"]
        n_body = random.randint(1, 2)
        beats = [random.choice(hooks)]
        beats += random.sample(bodies, k=n_body)
        beats.append(random.choice(cta))
        return beats

    def _make_banner(self, topic: str, out_mp4: Path) -> Path:
        dur = 3.2

        def frame(t):
            im = _gradient_bg(t)
            d = ImageDraw.Draw(im)
            f_big, f_sm = _font(120), _font(56)
            txt = "VORTEX"
            tw = d.textlength(txt, font=f_big)
            d.text(((W - tw) / 2, H / 2 - 140), txt, font=f_big,
                   fill=(255, 255, 255))
            sub = f"@{topic} • смотри до конца"
            tw2 = d.textlength(sub, font=f_sm)
            d.text(((W - tw2) / 2, H / 2 + 30), sub, font=f_sm,
                   fill=(255, 220, 250))
            bar_w = int(W * 0.6 * (0.5 + 0.5 * math.sin(t * 6)))
            d.rectangle([(W - bar_w) / 2, H / 2 + 150,
                         (W + bar_w) / 2, H / 2 + 168],
                        fill=(255, 47, 191))
            return im

        clip = VideoClip(frame, duration=dur)
        wav = self.work_dir / "banner_jingle.wav"
        if not wav.exists():
            try:
                self.voice.synth("Vortex", wav, rate=160)
            except Exception as e:
                log.warning("banner jingle: %s", e)
        if wav.exists():
            try:
                ac = AudioFileClip(str(wav))
                seg = min(dur, ac.duration or 0.0, 1.2)
                if seg > 0.1:
                    clip = clip.set_audio(ac.subclip(0, seg))
                else:
                    ac.close()
            except Exception as e:
                log.warning("banner audio: %s", e)
        try:
            clip.write_videofile(str(out_mp4), fps=FPS,
                                 codec="libx264",
                                 audio_codec="aac", logger=None,
                                 threads=2)
        finally:
            try:
                clip.close()
            except Exception:
                pass
        return out_mp4
