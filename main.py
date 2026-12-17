"""
main.py —— PySide6（Qt）图形界面（对应原 Form1.vb 的窗口与控件）

用法：python main.py
需要：pip install PySide6

界面结构沿用原 tkinter 版布局：
  - 参数文件路径提示
  - RPS / SPS 实测文件输入框（旁边配"选择"按钮，双击不再有）
  - 起始/结束 swath
  - 震源分块数（用户直接输入，不再读 Splitvib 文件）
  - 运行按钮 + 进度条 + 状态提示

后台运行改用 QThread（原 threading + queue 轮询），进度用 Qt 信号跨线程投递。
"""

import os
import traceback

from PySide6.QtWidgets import (
    QApplication, QWidget, QGridLayout, QLabel, QLineEdit, QPushButton,
    QProgressBar, QFrame, QMessageBox, QFileDialog)
from PySide6.QtCore import QThread, Signal, Qt

from preplan import run_preplan
from sps_utils import load_parameters

REQUIRED_KEYS = ['MinSW', 'MaxSW', 'MinRL', 'MaxRL', 'MinRP', 'MaxRP']


class RunThread(QThread):
    """后台执行主算法的线程。

    进度/结果用信号跨线程投递（Qt 的 queued connection 自动处理），
    不再需要 queue + 定时轮询。
    """
    progress = Signal(int)      # 已处理的 swath 个数
    done = Signal(dict)         # 统计结果 dict
    failed = Signal(str)        # traceback 文本

    def __init__(self, first, last, sps_file, rps_file, params, vib_blocks):
        super().__init__()
        self.first = first
        self.last = last
        self.sps_file = sps_file
        self.rps_file = rps_file
        self.params = params
        self.vib_blocks = vib_blocks

    def run(self):
        try:
            result = run_preplan(self.first, self.last, self.sps_file,
                                 self.rps_file, params=self.params,
                                 progress_callback=self.progress.emit,
                                 vib_blocks=self.vib_blocks)
            self.done.emit(result)
        except Exception:
            self.failed.emit(traceback.format_exc())


