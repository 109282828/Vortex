from __future__ import annotations
import asyncio, time
from core.logger import get_logger
from core.browser import BotBrowser, pool, ENGINES

log = get_logger("vortex.warmup")

async def warm_one(engine: str) -> bool:
    """Поднимает один движок на временном профиле и сразу закрывает."""
    br = BotBrowser(f"warmup_{engine}", headless=True, engine=engine)
    t0 = time.time()
    try:
        await br.start()
        await asyncio.sleep(0.4)
        ok = True
    except Exception as e:
        log.warning("warmup %s failed: %s", engine, e)
        ok = False
    finally:
        try:
            await br.close()
        except Exception:
            pass
    log.info("warmup %s: %s (%.2fs)", engine, "ok" if ok else "fail",
             time.time() - t0)
    return ok

async def warm_all(engines: list[str] | None = None) -> dict[str, bool]:
    """Параллельно поднимает все движки, чтобы приложение стартовало резво."""
    engines = engines or ENGINES
    tasks = [asyncio.create_task(warm_one(e)) for e in engines]
    results = await asyncio.gather(*tasks, return_exceptions=True)
    out = {}
    for e, r in zip(engines, results):
        out[e] = bool(r) if not isinstance(r, Exception) else False
    log.info("warmup done: %s", out)
    return out

def warm_all_threadsafe(loop: asyncio.AbstractEventLoop):
    """Запускает прогрев из фонового потока, не блокируя UI."""
    def runner():
        try:
            asyncio.run_coroutine_threadsafe(warm_all(), loop)
        except Exception as e:
            log.warning("warm_all schedule: %s", e)
    import threading
    th = threading.Thread(target=runner, daemon=True)
    th.start()
    return th
