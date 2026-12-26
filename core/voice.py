from __future__ import annotations
import os, random, shutil, subprocess, time
from pathlib import Path
from typing import Optional
from core.logger import get_logger
from core.recovery import heal

log = get_logger("vortex.voice")

# опциональный XTTS: если установлен — используем клонированный голос
XTTS_AVAILABLE = False
try:
    import torch  # noqa
    from TTS.api import TTS  # type: ignore
    XTTS_AVAILABLE = True
except Exception:
    XTTS_AVAILABLE = False

VOICE_DIR = Path(os.environ.get("APPDATA", str(Path.home()))) / "VortexBots" / "voices"
VOICE_DIR.mkdir(parents=True, exist_ok=True)

class VoiceEngine:
    """Озвучка: XTTS (клон) → pyttsx3 (системный) → фолбэк-тишина."""
    def __init__(self, speaker_wav: Optional[str] = None,
                 language: str = "ru"):
        self.speaker_wav = speaker_wav
        self.language = language
        self._xtts = None
        self._sapi = None
        self._mode = "none"
        self._init()

    def _init(self) -> None:
        if XTTS_AVAILABLE and self.speaker_wav and Path(self.speaker_wav).exists():
            try:
                from TTS.api import TTS  # type: ignore
                self._xtts = TTS(model_name=
                    "tts_models/multilingual/multi-dataset/xtts_v2",
                    progress_bar=False, gpu=False)
                self._mode = "xtts"
                log.info("voice mode: xtts (clone from %s)", self.speaker_wav)
                return
            except Exception as e:
                log.warning("xtts init failed: %s", e)
        try:
            import pyttsx3
            self._sapi = pyttsx3.init()
            self._mode = "sapi"
            log.info("voice mode: sapi")
        except Exception as e:
            log.warning("sapi init failed: %s", e)
            self._mode = "none"

    def synth(self, text: str, out_wav: Path, rate: int = 175,
              speed: float = 1.0) -> Optional[Path]:
        """Генерирует WAV. Возвращает путь или None."""
        out_wav.parent.mkdir(parents=True, exist_ok=True)
        if self._mode == "xtts":
            try:
                self._xtts.tts_to_file(
                    text=text, speaker_wav=self.speaker_wav,
                    language=self.language, file_path=str(out_wav),
                    speed=speed)
                if out_wav.exists():
                    return out_wav
            except Exception as e:
                log.warning("xtts synth failed: %s", e)
                heal.learn("voice", str(e), "fallback_sapi")
        if self._mode in ("sapi", "xtts"):
            try:
                eng = self._sapi or self._init_sapi()
                if eng:
                    eng.setProperty("rate", rate)
                    eng.save_to_file(text, str(out_wav))
                    eng.runAndWait()
                    if out_wav.exists():
                        return out_wav
            except Exception as e:
                log.warning("sapi synth failed: %s", e)
                heal.learn("voice", str(e), "silence_fallback")
        # фолбэк: тишина, чтобы видео собралось
        try:
            self._silence(out_wav)
            return out_wav
        except Exception:
            return None

    def _init_sapi(self):
        try:
            import pyttsx3
            self._sapi = pyttsx3.init()
            return self._sapi
        except Exception:
            return None

    def _silence(self, out_wav: Path, seconds: float = 1.0) -> None:
        """Пустой WAV через stdlib, без внешних утилит."""
        import wave, struct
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

# глобальный движок
_engine: Optional[VoiceEngine] = None

def get_voice(speaker_wav: Optional[str] = None,
              language: str = "ru") -> VoiceEngine:
    global _engine
    if _engine is None:
        _engine = VoiceEngine(speaker_wav=speaker_wav, language=language)
    return _engine
