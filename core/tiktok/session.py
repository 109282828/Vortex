from __future__ import annotations
import asyncio, json, random, time
from pathlib import Path
from typing import Optional
from core.logger import get_logger
from core.browser import BotBrowser
from core.avatar import generate_avatar, generate_banner
from core.stealth import human_type, human_click, human_delay

log = get_logger("vortex.tiktok.session")


class TikTokAccountStore:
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
        tmp.write_text(json.dumps(
            self.accounts, ensure_ascii=False, indent=2), "utf-8")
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
    def __init__(self, store: TikTokAccountStore, ask_code,
                 assets_dir: Optional[Path] = None):
        self.store = store
        self.ask_code = ask_code
        self.assets_dir = assets_dir or (
            store.data_dir / "assets")
        self.assets_dir.mkdir(parents=True, exist_ok=True)

    async def add_account(self, login: str, password: str,
                          meta: dict,
                          headless: bool = False) -> dict:
        if self.store.count() >= 20:
            raise RuntimeError("limit 20 tiktok accounts")
        account_id = (f"tt_{int(time.time())}_"
                      f"{random.randint(1000, 9999)}")
        br = BotBrowser(account_id, headless=headless)
        try:
            await br.start()
            page = br.page
            await page.goto(
                "https://www.tiktok.com/login/phone-or-email/email",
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
            pt = await self._center(submit)
            if pt:
                await human_click(page, pt[0], pt[1])
            else:
                await submit.click()
            await asyncio.sleep(random.uniform(2.0, 4.0))

            code_input = None
            for _ in range(6):
                code_input = await page.query_selector(
                    'input[name="verify_code"], '
                    'input[inputmode="numeric"], '
                    'input[autocomplete="one-time-code"]')
                if code_input:
                    break
                await asyncio.sleep(1.0)

            if code_input:
                code = await self.ask_code(
                    f"TikTok код для {login}")
                if code and code.strip():
                    await code_input.click()
                    await human_type(page, code.strip())
                    await asyncio.sleep(
                        human_delay(0.3, 0.15))
                    btn = await page.query_selector(
                        'button[type="submit"]')
                    if btn:
                        pt = await self._center(btn)
                        if pt:
                            await human_click(page, pt[0],
                                              pt[1])
                        else:
                            await btn.click()
                    await asyncio.sleep(
                        random.uniform(3.0, 5.0))

            try:
                await page.wait_for_url(
                    "**/foryou**", timeout=30000)
            except Exception:
                if "tiktok.com" not in (page.url or ""):
                    raise RuntimeError(
                        f"login failed, url={page.url}")

            acc = self._finalize_meta(
                account_id, login, meta)
            self.store.add(acc)
            log.info(
                "tiktok account added: %s (avatar=%s banner=%s)",
                account_id, bool(acc["avatar_path"]),
                bool(acc["banner_path"]))
            return acc
        finally:
            try:
                await br.close()
            except Exception as e:
                log.warning("close after add: %s", e)

    def _finalize_meta(self, account_id: str, login: str,
                       meta: dict) -> dict:
        name = meta.get("name") or f"user_{account_id[-4:]}"
        topic = meta.get("topic") or "auto"
        avatar_path = meta.get("avatar_path") or ""
        banner_path = meta.get("banner_path") or ""

        if not avatar_path or not Path(avatar_path).exists():
            try:
                avatar_path = str(generate_avatar(
                    seed=account_id,
                    out_path=self.assets_dir /
                    f"{account_id}_avatar.png",
                    nickname=name))
            except Exception as e:
                log.warning("avatar failed: %s", e)
                avatar_path = ""
        if not banner_path or not Path(banner_path).exists():
            try:
                banner_path = str(generate_banner(
                    seed=account_id,
                    out_path=self.assets_dir /
                    f"{account_id}_banner.mp4",
                    topic=topic if topic != "auto" else ""))
            except Exception as e:
                log.warning("banner failed: %s", e)
                banner_path = ""

        return {
            "id": account_id,
            "login": login,
            "name": name,
            "description": meta.get("description", ""),
            "topic": topic,
            "avatar_path": avatar_path,
            "banner_path": banner_path,
            "added_at": time.time(),
            "warmed": False,
            "entered_at": time.time(),
        }

    async def _center(self, el) -> Optional[tuple[float, float]]:
        try:
            box = await el.bounding_box()
            if not box:
                return None
            return (box["x"] + box["width"] / 2,
                    box["y"] + box["height"] / 2)
        except Exception:
            return None
