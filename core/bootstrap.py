from __future__ import annotations
import json, os, shutil, time
from pathlib import Path
from typing import Optional
from core.logger import get_logger

log = get_logger("vortex.bootstrap")

APP_DIR = Path(os.environ.get("APPDATA", str(Path.home()))) / "VortexBots"
try:
    APP_DIR.mkdir(parents=True, exist_ok=True)
except Exception:
    APP_DIR = Path(os.environ.get("TEMP", str(Path.home()))) / "VortexBots"
    APP_DIR.mkdir(parents=True, exist_ok=True)

MARKER = APP_DIR / "bootstrap.json"


def _load_marker() -> dict:
    if MARKER.exists():
        try:
            return json.loads(MARKER.read_text("utf-8"))
        except Exception:
            pass
    return {}


def _save_marker(data: dict) -> None:
    try:
        APP_DIR.mkdir(parents=True, exist_ok=True)
        tmp = MARKER.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), "utf-8")
        tmp.replace(MARKER)
    except Exception as e:
        log.warning("save marker: %s", e)


def _which(name: str) -> Optional[str]:
    return shutil.which(name)


def ensure_python_deps() -> bool:
    need = ["playwright", "moviepy", "PIL", "psutil", "cryptography",
            "requests", "imageio_ffmpeg", "yt_dlp", "pyttsx3", "PyQt6", "zoneinfo"]
    missing = []
    for mod in need:
        try:
            __import__(mod)
        except Exception:
            missing.append(mod)
    if missing:
        log.warning("bootstrap: missing modules: %s", missing)
        return False
    log.info("bootstrap: all python deps present")
    return True


def ensure_playwright_browsers() -> dict:
    result = {"chromium": False, "firefox": False, "webkit": False}
    try:
        from playwright.sync_api import sync_playwright  # noqa
    except Exception as e:
        log.warning("playwright not importable: %s", e)
        return result
    try:
        base_env = os.environ.get("PLAYWRIGHT_BROWSERS_PATH")
        base = Path(base_env) if base_env else (
            Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "ms-playwright")
        if base.exists():
            for d in base.iterdir():
                low = d.name.lower()
                if "chromium" in low:
                    result["chromium"] = True
                elif "firefox" in low:
                    result["firefox"] = True
                elif "webkit" in low:
                    result["webkit"] = True
    except Exception as e:
        log.warning("browsers check: %s", e)
    log.info("bootstrap: browsers present: %s", result)
    return result


def ensure_ffmpeg() -> bool:
    try:
        import imageio_ffmpeg
        exe = imageio_ffmpeg.get_ffmpeg_exe()
        if exe and Path(exe).exists():
            os.environ["IMAGEIO_FFMPEG_EXE"] = exe
            log.info("bootstrap: ffmpeg ok: %s", exe)
            return True
    except Exception as e:
        log.warning("imageio-ffmpeg: %s", e)
    if _which("ffmpeg"):
        log.info("bootstrap: ffmpeg in PATH")
        return True
    log.warning("bootstrap: ffmpeg NOT found")
    return False


def ensure_xtts(cfg: Optional[dict] = None) -> bool:
    cfg = cfg or {}
    if not cfg.get("use_xtts", True):
        log.info("bootstrap: xtts disabled by config")
        return False
    try:
        import torch  # noqa
        from TTS.api import TTS  # noqa
        log.info("bootstrap: xtts available")
        return True
    except Exception:
        log.info("bootstrap: xtts not installed (optional)")
        return False


def ensure_ollama(cfg: Optional[dict] = None) -> dict:
    cfg = cfg or {}
    url = (cfg.get("ollama_url") or "http://localhost:11434").rstrip("/")
    state = {"installed": False, "model": False}
    try:
        import requests
        r = requests.get(url + "/api/tags", timeout=5)
        if r.status_code == 200:
            state["installed"] = True
            models = [m.get("name") for m in (r.json().get("models") or []) if m.get("name")]
            want_model = cfg.get("model") or ""
            if want_model and want_model in models:
                state["model"] = True
            elif any(m.startswith(("llama3", "qwen", "mistral", "phi")) for m in models):
                state["model"] = True
            log.info("bootstrap: ollama installed=%s model=%s",
                     state["installed"], state["model"])
            return state
    except Exception:
        pass
    log.warning("bootstrap: ollama NOT reachable on %s", url)
    return state


def ensure_models(cfg: dict) -> dict:
    state = {"xtts": False, "ollama": {}}
    if (cfg.get("voice") or {}).get("use_xtts", True):
        state["xtts"] = ensure_xtts(cfg.get("voice") or {})
    state["ollama"] = ensure_ollama(cfg.get("llm") or {})
    return state


def ensure_all(cfg: dict, force: bool = False) -> dict:
    marker = _load_marker()
    if marker.get("done") and not force:
        return marker
    t0 = time.time()
    state = {"started": time.time(), "done": False, "steps": {}}
    log.info("bootstrap: start (check-only mode)")
    state["steps"]["deps"] = ensure_python_deps()
    state["steps"]["browsers"] = ensure_playwright_browsers()
    state["steps"]["ffmpeg"] = ensure_ffmpeg()
    state["steps"]["models"] = ensure_models(cfg)
    state["done"] = True
    state["elapsed_s"] = round(time.time() - t0, 1)
    _save_marker(state)
    log.info("bootstrap: done in %.1fs", state["elapsed_s"])
    return state


def is_bootstrapped() -> bool:
    return bool(_load_marker().get("done"))
