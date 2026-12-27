from __future__ import annotations
import time, random, threading
from typing import Callable
from core.logger import get_logger
from core.recovery import Supervised

log = get_logger("vortex.manager")

MAX_STAGGER_S = 60


class BotTask:
    def __init__(self, bot_id: str, kind: str, target: Callable,
                 args=(), kwargs=None):
        self.bot_id = bot_id
        self.kind = kind
        self.engine = ""
        self._thread: Supervised | None = None
        self._target = target
        self._args = args
        self._kwargs = kwargs or {}
        self.state = "idle"

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._thread = Supervised(f"{self.kind}:{self.bot_id}",
                                  self._target, self._args,
                                  self._kwargs)
        self._thread.start()
        self.state = "running"

    def stop(self) -> None:
        if not self._thread:
            return
        self.state = "stopping"
        bot = getattr(self, "_bot", None)
        if bot and hasattr(bot, "stop"):
            try:
                bot.stop()
            except Exception:
                pass
        self._thread.stop()
        self._thread.join(timeout=10)
        self.state = "idle"

    def health(self) -> dict:
        h = self._thread.health() if self._thread else {"alive": False}
        h.update({"bot_id": self.bot_id, "kind": self.kind,
                  "state": self.state})
        return h


class BotManager:
    def __init__(self):
        self._tasks: dict[str, BotTask] = {}
        self._lock = threading.RLock()
        self._op_lock = threading.Lock()

    def register(self, task: BotTask) -> None:
        with self._lock:
            self._tasks[task.bot_id] = task

    def unregister(self, bot_id: str) -> None:
        with self._lock:
            t = self._tasks.pop(bot_id, None)
            if t:
                t.stop()

    def list_bots(self) -> list[dict]:
        with self._lock:
            return [t.health() for t in self._tasks.values()]

    def start_all(self) -> None:
        with self._op_lock:
            tasks = list(self._tasks.values())
            log.info("start_all: %d bots", len(tasks))
            n = max(1, len(tasks))
            for i, t in enumerate(tasks):
                t.start()
                if i < len(tasks) - 1:
                    time.sleep(random.uniform(1, MAX_STAGGER_S / n))

    def stop_all(self) -> None:
        with self._op_lock:
            tasks = list(self._tasks.values())
            log.info("stop_all: %d bots", len(tasks))
            for t in reversed(tasks):
                t.stop()

    def restart_all(self) -> None:
        with self._op_lock:
            tasks = list(self._tasks.values())
            log.info("restart_all: %d bots", len(tasks))
            for t in reversed(tasks):
                t.stop()
                time.sleep(random.uniform(0.5, 3))
            n = max(1, len(tasks))
            for t in tasks:
                t.start()
                time.sleep(random.uniform(1, MAX_STAGGER_S / n))


manager = BotManager()
