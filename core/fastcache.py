from __future__ import annotations
import threading, time
from collections import OrderedDict
from typing import Any, Optional


class LRUCache:
    def __init__(self, maxsize: int = 2048, ttl: float = 120.0):
        self.maxsize = maxsize
        self.ttl = ttl
        self._lock = threading.RLock()
        self._data: "OrderedDict[str, tuple[float, Any]]" = OrderedDict()

    def get(self, key: str, default: Any = None) -> Any:
        with self._lock:
            item = self._data.get(key)
            if not item:
                return default
            ts, val = item
            if self.ttl and time.time() - ts > self.ttl:
                self._data.pop(key, None)
                return default
            self._data.move_to_end(key)
            return val

    def set(self, key: str, value: Any) -> None:
        with self._lock:
            self._data[key] = (time.time(), value)
            self._data.move_to_end(key)
            while len(self._data) > self.maxsize:
                self._data.popitem(last=False)

    def invalidate(self, key: str) -> None:
        with self._lock:
            self._data.pop(key, None)

    def clear(self) -> None:
        with self._lock:
            self._data.clear()

    def stats(self) -> dict:
        with self._lock:
            return {"size": len(self._data),
                    "maxsize": self.maxsize,
                    "ttl": self.ttl}


cache = LRUCache()
