from __future__ import annotations
import asyncio, json
from pathlib import Path
from typing import Optional
from core.logger import get_logger
from core.recovery import heal

log = get_logger("vortex.selectors")

DEFAULT_SELECTORS: dict[str, dict[str, list[str]]] = {
    "tiktok": {
        "search_input": [
            'input[type="search"]', 'input[name="q"]',
            'input[placeholder*="Search" i]',
            'input[aria-label*="search" i]'],
        "like_btn": [
            '[data-e2e="like-icon"]',
            'button[aria-label*="like" i]',
            'button[data-e2e="like-button"]'],
        "comment_btn": [
            '[data-e2e="comment-icon"]',
            'button[aria-label*="comment" i]'],
        "comment_input": [
            '[data-e2e="comment-input"]',
            'div[contenteditable="true"]',
            'textarea[placeholder*="comment" i]'],
        "follow_btn": [
            'button:has-text("Follow")',
            'button:has-text("Подписаться")'],
        "video": ['video', '[data-e2e="video-player"]'],
        "upload_input": ['input[type="file"]'],
        "caption_input": [
            '[data-e2e="caption-input"]',
            'div[contenteditable="true"]'],
        "post_btn": [
            '[data-e2e="post-button"]',
            'button:has-text("Post")',
            'button:has-text("Опубликовать")'],
    },
    "trading": {
        "start_trade": [
            'button:has-text("Начать торговать")',
            'a:has-text("Начать торговать")',
            '[data-testid="start-trade"]'],
        "email_input": [
            'input[type="email"]', 'input[name="email"]',
            'input[placeholder*="mail" i]'],
        "policy_checkbox": [
            'input[type="checkbox"]', '[role="checkbox"]',
            'label:has-text("политик")'],
        "continue_btn": [
            'button:has-text("Продолжить")',
            'button[type="submit"]',
            '[data-testid="continue"]'],
        "code_input": [
            'input[name="code"]',
            'input[placeholder*="код" i]',
            'input[autocomplete="one-time-code"]'],
        "code_digit": [
            'input[inputmode="numeric"]', 'input[maxlength="1"]'],
        "add_pair": [
            'button[aria-label*="добав" i]',
            '[data-testid="add-pair"]',
            'button:has-text("+")'],
        "pair_usdjpy": [
            'text=USD/JPY OTC',
            '[data-testid="pair-USDJPY-OTC"]',
            'div:has-text("USD/JPY OTC")'],
        "amount_input": [
            'input[name="amount"]',
            'input[data-testid="amount"]',
            'input[placeholder*="сумма" i]'],
        "topup_open": [
            '[data-testid="topup-open"]',
            '[aria-label*="пополн" i]',
            'button:has-text("+")',
            '[class*="topup" i]',
            '[class*="deposit" i]'],
        "topup_btn": [
            'button:has-text("Пополнить")',
            '[data-testid="topup"]'],
        "expiry_btn": [
            '[data-testid="expiry"]',
            'button:has-text("30-е")',
            'button:has-text("30")'],
        "expiry_opt": [
            'text=30-е', '[data-value="30"]',
            'li:has-text("30")'],
        "buy_btn": [
            'button:has-text("КУПИТЬ")',
            '[data-testid="buy"]'],
        "sell_btn": [
            'button:has-text("ПРОДАТЬ")',
            '[data-testid="sell"]'],
        "close_ad": [
            'button:has-text("Закрыть")',
            '[aria-label="Close"]',
            '[data-testid="ad-close"]'],
        "balance": ['text=/\\d[\\d\\s]{2,}\\s*[₽$€]/'],
        "canvas": ['canvas'],
    },
}


def _esc_attr(v: str) -> str:
    return (v or "").replace('"', '\\"').replace("'", "\\'")


class SelectorRegistry:
    def __init__(self, data_dir: Path):
        self.file = data_dir / "selectors.json"
        self.data_dir = data_dir
        self.data = self._load()
        self._healed: dict[str, str] = {}

    def _load(self) -> dict:
        if self.file.exists():
            try:
                return json.loads(self.file.read_text("utf-8"))
            except Exception:
                pass
        return json.loads(json.dumps(DEFAULT_SELECTORS))

    def _save(self) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        tmp = self.file.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.data, ensure_ascii=False,
                                  indent=2), "utf-8")
        tmp.replace(self.file)

    def list_for(self, domain: str, key: str) -> list[str]:
        return list(self.data.get(domain, {}).get(key, []))

    def add(self, domain: str, key: str, selector: str) -> None:
        arr = self.data.setdefault(domain, {}).setdefault(key, [])
        if selector and selector not in arr:
            arr.insert(0, selector)
            self.data[domain][key] = arr[:8]
            self._save()
            self._healed[f"{domain}.{key}"] = selector
            log.info("selector healed: %s.%s -> %s",
                     domain, key, selector)
            heal.learn(f"selector:{domain}.{key}", "not found",
                       "auto-heal")

    async def find(self, page, domain: str, key: str,
                   timeout: int = 8000):
        for s in self.list_for(domain, key):
            try:
                el = await page.query_selector(s)
                if el and await el.is_visible():
                    return el
            except Exception:
                continue
        guess = await self._heuristic(page, domain, key)
        if guess:
            self.add(domain, key, guess)
            try:
                el = await page.query_selector(guess)
                if el and await el.is_visible():
                    return el
            except Exception:
                pass
        return None

    async def _heuristic(self, page, domain: str,
                         key: str) -> Optional[str]:
        hints = {
            "like_btn": ["like", "лайк", "heart"],
            "comment_btn": ["comment", "коммент"],
            "follow_btn": ["follow", "подпис"],
            "post_btn": ["post", "публик", "опублик"],
            "continue_btn": ["continue", "продолж", "next"],
            "topup_btn": ["пополн", "topup", "deposit"],
            "topup_open": ["пополн", "topup", "deposit", "+"],
            "buy_btn": ["куп", "buy", "up"],
            "sell_btn": ["прода", "sell", "down"],
            "close_ad": ["закры", "close", "skip"],
            "start_trade": ["нач", "start", "trade"],
            "expiry_btn": ["30", "экспир", "expiry", "time"],
            "add_pair": ["добав", "add", "plus", "pair"],
        }.get(key, [key.replace("_", " ").lower()])
        for hint in hints:
            js = """(hint) => {
                const all = document.querySelectorAll(
                    'button, a, [role="button"], [role="link"], ' +
                    '[role="checkbox"], input[type="file"], canvas');
                for (const el of all) {
                    const txt = (el.innerText || el.value ||
                                 el.getAttribute('aria-label') ||
                                 el.getAttribute('data-testid') || '')
                                 .toLowerCase();
                    if (txt.includes(hint)) {
                        let sel = el.tagName.toLowerCase();
                        if (el.id) sel += '#' + el.id;
                        const tid = el.getAttribute('data-testid');
                        if (tid) sel += `[data-testid="${tid}"]`;
                        const al = el.getAttribute('aria-label');
                        if (al) sel += `[aria-label="${al.replace(/"/g, '\\\\"')}"]`;
                        return sel;
                    }
                }
                return null;
            }"""
            try:
                res = await page.evaluate(js, hint)
                if res:
                    return res
            except Exception:
                continue
        return None
