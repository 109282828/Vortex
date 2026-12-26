from __future__ import annotations
import asyncio, json, re, time
from pathlib import Path
from typing import Optional
from core.logger import get_logger
from core.selectors import SelectorRegistry

log = get_logger("vortex.trading.probe")

# что ищем на странице BinoDex и как это опознаём
PROBE_RULES = {
    "balance": {
        "selectors": [
            '[data-testid="balance"]', '.balance', '.balance-value',
            '[class*="balance" i]', '[class*="Balance" i]',
            '[data-testid*="balance" i]'],
        "text_re": r"\d[\d\s\u00a0]{2,}\s*[₽$]",
    },
    "amount_input": {
        "selectors": [
            'input[name="amount"]', 'input[data-testid="amount"]',
            'input[placeholder*="сумма" i]', 'input[placeholder*="amount" i]',
            'input[type="number"]'],
    },
    "buy_btn": {
        "selectors": [
            'button:has-text("КУПИТЬ")', 'button:has-text("BUY")',
            '[data-testid="buy"]', '[data-testid="buy-button"]',
            'button[class*="buy" i]', 'button[class*="up" i]'],
    },
    "sell_btn": {
        "selectors": [
            'button:has-text("ПРОДАТЬ")', 'button:has-text("SELL")',
            '[data-testid="sell"]', '[data-testid="sell-button"]',
            'button[class*="sell" i]', 'button[class*="down" i]'],
    },
    "expiry_btn": {
        "selectors": [
            '[data-testid="expiry"]', 'button:has-text("30-е")',
            'button:has-text("30")', '[class*="expiry" i]',
            '[class*="expiration" i]'],
    },
    "expiry_opt": {
        "selectors": [
            'text=30-е', '[data-value="30"]', 'li:has-text("30")',
            '[role="option"]:has-text("30")'],
    },
    "add_pair": {
        "selectors": [
            'button[aria-label*="добав" i]', '[data-testid="add-pair"]',
            'button:has-text("+")', '[class*="add-pair" i]',
            '[class*="addAsset" i]'],
    },
    "pair_usdjpy": {
        "selectors": [
            'text=USD/JPY OTC', '[data-testid="pair-USDJPY-OTC"]',
            'div:has-text("USD/JPY OTC")', '[class*="pair" i]:has-text("USD/JPY")'],
    },
    "topup_btn": {
        "selectors": [
            'button:has-text("Пополнить")', '[data-testid="topup"]',
            'button:has-text("Пополнение")', '[class*="topup" i]'],
    },
    "close_ad": {
        "selectors": [
            'button:has-text("Закрыть")', '[aria-label="Close"]',
            '[data-testid="ad-close"]', '[class*="close" i][class*="modal" i]',
            'button[aria-label*="close" i]'],
    },
    "start_trade": {
        "selectors": [
            'button:has-text("Начать торговать")',
            'a:has-text("Начать торговать")',
            '[data-testid="start-trade"]', 'button:has-text("Start trading")'],
    },
    "email_input": {
        "selectors": [
            'input[type="email"]', 'input[name="email"]',
            'input[placeholder*="mail" i]', 'input[placeholder*="email" i]'],
    },
    "policy_checkbox": {
        "selectors": [
            'input[type="checkbox"]', '[role="checkbox"]',
            'label:has-text("политик")', 'label:has-text("policy" i)'],
    },
    "continue_btn": {
        "selectors": [
            'button:has-text("Продолжить")', 'button[type="submit"]',
            '[data-testid="continue"]', 'button:has-text("Continue")'],
    },
    "code_input": {
        "selectors": [
            'input[name="code"]', 'input[placeholder*="код" i]',
            'input[autocomplete="one-time-code"]',
            'input[inputmode="numeric"]'],
    },
    "code_digit": {
        "selectors": ['input[inputmode="numeric"]', 'input[maxlength="1"]'],
    },
    "canvas": {
        "selectors": ['canvas'],
    },
}

