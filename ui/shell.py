from __future__ import annotations
from PyQt6.QtCore import (Qt, QEasingCurve, QPropertyAnimation,
                          pyqtSignal)
from PyQt6.QtGui import QIcon
from PyQt6.QtWidgets import (QMainWindow, QWidget, QHBoxLayout,
                             QVBoxLayout, QPushButton, QLabel,
                             QStackedWidget, QFrame,
                             QGraphicsOpacityEffect, QSizePolicy)
from ui import theme
from config.store import app_dir

NAV_ITEMS = [
    ("main", "Главная"),
    ("tiktok", "Аккаунт TikTok"),
    ("screen", "Экран"),
    ("chart", "График"),
    ("settings", "Настройки"),
]


def _icon_path() -> str:
    p = app_dir() / "VortexBots.ico"
    return str(p) if p.exists() else ""


class Shell(QMainWindow):
    start_requested = pyqtSignal()
    stop_requested = pyqtSignal()
    restart_requested = pyqtSignal()

    def __init__(self):
        super().__init__()
        self.setWindowTitle("Vortex")
        self.resize(1600, 1000)
        self.setMinimumSize(1280, 800)
        if _icon_path():
            self.setWindowIcon(QIcon(_icon_path()))
        self.setStyleSheet(theme.qss())
        self.setWindowFlag(Qt.WindowType.FramelessWindowHint, False)

        root = QWidget(objectName="root")
        self.setCentralWidget(root)
        outer = QHBoxLayout(root)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        sidebar = QWidget(objectName="sidebar")
        sidebar.setFixedWidth(260)
        sb = QVBoxLayout(sidebar)
        sb.setContentsMargins(18, 22, 18, 22)
        sb.setSpacing(10)

        logo = QLabel("VORTEX")
        logo.setStyleSheet(
            f"font-size: 24px; font-weight: 800; "
            f"color: {theme.ACCENT}; letter-spacing: 3px;")
        sb.addWidget(logo)

        sub = QLabel("bot farm · v1")
        sub.setProperty("class", "sub")
        sb.addWidget(sub)
        sb.addSpacing(18)

        self.nav_buttons: dict[str, QPushButton] = {}
        for key, label in NAV_ITEMS:
            btn = QPushButton(label, objectName=f"nav_{key}")
            btn.setProperty("class", "nav")
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(
                lambda _, k=key: self.show_page(k))
            sb.addWidget(btn)
            self.nav_buttons[key] = btn
        sb.addStretch(1)
        outer.addWidget(sidebar)

        right = QVBoxLayout()
        right.setContentsMargins(24, 22, 24, 18)
        right.setSpacing(16)

        self.stack = QStackedWidget()
        self.pages: dict[str, QWidget] = {}
        right.addWidget(self.stack, 1)

        bottom = QFrame()
        bottom.setProperty("class", "card")
        bl = QHBoxLayout(bottom)
        bl.setContentsMargins(18, 14, 18, 14)
        bl.setSpacing(14)

        self.btn_start = QPushButton("Старт")
        self.btn_start.setProperty("class", "primary")
        self.btn_start.setCursor(
            Qt.CursorShape.PointingHandCursor)
        self.btn_start.clicked.connect(self._on_start)

        self.btn_stop = QPushButton("Стоп")
        self.btn_stop.setProperty("class", "danger")
        self.btn_stop.setCursor(
            Qt.CursorShape.PointingHandCursor)
        self.btn_stop.clicked.connect(self._on_stop)

        self.btn_restart = QPushButton("Перезапуск")
        self.btn_restart.setProperty("class", "ghost")
        self.btn_restart.setCursor(
            Qt.CursorShape.PointingHandCursor)
        self.btn_restart.clicked.connect(self._on_restart)

        self.status = QLabel("idle")
        self.status.setProperty("class", "sub")
        self.status.setSizePolicy(
            QSizePolicy.Policy.Expanding,
            QSizePolicy.Policy.Preferred)

        bl.addWidget(self.status)
        bl.addStretch(1)
        bl.addWidget(self.btn_restart)
        bl.addWidget(self.btn_stop)
        bl.addWidget(self.btn_start)
        right.addWidget(bottom)

        container = QWidget()
        container.setLayout(right)
        outer.addWidget(container, 1)

        self._current = ""
        self._effect: QGraphicsOpacityEffect | None = None
        self.show_page("main")

    def register_page(self, key: str, widget: QWidget) -> None:
        self.pages[key] = widget
        self.stack.addWidget(widget)

    def _clear_effect(self) -> None:
        if self._effect is not None:
            try:
                for w in self.pages.values():
                    w.setGraphicsEffect(None)
            except Exception:
                pass
            self._effect = None

    def show_page(self, key: str) -> None:
        if key not in self.pages:
            return
        for k, btn in self.nav_buttons.items():
            btn.setProperty("active",
                            "true" if k == key else "false")
            btn.style().unpolish(btn)
            btn.style().polish(btn)
        widget = self.pages[key]
        self.stack.setCurrentWidget(widget)
        self._clear_effect()
        eff = QGraphicsOpacityEffect(widget)
        widget.setGraphicsEffect(eff)
        eff.setOpacity(0.0)
        anim = QPropertyAnimation(eff, b"opacity", widget)
        anim.setDuration(220)
        anim.setStartValue(0.0)
        anim.setEndValue(1.0)
        anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        anim.start(
            QPropertyAnimation.DeletionPolicy.DeleteWhenStopped)
        self._effect = eff
        self._current = key

    def _set_buttons_enabled(self, enabled: bool) -> None:
        for b in (self.btn_start, self.btn_stop,
                  self.btn_restart):
            b.setEnabled(enabled)

    def _on_start(self) -> None:
        self.status.setText("starting…")
        self._set_buttons_enabled(False)
        self.start_requested.emit()

    def _on_stop(self) -> None:
        self.status.setText("stopping…")
        self._set_buttons_enabled(False)
        self.stop_requested.emit()

    def _on_restart(self) -> None:
        self.status.setText("restarting…")
        self._set_buttons_enabled(False)
        self.restart_requested.emit()

    def set_status(self, text: str) -> None:
        self.status.setText(text)
        if not self.btn_start.isEnabled() and \
                not text.lower().startswith(
                    ("starting", "stopping", "restarting")):
            self._set_buttons_enabled(True)
