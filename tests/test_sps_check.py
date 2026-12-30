"""sps_check 的自检：造一个已知有问题的 SPS，核对统计和逐字符输出格式。

跑：python -m unittest discover -s tests
"""

import os
import tempfile
import unittest

from s90.core.sps_check import CHECK_ITEMS, check_sps, _header

PARAMS = {"SWSL": "100", "SWSP": "2000", "SWPEasting": "0", "SWPNorthing": "0",
          "SLInterval": "8", "MaxOffset": "200", "MinSP": "2000", "MaxSP": "2008",
          "MaxSL": "200"}


def sps_line(sl1, sp1, corx, cory):
    """按 SPS 固定列宽造一行：首列 S、1..11 炮线、11..21 炮点、47..55 东坐标、56..65 北坐标。"""
    chars = ["S"] + [" "] * 79
    for value, start, width in ((sl1, 1, 10), (sp1, 11, 10), (corx, 47, 8), (cory, 56, 9)):
        text = str(value).rjust(width)
        chars[start:start + len(text)] = list(text)
    return "".join(chars)


# 七条炮点：两条正常、一条位置重复、一条 inline 偏移 12.5、一条不在网格上、
# 一条 crossline 偏移、一条炮线超出 MaxSL
SHOTS = [(100, 2000, 0, 0),
         (101, 2008, 100, 12.5),
         (100, 2000, 0, 0),
         (102, 2000, 12.5, 25),
         (103, 2000, 15, 37.5),
         (104, 2008, 100, 62.5),
         (250, 2000, 0, 1875)]


class CheckSpsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        sps = os.path.join(self.tmp.name, "MES.S")
        with open(sps, "w", encoding="latin-1", newline="") as f:
            f.write("".join(sps_line(*s) + "\r\n" for s in SHOTS))
        self.result = check_sps(sps, PARAMS)

    def test_statistics(self):
        self.assertEqual(self.result["total"], 7)
        self.assertEqual(self.result["original"], 4)     # 第 1、2、3、7 条（重复的那条也计入）
        self.assertEqual(self.result["offset_half"], 2)  # inline 12.5 / 15
        self.assertEqual(self.result["offset_far"], 0)
        self.assertEqual(self.result["infill"], 1)       # 第 6 条 crossline 偏移

    def test_out_of_bounds_line_is_caught(self):
        # 第 7 条 realsl=250 > MaxSL=200，只有这一条落在「超出工区范围」里
        text = self.read("result.txt", "utf-8")
        section = text.split(_header("VPs out of boundary"))[1] \
                       .split(_header("Interval less than 50m"))[0]
        rows = [ln for ln in section.split("\r\n") if ln.strip()]
        self.assertEqual(len(rows), 1)
        self.assertTrue(rows[0].startswith("250,2000,"))

    def test_offset_regression_is_caught(self):
        """同一物理炮线上、按实际位置排好序后写的炮点号往回走 —— 原版「Wrong offset」。"""
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        sps = os.path.join(tmp.name, "ORD.S")
        # 两条都落在炮线 100 上、crossline 偏移为 0，inline 偏移 ±100：
        #   (100, 2008, 100, 0) → 实际位置 2008，写的炮点号 2000
        #   (100, 2000, 0, 0)   → 实际位置 2000，写的炮点号 2008
        # 按实际位置排序后 2000 在前、2008 在后，写的炮点号却往回走
        with open(sps, "w", encoding="latin-1", newline="") as f:
            f.write(sps_line(100, 2000, 100, 0) + "\r\n")
            f.write(sps_line(100, 2008, 0, 0) + "\r\n")
        r = check_sps(sps, PARAMS)
        # newline="" 才不会被换成 \n，能按原版的 \r\n 切
        with open(r["result_file"], encoding="utf-8", newline="") as f:
            text = f.read()
        rows = [ln for ln in text.split(_header("Wrong offset"))[1]
                .split("Total VPs")[0].split("\r\n") if ln.strip()]
        self.assertEqual(len(rows), 2)                    # 一对 = 两条记录

    def read(self, name, encoding):
        with open(os.path.join(self.result["output_dir"], name),
                  encoding=encoding, newline="") as f:
            return f.read()

    def test_every_section_is_reported(self):
        with open(self.result["result_file"], encoding="utf-8") as f:
            text = f.read()
        for title in ("Repeat sps list", "VPs Not in Grid", "VPs out of boundary",
                      "Interval less than 50m", "Original Repeat sps list",
                      "Not designed Station Number", "Infill to original point",
                      "Statistic", "Wrong offset"):
            self.assertIn(_header(title), text)

    def test_header_matches_vb_literal(self):
        self.assertEqual(_header("Repeat sps list"),
                         "------------------------Repeat sps list-----------------------")

    def test_record_format_is_character_exact(self):
        # 第 6 条：crossline 偏移、落在设计点上 —— infill.sps 里的 S 记录
        infill = self.read("infill.sps", "latin-1").split("\r\n")[0]
        self.assertEqual(infill, "S  105.00  2008.00  1V2                     "
                                 "     100      62.5               ")
        # WrongOffset.sps 里同一条的 R 记录，行尾 4 = 「infill 落在设计点」
        bad = [ln for ln in self.read("WrongOffset.sps", "latin-1").split("\r\n")
               if ln.endswith(" 4")][0]
        self.assertEqual(bad, "R  104.00  2008.00  1                       "
                              "     100      62.5 4")

    def test_per_item_counts(self):
        # UI 小卡片按 CHECK_ITEMS 取这些计数
        self.assertEqual(self.result["counts"]["Repeat sps list"], 2)
        self.assertEqual(self.result["counts"]["VPs out of boundary"], 1)
        self.assertEqual(self.result["counts"]["Interval less than 50m"], 0)
        # 夹具里炮点号都是 2000 + n*8，不该有「非设计点号」
        self.assertEqual(self.result["counts"]["Not designed Station Number"], 0)
        self.assertEqual(set(self.result["counts"]), {k for k, _ in CHECK_ITEMS})

    def test_not_designed_station_uses_point_and_interval(self):
        # 炮点号 2004 = MinSP + 4，不在 MinSP + n*SLInterval（8）上；炮线 101 是奇数，
        # 旧代码拿炮线 % 2 判断，这里必须只报这一条
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        sps = os.path.join(tmp.name, "ND.S")
        with open(sps, "w", encoding="latin-1", newline="") as f:
            f.write(sps_line(101, 2004, 0, 0) + "\r\n")
            f.write(sps_line(101, 2008, 0, 0) + "\r\n")
        r = check_sps(sps, PARAMS)
        self.assertEqual(r["counts"]["Not designed Station Number"], 1)

    def test_missing_param_is_reported(self):
        with self.assertRaises(ValueError) as ctx:
            check_sps(os.path.join(self.tmp.name, "MES.S"), {"SWSL": "100"})
        self.assertIn("MinSP", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()