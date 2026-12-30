"""
ui_desigsps.py —— DesignSPS 页面：理论 / 预设计的观测系统参数

框照原 VB 的 `D:\\Preplan\\Preplan Parameter.txt`（`Theo SPS Deisgn.vb:61-141`）摆，
按推导顺序分卡片：间距 → 号增量 → 接收线范围 → 炮点范围 → 逐 swath。

填好参数点「生成预设计」：后台线程跑 `s90/core/designsps.py` 的 `run_design()`，
同时把表单存进 project.json 的 `designsps` 字段（照 RecSpsPage 存 `recsps` 的写法），
下次打开还在。跑之前先亮出规模并问一句，因为同名文件会被直接覆盖。

间距填的是**米**，代码用的是**号增量**（1 号 = 12.5m），所以间距卡片下面实时显示
换算结果——这是最容易填错的一步。
"""

import glob
import os
import threading
from datetime import datetime

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QComboBox, QFileDialog, QGridLayout, QHBoxLayout, QLabel, QLineEdit,
    QPlainTextEdit, QMessageBox, QPushButton, QScrollArea, QSizePolicy,
    QVBoxLayout, QWidget,
)

from s90.core.designsps import derive, run_design
from s90.ui.ui_style import (CARD_BORDER, FONT_MONO, R_CTRL, SURFACE, TEXT,
                             TEXT_MUTED, TEXT_OK, TEXT_WARN, card, card_title,
                             muted_label)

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


class _RunThread(QThread):
    """后台跑 run_design，全工区上亿行，跑在前台会把界面卡死。"""

    log = Signal(str)
    done = Signal(object)
    failed = Signal(str)

    def __init__(self, params):
        super().__init__()
        self.params = params
        self.cancelled = threading.Event()

    def run(self):
        try:
            self.done.emit(run_design(self.params, emit=self.log.emit,
                                      cancel=self.cancelled.is_set))
        except Exception as e:  # noqa: BLE001 —— 任何错误都要回报到界面
            self.failed.emit("%s: %s" % (type(e).__name__, e))


