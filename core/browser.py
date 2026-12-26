from __future__ import annotations
import asyncio, base64, hashlib, os, random, shutil, time
from pathlib import Path
from typing import Optional, Callable, Awaitable
from playwright.async_api import async_playwright, BrowserContext, Page
from config.store import app_dir, fingerprint
from core.logger import get_logger
from core.stealth import make_profile, stealth_script, Profile

log = get_logger("vortex.browser")

# --- пять движков (Edge выкинут, добавлена Opera) ---
ENGINES = ["chromium", "firefox", "webkit", "opera", "brave"]

# типовые пути установки branded-Chromium на Windows
EXEC_PATHS = {
    "opera": [
        r"C:\Users\%USERNAME%\AppData\Local\Programs\Opera\opera.exe",
        r"C:\Program Files\Opera\opera.exe",
        r"C:\Program Files (x86)\Opera\opera.exe",
    ],
    "brave": [
        r"C:\Program Files\BraveSoftware\Brave-Browser\Application\brave.exe",
        r"C:\Program Files (x86)\BraveSoftware\Brave-Browser\Application\brave.exe",
    ],
}

def _expand(p: str) -> str:
    return os.path.expandvars(p)

def _find_exec(engine: str) -> Optional[str]:
    for p in EXEC_PATHS.get(engine, []):
        real = _expand(p)
        if Path(real).exists():
            return real
    return None

class EnginePool:
    """Раздаёт движки ботам поровну, с ротацией."""
    def __init__(self, engines: list[str] = None):
        self.engines = engines or ENGINES
        self._cursor = 0
        self._warmed: set[str] = set()

    def next_engine(self) -> str:
        eng = self.engines[self._cursor % len(self.engines)]
        self._cursor += 1
        return eng

    def available(self) -> list[str]:
        out = []
        for e in self.engines:
            if e in ("chromium", "firefox", "webkit"):
                out.append(e)
            elif _find_exec(e):
                out.append(e)
            else:
                log.warning("engine %s not installed, skipped", e)
        return out

    def mark_warm(self, engine: str) -> None:
        self._warmed.add(engine)

    def warmed(self) -> set[str]:
        return set(self._warmed)

# глобальный пул
pool = EnginePool()

class BotBrowser:
    def __init__(self, account_id: str, headless: bool = False,
                 engine: Optional[str] = None,
                 proxy: Optional[dict] = None):
        self.account_id = account_id
        self.headless = headless
        self.engine = engine or pool.next_engine()
        self.proxy = proxy
        self.profile: Profile = make_profile(f"{account_id}:{self.engine}")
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
        h = hashlib.sha256(
            f"{self.account_id}:{self.engine}".encode()).hexdigest()[:12]
        p = app_dir() / "profiles" / self.engine / h
        p.mkdir(parents=True, exist_ok=True)
        return p

    # ---------- launch ----------

    async def _launch(self):
        pw = self._pw
        eng = self.engine

        common_args = [
            "--disable-blink-features=AutomationControlled",
            "--no-first-run",
            "--no-default-browser-check",
            "--disable-features=IsolateOrigins,site-per-process",
            f"--lang={self.profile.locale}",
        ]
        kw = dict(
            headless=self.headless,
            viewport=self.profile.viewport,
            locale=self.profile.locale,
            ignore_https_errors=True,
        )
        if self.proxy:
            kw["proxy"] = self.proxy

        if eng == "chromium":
            kw.update(user_agent=self.profile.user_agent,
                      screen=self.profile.screen,
                      timezone_id=self.profile.timezone,
                      args=common_args)
            return await pw.chromium.launch_persistent_context(
                str(self.profile_dir), **kw)

        if eng == "firefox":
            kw.update(user_agent=self.profile.user_agent,
                      timezone_id=self.profile.timezone,
                      args=[])
            return await pw.firefox.launch_persistent_context(
                str(self.profile_dir), **kw)

        if eng == "webkit":
            kw.update(user_agent=self.profile.user_agent,
                      timezone_id=self.profile.timezone)
            return await pw.webkit.launch_persistent_context(
                str(self.profile_dir), **kw)

        # opera / brave — branded Chromium через executable_path
        exe = _find_exec(eng)
        if not exe:
            log.warning("[%s] %s not found, fallback → chromium",
                        self.account_id, eng)
            self.engine = "chromium"
            kw.update(user_agent=self.profile.user_agent,
                      screen=self.profile.screen,
                      timezone_id=self.profile.timezone,
                      args=common_args)
            return await pw.chromium.launch_persistent_context(
                str(self.profile_dir), **kw)

        kw.update(user_agent=self.profile.user_agent,
                  screen=self.profile.screen,
                  timezone_id=self.profile.timezone,
                  args=common_args,
                  executable_path=exe)
        return await pw.chromium.launch_persistent_context(
            str(self.profile_dir), **kw)

    async def start(self) -> None:
        self._pw = await async_playwright().start()
        fp = fingerprint(self.account_id)
        log.info("[%s] engine=%s device=%s",
                 self.account_id, self.engine, fp["device_name"])
        self._context = await self._launch()
        await self._context.add_init_script(stealth_script(self.profile))
        self._browser = self._context.browser
        self.page = self._context.pages[0] if self._context.pages else \
            await self._context.new_page()
        pool.mark_warm(self.engine)
        log.info("[%s] browser started (%s), ua=%s",
                 self.account_id, self.engine,
                 self.profile.user_agent[:32])

    # ---------- screencast ----------

    async def attach_screencast(self, cb: Callable[[str], Awaitable[None]],
                                quality: int = 55, fps: int = 8) -> None:
        if not self.page:
            raise RuntimeError("page not ready")
        self._on_frame = cb
        try:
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
        except Exception as e:
            log.warning("[%s] screencast unavailable on %s: %s",
                        self.account_id, self.engine, e)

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
        log.info("[%s] browser closed (%s)", self.account_id, self.engine)
