"""
ui_style.py —— 界面主题令牌（Apple 风格：中性底 + 单一强调色 + squircle 圆角）

浅色 / 深色两套语义令牌，导入时读系统设置挑一套（Windows 看注册表，别的平台退回深色）。
颜色 / 字号 / 圆角 / 内边距只在这里定义，界面文件不要写死 hex。

- 底色：画布 BG（浅 #f5f5f7 / 深 #1c1c1e），卡片 SURFACE（白 / #2c2c2e）。
- 圆角：控件 R_CTRL，卡片 R_CARD = R_CTRL + 卡片内边距（同心圆角）。
  卡片是超椭圆（squircle）路径，不是 QSS 的圆弧圆角 —— 见 squircle_path / Card。
- 描边：STROKE 是带 alpha 的 1px 细线（半透明，浅色黑 8%、深色白 8%）。
- 毛玻璃：GLASS / GLASS_BAR 给侧栏和顶栏，半透明盖在画布上。
- 阴影：QSS 没有 box-shadow，卡片用 QGraphicsDropShadowEffect（只能一层，所以做得很轻）。

对比度都量过（test_style.py 会查）：正文 >15:1、次要文字 ≥4.6:1、状态色 ≥4.5:1。
"""

from string import Template

from PySide6.QtCore import QRectF
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QFrame, QGraphicsDropShadowEffect

FONT = '"SF Pro Text", "SF Pro Display", "Segoe UI Variable Text", "Segoe UI", sans-serif'
FONT_MONO = '"SF Mono", "Cascadia Mono", Consolas, monospace'   # 日志框用等宽

# 8px 间距栅格

# 同心圆角：外圆角 = 内圆角 + 卡片内边距（8 + 16 = 24）
R_CTRL = "8px"        # 输入框、按钮、列表项、弹层
PAD_CARD = "16px"     # 卡片内容边距
R_CARD = "24px"       # 卡片、面板

PAD_INPUT = "6px 10px"
PAD_CTRL = "8px 16px"
PAD_NAV = "10px 16px"
PAD_PRIMARY = "10px 24px"    # 主功能按钮放大一档

LIGHT = dict(BG="#f5f5f7", SURFACE="#ffffff", SURFACE_ALT="#f5f5f7",
             BORDER="#d2d2d7", HOVER="#e8e8ed", PRESSED="#d9d9de",
             STROKE="#14000000",              # 1px 半透明描边（8% 黑）
             GLASS="#ccffffff",               # 侧栏毛玻璃（80% 白）
             GLASS_BAR="#ccf5f5f7",           # 顶栏毛玻璃
             TEXT="#1d1d1f", TEXT_MUTED="#6e6e73", TEXT_DISABLED="#747478",
             ACCENT="#0062cc", ACCENT_HOVER="#0056b3", ACCENT_PRESSED="#004a99",
             ON_ACCENT="#ffffff",
             TEXT_OK="#1e7e34", TEXT_WARN="#a85b00", TEXT_BAD="#d32d21",
             SHADOW_ALPHA=16)
DARK = dict(BG="#1c1c1e", SURFACE="#2c2c2e", SURFACE_ALT="#232325",
            BORDER="#48484a", HOVER="#3a3a3c", PRESSED="#48484a",
            STROKE="#14ffffff",
            GLASS="#b32c2c2e",
            GLASS_BAR="#b31c1c1e",
            TEXT="#f5f5f7", TEXT_MUTED="#98a1ab", TEXT_DISABLED="#8e959e",
            ACCENT="#0b76d9", ACCENT_HOVER="#0a66bd", ACCENT_PRESSED="#095aa6",
            ON_ACCENT="#ffffff",
            TEXT_OK="#30d158", TEXT_WARN="#ff9f0c", TEXT_BAD="#ff6b61",
            SHADOW_ALPHA=55)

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
QWidget { background: transparent; color: ${TEXT}; font-size: 13px; font-family: ${FONT}; }
QMainWindow, QDialog, QStackedWidget { background: ${BG}; }
QToolTip { background: ${SURFACE}; color: ${TEXT}; border: 1px solid ${STROKE};
           border-radius: ${R_CTRL}; padding: 4px 8px; }
