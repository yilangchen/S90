"""
sps_utils.py —— 工具函数 + 参数读取 + SPS 格式常量

本模块对应原 Form1.vb 的：
  - Form1_Load  中的参数文件读取
  - 各 PrintLine 中的字符串字面量（固定列宽，必须逐字符一致）
  - VB 的 Val() / CStr() 行为模拟
"""

import os
import re

# ---------------------------------------------------------------------------
# 参数文件路径（对应原 Form1_Load 里的 licPath）
# ---------------------------------------------------------------------------

def parameter_file_path():
    """返回参数文件完整路径：%APPDATA%\\Shooting preplan support\\parameter_NIBANB5.txt"""
    appdata = os.environ.get('APPDATA', '')
    return os.path.join(appdata, 'Shooting preplan support', 'NIBANB5.txt')


def load_parameters():
    """读取参数文件，返回 dict（key -> 原始字符串 value）与文件路径。

    参数文件格式：每行 "Key,Value"，与 Form1_Load 的解析一致。
    """
    path = parameter_file_path()
    if not os.path.exists(path):
        raise FileNotFoundError("Please setting parameter: " + path)

    params = {}
    with open(path, 'r', encoding='latin-1', newline='') as f:
        for line in f:
            line = line.rstrip('\r\n')
            parts = line.split(',')
            if len(parts) >= 2:
                params[parts[0].strip()] = parts[1].strip()
    return params, path


# ---------------------------------------------------------------------------
# VB 数值/字符串行为模拟
# ---------------------------------------------------------------------------

_VB_NUM_RE = re.compile(r'\s*[+-]?(\d+\.?\d*|\.\d+)([eE][+-]?\d+)?')


def vb_val(s):
    """模拟 VB 的 Val()：解析字符串开头的数值，返回 float。

    VB Val() 会跳过前导空白、解析可选符号/数字/小数点/科学计数法，
    遇到非法字符即停止；空串返回 0。

    性能：绝大多数输入是合法数字字符串，先走 float() 快路径（C 实现），
    失败时再回退到预编译正则，避免每条记录都跑一次 re.match。
    """
    if isinstance(s, str):
        t = s.lstrip()
        if not t:
            return 0.0
        c = t[0]
        if c.isdigit() or c in '+-.':
            try:
                return float(t)
            except ValueError:
                pass
        else:
            return 0.0
    m = _VB_NUM_RE.match(s)
    if m:
        return float(m.group(0))
    return 0.0


def vb_str(x):
    """模拟 VB 的 CStr(Double) 用于 & 字符串连接：整数值去掉小数点。

    例：29241.0 -> "29241"；12.5 -> "12.5"；6.25 -> "6.25"。
    """
    if isinstance(x, float):
        return format(x, '.15g')
    return str(x)


# ---------------------------------------------------------------------------
# 格式化辅助（对应 VB 的 Format$(x, "...")）
# ---------------------------------------------------------------------------

def clng(x):
    """模拟 VB 的 CLng()（四舍五入到整数，银行家舍入）。"""
    return int(round(x))


def fmt2(x):   # Format$(x, "0.00")
    return "%.2f" % x

def fmt1(x):   # Format$(x, "0.0")
    return "%.1f" % x

def fmt4(x):   # Format$(x, "0.0000")
    return "%.4f" % x

# XPS 的 X 记录，固定列宽。preplan.py 与 designsps.py 逐字符共用这一份
# （VB 里两处各有 5 份 / 10 份几乎一样的拷贝）。
def x_line(sl, sp, fchannel, lchannel, xpsrl, xpsfrp, xpslrp):
    # 道号可能是 float（preplan 里按 Double 算），vb_str 保证整数不带 ".0"
    return ("X" + " " * 16
            + (vb_str(sl) + ".00").rjust(10)
            + (vb_str(sp) + ".00").rjust(10)
            + vb_str(fchannel).rjust(6)
            + vb_str(lchannel).rjust(5)
            + "1"
            + (vb_str(xpsrl) + ".00").rjust(10)
            + (vb_str(xpsfrp) + ".00").rjust(10)
            + (vb_str(xpslrp) + ".00").rjust(10)
            + "1")


# ---------------------------------------------------------------------------
# SPS 文件头（80 列）
# ---------------------------------------------------------------------------

H00_LINE = "H00 SPS format version number SPS 2.1;" + " " * 42   # 总长 80


# ---------------------------------------------------------------------------
# 文件读写辅助（模拟 VB 的 FileOpen/PrintLine/LineInput）
# ---------------------------------------------------------------------------

class SpsWriter:
    """模拟 VB 的 PrintLine：每行输出 CRLF 换行（vbCrLf）。"""
    def __init__(self, path):
        self.f = open(path, 'w', encoding='latin-1', newline='')
    def line(self, s):
        self.f.write(s + '\r\n')
    def close(self):
        self.f.close()
    def __enter__(self):
        return self
    def __exit__(self, *exc):
        self.close()


def read_lines(path):
    """读取文本文件所有行（去掉行尾 CR/LF），编码按 VB 的 ANSI 单字节处理。"""
    with open(path, 'r', encoding='latin-1', newline='') as f:
        return [line.rstrip('\r\n') for line in f]
