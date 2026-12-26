from __future__ import annotations
import asyncio, json, threading
from typing import Any
from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QLabel,
                             QScrollArea, QFrame, QLineEdit, QPushButton,
                             QFormLayout, QSpinBox, QDoubleSpinBox,
                             QCheckBox, QMessageBox)
from ui import theme
from ui.pages.captcha_stats import CaptchaStatsWidget
from core.captcha_external import ExternalSolver
from config import store as cfg_store

class SettingsPage(QWidget):
    saved = pyqtSignal()

    def __init__(self):
        super().__init__()
        self._fields: dict[str, tuple[str, QWidget]] = {}
        self._captcha_status: QLabel | None = None
        self._captcha_key_field: QLineEdit | None = None
        self._captcha_provider_field: QLineEdit | None = None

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
        self.btn_save.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_save.clicked.connect(self._save)
        head.addWidget(self.btn_save)
        outer.addLayout(head)

        hint = QLabel(
            "Меняется всё: параметры, лимиты, тайминги, темы, ссылки, "
            "поведение. Сохраняется в %APPDATA%/VortexBots/config.json "
            "атомарно; пароли, токены и API-ключи шифруются.")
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
            if section == "captcha":
                self._inject_captcha_controls(card)
        self.vlay.addStretch(1)

    def _section_card(self, name: str, vals: Any) -> QFrame:
        card = QFrame()
        card.setProperty("class", "card")
        root = QVBoxLayout(card)
        root.setContentsMargins(20, 16, 20, 16)
        root.setSpacing(10)

        title = QLabel(name.upper())
        title.setStyleSheet(
            f"font-size: 14px; font-weight: 800; color: {theme.ACCENT}; "
            f"letter-spacing: 2px;")
        root.addWidget(title)

        form = QFormLayout()
        form.setLabelAlignment(Qt.AlignmentFlag.AlignLeft)
        form.setHorizontalSpacing(18)
        form.setVerticalSpacing(10)
        root.addLayout(form)

        for key, val in vals.items():
            path = f"{name}.{key}"
            widget = self._make_widget(path, val)
            lbl = QLabel(key)
            lbl.setStyleSheet(f"color: {theme.MUTED}; font-size: 13px;")
            form.addRow(lbl, widget)
            if path == "captcha.api_key":
                self._captcha_key_field = widget
            if path == "captcha.provider":
                self._captcha_provider_field = widget

        card._form = form
        return card

    def _inject_captcha_controls(self, card: QFrame) -> None:
        row = QHBoxLayout()
        row.setContentsMargins(0, 6, 0, 0)
        row.setSpacing(12)

        btn = QPushButton("Проверить ключ")
        btn.setProperty("class", "ghost")
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.clicked.connect(self._check_captcha_key)
        row.addWidget(btn)

        self._captcha_status = QLabel("")
        self._captcha_status.setProperty("class", "sub")
        self._captcha_status.setWordWrap(True)
        row.addWidget(self._captcha_status, 1)

        card.layout().addLayout(row)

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
                QMessageBox.warning(self, "Настройки",
                                    f"Ошибка в {path}: {e}")
                return
        try:
            cfg_store.save(data)
        except Exception as e:
            QMessageBox.warning(self, "Настройки", f"Не сохранено: {e}")
            return
        self.saved.emit()
        self.captcha_stats.refresh()
        QMessageBox.information(self, "Настройки", "Сохранено.")

    # ---------- проверка ключа ----------

    def _check_captcha_key(self) -> None:
        key = self._captcha_key_field.text().strip() if \
            self._captcha_key_field else ""
        provider = self._captcha_provider_field.text().strip() if \
            self._captcha_provider_field else "2captcha"
        if not key:
            self._set_captcha_status("ключ пустой — вставь ключ и нажми снова",
                                     ok=False)
            return
        self._set_captcha_status("проверяю…", ok=None)

        def worker():
            solver = ExternalSolver(provider=provider or "2captcha",
                                    api_key=key)
            try:
                res = asyncio.run(solver.check_key())
            except Exception as e:
                res = {"ok": False, "balance": None, "error": str(e)}
            if res.get("ok"):
                msg = f"ключ рабочий · баланс: {res['balance']:.4f}"
                self._set_captcha_status(msg, ok=True)
            else:
                self._set_captcha_status(
                    f"ключ не принят: {res.get('error', 'ошибка')}",
                    ok=False)

        threading.Thread(target=worker, daemon=True).start()

    def _set_captcha_status(self, text: str, ok: bool | None = None) -> None:
        if self._captcha_status is None:
            return
        self._captcha_status.setText(text)
        if ok is True:
            color = "#3ddc84"
        elif ok is False:
            color = "#ff4d6d"
        else:
            color = theme.MUTED
        self._captcha_status.setStyleSheet(
            f"color: {color}; font-size: 13px;")

    def reload(self) -> None:
        while self.vlay.count():
            item = self.vlay.takeAt(0)
            w = item.widget()
            if w:
                w.deleteLater()
        self._fields.clear()
        self._captcha_status = None
        self._captcha_key_field = None
        self._captcha_provider_field = None
        self.captcha_stats = CaptchaStatsWidget()
        self.vlay.addWidget(self.captcha_stats)
        self._build()
