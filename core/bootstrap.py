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
    need = ["playwright", "moviepy", "PIL", "psutil", "cryptography"]
    missing = []
    for mod in need:
        try:
            __import__(mod if mod != "PIL" else "PIL")
        except Exception:
            missing.append({"PIL": "Pillow"}.get(mod, mod))
    if not missing:
        return True
    for pkg in missing:
        rc, _ = _run([sys.executable, "-m", "pip", "install", pkg], timeout=300)
        log.info("pip install %s rc=%d", pkg, rc)
    return True


def ensure_playwright_browsers() -> dict:
    result = {"chromium": False, "firefox": False, "webkit": False}
    try:
        from playwright.sync_api import sync_playwright  # noqa
    except Exception as e:
        log.warning("playwright not importable: %s", e)
        return result
    rc, _ = _run([sys.executable, "-m", "playwright", "install",
                  "chromium", "firefox", "webkit"], timeout=900)
    log.info("playwright install rc=%d", rc)
    if rc == 0:
        result = {"chromium": True, "firefox": True, "webkit": True}
    return result


def ensure_ffmpeg() -> bool:
    try:
        import imageio_ffmpeg
        exe = imageio_ffmpeg.get_ffmpeg_exe()
        if exe and Path(exe).exists():
            os.environ["IMAGEIO_FFMPEG_EXE"] = exe
            return True
    except Exception as e:
        log.warning("imageio-ffmpeg: %s", e)
    if _which("ffmpeg"):
        return True
    rc, _ = _run([sys.executable, "-m", "pip", "install", "imageio-ffmpeg"], timeout=180)
    return rc == 0


def ensure_xtts() -> bool:
    try:
        import torch  # noqa
        from TTS.api import TTS  # noqa
        return True
    except Exception:
        pass
    log.info("installing XTTS (TTS)…")
    rc, out = _run([sys.executable, "-m", "pip", "install",
                    "TTS==0.22.0", "torch"], timeout=1800)
    log.info("pip TTS rc=%d", rc)
    if rc != 0:
        log.warning("TTS install failed: %s", out[-200:])
        return False
    try:
        from TTS.api import TTS  # noqa
        return True
    except Exception:
        return False


def ensure_ollama() -> dict:
    state = {"installed": False, "model": False}
    try:
        import requests
        r = requests.get("http://localhost:11434/api/tags", timeout=2)
        if r.status_code == 200:
            state["installed"] = True
            models = [m.get("name") for m in (r.json().get("models") or [])]
            if any(m.startswith("llama3") or m.startswith("qwen") or
                   m.startswith("mistral") or m.startswith("phi")
                   for m in models):
                state["model"] = True
            return state
    except Exception:
        pass
    if not _which("ollama"):
        log.info("Ollama не найдена — ставлю через winget…")
        _run(["winget", "install", "-e", "--id", "Ollama.Ollama",
              "--accept-package-agreements",
              "--accept-source-agreements"], timeout=600)
    for _ in range(30):
        try:
            import requests
            r = requests.get("http://localhost:11434/api/tags", timeout=2)
            if r.status_code == 200:
                state["installed"] = True
                break
        except Exception:
            pass
        time.sleep(2)
    if state["installed"] and not state["model"]:
        log.info("скачиваю модель llama3.1 через ollama…")
        try:
            subprocess.Popen(
                ["ollama", "run", "llama3.1"],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except Exception as e:
            log.warning("ollama run failed: %s", e)
        for _ in range(60):
            time.sleep(5)
            try:
                import requests
                r = requests.get("http://localhost:11434/api/tags", timeout=2)
                if r.status_code == 200:
                    models = [m.get("name") for m in (r.json().get("models") or [])]
                    if any(m.startswith("llama3") for m in models):
                        state["model"] = True
                        break
            except Exception:
                pass
    return state


def ensure_models(cfg: dict) -> dict:
    state = {"xtts": False, "ollama": {}}
    if cfg.get("voice", {}).get("use_xtts", True):
        state["xtts"] = ensure_xtts()
    state["ollama"] = ensure_ollama()
    return state


def ensure_all(cfg: dict, force: bool = False) -> dict:
    marker = _load_marker()
    if marker.get("done") and not force:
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
