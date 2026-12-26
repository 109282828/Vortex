from __future__ import annotations
import json, sqlite3, threading, time
from pathlib import Path
from typing import Any, Optional
from core.logger import get_logger
from config.store import app_dir

log = get_logger("vortex.memory")


class Memory:
    """Долгая память бота. Всё пишется в SQLite, переживает рестарт."""

    def __init__(self, path: Optional[Path] = None):
        self.path = path or (app_dir() / "data" / "memory.sqlite")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(
            str(self.path), check_same_thread=False)
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._init_schema()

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
            """)
            self._conn.commit()

    # ---------- events ----------

    def record_event(self, bot: str, kind: str,
                     action: str = "", outcome: str = "",
                     score: float = 0.0,
                     meta: Optional[dict] = None) -> None:
        try:
            with self._lock:
                self._conn.execute(
                    "INSERT INTO events(ts, bot, kind, action, outcome, "
                    "score, meta) VALUES (?,?,?,?,?,?,?)",
                    (time.time(), bot, kind, action, outcome,
                     float(score),
                     json.dumps(meta or {}, ensure_ascii=False)))
                self._conn.commit()
        except Exception as e:
            log.warning("record_event: %s", e)

    def recent_events(self, bot: Optional[str] = None,
                      kind: Optional[str] = None,
                      limit: int = 200) -> list[dict]:
        q = "SELECT ts, bot, kind, action, outcome, score, meta " \
            "FROM events"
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

    # ---------- lessons ----------

    def add_lesson(self, where: str, error: str,
                   fix: str, bot: str = "",
                   weight: float = 1.0) -> None:
        try:
            with self._lock:
                self._conn.execute(
                    "INSERT INTO lessons(ts, bot, where_txt, error_txt, "
                    "fix_txt, weight) VALUES (?,?,?,?,?,?)",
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
                    "WHERE where_txt = ? ORDER BY weight DESC, ts DESC "
                    "LIMIT 1", (where,))
                r = cur.fetchone()
            return r[0] if r else None
        except Exception:
            return None

    # ---------- kv ----------

    def kv_set(self, k: str, v: Any) -> None:
        try:
            with self._lock:
                self._conn.execute(
                    "INSERT INTO kv(k, v, ts) VALUES (?,?,?) "
                    "ON CONFLICT(k) DO UPDATE SET v=excluded.v, "
                    "ts=excluded.ts",
                    (k, json.dumps(v, ensure_ascii=False),
                     time.time()))
                self._conn.commit()
        except Exception as e:
            log.warning("kv_set: %s", e)

    def kv_get(self, k: str, default: Any = None) -> Any:
        try:
            with self._lock:
                cur = self._conn.execute(
                    "SELECT v FROM kv WHERE k = ?", (k,))
                r = cur.fetchone()
            if not r:
                return default
            return json.loads(r[0])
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
