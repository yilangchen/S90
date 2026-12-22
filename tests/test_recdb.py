"""recdb 与 Rec 点图的自检：入库两次、核对库里的内容，再核对点图上的颜色。

跑：uv run python -m unittest discover -s tests -t .
"""

import os
import tempfile
import unittest

from PySide6.QtGui import QImage, qRgb

from s90.data import recdb
from s90.data.project_manager import Project
from s90.ui.ui_recmap import render_image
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

    def test_bad_input(self):
        with self.assertRaises(OSError):
            recdb.add_sps(self.project, os.path.join(self.tmp.name, "nope.sps"))
        empty = self._write("empty.sps", [])
        with self.assertRaises(ValueError):
            recdb.add_sps(self.project, empty)


class MapTest(unittest.TestCase):
    def test_render(self):
        # old 两点在同一条竖线上（北 0 和 10），new 一点偏东 5
        img = render_image([(0, 0), (0, 10)], [(5, 10)], w=11, h=11)
        self.assertEqual(img.format(), QImage.Format_RGB32)
        self.assertEqual(img.pixel(2, 10), qRgb(0xfa, 0xc1, 0x1b))   # 早先的黄点
        self.assertEqual(img.pixel(2, 0), qRgb(0xfa, 0xc1, 0x1b))    # 早先的黄点（北在上）
        self.assertEqual(img.pixel(7, 0), qRgb(0x60, 0xa5, 0xfa))    # 这次的蓝点
        self.assertEqual(img.pixel(9, 9), qRgb(0x15, 0x18, 0x1d))    # 空白处是底色