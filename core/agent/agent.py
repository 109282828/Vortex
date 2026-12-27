from __future__ import annotations
import asyncio, time
from typing import Optional, Callable, Awaitable
from core.logger import get_logger
from core.memory import get_memory
from core.llm import LLM
from core.mind import mind

log = get_logger("vortex.agent")

PLAN_CACHE_TTL = 20.0
PLAN_CACHE_MAX = 64


class VortexAgent:
    """Мозг: понимает задачу текстом, разбивает на шаги,
    выполняет через инструменты TikTok/BinoDex/браузера/памяти.
    Кэширует план и ускоряет выбор инструментов."""

    def __init__(self, manager=None,
                 ask_confirm: Optional[
                     Callable[[str], Awaitable[bool]]] = None):
        self.manager = manager
        self.ask_confirm = ask_confirm
        self.mem = get_memory()
        self.llm = LLM()
        self._busy = False
        self._current: Optional[dict] = None
        self._stop = False
        self._plan_cache: dict[str, tuple] = {}

    async def run(self, task: str) -> dict:
        if self._busy:
            return {"ok": False, "error": "agent busy"}
        self._busy = True
        self._stop = False
        t0 = time.time()
        steps = self._plan(task)
        self._current = {
            "task": task, "steps": steps,
            "done": 0, "started": t0,
            "status": "running", "log": [],
        }
        self.mem.kv_set("agent.current", self._current)
        results = []
        try:
            for i, step in enumerate(steps):
                if self._stop:
                    self._current["status"] = "stopped"
                    break
                self._current["done"] = i
                self._current["log"].append(
                    {"ts": time.time(), "step": step})
                self.mem.kv_set("agent.current", self._current)
                res = await self._execute(step)
                results.append({"step": step, "result": res})
                self.mem.record_event(
                    "agent", "step", str(step.get("tool", "")),
                    "ok" if res.get("ok") else "fail",
                    1.0 if res.get("ok") else 0.0,
                    {"step": step, "result": res})
            self._current["done"] = len(steps)
            self._current["status"] = "done"
            self.mem.kv_set("agent.current", self._current)
            return {"ok": True, "results": results,
                    "elapsed": round(time.time() - t0, 2)}
        finally:
            self._busy = False

    def stop(self) -> None:
        self._stop = True
        if self._current:
            self._current["status"] = "stopping"
            self.mem.kv_set("agent.current", self._current)

    def current(self) -> Optional[dict]:
        return self._current

    def _cache_plan(self, task: str, steps: list[dict]) -> None:
        if len(self._plan_cache) >= PLAN_CACHE_MAX:
            self._plan_cache.clear()
        self._plan_cache[task] = (time.time(), steps)

    def _get_cached_plan(self, task: str) -> Optional[list[dict]]:
        item = self._plan_cache.get(task)
        if not item:
            return None
        ts, steps = item
        if time.time() - ts > PLAN_CACHE_TTL:
            self._plan_cache.pop(task, None)
            return None
        return steps

    def _plan(self, task: str) -> list[dict]:
        cached = self._get_cached_plan(task)
        if cached:
            return cached
        t = (task or "").lower()
        steps: list[dict] = []
        if any(k in t for k in ("опублик", "пост", "видео",
                                "publish", "video")):
            steps.append({"tool": "tiktok_analyze",
                          "args": {"topic": "auto"}})
            steps.append({"tool": "tiktok_publish",
                          "args": {"topic": "auto"}})
        elif any(k in t for k in ("торг", "сделк", "trade",
                                  "bino", "binodex")):
            steps.append({"tool": "trading_trade",
                          "args": {"direction": "auto"}})
        elif any(k in t for k in ("прогрев", "warmup",
                                  "warm")):
            steps.append({"tool": "tiktok_warmup",
                          "args": {"count": 5}})
        elif any(k in t for k in ("анализ", "analyze",
                                  "тренд", "trend")):
            steps.append({"tool": "tiktok_analyze",
                          "args": {"topic": "auto"}})
        elif any(k in t for k in ("старт", "start", "запуст")):
            steps.append({"tool": "bot_start", "args": {}})
        elif any(k in t for k in ("стоп", "stop", "останов")):
            steps.append({"tool": "bot_stop", "args": {}})
        else:
            if self.llm.available():
                steps.append({"tool": "llm_ask",
                              "args": {"prompt": task}})
            else:
                steps.append({"tool": "memory_query",
                              "args": {"limit": 20}})
        self._cache_plan(task, steps)
        return steps

    async def _execute(self, step: dict) -> dict:
        tool = step.get("tool")
        args = step.get("args") or {}
        try:
            if tool == "tiktok_analyze":
                return await self._tiktok_analyze(args)
            if tool == "tiktok_publish":
                return await self._tiktok_publish(args)
            if tool == "tiktok_warmup":
                return await self._tiktok_warmup(args)
            if tool == "trading_trade":
                return await self._trading_trade(args)
            if tool == "bot_start":
                return self._bot_start()
            if tool == "bot_stop":
                return self._bot_stop()
            if tool == "memory_query":
                return {"ok": True,
                        "items": self.mem.recent_events(
                            limit=int(args.get("limit", 20)))}
            if tool == "llm_ask":
                return {"ok": True,
                        "answer": self.llm.ask(
                            args.get("prompt", ""))}
            return {"ok": False, "error": f"unknown tool {tool}"}
        except Exception as e:
            log.warning("agent tool %s: %s", tool, e)
            return {"ok": False, "error": str(e)}

    async def _tiktok_analyze(self, _args: dict) -> dict:
        bot = self._find_bot("tiktok")
        if not bot:
            return {"ok": False, "error": "no tiktok bot"}
        try:
            await bot._analyze_trends()
            return {"ok": True, "trends": len(
                bot.state.get("trends") or [])}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    async def _tiktok_publish(self, _args: dict) -> dict:
        bot = self._find_bot("tiktok")
        if not bot:
            return {"ok": False, "error": "no tiktok bot"}
        try:
            await bot._maybe_publish()
            return {"ok": True,
                    "posted_today": bot.state.get(
                        "posted_today", 0)}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    async def _tiktok_warmup(self, args: dict) -> dict:
        bot = self._find_bot("tiktok")
        if not bot:
            return {"ok": False, "error": "no tiktok bot"}
        try:
            n = int(args.get("count", 5))
            for _ in range(n):
                await bot._warmup_step()
            return {"ok": True, "steps": n}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    async def _trading_trade(self, _args: dict) -> dict:
        bot = self._find_bot("trading")
        if not bot:
            return {"ok": False, "error": "no trading bot"}
        try:
            await bot._trade_tick()
            return {"ok": True}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def _bot_start(self) -> dict:
        if not self.manager:
            return {"ok": False, "error": "no manager"}
        self.manager.start_all()
        return {"ok": True}

    def _bot_stop(self) -> dict:
        if not self.manager:
            return {"ok": False, "error": "no manager"}
        self.manager.stop_all()
        return {"ok": True}

    def _find_bot(self, kind: str):
        if not self.manager:
            return None
        try:
            for bid, task in self.manager._tasks.items():
                if task.kind == kind:
                    return getattr(task, "_bot", None)
        except Exception:
            return None
        return None


agent = VortexAgent()
