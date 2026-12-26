from __future__ import annotations
import base64
from PyQt6.QtCore import (Qt, pyqtSignal, QObject, QTimer)
from PyQt6.QtGui import QPixmap, QImage
from PyQt6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout,
                             QLabel, QGridLayout, QScrollArea,
                             QFrame, QPushButton, QStackedLayout,
                             QSizePolicy)
from ui import theme

MAX_TILES = 40


class FrameBus(QObject):
    frame = pyqtSignal(str, str)


bus = FrameBus()


class ScreenTile(QFrame):
    clicked = pyqtSignal(str)

    def __init__(self, bot_id: str, kind: str, title: str,
                 engine: str = ""):
        super().__init__()
        self.bot_id = bot_id
        self.kind = kind
        self.engine = engine
        self.setProperty("class", "card")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMinimumSize(280, 200)
        self.setSizePolicy(QSizePolicy.Policy.Expanding,
                           QSizePolicy.Policy.Expanding)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(8, 8, 8, 8)
        lay.setSpacing(6)

        top = QHBoxLayout()
        label = kind.upper()
        if engine:
            label = f"{label} · {engine.upper()}"
        badge = QLabel(label)
        badge.setStyleSheet(
            f"font-size: 10px; font-weight: 800; "
            f"letter-spacing: 1px; color: {theme.ACCENT};")
        top.addWidget(badge)
        top.addStretch(1)
        name = QLabel(title)
        name.setStyleSheet(
            f"font-size: 12px; color: {theme.MUTED};")
        top.addWidget(name)
        lay.addLayout(top)

        self.view = QLabel()
        self.view.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.view.setStyleSheet(
            f"background: #000; border-radius: 10px; "
            f"color: {theme.MUTED}; font-size: 12px;")
        self.view.setText("waiting for stream…")
        self.view.setMinimumSize(240, 160)
        lay.addWidget(self.view, 1)

        self._last = None

    def on_frame(self, b64: str) -> None:
        try:
            raw = base64.b64decode(b64)
            img = QImage.fromData(raw, "JPEG")
            if img.isNull():
                return
            pix = QPixmap.fromImage(img)
            self._last = pix
            self._render()
        except Exception:
            pass

    def _render(self) -> None:
        if not self._last:
            return
        sz = self.view.size()
        if sz.width() <= 0 or sz.height() <= 0:
            return
        self.view.setPixmap(self._last.scaled(
            sz, Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation))

    def resizeEvent(self, e):
        self._render()
        super().resizeEvent(e)

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit(self.bot_id)
        super().mousePressEvent(e)


class ScreenPage(QWidget):
    def __init__(self):
        super().__init__()
        self.tiles: dict[str, ScreenTile] = {}
        self._full_id: str | None = None

        self.stack = QStackedLayout(self)
        self.stack.setStackingMode(
            QStackedLayout.StackingMode.StackOne)

        grid_host = QWidget()
        gv = QVBoxLayout(grid_host)
        gv.setContentsMargins(0, 0, 0, 0)
        gv.setSpacing(12)

        head = QHBoxLayout()
        title = QLabel("Экран")
        title.setProperty("class", "title")
        head.addWidget(title)
        self.counter = QLabel("0 / 40")
        self.counter.setProperty("class", "sub")
        head.addWidget(self.counter)
        head.addStretch(1)
        gv.addLayout(head)

        hint = QLabel(
            "Живая трансляция каждого бота — реальный поток кадров, "
            "не скриншоты. Клик по окну — на весь экран. До 40 "
            "окон: 20 TikTok + 20 трейдинг. В бейдже — движок "
            "браузера.")
        hint.setProperty("class", "sub")
        hint.setWordWrap(True)
        gv.addWidget(hint)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        gv.addWidget(scroll, 1)

        self.grid_host = QWidget()
        scroll.setWidget(self.grid_host)
        self.grid = QGridLayout(self.grid_host)
        self.grid.setContentsMargins(4, 4, 4, 4)
        self.grid.setSpacing(12)
        self.grid.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.stack.addWidget(grid_host)

        self.full = QFrame()
        self.full.setStyleSheet(f"background: {theme.BG};")
        fl = QVBoxLayout(self.full)
        fl.setContentsMargins(16, 16, 16, 16)
        fl.setSpacing(10)

        fhead = QHBoxLayout()
        self.full_title = QLabel("")
        self.full_title.setStyleSheet(
            "font-size: 16px; font-weight: 700;")
        fhead.addWidget(self.full_title)
        fhead.addStretch(1)
        back = QPushButton("Назад")
        back.setProperty("class", "ghost")
        back.setCursor(Qt.CursorShape.PointingHandCursor)
        back.clicked.connect(self._exit_full)
        fhead.addWidget(back)
        fl.addLayout(fhead)

        self.full_view = QLabel()
        self.full_view.setAlignment(
            Qt.AlignmentFlag.AlignCenter)
        self.full_view.setStyleSheet(
            "background: #000; border-radius: 14px;")
        self.full_view.setSizePolicy(
            QSizePolicy.Policy.Expanding,
            QSizePolicy.Policy.Expanding)
        fl.addWidget(self.full_view, 1)

        self.stack.addWidget(self.full)
        self.stack.setCurrentIndex(0)

        bus.frame.connect(self._on_frame)
        self._poll = QTimer(self)
        self._poll.timeout.connect(self._tick_full)
        self._poll.start(80)

    def set_bots(self, bots: list[dict]) -> None:
        wanted = {b["id"]: b for b in bots[:MAX_TILES]}

        for bid in list(self.tiles.keys()):
            if bid not in wanted:
                tile = self.tiles.pop(bid)
                self.grid.removeWidget(tile)
                tile.deleteLater()
                if self._full_id == bid:
                    self._exit_full()

        for i, (bid, meta) in enumerate(wanted.items()):
            if bid not in self.tiles:
                tile = ScreenTile(bid, meta["kind"],
                                  meta.get("title", bid),
                                  meta.get("engine", ""))
                tile.clicked.connect(self._enter_full)
                self.tiles[bid] = tile

        for i, bid in enumerate(wanted.keys()):
            self.grid.addWidget(self.tiles[bid],
                                i // 4, i % 4)

        self.counter.setText(f"{len(self.tiles)} / {MAX_TILES}")

    def _on_frame(self, bot_id: str, b64: str) -> None:
        tile = self.tiles.get(bot_id)
        if tile:
            tile.on_frame(b64)

    def _enter_full(self, bot_id: str) -> None:
        tile = self.tiles.get(bot_id)
        if not tile:
            return
        self._full_id = bot_id
        label = tile.bot_id
        if tile.engine:
            label = f"{label}  ·  {tile.engine}"
        self.full_title.setText(label)
        self.full_view.clear()
        self.full_view.setText("waiting for stream…")
        self.stack.setCurrentIndex(1)

    def _exit_full(self) -> None:
        self._full_id = None
        self.stack.setCurrentIndex(0)

    def _tick_full(self) -> None:
        if not self._full_id:
            return
        tile = self.tiles.get(self._full_id)
        if not tile:
            self._exit_full()
            return
        if tile._last:
            sz = self.full_view.size()
            if sz.width() <= 0 or sz.height() <= 0:
                return
            self.full_view.setPixmap(tile._last.scaled(
                sz, Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation))
