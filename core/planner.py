from __future__ import annotations
import time
from core.tiktok import schedule as sched


class Planner:
    """Решает, что бот должен делать прямо сейчас."""

    # ---------- TikTok ----------

    def tiktok_decision(self, state: dict, cfg: dict) -> str:
        if sched.in_sleep_window():
            return "wait"
        if not state.get("warmed"):
            if time.time() - state.get("entered_at", 0) < 24 * 3600:
                return "warmup"
            return "active"
        mode, _ = sched.current_block()
        if mode in ("rest", "sleep"):
            return "wait"
        if mode == "mixed":
            mode = sched.mixed_submode()
        return mode or "recs"

    # ---------- Trading ----------

    def trading_decision(self, cfg: dict, state: dict) -> str:
        trades = state.get("trades") or []
        if trades:
            last_ts = max(t.get("ts", 0) for t in trades)
            # пауза между сделками 8–45 сек, плюс если только что
            # была сделка — подождать
            if time.time() - last_ts < 6:
                return "wait"
        bal = state.get("balance") or 0.0
        if bal is not None and bal <= 0:
            return "trade"  # демо-пополнение сработает внутри
        return "trade"


planner = Planner()
