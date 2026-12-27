from __future__ import annotations
import asyncio, json, random, re, time
from pathlib import Path
from typing import Optional, Callable, Awaitable
from core.logger import get_logger
from core.browser import BotBrowser
from core.recovery import heal
from core.selectors import SelectorRegistry
from core.selector_sync import SelectorSync, default_bundles
from core.captcha import CaptchaSolver
from core.planner import planner
from core.learner import learner
from core.strategist import strategist
from core.humanizer import humanizer
from core.mind import mind
from core.dream import dream
from ui.pages.screen_page import bus as frame_bus

log = get_logger("vortex.trading")


class TradingBot:
    def __init__(self, account_id: str, cfg: dict,
                 browser: BotBrowser, state_dir: Path,
                 creds: dict,
                 ask_code: Optional[
                     Callable[[str], Awaitable[str]]] = None,
                 selectors: Optional[SelectorRegistry] = None):
        self.account_id = account_id
        self.cfg = cfg
        self.browser = browser
        self.state_dir = state_dir
        self.creds = creds
        self.ask_code = ask_code
        self.selectors = selectors or SelectorRegistry(state_dir)
        self.sel_sync = SelectorSync(state_dir, self.selectors)
        self.state_file = state_dir / f"trading_{account_id}.json"
        self.state = self._load_state()
        self._stop = False
        self._where = f"trading:{account_id}"
        self._captcha: Optional[CaptchaSolver] = None
        self._human = humanizer
        self._mind = mind
        self._mind.set_goal(self._where, "trade",
                            "успешные сделки", target=30,
                            deadline_s=24 * 3600)

    def _load_state(self) -> dict:
        if self.state_file.exists():
            try:
                return json.loads(
                    self.state_file.read_text("utf-8"))
            except Exception:
                pass
        return {"lessons": [], "trades": [], "balance": 0.0,
                "demo": True, "logged_in": False,
                "code_attempts": 0, "dream_date": "",
                "last_trade_ts": 0.0, "loss_streak": 0,
                "pause_until": 0.0, "daily_pnl": 0.0,
                "daily_date": "", "daily_trades": 0,
                "initial_balance": 0.0}

    def _save_state(self) -> None:
        self.state_dir.mkdir(parents=True, exist_ok=True)
        tmp = self.state_file.with_suffix(".tmp")
        tmp.write_text(json.dumps(
            self.state, ensure_ascii=False, indent=2), "utf-8")
        tmp.replace(self.state_file)

    def stop(self) -> None:
        self._stop = True

    def _make_captcha(self) -> CaptchaSolver:
        return CaptchaSolver(self.browser, self.state_dir,
                             ask_code=self.ask_code,
                             bot_id=self._where)

    def _preload_selectors(self, domain: str) -> None:
        bundles = default_bundles().get(domain, {})
        keys = list(bundles.keys())
        if keys:
            self.sel_sync.preload(domain, keys, bundles)

    def _reset_daily_if_needed(self) -> None:
        today = time.strftime("%Y-%m-%d")
        if self.state.get("daily_date") != today:
            self.state["daily_date"] = today
            self.state["daily_pnl"] = 0.0
            self.state["daily_trades"] = 0

    async def run(self) -> None:
        await self.browser.start()
        await self._attach_stream()
        self._captcha = self._make_captcha()
        self._preload_selectors("trading")
        self._human.start_session()
        log.info("[%s] trading bot up", self.account_id)
        try:
            await self._login_flow()
            while not self._stop:
                try:
                    await self._recover()
                    await self._guard_captcha()
                    p = self._human.rest_if_needed()
                    if p:
                        await self._sleep(p)
                    self._reset_daily_if_needed()
                    if time.time() < float(self.state.get("pause_until", 0.0)):
                        await self._sleep(5)
                        continue
                    decision = planner.trading_decision(
                        self._where, self.cfg, self.state)
                    if decision == "wait":
                        await asyncio.sleep(
                            self._human.pause(3, 9))
                        continue
                    await self._trade_tick()
                except Exception as e:
                    await self._handle_error(e)
        finally:
            self._human.end_session()
            await self.browser.close()

    async def _guard_captcha(self) -> None:
        if self._captcha is None:
            return
        ok = await self._captcha.ensure_clear()
        if not ok:
            log.warning("[%s] captcha still blocking",
                        self.account_id)
            heal.learn(self._where, "captcha_block",
                       "wait_auto")
            await asyncio.sleep(self._human.pause(4, 12))

    async def _recover(self) -> None:
        hint = heal.suggest(self._where)
        if hint == "reload_page":
            try:
                await self.browser.page.reload(
                    wait_until="domcontentloaded", timeout=30000)
                await asyncio.sleep(self._human.pause(2, 4))
            except Exception:
                pass
        elif hint == "reattach_stream":
            await self._attach_stream()

    async def _handle_error(self, e: Exception) -> None:
        err = f"{type(e).__name__}: {e}"
        log.error("[%s] trade tick: %s", self.account_id, err)
        self._learn("trade_tick", err, "recover_and_retry")
        msg = str(e).lower()
        if "target closed" in msg or "context" in msg:
            heal.learn(self._where, err, "rebuild_context")
            try:
                await self.browser.close()
                await self.browser.start()
                await self._attach_stream()
                self._captcha = self._make_captcha()
                await self._login_flow()
            except Exception as e2:
                log.error("[%s] rebuild failed: %s",
                          self.account_id, e2)
        elif "timeout" in msg:
            heal.learn(self._where, err, "longer_backoff")
        else:
            heal.learn(self._where, err, "reload_page")
        await asyncio.sleep(self._human.pause(4, 12))

    async def _attach_stream(self) -> None:
        async def on_frame(b64: str) -> None:
            frame_bus.frame.emit(
                f"trading:{self.account_id}", b64)
        try:
            await self.browser.attach_screencast(on_frame)
        except Exception as e:
            log.warning("[%s] screencast failed: %s",
                        self.account_id, e)

    def _learn(self, where: str, err: str, fix: str) -> None:
        self.state["lessons"].append(
            {"ts": time.time(), "where": where,
             "err": err[:200], "fix": fix})
        self.state["lessons"] = self.state["lessons"][-100:]
        self._save_state()
        learner.lesson(self._where, where, err, fix)

    async def _find(self, key: str, timeout: int = 6000):
        return await self.selectors.find(
            self.browser.page, "trading", key, timeout=timeout)

    async def _sleep(self, seconds: float) -> None:
        end = time.time() + seconds
        while time.time() < end and not self._stop:
            await asyncio.sleep(min(5, end - time.time()))

    async def _login_flow(self) -> None:
        page = self.browser.page
        await page.goto(self.cfg["site"],
                        wait_until="domcontentloaded",
                        timeout=60000)
        await asyncio.sleep(self._human.pause(2.5, 5.0))
        await self._guard_captcha()
        await self.sel_sync.ensure_domain(
            page, "trading",
            ["start_trade", "email_input", "policy_checkbox",
             "continue_btn", "code_input"])

        btn = await self._find("start_trade")
        if btn:
            await self._click_el(btn)
            await asyncio.sleep(self._human.pause(1.5, 3.0))

        email_in = await self._find("email_input")
        if not email_in:
            self.state["logged_in"] = True
            self._save_state()
            return
        await email_in.click()
        await self._human.type_text(page, self.creds["email"])
        await asyncio.sleep(self._human.pause(0.4, 0.9))
        cb = await self._find("policy_checkbox")
        if cb:
            await self._click_el(cb)
            await asyncio.sleep(self._human.pause(0.3, 0.7))
        cont = await self._find("continue_btn")
        if cont:
            await self._click_el(cont)
            await asyncio.sleep(self._human.pause(1.5, 3.0))
        await self._guard_captcha()

        code_field = await page.query_selector(
            'input[inputmode="numeric"], input[maxlength="1"], '
            'input[name="code"], '
            'input[autocomplete="one-time-code"]')
        if not code_field:
            if await self._check_login_success():
                self.state["logged_in"] = True
                self._save_state()
                return

        max_attempts = 4
        for attempt in range(1, max_attempts + 1):
            if self._stop:
                return
            code = None
            if self.ask_code:
                prompt = f"BinoDex код для {self.creds['email']}"
                if attempt > 1:
                    prompt += f" (попытка {attempt})"
                code = await self.ask_code(prompt)
            if not code or not code.strip():
                log.warning("[%s] код не введён (попытка %d)",
                            self.account_id, attempt)
                await asyncio.sleep(self._human.pause(2, 4))
                continue

            self._learn("login", f"code attempt {attempt}",
                        "enter_code")
            await self._enter_code(code.strip())
            await asyncio.sleep(self._human.pause(2.5, 5.0))

            if await self._check_login_success():
                log.info("[%s] login OK (attempt %d)",
                         self.account_id, attempt)
                self.state["logged_in"] = True
                self.state["code_attempts"] = attempt
                self._save_state()
                return
            log.warning("[%s] код не подошёл (attempt %d)",
                        self.account_id, attempt)
            heal.learn(self._where, "wrong_code",
                       "retry_with_new_code")
            await self._clear_code_fields()
            await asyncio.sleep(self._human.pause(1.5, 3.0))

        self.state["logged_in"] = False
        self.state["code_attempts"] = max_attempts
        self._save_state()
        log.error("[%s] login failed after %d attempts",
                  self.account_id, max_attempts)
        raise RuntimeError("login_failed")

    async def _enter_code(self, code: str) -> None:
        page = self.browser.page
        code_s = re.sub(r"\D", "", code or "")
        if not code_s:
            return
        digits = await page.query_selector_all(
            'input[inputmode="numeric"], input[maxlength="1"]')
        if len(digits) >= 4:
            for i, ch in enumerate(code_s):
                if i >= len(digits):
                    break
                try:
                    await digits[i].click()
                    await page.keyboard.type(ch)
                    await asyncio.sleep(
                        self._human.micro_pause())
                except Exception:
                    continue
        else:
            inp = await self._find("code_input")
            if inp:
                await inp.click()
                await self._human.type_text(page, code_s)

    async def _clear_code_fields(self) -> None:
        page = self.browser.page
        try:
            digits = await page.query_selector_all(
                'input[inputmode="numeric"], input[maxlength="1"]')
            if digits:
                for d in digits:
                    try:
                        await d.click()
                        await page.keyboard.press("Control+A")
                        await page.keyboard.press("Backspace")
                    except Exception:
                        continue
            else:
                inp = await self._find("code_input",
                                       timeout=2000)
                if inp:
                    await inp.click()
                    await page.keyboard.press("Control+A")
                    await page.keyboard.press("Backspace")
        except Exception:
            pass

    async def _check_login_success(self) -> bool:
        page = self.browser.page
        try:
            still = await page.query_selector(
                'input[inputmode="numeric"], input[maxlength="1"]')
            if still and await still.is_visible():
                return False
        except Exception:
            pass
        try:
            el = await page.query_selector(
                '[data-testid="buy"], '
                'button:has-text("КУПИТЬ"), '
                'button:has-text("Начать торговать"), canvas')
            if el and await el.is_visible():
                return True
        except Exception:
            pass
        try:
            body = (await page.inner_text("body")).lower()
            ok = ("баланс", "balance", "демо", "demo",
                  "торговля", "trade", "актив", "asset",
                  "счёт", "счет", "account")
            bad = ("неверный код", "incorrect",
                   "wrong code", "invalid code",
                   "ошибка кода")
            if any(m in body for m in bad):
                return False
            if any(m in body for m in ok):
                return True
        except Exception:
            pass
        return False

    async def _trade_tick(self) -> None:
        if time.localtime().tm_hour in (23, 0, 1, 2):
            await self._nightly()
        if not self._can_trade_now():
            return
        await self.sel_sync.ensure_domain(
            self.browser.page, "trading",
            ["close_ad", "add_pair", "pair_usdjpy",
             "amount_input", "topup_open", "topup_btn",
             "expiry_btn", "expiry_opt", "buy_btn",
             "sell_btn"])
        await self._dismiss_ads()
        await self._ensure_pair()
        await self._maybe_topup_demo()
        await self._set_amount_pct()

        detected, volatility = await self._detect_direction_and_vol()
        if detected is None:
            await asyncio.sleep(self._human.pause(1.5, 3.5))
            return

        expiry_seconds = self._choose_expiry(volatility)
        await self._set_expiry(expiry_seconds)

        candidates = ["buy", "sell"]
        hint = self._mind.choose(self._where, "trade", candidates)
        if hint not in candidates:
            hint = strategist.trading_direction(self._where, detected)
        if hint not in candidates:
            hint = detected
        if hint != detected and not self._override_allowed():
            hint = detected

        balance_before = await self._read_balance()
        await self._open_trade(hint, expiry_seconds)
        await self._sleep(expiry_seconds + 3)

        balance_after = await self._read_balance()
        result_ok = self._judge_result(balance_before, balance_after)
        self._record_result(hint, result_ok, balance_before, balance_after)
        await asyncio.sleep(self._human.pause(4, 12))

    def _can_trade_now(self) -> bool:
        max_day = int(self.cfg.get("max_trades_per_day", 0) or 0)
        if max_day > 0 and int(self.state.get("daily_trades", 0)) >= max_day:
            return False
        loss_limit = float(self.cfg.get("max_daily_loss", 0.0) or 0.0)
        if loss_limit > 0 and float(self.state.get("daily_pnl", 0.0)) <= -loss_limit:
            return False
        if int(self.state.get("loss_streak", 0)) >= 2:
            pause = random.uniform(240, 600)
            self.state["pause_until"] = time.time() + pause
            self.state["loss_streak"] = 0
            self._save_state()
            log.info("[%s] 2 losses in a row → pause %.0fs",
                     self.account_id, pause)
            return False
        max_streak = int(self.cfg.get("max_consecutive_trades", 0) or 0)
        if max_streak > 0:
            recent = self.state.get("trades", [])[-max_streak:]
            if len(recent) >= max_streak:
                pause = random.uniform(90, 240)
                self.state["pause_until"] = time.time() + pause
                self._save_state()
                return False
        return True

    def _judge_result(self, before: Optional[float],
                      after: Optional[float]) -> Optional[bool]:
        if before is None or after is None:
            return None
        return after > before + 0.005

    def _record_result(self, direction: str, ok: Optional[bool],
                       before: Optional[float],
                       after: Optional[float]) -> None:
        if ok is None:
            return
        if before is not None and after is not None:
            delta = after - before
            self.state["daily_pnl"] = float(
                self.state.get("daily_pnl", 0.0)) + delta
            if self.state.get("initial_balance", 0.0) in (0.0, None):
                self.state["initial_balance"] = before
        self.state["daily_trades"] = int(
            self.state.get("daily_trades", 0)) + 1
        if ok:
            self.state["loss_streak"] = 0
        else:
            self.state["loss_streak"] = int(
                self.state.get("loss_streak", 0)) + 1
        self.state["trades"].append({
            "ts": time.time(), "dir": direction,
            "ok": bool(ok),
            "balance_before": before,
            "balance_after": after,
        })
        self.state["trades"] = self.state["trades"][-200:]
        self._save_state()
        outcome = "ok" if ok else "fail"
        learner.trade(self._where, direction, bool(ok),
                      score=1.0 if ok else 0.0,
                      meta={"pair": self.cfg["pair"],
                            "pnl": (after - before)
                            if before is not None and after is not None
                            else 0.0})
        self._mind.record(self._where, "trade", direction,
                          outcome, 1.0 if ok else 0.0)
        log.info("[%s] trade %s → %s (pnl=%.2f, day=%.2f)",
                 self.account_id, direction, outcome,
                 (after - before)
                 if before is not None and after is not None else 0.0,
                 float(self.state.get("daily_pnl", 0.0)))

    def _choose_expiry(self, volatility: float) -> int:
        base = int(self.cfg.get("expiry_seconds", 30) or 30)
        if base >= 60:
            return base
        high = volatility >= 0.0012
        mid = volatility >= 0.0004
        if high:
            return int(self.cfg.get("expiry_short", 60))
        if mid:
            return int(self.cfg.get("expiry_mid", 120))
        return int(self.cfg.get("expiry_long", 180))

    async def _set_expiry(self, seconds: int) -> None:
        page = self.browser.page
        label_map = {30: "30-е", 60: "1 мин", 120: "2 мин",
                     180: "3 мин", 300: "5 мин"}
        target_label = label_map.get(seconds, f"{seconds//60} мин")
        sel = await self._find("expiry_btn", timeout=3500)
        if sel:
            await self._click_el(sel)
            await asyncio.sleep(self._human.pause(0.5, 1.2))
            try:
                opt = await page.query_selector(
                    f'text="{target_label}"')
                if opt and await opt.is_visible():
                    await self._click_el(opt)
                    await asyncio.sleep(self._human.pause(0.4, 1.0))
                    return
            except Exception:
                pass
            opt = await self._find("expiry_opt", timeout=2000)
            if opt:
                await self._click_el(opt)
                await asyncio.sleep(self._human.pause(0.4, 1.0))

    async def _nightly(self) -> None:
        today = time.strftime("%Y-%m-%d")
        if self.state.get("dream_date") == today:
            return
        self.state["dream_date"] = today
        self._save_state()
        try:
            dream.run(self._where, ["trade"])
        except Exception as e:
            log.warning("dream: %s", e)

    async def _dismiss_ads(self) -> None:
        el = await self._find("close_ad", timeout=2500)
        if el:
            try:
                await self._click_el(el)
                await asyncio.sleep(self._human.pause(0.4, 1.2))
            except Exception:
                pass

    async def _ensure_pair(self) -> None:
        plus = await self._find("add_pair", timeout=3500)
        if plus:
            await self._click_el(plus)
            await asyncio.sleep(self._human.pause(0.8, 1.8))
            target = await self._find("pair_usdjpy",
                                      timeout=4000)
            if target:
                await self._click_el(target)
                await asyncio.sleep(self._human.pause(0.8, 1.6))

    async def _maybe_topup_demo(self) -> None:
        if not self.state["demo"]:
            return
        bal = await self._read_balance()
        if bal is not None and bal >= 1000:
            return
        page = self.browser.page
        try:
            opener = await page.query_selector(
                '[data-testid*="topup" i], '
                '[aria-label*="пополн" i]')
            if not opener:
                opener = await page.query_selector(
                    '[class*="topup" i] button, '
                    '[class*="deposit" i] button')
            if not opener:
                opener = await self._find("topup_open",
                                          timeout=2500)
            if opener:
                await self._click_el(opener)
                await asyncio.sleep(self._human.pause(1.0, 2.2))
            amt = await self._find("amount_input", timeout=3500)
            if amt:
                await amt.click()
                await page.keyboard.press("Control+A")
                await page.keyboard.press("Backspace")
                await self._human.type_text(
                    page, str(self.cfg["demo_topup"]))
                await asyncio.sleep(self._human.pause(0.3, 0.7))
                btn = await self._find("topup_btn", timeout=3500)
                if btn:
                    await self._click_el(btn)
                    await asyncio.sleep(
                        self._human.pause(1.2, 2.5))
                    log.info("[%s] demo topup", self.account_id)
                else:
                    self._learn("topup", "btn not found",
                                "skip topup")
            else:
                self._learn("topup", "amount input not found",
                            "skip topup")
        except Exception as e:
            self._learn("topup", str(e), "skip topup")

    async def _set_amount_pct(self) -> None:
        page = self.browser.page
        bal = await self._read_balance()
        if bal is not None:
            self.state["balance"] = bal
            self._save_state()
        amount = 1.0
        if bal is not None:
            amount = max(1.0, round(
                bal * self.cfg["trade_pct"], 2))
        inp = await self._find("amount_input", timeout=3500)
        if not inp:
            return
        await inp.click()
        await page.keyboard.press("Control+A")
        await page.keyboard.press("Backspace")
        await self._human.type_text(page, f"{amount:.2f}")

    async def _detect_direction_and_vol(self) -> tuple[Optional[str], float]:
        res = await self._detect_canvas()
        if res is not None:
            return res
        res = await self._detect_dom()
        if res is not None:
            return res
        res = await self._detect_price_trend()
        if res is not None:
            return res
        return None, 0.0

    async def _detect_canvas(self):
        page = self.browser.page
        try:
            data = await page.evaluate("""() => {
                const canvas = document.querySelector('canvas');
                if (!canvas) return null;
                const ctx = canvas.getContext('2d');
                if (!ctx) return null;
                const w = canvas.width, h = canvas.height;
                let img;
                try { img = ctx.getImageData(0, 0, w, h).data; }
                catch (e) { return null; }
                let up = 0, down = 0, prevY = null;
                for (let x = Math.floor(w * 0.55); x < w;
                     x += Math.max(2, Math.floor(w / 200))) {
                    for (let y = 0; y < h; y++) {
                        const i = (y * w + x) * 4;
                        const r = img[i], g = img[i+1], b = img[i+2];
                        if ((g > 140 && r < 120) ||
                            (r > 140 && g < 120)) {
                            if (prevY !== null) {
                                if (y < prevY - 2) up++;
                                else if (y > prevY + 2) down++;
                            }
                            prevY = y;
                            break;
                        }
                    }
                }
                return {up, down};
            }""")
            if not data:
                return None, 0.0
            total = data["up"] + data["down"]
            if total == 0:
                return None, 0.0
            vol = abs(data["up"] - data["down"]) / max(1, total)
            if data["up"] > data["down"] * 1.15:
                return "buy", vol
            if data["down"] > data["up"] * 1.15:
                return "sell", vol
            return None, vol
        except Exception:
            return None, 0.0

    async def _detect_dom(self):
        page = self.browser.page
        try:
            res = await page.evaluate("""() => {
                const upHints = ["up","bull","green",
                                 "рост","вверх","▲","↑"];
                const downHints = ["down","bear","red",
                                   "падение","вниз","▼","↓"];
                const all = document.querySelectorAll(
                    '[data-direction], [data-trend], ' +
                    '[aria-label*="up" i], ' +
                    '[aria-label*="down" i], ' +
                    '[class*="trend" i], ' +
                    '[class*="direction" i]');
                let up = 0, down = 0;
                for (const el of all) {
                    const txt =
                        ((el.getAttribute('data-direction') || '') +
                         ' ' + (el.getAttribute('data-trend') || '') +
                         ' ' + (el.getAttribute('aria-label') || '') +
                         ' ' + (el.getAttribute('class') || '') +
                         ' ' + (el.innerText || '')).toLowerCase();
                    if (!txt) continue;
                    if (upHints.some(h => txt.includes(h))) up++;
                    if (downHints.some(h => txt.includes(h))) down++;
                }
                if (!up && !down) return null;
                return {up, down};
            }""")
            if not res:
                return None, 0.0
            total = res["up"] + res["down"]
            if total == 0:
                return None, 0.0
            vol = abs(res["up"] - res["down"]) / max(1, total)
            if res["up"] > res["down"] * 1.15:
                return "buy", vol
            if res["down"] > res["up"] * 1.15:
                return "sell", vol
            return None, vol
        except Exception:
            return None, 0.0

    async def _detect_price_trend(self):
        page = self.browser.page
        try:
            js = """() => {
                const sels = ['[data-testid*="price" i]',
                              '[class*="price" i]',
                              '[class*="quote" i]',
                              '[class*="current" i]',
                              '[aria-label*="цена" i]'];
                for (const s of sels) {
                    const el = document.querySelector(s);
                    if (el) {
                        let raw = (el.innerText || '')
                            .replace(/[\\s\\u00a0]+/g, '')
                            .replace(/[^\\d.,]/g, '');
                        if (raw.includes(',') &&
                            raw.includes('.')) {
                            raw = raw.replace(/,/g, '');
                        } else if (raw.includes(',')) {
                            raw = raw.replace(',', '.');
                        }
                        const n = parseFloat(raw);
                        if (!isNaN(n)) return n;
                    }
                }
                return null;
            }"""
            p1 = await page.evaluate(js)
            if p1 is None:
                return None, 0.0
            await asyncio.sleep(self._human.pause(1.5, 2.5))
            p2 = await page.evaluate(js)
            if p2 is None:
                return None, 0.0
            change = abs(p2 - p1) / max(1e-9, p1)
            if p2 > p1 * 1.0001:
                return "buy", change
            if p2 < p1 * 0.9999:
                return "sell", change
            return None, change
        except Exception:
            return None, 0.0

    def _override_allowed(self) -> bool:
        last = float(self.state.get("last_trade_ts", 0.0))
        if time.time() - last < 10:
            return False
        try:
            h = self._mind.hypothesis(self._where, "trade", "buy")
            h2 = self._mind.hypothesis(self._where, "trade", "sell")
            return h["samples"] >= 5 and h2["samples"] >= 5
        except Exception:
            return False

    async def _open_trade(self, direction: str,
                          expiry_seconds: int = 30) -> None:
        key = "buy_btn" if direction == "buy" else "sell_btn"
        btn = await self._find(key, timeout=4000)
        if not btn:
            await asyncio.sleep(self._human.pause(1.0, 2.0))
            btn = await self._find(key, timeout=4000)
        if not btn:
            log.warning("[%s] trade button not found (%s)",
                        self.account_id, direction)
            self._learn("trade", f"{key} not found", "skip")
            return
        await self._click_el(btn)
        await asyncio.sleep(self._human.pause(0.8, 1.6))
        self.state["last_trade_ts"] = time.time()
        self._save_state()

    async def _read_balance(self) -> Optional[float]:
        el = await self._find("balance", timeout=2500)
        try:
            txt = await el.inner_text() if el else \
                await self.browser.page.inner_text("body")
            txt = (txt or "").replace("\u00a0", " ")
            m = re.search(
                r"(?:(?:USD|RUB|EUR)\s*)?"
                r"(\d[\d\s]*(?:[.,]\d+)?)\s*"
                r"(?:[₽$€]|USD|RUB|EUR)", txt)
            if m:
                raw = m.group(1).replace(" ", "")
                if raw.count(",") == 1 and \
                        raw.count(".") == 0:
                    raw = raw.replace(",", ".")
                elif raw.count(",") >= 1 and \
                        raw.count(".") >= 1:
                    raw = raw.replace(",", "")
                return float(raw)
        except Exception:
            pass
        return None

    async def _click_el(self, el) -> None:
        page = self.browser.page
        try:
            box = await el.bounding_box()
            if box:
                await self._human.click(
                    page,
                    box["x"] + box["width"] / 2,
                    box["y"] + box["height"] / 2)
            else:
                await el.click()
        except Exception:
            try:
                await el.click()
            except Exception:
                pass
