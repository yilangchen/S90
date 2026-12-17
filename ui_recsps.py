"""
ui_recsps.py —— RecSPS 页面：选 SPS/RPS → 线束范围 → 检查 SPS → 产生 SPS → 修改 XPS

流程（严格按顺序）：
  1. 选择实测炮点 .sps、实测接收点 .rps 文件，填写线束范围（起止 swath）
  2. 「检查 SPS」：校验参数与输入文件、检查各 swath 的预设计文件是否齐全
  3. 检查通过后「产生 SPS」才可用：在后台线程运行 run_preplan()，输出到
     <sps 所在目录>/SW<first>-SW<last>/
  4. 「修改 XPS」：把各 swath 的 rec/<swN>_sps_for_recorder/sw<sw> to recorder.xps
     合并成 <输出目录>/combine sps/sw<first>-<last> to recorder.xps
"""

import os
import re
from datetime import datetime

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QFileDialog, QFrame, QHBoxLayout, QLabel, QLineEdit, QMessageBox,
    QPlainTextEdit, QPushButton, QScrollArea, QVBoxLayout, QWidget,
)

from preplan import run_preplan
from ui_style import CARD_BORDER, muted_label

STEPS = ["检查 SPS", "产生 SPS", "修改 XPS"]


def _card():
    f = QFrame()
    f.setObjectName("card")
    return f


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


def design_files_missing(design_dir, first, last):
    """返回预设计目录里缺失的 <swath>.sps/.xps 文件名列表（最多列出前几个）。"""
    missing = []
    if not design_dir or not os.path.isdir(design_dir):
        return ["目录不存在：%s" % (design_dir or "（未设置 Path）")]
    for sw in range(first, last + 1):
        for ext in (".sps", ".xps"):
            name = "%d%s" % (sw, ext)
            if not os.path.isfile(os.path.join(design_dir, name)):
                missing.append(name)
    return missing


