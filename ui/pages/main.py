from __future__ import annotations
import json, time
from pathlib import Path
from PyQt6.QtCore import Qt, QTimer, QPropertyAnimation, QEasingCurve
from PyQt6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QLabel,
                             QFrame, QScrollArea, QPushButton,
                             QGraphicsOpacityEffect, QSizePolicy)
from ui import theme
from config.store import app_dir

STEPS = [
    ("1. Добавь аккаунты",
     "TikTok — во вкладке «Аккаунт TikTok»: логин, пароль, код. "
     "Трейдинг — во вкладке «График»: почта и демо/реал."),
    ("2. Проверь настройки",
     "Вкладка «Настройки» — темы, тайминги, лимиты, ссылки. "
     "Всё сохраняется в JSON, пароли шифруются."),
    ("3. Нажми «Старт»",
     "Боты поднимаются по очереди с рандомной задержкой до минуты. "
     "TikTok прогревается 24 часа, потом идёт по блокам 6+6+6."),
    ("4. Смотри «Экран»",
     "До 40 живых окон: 20 TikTok + 20 трейдинг. Клик — на весь экран."),
    ("5. График",
     "BinoDex торгует на USD/JPY OTC, 25% баланса, экспирация 30-е. "
     "Демо пополняется автоматически до 10000."),
]

BUTTONS = [
    ("Старт", "Запускает все боты. Каждый стартует со своей задержкой, "
              "не одновременно — чтобы не было синхронных паттернов."),
    ("Стоп", "Останавливает все боты по очереди, с ожиданием завершения "
             "текущих действий и корректным закрытием браузеров."),
    ("Перезапуск", "Сначала стоп всех, потом старт всех — с паузами. "
                   "Полезно после смены настроек или селекторов."),
]

class FarmStatusCard(QFrame):
    """Живая сводка: боты, капчи, публикации, аптайм."""
    def __init__(self, manager=None):
        super().__init__()
        self.manager = manager
        self._started = time.time()
        self.setProperty("class", "card")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 16, 20, 16)
        lay.setSpacing(12)

        head = QHBoxLayout()
        title = QLabel("Статус фермы")
        title.setStyleSheet(
            f"font-size: 16px; font-weight: 700; color: {theme.TEXT};")
        head.addWidget(title)
        self.live_dot = QLabel("●")
        self.live_dot.setStyleSheet("color: #3ddc84; font-size: 14px;")
        head.addWidget(self.live_dot)
        head.addStretch(1)
        self.uptime = QLabel("uptime 0:00")
        self.uptime.setProperty("class", "sub")
        head.addWidget(self.uptime)
        lay.addLayout(head)

        row = QHBoxLayout()
        row.setSpacing(26)
        self.lbl_bots = self._stat("боты живы", "0 / 0")
        self.lbl_tt = self._stat("tiktok", "0")
        self.lbl_tr = self._stat("трейдинг", "0")
        self.lbl_captcha = self._stat("капч решено", "0")
        self.lbl_posts = self._stat("публикаций сегодня", "0")
        for w in (self.lbl_bots, self.lbl_tt, self.lbl_tr,
                  self.lbl_captcha, self.lbl_posts):
            row.addWidget(w)
        row.addStretch(1)
        lay.addLayout(row)

        self._timer = QTimer(self)
        self._timer.timeout.connect(self.refresh)
        self._timer.start(2000)
        self.refresh()

    def _stat(self, label: str, value: str) -> QFrame:
        f = QFrame()
        lay = QVBoxLayout(f)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(2)
        v = QLabel(value)
        v.setStyleSheet(
            f"font-size: 22px; font-weight: 800; color: {theme.ACCENT};")
        l = QLabel(label)
        l.setProperty("class", "sub")
        lay.addWidget(v)
        lay.addWidget(l)
        f._val = v
        return f

    # ---------- data ----------

    def _captcha_total(self) -> int:
        f = app_dir() / "data" / "captcha_memory.json"
        if not f.exists():
            return 0
        try:
            data = json.loads(f.read_text("utf-8"))
        except Exception:
            return 0
        total = 0
        for strats in data.get("by_type", {}).values():
            for st in strats.values():
                total += st.get("wins", 0)
        return total

    def _posts_today(self) -> int:
        data_dir = app_dir() / "data"
        if not data_dir.exists():
            return 0
        today = time.strftime("%Y-%m-%d")
        posts = 0
        for f in data_dir.glob("tiktok_*.json"):
            try:
                st = json.loads(f.read_text("utf-8"))
                if st.get("posted_date") == today:
                    posts += int(st.get("posted_today", 0))
            except Exception:
                continue
        return posts

    def refresh(self) -> None:
        bots = []
        if self.manager is not None:
            try:
                bots = self.manager.list_bots()
            except Exception:
                bots = []
        alive = sum(1 for b in bots if b.get("alive"))
        tt = sum(1 for b in bots if b.get("kind") == "tiktok")
        tr = sum(1 for b in bots if b.get("kind") == "trading")

        self.lbl_bots._val.setText(f"{alive} / {len(bots)}")
        self.lbl_tt._val.setText(str(tt))
        self.lbl_tr._val.setText(str(tr))
        self.lbl_captcha._val.setText(str(self._captcha_total()))
        self.lbl_posts._val.setText(str(self._posts_today()))

        up = int(time.time() - self._started)
        h, m = up // 3600, (up % 3600) // 60
        self.uptime.setText(f"uptime {h}:{m:02d}")
        color = "#3ddc84" if alive and alive == len(bots) else (
            "#ffb347" if alive else "#8a7fa8")
        self.live_dot.setStyleSheet(f"color: {color}; font-size: 14px;")

