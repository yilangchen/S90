"""
ui_desigsps.py —— DesignSPS 页面：理论 / 预设计的观测系统参数

框照原 VB 的 `D:\\Preplan\\Preplan Parameter.txt`（`Theo SPS Deisgn.vb:61-141`）摆，
按推导顺序分卡片：间距 → 号增量 → 接收线范围 → 炮点范围 → 逐 swath。

这里只做界面与保存（存进 project.json 的 `designsps` 字段，照 RecSpsPage 存 `recsps`
的写法）。推导与生成要等 `s90/core/designsps.py` 落地，再接「试算」「生成预设计」。

间距填的是**米**，代码用的是**号增量**（1 号 = 12.5m），所以间距卡片下面实时显示
换算结果——这是最容易填错的一步。
"""

import os

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QComboBox, QFileDialog, QGridLayout, QHBoxLayout, QLabel, QLineEdit,
    QMessageBox, QPushButton, QScrollArea, QSizePolicy, QVBoxLayout, QWidget,
)

from s90.ui.ui_style import TEXT_MUTED, TEXT_WARN, card, muted_label

# 原 ComboBox1 的两个选项。WAS-1 单边滚（L/H 两排），WAS-1.5 双边滚（L/M/H 三排）。
GEOMETRIES = ["WAS-1", "WAS-1.5"]
DEFAULT_GEOMETRY = "WAS-1.5"

# (卡片标题, [(key, 标签, 类型, 占位提示)])；类型 path 带「选择目录…」，combo 是下拉
GROUPS = [
    ("保存与观测系统", [
        ("out_dir", "保存目录", "path", "底下建 SPS\\ 与 Upload to DSS\\"),
        ("geometry", "观测系统", "combo", None),
        ("prefix", "文件名前缀 Linecount", "text", "DSS / SCR 文件名用，例如 NIBANB5"),
    ]),
    ("起算点（原点）", [
        ("Oline", "起算线号 Oline", "text", "= 项目参数 SWSL"),
        ("Opoint", "起算点号 Opoint", "text", "= 项目参数 SWSP"),
        ("Ox", "起算东坐标 Ox (m)", "text", "= 项目参数 SWPEasting"),
        ("Oy", "起算北坐标 Oy (m)", "text", "= 项目参数 SWPNorthing"),
    ]),
    ("间距（米）", [
        ("RLInterval", "接收线距 RL Intervel (m)", "text", "例如 125"),
        ("RPInterval", "接收点距 RP Intervel (m)", "text", "例如 25"),
        ("SLInterval", "炮线距 SL Intervel (m)", "text", "例如 25"),
        ("SPInterval", "炮点距 SP Intervel (m)", "text", "例如 100"),
    ]),
    ("排列", [
        ("Spread", "单 swath 接收线数 Spread", "text", "= 项目参数 RLSpreadinOneSW，建议取偶数"),
        ("Channel", "总道数 Active RP", "text", "= 项目参数 RLChannel，建议取 4 的倍数"),
    ]),
    ("工区范围", [
        ("FirstSwath", "起始 swath First Swath", "text", "终点 swath 自动算，不用填"),
        ("Xmin", "东最小 Full Xmin (m)", "text", "满覆盖矩形西边界"),
        ("Xmax", "东最大 Full Xmax (m)", "text", "满覆盖矩形东边界"),
        ("Ymin", "北最小 Full Ymin (m)", "text", "满覆盖矩形南边界"),
        ("Ymax", "北最大 Full Ymax (m)", "text", "满覆盖矩形北边界"),
        ("SOx", "炮点起算东坐标 SOx (m)", "text", "留空则沿用 Ox"),
        ("SOpoint", "炮点起算点号 SOpoint", "text", "留空则沿用 Opoint"),
    ]),
    ("测量原点（可选，只进汇总表的 Survey Origin 一行）", [
        ("BOline", "BO 线号", "text", "可留空"),
        ("BOpoint", "BO 点号", "text", "可留空"),
        ("BOx", "BO 东坐标 (m)", "text", "可留空"),
        ("BOy", "BO 北坐标 (m)", "text", "可留空"),
    ]),
]

# 间距卡片下面要显示换算的那四个（(显示名, key)）
DISTANCE_KEYS = [("接收线距", "RLInterval"), ("接收点距", "RPInterval"),
                 ("炮线距", "SLInterval"), ("炮点距", "SPInterval")]


def increce_line(name, text):
    """米 → 号增量。返回 (显示文字, 是否需要警告)。

    VB 里这四个变量声明成 Integer（`Theo SPS Deisgn.vb:52`），除不尽 12.5 会被
    悄悄四舍五入（101m → 8.08 → 8），所以非整数倍时要亮出来，别让用户以为算准了。
    """
    t = text.strip()
    if not t:
        return None, False
    try:
        m = float(t)
    except ValueError:
        return "%s %r 不是数字" % (name, t), True
    q = m / 12.5
    n = int(q + 0.5) if q >= 0 else -int(-q + 0.5)
    if abs(q - n) < 1e-9:
        return "%s %g m → 号增量 %d" % (name, m, n), False
    return "%s %g m → 号增量 %d（不是 12.5 的整数倍）" % (name, m, n), True


