from __future__ import annotations
import os, sys, tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import pytest


def test_memory_roundtrip(tmp_path, monkeypatch):
    monkeypatch.setenv("APPDATA", str(tmp_path))
    from core.memory import Memory
    mem = Memory(tmp_path / "memory.sqlite")
    mem.record_event("bot1", "trade", "buy", "ok", 1.0,
                     {"dir": "buy"})
    mem.add_lesson("trading:bot1", "timeout", "longer_backoff",
                   "bot1")
    assert mem.best_fix("trading:bot1") == "longer_backoff"
    mem.kv_set("k", {"a": 1})
    assert mem.kv_get("k") == {"a": 1}
    rows = mem.recent_events(bot="bot1")
    assert rows and rows[0]["action"] == "buy"
    mem.close()


def test_analytics_kpi(tmp_path, monkeypatch):
    monkeypatch.setenv("APPDATA", str(tmp_path))
    from core.memory import Memory
    from core.analytics import analytics as ana
    mem = Memory(tmp_path / "memory.sqlite")
    ana.mem = mem
    ana._kpi_cache = None
    mem.record_event("bot1", "publish", "topic1", "ok", 1.0,
                     {"topic": "topic1"})
    mem.record_event("bot1", "trade", "buy", "ok", 1.0,
                     {"dir": "buy"})
    k = ana.kpi(manager=None, force=True)
    assert k["posts_today"] >= 0
    assert k["trades"] == 1
    assert ana.analyst_best_topic("bot1") in (None, "topic1")
    mem.close()


def test_timeseries_structure(tmp_path, monkeypatch):
    monkeypatch.setenv("APPDATA", str(tmp_path))
    from core.memory import Memory
    from core.analytics import analytics as ana
    mem = Memory(tmp_path / "memory.sqlite")
    ana.mem = mem
    mem.record_event("bot1", "trade", "buy", "ok", 1.0)
    ts = ana.timeseries(7)
    assert set(ts.keys()) >= {"labels", "events", "trades",
                              "posts", "errors"}
    assert len(ts["labels"]) == 7
    mem.close()


def test_guard_sanitize(tmp_path, monkeypatch):
    monkeypatch.setenv("APPDATA", str(tmp_path))
    from core.security import guard as g
    g.backup("test")
    n = g.sanitize_log_file()
    assert isinstance(n, int)
    assert g.is_dangerous("switch to real") is True
    assert g.is_dangerous("publish video") is False


def test_agent_plan():
    from core.agent import agent
    steps = agent._plan("опубликуй видео")
    assert steps and steps[0]["tool"] == "tiktok_analyze"
    steps2 = agent._plan("сделай сделку")
    assert steps2 and steps2[0]["tool"] == "trading_trade"
    steps3 = agent._plan("запусти ботов")
    assert steps3 and steps3[0]["tool"] == "bot_start"


@pytest.mark.asyncio
async def test_agent_memory_tool():
    from core.agent import agent
    res = await agent._execute(
        {"tool": "memory_query", "args": {"limit": 5}})
    assert res["ok"] is True
    assert "items" in res
