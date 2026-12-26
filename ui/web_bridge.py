from __future__ import annotations
import json
from PyQt6.QtCore import QObject, pyqtSignal, pyqtSlot
from PyQt6.QtWebChannel import QWebChannel


class WebBridge(QObject):
    botsChanged = pyqtSignal(str)
    statusChanged = pyqtSignal(str)
    logLine = pyqtSignal(str)
    frameReady = pyqtSignal(str, str)
    kpisChanged = pyqtSignal(str)
    codeRequested = pyqtSignal(str)
    configChanged = pyqtSignal(str)
    accountsChanged = pyqtSignal(str)

    startRequested = pyqtSignal()
    stopRequested = pyqtSignal()
    restartRequested = pyqtSignal()
    tiktokAddRequested = pyqtSignal(str, str)
    tradingAddRequested = pyqtSignal(str)
    removeAccountRequested = pyqtSignal(str, str)
    configSaveRequested = pyqtSignal(str)
    configGetRequested = pyqtSignal()
    accountsGetRequested = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._code_cb = None

    @pyqtSlot()
    def startAll(self):
        self.startRequested.emit()

    @pyqtSlot()
    def stopAll(self):
        self.stopRequested.emit()

    @pyqtSlot()
    def restartAll(self):
        self.restartRequested.emit()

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
    def getConfig(self):
        self.configGetRequested.emit()

    @pyqtSlot()
    def getAccounts(self):
        self.accountsGetRequested.emit()

    @pyqtSlot(str)
    def submitCode(self, code: str):
        if self._code_cb:
            cb = self._code_cb
            self._code_cb = None
            cb(code)

    def ask_code(self, prompt: str, cb):
        self._code_cb = cb
        self.codeRequested.emit(prompt)
