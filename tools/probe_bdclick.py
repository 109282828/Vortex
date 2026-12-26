from __future__ import annotations
import asyncio, json, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from config.store import app_dir
from core.selectors import SelectorRegistry
from core.trading.probe import DOMProbe
from playwright.async_api import async_playwright

SITE = "https://bdclick.app/smart/DVW5JY"

async def main() -> int:
    data_dir = app_dir() / "data"
    reg = SelectorRegistry(data_dir)
    out_dir = data_dir / "probe"
    out_dir.mkdir(parents=True, exist_ok=True)

    async with async_playwright() as pw:
        browser = await pw.chromium.launch(headless=False)
        ctx = await browser.new_context()
        page = await ctx.new_page()
        await page.goto(SITE, wait_until="domcontentloaded", timeout=60000)
        await asyncio.sleep(4)

        probe = DOMProbe(page, reg, domain="trading")
        report = await probe.run()
        await probe.dump_dom(out_dir / "bdclick_dom.html")

        # после входа в торговый экран — ещё раз
        try:
            btn = await page.query_selector(
                'button:has-text("Начать торговать")')
            if btn:
                await btn.click()
                await asyncio.sleep(3)
                report2 = await probe.run()
                report.update({f"after_login.{k}": v
                               for k, v in report2.items()})
        except Exception:
            pass

        (out_dir / "probe_report.json").write_text(
            json.dumps(report, ensure_ascii=False, indent=2), "utf-8")
        print("probe report written:", out_dir / "probe_report.json")
        await browser.close()
    return 0

if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
