from __future__ import annotations
import os, platform, subprocess, threading, time
from typing import Optional, Callable
from core.logger import get_logger

log = get_logger("vortex.keeper")


class RuntimeKeeper:
    """Держит машину в рабочем состоянии, пока ферма запущена:
    - не даёт уснуть (Windows SetThreadExecutionState / Linux caffeinate)
    - watchdog: проверяет heartbeat UI/менеджера
    - при проблемах пишет в лог/алертит."""

    def __init__(self, heartbeat_fn: Optional[Callable[[], float]] = None,
                 alert_fn: Optional[Callable[[str, str], None]] = None):
        self.heartbeat_fn = heartbeat_fn
        self.alert_fn = alert_fn
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._last_hb = time.time()
        self._hb_timeout = 90.0
        self._lock = threading.Lock()
        self._sleep_prevented = False

    # ---------- запрет сна ----------

    def prevent_sleep(self) -> bool:
        try:
            if platform.system().lower().startswith("win"):
                import ctypes
                ES_CONTINUOUS = 0x80000000
                ES_SYSTEM_REQUIRED = 0x00000001
                ES_DISPLAY_REQUIRED = 0x00000002
                ctypes.windll.kernel32.SetThreadExecutionState(
                    ES_CONTINUOUS | ES_SYSTEM_REQUIRED)
                self._sleep_prevented = True
                log.info("keeper: sleep prevented (Windows)")
                return True
            elif platform.system().lower() == "darwin":
                self._caffeinate = subprocess.Popen(
                    ["caffeinate", "-dimsu"],
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                self._sleep_prevented = True
                log.info("keeper: sleep prevented (caffeinate)")
                return True
        except Exception as e:
            log.warning("prevent_sleep: %s", e)
        return False

    def allow_sleep(self) -> None:
        try:
            if platform.system().lower().startswith("win"):
                import ctypes
                ES_CONTINUOUS = 0x80000000
                ctypes.windll.kernel32.SetThreadExecutionState(ES_CONTINUOUS)
            self._sleep_prevented = False
        except Exception:
            pass

    # ---------- heartbeat ----------

    def heartbeat(self) -> None:
        with self._lock:
            self._last_hb = time.time()

    def _check_heartbeat(self) -> None:
        if self.heartbeat_fn is not None:
            try:
                ts = self.heartbeat_fn()
                if ts:
                    with self._lock:
                        self._last_hb = max(self._last_hb, float(ts))
            except Exception:
                pass
        with self._lock:
            age = time.time() - self._last_hb
        if age > self._hb_timeout:
            log.error("keeper: heartbeat lost (%.0fs) — UI may be frozen", age)
            if self.alert_fn:
                try:
                    self.alert_fn("watchdog", f"UI не отвечает {int(age)} сек")
                except Exception:
                    pass
            with self._lock:
                self._last_hb = time.time()

    # ---------- цикл ----------

    def start(self, interval_s: float = 20.0, prevent_sleep: bool = True) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self.heartbeat()
        if prevent_sleep:
            self.prevent_sleep()
        self._thread = threading.Thread(
            target=self._loop, args=(max(5.0, interval_s),), daemon=True)
        self._thread.start()
        log.info("keeper: started (%.0fs)", interval_s)

    def stop(self) -> None:
        self._stop.set()
        self.allow_sleep()
        log.info("keeper: stopped")

    def _loop(self, interval_s: float) -> None:
        while not self._stop.is_set():
            try:
                self._check_heartbeat()
            except Exception as e:
                log.debug("keeper loop: %s", e)
            self._stop.wait(interval_s)


keeper: Optional[RuntimeKeeper] = None


def get_keeper() -> RuntimeKeeper:
    global keeper
    if keeper is None:
        keeper = RuntimeKeeper()
    return keeper
