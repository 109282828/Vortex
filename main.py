from __future__ import annotations
import os, sys, asyncio, threading, signal, time, json
from pathlib import Path

os.environ.setdefault("QT_ENABLE_HIGHDPI_SCALING", "1")
os.environ.setdefault("QT_SCALE_FACTOR_ROUNDING_POLICY", "PassThrough")
os.environ.setdefault("PYTHONIOENCODING", "utf-8")
os.environ.setdefault("QTWEBENGINE_CHROMIUM_FLAGS", "--disable-gpu-sandbox")

from PyQt6.QtCore import QTimer, QObject, pyqtSignal
from PyQt6.QtGui import QIcon
from PyQt6.QtWidgets import QApplication

from config import store as cfg_store
from core.logger import get_logger, set_level
from core.manager import BotManager, BotTask
from core.bootstrap import ensure_all, is_bootstrapped
from ui.shell import Shell
from core.tiktok.session import TikTokAccountStore, TikTokAdder
from core.trading.account import TradingAccountStore
from core.tiktok.engine import TikTokBot
from core.tiktok.generator import VideoGenerator
from core.trading.engine import TradingBot
from core.browser import BotBrowser
from core.browser_selector import pick_engine
from core.selectors import SelectorRegistry
from core.selfcheck import selfcheck
from core.memory import get_memory
from core.analytics import analytics
from core.agent import agent as vortex_agent
from core.security import guard
from core.notify.telegram import get_notifier
from core.runtime_keeper import get_keeper
from ui.pages.screen_page import bus as frame_bus

log = get_logger("vortex.main")

APP_DIR = cfg_store.app_dir()
try:
    DATA_DIR = APP_DIR / "data"
    DATA_DIR.mkdir(parents=True, exist_ok=True)
except Exception:
    DATA_DIR = Path(os.environ.get("TEMP", str(Path.home()))) / "VortexBots" / "data"
    DATA_DIR.mkdir(parents=True, exist_ok=True)


class AsyncBridge(QObject):
    code_requested = pyqtSignal(str, object)


bridge = AsyncBridge()


def _run_loop(loop: asyncio.AbstractEventLoop) -> None:
    asyncio.set_event_loop(loop)
    loop.run_forever()


def make_ask_code(loop: asyncio.AbstractEventLoop, bridge_obj):
    async def ask_code(prompt: str) -> str:
        fut = loop.create_future()

        def _on_submit(code: str):
            if not fut.done():
                try:
                    loop.call_soon_threadsafe(fut.set_result, code or "")
                except Exception:
                    pass

        try:
            bridge_obj.set_code_callback(_on_submit)
            loop.call_soon_threadsafe(bridge_obj.codeRequested.emit, prompt)
        except Exception:
            if not fut.done():
                fut.set_result("")
            return ""
        try:
            return await asyncio.wait_for(fut, timeout=180)
        except asyncio.TimeoutError:
            if not fut.done():
                fut.set_result("")
            return ""
    return ask_code


