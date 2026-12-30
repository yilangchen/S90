"""
ui_params.py —— 参数设置页面：填写参数 / 载入参数文件 / 选择保存位置 / 保存并校验
"""

import os

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QComboBox, QFileDialog, QGridLayout, QHBoxLayout, QLabel,
    QLineEdit, QMessageBox, QPushButton, QScrollArea, QSizePolicy,
    QVBoxLayout, QWidget,
)

from s90.config.param_schema import DEFAULTS, GROUPS, validate_params
from s90.data.project_manager import default_share_dir, param_file_ext, parse_parameter_file, write_parameter_file
from s90.ui.ui_style import (CARD_BORDER, SURFACE_ALT, TEXT_BAD, TEXT_OK,
                             TEXT_WARN, card, card_title, muted_label)

FORMAT_LABELS = [("comma", "逗号分隔（Key,Value）"), ("colon", "冒号分隔（Key: Value）")]


class ParameterPage(QWidget):
    """参数设置页。修改后需保存（返回主页面时会提示）。"""

    saved = Signal()          # 参数已保存（项目数据已更新）
    back_requested = Signal()

    def __init__(self, project):
        super().__init__()
        self.project = project
        self.edits = {}           # key -> QLineEdit
        self.dirty = not project.param_ready()
        self._loading = False
        self._extra = {}
        self._build()
        self.load_from_project()

    # ------------------------------------------------------------------ 构建
    def _build(self):
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        # 标题行
        header = QWidget()
        hl = QHBoxLayout(header)
        hl.setContentsMargins(24, 16, 24, 8)
        back = QPushButton("← 返回")
        back.clicked.connect(self._on_back)
        hl.addWidget(back)
        title = QLabel("参数设置")
        title.setFont(QFont(title.font().family(), 18, QFont.Bold))
        hl.addSpacing(10)
        hl.addWidget(title)
        hl.addStretch(1)
        self.lbl_save_state = muted_label("")
        hl.addWidget(self.lbl_save_state)
        outer.addWidget(header)

        # 滚动区
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        # 两列表单只需要纵向滚动；竖滚动条出现时别把右列挤出去
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        body = QWidget()
        bl = QVBoxLayout(body)
        bl.setContentsMargins(24, 8, 24, 24)
        bl.setSpacing(14)

        # ---- 参数文件来源卡片
        src_card = card()
        sl = QVBoxLayout(src_card)
        sl.setContentsMargins(16, 16, 16, 16)
        sl.setSpacing(10)
        sl.addWidget(card_title("参数文件"))
        row = QHBoxLayout()
        self.edit_file = QLineEdit()
        self.edit_file.setPlaceholderText("参数文件保存位置（.txt / .ini）")
        self.edit_file.textChanged.connect(self._mark_dirty)
        row.addWidget(self.edit_file, 1)
        b_pick = QPushButton("选择位置…")
        b_pick.clicked.connect(self._pick_save_path)
        row.addWidget(b_pick)
        b_load = QPushButton("载入参数文件…")
        b_load.clicked.connect(self._load_from_file)
        row.addWidget(b_load)
        b_new = QPushButton("新建参数")
        b_new.clicked.connect(self._new_params)
        row.addWidget(b_new)
        sl.addLayout(row)
        frow = QHBoxLayout()
        frow.addWidget(muted_label("文件格式"))
        self.combo_fmt = QComboBox()
        for key, text in FORMAT_LABELS:
            self.combo_fmt.addItem(text, key)
        self.combo_fmt.currentIndexChanged.connect(self._mark_dirty)
        frow.addWidget(self.combo_fmt)
        frow.addStretch(1)
        sl.addLayout(frow)
        bl.addWidget(src_card)

        # ---- 分组表单
        for group_title, items in GROUPS:
            box = card()
            gl = QVBoxLayout(box)
            gl.setContentsMargins(16, 16, 16, 16)
            gl.setSpacing(10)
            gl.addWidget(card_title(group_title))
            # 两列排、标签在输入框上面（放左边会把输入框挤窄）；kind == "path" 的
            # 单独占一行，保留「选择目录…」按钮。
            paths = [it for it in items if it[2] == "path"]
            rest = [it for it in items if it[2] != "path"]
            for (key, label, kind, _default, required) in paths:
                edit = QLineEdit()
                edit.setPlaceholderText("必填" if required else "可选")
                edit.textChanged.connect(self._mark_dirty)
                self.edits[key] = edit
                wrow = QHBoxLayout()
                wrow.setContentsMargins(0, 0, 0, 0)
                lbl = QLabel(label)
                lbl.setFixedWidth(150)
                wrow.addWidget(lbl)
                wrow.addWidget(edit, 1)
                b = QPushButton("选择目录…")
                b.clicked.connect(lambda _=False, e=edit: self._pick_dir(e))
                wrow.addWidget(b)
                gl.addLayout(wrow)

            if rest:
                grid = QGridLayout()
                grid.setHorizontalSpacing(18)
                grid.setVerticalSpacing(12)
                row = col = 0
                for (key, label, kind, _default, required) in rest:
                    cell = QWidget()
                    cl = QVBoxLayout(cell)
                    cl.setContentsMargins(0, 0, 0, 0)
                    cl.setSpacing(4)
                    # 格子容器要 Expanding：不设的话 grid 按内容算列宽，两列会拉歪。
                    cell.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
                    lbl = QLabel(label)
                    lbl.setTextInteractionFlags(Qt.TextSelectableByMouse)
                    cl.addWidget(lbl)
                    edit = QLineEdit()
                    edit.setPlaceholderText("必填" if required else "可选")
                    edit.textChanged.connect(self._mark_dirty)
                    self.edits[key] = edit
                    cl.addWidget(edit)
                    grid.addWidget(cell, row, col)
                    col += 1
                    if col == 2:
                        col, row = 0, row + 1
                gl.addLayout(grid)
            bl.addWidget(box)

        # ---- 校验提示
        self.lbl_errors = QLabel("")
        self.lbl_errors.setWordWrap(True)
        self.lbl_errors.setStyleSheet(f"color: {TEXT_BAD}; background: transparent;")
        self.lbl_errors.hide()
        bl.addWidget(self.lbl_errors)
        bl.addStretch(1)
        scroll.setWidget(body)
        outer.addWidget(scroll, 1)

        # ---- 底部按钮栏
        footer = QWidget()
        footer.setObjectName("paramsFooter")
        # 用 #paramsFooter 限定：写成 QWidget { ... } 会把里面的主按钮也盖成灰底
        footer.setStyleSheet(
            f"QWidget#paramsFooter {{ background: {SURFACE_ALT}; border-top: 1px solid {CARD_BORDER}; }}")
        fl = QHBoxLayout(footer)
        fl.setContentsMargins(24, 12, 24, 12)
        fl.addStretch(1)
        self.btn_save = QPushButton("保存并校验")
        self.btn_save.setObjectName("primary")
        self.btn_save.clicked.connect(self._on_save)
        fl.addWidget(self.btn_save)
        outer.addWidget(footer)

    # ------------------------------------------------------------------ 加载
    def load_from_project(self):
        p = self.project
        self._loading = True
        fmt = p.data.get("param_format") or "comma"
        idx = self.combo_fmt.findData(fmt)
        self.combo_fmt.setCurrentIndex(max(0, idx))
        path = p.data.get("param_file") or ""
        if not path and p.param:
            # 没有保存位置时给一个默认位置
            path = os.path.join(default_share_dir(), "parameter_%s.txt" % _safe_name(p.name))
        self.edit_file.setText(path)
        cached = p.param
        for key, edit in self.edits.items():
            edit.setText(str(cached.get(key, "")))
        self._extra = {k: v for k, v in cached.items() if k not in self.edits}
        self._loading = False
        self.dirty = not p.param_ready()
        self._update_state()

    def _new_params(self):
        if self.collect():
            ok = QMessageBox.question(
                self, "新建参数", "将清空当前填写的参数并填入默认值，是否继续？")
            if ok != QMessageBox.Yes:
                return
        self._loading = True
        for key, edit in self.edits.items():
            edit.setText(DEFAULTS.get(key, ""))
        if not self.edit_file.text().strip():
            self.edit_file.setText(os.path.join(default_share_dir(), "parameter.txt"))
        self._loading = False
        self.dirty = True
        self._update_state()

    def _load_from_file(self):
        start = os.path.dirname(self.edit_file.text()) or default_share_dir()
        path, _ = QFileDialog.getOpenFileName(
            self, "载入参数文件", start, "参数文件 (*.txt *.ini);;所有文件 (*)")
        if not path:
            return
        try:
            params, fmt = parse_parameter_file(path)
        except OSError as e:
            QMessageBox.critical(self, "载入失败", "无法读取参数文件：\n%s" % e)
            return
        if not params:
            QMessageBox.warning(self, "载入失败",
                                "文件里没有识别到 Key,Value 或 Key: Value 格式的参数。\n文件：%s" % path)
            return
        self._loading = True
        self.edit_file.setText(path)
        self.combo_fmt.setCurrentIndex(max(0, self.combo_fmt.findData(fmt)))
        for key, edit in self.edits.items():
            edit.setText(str(params.get(key, "")))
        # 不在界面里的未知 key 也保留（写回时原样带上）
        self._extra = {k: v for k, v in params.items() if k not in self.edits}
        self._loading = False
        self.dirty = True
        self._update_state()
        errors, warnings = validate_params(self.collect())
        msg = "已载入 %s（%d 个参数）。" % (os.path.basename(path), len(params))
        if errors:
            msg += "\n\n缺少或不符合要求的参数：\n  " + "\n  ".join(errors)
        if warnings:
            msg += "\n\n提示：\n  " + "\n  ".join(warnings)
        QMessageBox.information(self, "载入参数", msg)

    # ------------------------------------------------------------------ 收集
    def collect(self):
        params = {}
        for key, edit in self.edits.items():
            v = edit.text().strip()
            if v != "":
                params[key] = v
        # 未知 key 原样保留在最后
        for key, v in self._extra.items():
            if key not in params:
                params[key] = v
        return params

    def file_format(self):
        return self.combo_fmt.currentData()

    def file_path(self):
        return self.edit_file.text().strip()

    # ------------------------------------------------------------------ 事件
    def _mark_dirty(self, *_):
        if self._loading:
            return
        self.dirty = True
        self._update_state()

    def _pick_save_path(self):
        start = self.file_path() or os.path.join(default_share_dir(), "parameter_%s.txt" % _safe_name(self.project.name))
        ext = param_file_ext(self.file_format())
        path, _ = QFileDialog.getSaveFileName(
            self, "参数文件保存位置", start,
            "参数文件 (*.txt *.ini);;所有文件 (*)", options=QFileDialog.DontConfirmOverwrite)
        if not path:
            return
        if not os.path.splitext(path)[1]:
            path += ext
        self.edit_file.setText(path)

    def _pick_dir(self, edit):
        start = edit.text().strip() or os.getcwd()
        path = QFileDialog.getExistingDirectory(self, "选择目录", start)
        if path:
            edit.setText(path)

    def _on_save(self):
        errors, warnings = validate_params(self.collect())
        if errors:
            self._show_errors(errors)
            QMessageBox.warning(self, "参数有误", "请先修正以下问题：\n\n" + "\n".join(errors))
            return
        path = self.file_path()
        if not path:
            self._show_errors(["请选择参数文件的保存位置"])
            QMessageBox.warning(self, "参数有误", "请先选择参数文件的保存位置")
            return
        if os.path.exists(path):
            ok = QMessageBox.question(self, "保存参数", "参数文件已存在，是否覆盖？\n\n%s" % path)
            if ok != QMessageBox.Yes:
                return
        try:
            self.save_to_path(path)
        except OSError as e:
            QMessageBox.critical(self, "保存失败", "无法写入参数文件：\n%s" % e)
            return
        self._show_errors([])
        msg = "参数已保存：\n%s" % path
        if warnings:
            msg += "\n\n提示：\n  " + "\n  ".join(warnings)
        QMessageBox.information(self, "保存成功", msg)
        self.saved.emit()

    def save_to_path(self, path):
        params = self.collect()
        write_parameter_file(path, params, self.file_format())
        self.project.data["param_file"] = path
        self.project.data["param"] = params
        self.project.data["param_format"] = self.file_format()
        self.project.data["configured"] = True
        self.project.save()
        self.dirty = False
        self._update_state()

    def ensure_saved(self):
        """离开页面前调用：有未保存修改就询问。返回 True 表示可以离开。"""
        if not self.dirty:
            return True
        if not self._has_any_value() and not self.project.param_ready():
            return True
        ok = QMessageBox.question(
            self, "未保存的修改", "参数已修改但尚未保存，是否保存？",
            QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel)
        if ok == QMessageBox.Save:
            self._on_save()
            return not self.dirty
        if ok == QMessageBox.Discard:
            self.dirty = False
            return True
        return False

    def _has_any_value(self):
        return any(e.text().strip() for e in self.edits.values())

    def _on_back(self):
        if self.ensure_saved():
            self.back_requested.emit()

    def _show_errors(self, errors):
        lines = ["✗ " + e for e in errors]
        self.lbl_errors.setText("\n".join(lines))
        self.lbl_errors.setVisible(bool(lines))

    def _update_state(self):
        p = self.project
        if self.dirty:
            self.lbl_save_state.setText("● 有未保存的修改")
            self.lbl_save_state.setStyleSheet(f"color: {TEXT_WARN}; background: transparent;")
        elif p.param_ready():
            self.lbl_save_state.setText("✓ 已保存：" + os.path.basename(p.param_file or ""))
            self.lbl_save_state.setStyleSheet(f"color: {TEXT_OK}; background: transparent;")
        else:
            self.lbl_save_state.setText("尚未配置参数")
            self.lbl_save_state.setStyleSheet(f"color: {TEXT_WARN}; background: transparent;")


def _safe_name(name):
    return "".join(c if (c.isalnum() or c in "-_") else "_" for c in name) or "project"
