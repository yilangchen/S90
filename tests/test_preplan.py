"""run_preplan 的自检：取消在 swath 边界停下、没处理任何 swath 时统计表不除以零。

跑：python -m unittest discover -s tests
"""

import os
import tempfile
import unittest

from s90.core.preplan import run_preplan

PARAMS = {
    "SWSL": "100", "SWSP": "2000", "SWPEasting": "0", "SWPNorthing": "0",
    "RLInterval": "8", "RLChannel": "16", "RLSpreadinOneSW": "54",
    "MinRL": "100", "MaxRL": "400", "MinRP": "1900", "MaxRP": "2100",
    "SLInterval": "2", "MaxOffset": "200", "MinSW": "5000", "MaxSW": "5100",
    "MaxSL": "400", "MinSP": "1900", "MaxSP": "2100",
}


class RunPreplanCancelTest(unittest.TestCase):
    def test_cancel_on_first_swath_and_zero_stats(self):
        with tempfile.TemporaryDirectory() as d:
            sps = os.path.join(d, "MES.S")
            rps = os.path.join(d, "RPS.R")
            open(sps, "w").close()
            open(rps, "w").close()
            design = os.path.join(d, "design")
            os.makedirs(design)
            for sw in (5000, 5001):
                for ext in (".sps", ".xps", ".rps"):
                    open(os.path.join(design, "%d%s" % (sw, ext)), "w").close()
            params = dict(PARAMS, Path=design)

            r = run_preplan(5000, 5001, sps, rps, params=params, cancel=lambda: True)

            self.assertEqual(r["stopped_at"], 5000)
            self.assertEqual(r["total_pre"], 0)
            with open(r["statfile"], encoding="utf-8") as f:
                text = f.read()
            self.assertIn("Theoretical Points", text)
            self.assertIn("0.00%", text)


if __name__ == "__main__":
    unittest.main()
