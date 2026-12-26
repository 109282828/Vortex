from __future__ import annotations
import asyncio, base64, hashlib, json, time
from pathlib import Path
from typing import Optional, Callable, Awaitable
from playwright.async_api import async_playwright, BrowserContext, Page
from config.store import app_dir, fingerprint
from core.logger import get_logger
from core.stealth import make_profile, stealth_script, Profile

log = get_logger("vortex.browser")

class BotBrowser:
    def __init__(self, account_id: str, headless: bool = False):
        self.account_id = account_id
        self.headless = headless
        self.profile: Profile = make_profile(account_id)
        self._pw = None
        self._browser = None
        self._context: Optional[BrowserContext] = None
        self.page: Optional[Page] = None
        self._cdp = None
        self._on_frame: Optional[Callable[[str], Awaitable[None]]] = None
        self._stream_task: Optional[asyncio.Task] = None
        self._closed = False

    @property
    def profile_dir(self) -> Path:
        h = hashlib.sha256(self.account_id.encode()).hexdigest()[:12]
        p = app_dir() / "profiles" / h
        p.mkdir(parents=True, exist_ok=True)
        return p

    async def start(self) -> None:
        self._pw = await async_playwright().start()
        fp = fingerprint(self.account_id)
        args = [
            f"--device-name={fp['device_name']}",
            "--disable-blink-features=AutomationControlled",
            "--no-first-run",
            "--no-default-browser-check",
            "--disable-features=IsolateOrigins,site-per-process",
            "--lang=" + self.profile.locale,
        ]
        self._context = await self._pw.chromium.launch_persistent_context(
            user_data_dir=str(self.profile_dir),
            headless=self.headless,
            args=args,
            user_agent=self.profile.user_agent,
            viewport=self.profile.viewport,
            screen=self.profile.screen,
            locale=self.profile.locale,
            timezone_id=self.profile.timezone,
            ignore_https_errors=True,
        )
        await self._context.add_init_script(stealth_script(self.profile))
        self._browser = self._context.browser
        self.page = self._context.pages[0] if self._context.pages else \
            await self._context.new_page()
        log.info("[%s] browser started, %s", self.account_id,
                 self.profile.user_agent[:32])

    async def attach_screencast(self, cb: Callable[[str], Awaitable[None]],
                                quality: int = 55, fps: int = 8) -> None:
        """CDP screencast → base64 JPEG на callback (живой поток в UI)."""
        if not self.page:
            raise RuntimeError("page not ready")
        self._on_frame = cb
        self._cdp = await self._context.new_cdp_session(self.page)
        await self._cdp.send("Page.startScreencast", {
            "format": "jpeg", "quality": quality,
            "maxWidth": self.profile.viewport["width"],
            "maxHeight": self.profile.viewport["height"],
            "everyNthFrame": max(1, 60 // max(1, fps)),
        })

        async def _pump(event):
            if event.get("data"):
                await cb(event["data"])

        self._cdp.on("Page.screencastFrame", _pump)

    async def goto(self, url: str, wait: str = "domcontentloaded",
                   timeout: int = 45000) -> None:
        assert self.page
        await self.page.goto(url, wait_until=wait, timeout=timeout)

    async def shot_png(self) -> bytes:
        assert self.page
        return await self.page.screenshot(type="png")

    async def close(self) -> None:
        self._closed = True
        try:
            if self._cdp:
                try:
                    await self._cdp.send("Page.stopScreencast")
                except Exception:
                    pass
                await self._cdp.detach()
        except Exception as e:
            log.warning("[%s] cdp detach: %s", self.account_id, e)
        try:
            if self._context:
                await self._context.close()
        except Exception as e:
            log.warning("[%s] ctx close: %s", self.account_id, e)
        try:
            if self._pw:
                await self._pw.stop()
        except Exception:
            pass
        log.info("[%s] browser closed", self.account_id)
