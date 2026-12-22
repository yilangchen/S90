"""
ui_recsps.py —— RecSPS 页面：选 SPS/RPS → 线束范围 → 检查 SPS → 产生 SPS → 修改 XPS

流程（严格按顺序）：
  1. 选择实测炮点 .sps、实测接收点 .rps 文件，填写线束范围（起止 swath）
  2. 「检查 SPS」：只要选了实测 SPS / RPS 就能跑，检查实测炮点数据本身
     （重复、不在网格上、超出边界、点距过密、非设计点号、infill 落在设计点、
     偏移交叉），结果写到 <sps 所在目录>/CheckSPS_Allresult/
  3. 检查通过后「产生 SPS」才可用：在后台线程运行 run_preplan()，输出到
     <sps 所在目录>/SW<first>-SW<last>/
  4. 「修改 XPS」：显示 run_preplan 已生成的合并文件
     <输出目录>/combine sps/sw<first>-<last> to recorder.xps
"""

import os
import re
from datetime import datetime

from PySide6.QtCore import Qt, QEvent, QThread, Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QDialog, QFileDialog, QGridLayout, QHBoxLayout, QLabel, QLineEdit,
    QPlainTextEdit, QPushButton, QScrollArea, QVBoxLayout, QWidget,
)

from s90.core.preplan import run_preplan
from s90.core.sps_check import CHECK_ITEMS, check_sps
from s90.data import recdb
from s90.ui.ui_recmap import RecMapDialog
from s90.ui.ui_style import CARD_BORDER, TEXT_MUTED, card, muted_label

STEPS = ["检查 SPS", "产生 SPS", "修改 XPS"]


def parse_swath_range(first_text, last_text):
    """解析线束范围；返回 (first, last) 或抛出 ValueError（带中文说明）。"""
    codes = []
    for label, text in (("起始 swath", first_text), ("结束 swath", last_text)):
        t = text.strip().upper()
        if not t:
            raise ValueError("请填写%s" % label)
        t = re.sub(r"^SW", "", t)          # 允许用户输入 SW5000 写法
        if not t.isdigit():
            raise ValueError("%s 必须是正整数：%r" % (label, text.strip()))
        codes.append(int(t))
    first, last = codes
    if first < 1:
        raise ValueError("起始 swath 必须大于 0")
    if last < first:
        raise ValueError("结束 swath（%d）不能小于起始 swath（%d）" % (last, first))
    return first, last


class _RunThread(QThread):
    """后台执行 run_preplan，避免阻塞界面。"""

    log = Signal(str)
    done = Signal(object)          # run_preplan 的返回 dict
    failed = Signal(str)

    def __init__(self, first, last, sps_file, rps_file, params):
        super().__init__()
        self.first = first
        self.last = last
        self.sps_file = sps_file
        self.rps_file = rps_file
        self.params = params

    def run(self):
        try:
            result = run_preplan(
                self.first, self.last, self.sps_file, self.rps_file,
                params=self.params,
                emit=self.log.emit,
            )
            self.done.emit(result)
        except Exception as e:  # noqa: BLE001 —— 任何错误都要回报到界面
            self.failed.emit("%s: %s" % (type(e).__name__, e))


