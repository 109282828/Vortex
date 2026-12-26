from __future__ import annotations
from core.logger import get_logger
from core.memory import get_memory
from core.analyst import analyst

log = get_logger("vortex.learner")


class Learner:
    def __init__(self, mem=None):
        self.mem = mem or get_memory()
        self.analyst = analyst

    def action(self, bot: str, kind: str, action: str,
               outcome: str, score: float = 0.0,
               meta: dict | None = None) -> None:
        self.mem.record_event(bot, kind, action, outcome,
                              score, meta)

    def publish(self, bot: str, topic: str, ok: bool,
                score: float = 0.0,
                meta: dict | None = None) -> None:
        m = dict(meta or {})
        m["topic"] = topic
        self.mem.record_event(bot, "publish", topic,
                              "ok" if ok else "fail",
                              score, m)

    def trade(self, bot: str, direction: str, ok: bool,
              score: float = 0.0,
              meta: dict | None = None) -> None:
        m = dict(meta or {})
        m["dir"] = direction
        self.mem.record_event(bot, "trade", direction,
                              "ok" if ok else "fail",
                              score, m)

    def selector(self, bot: str, domain: str, key: str,
                 ok: bool) -> None:
        self.mem.record_event(
            bot, "selector", key,
            "ok" if ok else "fail", 1.0 if ok else 0.0,
            {"domain": domain})

    def lesson(self, bot: str, where: str, error: str,
               fix: str, weight: float = 1.0) -> None:
        self.mem.add_lesson(where, error, fix, bot, weight)

    def recap(self, bot: str) -> dict:
        return {
            "tt_action": self.analyst.action_scores(
                bot, "tt_action"),
            "success_tt": self.analyst.success_rate(
                bot, "tt_action"),
            "best_topic": self.analyst.best_topic(bot),
            "best_time": self.analyst.best_time_bucket(bot),
            "best_dir": self.analyst.best_direction(bot),
        }


learner = Learner()
