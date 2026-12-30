"""recdb 与 Rec 点图的自检：入库/删除/按次取点，新旧点的分类，格子索引和点图颜色。

跑：uv run python -m unittest discover -s tests -t .
"""

import os
import tempfile
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtGui import QImage, qRgb
from PySide6.QtWidgets import QApplication

from s90.data import recdb
from s90.data.project_manager import Project
from s90.ui.ui_recmap import (_BAD, _BG, _OK, _OLD, RecLibPage, RecMapView, fit_view,
                               render_image, split)
from tests.test_sps_check import sps_line

# (炮线号, 炮点号, 东坐标, 北坐标)
NORTH = [(100, 0, 0, 0), (101, 0, 0, 12.5), (102, 0, 0, 25)]
SOUTH = [(100, 0, 0, 12.5), (103, 0, 0, 37.5)]


class RecdbTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.project = Project(self.tmp.name, {"name": "t"})

    def _write(self, name, pts):
        path = os.path.join(self.tmp.name, name)
        with open(path, "w", encoding="latin-1", newline="") as f:
            f.write("".join(sps_line(sl, sp, x, y) + "\r\n" for sl, sp, x, y in pts))
        return path

    def test_add_and_query(self):
        i1, n1 = recdb.add_sps(self.project, self._write("north.sps", NORTH))
        i2, n2 = recdb.add_sps(self.project, self._write("south.sps", SOUTH))
        self.assertEqual((n1, n2), (3, 2))
        rows = recdb.imports(self.project)
        self.assertEqual([r[3] for r in rows], [3, 2])
        self.assertEqual(rows[-1][0], i2)                 # 最近一次就是最后入库的
        self.assertEqual(recdb.points(self.project),
                         [(i1, 0.0, 0.0), (i1, 0.0, 12.5), (i1, 0.0, 25.0),
                          (i2, 0.0, 12.5), (i2, 0.0, 37.5)])

    def test_delete_and_range(self):
        i1, n1 = recdb.add_sps(self.project, self._write("north.sps", NORTH))
        i2, n2 = recdb.add_sps(self.project, self._write("south.sps", SOUTH))
        self.assertEqual(recdb.delete(self.project, i1), 3)        # 北炮那次的 3 个点删掉
        self.assertEqual([r[0] for r in recdb.imports(self.project)], [i2])
        self.assertEqual(recdb.points(self.project, [i2]),
                         [(i2, 0.0, 12.5), (i2, 0.0, 37.5)])       # 只取第 2 次的点
        self.assertEqual(recdb.points(self.project, []), [])       # 空列表不拼 IN ()

    def test_bad_input(self):
        with self.assertRaises(OSError):
            recdb.add_sps(self.project, os.path.join(self.tmp.name, "nope.sps"))
        empty = self._write("empty.sps", [])
        with self.assertRaises(ValueError):
            recdb.add_sps(self.project, empty)


class RecLibPageTest(unittest.TestCase):
    def setUp(self):
        self.app = QApplication.instance() or QApplication([])
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.project = Project(self.tmp.name, {"name": "t"})
        for name, pts in (("a.sps", NORTH), ("b.sps", SOUTH)):
            path = os.path.join(self.tmp.name, name)
            with open(path, "w", encoding="latin-1", newline="") as f:
                f.write("".join(sps_line(sl, sp, x, y) + "\r\n" for sl, sp, x, y in pts))
            recdb.add_sps(self.project, path)
        self.page = RecLibPage(self.project)

    def test_inverted_range_does_not_crash(self):
        # 「从第 2 次」>「到第 1 次」：以前 shown[-1] 直接 IndexError
        self.page.spin_from.setValue(2)
        self.page.spin_to.setValue(1)
        self.page.btn_draw.click()
        self.assertIn("范围不对", self.page.lbl_db.text())

    def test_normal_range_draws(self):
        self.page.spin_from.setValue(1)
        self.page.spin_to.setValue(2)
        self.page.btn_draw.click()
        self.assertIn("最新一次", self.page.lbl_db.text())

    def test_range_change_does_not_draw_until_click(self):
        # 进页不自动画；改范围也不画，点「画图」才画
        self.assertIn("再点「画图」", self.page.lbl_db.text())
        self.page.spin_from.setValue(1)
        self.page.spin_to.setValue(1)
        self.assertIn("再点「画图」", self.page.lbl_db.text())
        self.page.btn_draw.click()
        self.assertIn("最新一次", self.page.lbl_db.text())


