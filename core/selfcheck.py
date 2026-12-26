from __future__ import annotations
import os, shutil
from pathlib import Path
from core.logger import get_logger
from core.recovery import heal
from core.memory import get_memory

log = get_logger("vortex.selfcheck")


def selfcheck(cfg: dict) -> dict:
    result = {
        "python": True,
        "ffmpeg": False,
        "browsers": {},
        "ollama": False,
        "xtts": False,
        "memory": False,
        "humanizer": False,
        "mind": False,
        "fixes": [],
    }

    try:
        import imageio_ffmpeg
        exe = imageio_ffmpeg.get_ffmpeg_exe()
        if exe and Path(exe).exists():
            os.environ["IMAGEIO_FFMPEG_EXE"] = exe
            result["ffmpeg"] = True
    except Exception as e:
        log.warning("ffmpeg: %s", e)
        if shutil.which("ffmpeg"):
            result["ffmpeg"] = True
        else:
            heal.learn("selfcheck", "no_ffmpeg",
                       "install imageio-ffmpeg")
            result["fixes"].append("ffmpeg missing")

    try:
        base = Path(os.environ.get(
            "LOCALAPPDATA", str(Path.home()))) / "ms-playwright"
        if base.exists():
            for d in base.iterdir():
                low = d.name.lower()
                if "chromium" in low:
                    result["browsers"]["chromium"] = True
                elif "firefox" in low:
                    result["browsers"]["firefox"] = True
                elif "webkit" in low:
                    result["browsers"]["webkit"] = True
    except Exception as e:
        log.warning("browsers: %s", e)

    try:
        import requests
        r = requests.get("http://localhost:11434/api/tags",
                         timeout=2)
        if r.status_code == 200:
            models = [m.get("name")
                      for m in (r.json().get("models") or [])
                      if m.get("name")]
            if models:
                result["ollama"] = True
    except Exception as e:
        log.info("ollama not reachable: %s", e)

    try:
        import torch  # noqa
        from TTS.api import TTS  # noqa
        result["xtts"] = True
    except Exception:
        result["xtts"] = False

    try:
        mem = get_memory()
        mem.kv_set("selfcheck.ts", 1)
        v = mem.kv_get("selfcheck.ts")
        result["memory"] = bool(v)
    except Exception as e:
        log.warning("memory: %s", e)
        result["fixes"].append("memory broken")

    try:
        from core.humanizer import humanizer  # noqa
        result["humanizer"] = True
    except Exception as e:
        log.warning("humanizer: %s", e)

    try:
        from core.mind import mind  # noqa
        result["mind"] = True
    except Exception as e:
        log.warning("mind: %s", e)

    log.info("selfcheck: %s", result)
    return result