QLabel { background: transparent; }
QLineEdit, QComboBox, QSpinBox, QListWidget {
    background: ${SURFACE}; border: 1px solid ${BORDER}; border-radius: ${R_CTRL};
    padding: ${PAD_INPUT}; color: ${TEXT};
    selection-background-color: ${ACCENT}; selection-color: ${ON_ACCENT};
}
QSpinBox { min-width: 64px; padding-right: 18px; }
QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QListWidget:focus { border: 1px solid ${ACCENT}; }
QLineEdit:disabled, QComboBox:disabled, QSpinBox:disabled {
    color: ${TEXT_DISABLED}; background: ${SURFACE_ALT};
}
QComboBox { padding-right: 24px; }
QComboBox::drop-down { subcontrol-origin: padding; subcontrol-position: center right;
    width: 22px; border: none; background: transparent; }
QComboBox::down-arrow { image: url(${ARROW_DOWN}); width: 8px; height: 6px; }
QSpinBox::up-button, QSpinBox::down-button { subcontrol-origin: border; width: 18px;
    border: none; background: transparent; }
QSpinBox::up-button { subcontrol-position: top right; }
QSpinBox::down-button { subcontrol-position: bottom right; }
QSpinBox::up-button:hover, QSpinBox::down-button:hover { background: ${HOVER}; }
QSpinBox::up-arrow { image: url(${ARROW_UP}); width: 8px; height: 6px; }
QSpinBox::down-arrow { image: url(${ARROW_DOWN}); width: 8px; height: 6px; }
QComboBox QAbstractItemView { background: ${SURFACE}; border: 1px solid ${STROKE};
    border-radius: ${R_CTRL}; padding: 4px;
    selection-background-color: ${ACCENT}; selection-color: ${ON_ACCENT}; outline: 0; }
QScrollBar:vertical { background: transparent; width: 10px; margin: 2px; }
QScrollBar::handle:vertical { background: ${BORDER}; border-radius: 3px; min-height: 32px; }
QScrollBar::handle:vertical:hover { background: ${TEXT_MUTED}; }
QScrollBar:horizontal { background: transparent; height: 10px; margin: 2px; }
QScrollBar::handle:horizontal { background: ${BORDER}; border-radius: 3px; min-width: 32px; }
QScrollBar::handle:horizontal:hover { background: ${TEXT_MUTED}; }
QScrollBar::add-line, QScrollBar::sub-line { width: 0; height: 0; }
QScrollBar::add-page, QScrollBar::sub-page { background: transparent; }
QPushButton { background: ${SURFACE}; border: 1px solid ${STROKE}; border-radius: ${R_CTRL};
              padding: ${PAD_CTRL}; color: ${TEXT}; }
QPushButton:hover { background: ${HOVER}; }
QPushButton:pressed { background: ${PRESSED}; }
QPushButton:focus { border: 1px solid ${ACCENT}; }
QPushButton:disabled { color: ${TEXT_DISABLED}; background: ${SURFACE_ALT}; }
QPushButton#primary { background: ${ACCENT}; border: 1px solid ${ACCENT}; color: ${ON_ACCENT};
                      padding: ${PAD_PRIMARY}; font-size: 14px; font-weight: 600; }
QPushButton#primary:hover { background: ${ACCENT_HOVER}; border-color: ${ACCENT_HOVER}; }
QPushButton#primary:pressed { background: ${ACCENT_PRESSED}; border-color: ${ACCENT_PRESSED}; }
QPushButton#primary:disabled { background: ${SURFACE_ALT}; border-color: ${BORDER};
                               color: ${TEXT_DISABLED}; }
QPushButton#danger { background: transparent; border: 1px solid ${TEXT_BAD}; color: ${TEXT_BAD}; }
QPushButton#danger:hover { background: ${SURFACE_ALT}; }
QPushButton#nav { background: transparent; border: none; border-radius: ${R_CTRL};
                  padding: ${PAD_NAV}; text-align: left; color: ${TEXT_MUTED}; }
QPushButton#nav:hover { background: ${HOVER}; color: ${TEXT}; }
QPushButton#nav:checked { background: ${HOVER}; color: ${TEXT}; font-weight: 600;
                          border-left: 2px solid ${ACCENT}; }
QPushButton#nav:focus { border-left: 2px solid ${ACCENT}; }
QPushButton#nav:disabled { color: ${TEXT_DISABLED}; }
QScrollArea { border: none; background: transparent; }
QListWidget::item { padding: 6px 10px; border-radius: ${R_CTRL}; }
QListWidget::item:selected { background: ${ACCENT}; color: ${ON_ACCENT};
                             border-radius: ${R_CTRL}; }
