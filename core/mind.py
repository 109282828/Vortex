from __future__ import annotations
import json, random, time
from collections import defaultdict
from typing import Optional
from core.logger import get_logger
from core.memory import get_memory
from core.analyst import analyst
from core.strategist import strategist

log = get_logger("vortex.mind")


class Mind:
    """Долгосрочное планирование + гипотезы + самокритика.
    Строит цель, выбирает стратегию, проверяет результат,
    запоминает уроки."""

    def __init__(self, mem=None):
        self.mem = mem or get_memory()
        self.analyst = analyst
        self.strategist = strategist

    # ---------- цель ----------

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

    # ---------- прогресс ----------

    def progress(self, bot: str, kind: str) -> dict:
        goal = self.get_goal(bot, kind)
        if not goal:
            return {"has_goal": False}
        rows = self.mem.recent_events(bot=bot, kind=kind,
                                      limit=2000)
        start = goal.get("created", 0)
        reached = sum(1 for r in rows if r.get("ts", 0) >= start
                      and r.get("outcome") == "ok")
        target = max(1.0, float(goal.get("target", 1.0)))
        pct = min(1.0, reached / target)
        overdue = time.time() > goal.get("deadline", 0)
        return {
            "has_goal": True,
            "goal": goal.get("goal"),
            "reached": reached,
            "target": target,
            "progress": round(pct, 3),
            "overdue": overdue,
        }

    # ---------- гипотезы ----------

    def hypothesis(self, bot: str, kind: str,
                   action: str) -> dict:
        """Оценивает, насколько действие вероятно даст ok,
        по истории (простая байесовская оценка)."""
        rows = self.mem.recent_events(bot=bot, kind=kind,
                                      limit=2000)
        ok = fail = 0
        for r in rows:
            if r.get("action") == action:
                if r.get("outcome") == "ok":
                    ok += 1
                elif r.get("outcome") == "fail":
                    fail += 1
        prior_ok, prior_fail = 1.0, 1.0
        prob = (ok + prior_ok) / (ok + fail + prior_ok + prior_fail)
        return {
            "action": action,
            "prob_ok": round(prob, 3),
            "samples": ok + fail,
        }

    # ---------- выбор действия ----------

    def choose(self, bot: str, kind: str,
               actions: list[str]) -> str:
        if not actions:
            return ""
        scored = []
        for a in actions:
            h = self.hypothesis(bot, kind, a)
            scored.append((a, h["prob_ok"], h["samples"]))
        scored.sort(key=lambda x: (x[1], x[2]), reverse=True)
        top = scored[0]
        if top[2] >= 5 and top[1] >= 0.65:
            return top[0]
        return self.strategist.ucb_pick(bot, kind, actions)

    # ---------- самокритика ----------

    def critique(self, bot: str, kind: str) -> dict:
        rows = self.mem.recent_events(bot=bot, kind=kind,
                                      limit=500)
        if not rows:
            return {"verdict": "no_data"}
        ok = sum(1 for r in rows if r.get("outcome") == "ok")
        rate = ok / len(rows)
        errors = [r for r in rows if r.get("outcome") == "fail"]
        verdict = "good" if rate >= 0.7 else (
            "ok" if rate >= 0.4 else "bad")
        return {
            "verdict": verdict,
            "success_rate": round(rate, 3),
            "errors": len(errors),
            "recent_error": errors[0].get("action")
            if errors else None,
        }

    # ---------- рекомендации ----------

    def recommend(self, bot: str, kind: str,
                  actions: list[str]) -> list[dict]:
        out = []
        for a in actions:
            h = self.hypothesis(bot, kind, a)
            out.append({
                "action": a,
                "prob_ok": h["prob_ok"],
                "samples": h["samples"],
                "recommended": h["prob_ok"] >= 0.6,
            })
        out.sort(key=lambda x: x["prob_ok"], reverse=True)
        return out


mind = Mind()
