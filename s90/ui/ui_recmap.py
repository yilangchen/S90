"""
ui_recmap.py —— Rec SPS 库：把每次给仪器的 SPS 存进项目库，用点图核对位置

早先入库的炮点画黄，这次入库且位置和库里对得上的画蓝，这次入库但库里没有这个
位置的画红。点直接按像素写进 QImage（不走 QPainter 逐点），并按格子分桶，
缩放/平移只翻框内的格子。
"""

import os
import sys

from PySide6.QtCore import QPoint, QRect, Qt
from PySide6.QtGui import QColor, QImage, QPainter, QPen, QPixmap, qRgb
from PySide6.QtWidgets import (
    QFileDialog, QHBoxLayout, QLabel, QListWidget, QMessageBox, QPushButton,
    QSpinBox, QVBoxLayout, QWidget,
)

from s90.data import recdb
from s90.ui.ui_style import BG, BORDER, TEXT, TEXT_MUTED, card, muted_label

W, H = 1000, 700                  # 控件还没显示出来时的默认点图尺寸
def _qrgb(hex):
    """'#rrggbb' → qRgb，颜色令牌和点图共用一套写法。"""
    h = hex.lstrip("#")
    return qRgb(int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))


def _hex(qrgb):
    """qRgb → '#rrggbb'，给富文本图例用。"""
    return "#%02x%02x%02x" % ((qrgb >> 16) & 0xff, (qrgb >> 8) & 0xff, qrgb & 0xff)


_OLD = _qrgb("#fac11b")     # 黄：早先入库（已经放过）
_OK = _qrgb("#60a5fa")      # 蓝：这次入库、位置和库里对得上
_BAD = _qrgb("#f87171")     # 红：这次入库、库里没有这个位置
_BG = _qrgb(BG)              # 点图底色跟页面底色同一个令牌
CELLS = 64                        # 格子索引每个方向的分格数


def _rgba(qrgb):
    """QRgb → RGB32 位图里的 4 个字节（按本机字节序）。"""
    return int(qrgb).to_bytes(4, sys.byteorder)


def _geom(view, w, h):
    """视图框 (东小, 东大, 北小, 北大) → (东西比例, 南北比例)。

    框铺满整个画面：东西撑满宽、南北撑满高，各自算比例，不留白也不居中。
    代价是点图会拉伸变形（工区多是长条，拉满比居中留白好看）。北坐标朝上。
    """
    x0, x1, y0, y1 = view
    return (w - 1) / (x1 - x0), (h - 1) / (y1 - y0)


def split(pts, last):
    """[(入库号, 东, 北), ...] → (早先放过, 这次且对得上, 这次但对不上)。

    「对得上」= 坐标和库里早先的某个点完全一样（炮点都落在 12.5m 网格上）。
    """
    old = [(x, y) for imp, x, y in pts if imp != last]
    new = [(x, y) for imp, x, y in pts if imp == last]
    seen = set(old)
    return old, [p for p in new if p in seen], [p for p in new if p not in seen]


def fit_view(*groups):
    """所有点的包围框，当初始视图；所有点重合时撑开一格，免得框退化成 0。"""
    pts = [p for g in groups for p in g]
    if not pts:
        return (0.0, 1.0, 0.0, 1.0)
    x0, x1 = min(p[0] for p in pts), max(p[0] for p in pts)
    y0, y1 = min(p[1] for p in pts), max(p[1] for p in pts)
    return (x0, x1 if x1 > x0 else x0 + 1, y0, y1 if y1 > y0 else y0 + 1)


def render_image(groups, view, w=W, h=H, size=1):
    """把几组点画到 w×h 位图。groups 是 [(颜色, (东, 北) 列表), ...]，后画的压在先画的上面。

    size 是每个点画成多大的方块（像素，默认 1）。
    """
    img = QImage(w, h, QImage.Format_RGB32)
    img.fill(_BG)
    sx, sy = _geom(view, w, h)
    x0, x1, y0, y1 = view
    buf = img.bits()
    size = max(1, int(size))
    if size == 1:                  # 单像素的快速路径（全图几十万点时最常用）
        for color, group in groups:
            raw = _rgba(color)
            for x, y in group:
                if x0 <= x <= x1 and y0 <= y <= y1:
                    i = (int((y1 - y) * sy) * w + int((x - x0) * sx)) * 4
                    buf[i:i + 4] = raw
        return img
    off = (size - 1) // 2          # 方块以点为中心
    for color, group in groups:
        raw = _rgba(color) * size
        for x, y in group:
            if x0 <= x <= x1 and y0 <= y <= y1:
                px = int((x - x0) * sx) - off
                py = int((y1 - y) * sy) - off
                xl, xr = max(px, 0), min(px + size, w)      # 贴边的方块裁到画面内
                if xl >= xr:
                    continue
                seg = raw[(xl - px) * 4:(xr - px) * 4]
                for yy in range(max(py, 0), min(py + size, h)):
                    i = (yy * w + xl) * 4
                    buf[i:i + len(seg)] = seg
    return img