QMessageBox { min-width: 420px; }
""")


def _arrow_images():
    """QSS 画不了三角箭头：下拉框 / spinbox 的箭头得 url() 指向小图，按主题色现画两张。"""
    import os
    import tempfile
    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtGui import QColor, QImage, QPainter, QPolygonF
    d = os.path.join(tempfile.gettempdir(), "s90-ui-arrows")
    os.makedirs(d, exist_ok=True)
    out = {}
    for name, pts in (("up", [(4, 1), (7, 5), (1, 5)]),
                      ("down", [(1, 1), (7, 1), (4, 5)])):
        img = QImage(8, 6, QImage.Format_ARGB32)
        img.fill(0)
        p = QPainter(img)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(TEXT_MUTED))
        p.drawPolygon(QPolygonF([QPointF(x, y) for x, y in pts]))
        p.end()
        path = os.path.join(d, "%s-%s.png" % (name, TEXT_MUTED.lstrip("#")))
        img.save(path)
        out["ARROW_" + name.upper()] = path.replace("\\", "/")
    return out


GLOBAL_QSS = _QSS.substitute(**dict(_T, R_CTRL=R_CTRL, R_CARD=R_CARD,
                                    FONT=FONT, PAD_INPUT=PAD_INPUT,
                                    PAD_CTRL=PAD_CTRL, PAD_NAV=PAD_NAV,
                                    PAD_PRIMARY=PAD_PRIMARY,
                                    **_arrow_images()))


def muted_label(text=""):
    from PySide6.QtWidgets import QLabel
    lbl = QLabel(text)
    lbl.setStyleSheet("color: %s; background: transparent;" % TEXT_MUTED)
    return lbl


def card_title(text=""):
    """卡片小标题：比正文重一档，卡片之间才有层次。"""
    from PySide6.QtWidgets import QLabel
    lbl = QLabel(text)
    lbl.setStyleSheet("font-size: 14px; font-weight: 600; background: transparent;")
    return lbl


def squircle_path(rect, radius, exponent=4.0, steps=16):
    """连续曲率圆角（squircle）路径：四角是超椭圆的一段，不是圆弧。

    参数方程 |x/r|^n + |y/r|^n = 1（n=2 是圆，4~5 接近 iOS 的连续圆角）。
    rect 是 QRectF；radius 超过短边一半时自动夹住。
    """
    import math
    from PySide6.QtGui import QPainterPath
    r = min(float(radius), rect.width() / 2.0, rect.height() / 2.0)
    path = QPainterPath()
    if r <= 0:
        path.addRect(rect)
        return path
    x0, y0, x1, y1 = rect.left(), rect.top(), rect.right(), rect.bottom()

    def corner(cx, cy, sx, sy, reverse):
        ts = [i / steps for i in range(steps + 1)]
        if reverse:
            ts.reverse()
        return [(cx + sx * r * abs(math.cos(t * math.pi / 2)) ** (2.0 / exponent),
                 cy + sy * r * abs(math.sin(t * math.pi / 2)) ** (2.0 / exponent))
                for t in ts]

    pts = [(x0 + r, y0)]                      # 上边（左上角切点起）
    pts += corner(x1 - r, y0 + r, 1, -1, True)    # 右上
    pts += corner(x1 - r, y1 - r, 1, 1, False)    # 右下（中间接右边）
    pts += corner(x0 + r, y1 - r, -1, 1, True)    # 左下
    pts += corner(x0 + r, y0 + r, -1, -1, False)  # 左上
    path.moveTo(*pts[0])
    for x, y in pts[1:]:
        path.lineTo(x, y)
    path.closeSubpath()
    return path


class Card(QFrame):
    """卡片：squircle 圆角 + 1px 半透明描边；阴影由 card() 挂的 graphics effect 画。"""

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        path = squircle_path(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5),
                             float(R_CARD[:-2]))
        p.fillPath(path, QColor(SURFACE))
        p.setPen(QPen(QColor(STROKE), 1))
        p.drawPath(path)


def card():
    """卡片：squircle 圆角 + 1px 半透明描边 + 很轻的一层阴影。

    QSS 的 border-radius 只能画圆弧，所以卡片自己 paintEvent 画超椭圆路径；
    阴影走 QGraphicsDropShadowEffect（Qt 只能挂一层，所以做得淡）。
    """
    f = Card()
    f.setObjectName("card")
    eff = QGraphicsDropShadowEffect(f)
    eff.setBlurRadius(20)               # 再大会在卡片贴近页面边缘时被裁掉
    eff.setOffset(0, 2)
    eff.setColor(QColor(0, 0, 0, SHADOW_ALPHA))
    f.setGraphicsEffect(eff)
    return f
