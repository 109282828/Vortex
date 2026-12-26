from __future__ import annotations
import math, random, time
from typing import Iterable
from core.logger import get_logger
from core.memory import get_memory
from core.analyst import analyst

log = get_logger("vortex.strategist")


class Strategist:
    """Выбирает действие по UCB1 (баланс «использовать лучшее» и
    «исследовать новое»), чтобы бот сам учился."""

    def __init__(self, mem=None):
        self.mem = mem or get_memory()
        self.analyst = analyst

    def ucb_pick(self, bot: str, kind: str,
                 actions: Iterable[str],
                 since_s: float = 24 * 3600) -> str:
        actions = list(actions)
        if not actions:
            return ""
        scores = self.analyst.action_scores(bot, kind, since_s)
        rows = self.mem.recent_events(bot=bot, kind=kind,
                                      limit=2000)
        now = time.time()
        counts: dict[str, int] = {}
        for r in rows:
            if now - r["ts"] > since_s:
                continue
            a = r.get("action")
            if a:
                counts[a] = counts.get(a, 0) + 1
        total = max(1, sum(counts.get(a, 0) for a in actions))
        best, best_val = actions[0], -1e9
        for a in actions:
            n = counts.get(a, 0)
            mean = scores.get(a, 0.0)
            if n == 0:
                val = 100.0
            else:
                val = mean + math.sqrt(2.0 * math.log(total + 1) / n)
            val += random.uniform(-0.01, 0.01)
            if val > best_val:
                best_val = val
                best = a
        return best

    # ---------- tiktok ----------

    def tiktok_action(self, bot: str) -> str:
        actions = ["search", "recs", "analyze", "like",
                   "comment", "follow", "scroll"]
        return self.ucb_pick(bot, "tt_action", actions)

    def tiktok_topic(self, bot: str,
                     topics: list[str]) -> str:
        best = self.analyst.best_topic(bot)
        if best and best in topics:
            if random.random() < 0.75:
                return best
        return self.ucb_pick(bot, "tt_topic", topics)

    # ---------- trading ----------

    def trading_direction(self, bot: str,
                          detected: str | None) -> str:
        best, avg = self.analyst.best_direction(bot)
        if detected in ("buy", "sell"):
            if best and avg > 0 and random.random() < 0.5:
                return best
            return detected
        if best:
            return best
        return random.choice(["buy", "sell"])


strategist = Strategist()