class DesignSpsPage(QWidget):
    """DesignSPS 页面。填观测系统参数，生成预设计文件。"""

    def __init__(self, project):
        super().__init__()
        self.project = project
        self._thread = None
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
        # 两列表单只需要纵向滚动；竖滚动条出现时别把右列挤出去
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        body = QWidget()
        bl = QVBoxLayout(body)
        bl.setContentsMargins(24, 16, 24, 24)
        bl.setSpacing(14)

        title = QLabel("DesignSPS 设计炮点")
        title.setFont(QFont(title.font().family(), 18, QFont.Bold))
        bl.addWidget(title)
        desc = muted_label(
            "按观测系统几何算出理论炮点 / 接收点，生成 RecSPS 页要吃的预设计文件。"
            "填完点「生成预设计」。同名文件会被直接覆盖，跑之前先亮出规模让你确认。")
        desc.setWordWrap(True)      # 不换行会把滚动区撑宽，右列被挤出窗口
        bl.addWidget(desc)

        for gtitle, items in GROUPS:
            box = card()
            gl = QVBoxLayout(box)
            gl.setContentsMargins(16, 16, 16, 16)
            gl.setSpacing(10)
            gl.addWidget(card_title(gtitle))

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

        # ---- 运行结果
        stat = card()
        sl = QVBoxLayout(stat)
        sl.setContentsMargins(16, 16, 16, 16)
        sl.setSpacing(8)
        sl.addWidget(card_title("运行结果"))
        self.result = QLabel("还没运行。")
        self.result.setWordWrap(True)
        self.result.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.result.setStyleSheet("color: %s; background: transparent;" % TEXT_MUTED)
        sl.addWidget(self.result)
        bl.addWidget(stat)

        # ---- 日志
        log_box = card()
        ll = QVBoxLayout(log_box)
        ll.setContentsMargins(16, 16, 16, 16)
        ll.setSpacing(8)
        ll.addWidget(card_title("日志"))
        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setMinimumHeight(160)
        self.log.setStyleSheet(
            "QPlainTextEdit { background: %s; border: 1px solid %s;"
            " border-radius: %s; color: %s;"
            " font-family: %s; font-size: 12px; }"
            % (SURFACE, CARD_BORDER, R_CTRL, TEXT, FONT_MONO))
        ll.addWidget(self.log)
        bl.addWidget(log_box)

        bl.addStretch(1)
        scroll.setWidget(body)
        outer.addWidget(scroll, 1)

        footer = QWidget()
        fl = QHBoxLayout(footer)
        fl.setContentsMargins(24, 12, 24, 12)
        self.btn_run = QPushButton("生成预设计")
        self.btn_run.setObjectName("primary")
        self.btn_run.clicked.connect(self._on_run)
        fl.addWidget(self.btn_run)
        self.btn_stop = QPushButton("停止")
        self.btn_stop.setEnabled(False)
        self.btn_stop.clicked.connect(self._on_stop)
        fl.addWidget(self.btn_stop)
        fl.addStretch(1)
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
        """表单当前值（含观测系统），直接喂给 derive() / run_design()。"""
        data = {k: e.text().strip() for k, e in self.edits.items()}
        data["geometry"] = self.combo.currentText()
        return data

    def _on_run(self):
        data = self.collect()
        try:
            d = derive(data)          # 先算一遍：缺参数 / 范围算不出来就在这里挡掉
        except ValueError as e:
            QMessageBox.warning(self, "参数不对", str(e))
            return

        msg = ("将生成 SW%d～SW%d 共 %d 个 swath 的预设计文件，"
               "预计炮点 %s 个、接收点 %s 个。\n保存目录：%s\n"
               % (d["FirstSwath"], d["LastSwath"], d["Swaths"],
                  format(d["totalsp"], ","), format(d["totalrp"], ","), data["out_dir"]))
        n = len(glob.glob(os.path.join(data["out_dir"], "SPS", "*.sps")))
        if n:
            msg += "该目录已有 %d 个 .sps，会被覆盖。\n" % n
        for w in d["warnings"]:
            msg += "警告：%s\n" % w
        if QMessageBox.question(self, "生成预设计", msg,
                                QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
            return

        # 记下这次填了什么，下次打开还在；存不下不算失败
        self.project.data["designsps"] = data
        try:
            self.project.save()
        except OSError:
            pass

        self._thread = _RunThread(data)
        self._thread.log.connect(self.log.appendPlainText)
        self._thread.done.connect(self._on_done)
        self._thread.failed.connect(self._on_failed)
        self._thread.finished.connect(self._on_finished)
        self._thread.start()
        self.log.appendPlainText("[%s] 开始生成预设计 SW%d～SW%d"
                                 % (datetime.now().strftime("%H:%M:%S"),
                                    d["FirstSwath"], d["LastSwath"]))
        self.result.setText("正在生成预设计……")
        self.result.setStyleSheet("color: %s; background: transparent;" % TEXT_MUTED)
        for w in self.edits.values():
            w.setReadOnly(True)
        self.combo.setEnabled(False)
        self.btn_run.setEnabled(False)
        self.btn_stop.setEnabled(True)

    def _on_done(self, result):
        tail = ("（已在 SW%d 停下）" % result["stopped_at"]) if result["stopped_at"] else ""
        self.result.setText("完成%s：SW%d～SW%d 共 %d 个 swath，炮点 %s、XPS %s 行、"
                            "接收点文件 %s 行。\n%s"
                            % (tail, result["FirstSwath"], result["LastSwath"],
                               result["Swaths"], format(result["shots"], ","),
                               format(result["xps_lines"], ","),
                               format(result["rec_lines"], ","), result["output_dir"]))
        self.result.setStyleSheet("color: %s; background: transparent;" % TEXT_OK)
        self._update_state()

    def _on_failed(self, msg):
        self.result.setText("生成预设计失败：%s" % msg)
        self.result.setStyleSheet("color: %s; background: transparent;" % TEXT_WARN)
        self.log.appendPlainText("失败：%s" % msg)
        self._update_state()

    def _on_finished(self):
        self._thread = None
        for w in list(self.edits.values()):
            w.setReadOnly(False)
        self.combo.setEnabled(True)
        self.btn_run.setEnabled(True)
        self.btn_stop.setEnabled(False)

    def _on_stop(self):
        # 线程刚好在跑的时候点「停止」，别在这里炸
        if self._thread is not None:
            self._thread.cancelled.set()

    def _update_state(self):
        busy = self._thread is not None and self._thread.isRunning()
        self.btn_run.setEnabled(not busy)
        self.btn_stop.setEnabled(busy)

    def shutdown(self):
        """页面被销毁前调用：让后台线程停下来，别在写文件写到一半时退出。"""
        t = self._thread
        if t is not None:
            t.cancelled.set()
            t.wait(3000)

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