from __future__ import annotations
import json, os, tempfile, base64, hashlib
from pathlib import Path
from cryptography.fernet import Fernet

APP = "VortexBots"
SECRET_FIELDS = ("password", "token", "cookies", "api_key")

def app_dir() -> Path:
    base = os.environ.get("APPDATA") or str(Path.home())
    p = Path(base) / APP
    p.mkdir(parents=True, exist_ok=True)
    return p

def config_path() -> Path:
    return app_dir() / "config.json"

def key_path() -> Path:
    return app_dir() / "key.bin"

def _get_fernet() -> Fernet:
    kp = key_path()
    if not kp.exists():
        key = base64.urlsafe_b64encode(os.urandom(32))
        kp.write_bytes(key)
        try:
            os.chmod(kp, 0o600)
        except OSError:
            pass
    return Fernet(kp.read_bytes())

def _encrypt_str(s: str) -> str:
    return _get_fernet().encrypt(s.encode("utf-8")).decode("ascii")

def _decrypt_str(s: str) -> str:
    return _get_fernet().decrypt(s.encode("ascii")).decode("utf-8")

def _walk_mask(obj):
    if isinstance(obj, dict):
        return {k: (_encrypt_str(v) if k in SECRET_FIELDS and
                    isinstance(v, str) and v else v)
                for k, v in obj.items()}
    if isinstance(obj, list):
        return [_walk_mask(x) for x in obj]
    return obj

def _walk_unmask(obj):
    if isinstance(obj, dict):
        return {k: (_decrypt_str(v) if k in SECRET_FIELDS and
                    isinstance(v, str) and v else v)
                for k, v in obj.items()}
    if isinstance(obj, list):
        return [_walk_unmask(x) for x in obj]
    return obj

def _default_config() -> dict:
    """Ищем defaults.json рядом с exe/модулем или в _MEIPASS.
    Если нигде нет — возвращаем встроенный fallback."""
    candidates = []
    try:
        candidates.append(Path(__file__).with_name("defaults.json"))
    except Exception:
        pass
    try:
        meipass = os.environ.get("_MEIPASS")
        if meipass:
            candidates.append(Path(meipass) / "config" / "defaults.json")
    except Exception:
        pass
    try:
        candidates.append(Path.cwd() / "config" / "defaults.json")
    except Exception:
        pass
    for p in candidates:
        try:
            if p.exists():
                return json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            continue
    return {
        "tiktok": {
            "max_accounts": 20, "warmup_hours": 24,
            "sleep_start_msk": "23:00", "sleep_end_msk": "03:00",
            "active_hours": 20,
            "blocks": [
                {"type": "search", "hours": 6},
                {"type": "recs", "hours": 6},
                {"type": "mixed", "hours": 6}],
            "rest_minutes": [10, 20],
            "session_minutes": [50, 70],
            "posts_per_day": [4, 5],
            "topics": ["lifestyle", "money", "fitness"],
        },
        "trading": {
            "site": "https://bdclick.app/smart/DVW5JY",
            "pair": "USD/JPY OTC", "trade_pct": 0.25,
            "expiry_seconds": 30, "min_close_seconds": 29,
            "demo_topup": 10000, "max_accounts": 20,
        },
        "anti": {
            "pause_ms": [2000, 45000], "bezier_steps": [18, 42],
            "scroll_prob": 0.18, "miss_click_prob": 0.03,
            "fatigue_after_min": [40, 70],
        },
        "ui": {
            "theme": "vortex-dark", "accent": "#ff2fbf",
            "accent2": "#7a3cff", "anim_ms": 180, "grid_max": 40,
        },
        "runtime": {
            "log_level": "INFO", "log_rotate_mb": 10,
            "auto_restart": True, "restart_backoff_s": [3, 15],
            "smoke_tests": True,
        },
        "voice": {
            "use_xtts": True, "speaker_wav": "", "language": "ru",
        },
        "llm": {
            "ollama_url": "http://localhost:11434", "model": "",
        },
    }

def load() -> dict:
    cp = config_path()
    if not cp.exists():
        data = _default_config()
        save(data)
        return data
    try:
        raw = json.loads(cp.read_text(encoding="utf-8"))
    except Exception:
        raw = _default_config()
        save(raw)
        return raw
    return _walk_unmask(raw)

def save(data: dict) -> None:
    cp = config_path()
    masked = _walk_mask(data)
    payload = json.dumps(masked, indent=2, ensure_ascii=False)
    tmp = tempfile.NamedTemporaryFile("w", dir=str(app_dir()),
                                      delete=False, encoding="utf-8")
    try:
        tmp.write(payload)
        tmp.flush()
        os.fsync(tmp.fileno())
        tmp.close()
        os.replace(tmp.name, cp)
    finally:
        if os.path.exists(tmp.name):
            os.unlink(tmp.name)

def fingerprint(seed: str) -> dict:
    h = hashlib.sha256(seed.encode()).digest()
    return {
        "seed": seed,
        "mac": ":".join(f"{(b % 250) + 1:02x}" for b in h[:6]),
        "device_name": f"DESKTOP-{h[6:10].hex().upper()}",
        "hardware_concurrency": 2 + (h[10] % 14),
        "device_memory": 2 * (1 + (h[11] % 5)),
    }
