from __future__ import annotations
import asyncio, json, random, re, time
from pathlib import Path
from typing import Optional, Callable, Awaitable
from core.logger import get_logger
from core.browser import BotBrowser
from core.recovery import heal
from core.selectors import SelectorRegistry
from core.captcha import CaptchaSolver
from core.captcha_external import ExternalSolver
from core.stealth import (gauss_pause, human_click, human_move,
                          human_scroll, human_type, human_delay)
from ui.pages.screen_page import bus as frame_bus

log = get_logger("vortex.trading")

class TradingBot:
    def __init__(self, account_id: str, cfg: dict, browser: BotBrowser,
                 state_dir: Path, creds: dict,
                 ask_code: Optional[Callable[[str], Awaitable[str]]] = None,
                 selectors: Optional[SelectorRegistry] = None,
                 captcha_cfg: Optional[dict] = None):
        self.account_id = account_id
        self.cfg = cfg
        self.browser = browser
        self.state_dir = state_dir
        self.creds = creds
        self.ask_code = ask_code
        self.selectors = selectors or SelectorRegistry(state_dir)
        self.state_file = state_dir / f"trading_{account_id}.json"
        self.state = self._load_state()
        self._stop = False
        self._last_trade_ts = 0.0
        self._where = f"trading:{account_id}"
        self._captcha: Optional[CaptchaSolver] = None
        self._captcha_cfg = captcha_cfg or {}

    def _load_state(self) -> dict:
        if self.state_file.exists():
            try:
                return json.loads(self.state_file.read_text("utf-8"))
            except Exception:
                pass
        return {"lessons": [], "trades": [], "balance": 0.0,
                "demo": True, "logged_in": False}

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
                             ask_code=self.ask_code,
                             external_solver=ext)

    async def run(self) -> None:
        await self.browser.start()
        await self._attach_stream()
        self._captcha = self._make_captcha()
        log.info("[%s] trading bot up", self.account_id)
        try:
            await self._login_flow()
            while not self._stop:
                try:
                    await self._recover()
                    await self._guard_captcha()
                    await self._trade_tick()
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
            await asyncio.sleep(gauss_pause(4000, 12000, 0.4))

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
        log.error("[%s] trade tick
