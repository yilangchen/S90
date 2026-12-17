"""
ui_style.py —— 界面共用的颜色与 QSS 片段（深色主题，类似 codex 桌面版）
"""

CARD_BORDER = "#30363f"
TEXT_MUTED = "#8b93a1"

GLOBAL_QSS = """
QWidget { background: #1e2127; color: #e6e8eb; font-size: 13px; }
QToolTip { background: #232830; color: #e6e8eb; border: 1px solid #30363f; }
QLabel { background: transparent; }
QLineEdit, QComboBox, QListWidget {
    background: #15181d; border: 1px solid #30363f; border-radius: 6px;
    padding: 5px 8px; color: #e6e8eb;
    selection-background-color: #3b82f6;
}
QLineEdit:focus, QComboBox:focus, QListWidget:focus {
    border: 1px solid #3b82f6;
}
QLineEdit:disabled { color: #6b7280; }
QPushButton {
    background: #2a2f38; border: 1px solid #3a404a; border-radius: 6px;
    padding: 6px 14px; color: #e6e8eb;
}
QPushButton:hover { background: #333a45; }
QPushButton:pressed { background: #262b33; }
QPushButton:disabled { color: #6b7280; background: #23262c; }
QPushButton#primary { background: #3b82f6; border: 1px solid #3b82f6; color: white; font-weight: 600; }
QPushButton#primary:hover { background: #2f6fe0; }
QPushButton#danger { background: transparent; border: 1px solid #5b2c2c; color: #f87171; }
QPushButton#danger:hover { background: #3a1f1f; }
QPushButton#nav {
    background: transparent; border: none; border-radius: 6px;
    padding: 8px 12px; text-align: left; color: #a3abb8;
}
QPushButton#nav:hover { background: #262a32; color: #e6e8eb; }
QPushButton#nav:checked { background: #2c3442; color: #ffffff; font-weight: 600; }
QPushButton#nav:disabled { color: #4b5260; }
QScrollArea { border: none; }
QFrame#card { background: #232830; border: 1px solid #30363f; border-radius: 10px; }
QFrame#card QLabel { background: transparent; }
QListWidget { background: #15181d; border: 1px solid #30363f; border-radius: 6px; padding: 4px; }
QListWidget::item { padding: 6px 8px; border-radius: 4px; }
QListWidget::item:selected { background: #2c3442; color: #ffffff; }
QMessageBox { min-width: 420px; }
"""


def muted_label(text=""):
    from PySide6.QtWidgets import QLabel
    lbl = QLabel(text)
    lbl.setStyleSheet("color: %s; background: transparent;" % TEXT_MUTED)
    return lbl


def card():
    from PySide6.QtWidgets import QFrame
    f = QFrame()
    f.setObjectName("card")
    return f