def merge_xps(out_root, first, last):
    """合并各 swath 的 recorder xps 到 combine sps/sw<first>-<last> to recorder.xps。

    返回合并后的文件路径与各 swath 的 X 行数 {swath: count}。
    """
    target_dir = os.path.join(out_root, "combine sps")
    os.makedirs(target_dir, exist_ok=True)
    target = os.path.join(target_dir, "sw%d-%d to recorder.xps" % (first, last))
    counts = {}
    with open(target, "w", encoding="latin-1", newline="") as out:
        for sw in range(first, last + 1):
            src = os.path.join(out_root, "rec", "sw%d_sps_for_recorder" % sw,
                               "sw%d to recorder.xps" % sw)
            if not os.path.isfile(src):
                raise FileNotFoundError("缺少 sw%d 的 XPS 文件：%s" % (sw, src))
            n = 0
            with open(src, "r", encoding="latin-1", newline="") as f:
                for line in f:
                    if line.startswith("X"):
                        out.write(line)
                        n += 1
            counts[sw] = n
    return target, counts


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
                emit=lambda line: self.log.emit(line),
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
        self._last_result = None       # 上次「产生 SPS」的返回 dict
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

        title = QLabel("RecSPS 仪器接收")
        title.setFont(QFont(title.font().family(), 18, QFont.Bold))
        bl.addWidget(title)
        bl.addWidget(muted_label("选择 SPS / RPS 与线束范围，依次完成：检查 SPS → 产生 SPS → 修改 XPS。"))

        # ---- 输入卡片
        card = _card()
        cl = QVBoxLayout(card)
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

        bl.addWidget(card)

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

        # ---- 检查结果
        self.lbl_check = QLabel("")
        self.lbl_check.setWordWrap(True)
        bl.addWidget(self.lbl_check)

        # ---- 统计结果
        stat_card = _card()
        sl = QVBoxLayout(stat_card)
        sl.setContentsMargins(18, 14, 18, 14)
        sl.setSpacing(8)
        sl.addWidget(QLabel("运行结果"))
        self.grid = QLabel("尚未运行「产生 SPS」。")
        self.grid.setStyleSheet("background: transparent; color: #8b93a1;")
        sl.addWidget(self.grid)
        bl.addWidget(stat_card)

        # ---- 日志
        log_card = _card()
        ll = QVBoxLayout(log_card)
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
        bl.addWidget(log_card)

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
        self._last_result = None
        self.lbl_check.setText("")
        self.lbl_check.setStyleSheet("")
        self.grid.setText("尚未运行「产生 SPS」。")
        self.grid.setStyleSheet("background: transparent; color: #8b93a1;")
        self._update_paths()
        self._update_state()

    def _params_for_run(self):
        """本次运行用到的参数：当前项目参数（若已编辑未保存则用文本框里的值）。"""
        p = self.project.param or {}
        params = dict(p)
        # Path（预设计目录）是运行必需的
        if not params.get("Path"):
            return None, "参数里缺少预设计目录 Path，请先在「参数设置」中填写。"
        return params, None

    def _check_inputs(self):
        """校验输入，返回 (first, last) 或 None（并显示错误）。"""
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
        first = last = None
        if not errs:
            try:
                first, last = parse_swath_range(self.edit_first.text(), self.edit_last.text())
            except ValueError as e:
                errs.append(str(e))
        params, perr = self._params_for_run()
        if perr:
            errs.append(perr)
        if errs:
            self._show_check("\n".join(errs), False)
            return None
        return first, last

    def _show_check(self, text, ok):
        self.lbl_check.setText(text)
        color = "#34d399" if ok else "#f87171"
        self.lbl_check.setStyleSheet("color: %s; background: transparent;" % color)

    # ------------------------------------------------------------------ 状态
    def _input_key(self):
        return (self.edit_sps.text().strip(), self.edit_rps.text().strip(),
                self.edit_first.text().strip(), self.edit_last.text().strip())

    def _update_state(self):
        busy = self._thread is not None and self._thread.isRunning()
        checked = self._checked_key is not None and self._checked_key == self._input_key()
        self.btn_check.setEnabled(not busy)
        self.btn_generate.setEnabled(not busy and checked)
        self.btn_xps.setEnabled(not busy and self._last_result is not None)

    # ------------------------------------------------------------------ 步骤 1：检查
    def _on_check(self):
        r = self._check_inputs()
        if r is None:
            return
        first, last = r
        params = self.project.param or {}
        design_dir = params.get("Path", "")
        missing = design_files_missing(design_dir, first, last)
        if missing:
            shown = "\n".join("  " + m for m in missing[:12])
            more = "\n  …… 共 %d 个缺失文件" % len(missing) if len(missing) > 12 else ""
            self._show_check("检查未通过：预设计目录缺少文件（%s）\n%s%s"
                             % (design_dir, shown, more), False)
            self._checked_key = None
            self._update_state()
            return
        n = last - first + 1
        self._show_check("检查通过：SPS / RPS 文件存在，线束 SW%d～SW%d（共 %d 个 swath），"
                         "预设计文件齐全。\n下一步：点击「产生 SPS」。"
                         % (first, last, n), True)
        self._checked_key = self._input_key()
        self._save_to_project(first, last)
        self._update_state()

    # ------------------------------------------------------------------ 步骤 2：产生 SPS
    def _on_generate(self):
        if self._checked_key != self._input_key():
            return
        r = self._check_inputs()
        if r is None:
            return
        first, last = r
        params, perr = self._params_for_run()
        if perr:
            return
        sps = self.edit_sps.text().strip()
        rps = self.edit_rps.text().strip()

        self._last_result = None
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
        self._last_result = result
        out = result.get("output_dir", "")
        self.grid.setText(
            "输出目录：%s\n"
            "理论点数（total_pre）：%d\n"
            "正点（total_VPs）：%d    偏移：%d（≤1 salvo %d ／ ≤2 salvo %d）\n"
            "infill：%d    skip：%d"
            % (out, result.get("total_pre", 0), result.get("total_VPs", 0),
               result.get("total_Offset", 0), result.get("total_one_salvo", 0),
               result.get("total_two_salvo", 0), result.get("total_Infill", 0),
               result.get("total_Skip", 0)))
        self.grid.setStyleSheet("background: transparent; color: #e6e8eb;")
        self._show_check("「产生 SPS」完成：输出在 %s\n下一步：点击「修改 XPS」。" % out, True)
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
        if self._last_result is None:
            return
        first, last = self._last_result.get("first_swath"), self._last_result.get("last_swath")
        out_root = self._last_result.get("output_dir", "")
        if first is None or last is None:
            r = self._check_inputs()
            if r is None:
                return
            first, last = r
        try:
            target, counts = merge_xps(out_root, first, last)
        except (OSError, FileNotFoundError) as e:
            self._show_check("「修改 XPS」失败：%s" % e, False)
            self.log.appendPlainText("XPS 失败：%s" % e)
            return
        total = sum(counts.values())
        self._show_check("「修改 XPS」完成：已合并 %d 个 swath 的 X 记录（共 %d 行）。\n%s"
                         % (len(counts), total, target), True)
        self.log.appendPlainText("XPS 合并完成：%s（%d 个 swath，%d 行）"
                                 % (target, len(counts), total))

    # ------------------------------------------------------------------ 生命周期
    def shutdown(self):
        """页面被销毁前调用：等待后台线程结束。"""
        t = self._thread
        if t is not None:
            t.requestInterruption()
            t.wait(3000)
