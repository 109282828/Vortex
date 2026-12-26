from __future__ import annotations
from PyQt6.QtCore import (Qt, QTimer, QPropertyAnimation, QEasingCurve,
                          QPoint)
from PyQt6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QLabel,
                             QFrame, QScrollArea, QPushButton,
                             QGraphicsOpacityEffect, QSizePolicy)
from ui import theme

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

class MainPage(QWidget):
    def __init__(self):
        super().__init__()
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

        # карточки-шаги
        lay.addWidget(self._section("Как это работает — пошагово"))
        for i, (head, text) in enumerate(STEPS):
            card = self._card(head, text)
            lay.addWidget(card)
            self._fade_in(card, delay=60 * i)

        # что делают кнопки
        lay.addSpacing(10)
        lay.addWidget(self._section("Что делает каждая кнопка"))
        for i, (name, text) in enumerate(BUTTONS):
            card = self._card(name, text, accent=True)
            lay.addWidget(card)
            self._fade_in(card, delay=300 + 60 * i)

        # финальная карточка
        lay.addSpacing(10)
        final = self._card(
            "Авто-восстановление",
            "Любая ошибка — даже микро — ловится, анализируется и "
            "исправляется без участия человека: ретраи с backoff, "
            "авто-перезапуск упавших потоков, обновление селекторов, "
            "запоминание уроков. Сэм может просто смотреть «Экран».")
        lay.addWidget(final)
        lay.addStretch(1)

    def _section(self, text: str) -> QLabel:
        lbl = QLabel(text)
        lbl.setStyleSheet(
            f"font-size: 19px; font-weight: 700; color: {theme.TEXT};"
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