class MainPage(QWidget):
    def __init__(self, manager=None):
        super().__init__()
        self.manager = manager
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        outer.addWidget(scroll)

        body = QWidget()
        scroll.setWidget(body)
        lay = QVBoxLayout(body)
        lay.setContentsMargins(4, 4, 4, 4)
        lay.setSpacing(18)

        title = QLabel("VortexBots")
        title.setProperty("class", "title")
        lay.addWidget(title)

        desc = QLabel(
            "Ботоферма: сама прогревает TikTok-аккаунты, анализирует тренды, "
            "генерирует и публикует видео — и параллельно торгует на BinoDex. "
            "Всё работает через этот ПК и VPN. Ничего не включает и не выключает "
            "само — только то, что запущено кнопками внизу.")
        desc.setWordWrap(True)
        desc.setProperty("class", "sub")
        lay.addWidget(desc)

        # живая сводка
        self.status_card = FarmStatusCard(manager)
        lay.addWidget(self.status_card)

        lay.addWidget(self._section("Как это работает — пошагово"))
        for i, (head, text) in enumerate(STEPS):
            card = self._card(head, text)
            lay.addWidget(card)
            self._fade_in(card, delay=60 * i)

        lay.addSpacing(10)
        lay.addWidget(self._section("Что делает каждая кнопка"))
        for i, (name, text) in enumerate(BUTTONS):
            card = self._card(name, text, accent=True)
            lay.addWidget(card)
            self._fade_in(card, delay=300 + 60 * i)

        lay.addSpacing(10)
        final = self._card(
            "Авто-восстановление",
            "Любая ошибка — даже микро — ловится, анализируется и "
            "исправляется без участия человека: ретраи с backoff, "
            "авто-перезапуск упавших потоков, обновление селекторов, "
            "само-решение капч с обучением, запоминание уроков. "
            "Сэм может просто смотреть «Экран».")
        lay.addWidget(final)
        lay.addStretch(1)

    def _section(self, text: str) -> QLabel:
        lbl = QLabel(text)
        lbl.setStyleSheet(
            f"font-size: 19px; font-weight: 700; color: {theme.TEXT}; "
            f"margin-top: 8px;")
        return lbl

    def _card(self, head: str, text: str, accent: bool = False) -> QFrame:
        f = QFrame()
        f.setProperty("class", "card")
        lay = QVBoxLayout(f)
        lay.setContentsMargins(20, 16, 20, 16)
        lay.setSpacing(6)
        h = QLabel(head)
        h.setStyleSheet(
            f"font-size: 16px; font-weight: 700; "
            f"color: {theme.ACCENT if accent else theme.TEXT};")
        lay.addWidget(h)
        t = QLabel(text)
        t.setWordWrap(True)
        t.setProperty("class", "sub")
        lay.addWidget(t)
        f.setSizePolicy(QSizePolicy.Policy.Expanding,
                        QSizePolicy.Policy.Minimum)
        return f

    def _fade_in(self, widget: QWidget, delay: int = 0) -> None:
        eff = QGraphicsOpacityEffect(widget)
        widget.setGraphicsEffect(eff)
        eff.setOpacity(0.0)

        def run():
            anim = QPropertyAnimation(eff, b"opacity", widget)
            anim.setDuration(260)
            anim.setStartValue(0.0)
            anim.setEndValue(1.0)
            anim.setEasingCurve(QEasingCurve.Type.OutCubic)
            anim.start(QPropertyAnimation.DeletionPolicy.DeleteWhenStopped)
            widget._anim = anim

        QTimer.singleShot(delay, run)
