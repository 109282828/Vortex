from __future__ import annotations
import asyncio, os, sys, tempfile, time
from pathlib import Path

# добавляем корень проекта в путь
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import pytest

from core.stealth import make_profile, stealth_script, gauss_pause, \
    human_move_path
from core.recovery import Retry, Healing, heal
from core.browser import EnginePool, ENGINES
from core.browser_selector import pick_engine, assign_engines
from core.tiktok import schedule as sched
from core.voice import VoiceEngine
from core.selectors import SelectorRegistry, DEFAULT_SELECTORS
from config import store as cfg_store

# ---------- stealth ----------

def test_profile_deterministic():
    p1 = make_profile("acc1")
    p2 = make_profile("acc1")
    assert p1.user_agent == p2.user_agent
    assert p1.viewport == p2.viewport

def test_profile_different_seeds():
    p1 = make_profile("acc1")
    p2 = make_profile("acc2")
    assert p1.seed != p2.seed

def test_stealth_script_contains_seed():
    p = make_profile("acc-x")
    js = stealth_script(p)
    assert "acc-x" in js
    assert "webdriver" in js
    assert "webgl_vendor" in js

def test_gauss_pause_range():
    for _ in range(50):
        v = gauss_pause(2000, 45000, 0.35)
        assert 2.0 <= v <= 45.0

def test_bezier_path_bounds():
    path = human_move_path((0, 0), (500, 400))
    assert len(path) >= 18
    assert all(-50 <= x <= 600 and -50 <= y <= 500 for x, y in path)

# ---------- recovery ----------

def test_retry_eventually_succeeds():
    calls = {"n": 0}

    @Retry(where="test", tries=3, base=0.01)
    def flaky():
        calls["n"] += 1
        if calls["n"] < 3:
            raise RuntimeError("boom")
        return "ok"

    assert flaky() == "ok"
    assert calls["n"] == 3

def test_retry_gives_up():
    @Retry(where="test2", tries=2, base=0.01)
    def always_fail():
        raise ValueError("nope")

    with pytest.raises(ValueError):
        always_fail()

def test_healing_learns():
    h = Healing()
    h.learn("where1", "TypeError: x", "fix1")
    assert h.suggest("where1") == "fix1"
    h.learn("where1", "TypeError: x", "fix2")
    assert h.suggest("where1") == "fix2"

# ---------- engines ----------

def test_pool_rotates():
    pool = EnginePool(["a", "b", "c"])
    assert [pool.next_engine() for _ in range(6)] == \
        ["a", "b", "c", "a", "b", "c"]

def test_pick_engine_deterministic():
    assert pick_engine("acc-1") == pick_engine("acc-1")

def test_assign_engines_covers_all():
    ids = [f"acc-{i}" for i in range(10)]
    out = assign_engines(ids)
    assert set(out.values()) == set(ENGINES)

# ---------- schedule ----------

def test_sleep_window():
    import datetime
    msk = sched.MSK
    d = datetime.datetime(2024, 1, 1, 23, 30, tzinfo=msk)
    assert sched.in_sleep_window(d)
    d2 = datetime.datetime(2024, 1, 1, 12, 0, tzinfo=msk)
    assert not sched.in_sleep_window(d2)

def test_current_block_returns_known():
    mode, block = sched.current_block()
    assert mode in ("search", "recs", "mixed", "rest", "sleep")
    assert block >= -1

def test_session_plan_bounds():
    for _ in range(20):
        active, rest = sched.session_plan()
        assert 50 <= active <= 70
        assert 10 <= rest <= 20

# ---------- voice ----------

def test_voice_synth_fallback(tmp_path):
    eng = VoiceEngine()
    out = tmp_path / "v.wav"
    path = eng.synth("привет мир", out)
    assert path is not None
    assert path.exists()
    assert path.stat().st_size > 0

def test_voice_silence_fallback(tmp_path):
    eng = VoiceEngine()
    out = tmp_path / "sil.wav"
    eng._silence(out, seconds=0.5)
    assert out.exists()
    assert out.stat().st_size > 1000

# ---------- selectors ----------

def test_selector_registry_roundtrip(tmp_path):
    reg = SelectorRegistry(tmp_path)
    assert "tiktok" in reg.data
    assert reg.list_for("tiktok", "like_btn")
    reg.add("tiktok", "like_btn", ".my-custom-like")
    assert reg.list_for("tiktok", "like_btn")[0] == ".my-custom-like"

def test_selector_persist(tmp_path):
    reg = SelectorRegistry(tmp_path)
    reg.add("trading", "buy_btn", "#my-buy")
    reg2 = SelectorRegistry(tmp_path)
    assert "#my-buy" in reg2.list_for("trading", "buy_btn")

# ---------- config ----------

def test_config_roundtrip(tmp_path, monkeypatch):
    monkeypatch.setenv("APPDATA", str(tmp_path))
    data = cfg_store.load()
    assert "tiktok" in data
    data["tiktok"]["topics"] = ["test"]
    cfg_store.save(data)
    data2 = cfg_store.load()
    assert data2["tiktok"]["topics"] == ["test"]

def test_config_secret_encryption(tmp_path, monkeypatch):
    monkeypatch.setenv("APPDATA", str(tmp_path))
    data = cfg_store.load()
    data["trading"]["password"] = "secret123"
    cfg_store.save(data)
    raw = cfg_store.config_path().read_text("utf-8")
    assert "secret123" not in raw        # зашифровано
    data2 = cfg_store.load()
    assert data2["trading"]["password"] == "secret123"

# ---------- browser smoke (опционально, если есть playwright) ----------

@pytest.mark.asyncio
async def test_browser_start_close(tmp_path, monkeypatch):
    try:
        from core.browser import BotBrowser
    except Exception:
        pytest.skip("playwright not installed")
    monkeypatch.setenv("APPDATA", str(tmp_path))
    br = BotBrowser("smoke", headless=True, engine="chromium")
    try:
        await br.start()
        assert br.page is not None
        await br.goto("about:blank")
        png = await br.shot_png()
        assert len(png) > 100
    finally:
        await br.close()
