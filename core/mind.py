from __future__ import annotations
import time
from typing import Optional
from core.logger import get_logger
from core.memory import get_memory
from core.analyst import analyst
from core.strategist import strategist

log = get_logger("vortex.mind")

CACHE_TTL = 30.0
CACHE_MAX = 512


class Mind:
    """Мозг: цель, прогресс, контекстные гипотезы, выбор действия.
    Уверенность не блокирует действие — выбирает лучшее из доступных."""

    def __init__(self, mem=None):
        self.mem = mem or get_memory()
        self.analyst = analyst
        self.strategist = strategist
        self._hyp_cache: dict[tuple, tuple] = {}
        self._choose_cache: dict[tuple, tuple] = {}

    def _cache_get(self, cache: dict, key: tuple):
        item = cache.get(key)
        if not item:
            return None
        ts, value = item
        if time.time() - ts > CACHE_TTL:
            cache.pop(key, None)
            return None
        return value

    def _cache_set(self, cache: dict, key: tuple, value) -> None:
        if len(cache) >= CACHE_MAX:
            cache.clear()
        cache[key] = (time.time(), value)

    def _invalidate(self, bot: str, kind: str) -> None:
        for k in list(self._hyp_cache.keys()):
            if k[0] == bot and k[1] == kind:
                self._hyp_cache.pop(k, None)
        for k in list(self._choose_cache.keys()):
            if k[0] == bot and k[1] == kind:
                self._choose_cache.pop(k, None)

    # ---------- цели ----------

    def set_goal(self, bot: str, kind: str, goal: str,
                 target: float = 1.0,
                 deadline_s: float = 24 * 3600) -> None:
        self.mem.kv_set(f"goal:{bot}:{kind}", {
            "goal": goal, "target": target,
            "deadline": time.time() + deadline_s,
            "created": time.time(),
        })
        log.info("goal set: %s/%s %s", bot, kind, goal)

    def get_goal(self, bot: str, kind: str) -> Optional[dict]:
        return self.mem.kv_get(f"goal:{bot}:{kind}")

    def progress(self, bot: str, kind: str) -> dict:
        goal = self.get_goal(bot, kind)
        if not goal:
            return {"has_goal": False}
        start = float(goal.get("created", 0))
        since = max(0.0, time.time() - start)
        reached = self.mem.count_events(
            bot=bot, kind=kind, outcome="ok", since_s=since)
        target = max(1.0, float(goal.get("target", 1.0)))
        pct = min(1.0, reached / target)
        overdue = time.time() > float(goal.get("deadline", 0))
        return {
            "has_goal": True,
            "goal": goal.get("goal"),
            "reached": reached,
            "target": target,
            "progress": round(pct, 3),
            "overdue": overdue,
        }

    # ---------- гипотезы ----------

    def hypothesis(self, bot: str, kind: str, action: str,
                   hour: Optional[int] = None,
                   vol_bucket: Optional[str] = None,
                   topic: Optional[str] = None) -> dict:
        key = ("hyp", bot, kind, action, hour, vol_bucket, topic)
        cached = self._cache_get(self._hyp_cache, key)
        if cached is not None:
            return cached
        rows = self.mem.recent_events(bot=bot, kind=kind, limit=800)
        ok = fail = 0
        weight_sum = 0.0
        pnl_sum = 0.0
        for r in rows:
            if r.get("action") != action:
                continue
            ts = float(r.get("ts") or 0)
            if hour is not None and time.localtime(ts).tm_hour != hour:
                continue
            meta = r.get("meta") or {}
            if vol_bucket is not None and meta.get("vol") != vol_bucket:
                continue
            if topic is not None and meta.get("topic") != topic:
                continue
            if r.get("outcome") == "ok":
                ok += 1
            elif r.get("outcome") == "fail":
                fail += 1
            pnl_sum += float(meta.get("pnl") or 0.0)
            weight_sum += 1.0
        prior_ok, prior_fail = 1.0, 1.0
        prob = (ok + prior_ok) / (ok + fail + prior_ok + prior_fail)
        res = {
            "action": action,
            "prob_ok": round(prob, 3),
            "samples": ok + fail,
            "pnl_sum": round(pnl_sum, 2),
        }
        self._cache_set(self._hyp_cache, key, res)
        return res

    def choose(self, bot: str, kind: str, actions: list[str],
               hour: Optional[int] = None,
               vol_bucket: Optional[str] = None,
               topic: Optional[str] = None) -> str:
        if not actions:
            return ""
        key = ("choose", bot, kind, tuple(actions), hour, vol_bucket, topic)
        cached = self._cache_get(self._choose_cache, key)
        if cached is not None:
            return cached
        scored = []
        for a in actions:
            h = self.hypothesis(bot, kind, a, hour, vol_bucket, topic)
            scored.append((a, h["prob_ok"], h["samples"], h["pnl_sum"]))
        scored.sort(key=lambda x: (x[3], x[1], x[2]), reverse=True)
        result = scored[0][0]
        self._cache_set(self._choose_cache, key, result)
        return result

    def critique(self, bot: str, kind: str) -> dict:
        rows = self.mem.recent_events(bot=bot, kind=kind, limit=300)
        if not rows:
            return {"verdict": "no_data"}
        ok = sum(1 for r in rows if r.get("outcome") == "ok")
        rate = ok / len(rows)
        errors = [r for r in rows if r.get("outcome") == "fail"]
        verdict = "good" if rate >= 0.7 else ("ok" if rate >= 0.4 else "bad")
        return {
            "verdict": verdict,
            "success_rate": round(rate, 3),
            "errors": len(errors),
            "recent_error": errors[0].get("action") if errors else None,
        }

    def recommend(self, bot: str, kind: str, actions: list[str],
                  hour: Optional[int] = None,
                  vol_bucket: Optional[str] = None) -> list[dict]:
        out = []
        for a in actions:
            h = self.hypothesis(bot, kind, a, hour, vol_bucket)
            out.append({
                "action": a,
                "prob_ok": h["prob_ok"],
                "samples": h["samples"],
                "pnl_sum": h["pnl_sum"],
            })
        out.sort(key=lambda x: (x["pnl_sum"], x["prob_ok"]), reverse=True)
        return out

    def record(self, bot: str, kind: str, action: str,
               outcome: str, score: float = 1.0,
               pnl: float = 0.0,
               meta: Optional[dict] = None) -> None:
        m = dict(meta or {})
        if pnl:
            m["pnl"] = float(pnl)
        self.mem.record_event(bot, kind, action, outcome, score, m)
        self._invalidate(bot, kind)


mind = Mind()
