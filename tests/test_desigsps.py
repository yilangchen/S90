"""
test_desigsps.py —— DesignSPS 页的自检（不启 Qt，只测纯逻辑与字段表）

跑法：uv run python -m unittest discover -s tests -t .
"""

import os
import tempfile
import unittest

from s90.core.designsps import GEOMETRY_WAS15, derive, run_design
from s90.core.sps_utils import x_line
from s90.ui.ui_desigsps import DISTANCE_KEYS, GEOMETRIES, GROUPS, increce_line


class IncreceLineTest(unittest.TestCase):
    """米 → 号增量：1 号 = 12.5m。"""

    def test_exact_multiples(self):
        self.assertEqual(increce_line("接收线距", "125"), ("接收线距 125 m → 号增量 10", False))
        self.assertEqual(increce_line("接收点距", "25"), ("接收点距 25 m → 号增量 2", False))
        self.assertEqual(increce_line("炮点距", "100"), ("炮点距 100 m → 号增量 8", False))

    def test_non_multiple_warns(self):
        # VB 里这四个是 Integer，除不尽会悄悄四舍五入 —— 必须亮出来
        s, bad = increce_line("接收线距", "101")
        self.assertIn("号增量 8", s)
        self.assertIn("不是 12.5 的整数倍", s)
        self.assertTrue(bad)

    def test_blank_is_silent(self):
        self.assertEqual(increce_line("炮线距", "   "), (None, False))

    def test_not_a_number_warns(self):
        s, bad = increce_line("炮线距", "abc")
        self.assertIn("不是数字", s)
        self.assertTrue(bad)


class FieldSpecTest(unittest.TestCase):
    """字段表：key 不能重名，间距那四个必须都在表里。"""

    def _all(self):
        return [(k, kind) for _, items in GROUPS for (k, _lbl, kind, _hint) in items]

    def test_keys_unique(self):
        keys = [k for k, _ in self._all()]
        self.assertEqual(len(keys), len(set(keys)), "字段 key 重名：%s" % keys)

    def test_distance_keys_are_real_fields(self):
        kinds = dict(self._all())
        for _name, key in DISTANCE_KEYS:
            self.assertIn(key, kinds, "DISTANCE_KEYS 里的 %s 不在 GROUPS 里" % key)

    def test_one_combo_and_path(self):
        kinds = [kind for _k, kind in self._all()]
        self.assertEqual(kinds.count("combo"), 1)
        self.assertEqual(kinds.count("path"), 1)

    def test_geometries(self):
        self.assertEqual(GEOMETRIES, ["WAS-1", "WAS-1.5"])



# ---------------------------------------------------------------------------
# 推导与生成（不启 Qt，纯跑 s90/core/designsps.py）
# ---------------------------------------------------------------------------

def _params(**over):
    """一小块工区，秒级能跑完，够验证格式与分段。"""
    p = dict(geometry=GEOMETRY_WAS15, prefix="TST", out_dir=tempfile.mkdtemp(),
             Oline=100, Opoint=1000, Ox=1000.0, Oy=5000.0,
             RLInterval=100, RPInterval=25, SLInterval=25, SPInterval=100,
             Spread=4, Channel=8, FirstSwath=10,
             Xmin=1000, Xmax=2000, Ymin=5000, Ymax=5600)
    p.update(over)
    return p


class DeriveTest(unittest.TestCase):
    def test_ranges(self):
        d = derive(_params())
        self.assertEqual((d["Rlineincrece"], d["Rpointincrece"],
                          d["Slineincrece"], d["Spointincrece"]), (8, 2, 2, 8))
        self.assertEqual((d["FirstRline"], d["LastRline"]), (84, 164))
        self.assertEqual((d["FirstSpoint"], d["LastSpoint"]), (996, 1080))
        self.assertEqual((d["FirstSline"], d["LastSline"]), (77, 171))
        self.assertEqual((d["FirstRpoint"], d["LastRpoint"]), (997, 1079))
        self.assertEqual((d["FirstSwath"], d["LastSwath"], d["Swaths"]), (10, 21, 12))

    def test_missing_key_raises(self):
        p = _params()
        p.pop("Oy")
        with self.assertRaises(ValueError):
            derive(p)          # 原 VB 缺 key 静默留 0，这里必须挡掉

    def test_bad_geometry(self):
        with self.assertRaises(ValueError):
            derive(_params(geometry="WAS-2"))

    def test_interval_not_multiple_warns(self):
        w = derive(_params(RLInterval=101))["warnings"]
        self.assertTrue(any("不是 12.5 的整数倍" in x for x in w))

    def test_odd_spread_warns(self):
        w = derive(_params(Spread=5))["warnings"]
        self.assertTrue(any("Spread 5 是奇数" in x for x in w))

    def test_shot_origin_defaults_to_receiver(self):
        d = derive(_params())          # SOx / SOpoint 留空
        self.assertEqual((d["SOx"], d["SOpoint"]), (d["Ox"], d["Opoint"]))


class RunTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.r = run_design(_params(out_dir=self.dir))

    def _first(self, name):
        with open(os.path.join(self.r["sps_dir"], name), newline="") as f:
            return f.read().split("\r\n")[0]

    def test_files(self):
        for name in ("10.sps", "10.xps", "10.rps"):
            self.assertTrue(os.path.isfile(os.path.join(self.r["sps_dir"], name)), name)
        for name in ("TST_sv_src_preplan.txt", "TST_sv_rec_preplan.txt",
                     "TST_sv_pplan_doc.txt"):
            self.assertTrue(os.path.isfile(os.path.join(self.r["dss_dir"], name)), name)

    def test_sps_record_shape(self):
        # 一位小数坐标、V 码后 21 空格、行尾 15 空格 —— 照 VB 字面量还原
        self.assertEqual(self._first("10.sps"),
                         "S  109.00  996.00  1V2" + " " * 21
                         + "950.0" + " " + "5112.5" + " " * 15)

    def test_rps_record_shape(self):
        line = self._first("10.rps")
        self.assertTrue(line.startswith("R  84.00  997.00  1G1" + " " * 21))
        self.assertTrue(line.endswith("4800.0" + " " * 15))

    def test_xps_is_80_columns(self):
        with open(os.path.join(self.r["sps_dir"], "10.xps"), newline="") as f:
            lines = [x for x in f.read().split("\r\n") if x]
        self.assertTrue(all(len(x) == 80 for x in lines), "XPS 每行必须 80 列")

    def test_no_h00_header(self):
        # 设计侧没有 H00 头（run_preplan 的输出才有），别混
        with open(os.path.join(self.r["sps_dir"], "10.sps"), newline="") as f:
            self.assertFalse(f.read().startswith("H00"))

    def test_first_swath_is_high_row_only(self):
        # 大滚进段只有前排 H（1V2），没有中排 / 后排
        with open(os.path.join(self.r["sps_dir"], "10.sps"), newline="") as f:
            body = f.read()
        self.assertIn("1V2", body)
        self.assertNotIn("1V1", body)
        self.assertNotIn("1V3", body)

    def test_cancel_stops(self):
        n = [0]

        def cancel():
            n[0] += 1
            return n[0] >= 3

        r = run_design(_params(out_dir=self.dir), cancel=cancel)
        self.assertEqual(r["stopped_at"], 12)      # SW10、SW11 写完，SW12 停


class XpsInfillTest(unittest.TestCase):
    """XPS 道号和 preplan 的 infill 逐线算法一致：lchannel = fchannel + (xpslrp - xpsfrp) / 2。"""

    def test_rpi4_channel_recurrence(self):
        # RPointincrece = 4：xpsfrp 993、xpslrp 1007，每条线 15 个点 → 1..8, 9..16
        d = tempfile.mkdtemp()
        r = run_design(_params(out_dir=d, RPInterval=50))
        with open(os.path.join(r["sps_dir"], "10.xps"), newline="") as f:
            lines = f.read().split("\r\n")
        self.assertEqual((lines[0][37:43].strip(), lines[0][43:48].strip()), ("1", "8"))
        self.assertEqual((lines[1][37:43].strip(), lines[1][43:48].strip()), ("9", "16"))


class XLineTest(unittest.TestCase):
    """preplan.py 与 designsps.py 共用这一份，逐字符不能变。"""

    def test_layout(self):
        want = ("X" + " " * 16 + "    109.00" + "    996.00"
                + "     1" + "    4" + "1"
                + "     84.00" + "    997.00" + "   1003.00" + "1")
        self.assertEqual(len(want), 80)
        self.assertEqual(x_line(109, 996, 1, 4, 84, 997, 1003), want)
        # preplan 里道号按 Double 算，整数不能带 ".0"
        self.assertEqual(x_line(109, 996, 1.0, 4.0, 84, 997, 1003), want)

if __name__ == "__main__":
    unittest.main()