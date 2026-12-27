from __future__ import annotations
from pathlib import Path
from typing import Callable, Optional

from PyQt6.QtCore import QObject, QUrl, pyqtSignal, pyqtSlot
from PyQt6.QtGui import QIcon
from PyQt6.QtWebChannel import QWebChannel
from PyQt6.QtWebEngineCore import QWebEngineSettings
from PyQt6.QtWebEngineWidgets import QWebEngineView
from PyQt6.QtWidgets import QMainWindow, QWidget, QVBoxLayout

from config.store import app_dir


class WebBridge(QObject):
    botsChanged = pyqtSignal(str)
    statusChanged = pyqtSignal(str)
    logLine = pyqtSignal(str)
    logsReset = pyqtSignal(str)
    frameReady = pyqtSignal(str, str)
    kpisChanged = pyqtSignal(str)
    codeRequested = pyqtSignal(str)
    configChanged = pyqtSignal(str)
    accountsChanged = pyqtSignal(str)
    modulesChanged = pyqtSignal(str)
    timeseriesChanged = pyqtSignal(str)
    actionsChanged = pyqtSignal(str)
    agentChanged = pyqtSignal(str)

    startRequested = pyqtSignal()
    stopRequested = pyqtSignal()
    restartRequested = pyqtSignal()
    tiktokAddRequested = pyqtSignal(str, str)
    tradingAddRequested = pyqtSignal(str)
    removeAccountRequested = pyqtSignal(str, str)
    configSaveRequested = pyqtSignal(str)
    configGetRequested = pyqtSignal()
    accountsGetRequested = pyqtSignal()
    requestKpisRequested = pyqtSignal()
    requestModulesRequested = pyqtSignal()
    requestTimeseriesRequested = pyqtSignal(int)
    requestActionsRequested = pyqtSignal()
    requestLogsRequested = pyqtSignal()
    requestBotsRequested = pyqtSignal()
    agentRunRequested = pyqtSignal(str)
    agentStopRequested = pyqtSignal()
    analyticsExportRequested = pyqtSignal()
    telegramTestRequested = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._code_cb: Optional[Callable[[str], None]] = None

    @pyqtSlot()
    def startAll(self): self.startRequested.emit()
    @pyqtSlot()
    def stopAll(self): self.stopRequested.emit()
    @pyqtSlot()
    def restartAll(self): self.restartRequested.emit()
    @pyqtSlot(str, str)
    def addTikTok(self, login: str, password: str):
        self.tiktokAddRequested.emit(login, password)
    @pyqtSlot(str)
    def addTrading(self, email: str):
        self.tradingAddRequested.emit(email)
    @pyqtSlot(str, str)
    def removeAccount(self, kind: str, account_id: str):
        self.removeAccountRequested.emit(kind, account_id)
    @pyqtSlot(str)
    def saveConfig(self, payload: str):
        self.configSaveRequested.emit(payload)
    @pyqtSlot()
    def getConfig(self): self.configGetRequested.emit()
    @pyqtSlot()
    def getAccounts(self): self.accountsGetRequested.emit()
    @pyqtSlot()
    def requestKpis(self): self.requestKpisRequested.emit()
    @pyqtSlot()
    def requestModules(self): self.requestModulesRequested.emit()
    @pyqtSlot(int)
    def requestTimeseries(self, days: int):
        self.requestTimeseriesRequested.emit(int(days))
    @pyqtSlot()
    def requestActions(self): self.requestActionsRequested.emit()
    @pyqtSlot()
    def requestLogs(self): self.requestLogsRequested.emit()
    @pyqtSlot()
    def requestBots(self): self.requestBotsRequested.emit()
    @pyqtSlot(str)
    def agentRun(self, task: str):
        self.agentRunRequested.emit(task)
    @pyqtSlot()
    def agentStop(self): self.agentStopRequested.emit()
    @pyqtSlot()
    def analyticsExport(self): self.analyticsExportRequested.emit()
    @pyqtSlot()
    def telegramTest(self): self.telegramTestRequested.emit()
    @pyqtSlot(str)
    def submitCode(self, code: str):
        cb = self._code_cb
        self._code_cb = None
        if cb:
            try:
                cb(code or "")
            except Exception:
                pass

    def set_code_callback(self, cb: Optional[Callable[[str], None]]):
        self._code_cb = cb


class Shell(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Vortex 2.0.0")
        self.resize(1600, 1000)
        self.setMinimumSize(1280, 800)
        ico = app_dir() / "VortexBots.ico"
        if ico.exists():
            self.setWindowIcon(QIcon(str(ico)))

        self.bridge = WebBridge(self)

        self.view = QWebEngineView(self)
        s = self.view.settings()
        s.setAttribute(QWebEngineSettings.WebAttribute.LocalContentCanAccessRemoteUrls, True)
        s.setAttribute(QWebEngineSettings.WebAttribute.LocalContentCanAccessFileUrls, True)
        s.setAttribute(QWebEngineSettings.WebAttribute.JavascriptEnabled, True)
        s.setAttribute(QWebEngineSettings.WebAttribute.WebGLEnabled, True)
        s.setAttribute(QWebEngineSettings.WebAttribute.Accelerated2dCanvasEnabled, True)

        self.channel = QWebChannel(self.view.page())
        self.channel.registerObject("bridge", self.bridge)
        self.view.page().setWebChannel(self.channel)

        host = QWidget(self)
        lay = QVBoxLayout(host)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(self.view)
        self.setCentralWidget(host)

        index = Path(__file__).resolve().parent / "web" / "index.html"
        self.view.load(QUrl.fromLocalFile(str(index)))

    def set_status(self, text: str) -> None:
        self.bridge.statusChanged.emit(text)

    def log_line(self, line: str) -> None:
        self.bridge.logLine.emit(line)
