"""
ui_home.py —— 主页面：欢迎/新建项目、项目列表、项目工作区（左导航 + 右侧内容）
"""

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem,
    QMessageBox, QPushButton, QVBoxLayout, QWidget,
)

from s90.data.project_manager import list_projects, projects_dir
from s90.ui.ui_style import BG, CARD_BORDER, SURFACE_ALT, TEXT_OK, TEXT_WARN, card, muted_label

PAGES = [
    ("DesignSPS", "DesignSPS 设计炮点",
     "按观测系统几何算出理论炮点 / 接收点，生成 RecSPS 页要吃的预设计文件。"),
    ("RecSPS", "RecSPS 生产 SPS",
     "按 swath 输出给仪器（MESA/record）的 SPS / RPS / XPS 关系文件。"),
    ("DailySPS", "DailySPS 每日 SPS",
     "按施工日整理的炮点计划。"),
    ("RecDB", "Rec SPS 库",
     "把每次给仪器的 SPS 存进项目库，用点图核对新位置和已经放过的地方。"),
]

# 不需要参数就能用的页：Rec 库只读项目文件夹里的 recsps.db；
# DesignSPS 自己收一整套观测系统参数（见 ui_desigsps.py），不读项目参数文件。
NO_PARAM = {"RecDB", "DesignSPS"}



class WelcomePage(QWidget):
    """没有打开项目时的页面：新建项目 / 打开已有项目。"""

    new_requested = Signal()
    open_requested = Signal(object)   # Project

    def __init__(self):
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(48, 48, 48, 32)
        layout.setSpacing(18)

        title = QLabel("Shooting Preplan")
        title.setFont(QFont(title.font().family(), 26, QFont.Bold))
        layout.addWidget(title)
        layout.addWidget(muted_label("地震勘探放炮预设计 / SPS 处理工具"))

        # 新建项目卡片
        new_card = card()
        nl = QVBoxLayout(new_card)
        nl.setContentsMargins(20, 18, 20, 18)
        nl.setSpacing(10)
        nl.addWidget(QLabel("新建项目"))
        nl.addWidget(muted_label("输入项目名称，创建后进入参数设置。"))
        row = QHBoxLayout()
        self.edit_name = QLineEdit()
        self.edit_name.setPlaceholderText("例如：NIBAN Block5")
        self.edit_name.returnPressed.connect(self._on_new)
        row.addWidget(self.edit_name, 1)
        btn = QPushButton("新建项目")
        btn.setObjectName("primary")
        btn.clicked.connect(self._on_new)
        row.addWidget(btn)
        nl.addLayout(row)
        layout.addWidget(new_card)

        # 最近项目卡片
        rec_card = card()
        rl = QVBoxLayout(rec_card)
        rl.setContentsMargins(20, 18, 20, 18)
        rl.setSpacing(10)
        rl.addWidget(QLabel("最近项目"))
        self.list_recent = QListWidget()
        self.list_recent.setMinimumHeight(180)
        self.list_recent.itemDoubleClicked.connect(self._on_open_item)
        rl.addWidget(self.list_recent)
        brow = QHBoxLayout()
        self.btn_open = QPushButton("打开项目")
        self.btn_open.clicked.connect(self._on_open_selected)
        brow.addWidget(self.btn_open)
        brow.addStretch(1)
        self.lbl_projdir = muted_label("项目保存在：" + projects_dir())
        self.lbl_projdir.setTextInteractionFlags(Qt.TextSelectableByMouse)
        brow.addWidget(self.lbl_projdir)
        rl.addLayout(brow)
        layout.addWidget(rec_card, 1)

    def refresh(self):
        self.list_recent.clear()
        projects, broken = list_projects()
        for p in projects:
            if p.param_ready():
                status = "参数已配置：" + (p.param_display_name() or "（内置参数）")
            else:
                status = "待设置参数"
            item = QListWidgetItem("%s\n%s · %s" % (p.name, status, p.dir))
            item.setData(Qt.UserRole, p)
            self.list_recent.addItem(item)
        for name in broken:
            item = QListWidgetItem("%s\n项目文件损坏，无法读取" % name)
            item.setFlags(item.flags() & ~Qt.ItemIsEnabled)
            self.list_recent.addItem(item)
        if not projects and not broken:
            self.list_recent.addItem("还没有项目。先新建一个！")
        self.btn_open.setEnabled(bool(projects))

    def _on_new(self):
        name = self.edit_name.text().strip()
        if not name:
            QMessageBox.warning(self, "新建项目", "请输入项目名称")
            self.edit_name.setFocus()
            return
        self.new_requested.emit()

    def _on_open_selected(self):
        item = self.list_recent.currentItem()
        if item:
            self._on_open_item(item)

    def _on_open_item(self, item):
        p = item.data(Qt.UserRole)
        if p is not None:
            self.open_requested.emit(p)


