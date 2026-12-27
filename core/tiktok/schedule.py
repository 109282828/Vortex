from __future__ import annotations
import random, datetime
from zoneinfo import ZoneInfo
from typing import Optional

MSK = ZoneInfo("Europe/Moscow")


def now_msk() -> datetime.datetime:
    return datetime.datetime.now(MSK)


def in_sleep_window(dt: datetime.datetime | None = None) -> bool:
    dt = dt or now_msk()
    h = dt.hour + dt.minute / 60.0
    return h >= 23.0 or h < 3.0


def active_seconds_today(dt: datetime.datetime | None = None) -> int:
    dt = dt or now_msk()
    if in_sleep_window(dt):
        return 0
    if dt.hour >= 3:
        secs = ((dt.hour - 3) * 3600 + dt.minute * 60 + dt.second)
    else:
        secs = 0
    return max(0, min(secs, 20 * 3600))


def current_block(dt: datetime.datetime | None = None) -> tuple[str, int]:
    dt = dt or now_msk()
    secs = active_seconds_today(dt)
    if secs == 0:
        return ("sleep", -1)
    block_len = 6 * 3600
    rest_len = 2 * 3600
    cycle = 0
    t = secs
    while t >= block_len + rest_len and cycle < 2:
        t -= (block_len + rest_len)
        cycle += 1
    if t < block_len:
        kinds = ["search", "recs", "mixed"]
        return (kinds[min(cycle, 2)], cycle)
    if cycle < 2:
        return ("rest", cycle)
    return ("mixed", 2)


def mixed_submode(dt: datetime.datetime | None = None) -> str:
    dt = dt or now_msk()
    return "search" if dt.hour % 2 == 0 else "recs"


def session_plan() -> tuple[int, int]:
    active_min = random.randint(50, 70)
    rest_min = random.randint(10, 20)
    return active_min, rest_min


def best_hours_from_stats(bot: str) -> list[int]:
    """Возвращает часы (0-23) с лучшим средним score публикаций.
    Если истории нет — пустой список."""
    try:
        from core.analyst import analyst
        buckets: dict[int, list[float]] = {}
        rows = analyst.mem.recent_events(bot=bot, kind="publish", limit=500)
        for r in rows:
            ts = r.get("ts") or 0
            if not ts:
                continue
            h = datetime.datetime.fromtimestamp(ts, MSK).hour
            buckets.setdefault(h, []).append(float(r.get("score") or 0.0))
        if not buckets:
            return []
        ranked = sorted(
            buckets.items(),
            key=lambda kv: (sum(kv[1]) / len(kv[1]), len(kv[1])),
            reverse=True)
        return [h for h, _ in ranked[:3]]
    except Exception:
        return []


def should_publish_now(posted_today: int, cfg: dict,
                       bot: str = "", dt: datetime.datetime | None = None) -> bool:
    dt = dt or now_msk()
    ppd = cfg.get("posts_per_day") or [4, 5]
    if isinstance(ppd, (int, float)):
        lo = hi = int(ppd)
    else:
        lo = int(ppd[0])
        hi = int(ppd[-1])
    if posted_today >= hi:
        return False
    if posted_today < lo:
        return True
    best = best_hours_from_stats(bot) if bot else []
    if best:
        if dt.hour in best:
            return True
        return 8 <= dt.hour <= 22 and (dt.minute % 30 == 0) and random.random() < 0.3
    return 12 <= dt.hour <= 14 or 19 <= dt.hour <= 22