class DesignSpsPage(QWidget):
    """DesignSPS 页面。填观测系统参数，存进项目。"""

    def __init__(self, project):
        super().__init__()
        self.project = project
        self.edits = {}           # key -> QLineEdit
        self.combo = None         # 观测系统下拉
        self._build()
        self._load_from_project()
        self._refresh_increces()

    # ------------------------------------------------------------------ 构建
    def _build(self):
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        body = QWidget()
        bl = QVBoxLayout(body)
        bl.setContentsMargins(28, 18, 28, 24)
        bl.setSpacing(14)

        title = QLabel("DesignSPS 设计炮点")
        title.setFont(QFont(title.font().family(), 18, QFont.Bold))
        bl.addWidget(title)
        bl.addWidget(muted_label(
            "按观测系统几何算出理论炮点 / 接收点，生成 RecSPS 页要吃的预设计文件。"
            "填完点「保存参数」；「试算」与「生成预设计」等 s90/core/designsps.py 落地后接入。"))

        for gtitle, items in GROUPS:
            box = card()
            gl = QVBoxLayout(box)
            gl.setContentsMargins(18, 14, 18, 14)
            gl.setSpacing(10)
            gl.addWidget(QLabel(gtitle))

            # 保存目录单独一行（后面要跟「选择目录…」按钮），不进下面的两列 grid——
            # 跨列的格子会把 grid 的列宽撑坏。其余两列排，标签在输入框上面：
            # 放左边的话长标签会把输入框挤窄。
            for key, label, kind, hint in [it for it in items if it[2] == "path"]:
                wrow = QHBoxLayout()
                wrow.setContentsMargins(0, 0, 0, 0)
                lbl = QLabel(label)
                lbl.setFixedWidth(120)
                wrow.addWidget(lbl)
                edit = QLineEdit()
                edit.setPlaceholderText(hint or "")
                edit.textChanged.connect(self._refresh_increces)
                self.edits[key] = edit
                wrow.addWidget(edit, 1)
                b = QPushButton("选择目录…")
                b.clicked.connect(lambda _=False, e=edit: self._pick_dir(e))
                wrow.addWidget(b)
                gl.addLayout(wrow)

            cells = [it for it in items if it[2] != "path"]
            if cells:
                grid = QGridLayout()
                grid.setHorizontalSpacing(18)
                grid.setVerticalSpacing(12)
                row = col = 0
                for key, label, kind, hint in cells:
                    cell = QWidget()
                    cl = QVBoxLayout(cell)
                    cl.setContentsMargins(0, 0, 0, 0)
                    cl.setSpacing(4)
                    lbl = QLabel(label)
                    lbl.setTextInteractionFlags(Qt.TextSelectableByMouse)
                    cl.addWidget(lbl)
                    # 格子容器要 Expanding：QComboBox 横向不拉伸，不设的话 grid
                    # 会把左列压窄、右列吃掉剩余空间（下拉框那张最明显）。
                    cell.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
                    edit = QLineEdit()
                    edit.setPlaceholderText(hint or "")
                    edit.textChanged.connect(self._refresh_increces)
                    self.edits[key] = edit
                    if kind == "combo":
                        self.combo = QComboBox()
                        self.combo.addItems(GEOMETRIES)
                        self.combo.setCurrentIndex(GEOMETRIES.index(DEFAULT_GEOMETRY))
                        self.combo.setToolTip("WAS-1 单边滚（L/H 两排炮）；WAS-1.5 双边滚（L/M/H 三排炮）")
                        self.combo.setMaximumWidth(200)   # 只有两个选项，不用占满整格
                        cl.addWidget(self.combo)
                    else:
                        cl.addWidget(edit)
                    grid.addWidget(cell, row, col)
                    col += 1
                    if col == 2:
                        col, row = 0, row + 1
                gl.addLayout(grid)

            if gtitle == "间距（米）":
                self.lbl_increce = muted_label("")
                self.lbl_increce.setWordWrap(True)
                gl.addWidget(self.lbl_increce)
            bl.addWidget(box)

        bl.addStretch(1)
        scroll.setWidget(body)
        outer.addWidget(scroll, 1)

        footer = QWidget()
        fl = QHBoxLayout(footer)
        fl.setContentsMargins(28, 10, 28, 10)
        fl.addStretch(1)
        self.btn_save = QPushButton("保存参数")
        self.btn_save.setObjectName("primary")
        self.btn_save.clicked.connect(self._on_save)
        fl.addWidget(self.btn_save)
        outer.addWidget(footer)

    # ------------------------------------------------------------------ 数据
    def _load_from_project(self):
        """恢复项目里保存的上次输入。"""
        saved = self.project.data.get("designsps") or {}
        for key, edit in self.edits.items():
            edit.setText(str(saved.get(key, "") or ""))
        g = saved.get("geometry")
        if g in GEOMETRIES:
            self.combo.setCurrentIndex(GEOMETRIES.index(g))

    def collect(self):
        """表单当前值（含观测系统），供保存与将来的 derive() 用。"""
        data = {k: e.text().strip() for k, e in self.edits.items()}
        data["geometry"] = self.combo.currentText()
        return data

    def _on_save(self):
        self.project.data["designsps"] = self.collect()
        try:
            self.project.save()
        except OSError as e:
            QMessageBox.warning(self, "保存失败", str(e))

    def _pick_dir(self, edit):
        start = os.path.dirname(edit.text().strip()) or os.getcwd()
        path = QFileDialog.getExistingDirectory(self, "选择保存目录", start)
        if path:
            edit.setText(path)

    # ------------------------------------------------------------------ 换算提示
    def _refresh_increces(self, *_):
        parts = []
        bad = False
        for name, key in DISTANCE_KEYS:
            s, warn = increce_line(name, self.edits[key].text())
            if s is None:
                continue
            parts.append(s)
            bad = bad or warn
        self.lbl_increce.setText(
            "　·　".join(parts) if parts
            else "1 号 = 12.5m，填完间距这里显示换算出的号增量")
        self.lbl_increce.setStyleSheet(
            "color: %s; background: transparent;" % (TEXT_WARN if bad else TEXT_MUTED))