class MainWindow(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Shooting Preplan Support (Python)")
        self.resize(560, 360)

        self.params = {}
        self.param_path = ""
        self._thread = None

        self._build()
        self._load_parameters()

    # ------------------------------------------------------------------ 界面
    def _build(self):
        layout = QGridLayout()
        layout.setColumnMinimumWidth(0, 0)
        layout.setColumnStretch(1, 1)

        # 参数文件路径（原 Form1_Load 的提示）
        self.lbl_param = QLabel("参数文件：")
        self.lbl_param.setStyleSheet("color: gray;")
        layout.addWidget(self.lbl_param, 0, 0, 1, 3)

        # 分隔线（对应 ttk.Separator）
        sep = QFrame()
        sep.setFrameShape(QFrame.HLine)
        sep.setFrameShadow(QFrame.Sunken)
        layout.addWidget(sep, 1, 0, 1, 3)

        # RPS 接收点实测文件（原 TextBox7）
        layout.addWidget(QLabel("RPS 接收点文件（survey）:"), 2, 0)
        self.entry_rps = QLineEdit()
        layout.addWidget(self.entry_rps, 2, 1)
        self.btn_rps = QPushButton("选择")
        self.btn_rps.clicked.connect(lambda: self._pick(self.entry_rps, "接收点文件 (*.rps)", "所有文件 (*.*)"))
        layout.addWidget(self.btn_rps, 2, 2)

        # SPS 炮点实测文件（原 TextBox2）
        layout.addWidget(QLabel("SPS 炮点文件（MESA）:"), 3, 0)
        self.entry_sps = QLineEdit()
        layout.addWidget(self.entry_sps, 3, 1)
        self.btn_sps = QPushButton("选择")
        self.btn_sps.clicked.connect(lambda: self._pick(self.entry_sps, "炮点文件 (*.sps)", "所有文件 (*.*)"))
        layout.addWidget(self.btn_sps, 3, 2)

        # swath 范围
        layout.addWidget(QLabel("起始 swath（first）:"), 4, 0)
        self.entry_first = QLineEdit()
        layout.addWidget(self.entry_first, 4, 1)

        layout.addWidget(QLabel("结束 swath（last）:"), 5, 0)
        self.entry_last = QLineEdit()
        layout.addWidget(self.entry_last, 5, 1)

        # 震源分块数（不再读 Splitvib 文件，直接由用户指定）
        layout.addWidget(QLabel("震源分块数（Low/Mid/High 各几块）:"), 6, 0)
        self.entry_vib = QLineEdit("1")
        layout.addWidget(self.entry_vib, 6, 1)

        hint = QLabel("（点击「选择」按钮挑选文件）")
        hint.setStyleSheet("color: gray;")
        layout.addWidget(hint, 7, 1, 1, 2)

        # 运行按钮 + 进度条 + 状态提示
        self.btn_run = QPushButton("运行")
        self.btn_run.clicked.connect(self._on_run)
        layout.addWidget(self.btn_run, 8, 0, 1, 3, Qt.AlignHCenter)

        self.progress = QProgressBar()
        self.progress.setRange(0, 1)
        self.progress.setValue(0)
        layout.addWidget(self.progress, 9, 0, 1, 3)

        self.lbl_status = QLabel("")
        self.lbl_status.setStyleSheet("color: blue;")
        layout.addWidget(self.lbl_status, 10, 0, 1, 3)

        self.setLayout(layout)

    # ------------------------------------------------------------------ 选文件
    def _pick(self, entry, desc, pattern):
        # Qt 的 filter 用 ';' 分隔描述与通配符（不是 tkinter 的 '|'）
        start = os.path.dirname(entry.text()) or os.getcwd()
        path = QFileDialog.getOpenFileName(self, "选择文件", start, "%s;%s" % (desc, pattern))
        if path[0]:
            entry.setText(path[0])

    # ------------------------------------------------------------------ 参数
    def _load_parameters(self):
        try:
            self.params, self.param_path = load_parameters()
            self.lbl_param.setText("参数文件：" + self.param_path)
            self.lbl_param.setStyleSheet("color: gray;")
        except FileNotFoundError as e:
            self.params = {}
            self.param_path = ""
            self.lbl_param.setText("⚠ " + str(e))
            self.lbl_param.setStyleSheet("color: red;")
            QMessageBox.warning(self, "缺少参数", str(e))

    # ------------------------------------------------------------------ 运行
    def _on_run(self):
        try:
            first = int(self.entry_first.text())
            last = int(self.entry_last.text())
        except ValueError:
            QMessageBox.warning(self, "输入错误", "请填写有效的 swath 范围（整数）")
            return

        try:
            vib_blocks = int(self.entry_vib.text() or "1")
        except ValueError:
            QMessageBox.warning(self, "输入错误", "请填写有效的震源分块数（整数）")
            return
        if vib_blocks < 1:
            QMessageBox.warning(self, "输入错误", "震源分块数至少为 1")
            return

        sps_file = self.entry_sps.text().strip()
        rps_file = self.entry_rps.text().strip()
        if not sps_file or not rps_file:
            QMessageBox.warning(self, "输入错误", "请先选择 SPS 和 RPS 文件")
            return
        if not os.path.exists(sps_file) or not os.path.exists(rps_file):
            QMessageBox.warning(self, "输入错误", "文件不存在，请检查路径")
            return
        if not self.params:
            QMessageBox.warning(self, "缺少参数", "未读取到参数文件，请检查后重启程序")
            return
        missing = [k for k in REQUIRED_KEYS if k not in self.params]
        if missing:
            QMessageBox.warning(self, "缺少参数",
                                "参数文件中缺少以下必需项：\n" + ", ".join(missing))
            return

        self.progress.setRange(0, max(1, last - first + 1))
        self.progress.setValue(0)
        self.btn_run.setEnabled(False)
        self.lbl_status.setText("处理中……")

        self._thread = RunThread(first, last, sps_file, rps_file, self.params, vib_blocks)
        self._thread.progress.connect(self._on_progress)
        self._thread.done.connect(self._finish)
        self._thread.failed.connect(self._fail)
        self._thread.start()

    def _on_progress(self, n):
        self.progress.setValue(n)
        self.lbl_status.setText("已处理 %d 个 swath" % n)

    def _finish(self, result):
        self.progress.setValue(self.progress.maximum())
        self.btn_run.setEnabled(True)
        self._thread = None
        self.lbl_status.setText("完成")
        QMessageBox.information(
            self, "完成",
            "统计结果：\n"
            "  总正点 VPs : %d\n"
            "  偏移(1 salvo) : %d\n"
            "  偏移(2 salvo) : %d\n"
            "  Infill : %d\n"
            "  Skip : %d\n"
            "  总预计划 VPs : %d\n\n"
            "输出目录：\n%s"
            % (result['total_VPs'], result['total_one_salvo'], result['total_two_salvo'],
               result['total_Infill'], result['total_Skip'], result['total_pre'],
               result['output_dir']))

    def _fail(self, tb):
        self.btn_run.setEnabled(True)
        self._thread = None
        self.lbl_status.setText("出错")
        self.lbl_status.setStyleSheet("color: red;")
        QMessageBox.critical(self, "运行出错", tb)


if __name__ == '__main__':
    app = QApplication([])
    w = MainWindow()
    w.show()
    app.exec()