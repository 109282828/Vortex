from __future__ import annotations
import random
from core.logger import get_logger

log = get_logger("vortex.curiosity")


class Curiosity:
    """Иногда пробует новое, чтобы не застрять в локальном оптимуме."""

    def __init__(self, explore_prob: float = 0.12):
        self.p = explore_prob

    def maybe_explore(self) -> bool:
        return random.random() < self.p

    def pick_new(self, options: list[str],
                 known: list[str]) -> str | None:
        unknown = [o for o in options if o not in known]
        if not unknown:
            return None
        return random.choice(unknown)


curiosity = Curiosity()
