from __future__ import annotations
import asyncio, random, time, json, re
from pathlib import Path
from typing import Optional
from core.logger import get_logger
from core.browser import BotBrowser
from core.recovery import heal
from core.captcha import CaptchaSolver
from core.captcha_external import ExternalSolver
from core.selectors import SelectorRegistry
from core.stealth import (gauss_pause, human_click, human_move,
                          human_scroll, human_type, human_delay)
from core.tiktok import schedule as sched
from ui.pages.screen_page import bus as frame_bus

log = get_logger("vortex.tiktok")

class TikTokBot:
    def __init__(self, account_id: str, cfg: dict, browser: BotBrowser,
                 state_dir: Path, ask_code=None, captcha_cfg=None,
                 selectors: Optional[SelectorRegistry] = None):
        self.account_id = account_id
        self.cfg = cfg
        self.browser = browser
        self.state_dir = state_dir
        self.selectors = selectors or SelectorRegistry(state_dir)
        self.state_file = state_dir / f"tiktok_{account_id}.json"
        self.state = self._load_state()
        self._stop = False
        self._gen = None
        self._where = f"tiktok:{account_id}"
        self._captcha: Optional[CaptchaSolver] = None
        self._ask_code = ask_code
        self._captcha_cfg = captcha_cfg or {}

    def _load_state(self) -> dict:
        if self.state_file.exists():
            try:
                return json.loads(self.state_file.read_text("utf-8"))
            except Exception:
                pass
        return {"entered_at": time.time(), "warmed": False,
                "posted_today": 0, "posted_date": "", "trends": [],
                "lessons": [], "last_pub_ts": 0}

    def _save_state(self) -> None:
        self.state_dir.mkdir(parents=True, exist_ok=True)
        tmp = self.state_file.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.state, ensure_ascii=False, indent=2),
                       "utf-8")
        tmp.replace(self.state_file)

    def stop(self) -> None:
        self._stop = True

    def _make_captcha(self) -> CaptchaSolver:
        ext = None
        ccfg = self._captcha_cfg
        if ccfg.get("enabled") and ccfg.get("api_key"):
            solver = ExternalSolver(
                provider=ccfg.get("provider", "2captcha"),
                api_key=ccfg.get("api_key", ""),
                timeout=int(ccfg.get("timeout_s", 180)))
            ext = solver.solve
        return CaptchaSolver(self.browser, self.state_dir,
                             ask_code=self._ask_code,
                             external_solver=ext)

    async def run(self) -> None:
        await self.browser.start()
        await self._attach_stream()
        self._captcha = self._make_captcha()
        log.info("[%s] tiktok bot up", self.account_id)
        try:
            while not self._stop:
                try:
                    await self._recover()
                    await self._guard_captcha()
                    await self._tick()
                except Exception as e:
                    await self._handle_error(e)
        finally:
            await self.browser.close()

    async def _guard_captcha(self) -> None:
        if self._captcha is None:
            return
        ok = await self._captcha.ensure_clear()
        if not ok:
            log.warning("[%s] captcha still blocking", self.account_id)
            heal.learn(self._where, "captcha_block", "wait_auto")
            await asyncio.sleep(gauss_pause(5000, 15000, 0.4))

    async def _recover(self) -> None:
        hint = heal.suggest(self._where)
        if hint == "reload_page":
            try:
                await self.browser.page.reload(
                    wait_until="domcontentloaded", timeout=30000)
                await asyncio.sleep(random.uniform(2, 4))
            except Exception:
                pass
        elif hint == "reattach_stream":
            await self._attach_stream()

    async def _handle_error(self, e: Exception) -> None:
        err = f"{type(e).__name__}: {e}"
        log.error("[%s] tick error: %s", self.account_id, err)
        self.state["lessons"].append({"ts": time.time(), "err": err[:200]})
        self.state["lessons"] = self.state["lessons"][-50:]
        self._save_state()
        msg = str(e).lower()
        if "target closed" in msg or "context" in msg:
            heal.learn(self._where, err, "rebuild_context")
            try:
                await self.browser.close()
                await self.browser.start()
                await self._attach_stream()
                self._captcha = self._make_captcha()
            except Exception as e2:
                log.error("[%s] rebuild failed: %s", self.account_id, e2)
        elif "timeout" in msg:
            heal.learn(self._where, err, "longer_backoff")
        else:
            heal.learn(self._where, err, "reload_page")
        await asyncio.sleep(random.uniform(5, 20))

    async def _attach_stream(self) -> None:
        async def on_frame(b64: str) -> None:
            frame_bus.frame.emit(f"tiktok:{self.account_id}", b64)
        try:
            await self.browser.attach_screencast(on_frame)
        except Exception as e:
            log.warning("[%s] screencast failed: %s", self.account_id, e)

    async def _tick(self) -> None:
        if sched.in_sleep_window():
            await self._sleep(seconds=300)
            return
        if not self.state["warmed"]:
            if time.time() - self.state["entered_at"] < 24 * 3600:
                await self._warmup_step()
                return
            self.state["warmed"] = True
            self._save_state()
        mode, block = sched.current_block()
        if mode in ("rest", "sleep"):
            await self._sleep(seconds=300)
            return
        if mode == "mixed":
            mode = sched.mixed_submode()
        active_min, rest_min = sched.session_plan()
        await self._activity_session(mode, active_min)
        await self._sleep(seconds=rest_min * 60)

    async def _sleep(self, seconds: float) -> None:
        end = time.time() + seconds
        while time.time() < end and not self._stop:
            await asyncio.sleep(min(5, end - time.time()))

    async def _warmup_step(self) -> None:
        page = self.browser.page
        topic = random.choice(self.cfg["topics"])
        await self._open_search(topic)
        for _ in range(random.randint(3, 7)):
            await self._guard_captcha()
            await self._watch_video(random.uniform(4, 18))
            action = random.choices(
                ["like", "comment", "follow", "scroll"],
                weights=[0.35, 0.12, 0.08, 0.45])[0]
            if action == "like":
                await self._like_current()
            elif action == "comment":
                await self._comment_current(topic)
            elif action == "follow":
                await self._follow_current()
            else:
                await human_scroll(page, prob=0.9)
            await asyncio.sleep(gauss_pause(1500, 9000, 0.5))

    async def _activity_session(self, mode: str, active_min: int) -> None:
        end = time.time() + active_min * 60
        while time.time() < end and not self._stop:
            if mode == "search":
                await self._search_round(random.choice(self.cfg["topics"]))
            elif mode == "recs":
                await self._recs_round()
            elif mode == "analyze":
                await self._analyze_trends()
            else:
                await self._recs_round()

    async def _search_round(self, topic: str) -> None:
        page = self.browser.page
        await self._open_search(topic)
        for _ in range(random.randint(4, 9)):
            await self._guard_captcha()
            await self._watch_video(random.uniform(3, 15))
            if random.random() < 0.45:
                await self._like_current()
            await human_scroll(page, prob=0.7)
            await asyncio.sleep(gauss_pause(1200, 8000, 0.5))

    async def _recs_round(self) -> None:
        page = self.browser.page
        if "tiktok.com" not in (page.url or ""):
            await self._goto_feed()
        for _ in range(random.randint(6, 14)):
            await self._guard_captcha()
            await self._watch_video(random.uniform(3, 16))
            if random.random() < 0.35:
                await self._like_current()
            if random.random() < 0.06:
                await self._comment_current(random.choice(self.cfg["topics"]))
            await human_scroll(page, prob=0.85)
            await asyncio.sleep(gauss_pause(1000, 7000, 0.5))
            await self._maybe_publish()

    async def _analyze_trends(self) -> None:
        page = self.browser.page
        topic = random.choice(self.cfg["topics"])
        await self._open_search(topic)
        collected = []
        for _ in range(random.randint(5, 10)):
            await self._guard_captcha()
            meta = await self._read_video_meta()
            if meta:
                collected.append(