class MapViewTest(unittest.TestCase):
    def setUp(self):
        self.app = QApplication.instance() or QApplication([])
        self.map = RecMapView()
        self.map.resize(100, 100)

    def test_grid_only_returns_the_box(self):
        # 10×10 的格网（间距 10）；框住左下角 0..30 时只剩 4×4 个点
        pts = [(float(c * 10), float(r * 10)) for r in range(10) for c in range(10)]
        self.map.set_points(pts, [], [])
        self.assertEqual(sum(len(g) for _, g in self.map._visible()), 100)
        self.map.view = (0, 30, 0, 30)
        self.assertEqual(sum(len(g) for _, g in self.map._visible()), 16)

    def test_point_size_redraws(self):
        self.map.set_points([(0.0, 0.0)], [], [])
        self.map.set_point_size(5)
        self.assertEqual(self.map.point_size, 5)
        self.map.set_point_size(0)                 # 小于 1 按 1 算
        self.assertEqual(self.map.point_size, 1)


class MapTest(unittest.TestCase):
    def test_split(self):
        # (0, 12.5) 早先出现过 → 对得上；(5, 37.5) 库里没有 → 对不上
        old, match, miss = split([(1, 0.0, 12.5), (1, 0.0, 25.0),
                                  (2, 0.0, 12.5), (2, 5.0, 37.5)], 2)
        self.assertEqual(old, [(0.0, 12.5), (0.0, 25.0)])
        self.assertEqual(match, [(0.0, 12.5)])
        self.assertEqual(miss, [(5.0, 37.5)])

    def test_render(self):
        # 视图框 (0,10,0,10) 占满 11×11；黄在下、蓝在上、红在右边
        img = render_image([(_OLD, [(0, 0)]), (_OK, [(0, 10)]), (_BAD, [(10, 0)])],
                           (0, 10, 0, 10), 11, 11)
        self.assertEqual(img.format(), QImage.Format_RGB32)
        self.assertEqual(img.pixel(0, 10), qRgb(0xfa, 0xc1, 0x1b))   # 早先的黄点
        self.assertEqual(img.pixel(0, 0), qRgb(0x60, 0xa5, 0xfa))    # 这次的蓝点（北在上）
        self.assertEqual(img.pixel(10, 10), qRgb(0xf8, 0x71, 0x71))  # 对不上的红点
        self.assertEqual(img.pixel(5, 5), _BG)    # 空白处是底色

    def test_point_size(self):
        # size=3：点画成以它为中心的 3×3 方块，贴边的裁到画面内
        img = render_image([(_OLD, [(0, 10)])], (0, 10, 0, 10), 11, 11, size=3)
        y = qRgb(0xfa, 0xc1, 0x1b)
        for dy in (0, 1):
            for dx in (0, 1):
                self.assertEqual(img.pixel(dx, dy), y)
        self.assertEqual(img.pixel(2, 2), _BG)

    def test_view_fills_frame(self):
        # 东西很长、南北很窄的框也要铺满整幅：东西南北各算各的比例，不居中留白
        img = render_image([(_OLD, [(100, 10), (0, 0)])], (0, 100, 0, 10), 11, 11)
        self.assertEqual(img.pixel(10, 0), qRgb(0xfa, 0xc1, 0x1b))   # 东最大北最大 → 最右上
        self.assertEqual(img.pixel(0, 10), qRgb(0xfa, 0xc1, 0x1b))   # 东最小北最小 → 最左下

    def test_view_clips_and_degenerate(self):
        # 框外的点不画，框内的点铺到边
        img = render_image([(_OLD, [(10, 20), (0, 5), (0, 0), (50, 20)])], (0, 10, 5, 20), 11, 11)
        self.assertEqual(img.pixel(10, 0), qRgb(0xfa, 0xc1, 0x1b))
        self.assertEqual(img.pixel(0, 10), qRgb(0xfa, 0xc1, 0x1b))
        self.assertEqual(img.pixel(5, 5), _BG)
        # 所有点重合也要有视图框，不能除零
        self.assertEqual(fit_view([(3.0, 3.0)], []), (3.0, 4.0, 3.0, 4.0))