class DOMProbe:
    """Снимает реальные селекторы со страницы и пишет в реестр."""
    def __init__(self, page, registry: SelectorRegistry,
                 domain: str = "trading"):
        self.page = page
        self.registry = registry
        self.domain = domain
        self.report: dict[str, dict] = {}

    async def run(self) -> dict:
        for key, rule in PROBE_RULES.items():
            found = await self._probe_one(key, rule)
            self.report[key] = found
            if found.get("selector"):
                self.registry.add(self.domain, key, found["selector"])
        log.info("probe done: %s", {
            k: bool(v.get("selector")) for k, v in self.report.items()})
        return self.report

    async def _probe_one(self, key: str, rule: dict) -> dict:
        for sel in rule["selectors"]:
            try:
                el = await self.page.query_selector(sel)
                if el and await el.is_visible():
                    return {"selector": sel, "method": "known",
                            "visible": True}
            except Exception:
                continue
        # текстовый regex-поиск для баланса
        if "text_re" in rule:
            try:
                body = await self.page.inner_text("body")
                m = re.search(rule["text_re"], body)
                if m:
                    # ищем элемент, содержащий этот текст
                    el_sel = await self.page.evaluate("""(needle) => {
                        const all = document.querySelectorAll('span, div, p');
                        for (const el of all) {
                            if ((el.innerText || '').includes(needle)) {
                                if (el.className) {
                                    const cls = String(el.className)
                                        .split(/\\s+/).slice(0, 2).join('.');
                                    if (cls) return '.' + cls;
                                }
                                if (el.id) return '#' + el.id;
                            }
                        }
                        return null;
                    }""", m.group(0).strip())
                    if el_sel:
                        return {"selector": el_sel, "method": "text_re",
                                "visible": True}
            except Exception as e:
                log.warning("text_re probe %s: %s", key, e)
        # эвристика по смыслу
        guess = await self._heuristic(key)
        if guess:
            return {"selector": guess, "method": "heuristic",
                    "visible": True}
        return {"selector": None, "method": "none", "visible": False}

    async def _heuristic(self, key: str) -> Optional[str]:
        hints = {
            "balance": ["balance", "баланс"],
            "buy_btn": ["buy", "куп", "up"],
            "sell_btn": ["sell", "прода", "down"],
            "expiry_btn": ["expiry", "экспир", "time"],
            "topup_btn": ["topup", "пополн", "deposit"],
            "close_ad": ["close", "закры", "skip"],
            "start_trade": ["start", "нач", "trade"],
            "continue_btn": ["continue", "продолж", "next"],
        }.get(key)
        if not hints:
            return None
        for hint in hints:
            try:
                res = await self.page.evaluate("""(hint) => {
                    const all = document.querySelectorAll(
                        'button, a, [role="button"], input, span, div');
                    for (const el of all) {
                        const txt = (el.innerText || el.value ||
                            el.getAttribute('aria-label') ||
                            el.getAttribute('data-testid') || '')
                            .toLowerCase();
                        if (!txt.includes(hint)) continue;
                        const tid = el.getAttribute('data-testid');
                        if (tid) return `[data-testid="${tid}"]`;
                        if (el.id) return '#' + el.id;
                        if (el.className) {
                            const cls = String(el.className)
                                .split(/\\s+/).filter(Boolean).slice(0, 2)
                                .join('.');
                            if (cls) return el.tagName.toLowerCase() + '.' + cls;
                        }
                    }
                    return null;
                }""", hint)
                if res:
                    return res
            except Exception:
                continue
        return None

    async def dump_dom(self, out_path: Path, limit: int = 20000) -> Path:
        """Снимает обрезанный DOM для ручного разбора."""
        try:
            html = await self.page.content()
            html = html[:limit]
            out_path.parent.mkdir(parents=True, exist_ok=True)
            out_path.write_text(html, "utf-8")
            log.info("dom dumped: %s (%d bytes)", out_path, len(html))
        except Exception as e:
            log.warning("dump_dom: %s", e)
        return out_path
