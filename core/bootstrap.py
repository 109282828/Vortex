from __future__ import annotations
import json, os, shutil, subprocess, sys, time
from pathlib import Path
from typing import Optional
from core.logger import get_logger

log = get_logger("vortex.bootstrap")

APP_DIR = Path(os.environ.get("APPDATA", str(Path.home()))) / "VortexBots"
MARKER = APP_DIR / "bootstrap.json"

def _load_marker() -> dict:
    if MARKER.exists():
        try:
            return json.loads(MARKER.read_text("utf-8"))
        except Exception:
            pass
    return {}

def _save_marker(data: dict) -> None:
    APP_DIR.mkdir(parents=True, exist_ok=True)
    tmp = MARKER.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), "utf-8")
    tmp.replace(MARKER)

def _run(cmd: list[str], timeout: int = 600) -> tuple[int, str]:
    try:
        p = subprocess.run(cmd, capture_output=True, text=True,
                           timeout=timeout, encoding="utf-8",
                           errors="ignore")
        return p.returncode, (p.stdout or "") + (p.stderr or "")
    except subprocess.TimeoutExpired:
        return 124, "timeout"
    except Exception as e:
        return 1, str(e)

def _which(name: str) -> Optional[str]:
    return shutil.which(name)

def ensure_python_deps() -> bool:
    """Проверяет базовые пакеты; если чего-то нет — пробует pip."""
    need = ["playwright", "moviepy", "PIL", "psutil", "cryptography"]
    missing = []
    for mod in need:
        try:
            __import__(mod if mod != "PIL" else "PIL")
        except Exception:
            missing.append({"PIL": "Pillow"}.get(mod, mod))
    if not missing:
        return True
    log.warning("missing deps: %s", missing)
    for pkg in missing:
        rc, out = _run([sys.executable, "-m", "pip", "install", pkg],
                       timeout=300)
        log.info("pip install %s rc=%d", pkg, rc)
    return True

def ensure_playwright_browsers() -> dict:
    """Ставит chromium, firefox, webkit через playwright install."""
    result = {"chromium": False, "firefox": False, "webkit": False}
    try:
        from playwright.sync_api import sync_playwright
    except Exception as e:
        log.warning("playwright not importable: %s", e)
        return result
    rc, out = _run([sys.executable, "-m", "playwright", "install",
                    "chromium", "firefox", "webkit"], timeout=900)
    log.info("playwright install rc=%d", rc)
    if rc == 0:
        result = {"chromium": True, "firefox": True, "webkit": True}
    return result

def ensure_ffmpeg() -> bool:
    """ffmpeg через imageio-ffmpeg (без системной установки)."""
    try:
        import imageio_ffmpeg
        exe = imageio_ffmpeg.get_ffmpeg_exe()
        if exe and Path(exe).exists():
            os.environ["IMAGEIO_FFMPEG_EXE"] = exe
            log.info("ffmpeg: %s", exe)
            return True
    except Exception as e:
        log.warning("imageio-ffmpeg: %s", e)
    if _which("ffmpeg"):
        return True
    rc, out = _run([sys.executable, "-m", "pip", "install",
                    "imageio-ffmpeg"], timeout=180)
    log.info("pip imageio-ffmpeg rc=%d", rc)
    return rc == 0

def ensure_models(cfg: dict) -> dict:
    """Опционально: голос XTTS и локальная LLM, если заданы в конфиге."""
    state = {"xtts": False, "ollama": False}
    # XTTS — только если есть torch/TTS; не тянем гигабайты без нужды
    if cfg.get("voice", {}).get("use_xtts"):
        try:
            import torch  # noqa
            import TTS  # noqa
            state["xtts"] = True
        except Exception:
            log.info("xtts not installed, skip auto-install")
    # Ollama — если задан адрес и он отвечает
    url = cfg.get("llm", {}).get("ollama_url")
    if url:
        try:
            import requests
            r = requests.get(url.rstrip("/") + "/api/tags", timeout=5)
            state["ollama"] = r.status_code == 200
        except Exception:
            state["ollama"] = False
    return state

def ensure_all(cfg: dict, force: bool = False) -> dict:
    """Полный bootstrap. Возвращает состояние установки."""
    marker = _load_marker()
    if marker.get("done") and not force:
        log.info("bootstrap already done")
        return marker

    t0 = time.time()
    state = {"started": time.time(), "done": False, "steps": {}}
    log.info("bootstrap: start")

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
