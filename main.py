from __future__ import annotations
import os, sys, asyncio, threading, signal, time
from pathlib import Path

os.environ.setdefault("QT_ENABLE_HIGHDPI_SCALING", "1")
os.environ.setdefault("QT_SCALE_FACTOR_ROUNDING_POLICY", "PassThrough")
os.environ.setdefault("PYTHONIOENCODING", "utf-8")

from PyQt6.QtCore import QTimer, QObject, pyqtSignal
from PyQt6.QtGui import QIcon
from PyQt6.QtWidgets import QApplication, QInputDialog

from config import store as cfg_store
from core.logger import get_logger, set_level
from core.manager import BotManager, BotTask
from core.bootstrap import ensure_all, is_bootstrapped
from ui.shell import Shell
from ui.pages.main import MainPage
from ui.pages.settings import SettingsPage
from ui.pages.tiktok_page import TikTokPage
from ui.pages.chart_page import ChartPage
from ui.pages.screen_page import ScreenPage
from core.tiktok.session import TikTokAccountStore, TikTokAdder
from core.trading.account import TradingAccountStore
from core.tiktok.engine import TikTokBot
from core.tiktok.generator import VideoGenerator
from core.trading.engine import TradingBot
from core.browser import BotBrowser
from core.browser_selector import pick_engine
from core.browser_warmup import warm_all_threadsafe
from core.selectors import SelectorRegistry

log = get_logger("vortex.main")

APP_DIR = cfg_store.app_dir()
try:
    DATA_DIR = APP_DIR / "data"
    DATA_DIR.mkdir(parents=True, exist_ok=True)
except Exception:
    DATA_DIR = Path(os.environ.get(
        "TEMP", str(Path.home()))) / "VortexBots" / "data"
    DATA_DIR.mkdir(parents=True, exist_ok=True)


class AsyncBridge(QObject):
    code_requested = pyqtSignal(str, object)
    status = pyqtSignal(str)


bridge = AsyncBridge()


def _run_loop(loop: asyncio.AbstractEventLoop) -> None:
    asyncio.set_event_loop(loop)
    loop.run_forever()


