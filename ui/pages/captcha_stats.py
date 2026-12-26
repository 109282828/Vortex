from __future__ import annotations
import json
from pathlib import Path
from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QLabel,
                             QFrame, QScrollArea, QTableWidget,
                             QTableWidgetItem, QHeaderView)
from ui import theme
from config.store import app_dir

class CaptchaStatsWidget(QWidget):
    def __init__(self):
        super().__init__()
        self.memory_file = app_dir() / "data" / "captcha_memory.json"
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(12)

        title = QLabel("Статистика капч")
        title.setStyleSheet(
            f"font-size: 16px; font-weight: 700; color: {theme.TEXT};")
        outer.addWidget(title)

        hint = QLabel(
            "Сколько капч решено, какими стратегиями, среднее время. "
            "Данные из captcha_memory.json, обновляются при каждом решении.")
        hint.setProperty("class", "sub")
        hint.setWordWrap(True)
        outer.addWidget(hint)

        # сводка
        self.summary = QFrame()
        self.summary.setProperty("class", "card")
        sl = QHBoxLayout(self.summary)
        sl.setContentsMargins(16, 12, 16, 12)
        sl.setSpacing(22)
        self.lbl_total = self._stat("всего", "0")
        self.lbl_wins = self._stat("успешно", "0")
        self.lbl_rate = self._stat("винрейт", "—")
        self.lbl_avg = self._stat("среднее время", "—")
        for w in (self.lbl_total, self.lbl_wins, self.lbl_rate, self.lbl_avg):
            sl.addWidget(w)
        sl.addStretch(1)
        outer.addWidget(self.summary)

        # таблица по типам/стратегиям
        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(
            ["тип", "стратегия", "побед", "поражений", "винрейт"])
        self.table.horizontalHeader().setSectionResizeMode(
            QHeaderView.ResizeMode.Stretch)
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(
            QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setStyleSheet(
            f"QTableWidget {{ background: {theme.PANEL}; "
            f"border: 1px solid {theme.BORDER}; border-radius: 12px; }}"
            f"QHeaderView::section {{ background: {theme.PANEL2}; "
            f"color: {theme.MUTED}; border: none; padding: 6px; }}")
        outer.addWidget(self.table, 1)

        self.refresh()

    def _stat(self, label: str, value: str) -> QFrame:
        f = QFrame()
        lay = QVBoxLayout(f)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(2)
        v = QLabel(value)
        v.setStyleSheet(
            f"font-size: 20px; font-weight: 800; color: {theme.ACCENT};")
        v.setObjectName("val")
        l = QLabel(label)
        l.setProperty("class", "sub")
        lay.addWidget(v)
        lay.addWidget(l)
        f._val = v
        return f

    def refresh(self) -> None:
        data = {"by_type": {}, "history": []}
        if self.memory_file.exists():
            try:
                data = json.loads(self.memory_file.read_text("utf-8"))
            except Exception:
                pass

        total = wins = 0
        rows = []
        for kind, strats in data.get("by_type", {}).items():
            for strat, st in strats.items():
                w = st.get("wins", 0)
                l = st.get("losses", 0)
                total += w + l
                wins += w
                rows.append((kind, strat, w, l, st.get("score", 0.0),
                             st.get("avg_s", 0.0)))

        self.lbl_total._val.setText(str(total))
        self.lbl_wins._val.setText(str(wins))
        rate = f"{wins / total * 100:.0f}%" if total else "—"
        self.lbl_rate._val.setText(rate)
        avg = (sum(r[5] for r in rows) / len(rows)) if rows else 0.0
        self.lbl_avg._val.setText(f"{avg:.1f}с" if avg else "—")

        self.table.setRowCount(len(rows))
        for i, (kind, strat, w, l, score, avg_s) in enumerate(rows):
            vals = [kind, strat, str(w), str(l), f"{score * 100:.0f}%"]
            for j, v in enumerate(vals):
                item = QTableWidgetItem(v)
                item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                self.table.setItem(i, j, item)
