"""
test_desigsps.py —— DesignSPS 页的自检（不启 Qt，只测纯逻辑与字段表）

跑法：uv run python -m unittest discover -s tests -t .
"""

import unittest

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


if __name__ == "__main__":
    unittest.main()