def make_ask_code(loop: asyncio.AbstractEventLoop):
    async def ask_code(prompt: str) -> str:
        fut = loop.create_future()

        def _emit():
            bridge.code_requested.emit(prompt, fut)
        try:
            loop.call_soon_threadsafe(_emit)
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

        self.loop = asyncio.new_event_loop()
        self.loop_thread = threading.Thread(
            target=_run_loop, args=(self.loop,), daemon=True)
        self.loop_thread.start()

        self.tt_store = TikTokAccountStore(DATA_DIR)
        self.tr_store = TradingAccountStore(DATA_DIR)
        self.selectors = SelectorRegistry(DATA_DIR)

        self.generator = VideoGenerator(
            self.cfg["tiktok"], DATA_DIR / "videos")

        self.manager = BotManager()

        self.shell = Shell()
        if (APP_DIR / "VortexBots.ico").exists():
            self.shell.setWindowIcon(
                QIcon(str(APP_DIR / "VortexBots.ico")))

        self.main_page = MainPage(manager=self.manager)
        self.settings_page = SettingsPage()
        self.tiktok_page = TikTokPage(
            self.tt_store,
            adder=TikTokAdder(self.tt_store,
                              make_ask_code(self.loop)),
            loop=self.loop)
        self.chart_page = ChartPage(
            self.tr_store, self.cfg["trading"]["site"])
        self.screen_page = ScreenPage()

        self.shell.register_page("main", self.main_page)
        self.shell.register_page("tiktok", self.tiktok_page)
        self.shell.register_page("screen", self.screen_page)
        self.shell.register_page("chart", self.chart_page)
        self.shell.register_page("settings", self.settings_page)

        self._rebuild_bots()

        self.shell.start_requested.connect(self.start_all)
        self.shell.stop_requested.connect(self.stop_all)
        self.shell.restart_requested.connect(self.restart_all)
        self.settings_page.saved.connect(self._on_settings_saved)
        self.tiktok_page.account_added.connect(
            lambda _a: self._rebuild_bots())
        self.tiktok_page.account_removed.connect(
            lambda _a: self._rebuild_bots())
        self.chart_page.account_added.connect(
            lambda _a: self._rebuild_bots())
        self.chart_page.account_removed.connect(
            lambda _a: self._rebuild_bots())

        self._status_timer = QTimer(self.shell)
        self._status_timer.timeout.connect(self._refresh_status)
        self._status_timer.start(1000)

        self.shell.show()
        log.info("vortex started, data=%s", DATA_DIR)
        self._run_bootstrap_async()

    def _run_bootstrap_async(self) -> None:
        def worker():
            if not is_bootstrapped():
                self.shell.set_status(
                    "first-run setup: check deps, browsers, ffmpeg…")
                try:
                    ensure_all(self.cfg)
                except Exception as e:
                    log.error("bootstrap failed: %s", e)
            self.shell.set_status("warming engines…")
            warm_all_threadsafe(self.loop)
            try:
                from core.llm import LLM
                llm = LLM(self.cfg.get("llm") or {})
                if not llm.available():
                    llm.ensure_installed()
                    llm.ensure_model()
                if llm.available():
                    log.info("[bootstrap] LLM ready: %s",
                             llm.provider[2])
            except Exception as e:
                log.warning("[bootstrap] LLM: %s", e)
            self._autostart_if_ready()

        threading.Thread(target=worker, daemon=True).start()

    def _autostart_if_ready(self) -> None:
        if self._autostarted:
            return
        bots = self.manager.list_bots()
        if not bots:
            self.shell.set_status("no accounts yet · add one")
            return
        self._autostarted = True
        self.shell.set_status("autostart: starting bots…")
        self.start_all()

    def _rebuild_bots(self) -> None:
        for bid in list(self.manager.list_bots()):
            self.manager.unregister(bid)

        ask = make_ask_code(self.loop)

        for acc in self.tt_store.accounts:
            engine = pick_engine(f"tiktok:{acc['id']}")
            browser = BotBrowser(acc["id"], headless=False,
                                 engine=engine)
            bot = TikTokBot(acc["id"], self.cfg["tiktok"],
                            browser, DATA_DIR, ask_code=ask,
                            selectors=self.selectors)
            bot._gen = self.generator
            task = BotTask(f"tiktok:{acc['id']}", "tiktok",
                           self._asyncio_runner(bot))
            task.engine = browser.engine
            self.manager.register(task)

        for acc in self.tr_store.accounts:
            engine = pick_engine(f"trading:{acc['id']}")
            browser = BotBrowser(acc["id"], headless=False,
                                 engine=engine)
            creds = {"email": acc["email"],
                     "password": acc.get("password", "")}
            bot = TradingBot(acc["id"], self.cfg["trading"],
                             browser, DATA_DIR, creds,
                             ask_code=ask,
                             selectors=self.selectors)
            task = BotTask(f"trading:{acc['id']}", "trading",
                           self._asyncio_runner(bot))
            task.engine = browser.engine
            self.manager.register(task)

        bots = self.manager.list_bots()
        tiles = []
        for b in bots:
            task = self.manager._tasks.get(b["bot_id"])
            engine = getattr(task, "engine", "") if task else ""
            tiles.append({
                "id": b["bot_id"], "kind": b["kind"],
                "title": b["bot_id"].split(":", 1)[-1],
                "engine": engine})
        self.screen_page.set_bots(tiles)

        if bots and not self._autostarted:
            QTimer.singleShot(1500, self._autostart_if_ready)

    def _asyncio_runner(self, bot):
        def runner():
            fut = asyncio.run_coroutine_threadsafe(bot.run(),
                                                   self.loop)
            try:
                fut.result()
            except Exception as e:
                log.error("bot %s failed: %s",
                          type(bot).__name__, e)
                raise
        return runner

    def start_all(self) -> None:
        self.shell.set_status("starting bots…")
        threading.Thread(target=self.manager.start_all,
                         daemon=True).start()

    def stop_all(self) -> None:
        self.shell.set_status("stopping bots…")
        threading.Thread(target=self.manager.stop_all,
                         daemon=True).start()

    def restart_all(self) -> None:
        self.shell.set_status("restarting bots…")
        threading.Thread(target=self.manager.restart_all,
                         daemon=True).start()

    def _on_settings_saved(self) -> None:
        self.cfg = cfg_store.load()
        set_level(self.cfg["runtime"]["log_level"])
        self._rebuild_bots()
        self.shell.set_status("settings applied")

    def _refresh_status(self) -> None:
        bots = self.manager.list_bots()
        alive = sum(1 for b in bots if b.get("alive"))
        if not bots:
            self.shell.set_status("idle · no bots")
        else:
            self.shell.set_status(
                f"{alive}/{len(bots)} bots alive")

    def shutdown(self) -> None:
        log.info("shutdown requested")
        try:
            self.manager.stop_all()
        except Exception as e:
            log.warning("stop_all: %s", e)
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
    app.setApplicationDisplayName("Vortex")
    if (APP_DIR / "VortexBots.ico").exists():
        app.setWindowIcon(QIcon(str(APP_DIR / "VortexBots.ico")))

    vortex = VortexApp(app)

    def _on_sigint(*_):
        vortex.shutdown()
        app.quit()

    signal.signal(signal.SIGINT, _on_sigint)
    app.aboutToQuit.connect(vortex.shutdown)

    def _handle_code(prompt: str, fut):
        code, ok = QInputDialog.getText(
            None, "Код подтверждения", prompt)
        if not ok:
            code = ""
        if not fut.done():
            fut.set_result(code)
    bridge.code_requested.connect(
        lambda p, f: QTimer.singleShot(
            0, lambda: _handle_code(p, f)))

    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
