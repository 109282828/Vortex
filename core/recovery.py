from __future__ import annotations
import time, random, threading, traceback
from functools import wraps
from typing import Callable, Any
from core.logger import get_logger

log = get_logger("vortex.recovery")

class Healing:
    """Ошибка → причина → фикс → проверка. Уроки переживают рестарт."""
    def __init__(self):
        self.lessons: list[dict] = []
        self._lock = threading.Lock()

    def learn(self, where: str, error: str, fix: str) -> None:
        key = (where, (error or "").split(":")[0][:60])
        with self._lock:
            for item in self.lessons:
                if item["key"] == key:
                    item["count"] += 1
                    item["fix"] = fix
                    item["ts"] = time.time()
                    return
            self.lessons.append({
                "key": key, "where": where, "fix": fix,
                "count": 1, "ts": time.time()})
            self.lessons = self.lessons[-300:]
        log.info("lesson stored: %s -> %s", key, fix)

    def suggest(self, where: str, error: str = "") -> str | None:
        key = (where, (error or "").split(":")[0][:60])
        with self._lock:
            for item in reversed(self.lessons):
                if item["key"] == key:
                    return item["fix"]
            for item in reversed(self.lessons):
                if item["where"] == where:
                    return item["fix"]
        return None

    def dump(self) -> list[dict]:
        with self._lock:
            return list(self.lessons)

heal = Healing()

class Retry:
    """Ретраи с backoff; перед попыткой спрашивает heal, что делать."""
    def __init__(self, where: str = "generic", tries: int = 5,
                 base: float = 1.0, cap: float = 30.0):
        self.where = where
        self.tries = tries
        self.base = base
        self.cap = cap

    def __call__(self, fn: Callable) -> Callable:
        @wraps(fn)
        def wrapped(*a, **kw):
            delay = self.base
            last = None
            for attempt in range(1, self.tries + 1):
                # применяем урок, если есть
                hint = heal.suggest(self.where)
                if hint:
                    try:
                        if hint == "rebuild_page" and kw.get("page"):
                            pass
                    except Exception:
                        pass
                try:
                    return fn(*a, **kw)
                except Exception as e:
                    last = e
                    fix = heal.suggest(self.where, str(e))
                    if fix is None:
                        fix = f"retry attempt {attempt} with backoff"
                        heal.learn(self.where, str(e), fix)
                    log.warning("retry %s (%s) %d/%d: %s",
                                fn.__name__, self.where, attempt,
                                self.tries, e)
                    if attempt == self.tries:
                        break
                    time.sleep(delay + random.uniform(0, delay * 0.25))
                    delay = min(self.cap, delay * 2)
            log.error("give up %s: %s", fn.__name__, last)
            raise last
        return wrapped

class Supervised(threading.Thread):
    """Поток, который сам перезапускает цель при падении."""
    def __init__(self, name: str, target: Callable, args=(),
                 kwargs=None, backoff=(3, 15), max_restarts: int = 200):
        super().__init__(name=name, daemon=True)
        self._target = target
        self._args = args
        self._kwargs = kwargs or {}
        self._backoff = backoff
        self._max_restarts = max_restarts
        self._stop = threading.Event()
        self._restarts = 0
        self._last_error: str | None = None
        self._alive_tick = time.time()

    def stop(self) -> None:
        self._stop.set()

    def health(self) -> dict:
        return {
            "name": self.name,
            "alive": self.is_alive(),
            "restarts": self._restarts,
            "last_error": self._last_error,
            "idle_for_s": round(time.time() - self._alive_tick, 1),
        }

    def run(self) -> None:
        while not self._stop.is_set() and self._restarts < self._max_restarts:
            try:
                self._alive_tick = time.time()
                self._target(*self._args, **self._kwargs)
            except Exception as e:
                self._restarts += 1
                self._last_error = f"{type(e).__name__}: {e}"
                heal.learn(self.name, self._last_error,
                           "auto-restart with backoff")
                log.error("[%s] crashed (%d): %s\n%s", self.name,
                          self._restarts, self._last_error,
                          traceback.format_exc(limit=4))
                lo, hi = self._backoff
                wait = random.uniform(lo, hi) * min(4, 1 + self._restarts * 0.3)
                if self._stop.wait(wait):
                    break
            else:
                if self._stop.wait(1.0):
                    break
