from __future__ import annotations
import random, datetime
from zoneinfo import ZoneInfo

MSK = ZoneInfo("Europe/Moscow")

def now_msk() -> datetime.datetime:
    return datetime.datetime.now(MSK)

def in_sleep_window(dt: datetime.datetime | None = None) -> bool:
    """Сон 23:00–03:00 МСК строго."""
    dt = dt or now_msk()
    h = dt.hour + dt.minute / 60.0
    return h >= 23.0 or h < 3.0

def active_seconds_today(dt: datetime.datetime | None = None) -> int:
    dt = dt or now_msk()
    if in_sleep_window(dt):
        return 0
    # активное окно 03:00–23:00 = 20 ч
    if dt.hour >= 3:
        secs = (dt.hour - 3) * 3600 + dt.minute * 60 + dt.second
    else:
        secs = 0
    return max(0, min(secs, 20 * 3600))

def current_block(dt: datetime.datetime | None = None) -> tuple[str, int]:
    """Возвращает (тип, номер блока). 3 блока по 6 ч + 2 ч отдыха."""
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
    return ("rest", cycle)

def mixed_submode(dt: datetime.datetime | None = None) -> str:
    """В mixed-блоке каждый час чередуем search ↔ recs."""
    dt = dt or now_msk()
    return "search" if dt.hour % 2 == 0 else "recs"

def session_plan() -> tuple[int, int]:
    """~1 ч активности → отдых 10–20 мин."""
    active_min = random.randint(50, 70)
    rest_min = random.randint(10, 20)
    return active_min, rest_min

def should_publish_now(posted_today: int, cfg: dict) -> bool:
    lo, hi = cfg["posts_per_day"]
    if posted_today >= hi:
        return False
    if posted_today < lo:
        return True
    # лучшее время — 12:00–14:00 и 19:00–22:00 МСК
    h = now_msk().hour
    return 12 <= h <= 14 or 19 <= h <= 22
