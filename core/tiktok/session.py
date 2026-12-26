from __future__ import annotations
import asyncio, json, random, time
from pathlib import Path
from typing import Optional, Callable, Awaitable
from core.logger import get_logger
from core.browser import BotBrowser
from core.stealth import human_type, human_click, human_delay, gauss_pause

log = get_logger("vortex.tiktok.session")

class TikTokAccountStore:
    """Хранилище до 20 TikTok-аккаунтов + их профилей."""
    def __init__(self, data_dir: Path):
        self.file = data_dir / "tiktok_accounts.json"
        self.data_dir = data_dir
        self.accounts: list[dict] = self._load()

    def _load(self) -> list[dict]:
        if self.file.exists():
            try:
                return json.loads(self.file.read_text("utf-8"))
            except Exception:
                pass
        return []

    def _save(self) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        tmp = self.file.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.accounts, ensure_ascii=False,
                                  indent=2), "utf-8")
        tmp.replace(self.file)

    def count(self) -> int:
        return len(self.accounts)

    def add(self, acc: dict) -> None:
        if len(self.accounts) >= 20:
            raise RuntimeError("limit 20 tiktok accounts")
        self.accounts.append(acc)
        self._save()

    def remove(self, account_id: str) -> None:
        self.accounts = [a for a in self.accounts
                         if a["id"] != account_id]
        self._save()

    def update(self, account_id: str, patch: dict) -> None:
        for a in self.accounts:
            if a["id"] == account_id:
                a.update(patch)
                break
        self._save()

    def get(self, account_id: str) -> Optional[dict]:
        for a in self.accounts:
            if a["id"] == account_id:
                return a
        return None

class TikTokAdder:
    """Пошаговое добавление аккаунта через UI-хуки."""
    def __init__(self, store: TikTokAccountStore, ask_code):
        self.store = store
        self.ask_code = ask_code           # async callback: запрос кода

    async def add_account(self, login: str, password: str,
                          meta: dict, headless: bool = False) -> dict:
        """meta: {name, avatar_path, description, banner_path, topic}."""
        if self.store.count() >= 20:
            raise RuntimeError("limit 20 tiktok accounts")
        account_id = f"tt_{int(time.time())}_{random.randint(1000, 9999)}"
        br = BotBrowser(account_id, headless=headless)
        try:
            await br.start()
            page = br.page
            await page.goto("https://www.tiktok.com/login/phone-or-email/email",
                            wait_until="domcontentloaded", timeout=45000)
            await asyncio.sleep(random.uniform(2.0, 4.0))
            user_in = await page.wait_for_selector(
                'input[name="username"], input[type="text"]',
                timeout=15000)
            await user_in.click()
            await human_type(page, login)
            await asyncio.sleep(human_delay(0.3, 0.15))
            pw_in = await page.wait_for_selector(
                'input[type="password"]', timeout=15000)
            await pw_in.click()
            await human_type(page, password)
            await asyncio.sleep(human_delay(0.3, 0.15))
            submit = await page.wait_for_selector(
                'button[type="submit"]', timeout=15000)
            await human_click(page, *await self._center(submit))
            await asyncio.sleep(random.uniform(2.0, 4.0))

            # если появилось поле кода — запрашиваем у Сэма
            code_input = await page.query_selector(
                'input[name="verify_code"], input[inputmode="numeric"], '
                'input[autocomplete="one-time-code"]')
            if code_input:
                code = await self.ask_code(f"TikTok код для {login}")
                await code_input.click()
                await human_type(page, code)
                await asyncio.sleep(human_delay(0.3, 0.15))
                btn = await page.query_selector('button[type="submit"]')
                if btn:
                    await human_click(page, *await self._center(btn))
                await asyncio.sleep(random.uniform(3.0, 5.0))

            # ждём выхода на главную
            await page.wait_for_url("**/foryou**", timeout=30000)
            acc = {
                "id": account_id,
                "login": login,
                "name": meta.get("name") or f"user_{account_id[-4:]}",
                "description": meta.get("description", ""),
                "topic": meta.get("topic", "lifestyle"),
                "avatar_path": meta.get("avatar_path", ""),
                "banner_path": meta.get("banner_path", ""),
                "added_at": time.time(),
                "warmed": False,
                "entered_at": time.time(),
            }
            self.store.add(acc)
            log.info("tiktok account added: %s", account_id)
            return acc
        finally:
            await br.close()

    async def _center(self, el) -> tuple[float, float]:
        box = await el.bounding_box()
        return (box["x"] + box["width"] / 2, box["y"] + box["height"] / 2) \
            if box else (0.0, 0.0)
