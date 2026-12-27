from __future__ import annotations
import os, re, shutil, threading, time
from pathlib import Path
from typing import Optional
from core.logger import get_logger, LOG_FILE
from config.store import app_dir

log = get_logger("vortex.security")

_SECRET_LINE = re.compile(
    r"(code|код|otp|password|пароль|token|api[_-]?key)\s*[:=]\s*\S+",
    re.I)


class SecurityGuard:
    def __init__(self):
        self.data_dir = app_dir() / "data"
        self.backups = self.data_dir / "backups"
        self._lock = threading.RLock()
        self._failed_logins: dict[str, list[float]] = {}
        self._known_ports: set[int] = set()
        self._alert_cooldown = 60.0
        self._monitor_thread: Optional[threading.Thread] = None
        self._stop = threading.Event()
        self._scan_interval = 15.0
        self._cfg: dict = {}

    def configure(self, cfg: dict) -> None:
        sec = (cfg or {}).get("security") or {}
        self._cfg = sec
        try:
            self._alert_cooldown = float(sec.get("alert_cooldown_s", 60.0) or 60.0)
        except Exception:
            self._alert_cooldown = 60.0

    # ---------- sanitize ----------

    def sanitize_log_file(self) -> int:
        try:
            if not LOG_FILE.exists():
                return 0
            lines = LOG_FILE.read_text("utf-8", errors="ignore").splitlines()
            changed = 0
            out = []
            for line in lines:
                new = _SECRET_LINE.sub(lambda m: m.group(1) + ": ***", line)
                if new != line:
                    changed += 1
                out.append(new)
            if changed:
                tmp = LOG_FILE.with_suffix(".tmp")
                tmp.write_text("\n".join(out) + "\n", "utf-8")
                try:
                    LOG_FILE.unlink()
                except Exception:
                    pass
                tmp.replace(LOG_FILE)
                log.info("security: masked %d lines in log", changed)
            return changed
        except Exception as e:
            log.warning("sanitize_log_file: %s", e)
            return 0

    # ---------- backups ----------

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

    # ---------- dangerous ----------

    def is_dangerous(self, action: str) -> bool:
        a = (action or "").lower()
        return any(k in a for k in (
            "real", "реал", "delete", "удал",
            "stop_all", "shutdown", "withdraw",
            "вывод", "password", "пароль",
            "login", "вход", "credentials"))

    # ---------- alerts ----------

    def _alert(self, kind: str, text: str) -> None:
        try:
            from core.notify.telegram import get_notifier
            n = get_notifier()
            n.alert(kind, text, cooldown_s=self._alert_cooldown)
        except Exception as e:
            log.warning("alert: %s", e)

    def _cfg_flag(self, key: str, default: bool = True) -> bool:
        if key in self._cfg:
            return bool(self._cfg.get(key))
        return default

    # ---------- network monitoring ----------

    def _iter_connections(self):
        try:
            import psutil
        except Exception:
            return []
        try:
            try:
                proc = psutil.Process(os.getpid())
            except Exception:
                return []
            return proc.net_connections(kind="inet") or []
        except Exception:
            return []

    def _scan_listeners(self) -> list[int]:
        ports: list[int] = []
        for c in self._iter_connections():
            try:
                if c.status == "LISTEN" and c.laddr:
                    ports.append(int(c.laddr.port))
            except Exception:
                continue
        return ports

    def _scan_inbound(self) -> list[dict]:
        """Только ВХОДЯЩИЕ (без локального адреса): чужие соединения к
        нашим LISTEN-портам."""
        out: list[dict] = []
        listeners = set(self._scan_listeners())
        if not listeners:
            return out
        for c in self._iter_connections():
            try:
                if c.status == "LISTEN":
                    continue
                laddr = c.laddr
                raddr = c.raddr
                if not laddr or not raddr:
                    continue
                lport = int(laddr.port)
                if lport not in listeners:
                    continue
                rip = str(raddr.ip)
                if not rip or rip in ("127.0.0.1", "::1", "0.0.0.0", "::", ""):
                    continue
                out.append({"lport": lport, "rip": rip,
                            "rport": int(raddr.port), "status": str(c.status)})
            except Exception:
                continue
        return out

    def check_intrusions(self) -> None:
        try:
            if self._cfg_flag("watch_intrusions", True):
                bad = self._scan_inbound()
                if bad and self._cfg_flag("notify_on_intrusion", True):
                    sample = ", ".join(
                        f"{c['rip']}:{c['rport']}->{c['lport']}"
                        for c in bad[:5])
                    log.warning("security: unexpected inbound: %s", sample)
                    self._alert("intrusion",
                                f"Подозрительные входящие подключения:\n{sample}\n"
                                f"Всего: {len(bad)}")
            if self._cfg_flag("block_unknown_ports", True):
                current = set(self._scan_listeners())
                if not self._known_ports:
                    self._known_ports = set(current)
                else:
                    new_ports = current - self._known_ports
                    if new_ports:
                        log.warning("security: new listeners: %s", new_ports)
                        if self._cfg_flag("notify_on_intrusion", True):
                            self._alert("ports",
                                        f"Открыты новые порты: {sorted(new_ports)}")
                        self._known_ports |= new_ports
        except Exception as e:
            log.debug("check_intrusions: %s", e)

    def start_monitor(self, interval_s: float = 15.0) -> None:
        if self._monitor_thread and self._monitor_thread.is_alive():
            return
        self._scan_interval = max(5.0, float(interval_s))
        self._stop.clear()
        self._known_ports = set(self._scan_listeners())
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

    # ---------- failed logins ----------

    def register_failed_login(self, source: str) -> bool:
        max_attempts = int(self._cfg.get("max_failed_logins", 5) or 5)
        now = time.time()
        with self._lock:
            arr = self._failed_logins.setdefault(source, [])
            arr.append(now)
            arr[:] = [t for t in arr if now - t < 600]
            if len(arr) >= max_attempts:
                self._alert("failed_login",
                            f"Попытки входа ({source}): {len(arr)} за 10 мин. "
                            f"Заблокировано.")
                return True
        return False

    def is_blocked(self, source: str) -> bool:
        max_attempts = int(self._cfg.get("max_failed_logins", 5) or 5)
        now = time.time()
        with self._lock:
            arr = self._failed_logins.get(source, [])
            arr[:] = [t for t in arr if now - t < 600]
            return len(arr) >= max_attempts

    # ---------- integrity ----------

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