class WorkspacePage(QWidget):
    """项目工作区：左侧导航（codex 风格）+ 顶部栏 + 右侧内容区"""

    param_requested = Signal()
    page_requested = Signal(str)           # "DesignSPS" / "RecSPS" / "DailySPS"
    switch_project_requested = Signal()

    def __init__(self):
        super().__init__()
        self.project = None
        self.content = None
        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        root.addWidget(self._build_sidebar())

        right = QVBoxLayout()
        right.setContentsMargins(0, 0, 0, 0)
        right.setSpacing(0)

        # ---- 顶部栏：项目名 + 参数文件名 + 按钮
        topbar = QWidget()
        topbar.setObjectName("topbar")
        topbar.setStyleSheet(
            f"QWidget#topbar {{ background: {BG}; border-bottom: 1px solid {CARD_BORDER}; }}")
        tl = QHBoxLayout(topbar)
        tl.setContentsMargins(20, 10, 20, 10)
        self.lbl_proj = QLabel("")
        self.lbl_proj.setFont(QFont(self.lbl_proj.font().family(), 15, QFont.Bold))
        tl.addWidget(self.lbl_proj)
        self.lbl_param = QLabel("")
        self.lbl_param.setTextInteractionFlags(Qt.TextSelectableByMouse)
        tl.addSpacing(18)
        tl.addWidget(self.lbl_param)
        tl.addStretch(1)
        btn_switch = QPushButton("切换项目")
        btn_switch.clicked.connect(self.switch_project_requested.emit)
        tl.addWidget(btn_switch)
        right.addWidget(topbar)

        self.body = QVBoxLayout()
        self.body.setContentsMargins(0, 0, 0, 0)
        self.body.setSpacing(0)
        right.addLayout(self.body, 1)

        root.addLayout(right, 1)

    # ------------------------------------------------------------------ 导航
    def _build_sidebar(self):
        side = QWidget()
        side.setObjectName("sidebar")
        side.setFixedWidth(210)
        side.setStyleSheet(
            f"QWidget#sidebar {{ background: {SURFACE_ALT}; border-right: 1px solid {CARD_BORDER}; }}")
        sl = QVBoxLayout(side)
        sl.setContentsMargins(12, 16, 12, 16)
        sl.setSpacing(4)

        brand = QLabel("SPS Tool")
        brand.setFont(QFont(brand.font().family(), 32, QFont.Bold))
        brand.setStyleSheet("background: transparent; padding: 4px 12px 10px 12px;")
        sl.addWidget(brand)

        self.nav = {}
        sec2 = muted_label("工作计划")
        sec2.setContentsMargins(12, 0, 0, 0)
        sec2.setFont(QFont(sec2.font().family(), 15))
        sl.addWidget(sec2)
        for key, title, _ in PAGES:
            btn = self._nav_button(title, key)
            btn.setFixedHeight(40)          # ponytail: fixed height for row spacing; use stylesheet padding if it fights the theme
            self.nav[key] = btn
            sl.addWidget(btn)
            sl.addSpacing(6)

        sl.addStretch(1)
        sl.addSpacing(8)
        sec = muted_label("参数")
        sec.setContentsMargins(12, 0, 0, 0)
        sl.addWidget(sec)
        self.nav["params"] = self._nav_button("参数设置", "params")
        sl.addWidget(self.nav["params"])

        hint = muted_label("")
        hint.setContentsMargins(12, 0, 0, 0)
        hint.setWordWrap(True)
        sl.addWidget(hint)
        self.side_hint = hint
        return side

    def _nav_button(self, text, key):
        btn = QPushButton(text)
        btn.setObjectName("nav")
        btn.setCheckable(True)
        btn.setCursor(Qt.PointingHandCursor)
        btn.clicked.connect(lambda: self._on_nav(key))
        return btn

    def _on_nav(self, key):
        if key != "params" and not self.nav[key].isEnabled():
            return
        if key == "params":
            self.select("params")
            self.param_requested.emit()
        else:
            self.page_requested.emit(key)

    def select(self, key):
        for k, btn in self.nav.items():
            btn.setChecked(k == key)

    # ------------------------------------------------------------------ 刷新
    def set_project(self, project):
        self.project = project
        self.refresh()

    def refresh(self):
        p = self.project
        if p is None:
            return
        self.lbl_proj.setText(p.name)
        if p.param_ready():
            name = p.param_display_name()
            text = "参数文件：%s" % name if name else "参数：已配置（内置参数）"
            self.lbl_param.setText(text)
            self.lbl_param.setStyleSheet(f"background: transparent; color: {TEXT_OK};")
            self.lbl_param.setToolTip(p.param_file or "")
            self.side_hint.setText("参数：" + (name or "已配置"))
        else:
            self.lbl_param.setText("参数：未配置 — 请点击「参数设置」")
            self.lbl_param.setStyleSheet(f"background: transparent; color: {TEXT_WARN};")
            self.lbl_param.setToolTip("")
            self.side_hint.setText("尚未设置参数")
        ready = p.param_ready()
        for key, _, _ in PAGES:
            ok = ready or key in NO_PARAM
            self.nav[key].setEnabled(ok)
            self.nav[key].setToolTip("" if ok else "请先完成参数设置")

    # ------------------------------------------------------------------ 内容区
    def set_content(self, widget, active_key=None):
        self.clear_content()
        self.content = widget
        self.body.addWidget(widget)
        if active_key:
            self.select(active_key)

    def clear_content(self):
        w = self.content
        if w is not None:
            self.body.removeWidget(w)
            w.hide()
            w.setParent(None)
            w.deleteLater()
            self.content = None
        else:
            # 页面被外部（切换项目）清掉前残留的参数页也要删除
            pass


class PlaceholderPage(QWidget):
    """导航页占位（功能后续接入）。"""

    def __init__(self, title, desc):
        super().__init__()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(40, 40, 40, 40)
        lay.setSpacing(12)
        t = QLabel(title)
        t.setFont(QFont(t.font().family(), 20, QFont.Bold))
        lay.addWidget(t)
        lay.addWidget(muted_label(desc))
        box = card()
        cl = QVBoxLayout(box)
        cl.setContentsMargins(20, 18, 20, 18)
        cl.addWidget(muted_label("此页面尚未接入功能。这里将显示该步骤的参数输入与运行结果。"))
        lay.addWidget(box)
        lay.addStretch(1)
