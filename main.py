"""
main.py —— PySide6（Qt）主窗口

整体布局（类似 codex 桌面版）：
  - 没有打开项目时：欢迎页（新建项目 / 最近项目）
  - 打开项目后：顶部栏（项目名）+ 左侧导航（工作计划 / 参数设置 / 切换项目）
                左侧导航（参数设置、DesignSPS、RecSPS、DailySPS）
                右侧内容区
  - 参数设置页：填写 / 载入 / 选择保存位置 / 保存并校验

用法：python main.py    需要 PySide6（pip install PySide6）
"""

import signal
import sys

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QApplication, QMessageBox, QStackedWidget, QWidget, QVBoxLayout,
)

from s90.data.project_manager import Project, last_project_path, set_last_project
from s90.ui.ui_desigsps import DesignSpsPage
from s90.ui.ui_home import NO_PARAM, PAGES, PlaceholderPage, WelcomePage, WorkspacePage
from s90.ui.ui_params import ParameterPage
from s90.ui.ui_recmap import RecLibPage
from s90.ui.ui_recsps import RecSpsPage
from s90.ui.ui_style import GLOBAL_QSS

APP_TITLE = "Shooting Preplan Support"


class MainWindow(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(APP_TITLE)
        self.resize(1200, 760)
        self.setMinimumSize(960, 600)

        self.project = None
        self.param_page = None
        self.recsps_page = None
        self.design_page = None
        self.stack = QStackedWidget()
        self.welcome = WelcomePage()
        self.workspace = WorkspacePage()
        self.stack.addWidget(self.welcome)
        self.stack.addWidget(self.workspace)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(self.stack)

        self.welcome.new_requested.connect(self._on_new_project)
        self.welcome.open_requested.connect(self.open_project)
        self.workspace.param_requested.connect(self._open_param_page)
        self.workspace.page_requested.connect(self._open_nav_page)
        self.workspace.switch_project_requested.connect(self._on_switch_project)

        self._restore_last_project()

    # ------------------------------------------------------------------ 项目
    def _set_project(self, project):
        self.project = project
        self.workspace.set_project(project)
        self.stack.setCurrentWidget(self.workspace)
        name = project.name if project else ""
        title = "%s — %s" % (name, APP_TITLE) if name else APP_TITLE
        self.setWindowTitle(title)
        set_last_project(project.dir if project else "")

    def _restore_last_project(self):
        d = last_project_path()
        if d:
            p = Project.load(d)
            if p is not None:
                self._set_project(p)
                if p.param_ready():
                    self.workspace.set_content(self._page_for(PAGES[0][0]), PAGES[0][0])
                else:
                    self._open_param_page()
                return
        self._show_welcome()

    def _show_welcome(self):
        self.project = None
        self.param_page = None
        self.workspace.clear_content()
        self.welcome.refresh()
        self.stack.setCurrentWidget(self.welcome)
        self.setWindowTitle(APP_TITLE)

    def _on_new_project(self):
        name = self.welcome.edit_name.text().strip()
        try:
            project = Project.create(name)
        except OSError as e:
            QMessageBox.critical(self, "新建项目", "无法创建项目目录：\n%s" % e)
            return
        self.welcome.edit_name.clear()
        self._set_project(project)
        self._open_param_page()

    def open_project(self, project):
        self._set_project(project)
        if project.param_ready():
            self.workspace.set_content(self._page_for(PAGES[0][0]), PAGES[0][0])
        else:
            self._open_param_page()

    def _on_switch_project(self):
        if self.param_page is not None and not self.param_page.ensure_saved():
            return
        self._show_welcome()

    # ------------------------------------------------------------------ 页面
    def _drop_param_page(self):
        if self.recsps_page is not None:
            self.recsps_page.shutdown()
            self.recsps_page = None
        if self.param_page is not None:
            self.workspace.clear_content()
            self.param_page = None

    def _open_param_page(self):
        self._drop_param_page()
        page = ParameterPage(self.project)
        page.saved.connect(self._on_params_saved)
        page.back_requested.connect(lambda: self._open_nav_page(PAGES[0][0]))
        self.param_page = page
        self.workspace.set_content(page, "params")

    def _on_params_saved(self):
        self.workspace.refresh()

    def _open_nav_page(self, key):
        # 当前在参数页且有未保存修改时先确认
        if self.param_page is not None:
            if not self.param_page.ensure_saved():
                self.workspace.select("params")
                return
            self._drop_param_page()
        if not self.project.param_ready() and key != "params" and key not in NO_PARAM:
            QMessageBox.information(self, "提示", "请先完成参数设置。")
            self._open_param_page()
            return
        self.workspace.set_content(self._page_for(key), key)

    def _placeholder(self, key):
        for k, title, desc in PAGES:
            if k == key:
                return PlaceholderPage(title, desc)
        return PlaceholderPage(key, "")

    def _page_for(self, key):
        # 离开页面时后台还在跑（产生 SPS / 生成预设计）就先让线程停下
        for page in (self.recsps_page, self.design_page):
            if page is not None:
                page.shutdown()
        self.recsps_page = self.design_page = None
        if key == "DesignSPS":
            self.design_page = DesignSpsPage(self.project)
            return self.design_page
        if key == "RecSPS":
            self.recsps_page = RecSpsPage(self.project)
            return self.recsps_page
        if key == "RecDB":
            return RecLibPage(self.project)
        return self._placeholder(key)

    def closeEvent(self, event):
        if self.param_page is not None and not self.param_page.ensure_saved():
            event.ignore()
            return
        if self.recsps_page is not None:
            self.recsps_page.shutdown()
        if self.design_page is not None:
            self.design_page.shutdown()
        event.accept()


def main():
    app = QApplication(sys.argv)
    app.setStyleSheet(GLOBAL_QSS)
    w = MainWindow()
    w.show()
    # 控制台按 Ctrl+C：正常关窗口退出，别在 Qt 回调里抛 KeyboardInterrupt
    signal.signal(signal.SIGINT, lambda *_: w.close())
    timer = QTimer()
    timer.timeout.connect(lambda: None)     # 定期回一次 Python，信号处理函数才有机会跑
    timer.start(200)
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
