from __future__ import annotations
from pathlib import Path
from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QLabel,
                             QPushButton, QListWidget, QListWidgetItem,
                             QDialog, QFormLayout, QLineEdit, QComboBox,
                             QFileDialog, QMessageBox, QFrame)
from ui import theme
from core.tiktok.session import TikTokAccountStore

TOPICS = ["lifestyle", "money", "fitness", "food", "tech", "travel"]

class AddTikTokDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Добавить TikTok-аккаунт")
        self.setMinimumWidth(520)
        self.setStyleSheet(theme.qss())
        lay = QVBoxLayout(self)
        lay.setContentsMargins(22, 22, 22, 22)
        lay.setSpacing(12)

        form = QFormLayout()
        form.setVerticalSpacing(10)

        self.login = QLineEdit()
        self.login.setPlaceholderText("email / username")
        self.password = QLineEdit()
        self.password.setEchoMode(QLineEdit.EchoMode.Password)

        self.name = QLineEdit()
        self.name.setPlaceholderText("отображаемое имя аккаунта")
        self.description = QLineEdit()
        self.description.setPlaceholderText("описание профиля")

        self.topic = QComboBox()
        self.topic.addItems(TOPICS)

        self.avatar_row = self._file_row("аватар (.png)", "Images (*.png)")
        self.banner_row = self._file_row("баннер (видео)", "Videos (*.mp4 *.mov)")

        form.addRow("Логин", self.login)
        form.addRow("Пароль", self.password)
        form.addRow("Имя аккаунта", self.name)
        form.addRow("Описание", self.description)
        form.addRow("Тема", self.topic)
        form.addRow("Аватар", self.avatar_row)
        form.addRow("Баннер", self.banner_row)
        lay.addLayout(form)

        btns = QHBoxLayout()
        btns.addStretch(1)
        cancel = QPushButton("Отмена")
        cancel.setProperty("class", "ghost")
        cancel.clicked.connect(self.reject)
        ok = QPushButton("Добавить")
        ok.setProperty("class", "primary")
        ok.clicked.connect(self._accept)
        btns.addWidget(cancel)
        btns.addWidget(ok)
        lay.addLayout(btns)

    def _file_row(self, label: str, filt: str) -> QWidget:
        w = QWidget()
        h = QHBoxLayout(w)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(8)
        edit = QLineEdit()
        edit.setReadOnly(True)
        edit.setPlaceholderText("необязательно")
        btn = QPushButton("…")
        btn.setProperty("class", "ghost")
        btn.setFixedWidth(44)
        def pick():
            path, _ = QFileDialog.getOpenFileName(self, label, "", filt)
            if path:
                edit.setText(path)
        btn.clicked.connect(pick)
        h.addWidget(edit, 1)
        h.addWidget(btn)
        w._edit = edit
        return w

    def _accept(self) -> None:
        if not self.login.text().strip() or not self.password.text():
            QMessageBox.warning(self, "Диалог", "Нужны логин и пароль.")
            return
        self.accept()

    def data(self) -> dict:
        return {
            "login": self.login.text().strip(),
            "password": self.password.text(),
            "meta": {
                "name": self.name.text().strip(),
                "description": self.description.text().strip(),
                "topic": self.topic.currentText(),
                "avatar_path": self.avatar_row._edit.text(),
                "banner_path": self.banner_row._edit.text(),
            },
        }

class TikTokPage(QWidget):
    account_added = pyqtSignal(dict)
    account_removed = pyqtSignal(str)

    def __init__(self, store: TikTokAccountStore, adder=None):
        super().__init__()
        self.store = store
        self.adder = adder
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(14)

        head = QHBoxLayout()
        title = QLabel("Аккаунты TikTok")
        title.setProperty("class", "title")
        head.addWidget(title)
        self.counter = QLabel("0 / 20")
        self.counter.setProperty("class", "sub")
        head.addWidget(self.counter)
        head.addStretch(1)

        self.btn_add = QPushButton("Добавить аккаунт")
        self.btn_add.setProperty("class", "primary")
        self.btn_add.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_add.clicked.connect(self._on_add)
        head.addWidget(self.btn_add)
        outer.addLayout(head)

        hint = QLabel(
            "Первые 24 часа после входа — только живой прогрев. После — "
            "активность 20 ч/сутки: сон 23:00–03:00 МСК, блоки 6+6+6, "
            "сессии ~час с отдыхом 10–20 мин. Публикация 4–5 видео в день.")
        hint.setProperty("class", "sub")
        hint.setWordWrap(True)
        outer.addWidget(hint)

        self.list = QListWidget()
        self.list.setSpacing(6)
        outer.addWidget(self.list, 1)

        self._refresh()

    def _refresh(self) -> None:
        self.list.clear()
        for acc in self.store.accounts:
            card = QFrame()
            card.setProperty("class", "card")
            lay = QVBoxLayout(card)
            lay.setContentsMargins(16, 10, 16, 10)
            lay.setSpacing(3)
            top = QLabel(f"{acc.get('name') or acc['id']}  ·  "
                         f"{acc.get('topic', '')}")
            top.setStyleSheet(f"font-size: 15px; font-weight: 700;")
            lay.addWidget(top)
            sub = QLabel(f"{acc['login']}  ·  "
                         f"{'прогрет' if acc.get('warmed') else 'прогрев'}")
            sub.setProperty("class", "sub")
            lay.addWidget(sub)

            item = QListWidgetItem()
            item.setSizeHint(card.sizeHint())
            item.setData(Qt.ItemDataRole.UserRole, acc["id"])
            self.list.addItem(item)
            self.list.setItemWidget(item, card)

        self.counter.setText(f"{self.store.count()} / 20")
        self.btn_add.setEnabled(self.store.count() < 20)

    def _on_add(self) -> None:
        dlg = AddTikTokDialog(self)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        d = dlg.data()
        if self.adder is None:
            QMessageBox.warning(self, "TikTok",
                                "Аддер не подключён (нужен UI-рантайм).")
            return
        import asyncio
        try:
            acc = asyncio.run(self.adder.add_account(
                d["login"], d["password"], d["meta"]))
        except Exception as e:
            QMessageBox.warning(self, "TikTok", f"Не добавлено: {e}")
            return
        self.account_added.emit(acc)
        self._refresh()
