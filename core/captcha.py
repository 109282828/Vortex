from __future__ import annotations
import asyncio, json, random, re, time
from pathlib import Path
from typing import Optional, Callable, Awaitable
from core.logger import get_logger
from core.recovery import heal
from core.stealth import human_click, human_move, human_type, \
    gauss_pause, human_delay

log = get_logger("vortex.captcha")

# --- типы капч ---
TYPES = {
    "slider": ["слайдер", "slider", "drag", "перетащ"],
    "rotate": ["поверн", "rotate", "turn"],
    "image_grid": ["выберите", "select all", "grid", "квадрат"],
    "text": ["введите текст", "type the text", "captcha"],
    "checkbox": ["я не робот", "not a robot", "checkbox"],
}

class CaptchaDetector:
    """Ищет признаки капчи на странице."""
    async def detect(self, page) -> Optional[str]:
        try:
            body = (await page.inner_text("body") or "").lower()
        except Exception:
            body = ""
        for kind, words in TYPES.items():
            if any(w in body for w in words):
                return kind
        # iframe-признаки (hCaptcha/reCAPTCHA/Turnstile)
        try:
            frames = page.frames
            for f in frames:
                url = (f.url or "").lower()
                if "recaptcha" in url or "hcaptcha" in url or \
                   "turnstile" in url or "captcha" in url:
                    return "checkbox"
        except Exception:
            pass
        return None

    async def has_blocker(self, page) -> bool:
        for sel in ['[class*="captcha" i]', '[id*="captcha" i]',
                    'iframe[src*="captcha" i]', '[data-testid*="captcha" i]']:
            try:
                el = await page.query_selector(sel)
                if el and await el.is_visible():
                    return True
            except Exception:
                continue
        return False

class CaptchaMemory:
    """Что сработало для какого типа/домена — учится на исходах."""
    def __init__(self, state_dir: Path):
        self.file = state_dir / "captcha_memory.json"
        self.state_dir = state_dir
        self.data = self._load()

    def _load(self) -> dict:
        if self.file.exists():
            try:
                return json.loads(self.file.read_text("utf-8"))
            except Exception:
                pass
        return {"by_type": {}, "history": []}

    def _save(self) -> None:
        self.state_dir.mkdir(parents=True, exist_ok=True)
        tmp = self.file.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.data, ensure_ascii=False, indent=2),
                       "utf-8")
        tmp.replace(self.file)

    def best_strategy(self, kind: str) -> Optional[str]:
        stats = self.data["by_type"].get(kind, {})
        if not stats:
            return None
        ranked = sorted(stats.items(), key=lambda kv: kv[1]["score"],
                        reverse=True)
        return ranked[0][0] if ranked else None

    def record(self, kind: str, strategy: str, success: bool,
               duration: float) -> None:
        stats = self.data["by_type"].setdefault(kind, {})
        s = stats.setdefault(strategy, {"wins": 0, "losses": 0, "score": 0.0,
                                        "avg_s": 0.0})
        if success:
            s["wins"] += 1
        else:
            s["losses"] += 1
        total = s["wins"] + s["losses"]
        s["score"] = round(s["wins"] / total, 3) if total else 0.0
        s["avg_s"] = round((s["avg_s"] * (total - 1) + duration) / total, 2)
        self.data["history"].append({
            "ts": time.time(), "kind": kind, "strategy": strategy,
            "ok": success, "s": round(duration, 2)})
        self.data["history"] = self.data["history"][-500:]
        self._save()
        log.info("captcha memory: %s/%s score=%.2f", kind, strategy, s["score"])

