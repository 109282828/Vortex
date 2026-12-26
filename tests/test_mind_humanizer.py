from __future__ import annotations
import sys, time
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import pytest


def test_humanizer_pause_range():
    from core.humanizer import Humanizer
    h = Humanizer("test")
    for _ in range(30):
        p = h.pause(0.4, 2.5)
        assert 0.1 <= p <= 10.0


def test_humanizer_mouse_path():
    from core.humanizer import Humanizer
    h = Humanizer("test")
    path = h.mouse_path((0, 0), (500, 400))
    assert len(path) >= 22
    assert all(-100 <= x <= 600 and -100 <= y <= 500 for x, y in path)


def test_humanizer_fatigue():
    from core.humanizer import Humanizer
    h = Humanizer("test")
    h.state.fatigue = 0.95
    rest = h.rest_if_needed()
    assert rest > 0
    assert h.state.fatigue < 0.95


def test_mind_goal_progress(tmp_path, monkeypatch):
    monkeypatch.setenv("APPDATA", str(tmp_path))
    from core.memory import Memory
    from core.mind import Mind
    mem = Memory(tmp_path / "memory.sqlite")
    m = Mind(mem)
    m.set_goal("bot1", "trade", "успешные сделки", target=3)
    mem.record_event("bot1", "trade", "buy", "ok", 1.0)
    mem.record_event("bot1", "trade", "buy", "ok", 1.0)
    p = m.progress("bot1", "trade")
    assert p["has_goal"] is True
    assert p["reached"] == 2
    assert p["target"] == 3
    assert 0 < p["progress"] < 1
    mem.close()


def test_mind_hypothesis(tmp_path, monkeypatch):
    monkeypatch.setenv("APPDATA", str(tmp_path))
    from core.memory import Memory
    from core.mind import Mind
    mem = Memory(tmp_path / "memory.sqlite")
    m = Mind(mem)
    for _ in range(10):
        mem.record_event("bot1", "trade", "buy", "ok", 1.0)
    h = m.hypothesis("bot1", "trade", "buy")
    assert h["samples"] == 10
    assert h["prob_ok"] > 0.7
    mem.close()


def test_mind_choose_returns_action():
    from core.mind import Mind
    from core.memory import Memory
    m = Mind(Memory())
    a = m.choose("bot1", "tt_action", ["like", "comment", "scroll"])
    assert a in ("like", "comment", "scroll")


def test_mind_critique():
    from core.mind import Mind
    from core.memory import Memory
    mem = Memory()
    m = Mind(mem)
    for _ in range(5):
        mem.record_event("b", "trade", "buy", "ok", 1.0)
    c = m.critique("b", "trade")
    assert c["verdict"] in ("good", "ok", "bad", "no_data")
