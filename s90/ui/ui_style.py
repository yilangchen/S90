"""
ui_style.py —— 界面主题令牌（macOS / Apple HIG 风格）+ 按系统深浅色生成的 QSS

浅色 / 深色两套语义令牌，导入时读系统设置挑一套（Windows 看注册表，别的平台退回深色）。
颜色 / 字号 / 圆角 / 内边距只在这里定义，界面文件不要写死 hex。

Qt 的 QSS 不支持 box-shadow，所以卡片的柔和阴影走 card() 里的 QGraphicsDropShadowEffect；
圆角由 Qt 自己画，已经是抗锯齿的，不需要自定义 paintEvent。
对比度都量过：正文 >15:1、次要文字 ≥4.6:1、状态色 ≥4.6:1（禁用文字按 WCAG 1.4.3
豁免「非活动控件」，这里仍守 4.2:1 以上）。
"""

from string import Template

FONT = '"SF Pro Text", "Segoe UI Variable Text", "Segoe UI", sans-serif'
FONT_MONO = '"SF Mono", "Cascadia Mono", Consolas, monospace'   # 日志框用等宽

# 圆角按固定几档走，不用 outer - padding：卡片内边距比圆角还大，那个公式会算出负数。
# macOS 自己也是固定档位（8 / 12）。
R_CTRL = "8px"        # 输入框、按钮、列表项、弹层
R_CARD = "12px"       # 卡片、面板

PAD_INPUT = "6px 10px"
PAD_CTRL = "7px 14px"
PAD_NAV = "9px 14px"

LIGHT = dict(BG="#ffffff", SURFACE="#ffffff", SURFACE_ALT="#f5f5f7",
             BORDER="#d2d2d7", HOVER="#e8e8ec", PRESSED="#d2d2d7",
             TEXT="#1d1d1f", TEXT_MUTED="#6e6e73", TEXT_DISABLED="#747478",
             ACCENT="#0062cc", ON_ACCENT="#ffffff",
             TEXT_OK="#1e7e34", TEXT_WARN="#a85b00", TEXT_BAD="#d32d21",
             SHADOW_ALPHA=22)
DARK = dict(BG="#1c1c1e", SURFACE="#2c2c2e", SURFACE_ALT="#232325",
            BORDER="#48484a", HOVER="#3a3a3c", PRESSED="#48484a",
            TEXT="#f5f5f7", TEXT_MUTED="#98a1ab", TEXT_DISABLED="#8e959e",
            ACCENT="#0b76d9", ON_ACCENT="#ffffff",
            TEXT_OK="#30d158", TEXT_WARN="#ff9f0c", TEXT_BAD="#ff6b61",
            SHADOW_ALPHA=70)

# Apple 的系统色当正文用会掉到 4.5:1 以下（绿 2.0、橙 1.9、红 3.3），
# 所以浅色用了加深的一档；深色同理把红和蓝压了一点，保证白字能读。
def _system_theme():
    """看系统深浅色：Windows 读注册表，读不到就退回深色。"""
    try:
        import winreg
        con = winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                             r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize")
        return "light" if winreg.QueryValueEx(con, "AppsUseLightTheme")[0] else "dark"
    except (ImportError, OSError):
        return "dark"


_T = LIGHT if _system_theme() == "light" else DARK
globals().update(_T)                 # 界面文件用 from s90.ui.ui_style import TEXT 取令牌

CARD_BORDER = BORDER                 # 旧名字，几个页面还在引用

_QSS = Template("""
QWidget { background: ${BG}; color: ${TEXT}; font-size: 13px; font-family: ${FONT}; }
QToolTip { background: ${SURFACE}; color: ${TEXT}; border: 1px solid ${BORDER};
           border-radius: ${R_CTRL}; padding: 4px 8px; }
QLabel { background: transparent; }
QLineEdit, QComboBox, QListWidget {
    background: ${SURFACE}; border: 1px solid ${BORDER}; border-radius: ${R_CTRL};
    padding: ${PAD_INPUT}; color: ${TEXT};
    selection-background-color: ${ACCENT}; selection-color: ${ON_ACCENT};
}
QLineEdit:focus, QComboBox:focus, QListWidget:focus { border: 1px solid ${ACCENT}; }
QLineEdit:disabled, QComboBox:disabled { color: ${TEXT_DISABLED}; background: ${SURFACE_ALT}; }
QPushButton { background: ${SURFACE}; border: 1px solid ${BORDER}; border-radius: ${R_CTRL};
              padding: ${PAD_CTRL}; color: ${TEXT}; }
QPushButton:hover { background: ${HOVER}; }
QPushButton:pressed { background: ${PRESSED}; }
QPushButton:focus { border: 1px solid ${ACCENT}; }
QPushButton:disabled { color: ${TEXT_DISABLED}; background: ${SURFACE_ALT}; }
QPushButton#primary { background: ${ACCENT}; border: 1px solid ${ACCENT}; color: ${ON_ACCENT};
                      font-weight: 600; }
QPushButton#primary:hover { background: ${HOVER}; color: ${TEXT}; }
QPushButton#danger { background: transparent; border: 1px solid ${TEXT_BAD}; color: ${TEXT_BAD}; }
QPushButton#danger:hover { background: ${SURFACE_ALT}; }
QPushButton#nav { background: transparent; border: none; border-radius: ${R_CTRL};
                  padding: ${PAD_NAV}; text-align: left; color: ${TEXT_MUTED}; }
QPushButton#nav:hover { background: ${SURFACE_ALT}; color: ${TEXT}; }
QPushButton#nav:checked { background: ${SURFACE_ALT}; color: ${TEXT}; font-weight: 600;
                          border-left: 2px solid ${ACCENT}; }
QPushButton#nav:focus { border-left: 2px solid ${ACCENT}; }
QPushButton#nav:disabled { color: ${TEXT_DISABLED}; }
QScrollArea { border: none; background: transparent; }
QFrame#card { background: ${SURFACE}; border: 1px solid ${BORDER}; border-radius: ${R_CARD}; }
QFrame#card QLabel { background: transparent; }
QListWidget::item { padding: 6px 10px; border-radius: ${R_CTRL}; }
QListWidget::item:selected { background: ${ACCENT}; color: ${ON_ACCENT};
                             border-radius: ${R_CTRL}; }
QMessageBox { min-width: 420px; }
""")

GLOBAL_QSS = _QSS.substitute(**dict(_T, R_CTRL=R_CTRL, R_CARD=R_CARD,
                                    FONT=FONT, PAD_INPUT=PAD_INPUT,
                                    PAD_CTRL=PAD_CTRL, PAD_NAV=PAD_NAV))


def muted_label(text=""):
    from PySide6.QtWidgets import QLabel
    lbl = QLabel(text)
    lbl.setStyleSheet("color: %s; background: transparent;" % TEXT_MUTED)
    return lbl


def card():
    """带柔和阴影的卡片：QSS 画不了阴影，只能用 graphics effect。"""
    from PySide6.QtGui import QColor
    from PySide6.QtWidgets import QGraphicsDropShadowEffect, QFrame
    f = QFrame()
    f.setObjectName("card")
    eff = QGraphicsDropShadowEffect(f)
    eff.setBlurRadius(14)               # 再大会在卡片贴近页面边缘时被裁掉
    eff.setOffset(0, 1)
    eff.setColor(QColor(0, 0, 0, SHADOW_ALPHA))
    f.setGraphicsEffect(eff)
    return f