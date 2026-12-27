from __future__ import annotations
import os, random, shutil, time, wave
from pathlib import Path
from typing import Optional
from core.logger import get_logger
from core.recovery import heal

log = get_logger("vortex.voice")

VOICE_DIR = Path(os.environ.get("APPDATA", str(Path.home()))) / "VortexBots" / "voices"
VOICE_DIR.mkdir(parents=True, exist_ok=True)
REFS_DIR = VOICE_DIR / "refs"
REFS_DIR.mkdir(parents=True, exist_ok=True)

XTTS_AVAILABLE = False
try:
    import torch  # noqa
    from TTS.api import TTS  # type: ignore
    XTTS_AVAILABLE = True
except Exception:
    XTTS_AVAILABLE = False


class VoiceEngine:
    def __init__(self, language: str = "ru", cfg: Optional[dict] = None):
        self.language = language
        self.cfg = cfg or {}
        self._xtts = None
        self._sapi = None
        self._mode = "none"
        self._refs: list[Path] = []
        self._xtts_failed = False
        self._init()

    def _init(self) -> None:
        use_xtts = bool(self.cfg.get("use_xtts", True))
        self._refs = self._find_refs()
        if use_xtts and XTTS_AVAILABLE and self._refs:
            if self._try_xtts():
                return
        self._init_sapi()

    def _init_sapi(self) -> bool:
        try:
            import pyttsx3
            self._sapi = pyttsx3.init()
            self._mode = "sapi"
            log.info("voice mode: sapi")
            return True
        except Exception as e:
            log.warning("sapi init failed: %s", e)
            self._mode = "none"
            return False

    def _find_refs(self) -> list[Path]:
        speaker = (self.cfg.get("speaker_wav") or "").strip()
        if speaker:
            p = Path(speaker)
            if p.exists() and p.is_file():
                return [p]
        refs = []
        for p in REFS_DIR.rglob("*"):
            if p.is_file() and p.suffix.lower() in (".wav", ".mp3", ".ogg", ".m4a"):
                try:
                    if p.stat().st_size > 0:
                        refs.append(p)
                except Exception:
                    continue
        return refs

    def _try_xtts(self) -> bool:
        if self._xtts is not None:
            return True
        if self._xtts_failed:
            return False
        try:
            from TTS.api import TTS  # type: ignore
            self._xtts = TTS(
                model_name="tts_models/multilingual/multi-dataset/xtts_v2",
                progress_bar=False, gpu=False)
            self._mode = "xtts"
            log.info("voice mode: xtts (refs=%d)", len(self._refs))
            return True
        except Exception as e:
            log.warning("xtts init failed: %s", e)
            self._xtts_failed = True
            return False

    def add_reference(self, audio_path: str | Path, tag: str = "default") -> Optional[Path]:
        src = Path(audio_path)
        if not src.exists():
            return None
        try:
            if src.stat().st_size <= 0:
                return None
        except Exception:
            return None
        ext = src.suffix.lower() or ".wav"
        dest_dir = REFS_DIR / tag
        dest_dir.mkdir(parents=True, exist_ok=True)
        dest = dest_dir / f"ref_{int(time.time())}{ext}"
        try:
            shutil.copyfile(src, dest)
            self._refs.append(dest)
            log.info("voice ref added: %s", dest)
            return dest
        except Exception as e:
            log.warning("add_reference: %s", e)
            return None

    def pick_reference(self) -> Optional[Path]:
        self._refs = self._find_refs()
        if not self._refs:
            return None
        return random.choice(self._refs)

    def synth(self, text: str, out_wav: Path, rate: int = 175,
              speed: float = 1.0, ref: Optional[Path] = None) -> Optional[Path]:
        out_wav.parent.mkdir(parents=True, exist_ok=True)
        use_xtts = bool(self.cfg.get("use_xtts", True))
        if use_xtts and XTTS_AVAILABLE and not self._xtts_failed:
            ref = ref or self.pick_reference()
            if ref and self._try_xtts():
                try:
                    self._xtts.tts_to_file(
                        text=text, speaker_wav=str(ref),
                        language=self.language,
                        file_path=str(out_wav),
                        speed=speed)
                    if out_wav.exists() and out_wav.stat().st_size > 0:
                        return out_wav
                except Exception as e:
                    log.warning("xtts synth failed: %s", e)
                    self._xtts_failed = True
                    heal.learn("voice", str(e), "fallback_sapi")
        if self._mode == "none" or self._sapi is None:
            self._init_sapi()
        if self._sapi is not None:
            try:
                self._sapi.setProperty("rate", rate)
                self._sapi.save_to_file(text, str(out_wav))
                self._sapi.runAndWait()
                if out_wav.exists() and out_wav.stat().st_size > 0:
                    return out_wav
            except Exception as e:
                log.warning("sapi synth failed: %s", e)
                heal.learn("voice", str(e), "silence_fallback")
        try:
            self._silence(out_wav)
            return out_wav
        except Exception:
            return None

    def _silence(self, out_wav: Path, seconds: float = 1.0) -> None:
        sr = 22050
        n = int(sr * seconds)
        with wave.open(str(out_wav), "w") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(sr)
            w.writeframes(b"\x00\x00" * n)

    @property
    def mode(self) -> str:
        return self._mode


_engine: Optional[VoiceEngine] = None


def get_voice(language: str = "ru", cfg: Optional[dict] = None) -> VoiceEngine:
    global _engine
    if _engine is None:
        _engine = VoiceEngine(language=language, cfg=cfg or {})
    elif cfg is not None:
        _engine.cfg = cfg or {}
    return _engine
