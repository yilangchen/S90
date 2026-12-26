"""
test_style.py —— 界面令牌自检：QSS 没有漏掉的占位符，两套主题的对比度都够
"""

import unittest

from s90.ui.ui_style import DARK, GLOBAL_QSS, LIGHT, R_CTRL, R_CARD


def _lum(hex):
    r, g, b = [int(hex[i:i + 2], 16) / 255 for i in (1, 3, 5)]

    def f(c):
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4

    return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b)


def _ratio(a, b):
    hi, lo = sorted((_lum(a), _lum(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


class StyleTest(unittest.TestCase):
    def test_qss_has_no_leftover_placeholder(self):
        self.assertNotIn("${", GLOBAL_QSS)
        self.assertNotIn("{BG}", GLOBAL_QSS)      # 令牌名被当成 CSS 值写进去了
        self.assertIn("background: %s;" % LIGHT["BG"], GLOBAL_QSS)

    def test_both_themes_are_readable(self):
        # WCAG AA：界面上真会同时出现的配对都要 4.5:1
        for theme in (LIGHT, DARK):
            for key in ("TEXT", "TEXT_MUTED", "TEXT_OK", "TEXT_WARN", "TEXT_BAD"):
                for bgkey in ("BG", "SURFACE", "SURFACE_ALT"):
                    self.assertGreaterEqual(_ratio(theme[key], theme[bgkey]), 4.5,
                                            "%s on %s" % (theme[key], theme[bgkey]))
            self.assertGreaterEqual(_ratio(theme["ON_ACCENT"], theme["ACCENT"]), 4.5)

    def test_disabled_is_still_legible(self):
        # 禁用控件按 WCAG 1.4.3 豁免，但也要看得出是字，守 4.0:1
        for theme in (LIGHT, DARK):
            self.assertGreaterEqual(_ratio(theme["TEXT_DISABLED"], theme["BG"]), 4.0)

    def test_radii_are_nested(self):
        # 里面的控件比卡片圆角小，视觉上才不会打架
        self.assertLess(int(R_CTRL[:-2]), int(R_CARD[:-2]))


if __name__ == "__main__":
    unittest.main()