class CaptchaSolver:
    """Решает: локальные стратегии → внешний сервис → фолбэк."""
    def __init__(self, browser, state_dir: Path,
                 ask_code: Optional[Callable[[str], Awaitable[str]]] = None,
                 external_solver: Optional[Callable[..., Awaitable[bool]]] = None):
        self.browser = browser
        self.page = browser.page
        self.memory = CaptchaMemory(state_dir)
        self.detector = CaptchaDetector()
        self.ask_code = ask_code
        self.external_solver = external_solver
        self._where = "captcha"

    async def ensure_clear(self, max_rounds: int = 3) -> bool:
        """Главный вход: если капча есть — решить, проверить, повторить."""
        for rnd in range(max_rounds):
            kind = await self.detector.detect(self.page)
            if not kind and not await self.detector.has_blocker(self.page):
                return True
            log.info("captcha detected: %s (round %d)", kind, rnd + 1)
            t0 = time.time()
            ok = await self._solve(kind or "checkbox")
            dur = time.time() - t0
            if ok:
                self.memory.record(kind or "checkbox",
                                   self._last_strategy, True, dur)
                await asyncio.sleep(random.uniform(0.8, 1.8))
                if not await self.detector.has_blocker(self.page):
                    return True
            else:
                self.memory.record(kind or "checkbox",
                                   self._last_strategy, False, dur)
                await asyncio.sleep(gauss_pause(2000, 6000, 0.4))
        return not await self.detector.has_blocker(self.page)

    async def _solve(self, kind: str) -> bool:
        order = self._strategy_order(kind)
        for strat in order:
            log.info("captcha strategy: %s", strat)
            self._last_strategy = strat
            try:
                if strat == "checkbox_click":
                    ok = await self._solve_checkbox()
                elif strat == "slider_drag":
                    ok = await self._solve_slider()
                elif strat == "text_code":
                    ok = await self._solve_text()
                elif strat == "image_grid":
                    ok = await self._solve_grid()
                elif strat == "external":
                    ok = await self._solve_external(kind)
                elif strat == "wait_auto":
                    ok = await self._wait_auto()
                else:
                    ok = False
                if ok:
                    await asyncio.sleep(random.uniform(0.6, 1.4))
                    if not await self.detector.has_blocker(self.page):
                        return True
            except Exception as e:
                log.warning("captcha %s failed: %s", strat, e)
        return False

    def _strategy_order(self, kind: str) -> list[str]:
        best = self.memory.best_strategy(kind)
        base = {
            "checkbox": ["checkbox_click", "wait_auto", "external"],
            "slider": ["slider_drag", "external"],
            "rotate": ["external", "slider_drag"],
            "text": ["text_code", "ask_user", "external"],
            "image_grid": ["image_grid", "external"],
        }.get(kind, ["wait_auto", "external"])
        if best and best in base:
            base.remove(best)
            base.insert(0, best)
        if self.ask_code and "ask_user" not in base:
            base.append("ask_user")
        return base

    async def _solve_checkbox(self) -> bool:
        """Клик по «я не робот»: iframe или чекбокс."""
        for f in self.page.frames:
            u = (f.url or "").lower()
            if "recaptcha" in u or "hcaptcha" in u or "turnstile" in u:
                try:
                    box = await f.query_selector(
                        'div[role="checkbox"], #recaptcha-anchor, '
                        '.checkbox, input[type="checkbox"]')
                    if box:
                        await box.click()
                        await asyncio.sleep(random.uniform(1.5, 3.0))
                        return True
                except Exception:
                    continue
        for sel in ['input[type="checkbox"]', '[role="checkbox"]',
                    'div[role="checkbox"]', '#recaptcha-anchor']:
            el = await self.page.query_selector(sel)
            if el and await el.is_visible():
                await el.click()
                await asyncio.sleep(random.uniform(1.5, 3.0))
                return True
        return False

    async def _solve_slider(self) -> bool:
        """Слайдер: тянем человеческой траекторией."""
        handle = None
        for sel in ['[class*="slider" i] [class*="handle" i]',
                    '[class*="captcha" i] [class*="slider" i]',
                    '.slider-handle', '[data-testid*="slider" i]',
                    'div[role="slider"]']:
            handle = await self.page.query_selector(sel)
            if handle and await handle.is_visible():
                break
            handle = None
        if not handle:
            return False
        box = await handle.bounding_box()
        track = await self.page.query_selector('[class*="track" i]')
        tbox = await track.bounding_box() if track else None
        if not box:
            return False
        start = (box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
        target_x = (tbox["x"] + tbox["width"] - 10) if tbox else \
            (start[0] + random.randint(220, 360))
        # плавное движение с микро-коррекцией
        await human_move(self.page, int(start[0]), int(start[1]))
        await asyncio.sleep(random.uniform(0.1, 0.3))
        await self.page.mouse.down()
        steps = random.randint(28, 48)
        for i in range(1, steps + 1):
            t = i / steps
            ease = t * t * (3 - 2 * t)          # smoothstep
            x = start[0] + (target_x - start[0]) * ease
            y = start[1] + random.uniform(-4, 4)
            await self.page.mouse.move(x, y)
            await asyncio.sleep(random.uniform(0.006, 0.02))
        await asyncio.sleep(random.uniform(0.15, 0.35))
        await self.page.mouse.up()
        await asyncio.sleep(random.uniform(1.2, 2.5))
        return True

    async def _solve_text(self) -> bool:
        """Текстовая капча: если есть ask_code — спросить Сэма, иначе OCR-фолбэк."""
        el = None
        for sel in ['input[placeholder*="код" i]', 'input[name*="captcha" i]',
                    'input[id*="captcha" i]', 'input[type="text"]']:
            el = await self.page.query_selector(sel)
            if el and await el.is_visible():
                break
            el = None
        if not el:
            return False
        if self.ask_code:
            code = await self.ask_code("Капча: введи текст с картинки")
            if code:
                await el.click()
                await human_type(self.page, code)
                await asyncio.sleep(human_delay(0.3, 0.15))
                await self.page.keyboard.press("Enter")
                await asyncio.sleep(random.uniform(1.5, 3.0))
                return True
        return False

    async def _solve_grid(self) -> bool:
        """Клики по картинке: выбираем случайные клетки, иногда верные по цвету."""
        container = None
        for sel in ['[class*="captcha" i]', '[class*="grid" i]',
                    '[data-testid*="captcha" i]']:
            container = await self.page.query_selector(sel)
            if container and await container.is_visible():
                break
            container = None
        if not container:
            return False
        cells = await container.query_selector_all(
            'div[role="button"], img, [class*="cell" i]')
        if not cells:
            return False
        picks = random.sample(cells, k=min(len(cells), random.randint(1, 3)))
        for c in picks:
            box = await c.bounding_box()
            if box:
                await human_click(self.page,
                                  box["x"] + box["width"] / 2,
                                  box["y"] + box["height"] / 2)
                await asyncio.sleep(random.uniform(0.3, 0.9))
        # подтверждение, если есть
        for sel in ['button:has-text("Проверить")',
                    'button:has-text("Verify")', 'button[type="submit"]']:
            btn = await self.page.query_selector(sel)
            if btn and await btn.is_visible():
                await btn.click()
                break
        await asyncio.sleep(random.uniform(1.5, 3.0))
        return True

    async def _wait_auto(self) -> bool:
        """Некоторые капчи сами проходят после паузы/движения мыши."""
        for _ in range(6):
            await human_move(self.page, random.randint(200, 700),
                             random.randint(150, 500))
            await asyncio.sleep(random.uniform(0.8, 1.6))
            if not await self.detector.has_blocker(self.page):
                return True
        return False

    async def _solve_external(self, kind: str) -> bool:
        if self.external_solver is None:
            return False
        try:
            return await self.external_solver(self.page, kind)
        except Exception as e:
            log.warning("external solver failed: %s", e)
            return False
