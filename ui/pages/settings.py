from __future__ import annotations
import json
from typing import Any
from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout,
                             QLabel, QScrollArea, QFrame,
                             QLineEdit, QPushButton, QFormLayout,
                             QSpinBox, QDoubleSpinBox, QCheckBox,
                             QMessageBox)
from ui import theme
from ui.pages.captcha_stats import CaptchaStatsWidget
from config import store as cfg_store


class SettingsPage(QWidget):
    saved = pyqtSignal()

    def __init__(self):
        super().__init__()
        self._fields: dict[str, tuple[str, QWidget]] = {}

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(14)

        head = QHBoxLayout()
        title = QLabel("Настройки")
        title.setProperty("class", "title")
        head.addWidget(title)
        head.addStretch(1)
        self.btn_save = QPushButton("Сохранить")
        self.btn_save.setProperty("class", "primary")
        self.btn_save.setCursor(
            Qt.CursorShape.PointingHandCursor)
        self.btn_save.clicked.connect(self._save)
        head.addWidget(self.btn_save)
        outer.addLayout(head)

        hint = QLabel(
            "Меняется всё: параметры, лимиты, тайминги, темы, "
            "ссылки, поведение. Сохраняется в "
            "%APPDATA%/VortexBots/config.json атомарно; пароли, "
            "токены и API-ключи шифруются.")
        hint.setProperty("class", "sub")
        hint.setWordWrap(True)
        outer.addWidget(hint)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        outer.addWidget(scroll, 1)

        self.body = QWidget()
        scroll.setWidget(self.body)
        self.vlay = QVBoxLayout(self.body)
        self.vlay.setContentsMargins(4, 4, 4, 4)
        self.vlay.setSpacing(18)

        self.captcha_stats = CaptchaStatsWidget()
        self.vlay.addWidget(self.captcha_stats)

        self._build()

    def _build(self) -> None:
        data = cfg_store.load()
        for section, vals in data.items():
            card = self._section_card(section, vals)
            self.vlay.addWidget(card)
        self.vlay.addStretch(1)

    def _section_card(self, name: str, vals: Any) -> QFrame:
        card = QFrame()
        card.setProperty("class", "card")
        root = QVBoxLayout(card)
        root.setContentsMargins(20, 16, 20, 16)
        root.setSpacing(10)

        title = QLabel(name.upper())
        title.setStyleSheet(
            f"font-size: 14px; font-weight: 800; "
            f"color: {theme.ACCENT}; letter-spacing: 2px;")
        root.addWidget(title)

        form = QFormLayout()
        form.setLabelAlignment(
            Qt.AlignmentFlag.AlignLeft)
        form.setHorizontalSpacing(18)
        form.setVerticalSpacing(10)
        root.addLayout(form)

        for key, val in vals.items():
            path = f"{name}.{key}"
            widget = self._make_widget(path, val)
            lbl = QLabel(key)
            lbl.setStyleSheet(
                f"color: {theme.MUTED}; font-size: 13px;")
            form.addRow(lbl, widget)

        card._form = form
        return card

    def _make_widget(self, path: str, val: Any) -> QWidget:
        if isinstance(val, bool):
            w = QCheckBox()
            w.setChecked(val)
            self._fields[path] = ("bool", w)
            return w
        if isinstance(val, int) and not isinstance(val, bool):
            w = QSpinBox()
            w.setRange(-10**9, 10**9)
            w.setValue(val)
            self._fields[path] = ("int", w)
            return w
        if isinstance(val, float):
            w = QDoubleSpinBox()
            w.setRange(-10**9, 10**9)
            w.setDecimals(4)
            w.setValue(val)
            self._fields[path] = ("float", w)
            return w
        if isinstance(val, (list, dict)):
            w = QLineEdit(json.dumps(val, ensure_ascii=False))
            self._fields[path] = ("json", w)
            return w
        w = QLineEdit(str(val))
        low = path.lower()
        if "key" in low or "password" in low or "token" in low:
            w.setEchoMode(QLineEdit.EchoMode.Password)
        self._fields[path] = ("str", w)
        return w

    def _save(self) -> None:
        data = cfg_store.load()
        errors: list[str] = []
        for path, (kind, widget) in self._fields.items():
            section, key = path.split(".", 1)
            if section not in data or key not in data[section]:
                continue
            try:
                if kind == "bool":
                    data[section][key] = widget.isChecked()
                elif kind == "int":
                    data[section][key] = int(widget.value())
                elif kind == "float":
                    data[section][key] = float(widget.value())
                elif kind == "json":
                    data[section][key] = json.loads(widget.text())
                else:
                    data[section][key] = widget.text()
            except Exception as e:
                errors.append(f"{path}: {e}")
        try:
            cfg_store.save(data)
        except Exception as e:
            QMessageBox.warning(self, "Настройки",
                                f"Не сохранено: {e}")
            return
        self.saved.emit()
        try:
            self.captcha_stats.refresh()
        except Exception:
            pass
        if errors:
            QMessageBox.warning(
                self, "Настройки",
                "Сохранено, но некоторые поля пропущены:\n" +
                "\n".join(errors[:10]))
        else:
            QMessageBox.information(self, "Настройки",
                                    "Сохранено.")

    def reload(self) -> None:
        while self.vlay.count():
            item = self.vlay.takeAt(0)
            w = item.widget()
            if w:
                w.deleteLater()
        self._fields.clear()
        self.captcha_stats = CaptchaStatsWidget()
        self.vlay.addWidget(self.captcha_stats)
        self._build()
