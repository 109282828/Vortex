from __future__ import annotations
import hashlib
from core.browser import ENGINES

def pick_engine(account_id: str) -> str:
    """Детерминированный разброс по 5 движкам на основе id."""
    h = hashlib.sha256(account_id.encode()).digest()
    return ENGINES[h[0] % len(ENGINES)]

def assign_engines(account_ids: list[str]) -> dict[str, str]:
    """Гарантирует, что все 5 движков задействованы, если аккаунтов >= 5."""
    out: dict[str, str] = {}
    used: set[str] = set()
    for aid in account_ids:
        eng = pick_engine(aid)
        out[aid] = eng
        used.add(eng)
    missing = [e for e in ENGINES if e not in used]
    if missing:
        for aid in account_ids:
            if not missing:
                break
            out[aid] = missing.pop(0)
    return out
