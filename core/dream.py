from __future__ import annotations
import json, time
from core.logger import get_logger
from core.memory import get_memory
from core.analyst import analyst
from core.mind import mind

log = get_logger("vortex.dream")


class Dream:
    """Ночной анализ: что сработало, что нет, план на завтра."""

    def __init__(self, mem=None):
        self.mem = mem or get_memory()
        self.analyst = analyst

    def run(self, bot: str, kinds: list[str]) -> dict:
        report = {"bot": bot, "ts": time.time(), "kinds": {}}
        for kind in kinds:
            try:
                scores = self.analyst.action_scores(bot, kind)
                rate = self.analyst.success_rate(bot, kind)
                report["kinds"][kind] = {
                    "scores": scores,
                    "success_rate": round(rate, 3),
                }
            except Exception as e:
                report["kinds"][kind] = {"error": str(e)}
        try:
            self.mem.kv_set(f"dream:{bot}", report)
        except Exception:
            pass
        log.info("dream: %s", bot)
        return report

    def last(self, bot: str) -> dict:
        return self.mem.kv_get(f"dream:{bot}", {}) or {}


dream = Dream()
