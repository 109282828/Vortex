from __future__ import annotations
import math, time
from collections import defaultdict
from core.logger import get_logger
from core.memory import get_memory

log = get_logger("vortex.analyst")

DECAY_HALF_LIFE_H = 48.0


class Analyst:
    def __init__(self, mem=None):
        self.mem = mem or get_memory()

    def _weight(self, ts: float, now: float) -> float:
        age_h = max(0.0, (now - ts) / 3600.0)
        return 0.5 ** (age_h / DECAY_HALF_LIFE_H)

    def _recent(self, bot: str | None = None, kind: str | None = None,
                limit: int = 2000) -> list[dict]:
        return self.mem.recent_events(bot=bot, kind=kind, limit=limit)

    def action_scores(self, bot: str, kind: str,
                      since_s: float = 7 * 24 * 3600) -> dict[str, float]:
        now = time.time()
        rows = self._recent(bot, kind)
        agg: dict[str, list[tuple[float, float]]] = defaultdict(list)
        for r in rows:
            age = now - float(r.get("ts") or 0)
            if age > since_s:
                continue
            action = r.get("action") or ""
            score = float(r.get("score") or 0.0)
            w = self._weight(float(r.get("ts") or now), now)
            agg[action].append((score, w))
        out: dict[str, float] = {}
        for a, vals in agg.items():
            total_w = sum(w for _, w in vals) or 1e-9
            out[a] = sum(s * w for s, w in vals) / total_w
        return out

    def success_rate(self, bot: str, kind: str,
                     since_s: float = 24 * 3600) -> float:
        now = time.time()
        rows = self._recent(bot, kind)
        total_w = ok_w = 0.0
        for r in rows:
            ts = float(r.get("ts") or 0)
            if now - ts > since_s:
                continue
            w = self._weight(ts, now)
            total_w += w
            if r.get("outcome") == "ok":
                ok_w += w
        return (ok_w / total_w) if total_w > 0 else 0.0

    def best_topic(self, bot: str) -> str | None:
        now = time.time()
        rows = self._recent(bot, "publish")
        acc: dict[str, list[tuple[float, float]]] = defaultdict(list)
        for r in rows:
            topic = (r.get("meta") or {}).get("topic")
            if not topic:
                continue
            acc[topic].append((float(r.get("score") or 0.0),
                               self._weight(float(r.get("ts") or now), now)))
        if not acc:
            return None
        ranked = sorted(
            acc.items(),
            key=lambda kv: (
                sum(s * w for s, w in kv[1]) /
                (sum(w for _, w in kv[1]) or 1e-9),
                len(kv[1])),
            reverse=True)
        return ranked[0][0]

    def topic_scores(self, bot: str) -> dict[str, float]:
        now = time.time()
        rows = self._recent(bot, "publish")
        acc: dict[str, list[tuple[float, float]]] = defaultdict(list)
        for r in rows:
            topic = (r.get("meta") or {}).get("topic")
            if not topic:
                continue
            acc[topic].append((float(r.get("score") or 0.0),
                               self._weight(float(r.get("ts") or now), now)))
        return {
            t: sum(s * w for s, w in vals) / (sum(w for _, w in vals) or 1e-9)
            for t, vals in acc.items()
        }

    def best_time_bucket(self, bot: str) -> int | None:
        now = time.time()
        rows = self._recent(bot, "publish")
        buckets: dict[int, list[tuple[float, float]]] = defaultdict(list)
        for r in rows:
            ts = float(r.get("ts") or now)
            h = time.localtime(ts).tm_hour
            buckets[h].append((float(r.get("score") or 0.0),
                               self._weight(ts, now)))
        if not buckets:
            return None
        ranked = sorted(
            buckets.items(),
            key=lambda kv: sum(s * w for s, w in kv[1]) /
            (sum(w for _, w in kv[1]) or 1e-9),
            reverse=True)
        return ranked[0][0]

    def best_hours(self, bot: str, top_n: int = 3) -> list[int]:
        now = time.time()
        rows = self._recent(bot, "publish")
        buckets: dict[int, list[tuple[float, float]]] = defaultdict(list)
        for r in rows:
            ts = float(r.get("ts") or now)
            h = time.localtime(ts).tm_hour
            buckets[h].append((float(r.get("score") or 0.0),
                               self._weight(ts, now)))
        ranked = sorted(
            buckets.items(),
            key=lambda kv: sum(s * w for s, w in kv[1]) /
            (sum(w for _, w in kv[1]) or 1e-9),
            reverse=True)
        return [h for h, _ in ranked[:top_n]]

    def best_direction(self, bot: str, since_s: float = 7 * 24 * 3600,
                       hour: int | None = None) -> tuple[str | None, float]:
        now = time.time()
        rows = self._recent(bot, "trade")
        acc: dict[str, list[tuple[float, float]]] = defaultdict(list)
        for r in rows:
            ts = float(r.get("ts") or 0)
            if now - ts > since_s:
                continue
            if hour is not None and time.localtime(ts).tm_hour != hour:
                continue
            d = (r.get("meta") or {}).get("dir")
            if d in ("buy", "sell"):
                acc[d].append((float(r.get("score") or 0.0),
                               self._weight(ts, now)))
        if not acc:
            return None, 0.0
        best = max(
            acc.items(),
            key=lambda kv: sum(s * w for s, w in kv[1]) /
            (sum(w for _, w in kv[1]) or 1e-9))
        vals = best[1]
        avg = sum(s * w for s, w in vals) / (sum(w for _, w in vals) or 1e-9)
        return best[0], avg

    def best_direction_context(self, bot: str, hour: int | None = None,
                               vol_bucket: str | None = None,
                               since_s: float = 14 * 24 * 3600
                               ) -> tuple[str | None, float]:
        now = time.time()
        rows = self._recent(bot, "trade")
        acc: dict[str, list[tuple[float, float]]] = defaultdict(list)
        for r in rows:
            ts = float(r.get("ts") or 0)
            if now - ts > since_s:
                continue
            if hour is not None and time.localtime(ts).tm_hour != hour:
                continue
            meta = r.get("meta") or {}
            if vol_bucket is not None and meta.get("vol") != vol_bucket:
                continue
            d = meta.get("dir")
            if d in ("buy", "sell"):
                acc[d].append((float(r.get("score") or 0.0),
                               self._weight(ts, now)))
        if not acc:
            return None, 0.0
        best = max(
            acc.items(),
            key=lambda kv: sum(s * w for s, w in kv[1]) /
            (sum(w for _, w in kv[1]) or 1e-9))
        vals = best[1]
        avg = sum(s * w for s, w in vals) / (sum(w for _, w in vals) or 1e-9)
        return best[0], avg

    def trading_pnl_stats(self, bot: str, since_s: float = 24 * 3600) -> dict:
        now = time.time()
        rows = self._recent(bot, "trade")
        pnl = 0.0
        wins = 0
        losses = 0
        for r in rows:
            ts = float(r.get("ts") or 0)
            if now - ts > since_s:
                continue
            meta = r.get("meta") or {}
            p = float(meta.get("pnl") or 0.0)
            pnl += p
            if p > 0:
                wins += 1
            elif p < 0:
                losses += 1
        return {"pnl": round(pnl, 2), "wins": wins, "losses": losses}

    def broken_selectors(self, domain: str, threshold: int = 3) -> list[str]:
        rows = self._recent(None, "selector", limit=5000)
        bad: dict[str, int] = defaultdict(int)
        for r in rows:
            if (r.get("meta") or {}).get("domain") != domain:
                continue
            if r.get("outcome") == "fail":
                key = f"{domain}." + (r.get("action") or "")
                bad[key] += 1
        return [k for k, v in bad.items() if v >= threshold]


analyst = Analyst()