class RecSpsPage(QWidget):
    """RecSPS 页面。"""

    def __init__(self, project):
        super().__init__()
        self.project = project
        self._thread = None
        self._out_dir = None           # 上次「产生 SPS」的输出目录
        self._checked_key = None       # 上次检查通过时的输入快照
        self._build()
        self._load_from_project()
        self._update_state()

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

        title = QLabel("RecSPS 生产 SPS")
        title.setFont(QFont(title.font().family(), 18, QFont.Bold))
        bl.addWidget(title)
        bl.addWidget(muted_label("选择 SPS / RPS 与线束范围，依次完成：检查 SPS → 产生 SPS → 修改 XPS。"))

        # ---- 输入卡片
        box = card()
        cl = QVBoxLayout(box)
        cl.setContentsMargins(18, 14, 18, 14)
        cl.setSpacing(10)
        cl.addWidget(QLabel("输入文件与线束范围"))

        row = QHBoxLayout()
        lbl = QLabel("实测炮点 SPS 文件")
        lbl.setFixedWidth(150)
        row.addWidget(lbl)
        self.edit_sps = QLineEdit()
        self.edit_sps.setPlaceholderText("选择 MESA 实测炮点文件（.sps / .S）")
        self.edit_sps.textChanged.connect(self._invalidate)
        row.addWidget(self.edit_sps, 1)
        b = QPushButton("选择…")
        b.clicked.connect(lambda: self._pick_file(self.edit_sps, "选择实测炮点 SPS 文件",
                                                  "SPS 文件 (*.sps *.S *.s);;所有文件 (*)"))
        row.addWidget(b)
        cl.addLayout(row)

        row = QHBoxLayout()
        lbl = QLabel("实测接收点 RPS 文件")
        lbl.setFixedWidth(150)
        row.addWidget(lbl)
        self.edit_rps = QLineEdit()
        self.edit_rps.setPlaceholderText("选择 MESA 实测接收点文件（.rps / .R）")
        self.edit_rps.textChanged.connect(self._invalidate)
        row.addWidget(self.edit_rps, 1)
        b = QPushButton("选择…")
        b.clicked.connect(lambda: self._pick_file(self.edit_rps, "选择实测接收点 RPS 文件",
                                                  "RPS 文件 (*.rps *.R *.r);;所有文件 (*)"))
        row.addWidget(b)
        cl.addLayout(row)

        row = QHBoxLayout()
        lbl = QLabel("线束范围（swath）")
        lbl.setFixedWidth(150)
        row.addWidget(lbl)
        self.edit_first = QLineEdit()
        self.edit_first.setPlaceholderText("起始 swath，例如 5000")
        self.edit_first.setMaximumWidth(180)
        self.edit_first.textChanged.connect(self._invalidate)
        row.addWidget(self.edit_first)
        row.addWidget(QLabel("～"))
        self.edit_last = QLineEdit()
        self.edit_last.setPlaceholderText("结束 swath，例如 5019")
        self.edit_last.setMaximumWidth(180)
        self.edit_last.textChanged.connect(self._invalidate)
        row.addWidget(self.edit_last)
        row.addStretch(1)
        cl.addLayout(row)

        # 预设计目录提示（在参数设置里改）
        self.lbl_design = muted_label("")
        self.lbl_design.setWordWrap(True)
        cl.addWidget(self.lbl_design)

        ol = QHBoxLayout()
        ol.addWidget(muted_label("输出目录"))
        self.lbl_out = QLabel("—")
        self.lbl_out.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.lbl_out.setWordWrap(True)
        ol.addWidget(self.lbl_out, 1)
        cl.addLayout(ol)

        bl.addWidget(box)

        # ---- 操作按钮行
        brow = QHBoxLayout()
        brow.setSpacing(8)
        self.btn_check = QPushButton(STEPS[0])
        self.btn_check.clicked.connect(self._on_check)
        brow.addWidget(self.btn_check)
        brow.addWidget(muted_label("→"))
        self.btn_generate = QPushButton(STEPS[1])
        self.btn_generate.setObjectName("primary")
        self.btn_generate.clicked.connect(self._on_generate)
        brow.addWidget(self.btn_generate)
        brow.addWidget(muted_label("→"))
        self.btn_xps = QPushButton(STEPS[2])
        self.btn_xps.clicked.connect(self._on_modify_xps)
        brow.addWidget(self.btn_xps)
        brow.addStretch(1)
        bl.addLayout(brow)

        # ---- 检查结果小卡片（点「检查 SPS」后自动填入各项计数）
        chk_box = card()
        cl2 = QVBoxLayout(chk_box)
        cl2.setContentsMargins(18, 14, 18, 14)
        cl2.setSpacing(10)
        cl2.addWidget(QLabel("检查结果"))
        self.lbl_chk_total = muted_label("尚未检查。")
        cl2.addWidget(self.lbl_chk_total)
        grid = QGridLayout()
        grid.setSpacing(8)
        self._chk_spans, self._chk_report, self._chk_dir = {}, [], ""
        self.chk_cards = {}
        for i, (key, label) in enumerate(CHECK_ITEMS):
            cell = card()
            cell.setProperty("chk_key", key)      # eventFilter 靠这个认出是哪一项
            cell.installEventFilter(self)
            cv = QVBoxLayout(cell)
            cv.setContentsMargins(10, 8, 10, 8)
            cv.setSpacing(2)
            t = QLabel(label)
            t.setStyleSheet("background: transparent; color: %s;" % TEXT_MUTED)
            cv.addWidget(t)
            n = QLabel("—")
            n.setStyleSheet("background: transparent; font-size: 16px; font-weight: 600;")
            cv.addWidget(n)
            self.chk_cards[key] = (t, n)
            grid.addWidget(cell, i // 4, i % 4)
        cl2.addLayout(grid)
        bl.addWidget(chk_box)

        # ---- Rec SPS 库：每次给仪器的 SPS 存一份，用点图核对新旧位置
        db_box = card()
        dl = QVBoxLayout(db_box)
        dl.setContentsMargins(18, 14, 18, 14)
        dl.setSpacing(10)
        dl.addWidget(QLabel("Rec SPS 库"))
        self.lbl_db = muted_label("")
        self.lbl_db.setWordWrap(True)
        dl.addWidget(self.lbl_db)
        drow = QHBoxLayout()
        drow.setSpacing(8)
        b = QPushButton("入 Rec 库…")
        b.clicked.connect(self._on_import_db)
        drow.addWidget(b)
        b = QPushButton("看 Rec 点图")
        b.clicked.connect(self._on_show_db)
        drow.addWidget(b)
        drow.addStretch(1)
        dl.addLayout(drow)
        bl.addWidget(db_box)

        # ---- 运行结果：检查 / 产生 SPS 的状态都显示在这里
        stat_box = card()
        sl = QVBoxLayout(stat_box)
        sl.setContentsMargins(18, 14, 18, 14)
        sl.setSpacing(8)
        sl.addWidget(QLabel("运行结果"))
        self.grid = QLabel("尚未运行「产生 SPS」。")
        self.grid.setWordWrap(True)
        self.grid.setStyleSheet("background: transparent; color: #8b93a1;")
        sl.addWidget(self.grid)
        bl.addWidget(stat_box)

        # ---- 日志
        log_box = card()
        ll = QVBoxLayout(log_box)
        ll.setContentsMargins(18, 14, 18, 14)
        ll.setSpacing(8)
        ll.addWidget(QLabel("日志"))
        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setMinimumHeight(160)
        self.log.setStyleSheet(
            "QPlainTextEdit { background: #15181d; border: 1px solid %s; border-radius: 6px;"
            " color: #d1d5db; font-family: Menlo, Consolas, monospace; font-size: 12px; }" % CARD_BORDER)
        ll.addWidget(self.log)
        bl.addWidget(log_box)

        bl.addStretch(1)
        scroll.setWidget(body)
        outer.addWidget(scroll)

    # ------------------------------------------------------------------ 输入
    def _pick_file(self, edit, title, file_filter):
        start = os.path.dirname(edit.text().strip()) or os.getcwd()
        path, _ = QFileDialog.getOpenFileName(self, title, start, file_filter)
        if path:
            edit.setText(path)

    def _load_from_project(self):
        """恢复项目里保存的上次输入。"""
        saved = self.project.data.get("recsps") or {}
        self.edit_sps.setText(saved.get("sps_file", ""))
        self.edit_rps.setText(saved.get("rps_file", ""))
        self.edit_first.setText(str(saved.get("first_swath", "")))
        self.edit_last.setText(str(saved.get("last_swath", "")))
        self._update_paths()
        self._refresh_db()

    def _save_to_project(self, first, last):
        self.project.data["recsps"] = {
            "sps_file": self.edit_sps.text().strip(),
            "rps_file": self.edit_rps.text().strip(),
            "first_swath": first,
            "last_swath": last,
        }
        try:
            self.project.save()
        except OSError:
            pass

    def _update_paths(self):
        params = self.project.param or {}
        design = params.get("Path", "")
        self.lbl_design.setText("预设计目录（参数 Path）：%s" % (design or "未设置"))
        sps = self.edit_sps.text().strip()
        if sps:
            out = os.path.join(os.path.dirname(sps), "SW%s-SW%s" % (
                self.edit_first.text().strip() or "?",
                self.edit_last.text().strip() or "?"))
            self.lbl_out.setText(out)
            self.lbl_out.setStyleSheet("color: #e6e8eb; background: transparent;")
        else:
            self.lbl_out.setText("先选择实测炮点 SPS 文件，输出到其所在目录")
            self.lbl_out.setStyleSheet("color: #8b93a1; background: transparent;")

    def _invalidate(self, *_):
        """输入改动后作废检查结果与后续按钮（运行中不改，避免线程引用被清）。"""
        if self._thread is not None:
            return
        self._checked_key = None
        self._out_dir = None
        self._show_chk_cards(None)
        self.grid.setText("尚未运行「产生 SPS」。")
        self.grid.setStyleSheet("background: transparent; color: #8b93a1;")
        self._update_paths()
        self._update_state()

    def _pick_paths(self):
        """校验两个实测文件路径，返回 (sps, rps) 或 None（并显示错误）。"""
        sps = self.edit_sps.text().strip()
        rps = self.edit_rps.text().strip()
        errs = []
        if not sps:
            errs.append("请选择实测炮点 SPS 文件")
        elif not os.path.isfile(sps):
            errs.append("实测炮点 SPS 文件不存在：%s" % sps)
        if not rps:
            errs.append("请选择实测接收点 RPS 文件")
        elif not os.path.isfile(rps):
            errs.append("实测接收点 RPS 文件不存在：%s" % rps)
        if errs:
            self._show_check("\n".join(errs), False)
            return None
        return sps, rps

    def _check_inputs(self):
        """校验「产生 SPS」的输入，返回 (first, last, params) 或 None（并显示错误）。"""
        if self._pick_paths() is None:
            return None
        try:
            first, last = parse_swath_range(self.edit_first.text(), self.edit_last.text())
        except ValueError as e:
            self._show_check(str(e), False)
            return None
        params = dict(self.project.param or {})
        if not params.get("Path"):
            self._show_check("参数里缺少预设计目录 Path，请先在「参数设置」中填写。", False)
            return None
        return first, last, params

    def _show_chk_cards(self, result=None):
        """把检查结果同步到小卡片；result 为 None 时清空。"""
        self._chk_spans, self._chk_report, self._chk_dir = {}, [], ""
        if result is not None:
            self._chk_spans = result.get("spans", {})
            self._chk_dir = result["output_dir"]
            try:
                with open(result["result_file"], encoding="utf-8") as f:
                    self._chk_report = f.read().splitlines()   # 点开小卡片时按 spans 切片
            except OSError:
                pass
        self.lbl_chk_total.setText(
            "尚未检查。" if result is None else
            "共 %d 条炮点：原始 %d、偏移≤MaxOffset/2 %d、偏移>100m %d、infill %d、偏移>2 salvo %d"
            % (result["total"], result["original"], result["offset_half"],
               result["offset_far"], result["infill"], result["over2"]))
        self.lbl_chk_total.setStyleSheet("color: %s; background: transparent;"
                                         % (TEXT_MUTED if result is None else "#e6e8eb"))
        for key, (_, num) in self.chk_cards.items():
            n = "—" if result is None else str(result["counts"].get(key, 0))
            bad = result is not None and result["counts"].get(key, 0)
            num.setText(n)
            num.setStyleSheet("background: transparent; font-size: 16px; font-weight: 600; color: %s;"
                              % ("#f87171" if bad else "#e6e8eb"))

    def eventFilter(self, obj, ev):
        """检查结果小卡片可点：点开显示这一项挑出的炮点。"""
        if ev.type() == QEvent.MouseButtonRelease and obj.property("chk_key"):
            self._show_items(obj.property("chk_key"))
            return True
        return super().eventFilter(obj, ev)

    def _show_items(self, key):
        """弹出这一项挑出的炮点（取自 result.txt 的对应段落）。"""
        if not self._chk_report:
            self._show_check("尚未检查，没有可显示的记录。", False)
            return
        lo, hi = self._chk_spans.get(key, (0, 0))
        # shortcut: 真实数据可达数十万条，只渲染前 500 行；要看全部请打开 result.txt
        rows = self._chk_report[lo:hi][:500]
        note = "共 %d 行" % (hi - lo)
        if hi - lo > 500:
            note += "（只显示前 500 行，完整内容见 %s）" % self._chk_dir
        dlg = QDialog(self)
        dlg.setWindowTitle("检查明细 — %s" % dict(CHECK_ITEMS)[key])
        dlg.resize(780, 500)
        v = QVBoxLayout(dlg)
        v.addWidget(QLabel(note + "。"))
        txt = QPlainTextEdit()
        txt.setReadOnly(True)
        txt.setPlainText("\n".join(rows))
        v.addWidget(txt)
        dlg.exec()

    def _show_check(self, text, ok):
        self.grid.setText(text)
        color = "#34d399" if ok else "#f87171"
        self.grid.setStyleSheet("color: %s; background: transparent;" % color)

    # ------------------------------------------------------------------ 状态
    def _input_key(self):
        return (self.edit_sps.text().strip(), self.edit_rps.text().strip(),
                self.edit_first.text().strip(), self.edit_last.text().strip())

    def _update_state(self):
        busy = self._thread is not None and self._thread.isRunning()
        checked = self._checked_key is not None and self._checked_key == self._input_key()
        self.btn_check.setEnabled(not busy)
        self.btn_generate.setEnabled(not busy and checked)
        self.btn_xps.setEnabled(not busy and self._out_dir is not None)

    # ------------------------------------------------------------------ 步骤 1：检查
    def _on_check(self):
        """检查实测 SPS（原版 Button2_Click）：只要选了 SPS / RPS 就能跑，不需要线束范围。"""
        picked = self._pick_paths()
        if picked is None:
            return
        sps, _ = picked
        try:
            r = check_sps(sps, dict(self.project.param or {}))
        except (ValueError, OSError) as e:
            self._show_chk_cards(None)
            self._show_check("检查失败：%s" % e, False)
            return
        self._show_chk_cards(r)
        self._show_check("检查完成：共 %d 条炮点 —— 原始 %d、偏移≤MaxOffset/2 %d、"
                         "偏移>100m %d、infill %d、偏移>2 salvo %d。\n报告目录：%s"
                         % (r["total"], r["original"], r["offset_half"],
                            r["offset_far"], r["infill"], r["over2"], r["output_dir"]), True)
        self._checked_key = self._input_key()
        self._save_to_project(self.edit_first.text().strip(), self.edit_last.text().strip())
        self._update_state()

    # ------------------------------------------------------------------ 步骤 2：产生 SPS
    def _on_generate(self):
        if self._checked_key != self._input_key():
            return
        r = self._check_inputs()
        if r is None:
            return
        first, last, params = r
        sps = self.edit_sps.text().strip()
        rps = self.edit_rps.text().strip()

        self._out_dir = None
        self._block_inputs(True)
        self._show_check("正在运行「产生 SPS」……", True)
        self.btn_check.setText("运行中…")
        self.log.appendPlainText("[%s] 开始处理 SW%d～SW%d" % (
            datetime.now().strftime("%H:%M:%S"), first, last))

        self._thread = _RunThread(first, last, sps, rps, params)
        self._thread.log.connect(self._on_run_log)
        self._thread.done.connect(self._on_run_done)
        self._thread.failed.connect(self._on_run_failed)
        self._thread.finished.connect(self._on_thread_finished)
        self._thread.start()
        self._update_state()

    def _on_run_log(self, line):
        self.log.appendPlainText(line)

    def _on_run_done(self, result):
        out = self._out_dir = result.get("output_dir", "")
        self.grid.setText(
            "「产生 SPS」完成，下一步：点击「修改 XPS」。\n"
            "输出目录：%s\n"
            "理论点数（total_pre）：%d\n"
            "正点（total_VPs）：%d    偏移：%d（≤1 salvo %d ／ ≤2 salvo %d）\n"
            "infill：%d    skip：%d"
            % (out, result.get("total_pre", 0), result.get("total_VPs", 0),
               result.get("total_Offset", 0), result.get("total_one_salvo", 0),
               result.get("total_two_salvo", 0), result.get("total_Infill", 0),
               result.get("total_Skip", 0)))
        self.grid.setStyleSheet("color: #34d399; background: transparent;")
        self.log.appendPlainText("完成：%s" % out)
        self._update_state()

    def _on_run_failed(self, msg):
        self._show_check("「产生 SPS」失败：%s" % msg, False)
        self.log.appendPlainText("失败：%s" % msg)
        self._update_state()

    def _on_thread_finished(self):
        self.btn_check.setText(STEPS[0])
        self._thread = None
        self._block_inputs(False)
        self._update_state()

    def _block_inputs(self, block):
        for w in (self.edit_sps, self.edit_rps, self.edit_first, self.edit_last):
            w.setReadOnly(block)

    # ------------------------------------------------------------------ 步骤 3：修改 XPS
    def _on_modify_xps(self):
        if not self._out_dir:
            return
        r = self._check_inputs()
        if r is None:
            return
        first, last, _params = r
        target = os.path.join(self._out_dir, "combine sps",
                              "sw%d-%d to recorder.xps" % (first, last))
        if not os.path.isfile(target):
            self._show_check("「修改 XPS」失败：找不到 %s" % target, False)
            return
        with open(target, "r", encoding="latin-1", newline="") as f:
            n = sum(1 for line in f if line.startswith("X"))
        self._show_check("「修改 XPS」完成：已合并 %d 个 swath 的 X 记录（共 %d 行）。\n%s"
                         % (last - first + 1, n, target), True)
        self.log.appendPlainText("XPS 合并完成：%s（%d 个 swath，%d 行）"
                                 % (target, last - first + 1, n))

    # ------------------------------------------------------------------ Rec SPS 库
    def _refresh_db(self):
        """刷新库状态那一行字。"""
        rows = recdb.imports(self.project)
        if not rows:
            self.lbl_db.setText("库是空的（%s）：点「入 Rec 库」把每次给仪器的 SPS 存进来。"
                                % os.path.join(self.project.dir, recdb.DB_NAME))
            self.lbl_db.setStyleSheet("color: %s; background: transparent;" % TEXT_MUTED)
            return
        imp, path, at, n = rows[-1]
        self.lbl_db.setText("已入库 %d 次、共 %d 个炮点。最近一次：%s（%s，%d 个点）"
                            % (len(rows), sum(r[3] for r in rows), os.path.basename(path), at, n))
        self.lbl_db.setStyleSheet("color: #e6e8eb; background: transparent;")

    def _on_import_db(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "选择要入库的 SPS 文件",
            os.path.dirname(self.edit_sps.text().strip()) or os.getcwd(),
            "SPS 文件 (*.sps *.S *.s);;所有文件 (*)")
        if not path:
            return
        try:
            imp, n = recdb.add_sps(self.project, path)
        except (ValueError, OSError) as e:
            self._show_check("入 Rec 库失败：%s" % e, False)
            return
        self._refresh_db()
        self._show_check("入 Rec 库完成：第 %d 次入库，%d 个炮点。\n文件：%s\n库里：%s"
                         % (imp, n, path, recdb.db_path(self.project)), True)
        self.log.appendPlainText("入 Rec 库：%s（%d 个炮点）" % (path, n))

    def _on_show_db(self):
        rows = recdb.imports(self.project)
        if not rows:
            self._show_check("Rec 库还是空的，先点「入 Rec 库」。", False)
            return
        last = rows[-1][0]
        pts = recdb.points(self.project)
        new = [(x, y) for imp, x, y in pts if imp == last]
        old = [(x, y) for imp, x, y in pts if imp != last]
        self.log.appendPlainText("Rec 点图：黄 %d 个（早先放过）、蓝 %d 个（最近一次）"
                                 % (len(old), len(new)))
        RecMapDialog(self, old, new,
                     "蓝的是最近一次入库：%s（%s）" % (os.path.basename(rows[-1][1]), rows[-1][2])).exec()

    # ------------------------------------------------------------------ 生命周期
    def shutdown(self):
        """页面被销毁前调用：等待后台线程结束。"""
        t = self._thread
        if t is not None:
            t.requestInterruption()
            t.wait(3000)
