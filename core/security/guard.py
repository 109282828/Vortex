from __future__ import annotations
import json, os, re, shutil, socket, threading, time
from pathlib import Path
from typing import Optional
from core.logger import get_logger, LOG_FILE
from config.store import app_dir

log = get_logger("vortex.security")

_SECRET_LINE = re.compile(
    r"(code|код|otp|password|пароль|token|api[_-]?key)\s*[:=]\s*\S+",
    re.I)


class SecurityGuard:
    """Фильтр кодов в логах, бэкапы, подтверждения, защита от
    несанкционированных подключений и взлома."""

    def __init__(self):
        self.data_dir = app_dir() / "data"
        self.backups = self.data_dir / "backups"
        self._lock = threading.RLock()
        self._last_scan = 0.0
        self._failed_logins: dict[str, list[float]] = {}
        self._known_ports = set()
        self._alert_cooldown = 60.0
        self._monitor_thread: Optional[threading.Thread] = None
        self._stop = threading.Event()
        self._scan_interval = 15.0

    # ---------- фильтр кодов в логах ----------

    def sanitize_log_file(self) -> int:
        try:
            if not LOG_FILE.exists():
                return 0
            lines = LOG_FILE.read_text("utf-8", errors="ignore").splitlines()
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
                log.info("security: masked %d lines in log", changed)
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
                    dst = self.backups / f"{src.stem}{suffix}_{stamp}{src.suffix}"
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
            files = sorted(self.backups.iterdir(),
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
            "вывод", "password", "пароль",
            "login", "вход", "credentials"))

    # ---------- защита: алерты ----------

    def _alert(self, kind: str, text: str) -> None:
        try:
            from core.notify.telegram import get_notifier
            n = get_notifier()
            n.alert(kind, text, cooldown_s=self._alert_cooldown)
        except Exception as e:
            log.warning("alert: %s", e)

    # ---------- мониторинг портов/подключений ----------

    def _scan_connections(self) -> list[dict]:
        """Возвращает список подозрительных входящих подключений к
        процессу по локальным портам."""
        out: list[dict] = []
        try:
            import psutil
        except Exception:
            return out
        try:
            try:
                proc = psutil.Process(os.getpid())
            except Exception:
                return out
            conns = proc.net_connections(kind="inet")
            for c in conns:
                if c.status == "LISTEN":
                    try:
                        self._known_ports.add(int(c.laddr.port))
                    except Exception:
                        pass
                    continue
                try:
                    raddr = c.raddr
                    lport = c.laddr.port if c.laddr else 0
                    rport = raddr.port if raddr else 0
                    rip = raddr.ip if raddr else ""
                except Exception:
                    continue
                if not rip or rip in ("127.0.0.1", "::1", ""):
                    continue
                out.append({"lport": int(lport), "rip": str(rip),
                            "rport": int(rport), "status": str(c.status)})
        except Exception as e:
            log.debug("scan_connections: %s", e)
        return out

    def _scan_listeners(self) -> list[int]:
        ports: list[int] = []
        try:
            import psutil
            proc = psutil.Process(os.getpid())
            for c in proc.net_connections(kind="inet"):
                if c.status == "LISTEN" and c.laddr:
                    ports.append(int(c.laddr.port))
        except Exception:
            pass
        return ports

    def check_intrusions(self) -> None:
        """Проверка подозрительных подключений. Вызывать периодически."""
        try:
            bad = self._scan_connections()
            if bad:
                sample = ", ".join(
                    f"{c['rip']}:{c['rport']}->{c['lport']}"
                    for c in bad[:5])
                log.warning("security: unexpected inbound: %s", sample)
                self._alert(
                    "intrusion",
                    f"Подозрительные входящие подключения:\n{sample}\n"
                    f"Всего: {len(bad)}")
            listeners = self._scan_listeners()
            unknown = [p for p in listeners if p not in self._known_ports]
            if unknown and len(listeners) > 2:
                log.warning("security: unexpected listeners: %s", unknown)
                self._alert(
                    "ports",
                    f"Открыты новые порты: {unknown}")
        except Exception as e:
            log.debug("check_intrusions: %s", e)

    def start_monitor(self, interval_s: float = 15.0) -> None:
        if self._monitor_thread and self._monitor_thread.is_alive():
            return
        self._scan_interval = max(5.0, float(interval_s))
        self._stop.clear()
        self._monitor_thread = threading.Thread(
            target=self._monitor_loop, daemon=True)
        self._monitor_thread.start()
        log.info("security: monitor started (%.0fs)", self._scan_interval)

    def stop_monitor(self) -> None:
        self._stop.set()

    def _monitor_loop(self) -> None:
        while not self._stop.is_set():
            try:
                self.check_intrusions()
            except Exception as e:
                log.debug("monitor loop: %s", e)
            self._stop.wait(self._scan_interval)

    # ---------- лимит неудачных входов ----------

    def register_failed_login(self, source: str, max_attempts: int = 5) -> bool:
        now = time.time()
        with self._lock:
            arr = self._failed_logins.setdefault(source, [])
            arr.append(now)
            arr[:] = [t for t in arr if now - t < 600]
            if len(arr) >= max_attempts:
                self._alert(
                    "failed_login",
                    f"Попытки входа ({source}): {len(arr)} за 10 мин. "
                    f"Заблокировано.")
                return True
        return False

    def is_blocked(self, source: str) -> bool:
        now = time.time()
        with self._lock:
            arr = self._failed_logins.get(source, [])
            arr[:] = [t for t in arr if now - t < 600]
            return len(arr) >= 5

    # ---------- проверка целостности критичных файлов ----------

    def check_integrity(self) -> None:
        try:
            from config.store import config_path
            cp = config_path()
            if not cp.exists():
                return
            st = cp.stat()
            if st.st_size == 0:
                self._alert("integrity",
                            "config.json пуст — возможна порча.")
        except Exception:
            pass


guard = SecurityGuard()
