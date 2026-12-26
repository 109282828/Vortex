from __future__ import annotations
import logging, logging.handlers, os
from pathlib import Path
from config.store import app_dir

LOG_DIR = app_dir() / "logs"
LOG_DIR.mkdir(parents=True, exist_ok=True)
LOG_FILE = LOG_DIR / "vortex.log"

_FMT = "%(asctime)s | %(levelname)-7s | %(name)-18s | %(message)s"

def get_logger(name: str = "vortex") -> logging.Logger:
    logger = logging.getLogger(name)
    if logger.handlers:
        return logger
    logger.setLevel(logging.INFO)
    fh = logging.handlers.RotatingFileHandler(
        LOG_FILE, maxBytes=10 * 1024 * 1024, backupCount=5, encoding="utf-8")
    fh.setFormatter(logging.Formatter(_FMT))
    sh = logging.StreamHandler()
    sh.setFormatter(logging.Formatter(_FMT))
    logger.addHandler(fh)
    logger.addHandler(sh)
    logger.propagate = False
    return logger

def set_level(level: str) -> None:
    lvl = getattr(logging, level.upper(), logging.INFO)
    logging.getLogger("vortex").setLevel(lvl)
    for h in logging.getLogger("vortex").handlers:
        h.setLevel(lvl)

def tail(lines: int = 200) -> str:
    if not LOG_FILE.exists():
        return ""
    with LOG_FILE.open("r", encoding="utf-8", errors="ignore") as f:
        buf = f.readlines()[-lines:]
    return "".join(buf)
