from __future__ import annotations
import asyncio, json, re, time
from pathlib import Path
from typing import Optional
from core.logger import get_logger
from core.recovery import heal

log = get_logger("vortex.sel_sync")

CACHE_DIR_NAME = "selector_cache"


class SelectorSync:
    """
    Авто-подбор селекторов под сайт:
    1) Если в registry есть рабочие — используются.
    2) Если нет — локальный кеш по домену.
    3) Если нет — probe с живой страницы (DOMProbe для trading,
       эвристика registry для tiktok) и кеширование.
    4) Если совсем нет — эвристика registry + запись.
    """

    def __init__(self, data_dir: Path, registry):
        self.data_dir = Path(data_dir)
        self.registry = registry
        self.cache_dir = self.data_dir / CACHE_DIR_NAME
        self.cache_dir.mkdir(parents=True, exist_ok=True)

    # ---------- кеш ----------

    def _cache_file(self, domain_key: str) -> Path:
        safe = re.sub(r"[^a-z0-9_.-]+", "_", domain_key.lower())
        return self.cache_dir / f"{safe}.json"

    def load_cache(self, domain_key: str) -> dict:
        f = self._cache_file(domain_key)
        if f.exists():
            try:
                return json.loads(f.read_text("utf-8"))
            except Exception:
                pass
        return {}

    def save_cache(self, domain_key: str, data: dict) -> None:
        f = self._cache_file(domain_key)
        tmp = f.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), "utf-8")
        tmp.replace(f)

    # ---------- главный вход ----------

    async def ensure_domain(self, page, domain: str, keys: list[str]) -> None:
        try:
            missing = []
            for key in keys:
                found = False
                for s in self.registry.list_for(domain, key):
                    try:
                        el = await page.query_selector(s)
                        if el and await el.is_visible():
                            found = True
                            break
                    except Exception:
                        continue
                if not found:
                    missing.append(key)
            if not missing:
                return

            log.info("[sel_sync] %s: missing %d keys → probe",
                     domain, len(missing))

            # 1) кеш
            cache = self.load_cache(domain)
            for key in missing:
                if key in cache and cache[key]:
                    self.registry.add(domain, key, cache[key])
                    log.info("[sel_sync] %s.%s ← cache", domain, key)

            # 2) живой probe (только для trading — там есть DOMProbe)
            still_missing = [k for k in missing
                             if not await self._key_ok(page, domain, k)]
            if still_missing:
                if domain == "trading":
                    await self._probe_live(page, domain, still_missing)
                else:
                    await self._heuristic_live(page, domain, still_missing)
        except Exception as e:
            log.warning("[sel_sync] ensure_domain: %s", e)
            heal.learn("selector_sync", str(e), "skip")

    async def _key_ok(self, page, domain: str, key: str) -> bool:
        for s in self.registry.list_for(domain, key):
            try:
                el = await page.query_selector(s)
                if el and await el.is_visible():
                    return True
            except Exception:
                continue
        return False

    async def _probe_live(self, page, domain: str, keys: list[str]) -> None:
        """Только для trading: DOMProbe с PROBE_RULES."""
        try:
            from core.trading.probe import DOMProbe
            probe = DOMProbe(page, self.registry, domain=domain)
            report = await probe.run()
            updated = {}
            for key in keys:
                found = report.get(key, {}).get("selector")
                if found:
                    updated[key] = found
                    self.registry.add(domain, key, found)
            if updated:
                cache = self.load_cache(domain)
                cache.update(updated)
                self.save_cache(domain, cache)
                log.info("[sel_sync] %s: healed %d keys",
                         domain, len(updated))
        except Exception as e:
            log.warning("[sel_sync] probe_live: %s", e)

    async def _heuristic_live(self, page, domain: str,
                              keys: list[str]) -> None:
        """Для не-trading доменов: эвристика SelectorRegistry."""
        updated = {}
        for key in keys:
            try:
                guess = await self.registry._heuristic(page, domain, key)
                if guess:
                    updated[key] = guess
                    self.registry.add(domain, key, guess)
            except Exception as e:
                log.warning("[sel_sync] heuristic %s.%s: %s",
                            domain, key, e)
        if updated:
            cache = self.load_cache(domain)
            cache.update(updated)
            self.save_cache(domain, cache)
            log.info("[sel_sync] %s: healed %d keys (heuristic)",
                     domain, len(updated))

    # ---------- предзагрузка ----------

    def preload(self, domain: str, keys: list[str], bundle: dict) -> int:
        count = 0
        for key in keys:
            sel = bundle.get(key)
            if sel:
                before = self.registry.list_for(domain, key)
                self.registry.add(domain, key, sel)
                after = self.registry.list_for(domain, key)
                if after != before:
                    count += 1
        return count


def default_bundles() -> dict:
    return {
        "tiktok": {
            "search_input": 'input[type="search"]',
            "like_btn": '[data-e2e="like-icon"]',
            "comment_btn": '[data-e2e="comment-icon"]',
            "comment_input": '[data-e2e="comment-input"]',
            "follow_btn": 'button:has-text("Follow")',
            "upload_input": 'input[type="file"]',
            "caption_input": '[data-e2e="caption-input"]',
            "post_btn": '[data-e2e="post-button"]',
        },
        "trading": {
            "start_trade": 'button:has-text("Начать торговать")',
            "email_input": 'input[type="email"]',
            "policy_checkbox": 'input[type="checkbox"]',
            "continue_btn": 'button:has-text("Продолжить")',
            "code_input": 'input[inputmode="numeric"]',
            "add_pair": 'button:has-text("+")',
            "pair_usdjpy": 'text=USD/JPY OTC',
            "amount_input": 'input[placeholder*="сумма" i]',
            "topup_open": 'button:has-text("+")',
            "topup_btn": 'button:has-text("Пополнить")',
            "expiry_btn": 'button:has-text("30-е")',
            "expiry_opt": 'text=30-е',
            "buy_btn": 'button:has-text("КУПИТЬ")',
            "sell_btn": 'button:has-text("ПРОДАТЬ")',
            "close_ad": 'button:has-text("Закрыть")',
        },
    }
