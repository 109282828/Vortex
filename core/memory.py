```gdscript
```python
from __future__ import annotations
import json, sqlite3, threading, time
from pathlib import Path
from typing import Any, Optional
from core.logger import get_logger
from config.store import app_dir

log = get_logger("vortex.memory")

EVENTS_RETENTION_DAYS = 30
CACHE_MAX = 256


class Memory:
    def __init__(self, path: Optional[Path] = None):
        self.path = path or (app_dir() / "data" / "memory.sqlite")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(
            str(self.path), check_same_thread=False)
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.execute("PRAGMA synchronous=NORMAL")
        self._conn.execute("PRAGMA temp_store=MEMORY")
        self._conn.execute("PRAGMA cache_size=-16000")
        try:
            self._conn.execute("PRAGMA mmap_size=268435456")
        except Exception:
            pass
        self._kv_cache: dict[str, Any] = {}
        self._kv_cache_order: list[str] = []
        self._init_schema()
        self._prune()

    def _init_schema(self) -> None:
        with self._lock:
            c = self._conn.cursor()
            c.executescript("""
                CREATE TABLE IF NOT EXISTS events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    ts REAL NOT NULL,
                    bot TEXT NOT NULL,
                    kind TEXT NOT NULL,
                    action TEXT,
                    outcome TEXT,
                    score REAL,
                    meta TEXT
                );
                CREATE INDEX IF NOT EXISTS idx_events_bot_kind
                    ON events(bot, kind, ts);
                CREATE INDEX IF NOT EXISTS idx_events_kind
                    ON events(kind, ts);
                CREATE INDEX IF NOT EXISTS idx_events_ts
                    ON events(ts);
                CREATE INDEX IF NOT EXISTS idx_events_outcome
                    ON events(outcome, ts);

                CREATE TABLE IF NOT EXISTS lessons (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    ts REAL NOT NULL,
                    bot TEXT,
                    where_txt TEXT,
                    error_txt TEXT,
                    fix_txt TEXT,
                    weight REAL DEFAULT 1.0
                );
                CREATE INDEX IF NOT EXISTS idx_lessons_where
                    ON lessons(where_txt);

                CREATE TABLE IF NOT EXISTS kv (
                    k TEXT PRIMARY KEY,
                    v TEXT,
                    ts REAL
                );

                CREATE TABLE IF NOT EXISTS day_stats (
                    day TEXT NOT NULL,
                    bot TEXT NOT NULL,
                    kind TEXT NOT NULL,
                    events INTEGER DEFAULT 0,
                    ok INTEGER DEFAULT 0,
                    fail INTEGER DEFAULT 0,
                    score_sum REAL DEFAULT 0.0,
                    PRIMARY KEY (day, bot, kind)
                );
            """)
            self._conn.commit()

    def _prune(self) -> None:
        try:
            cutoff = time.time() - EVENTS_RETENTION_DAYS * 86400
            with self._lock:
                self._conn.execute(
                    "DELETE FROM events WHERE ts < ?", (cutoff,))
                self._conn.commit()
        except Exception as e:
            log.warning("prune: %s", e)

    def record_event(self, bot: str, kind: str,
                     action: str = "", outcome: str = "",
                     score: float = 0.0,
                     meta: Optional[dict] = None) -> None:
        try:
            now = time.time()
            day = time.strftime("%Y-%m-%d", time.localtime(now))
            with self._lock:
                self._conn.execute(
                    "INSERT INTO events(ts, bot, kind, action, "
                    "outcome, score, meta) VALUES (?,?,?,?,?,?,?)",
                    (now, bot, kind, action, outcome,
                     float(score),
                     json.dumps(meta or {}, ensure_ascii=False)))
                ok = 1 if outcome == "ok" else 0
                fail = 1 if outcome == "fail" else 0
                self._conn.execute(
                    "INSERT INTO day_stats(day, bot, kind, events, "
                    "ok, fail, score_sum) VALUES (?,?,?,1,?,?,?) "
                    "ON CONFLICT(day, bot, kind) DO UPDATE SET "
                    "events = events + 1, "
                    "ok = ok + excluded.ok, "
                    "fail = fail + excluded.fail, "
                    "score_sum = score_sum + excluded.score_sum",
                    (day, bot, kind, ok, fail, float(score)))
                self._conn.commit()
        except Exception as e:
            log.warning("record_event: %s", e)

    def recent_events(self, bot: Optional[str] = None,
                      kind: Optional[str] = None,
                      limit: int = 200) -> list[dict]:
        q = ("SELECT ts, bot, kind, action, outcome, score, meta "
             "FROM events")
        args: list[Any] = []
        where = []
        if bot:
            where.append("bot = ?")
            args.append(bot)
        if kind:
            where.append("kind = ?")
            args.append(kind)
        if where:
            q += " WHERE " + " AND ".join(where)
        q += " ORDER BY ts DESC LIMIT ?"
        args.append(int(limit))
        try:
            with self._lock:
                cur = self._conn.execute(q, args)
                rows = cur.fetchall()
            out = []
            for r in rows:
                try:
                    meta = json.loads(r[6] or "{}")
                except Exception:
                    meta = {}
                out.append({
                    "ts": r[0], "bot": r[1], "kind": r[2],
                    "action": r[3], "outcome": r[4],
                    "score": r[5], "meta": meta})
            return out
        except Exception as e:
            log.warning("recent_events: %s", e)
            return []

    def count_events(self, bot: Optional[str] = None,
                     kind: Optional[str] = None,
                     outcome: Optional[str] = None,
                     since_s: float = 0.0) -> int:
        q = "SELECT COUNT(*) FROM events"
        args: list[Any] = []
        where = []
        if bot:
            where.append("bot = ?")
            args.append(bot)
        if kind:
            where.append("kind = ?")
            args.append(kind)
        if outcome:
            where.append("outcome = ?")
            args.append(outcome)
        if since_s > 0:
            where.append("ts >= ?")
            args.append(time.time() - since_s)
        if where:
            q += " WHERE " + " AND ".join(where)
        try:
            with self._lock:
                cur = self._conn.execute(q, args)
                r = cur.fetchone()
            return int(r[0]) if r else 0
        except Exception as e:
            log.warning("count_events: %s", e)
            return 0

    def day_series(self, days: int = 7) -> dict:
        days = max(1, min(int(days), 90))
        labels: list[str] = []
        events: list[int] = []
        trades: list[int] = []
        posts: list[int] = []
        errors: list[int] = []
        now = time.time()
        for i in range(days - 1, -1, -1):
            day = time.strftime(
                "%m.%d", time.localtime(now - i * 86400))
            labels.append(day)
            try:
                with self._lock:
                    cur = self._conn.execute(
                        "SELECT COALESCE(SUM(events),0), "
                        "COALESCE(SUM(CASE WHEN kind='trade' THEN events ELSE 0 END),0), "
                        "COALESCE(SUM(CASE WHEN kind='publish' THEN events ELSE 0 END),0), "
                        "COALESCE(SUM(fail),0) "
                        "FROM day_stats WHERE day = ?", (day,))
                    r = cur.fetchone()
            except Exception:
                r = None
            if r:
                events.append(int(r[0] or 0))
                trades.append(int(r[1] or 0))
                posts.append(int(r[2] or 0))
                errors.append(int(r[3] or 0))
            else:
                events.append(0)
                trades.append(0)
                posts.append(0)
                errors.append(0)
        return {
            "labels": labels,
            "events": events,
            "trades": trades,
            "posts": posts,
            "errors": errors,
        }

    def add_lesson(self, where: str, error: str,
                   fix: str, bot: str = "",
                   weight: float = 1.0) -> None:
        try:
            with self._lock:
                self._conn.execute(
                    "INSERT INTO lessons(ts, bot, where_txt, "
                    "error_txt, fix_txt, weight) "
                    "VALUES (?,?,?,?,?,?)",
                    (time.time(), bot, where, error[:200],
                     fix[:200], float(weight)))
                self._conn.commit()
        except Exception as e:
            log.warning("add_lesson: %s", e)

    def best_fix(self, where: str,
                 error: str = "") -> Optional[str]:
        try:
            with self._lock:
                cur = self._conn.execute(
                    "SELECT fix_txt, weight FROM lessons "
                    "WHERE where_txt = ? ORDER BY weight DESC, "
                    "ts DESC LIMIT 1", (where,))
                r = cur.fetchone()
            return r[0] if r else None
        except Exception:
            return None

    def kv_set(self, k: str, v: Any) -> None:
        try:
            with self._lock:
                self._conn.execute(
                    "INSERT INTO kv(k, v, ts) VALUES (?,?,?) "
                    "ON CONFLICT(k) DO UPDATE SET "
                    "v=excluded.v, ts=excluded.ts",
                    (k, json.dumps(v, ensure_ascii=False),
                     time.time()))
                self._conn.commit()
            self._kv_cache[k] = v
            if k not in self._kv_cache_order:
                self._kv_cache_order.append(k)
            while len(self._kv_cache_order) > CACHE_MAX:
                old = self._kv_cache_order.pop(0)
                self._kv_cache.pop(old, None)
        except Exception as e:
            log.warning("kv_set: %s", e)

    def kv_get(self, k: str, default: Any = None) -> Any:
        if k in self._kv_cache:
            return self._kv_cache[k]
        try:
            with self._lock:
                cur = self._conn.execute(
                    "SELECT v FROM kv WHERE k = ?", (k,))
                r = cur.fetchone()
            if not r:
                return default
            val = json.loads(r[0])
            self._kv_cache[k] = val
            self._kv_cache_order.append(k)
            while len(self._kv_cache_order) > CACHE_MAX:
                old = self._kv_cache_order.pop(0)
                self._kv_cache.pop(old, None)
            return val
        except Exception:
            return default

    def close(self) -> None:
        try:
            with self._lock:
                self._conn.close()
        except Exception:
            pass


_memory: Optional[Memory] = None


def get_memory() -> Memory:
    global _memory
    if _memory is None:
        _memory = Memory()
    return _memory
