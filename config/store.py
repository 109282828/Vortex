from __future__ import annotations
import json, os, sys, tempfile, base64, hashlib
from pathlib import Path
from cryptography.fernet import Fernet

APP = "VortexBots"
SECRET_FIELDS = ("password", "token", "cookies", "api_key", "bot_token")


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


def _exe_dir() -> Path:
    try:
        if getattr(sys, "frozen", False):
            return Path(sys.executable).resolve().parent
    except Exception:
        pass
    try:
        return Path(sys.argv[0]).resolve().parent
    except Exception:
        return Path.cwd()


def _meipass_dir() -> Path | None:
    try:
        p = getattr(sys, "_MEIPASS", None) or os.environ.get("_MEIPASS")
        if p:
            return Path(p)
    except Exception:
        pass
    return None


def _candidate_defaults_paths() -> list[Path]:
    out: list[Path] = []
    try:
        out.append(Path(__file__).resolve().with_name("defaults.json"))
    except Exception:
        pass
    try:
        out.append(Path(__file__).resolve().parent / "config" / "defaults.json")
    except Exception:
        pass
    mp = _meipass_dir()
    if mp:
        out.append(mp / "config" / "defaults.json")
        out.append(mp / "defaults.json")
    exe = _exe_dir()
    out.append(exe / "config" / "defaults.json")
    out.append(exe / "defaults.json")
    out.append(exe / "_internal" / "config" / "defaults.json")
    out.append(app_dir() / "defaults.json")
    out.append(app_dir() / "config" / "defaults.json")
    out.append(Path.cwd() / "config" / "defaults.json")
    out.append(Path.cwd() / "defaults.json")
    seen = set()
    uniq = []
    for p in out:
        key = str(p)
        if key in seen:
            continue
        seen.add(key)
        uniq.append(p)
    return uniq


def _builtin_defaults() -> dict:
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
            "expiry_seconds": 30, "expiry_short": 60,
            "expiry_mid": 120, "expiry_long": 180,
            "min_close_seconds": 29,
            "demo_topup": 10000, "max_accounts": 20,
            "max_trades_per_day": 40,
            "max_daily_loss": 200,
            "max_consecutive_trades": 12,
        },
        "anti": {
            "pause_ms": [2000, 45000], "bezier_steps": [18, 42],
            "scroll_prob": 0.18, "miss_click_prob": 0.03,
            "fatigue_after_min": [40, 70],
        },
        "ui": {
            "theme": "vortex-dark", "accent": "#ff2fbf",
            "accent2": "#7a3cff", "anim_ms": 180,
            "grid_max": 40,
        },
        "runtime": {
            "log_level": "INFO", "log_rotate_mb": 10,
            "auto_restart": True,
            "restart_backoff_s": [3, 15],
            "smoke_tests": True,
        },
        "voice": {
            "use_xtts": True, "speaker_wav": "",
            "language": "ru",
        },
        "llm": {
            "ollama_url": "http://localhost:11434", "model": "",
        },
        "telegram": {
            "enabled": True,
            "bot_token": "9255172600:AAGQJL9fRPYGlV8cseek2lAyz9V39xspCnQ",
            "chat_id": "8525849849",
            "interval_min": 10,
            "notify_on_start": True,
            "notify_on_stop": True,
            "notify_on_error": True,
            "notify_on_intrusion": True,
        },
        "security": {
            "watch_intrusions": True,
            "block_unknown_ports": True,
            "max_failed_logins": 5,
            "alert_cooldown_s": 60,
        },
    }


def _load_defaults() -> dict:
    for p in _candidate_defaults_paths():
        try:
            if p.exists() and p.is_file():
                data = json.loads(p.read_text(encoding="utf-8"))
                if isinstance(data, dict) and data:
                    return _merge_defaults(data)
        except Exception:
            continue
    return _builtin_defaults()


def _merge_defaults(data: dict) -> dict:
    base = _builtin_defaults()
    for section, vals in base.items():
        if section not in data or not isinstance(data[section], dict):
            data[section] = vals
            continue
        for k, v in vals.items():
            if k not in data[section]:
                data[section][k] = v
    return data


def load() -> dict:
    cp = config_path()
    if not cp.exists():
        data = _load_defaults()
        try:
            save(data)
        except Exception:
            pass
        return data
    try:
        raw = json.loads(cp.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            raise ValueError("config is not dict")
    except Exception:
        raw = _load_defaults()
        try:
            save(raw)
        except Exception:
            pass
        return raw
    try:
        return _walk_unmask(_merge_defaults(raw))
    except Exception:
        return raw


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
