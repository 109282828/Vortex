from __future__ import annotations
import asyncio, math, random, time
from dataclasses import dataclass, field
from typing import Optional
from core.logger import get_logger

log = get_logger("vortex.humanizer")


@dataclass
class HumanState:
    energy: float = 1.0
    focus: float = 1.0
    fatigue: float = 0.0
    last_action_ts: float = 0.0
    actions_today: int = 0
    mistakes_today: int = 0
    mood: float = 0.0
    distractions: int = 0
    sessions: int = 0


class Humanizer:
    """Микроповедение: паузы, микродвижения, усталость,
    отвлечения, ошибки и самокоррекция."""

    def __init__(self, seed: str = "vortex"):
        self.rng = random.Random(hash(seed) & 0xFFFFFFFF)
        self.state = HumanState()
        self._session_start = time.time()

    # ---------- усталость/энергия ----------

    def tick(self) -> None:
        now = time.time()
        dt = max(0.0, now - (self.state.last_action_ts or now))
        self.state.last_action_ts = now
        self.state.fatigue = min(1.0, self.state.fatigue + dt * 0.00002)
        self.state.energy = max(0.2, 1.0 - self.state.fatigue * 0.8)
        if self.rng.random() < 0.002:
            self.state.focus = max(0.4, self.state.focus - 0.05)
        if self.state.fatigue > 0.7 and self.rng.random() < 0.01:
            self.state.focus = min(1.0, self.state.focus + 0.05)

    def rest_if_needed(self) -> float:
        if self.state.fatigue > 0.75:
            self.state.fatigue = max(0.0, self.state.fatigue - 0.4)
            self.state.focus = 1.0
            self.state.energy = 1.0
            return self.rng.uniform(20, 60)
        return 0.0

    # ---------- паузы ----------

    def pause(self, lo: float = 0.4, hi: float = 2.5) -> float:
        self.tick()
        base = self.rng.uniform(lo, hi)
        fat = 1.0 + self.state.fatigue * 0.8
        return max(0.1, base * fat)

    def micro_pause(self) -> float:
        return self.rng.uniform(0.02, 0.18)

    # ---------- мышь ----------

    def mouse_path(self, start: tuple[float, float],
                   end: tuple[float, float]) -> list[tuple[float, float]]:
        steps = self.rng.randint(22, 58)
        dx, dy = end[0] - start[0], end[1] - start[1]
        perp = (-dy, dx)
        n = math.hypot(*perp) or 1.0
        perp = (perp[0] / n, perp[1] / n)
        span = math.hypot(dx, dy)
        b1 = self.rng.uniform(0.1, 0.5) * self.rng.choice([-1, 1])
        b2 = self.rng.uniform(0.1, 0.5) * self.rng.choice([-1, 1])
        c1 = (start[0] + dx * 0.33 + perp[0] * span * b1,
              start[1] + dy * 0.33 + perp[1] * span * b1)
        c2 = (start[0] + dx * 0.66 + perp[0] * span * b2,
              start[1] + dy * 0.66 + perp[1] * span * b2)
        pts = []
        for i in range(steps + 1):
            t = i / steps
            mt = 1 - t
            x = (mt**3)*start[0] + 3*(mt**2)*t*c1[0] \
                + 3*mt*(t**2)*c2[0] + (t**3)*end[0]
            y = (mt**3)*start[1] + 3*(mt**2)*t*c1[1] \
                + 3*mt*(t**2)*c2[1] + (t**3)*end[1]
            pts.append((x, y))
        return pts

    async def move_mouse(self, page, x: int, y: int,
                         start: Optional[tuple[float, float]] = None):
        if start is None:
            start = (self.rng.randint(60, 260),
                     self.rng.randint(60, 260))
        path = self.mouse_path(start, (x, y))
        for px, py in path:
            await page.mouse.move(px, py)
            await asyncio.sleep(self.micro_pause())

    async def click(self, page, x: int, y: int,
                    miss_prob: float = 0.035):
        self.tick()
        if self.rng.random() < miss_prob + self.state.fatigue * 0.05:
            ox = x + self.rng.randint(14, 48) * \
                self.rng.choice([-1, 1])
            oy = y + self.rng.randint(10, 40) * \
                self.rng.choice([-1, 1])
            await self.move_mouse(page, ox, oy)
            await asyncio.sleep(self.pause(0.15, 0.7))
            self.state.mistakes_today += 1
        await self.move_mouse(page, x, y)
        await asyncio.sleep(self.pause(0.03, 0.12))
        await page.mouse.down()
        await asyncio.sleep(self.rng.uniform(0.05, 0.16))
        await page.mouse.up()
        await asyncio.sleep(self.pause(0.05, 0.2))

    # ---------- печать ----------

    async def type_text(self, page, text: str,
                        base: float = 0.06,
                        jitter: float = 0.03):
        self.tick()
        speed = 1.0 + self.state.fatigue * 0.6
        for ch in text:
            if self.rng.random() < 0.015:
                await asyncio.sleep(self.pause(0.2, 0.9))
            await page.keyboard.type(ch)
            await asyncio.sleep(max(0.01, self.rng.gauss(
                base * speed, jitter)))

    # ---------- скролл ----------

    async def scroll(self, page, amount: Optional[int] = None,
                     prob: float = 0.6):
        if self.rng.random() > prob:
            return
        delta = amount or self.rng.randint(120, 620) * \
            self.rng.choice([1, 1, -1])
        chunks = max(2, abs(delta) // self.rng.randint(40, 90))
        for _ in range(chunks):
            await page.mouse.wheel(
                0, delta // chunks + self.rng.randint(-8, 8))
            await asyncio.sleep(self.pause(0.02, 0.09))

    # ---------- отвлечения ----------

    async def maybe_distract(self, page) -> bool:
        if self.rng.random() < 0.03 + self.state.fatigue * 0.02:
            self.state.distractions += 1
            await self.move_mouse(
                page, self.rng.randint(200, 900),
                self.rng.randint(200, 700))
            await asyncio.sleep(self.pause(0.4, 2.0))
            return True
        return False

    # ---------- сессии ----------

    def start_session(self) -> None:
        self.state.sessions += 1
        self._session_start = time.time()

    def end_session(self) -> float:
        dur = time.time() - self._session_start
        self.state.sessions = max(0, self.state.sessions - 1)
        return dur


humanizer = Humanizer()
