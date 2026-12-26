from __future__ import annotations
import json, re, shutil, time
from pathlib import Path
from typing import Optional
from core.logger import get_logger, LOG_FILE
from config.store import app_dir

log = get_logger("vortex.security")

_SECRET_LINE = re.compile(
    r"(code|код|otp|password|пароль|token|api[_-]?key)\s*[:=]\s*\S+",
    re.I)


class SecurityGuard:
    """Фильтр кодов в логах, бэкапы, подтверждения."""

    def __init__(self):
        self.data_dir = app_dir() / "data"
        self.backups = self.data_dir / "backups"

    # ---------- фильтр кодов в логах ----------

    def sanitize_log_file(self) -> int:
        """Проходит по текущему логу и маскирует всё, что
        похоже на код/пароль/токен. Возвращает число строк."""
        try:
            if not LOG_FILE.exists():
                return 0
            lines = LOG_FILE.read_text(
                "utf-8", errors="ignore").splitlines()
            changed = 0
            out = []
            for line in lines:
                new = _SECRET_LINE.sub(
                    lambda m: m.group(1) + ": ***", line)
                if new != line:
                    changed += 1
                out.append(new)
            if changed:
                tmp = LOG_FILE.with_suffix(".tmp")
                tmp.write_text("\n".join(out) + "\n", "utf-8")
                tmp.replace(LOG_FILE)
            if changed:
                log.info("security: masked %d lines in log",
                         changed)
            return changed
        except Exception as e:
            log.warning("sanitize_log_file: %s", e)
            return 0

    # ---------- бэкапы ----------

    def backup(self, tag: str = "") -> Optional[Path]:
        try:
            self.backups.mkdir(parents=True, exist_ok=True)
            stamp = time.strftime("%Y%m%d_%H%M%S")
            suffix = f"_{tag}" if tag else ""
            targets = [
                app_dir() / "config.json",
                self.data_dir / "memory.sqlite",
                self.data_dir / "tiktok_accounts.json",
                self.data_dir / "trading_accounts.json",
                self.data_dir / "selectors.json",
            ]
            made = []
            for src in targets:
                if src.exists():
                    dst = self.backups / \
                        f"{src.stem}{suffix}_{stamp}{src.suffix}"
                    try:
                        shutil.copyfile(src, dst)
                        made.append(dst)
                    except Exception:
                        continue
            if made:
                log.info("security: backup %d files", len(made))
                self._prune(keep=20)
                return made[0]
        except Exception as e:
            log.warning("backup: %s", e)
        return None

    def _prune(self, keep: int = 20) -> None:
        try:
            if not self.backups.exists():
                return
            files = sorted(
                self.backups.iterdir(),
                key=lambda p: p.stat().st_mtime, reverse=True)
            for p in files[keep:]:
                try:
                    p.unlink()
                except Exception:
                    pass
        except Exception:
            pass

    # ---------- подтверждение опасных действий ----------

    def is_dangerous(self, action: str) -> bool:
        a = (action or "").lower()
        return any(k in a for k in (
            "real", "реал", "delete", "удал",
            "stop_all", "shutdown", "withdraw",
            "вывод", "password", "пароль"))


guard = SecurityGuard()
