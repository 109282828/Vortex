from __future__ import annotations
import time
from core.tiktok import schedule as sched
from core.curiosity import curiosity


class Planner:
    def tiktok_decision(self, bot_id: str, state: dict,
                        cfg: dict) -> str:
        if sched.in_sleep_window():
            return "wait"
        if not state.get("warmed"):
            if time.time() - state.get("entered_at", 0) \
                    < 24 * 3600:
                return "warmup"
            return "active"
        mode, _ = sched.current_block()
        if mode in ("rest", "sleep"):
            return "wait"
        if mode == "mixed":
            mode = sched.mixed_submode()
        if curiosity.maybe_explore():
            return "explore"
        return mode or "recs"

    def trading_decision(self, bot_id: str, cfg: dict,
                         state: dict) -> str:
        trades = state.get("trades") or []
        if trades:
            last_ts = max(t.get("ts", 0) for t in trades)
            if time.time() - last_ts < 6:
                return "wait"
        return "trade"


planner = Planner()
