from __future__ import annotations
from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QLabel,
                             QPushButton, QListWidget, QListWidgetItem,
                             QDialog, QFormLayout, QLineEdit, QCheckBox,
                             QMessageBox, QFrame, QComboBox)
from ui import theme
from core.trading.account import TradingAccountStore

class AddTradingDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Добавить трейдинг-аккаунт")
        self.setMinimumWidth(480)
        self.setStyleSheet(theme.qss())
        lay = QVBoxLayout(self)
        lay.setContentsMargins(22, 22, 22, 22)
        lay.setSpacing(12)

        form = QFormLayout()
        form.setVerticalSpacing(10)
        self.email = QLineEdit()
        self.email.setPlaceholderText("почта для входа в BinoDex")
        self.password = QLineEdit()
        self.password.setEchoMode(QLineEdit.EchoMode.Password)
        self.demo = QCheckBox("Демо-аккаунт")
        self.demo.setChecked(True)

        form.addRow("Почта", self.email)
        form.addRow("Пароль", self.password)
        form.addRow("Режим", self.demo)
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

    def _accept(self) -> None:
        if "@" not in self.email.text():
            QMessageBox.warning(self, "Диалог", "Нужна корректная почта.")
            return
        self.accept()

    def data(self) -> dict:
        return {
            "email": self.email.text().strip(),
            "password": self.password.text(),
            "demo": self.demo.isChecked(),
        }

class ChartPage(QWidget):
    account_added = pyqtSignal(dict)
    account_removed = pyqtSignal(str)

    def __init__(self, store: TradingAccountStore, site_url: str):
        super().__init__()
        self.store = store
        self.site_url = site_url
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(14)

        head = QHBoxLayout()
        title = QLabel("График · BinoDex")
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

        link = QLabel(f"Ссылка: {site_url}")
        link.setProperty("class", "sub")
        link.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        outer.addWidget(link)

        hint = QLabel(
            "Вход: «Начать торговать» → почта + галочка политики → код → "
            "экран торговли. Пара: плюсик у BTC → USD/JPY OTC. Сумма — 25% "
            "баланса, пересчёт каждый раз. Экспирация «30-е», если до "
            "закрытия < 29 сек — снова «30-е». Направление: график вверх → "
            "КУПИТЬ, вниз → ПРОДАТЬ. Демо пополняется до 10000.")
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

            top = QLabel(acc["email"])
            top.setStyleSheet("font-size: 15px; font-weight: 700;")
            lay.addWidget(top)

            mode = "ДЕМО" if acc.get("demo") else "РЕАЛ"
            bal = acc.get("last_balance", 0.0)
            sub = QLabel(f"{mode}  ·  баланс: {bal:.2f}")
            sub.setProperty("class", "sub")
            lay.addWidget(sub)

            row = QHBoxLayout()
            row.addStretch(1)
            toggle = QPushButton("Переключить демо/реал")
            toggle.setProperty("class", "ghost")
            toggle.setCursor(Qt.CursorShape.PointingHandCursor)
            toggle.clicked.connect(
                lambda _, aid=acc["id"]: self._toggle_mode(aid))
            row.addWidget(toggle)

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
        dlg = AddTradingDialog(self)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        d = dlg.data()
        try:
            acc = self.store.add(d["email"], d["password"], d["demo"])
        except Exception as e:
            QMessageBox.warning(self, "График", f"Не добавлено: {e}")
            return
        self.account_added.emit(acc)
        self._refresh()

    def _toggle_mode(self, account_id: str) -> None:
        acc = self.store.get(account_id)
        if not acc:
            return
        self.store.set_demo(account_id, not acc.get("demo", True))
        self._refresh()

    def _remove(self, account_id: str) -> None:
        if QMessageBox.question(
                self, "График", "Удалить аккаунт?"
        ) != QMessageBox.StandardButton.Yes:
            return
        self.store.remove(account_id)
        self.account_removed.emit(account_id)
        self._refresh()
