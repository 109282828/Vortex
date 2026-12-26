from __future__ import annotations
import logging, logging.handlers, os
from pathlib import Path
from config.store import app_dir

try:
    LOG_DIR = app_dir() / "logs"
    LOG_DIR.mkdir(parents=True, exist_ok=True)
except Exception:
    LOG_DIR = Path(os.environ.get(
        "TEMP", str(Path.home()))) / "VortexBots" / "logs"
    LOG_DIR.mkdir(parents=True, exist_ok=True)

LOG_FILE = LOG_DIR / "vortex.log"

_FMT = "%(asctime)s | %(levelname)-7s | %(name)-18s | %(message)s"


def _build_handlers():
    handlers = []
    try:
        fh = logging.handlers.RotatingFileHandler(
            LOG_FILE, maxBytes=10 * 1024 * 1024,
            backupCount=5, encoding="utf-8")
        fh.setFormatter(logging.Formatter(_FMT))
        handlers.append(fh)
    except Exception:
        pass
    try:
        sh = logging.StreamHandler()
        sh.setFormatter(logging.Formatter(_FMT))
        handlers.append(sh)
    except Exception:
        pass
    return handlers


def get_logger(name: str = "vortex") -> logging.Logger:
    root = logging.getLogger("vortex")
    if not root.handlers:
        root.setLevel(logging.INFO)
        for h in _build_handlers():
            root.addHandler(h)
        root.propagate = False
    logger = logging.getLogger(name)
    logger.setLevel(logging.NOTSET)
    logger.parent = root
    logger.propagate = True
    return logger


def set_level(level: str) -> None:
    lvl = getattr(logging, level.upper(), logging.INFO)
    root = logging.getLogger("vortex")
    root.setLevel(lvl)
    for h in root.handlers:
        h.setLevel(lvl)


def tail(lines: int = 200) -> str:
    if not LOG_FILE.exists():
        return ""
    with LOG_FILE.open("r", encoding="utf-8",
                       errors="ignore") as f:
        buf = f.readlines()[-lines:]
    return "".join(buf)
