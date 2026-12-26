from __future__ import annotations
import os, sys, asyncio, threading, signal, time, random
from pathlib import Path

# --- высокий DPI до создания QApplication ---
os.environ.setdefault("QT_ENABLE_HIGHDPI_SCALING", "1")
os.environ.setdefault("QT_SCALE_FACTOR_ROUNDING_POLICY", "PassThrough")

from PyQt6.QtCore import Qt, QTimer, QObject, pyqtSignal
from PyQt6.QtGui import QIcon
from PyQt6.QtWidgets import QApplication

from config import store as cfg_store
from core.logger import get_logger, set_level
from core.manager import BotManager, BotTask
from core.recovery import heal
from ui.shell import Shell
from ui.pages.main import MainPage
from ui.pages.settings import SettingsPage
from ui.pages.tiktok_page import TikTokPage
from ui.pages.chart_page import ChartPage
from ui.pages.screen_page import ScreenPage, bus as frame_bus
from core.tiktok.session import TikTokAccountStore, TikTokAdder
from core.trading.account import TradingAccountStore
from core.tiktok.engine import TikTokBot
from core.tiktok.generator import VideoGenerator
from core.trading.engine import TradingBot
from core.browser import BotBrowser

log = get_logger("vortex.main")
APP_DIR = cfg_store.app_dir()
DATA_DIR = APP_DIR / "data"
DATA_DIR.mkdir(parents=True, exist_ok=True)

# ---------- мост asyncio → Qt ----------

class AsyncBridge(QObject):
    code_requested = pyqtSignal(str, object)   # (prompt, future)
    status = pyqtSignal(str)

bridge = AsyncBridge()

def _run_loop(loop: asyncio.AbstractEventLoop) -> None:
    asyncio.set_event_loop(loop)
    loop.run_forever()

# ---------- ask_code callback для ботов ----------

def make_ask_code(loop: asyncio.AbstractEventLoop):
    async def ask_code(prompt: str) -> str:
        fut = loop.create_future()
        bridge.code_requested.emit(prompt, fut)
        return await fut
    return ask_code

# ---------- приложение ----------

class VortexApp:
    def __init__(self, app: QApplication):
        self.app = app
        self.cfg = cfg_store.load()
        set_level(self.cfg["runtime"]["log_level"])

        self.loop = asyncio.new_event_loop()
        self.loop_thread = threading.Thread(
            target=_run_loop, args=(self.loop,), daemon=True)
        self.loop_thread.start()

        # --- stores ---
        self.tt_store = TikTokAccountStore(DATA_DIR)
        self.tr_store = TradingAccountStore(DATA_DIR)

        # --- generator ---
        self.generator = VideoGenerator(
            self.cfg["tiktok"], DATA_DIR / "videos")

        # --- window ---
        self.shell = Shell()
        if (APP_DIR / "VortexBots.ico").exists():
            self.shell.setWindowIcon(QIcon(str(APP_DIR / "VortexBots.ico")))

        # --- pages ---
        self.main_page = MainPage()
        self.settings_page = SettingsPage()
        self.tiktok_page = TikTokPage(
            self.tt_store,
            adder=TikTokAdder(self.tt_store, make_ask_code(self.loop)))
        self.chart_page = ChartPage(self.tr_store,
                                    self.cfg["trading"]["site"])
        self.screen_page = ScreenPage()

        self.shell.register_page("main", self.main_page)
        self.shell.register_page("tiktok", self.tiktok_page)
        self.shell.register_page("screen", self.screen_page)
        self.shell.register_page("chart", self.chart_page)
        self.shell.register_page("settings", self.settings_page)

        # --- manager ---
        self.manager = BotManager()
        self._rebuild_bots()

        # --- signals ---
        self.shell.start_requested.connect(self.start_all)
        self.shell.stop_requested.connect(self.stop_all)
        self.shell.restart_requested.connect(self.restart_all)
        self.settings_page.saved.connect(self._on_settings_saved)
        self.tiktok_page.account_added.connect(
            lambda _a: self._rebuild_bots())
        self.chart_page.account_added.connect(
            lambda _a: self._rebuild_bots())

        # --- status refresh ---
        self._status_timer = QTimer(self.shell)
        self._status_timer.timeout.connect(self._refresh_status)
        self._status_timer.start(1000)

        self.shell.show()
        log.info("vortex started, data=%s", DATA_DIR)

    # ---------- bots ----------

    def _rebuild_bots(self) -> None:
        for bid in list(self.manager.list_bots()):
            self.manager.unregister(bid)

        for acc in self.tt_store.accounts:
            bid = f"tiktok:{acc['id']}"
            browser = BotBrowser(acc["id"], headless=False)
            cfg_t = self.cfg["tiktok"]
            bot = TikTokBot(acc["id"], cfg_t, browser, DATA_DIR)
            bot._gen = self.generator
            self.manager.register(BotTask(
                bid, "tiktok", self._asyncio_runner(bot)))

        for acc in self.tr_store.accounts:
            bid = f"trading:{acc['id']}"
            browser = BotBrowser(acc["id"], headless=False)
            creds = {"email": acc["email"], "password": acc.get("password", "")}
            bot = TradingBot(acc["id"], self.cfg["trading"], browser,
                             DATA_DIR, creds,
                             ask_code=make_ask_code(self.loop))
            self.manager.register(BotTask(
                bid, "trading", self._asyncio_runner(bot)))

        bots = self.manager.list_bots()
        self.screen_page.set_bots([
            {"id": b["bot_id"], "kind": b["kind"],
             "title": b["bot_id"].split(":", 1)[-1]}
            for b in bots
        ])

    def _asyncio_runner(self, bot):
        """Запускает async-бота в общем event loop из потока менеджера."""
        def runner():
            fut = asyncio.run_coroutine_threadsafe(bot.run(), self.loop)
            try:
                fut.result()
            except Exception as e:
                log.error("bot %s failed: %s", type(bot).__name__, e)
                raise
        return runner

    # ---------- control ----------

    def start_all(self) -> None:
        self.shell.set_status("starting bots…")
        threading.Thread(target=self.manager.start_all, daemon=True).start()

    def stop_all(self) -> None:
        self.shell.set_status("stopping bots…")
        threading.Thread(target=self.manager.stop_all, daemon=True).start()

    def restart_all(self) -> None:
        self.shell.set_status("restarting bots…")
        threading.Thread(target=self.manager.restart_all, daemon=True).start()

    def _on_settings_saved(self) -> None:
        self.cfg = cfg_store.load()
        set_level(self.cfg["runtime"]["log_level"])
        self._rebuild_bots()
        self.shell.set_status("settings applied")

    # ---------- status ----------

    def _refresh_status(self) -> None:
        bots = self.manager.list_bots()
        alive = sum(1 for b in bots if b.get("alive"))
        if not bots:
            self.shell.set_status("idle · no bots")
        else:
            self.shell.set_status(f"{alive}/{len(bots)} bots alive")

    # ---------- shutdown ----------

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

# ---------- entry ----------

def main() -> int:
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

    # код запрашивается в отдельном окне — простое решение через QInputDialog
    from PyQt6.QtWidgets import QInputDialog
    def _handle_code(prompt: str, fut):
        code, ok = QInputDialog.getText(None, "Код подтверждения", prompt)
        if not ok:
            code = ""
        if not fut.done():
            fut.set_result(code)
    bridge.code_requested.connect(
        lambda p, f: QTimer.singleShot(0, lambda: _handle_code(p, f)))

    return app.exec()

if __name__ == "__main__":
    sys.exit(main())