class VortexApp:
    def __init__(self, app: QApplication):
        self.app = app
        self.cfg = cfg_store.load()
        set_level(self.cfg["runtime"]["log_level"])
        self._autostarted = False
        self._last_bots_sig = ""
        self._last_kpi_ts = 0.0
        self._last_modules_ts = 0.0
        self._last_agent_sig = ""
        self._last_watch_ts = 0.0

        self.mem = get_memory()
        self.notifier = get_notifier()
        self.notifier.configure(self.cfg)

        self.loop = asyncio.new_event_loop()
        self.loop_thread = threading.Thread(target=_run_loop, args=(self.loop,), daemon=True)
        self.loop_thread.start()

        self.tt_store = TikTokAccountStore(DATA_DIR)
        self.tr_store = TradingAccountStore(DATA_DIR)
        self.selectors = SelectorRegistry(DATA_DIR)
        self.generator = VideoGenerator(self.cfg["tiktok"], DATA_DIR / "videos")
        self.manager = BotManager()
        vortex_agent.manager = self.manager

        self.shell = Shell()
        self.bridge = self.shell.bridge

        self.bridge.startRequested.connect(self.start_all)
        self.bridge.stopRequested.connect(self.stop_all)
        self.bridge.restartRequested.connect(self.restart_all)
        self.bridge.tiktokAddRequested.connect(self._add_tiktok)
        self.bridge.tradingAddRequested.connect(self._add_trading)
        self.bridge.removeAccountRequested.connect(self._remove_account)
        self.bridge.configSaveRequested.connect(self._save_cfg)
        self.bridge.configGetRequested.connect(self._send_cfg)
        self.bridge.accountsGetRequested.connect(self._send_accounts)
        self.bridge.requestKpisRequested.connect(self._send_kpis)
        self.bridge.requestModulesRequested.connect(self._send_modules)
        self.bridge.requestTimeseriesRequested.connect(self._send_timeseries)
        self.bridge.requestActionsRequested.connect(self._send_actions)
        self.bridge.requestLogsRequested.connect(self._send_logs)
        self.bridge.agentRunRequested.connect(self._agent_run)
        self.bridge.agentStopRequested.connect(self._agent_stop)
        self.bridge.analyticsExportRequested.connect(self._analytics_export)
        self.bridge.telegramTestRequested.connect(self._telegram_test)

        frame_bus.frame.connect(lambda bid, b64: self.bridge.frameReady.emit(bid, b64))

        self._log_buf: list[str] = []
        self._log_path = DATA_DIR.parent / "logs" / "vortex.log"
        self._last_log_size = 0
        self._pending_bots_sig: str = ""

        try:
            guard.configure(self.cfg)
        except Exception:
            pass

        self._assign_numbers()
        self._rebuild_bots()
        self._send_accounts()
        self._send_cfg()
        self._send_kpis(force=True)
        self._send_modules(force=True)

        self._timer = QTimer(self.shell)
        self._timer.timeout.connect(self._tick_ui)
        self._timer.start(1000)

        self.keeper = get_keeper()
        self.keeper.heartbeat_fn = lambda: self._last_kpi_ts
        self.keeper.alert_fn = self._keeper_alert
        self.keeper.start(20.0, prevent_sleep=True)

        self.shell.show()
        log.info("vortex started, data=%s", DATA_DIR)

        try:
            if self.cfg.get("security", {}).get("watch_intrusions", True):
                guard.start_monitor(15.0)
        except Exception as e:
            log.warning("guard monitor: %s", e)

        if self.notifier.enabled and self.cfg.get("telegram", {}).get("notify_on_start", True):
            self.notifier.send_async(
                "🚀 <b>Vortex стартовал</b>\n"
                f"Боты: {len(self.manager.list_bots())} · время {time.strftime('%H:%M:%S')}")

        self._run_bootstrap_async()

    def _tg_interval_min(self) -> float:
        try:
            return float(self.cfg.get("telegram", {}).get("interval_min", 10) or 10)
        except Exception:
            return 10.0

    def _keeper_alert(self, kind: str, text: str) -> None:
        try:
            self.notifier.alert(kind, text)
        except Exception:
            pass

    def _telegram_test(self) -> None:
        try:
            self.notifier.configure(self.cfg)
            if not self.notifier.enabled:
                self.shell.set_status("telegram disabled")
                return
            ok = self.notifier.send("✅ <b>Vortex Watch</b>\nТестовое сообщение — уведомления работают.")
            self.shell.set_status("telegram test sent" if ok else "telegram failed")
        except Exception as e:
            log.warning("telegram test: %s", e)
            self.shell.set_status("telegram error")

    def _assign_numbers(self) -> None:
        try:
            used_t = {int(a.get("number", 0)) for a in self.tt_store.accounts
                      if str(a.get("number", "")).isdigit()}
            for a in self.tt_store.accounts:
                if not a.get("number"):
                    for n in range(1, 21):
                        if n not in used_t:
                            a["number"] = n
                            used_t.add(n)
                            break
            used_b = {int(a.get("number", 0)) for a in self.tr_store.accounts
                      if str(a.get("number", "")).isdigit()}
            for a in self.tr_store.accounts:
                if not a.get("number"):
                    for n in range(1, 21):
                        if n not in used_b:
                            a["number"] = n
                            used_b.add(n)
                            break
            self.tt_store._save()
            self.tr_store._save()
        except Exception as e:
            log.warning("assign_numbers: %s", e)

    def _run_bootstrap_async(self) -> None:
        def worker():
            try:
                guard.sanitize_log_file()
                guard.backup("startup")
                guard.check_integrity()
            except Exception as e:
                log.warning("security startup: %s", e)
            if not is_bootstrapped():
                self.shell.set_status("check deps, browsers, ffmpeg…")
                try:
                    ensure_all(self.cfg)
                except Exception as e:
                    log.error("bootstrap failed: %s", e)
            self.shell.set_status("self-check…")
            try:
                selfcheck(self.cfg)
            except Exception as e:
                log.warning("selfcheck: %s", e)
            try:
                from core.llm import LLM
                llm = LLM(self.cfg.get("llm") or {})
                if not llm.available():
                    llm.ensure_installed()
                    llm.ensure_model()
                if llm.available():
                    log.info("[bootstrap] LLM ready: %s", llm.provider[2])
            except Exception as e:
                log.warning("[bootstrap] LLM: %s", e)
            self._autostart_if_ready()

        threading.Thread(target=worker, daemon=True).start()

    def _autostart_if_ready(self) -> None:
        if self._autostarted:
            return
        if not self.cfg.get("runtime", {}).get("auto_restart", True):
            return
        bots = self.manager.list_bots()
        if not bots:
            self.shell.set_status("no accounts yet · add one")
            return
        self._autostarted = True
        self.shell.set_status("autostart: starting bots…")
        self.start_all()

    def _send_accounts(self) -> None:
        payload = {
            "tiktok": [{"id": a["id"], "login": a.get("login", ""),
                        "topic": a.get("topic", "auto"),
                        "number": a.get("number", 0)} for a in self.tt_store.accounts],
            "trading": [{"id": a["id"], "email": a.get("email", ""),
                         "demo": a.get("demo", True),
                         "number": a.get("number", 0)} for a in self.tr_store.accounts],
        }
        self.bridge.accountsChanged.emit(json.dumps(payload, ensure_ascii=False))

    def _send_cfg(self) -> None:
        try:
            data = cfg_store.load()
            self.bridge.configChanged.emit(json.dumps(data, ensure_ascii=False, indent=2))
        except Exception as e:
            log.warning("send cfg: %s", e)

    def _save_cfg(self, payload: str) -> None:
        try:
            data = json.loads(payload)
            cfg_store.save(data)
            self.cfg = cfg_store.load()
            set_level(self.cfg["runtime"]["log_level"])
            self.notifier.configure(self.cfg)
            guard.configure(self.cfg)
            self._rebuild_bots()
            self._send_cfg()
            self.shell.set_status("settings saved")
        except Exception as e:
            log.error("save cfg: %s", e)

    def _add_tiktok(self, login: str, password: str) -> None:
        def run():
            try:
                adder = TikTokAdder(self.tt_store, make_ask_code(self.loop, self.bridge))
                fut = asyncio.run_coroutine_threadsafe(
                    adder.add_account(login, password, {}), self.loop)
                acc = fut.result()
                self._assign_numbers()
                self._send_accounts()
                self._rebuild_bots()
                self.shell.set_status(f"tiktok added: {acc['id']}")
                self.notifier.send_async(
                    f"➕ TikTok аккаунт добавлен: T{acc.get('number', '?')}")
            except Exception as e:
                log.error("add tiktok: %s", e)
                self.shell.set_status(f"tiktok error: {e}")
                self.notifier.send_async(f"❌ Ошибка добавления TikTok: {e}")
        threading.Thread(target=run, daemon=True).start()

    def _add_trading(self, email: str) -> None:
        try:
            acc = self.tr_store.add(email, demo=True)
            self._assign_numbers()
            self._send_accounts()
            self._rebuild_bots()
            self.shell.set_status(f"trading added: {acc['id']}")
            self.notifier.send_async(
                f"➕ BinoDex аккаунт добавлен: B{acc.get('number', '?')}")
        except Exception as e:
            log.error("add trading: %s", e)
            self.shell.set_status(f"trading error: {e}")
            self.notifier.send_async(f"❌ Ошибка добавления BinoDex: {e}")

    def _remove_account(self, kind: str, account_id: str) -> None:
        try:
            if kind == "tiktok":
                self.tt_store.remove(account_id)
            elif kind == "trading":
                self.tr_store.remove(account_id)
            self._send_accounts()
            self._rebuild_bots()
        except Exception as e:
            log.error("remove account: %s", e)

    def _rebuild_bots(self) -> None:
        for bid in list(self.manager.list_bots()):
            self.manager.unregister(bid)

        ask = make_ask_code(self.loop, self.bridge)

        for acc in self.tt_store.accounts:
            engine = pick_engine(f"tiktok:{acc['id']}")
            browser = BotBrowser(acc["id"], headless=False, engine=engine)
            bot = TikTokBot(acc["id"], self.cfg["tiktok"], browser,
                            DATA_DIR, ask_code=ask, selectors=self.selectors)
            bot._gen = self.generator
            task = BotTask(f"tiktok:{acc['id']}", "tiktok", self._asyncio_runner(bot))
            task.engine = browser.engine
            task._bot = bot
            self.manager.register(task)

        for acc in self.tr_store.accounts:
            engine = pick_engine(f"trading:{acc['id']}")
            browser = BotBrowser(acc["id"], headless=False, engine=engine)
            creds = {"email": acc["email"]}
            bot = TradingBot(acc["id"], self.cfg["trading"], browser,
                             DATA_DIR, creds, ask_code=ask, selectors=self.selectors)
            task = BotTask(f"trading:{acc['id']}", "trading", self._asyncio_runner(bot))
            task.engine = browser.engine
            task._bot = bot
            self.manager.register(task)

        self._last_bots_sig = ""
        self._send_bots()

    def _asyncio_runner(self, bot):
        def runner():
            fut = asyncio.run_coroutine_threadsafe(bot.run(), self.loop)
            try:
                fut.result()
            except Exception as e:
                log.error("bot %s failed: %s", type(bot).__name__, e)
                if self.cfg.get("telegram", {}).get("notify_on_error", True):
                    self.notifier.send_async(
                        f"❌ Бот упал: {type(bot).__name__}: {e}")
                raise
        return runner

    def _bot_label(self, bot_id: str) -> str:
        try:
            kind, acc_id = bot_id.split(":", 1)
            store = self.tt_store if kind == "tiktok" else self.tr_store
            for a in store.accounts:
                if a.get("id") == acc_id:
                    num = a.get("number", 0)
                    prefix = "T" if kind == "tiktok" else "B"
                    return f"{prefix}{num}"
        except Exception:
            pass
        prefix = "T" if bot_id.startswith("tiktok:") else "B"
        return prefix + bot_id.split(":", 1)[-1][-4:]

    def _send_bots(self, force: bool = False) -> None:
        bots = self.manager.list_bots()
        payload = []
        for b in bots:
            task = self.manager._tasks.get(b["bot_id"])
            engine = getattr(task, "engine", "") if task else ""
            bid = b.get("bot_id", "")
            payload.append({"id": bid, "kind": b["kind"],
                            "alive": b.get("alive", False),
                            "engine": engine,
                            "title": self._bot_label(bid)})
        sig = json.dumps(payload, ensure_ascii=False)
        if not force and sig == self._last_bots_sig:
            return
        self._last_bots_sig = sig
        self._pending_bots_sig = sig
        self.bridge.botsChanged.emit(sig)

    def _send_kpis(self, force: bool = False) -> None:
        now = time.time()
        if not force and now - self._last_kpi_ts < 2.0:
            return
        self._last_kpi_ts = now
        data = analytics.kpi(manager=self.manager, force=force)
        self.bridge.kpisChanged.emit(json.dumps(data, ensure_ascii=False))

    def _send_modules(self, force: bool = False) -> None:
        now = time.time()
        if not force and now - self._last_modules_ts < 5.0:
            return
        self._last_modules_ts = now
        data = analytics.module_status(force=force)
        self.bridge.modulesChanged.emit(json.dumps(data, ensure_ascii=False))

    def _send_timeseries(self, days: int = 7) -> None:
        data = analytics.timeseries(days=int(days))
        self.bridge.timeseriesChanged.emit(json.dumps(data, ensure_ascii=False))

    def _send_actions(self) -> None:
        data = analytics.recent_actions(limit=20)
        self.bridge.actionsChanged.emit(json.dumps(data, ensure_ascii=False))

    def _send_logs(self) -> None:
        self.bridge.logsReset.emit("")
        for line in self._log_buf[-200:]:
            self.bridge.logLine.emit(line)

    def _agent_run(self, task: str) -> None:
        def run():
            try:
                fut = asyncio.run_coroutine_threadsafe(vortex_agent.run(task), self.loop)
                fut.result()
            except Exception as e:
                log.error("agent: %s", e)
        threading.Thread(target=run, daemon=True).start()

    def _agent_stop(self) -> None:
        try:
            vortex_agent.stop()
        except Exception:
            pass

    def _analytics_export(self) -> None:
        try:
            out = analytics.export_csv(DATA_DIR / "analytics.csv")
            self.shell.set_status(f"csv: {out.name}")
        except Exception as e:
            log.error("export csv: %s", e)

    def _tail_log(self, lines: int = 30) -> None:
        try:
            if not self._log_path.exists():
                return
            size = self._log_path.stat().st_size
            if size == self._last_log_size:
                return
            self._last_log_size = size
            with self._log_path.open("r", encoding="utf-8", errors="ignore") as f:
                buf = f.readlines()[-lines:]
            for line in buf:
                line = line.rstrip()
                if line and line not in self._log_buf:
                    self._log_buf.append(line)
                    self.bridge.logLine.emit(line)
            if len(self._log_buf) > 400:
                self._log_buf = self._log_buf[-300:]
        except Exception:
            pass

    def _tick_ui(self) -> None:
        try:
            if getattr(self, "keeper", None):
                self.keeper.heartbeat()
            self._send_bots()
            self._send_kpis()
            self._send_modules()
            self._tail_log()
            cur = vortex_agent.current()
            if cur is not None:
                sig = json.dumps(cur, ensure_ascii=False, sort_keys=True)
                if sig != self._last_agent_sig:
                    self._last_agent_sig = sig
                    self.bridge.agentChanged.emit(sig)

            now = time.time()
            interval_s = max(60.0, self._tg_interval_min() * 60.0)
            if self.notifier.enabled and now - self._last_watch_ts >= interval_s:
                self._last_watch_ts = now
                threading.Thread(target=self.notifier.report_if_due,
                                 args=(self.manager, True, self._tg_interval_min()),
                                 daemon=True).start()
        except Exception:
            pass

    def start_all(self) -> None:
        self.shell.set_status("starting bots…")
        threading.Thread(target=self.manager.start_all, daemon=True).start()
        if self.notifier.enabled and self.cfg.get("telegram", {}).get("notify_on_start", True):
            self.notifier.send_async("▶️ <b>Боты запускаются</b>")

    def stop_all(self) -> None:
        self.shell.set_status("stopping bots…")
        threading.Thread(target=self.manager.stop_all, daemon=True).start()
        if self.notifier.enabled and self.cfg.get("telegram", {}).get("notify_on_stop", True):
            self.notifier.send_async("⏸ <b>Боты остановлены</b>")

    def restart_all(self) -> None:
        self.shell.set_status("restarting bots…")
        threading.Thread(target=self.manager.restart_all, daemon=True).start()
        if self.notifier.enabled:
            self.notifier.send_async("🔄 <b>Перезапуск ботов</b>")

    def shutdown(self) -> None:
        log.info("shutdown requested")
        try:
            guard.backup("shutdown")
        except Exception:
            pass
        try:
            guard.stop_monitor()
        except Exception:
            pass
        try:
            if getattr(self, "keeper", None):
                self.keeper.stop()
        except Exception:
            pass
        try:
            self.manager.stop_all()
        except Exception as e:
            log.warning("stop_all: %s", e)
        if self.notifier.enabled and self.cfg.get("telegram", {}).get("notify_on_stop", True):
            try:
                self.notifier.send("🛑 <b>Vortex остановлен</b>")
            except Exception:
                pass
        try:
            self.mem.close()
        except Exception:
            pass
        try:
            self.loop.call_soon_threadsafe(self.loop.stop)
        except Exception:
            pass
        time.sleep(0.3)


def main() -> int:
    try:
        os.makedirs(str(APP_DIR), exist_ok=True)
    except Exception:
        pass

    app = QApplication(sys.argv)
    app.setApplicationName("VortexBots")
    app.setApplicationDisplayName("Vortex 2.0")
    ico = APP_DIR / "VortexBots.ico"
    if ico.exists():
        app.setWindowIcon(QIcon(str(ico)))

    vortex = VortexApp(app)

    def _on_sigint(*_):
        vortex.shutdown()
        app.quit()

    signal.signal(signal.SIGINT, _on_sigint)
    app.aboutToQuit.connect(vortex.shutdown)
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