class RecMapView(QWidget):
    """炮点点图：滚轮缩放、左键拖动平移、右键拖动框选放大。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.groups = []
        self.grid = {}
        self.cell = 1.0
        self._bx = self._by = 0.0
        self._nx = self._ny = 1
        self._box = None               # 全部点的包围框，_index() 里填
        self.view = (0.0, 1.0, 0.0, 1.0)
        self.point_size = 1
        self._pix = QPixmap()
        self._band_rect = None        # 框选中的矩形（控件坐标）
        self._pan = QPoint(0, 0)      # 平移中累计的像素位移，松手时才重画
        self._at = QPoint(0, 0)
        self.setMinimumHeight(320)
        self.setToolTip("滚轮缩放 · 左键拖动平移 · 右键拖动框选放大")

    def set_points(self, old, match, miss):
        self.groups = [(_OLD, old), (_OK, match), (_BAD, miss)]
        self._index()
        self.reset_view()

    def _index(self):
        """按格子把点分桶：缩放/平移只翻框覆盖到的格子，不用每次扫全部点。"""
        pts = [p for _, g in self.groups for p in g]
        self.grid, self._nx, self._ny = {}, 1, 1
        self._box = None
        if not pts:
            return
        bx, by = min(p[0] for p in pts), min(p[1] for p in pts)
        ex, ey = max(p[0] for p in pts), max(p[1] for p in pts)
        self.cell = max(ex - bx, ey - by, 1.0) / CELLS
        self._bx, self._by = bx, by
        self._nx, self._ny = int((ex - bx) // self.cell) + 1, int((ey - by) // self.cell) + 1
        self._box = (bx, ex, by, ey)
        for color, g in self.groups:
            for x, y in g:
                self.grid.setdefault((int((x - bx) // self.cell),
                                      int((y - by) // self.cell)), []).append((color, x, y))

    def reset_view(self):
        self.view = fit_view(*[g for _, g in self.groups])
        self._render()

    def set_point_size(self, size):
        """点画成多大的方块（像素）；放大后嫌点小就调大。"""
        self.point_size = max(1, int(size))
        self._render()

    def _visible(self):
        """框内的点按颜色分好组，只翻框覆盖到的格子。"""
        x0, x1, y0, y1 = self.view
        cx0 = max(0, min(int((x0 - self._bx) // self.cell), self._nx - 1))
        cx1 = max(0, min(int((x1 - self._bx) // self.cell), self._nx - 1))
        cy0 = max(0, min(int((y0 - self._by) // self.cell), self._ny - 1))
        cy1 = max(0, min(int((y1 - self._by) // self.cell), self._ny - 1))
        out = {}
        for cx in range(cx0, cx1 + 1):
            for cy in range(cy0, cy1 + 1):
                for color, x, y in self.grid.get((cx, cy), ()):
                    if x0 <= x <= x1 and y0 <= y <= y1:
                        out.setdefault(color, []).append((x, y))
        return list(out.items())

    def _render(self):
        w, h = self.width() or W, self.height() or H
        # view covers every point: draw the groups as they are, skip the "pick what is inside" pass
        x0, x1, y0, y1 = self.view
        bx0, bx1, by0, by1 = self._box or (x0, x1, y0, y1)
        groups = self.groups if (x0 <= bx0 and x1 >= bx1 and y0 <= by0 and y1 >= by1) else self._visible()
        self._pix = QPixmap.fromImage(render_image(groups, self.view, w, h, self.point_size))
        self.update()

    def resizeEvent(self, _):
        self._render()

    def wheelEvent(self, e):
        f = 0.8 if e.angleDelta().y() > 0 else 1.25       # 上滚放大、下滚缩小
        sx, sy = self._scale()
        cx = self.view[0] + e.position().x() / sx         # 光标下的坐标保持不动
        cy = self.view[3] - e.position().y() / sy
        x0, x1, y0, y1 = self.view
        self.view = (cx + (x0 - cx) * f, cx + (x1 - cx) * f,
                     cy + (y0 - cy) * f, cy + (y1 - cy) * f)
        self._render()

    def mousePressEvent(self, e):
        self._at = e.position().toPoint()
        if e.button() == Qt.RightButton:
            self._band_rect = QRect(self._at, self._at)   # 右键拖动 = 框选放大

    def mouseMoveEvent(self, e):
        at = e.position().toPoint()
        if self._band_rect is None:
            self._pan += at - self._at
        else:
            self._band_rect = QRect(self._at, at).normalized()
        self._at = at
        self.update()

    def mouseReleaseEvent(self, _):
        sx, sy = self._scale()
        if self._band_rect is not None:
            r = self._band_rect
            x0, _, _, y1 = self.view
            self.view = (x0 + r.left() / sx, x0 + r.right() / sx,
                         y1 - r.bottom() / sy, y1 - r.top() / sy)
            self._band_rect = None
        elif not self._pan.isNull():
            x0, x1, y0, y1 = self.view
            dx, dy = self._pan.x() / sx, self._pan.y() / sy
            self.view = (x0 - dx, x1 - dx, y0 + dy, y1 + dy)
            self._pan = QPoint(0, 0)
        self._render()

    def _scale(self):
        return _geom(self.view, self.width() or W, self.height() or H)

    def paintEvent(self, _):
        p = QPainter(self)
        p.drawPixmap(self._pan, self._pix)
        if self._box is None:                  # 还没画：给句提示，别是一块白板
            p.setPen(QColor(TEXT_MUTED))
            p.drawText(self.rect(), Qt.AlignCenter, "选好「画从第几次到第几次」，点「画图」")
        p.setPen(QPen(QColor(BORDER), 1))      # 点图外框，和卡片底色区分开
        p.drawRect(self.rect().adjusted(0, 0, -1, -1))
        if self._band_rect is not None:
            p.setPen(QPen(QColor(_OK), 1, Qt.DashLine))
            # 半透明蓝，别把底下的点遮住
            p.fillRect(self._band_rect, QColor(0x60, 0xa5, 0xfa, 60))


class RecLibPage(QWidget):
    """Rec SPS 库页：把每次给仪器的 SPS 存进项目库，用点图核对新旧位置对不对得上。"""

    def __init__(self, project, parent=None):
        super().__init__(parent)
        self.project = project
        self.map = RecMapView()
        v = QVBoxLayout()
        v.setContentsMargins(24, 24, 24, 24)
        v.setSpacing(12)

        box = card()
        bl = QVBoxLayout(box)
        bl.setContentsMargins(16, 16, 16, 16)
        bl.setSpacing(10)
        self.lbl_db = muted_label("")
        self.lbl_db.setWordWrap(True)
        bl.addWidget(self.lbl_db)

        self.list = QListWidget()
        self.list.setMaximumHeight(140)
        self.list.setToolTip("选中一次入库，再点「删除这次」")
        bl.addWidget(self.list)

        row = QHBoxLayout()
        row.setSpacing(8)
        row.addWidget(QLabel("画从第"))
        self.spin_from = QSpinBox()
        row.addWidget(self.spin_from)
        row.addWidget(QLabel("次到第"))
        self.spin_to = QSpinBox()
        row.addWidget(self.spin_to)
        row.addWidget(QLabel("次入库"))
        self.btn_draw = QPushButton("画图")
        self.btn_draw.setObjectName("primary")
        self.btn_draw.setToolTip("改完范围点这里才重画")
        self.btn_draw.clicked.connect(self._redraw)
        row.addWidget(self.btn_draw)
        row.addStretch(1)
        b = QPushButton("删除这次")
        b.setObjectName("danger")
        b.clicked.connect(self._on_delete)
        row.addWidget(b)
        bl.addLayout(row)

        row = QHBoxLayout()
        row.setSpacing(8)
        b = QPushButton("入 SPS 到库…")
        b.clicked.connect(self._on_import)
        row.addWidget(b)
        b = QPushButton("全图")
        b.clicked.connect(lambda: self.map.reset_view())
        row.addWidget(b)
        row.addSpacing(12)
        row.addWidget(QLabel("点大小"))
        self.spin_size = QSpinBox()
        self.spin_size.setRange(1, 20)
        self.spin_size.setSuffix(" px")
        self.spin_size.setToolTip("每个点画成多大的方块；放大后点太小就调大")
        self.spin_size.valueChanged.connect(self.map.set_point_size)
        row.addWidget(self.spin_size)
        row.addStretch(1)
        bl.addLayout(row)

        bl.addWidget(self.map)
        self.lbl_split = muted_label("")
        self.lbl_split.setTextFormat(Qt.RichText)
        bl.addWidget(self.lbl_split)
        v.addWidget(box)
        self.setLayout(v)
        self._refresh()

    def _refresh(self):
        """库里多了或少了一次入库：重建清单、范围跟到最新一次，但不自动画——等点「画图」。"""
        rows = recdb.imports(self.project)
        self.list.clear()
        for i, (imp, path, at, cnt) in enumerate(rows, 1):
            self.list.addItem("%d. %s　%s　%d 点" % (i, os.path.basename(path), at, cnt))
        self.spin_from.setRange(1, max(1, len(rows)))
        self.spin_to.setRange(1, max(1, len(rows)))
        self.spin_to.setValue(max(1, len(rows)))
        self.spin_from.setValue(min(self.spin_from.value(), self.spin_to.value()))
        self._clear(rows)

    def _clear(self, rows):
        """没点「画图」之前的状态：点图清空，只提示库里有多少次入库。"""
        if not rows:
            self.lbl_db.setText("库是空的（%s）：点「入 SPS 到库」把每次给仪器的 SPS 存进来。"
                                % recdb.db_path(self.project))
        else:
            self.lbl_db.setText("已入库 %d 次、共 %d 个炮点。选好第几次到第几次，再点「画图」。"
                                % (len(rows), sum(r[3] for r in rows)))
        self.lbl_db.setStyleSheet("color: %s; background: transparent;" % TEXT_MUTED)
        self.lbl_split.setText("")
        self.map.set_points([], [], [])

    def _redraw(self):
        """点「画图」时按「画从第几次到第几次」把选中的入库画出来。"""
        rows = recdb.imports(self.project)
        n = len(rows)
        shown = rows[self.spin_from.value() - 1:self.spin_to.value()]
        if not rows:
            self._clear(rows)
            return
        if not shown:               # 「从第 N 次」>「到第 M 次」：范围反了，别让 shown[-1] 炸
            self.lbl_db.setText("范围不对：从第 %d 次到第 %d 次（库里共 %d 次）"
                                % (self.spin_from.value(), self.spin_to.value(), n))
            self.lbl_db.setStyleSheet("color: %s; background: transparent;" % TEXT_MUTED)
            self.lbl_split.setText("")
            self.map.set_points([], [], [])
            return
        imp, path, at, cnt = shown[-1]
        self.lbl_db.setText("已入库 %d 次、共 %d 个炮点。这次画的最新一次：%s（%s，%d 个点）"
                            % (n, sum(r[3] for r in rows), os.path.basename(path), at, cnt))
        self.lbl_db.setStyleSheet("color: %s; background: transparent;" % TEXT)
        old, match, miss = split(recdb.points(self.project, [r[0] for r in shown]), imp)
        self.map.set_points(old, match, miss)
        # 图例文字和点图共用同一批颜色，改一处两边都跟着变
        self.lbl_split.setText('<span style="color:%s">■</span> 早先放过 %d　'
                               '<span style="color:%s">■</span> 这次入库、位置对得上 %d　'
                               '<span style="color:%s">■</span> 这次入库、库里没有这个位置 %d'
                               % (_hex(_OLD), len(old), _hex(_OK), len(match),
                                  _hex(_BAD), len(miss)))

    def _on_delete(self):
        rows = recdb.imports(self.project)
        i = self.list.currentRow()
        if i < 0 or i >= len(rows):
            QMessageBox.information(self, "删除入库", "先在清单里选中一次入库。")
            return
        imp, path, at, cnt = rows[i]
        ok = QMessageBox.question(self, "删除入库", "删掉第 %d 次入库？\n%s（%s，%d 个点）"
                                  % (i + 1, os.path.basename(path), at, cnt))
        if ok != QMessageBox.Yes:
            return
        recdb.delete(self.project, imp)
        self._refresh()

    def _on_import(self):
        rows = recdb.imports(self.project)
        # 从上一次入库的文件那儿开始选，多半就在同一个输出目录里
        start = os.path.dirname(rows[-1][1]) if rows else self.project.dir
        path, _ = QFileDialog.getOpenFileName(self, "选择要入库的 SPS 文件", start,
                                              "SPS 文件 (*.sps *.S *.s);;所有文件 (*)")
        if not path:
            return
        try:
            recdb.add_sps(self.project, path)
        except (ValueError, OSError) as e:
            QMessageBox.warning(self, "入 Rec 库失败", str(e))
            return
        self._refresh()