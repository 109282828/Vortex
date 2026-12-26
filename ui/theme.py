from __future__ import annotations

ACCENT = "#ff2fbf"
ACCENT2 = "#7a3cff"
BG = "#06040c"
PANEL = "#0e0a18"
PANEL2 = "#140f22"
TEXT = "#f2eaff"
MUTED = "#8a7fa8"
BORDER = "#2a1f45"

def qss() -> str:
    return f"""
    * {{
        font-family: "Segoe UI", "Inter", sans-serif;
        color: {TEXT};
        selection-background-color: {ACCENT};
    }}
    QMainWindow, QWidget#root {{
        background-color: {BG};
    }}
    QWidget#sidebar {{
        background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
            stop:0 {PANEL}, stop:1 {PANEL2});
        border-right: 1px solid {BORDER};
    }}
    QPushButton.nav {{
        background: transparent;
        border: 1px solid transparent;
        border-radius: 14px;
        padding: 14px 18px;
        text-align: left;
        font-size: 15px;
        color: {MUTED};
    }}
    QPushButton.nav:hover {{
        color: {TEXT};
        background: rgba(255, 47, 191, 0.08);
        border: 1px solid rgba(255, 47, 191, 0.35);
    }}
    QPushButton.nav[active="true"] {{
        color: {TEXT};
        background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
            stop:0 rgba(255,47,191,0.22), stop:1 rgba(122,60,255,0.18));
        border: 1px solid {ACCENT};
    }}
    QPushButton.primary {{
        background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
            stop:0 {ACCENT}, stop:1 {ACCENT2});
        border: none;
        border-radius: 16px;
        padding: 14px 26px;
        font-size: 15px;
        font-weight: 600;
        color: #ffffff;
    }}
    QPushButton.primary:hover {{
        background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
            stop:0 #ff5ccf, stop:1 #9a63ff);
    }}
    QPushButton.primary:pressed {{
        background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
            stop:0 #cc1f96, stop:1 #5a2acc);
    }}
    QPushButton.danger {{
        background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
            stop:0 #ff2f6b, stop:1 #b41e5a);
        border: none;
        border-radius: 16px;
        padding: 14px 26px;
        font-size: 15px;
        font-weight: 600;
        color: #ffffff;
    }}
    QPushButton.ghost {{
        background: transparent;
        border: 1px solid {BORDER};
        border-radius: 16px;
        padding: 14px 26px;
        font-size: 15px;
        color: {TEXT};
    }}
    QPushButton.ghost:hover {{
        border: 1px solid {ACCENT};
        background: rgba(255, 47, 191, 0.08);
    }}
    QLabel.title {{
        font-size: 28px;
        font-weight: 700;
        color: {TEXT};
    }}
    QLabel.sub {{
        font-size: 14px;
        color: {MUTED};
    }}
    QFrame.card {{
        background: {PANEL};
        border: 1px solid {BORDER};
        border-radius: 18px;
    }}
    QFrame.card:hover {{
        border: 1px solid rgba(255, 47, 191, 0.5);
    }}
    QListWidget {{
        background: {PANEL};
        border: 1px solid {BORDER};
        border-radius: 14px;
        padding: 6px;
    }}
    QListWidget::item:selected {{
        background: rgba(255, 47, 191, 0.15);
        border-radius: 10px;
    }}
    QLineEdit, QTextEdit, QPlainTextEdit {{
        background: {PANEL2};
        border: 1px solid {BORDER};
        border-radius: 12px;
        padding: 10px 14px;
        font-size: 14px;
    }}
    QLineEdit:focus, QTextEdit:focus, QPlainTextEdit:focus {{
        border: 1px solid {ACCENT};
    }}
    QScrollBar:vertical {{
        background: transparent;
        width: 10px;
        margin: 4px;
    }}
    QScrollBar::handle:vertical {{
        background: {BORDER};
        border-radius: 5px;
        min-height: 30px;
    }}
    QScrollBar::handle:vertical:hover {{
        background: {ACCENT};
    }}
    QScrollBar::add-line, QScrollBar::sub-line {{
        height: 0;
    }}
    """
