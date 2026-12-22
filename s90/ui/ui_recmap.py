"""
ui_recmap.py —— Rec SPS 库点图

早先入库的炮点画黄、最近一次入库的画蓝，用来核对新 SPS 和已经放过的地方
位置对不对得上。点直接按像素写进 QImage（不走 QPainter 逐点），
百万级炮点也是秒级出图。
"""

import sys

from PySide6.QtCore import Qt
from PySide6.QtGui import QImage, QPixmap, qRgb
from PySide6.QtWidgets import QDialog, QLabel, QVBoxLayout

from s90.ui.ui_style import TEXT_MUTED, card

W, H = 1000, 700                  # 点图尺寸（像素）
_OLD = qRgb(0xfa, 0xc1, 0x1b)     # 黄：早先入库（已经放过）
_NEW = qRgb(0x60, 0xa5, 0xfa)     # 蓝：最近一次入库（新的）
_BG = qRgb(0x15, 0x18, 0x1d)


def _rgba(qrgb):
    """QRgb → RGB32 位图里的 4 个字节（按本机字节序）。"""
    return int(qrgb).to_bytes(4, sys.byteorder)


def render_image(old, new, w=W, h=H):
    """把两组 (东, 北) 坐标画到 w×h 位图：old 黄、new 蓝，后画的压在先画的上面。"""
    img = QImage(w, h, QImage.Format_RGB32)
    img.fill(_BG)
    pts = old + new
    if pts:
        x0, x1 = min(p[0] for p in pts), max(p[0] for p in pts)
        y0, y1 = min(p[1] for p in pts), max(p[1] for p in pts)
        # 等比缩放：长边占满、短边居中留白，不把点图拉变形；北坐标朝上
        s = min((w - 1) / (x1 - x0) if x1 > x0 else w,
                (h - 1) / (y1 - y0) if y1 > y0 else h)
        ox = (w - 1 - (x1 - x0) * s) / 2
        oy = (h - 1 - (y1 - y0) * s) / 2
        buf = img.bits()
        for group, color in ((old, _rgba(_OLD)), (new, _rgba(_NEW))):
            for x, y in group:
                px = min(int(ox + (x - x0) * s), w - 1)
                py = min(int(oy + (y1 - y) * s), h - 1)
                i = (py * w + px) * 4
                buf[i:i + 4] = color
    return img


class RecMapDialog(QDialog):
    """Rec 库点图窗口。old / new 是 (东, 北) 列表，note 是一行说明。"""

    def __init__(self, parent, old, new, note):
        super().__init__(parent)
        self.setWindowTitle("Rec SPS 库点图")
        v = QVBoxLayout()
        v.setContentsMargins(20, 16, 20, 16)
        v.setSpacing(12)

        head = QLabel()
        head.setTextFormat(Qt.RichText)
        head.setText('<span style="color:#fac11b">■</span> 早先放过 %d 个　'
                     '<span style="color:#60a5fa">■</span> 这次入库 %d 个　'
                     '<span style="color:%s">%s</span>'
                     % (len(old), len(new), TEXT_MUTED, note))
        v.addWidget(head)

        box = card()
        bl = QVBoxLayout(box)
        bl.setContentsMargins(10, 10, 10, 10)
        view = QLabel()
        view.setPixmap(QPixmap.fromImage(render_image(old, new)))
        bl.addWidget(view)
        v.addWidget(box)
        self.setLayout(v)