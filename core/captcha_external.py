from __future__ import annotations
import asyncio, base64, json, os, time
from typing import Optional
from core.logger import get_logger
from core.recovery import heal

log = get_logger("vortex.captcha.ext")

class ExternalSolver:
    """Обёртка над API 2captcha / anti-captcha. Ключ — из конфига/ENV."""
    def __init__(self, provider: str = "2captcha", api_key: str = "",
                 timeout: int = 180):
        self.provider = provider.lower()
        self.api_key = api_key or os.environ.get("CAPTCHA_API_KEY", "")
        self.timeout = timeout
        self.enabled = bool(self.api_key)
        self._base = {
            "2captcha": "https://2captcha.com",
            "anticaptcha": "https://api.anti-captcha.com",
        }.get(self.provider, "https://2captcha.com")

    # ---------- helpers ----------

    async def _http(self, method: str, path: str, **kw):
        import requests
        url = self._base.rstrip("/") + path
        loop = asyncio.get_event_loop()

        def _call():
            if method.upper() == "GET":
                return requests.get(url, timeout=30, **kw)
            return requests.post(url, timeout=30, **kw)

        return await loop.run_in_executor(None, _call)

    async def get_balance(self) -> Optional[float]:
        """Баланс аккаунта. 2captcha: getbalance; anti-captcha: getBalance."""
        if not self.enabled:
            return None
        try:
            if self.provider == "2captcha":
                r = await self._http(
                    "GET", "/res.php",
                    params={"key": self.api_key, "action": "getbalance",
                            "json": 1})
                data = r.json()
                if data.get("status") == 1:
                    return float(data.get("request", 0))
                log.warning("balance: %s", data)
                return None
            else:
                r = await self._http(
                    "POST", "/getBalance",
                    json={"clientKey": self.api_key})
                data = r.json()
                if data.get("errorId"):
                    log.warning("balance: %s", data)
                    return None
                return float(data.get("balance", 0))
        except Exception as e:
            log.error("get_balance: %s", e)
            return None

    async def check_key(self) -> dict:
        """Проверка ключа + баланс. Возвращает {ok, balance, error}."""
        if not self.api_key:
            return {"ok": False, "balance": None,
                    "error": "ключ не задан"}
        bal = await self.get_balance()
        if bal is None:
            return {"ok": False, "balance": None,
                    "error": "ключ не принят или сеть недоступна"}
        return {"ok": True, "balance": bal, "error": ""}

    async def _wait_result(self, task_id: str) -> Optional[str]:
        deadline = time.time() + self.timeout
        delay = 5
        while time.time() < deadline:
            try:
                if self.provider == "2captcha":
                    r = await self._http(
                        "GET", "/res.php",
                        params={"key": self.api_key, "action": "get",
                                "id": task_id, "json": 1})
                    data = r.json()
                    if data.get("status") == 1:
                        return data.get("request")
                else:
                    r = await self._http(
                        "POST", "/getTaskResult",
                        json={"clientKey": self.api_key,
                              "taskId": task_id})
                    data = r.json()
                    if data.get("status") == "ready":
                        sol = data.get("solution", {})
                        return sol.get("gRecaptchaResponse") or \
                            sol.get("token") or sol.get("text")
                await asyncio.sleep(delay)
                delay = min(15, delay + 2)
            except Exception as e:
                log.warning("poll %s: %s", task_id, e)
                await asyncio.sleep(delay)
        return None

    # ---------- тип: reCAPTCHA / hCaptcha / Turnstile ----------

    async def solve_site_token(self, page, sitekey: str, kind: str,
                               url: str) -> Optional[str]:
        if not self.enabled:
            return None
        try:
            if self.provider == "2captcha":
                method = {"recaptcha": "userrecaptcha",
                          "hcaptcha": "hcaptcha",
                          "turnstile": "turnstile"}.get(kind, "userrecaptcha")
                payload = {"key": self.api_key, "method": method,
                           "sitekey": sitekey, "pageurl": url,
                           "json": 1}
                if kind == "recaptcha":
                    payload["version"] = "v2"
                r = await self._http("POST", "/in.php", data=payload)
                data = r.json()
                if data.get("status") != 1:
                    log.warning("2captcha submit: %s", data)
                    return None
                return await self._wait_result(str(data["request"]))
            else:
                task = {"type": "NoCaptchaTaskProxyless"
                        if kind == "recaptcha" else "HCaptchaTaskProxyless",
                        "websiteURL": url, "websiteKey": sitekey}
                r = await self._http("POST", "/createTask",
                                     json={"clientKey": self.api_key,
                                           "task": task})
                data = r.json()
                if data.get("errorId"):
                    log.warning("anticaptcha submit: %s", data)
                    return None
                return await self._wait_result(str(data["taskId"]))
        except Exception as e:
            log.error("solve_site_token: %s", e)
            heal.learn("captcha.external", str(e), "fallback_local")
            return None

    # ---------- тип: картинка ----------

    async def solve_image(self, image_bytes: bytes,
                          hint: str = "") -> Optional[str]:
        if not self.enabled:
            return None
        try:
            b64 = base64.b64encode(image_bytes).decode("ascii")
            if self.provider == "2captcha":
                payload = {"key": self.api_key, "method": "base64",
                           "body": b64, "json": 1}
                if hint:
                    payload["textinstructions"] = hint
                r = await self._http("POST", "/in.php", data=payload)
                data = r.json()
                if data.get("status") != 1:
                    return None
                return await self._wait_result(str(data["request"]))
            else:
                r = await self._http("POST", "/createTask", json={
                    "clientKey": self.api_key,
                    "task": {"type": "ImageToTextTask",
                             "body": b64, "comment": hint}})
                data = r.json()
                if data.get("errorId"):
                    return None
                return await self._wait_result(str(data["taskId"]))
        except Exception as e:
            log.error("solve_image: %s", e)
            return None

    # ---------- вызов из CaptchaSolver ----------

    async def solve(self, page, kind: str) -> bool:
        if not self.enabled:
            return False
        try:
            sitekey = await self._find_sitekey(page)
            if sitekey and kind in ("checkbox", "recaptcha"):
                token = await self.solve_site_token(
                    page, sitekey, "recaptcha", page.url)
                if token:
                    await self._inject_token(page, token)
                    await asyncio.sleep(1.5)
                    return True
            sitekey_h = await self._find_sitekey(page, "hcaptcha")
            if sitekey_h:
                token = await self.solve_site_token(
                    page, sitekey_h, "hcaptcha", page.url)
                if token:
                    await self._inject_token(page, token, "hcaptcha")
                    return True
            img = await self._find_captcha_image(page)
            if img:
                result = await self.solve_image(img)
                if result:
                    return await self._type_answer(page, result)
            return False
        except Exception as e:
            log.error("external solve: %s", e)
            return False

    async def _find_sitekey(self, page,
                            kind: str = "recaptcha") -> Optional[str]:
        try:
            js = """(kind) => {
                const iframes = document.querySelectorAll('iframe');
                for (const f of iframes) {
                    const s = f.src || '';
                    if (kind === 'recaptcha' && s.includes('recaptcha')) {
                        const m = s.match(/k=([^&]+)/);
                        if (m) return decodeURIComponent(m[1]);
                    }
                    if (kind === 'hcaptcha' && s.includes('hcaptcha')) {
                        const m = s.match(/sitekey=([^&]+)/);
                        if (m) return decodeURIComponent(m[1]);
                    }
                }
                const el = document.querySelector('[data-sitekey]');
                if (el) return el.getAttribute('data-sitekey');
                return null;
            }"""
            return await page.evaluate(js, kind)
        except Exception:
            return None

    async def _inject_token(self, page, token: str,
                            kind: str = "recaptcha") -> None:
        try:
            js = """(args) => {
                const [kind, token] = args;
                const name = kind === 'hcaptcha'
                    ? 'h-captcha-response' : 'g-recaptcha-response';
                let el = document.querySelector(`textarea[name="${name}"]`);
                if (!el) {
                    el = document.createElement('textarea');
                    el.name = name;
                    el.style.display = 'none';
                    document.body.appendChild(el);
                }
                el.value = token;
                if (window.grecaptcha && grecaptcha.getResponse) {
                    try { grecaptcha.getResponse(); } catch (e) {}
                }
                const btn = document.querySelector(
                    'button[type="submit"], button:has-text("Проверить"), ' +
                    'button:has-text("Verify")');
                if (btn) btn.click();
            }"""
            await page.evaluate(js, [kind, token])
        except Exception as e:
            log.warning("inject token: %s", e)

    async def _find_captcha_image(self, page) -> Optional[bytes]:
        try:
            for sel in ['img[class*="captcha" i]',
                        'img[id*="captcha" i]',
                        'img[src*="captcha" i]',
                        '[class*="captcha" i] img']:
                el = await page.query_selector(sel)
                if el and await el.is_visible():
                    return await el.screenshot()
            return None
        except Exception:
            return None

    async def _type_answer(self, page, answer: str) -> bool:
        try:
            for sel in ['input[placeholder*="код" i]',
                        'input[name*="captcha" i]',
                        'input[id*="captcha" i]']:
                el = await page.query_selector(sel)
                if el and await el.is_visible():
                    await el.click()
                    await page.keyboard.type(answer)
                    await asyncio.sleep(0.4)
                    await page.keyboard.press("Enter")
                    await asyncio.sleep(1.5)
                    return True
            return False
        except Exception:
            return False
