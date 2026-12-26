from __future__ import annotations
from PyQt6.QtCore import Qt, pyqtSignal, QThread
from PyQt6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QLabel,
                             QPushButton, QListWidget, QListWidgetItem,
                             QDialog, QFormLayout, QLineEdit,
                             QMessageBox, QFrame)
from ui import theme
from core.tiktok.session import TikTokAccountStore


class AddTikTokDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Добавить TikTok")
        self.setMinimumWidth(480)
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
        form.addRow("Логин", self.login)
        form.addRow("Пароль", self.password)
        lay.addLayout(form)

        hint = QLabel(
            "Тема определяется автоматически. Прогрев 24 ч, затем бот "
            "сам ищет тренды, генерирует и публикует.")
        hint.setProperty("class", "sub")
        hint.setWordWrap(True)
        lay.addWidget(hint)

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

    def _accept(self) -> None:
        if not self.login.text().strip() or not self.password.text():
            QMessageBox.warning(self, "TikTok", "Нужны логин и пароль.")
            return
        self.accept()

    def data(self) -> dict:
        return {"login": self.login.text().strip(),
                "password": self.password.text(), "meta": {}}


class _AddWorker(QThread):
    done = pyqtSignal(object)
    fail = pyqtSignal(str)

    def __init__(self, adder, login, password, meta, loop):
        super().__init__()
        self.adder = adder
        self.login = login
        self.password = password
        self.meta = meta
        self.loop = loop

    def run(self):
        import asyncio
        try:
            fut = asyncio.run_coroutine_threadsafe(
                self.adder.add_account(
                    self.login, self.password, self.meta),
                self.loop)
            self.done.emit(fut.result())
        except Exception as e:
            self.fail.emit(str(e))


class TikTokPage(QWidget):
    account_added = pyqtSignal(dict)
    account_removed = pyqtSignal(str)

    def __init__(self, store: TikTokAccountStore, adder=None, loop=None):
        super().__init__()
        self.store = store
        self.adder = adder
        self._loop = loop
        self._worker = None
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
            "24 ч прогрев. Потом активность 20 ч/сутки: сон 23:00–03:00 "
            "МСК, блоки 6+6+6, сессии ~час. Публикация 4–5 видео/день.")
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
            top = QLabel(acc.get("name") or acc["id"])
            top.setStyleSheet("font-size: 15px; font-weight: 700;")
            lay.addWidget(top)
            sub = QLabel(
                f"{acc['login']} · "
                f"{'прогрет' if acc.get('warmed') else 'прогрев'}")
            sub.setProperty("class", "sub")
            lay.addWidget(sub)

            row = QHBoxLayout()
            row.addStretch(1)
            del_btn = QPushButton("Удалить")
            del_btn.setProperty("class", "ghost")
            del_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            del_btn.clicked.connect(
                lambda _, aid=acc["id"]: self._remove(aid))
            row.addWidget(del_btn)
            lay.addLayout(row)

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
        if self.adder is None or self._loop is None:
            QMessageBox.warning(self, "TikTok", "Аддер не подключён.")
            return
        self._worker = _AddWorker(
            self.adder, d["login"], d["password"], d["meta"],
            self._loop)
        self._worker.done.connect(
            lambda a: (self.account_added.emit(a), self._refresh()))
        self._worker.fail.connect(
            lambda e: QMessageBox.warning(self, "TikTok",
                                          f"Не добавлено: {e}"))
        self._worker.start()

    def _remove(self, account_id: str) -> None:
        if QMessageBox.question(
                self, "TikTok", "Удалить аккаунт?"
        ) != QMessageBox.StandardButton.Yes:
            return
        self.store.remove(account_id)
        self.account_removed.emit(account_id)
        self._refresh()
