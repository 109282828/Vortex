from __future__ import annotations
import time
from collections import defaultdict
from typing import Any
from core.logger import get_logger
from core.memory import get_memory

log = get_logger("vortex.analyst")


class Analyst:
    """Считает, что работает, а что нет, по истории событий."""

    def __init__(self, mem=None):
        self.mem = mem or get_memory()

    # ---------- общий анализ ----------

    def action_scores(self, bot: str, kind: str,
                      since_s: float = 24 * 3600) -> dict[str, float]:
        """Средний score по action для kind. Больше — лучше."""
        now = time.time()
        rows = self.mem.recent_events(bot=bot, kind=kind,
                                      limit=2000)
        agg: dict[str, list[float]] = defaultdict(list)
        for r in rows:
            if now - r["ts"] > since_s:
                continue
            if r["action"]:
                agg[r["action"]].append(float(r["score"] or 0))
        return {a: sum(v) / len(v) for a, v in agg.items() if v}

    def success_rate(self, bot: str, kind: str,
                     since_s: float = 24 * 3600) -> float:
        now = time.time()
        rows = self.mem.recent_events(bot=bot, kind=kind,
                                      limit=2000)
        total = ok = 0
        for r in rows:
            if now - r["ts"] > since_s:
                continue
            total += 1
            if r["outcome"] == "ok":
                ok += 1
        return (ok / total) if total else 0.0

    # ---------- tiktok ----------

    def best_topic(self, bot: str) -> str | None:
        rows = self.mem.recent_events(bot=bot, kind="publish",
                                      limit=500)
        scores: dict[str, list[float]] = defaultdict(list)
        for r in rows:
            topic = (r.get("meta") or {}).get("topic")
            if topic:
                scores[topic].append(float(r.get("score") or 0))
        if not scores:
            return None
        ranked = sorted(
            ((t, sum(v) / len(v), len(v)) for t, v in scores.items()),
            key=lambda x: (x[1], x[2]), reverse=True)
        return ranked[0][0]

    def best_time_bucket(self, bot: str) -> int | None:
        rows = self.mem.recent_events(bot=bot, kind="publish",
                                      limit=500)
        buckets: dict[int, list[float]] = defaultdict(list)
        for r in rows:
            h = time.localtime(r["ts"]).tm_hour
            buckets[h].append(float(r.get("score") or 0))
        if not buckets:
            return None
        return max(buckets.items(),
                   key=lambda kv: sum(kv[1]) / len(kv[1]))[0]

    # ---------- trading ----------

    def best_direction(self, bot: str,
                       since_s: float = 24 * 3600
                       ) -> tuple[str | None, float]:
        now = time.time()
        rows = self.mem.recent_events(bot=bot, kind="trade",
                                      limit=2000)
        agg: dict[str, list[float]] = defaultdict(list)
        for r in rows:
            if now - r["ts"] > since_s:
                continue
            d = (r.get("meta") or {}).get("dir")
            if d in ("buy", "sell"):
                agg[d].append(float(r.get("score") or 0))
        if not agg:
            return None, 0.0
        best = max(agg.items(),
                   key=lambda kv: sum(kv[1]) / len(kv[1]))
        avg = sum(best[1]) / len(best[1])
        return best[0], avg

    # ---------- селекторы ----------

    def broken_selectors(self, domain: str,
                         threshold: int = 3) -> list[str]:
        rows = self.mem.recent_events(kind="selector", limit=5000)
        bad: dict[str, int] = defaultdict(int)
        for r in rows:
            if (r.get("meta") or {}).get("domain") != domain:
                continue
            if r["outcome"] == "fail":
                key = f"{domain}." + (r["action"] or "")
                bad[key] += 1
        return [k for k, v in bad.items() if v >= threshold]


analyst = Analyst()
