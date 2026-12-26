from __future__ import annotations
from pathlib import Path
from PyQt6.QtCore import Qt, QUrl
from PyQt6.QtGui import QIcon
from PyQt6.QtWebEngineWidgets import QWebEngineView
from PyQt6.QtWebEngineCore import QWebEngineSettings
from PyQt6.QtWebChannel import QWebChannel
from PyQt6.QtWidgets import QMainWindow, QWidget, QVBoxLayout
from config.store import app_dir
from ui.web_bridge import WebBridge


class Shell(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Vortex")
        self.resize(1600, 1000)
        self.setMinimumSize(1280, 800)
        ico = app_dir() / "VortexBots.ico"
        if ico.exists():
            self.setWindowIcon(QIcon(str(ico)))

        self.bridge = WebBridge(self)

        self.view = QWebEngineView(self)
        settings = self.view.settings()
        settings.setAttribute(
            QWebEngineSettings.WebAttribute.LocalContentCanAccessRemoteUrls, True)
        settings.setAttribute(
            QWebEngineSettings.WebAttribute.LocalContentCanAccessFileUrls, True)
        settings.setAttribute(
            QWebEngineSettings.WebAttribute.JavascriptEnabled, True)

        self.channel = QWebChannel(self.view.page())
        self.channel.registerObject("bridge", self.bridge)
        self.view.page().setWebChannel(self.channel)

        host = QWidget(self)
        lay = QVBoxLayout(host)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(self.view)
        self.setCentralWidget(host)

        html = Path(__file__).resolve().parent / "web" / "index.html"
        self.view.load(QUrl.fromLocalFile(str(html)))

    def set_status(self, text: str) -> None:
        self.bridge.statusChanged.emit(text)
