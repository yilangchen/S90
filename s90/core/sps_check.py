"""
sps_check.py —— 检查实测炮点 SPS（移植自原版 Form1.vb 的 Button2_Click）

只要给出实测 SPS 路径和项目参数就能跑，不需要线束范围、也不读 RPS
（原版这段检查同样只用 SPS）。结果写到 <sps 所在目录>/CheckSPS_Allresult/：

    result.txt        分类报告（原版 file 1）
    infill.sps        infill 炮点的 S 记录（原版 file 2）
    infill all.sps    infill 炮点的解析行（原版 file 3）
    WrongOffset.sps   各类问题记录，行尾 1~5 标明是哪一项检查挑出来的（原版 file 4）
"""

import os

from s90.core.sps_utils import read_lines, vb_str, vb_val

GRID = 12.5                     # 炮点网格步长（m），原版硬编码
OUT_DIR = "CheckSPS_Allresult"

# 原版字面量，空格数逐字符还原
_R_MID = ".00  1" + " " * 23    # 长 29
_S_MID = ".00  1V2" + " " * 21  # 长 29

# 检查要用到的参数（SWSL/SWSP/SWPEasting/SWPNorthing/SLInterval/MaxOffset
# 本来就是必需项，MinSP/MaxSP/MaxSL 在 schema 里是可选，这里缺了就明确报错）
_NEEDED = ("SWSL", "SWSP", "SWPEasting", "SWPNorthing",
           "SLInterval", "MaxOffset", "MinSP", "MaxSP", "MaxSL")


def _r_rec(a, b, corx, cory, flag):
    """原版第 4 个文件里的 R 记录；flag 是 1~5，标明由哪一项检查挑出。"""
    return "R  " + vb_str(a) + ".00  " + vb_str(b) + _R_MID + corx + " " + cory + " " + flag


def _s_rec(realsl, realsp, corx, cory, tail=""):
    return ("S  " + vb_str(realsl) + ".00  " + vb_str(realsp) + _S_MID
            + corx + " " + cory + " " * 15 + tail)


def _row(rec):
    """报告里的一行：8 个字段逗号分隔（对应原版 allline 的字符串）。"""
    realsl, realsp, sl1, sp1, corx, cory, inline, cross = rec
    return "%s,%s,%s,%s,%s,%s,%s,%s" % (vb_str(realsl), vb_str(realsp), vb_str(sl1),
                                        vb_str(sp1), corx, cory,
                                        vb_str(inline), vb_str(cross))


def _header(title):
    return "-" * 24 + title + "-" * 23


# 各检查项的标题（原版字面量）。UI 按这些 key 取分项计数。
SEC_REPEAT = "Repeat sps list"
SEC_GRID = "VPs Not in Grid"
SEC_BOUNDARY = "VPs out of boundary"
SEC_INTERVAL = "Interval less than 50m"
SEC_ORIG_REPEAT = "Original Repeat sps list"
SEC_NOT_DESIGNED = "Not designed Station Number"
SEC_INFILL_ON_POINT = "Infill to original point"
SEC_STATISTIC = "Statistic"
SEC_WRONG_OFFSET = "Wrong offset"

# (key, 中文标签) —— UI 小卡片按这个顺序显示
CHECK_ITEMS = [
    (SEC_REPEAT, "重复炮点"),
    (SEC_GRID, "不在网格上"),
    (SEC_BOUNDARY, "超出工区范围"),
    (SEC_INTERVAL, "点距过密"),
    (SEC_ORIG_REPEAT, "设计号重复"),
    (SEC_NOT_DESIGNED, "非设计点号"),
    (SEC_INFILL_ON_POINT, "infill点"),
    (SEC_WRONG_OFFSET, "偏移交叉"),
]


def check_sps(sps_file, params):
    """检查实测 SPS。返回统计字典；参数缺失或文件读不了时抛 ValueError / OSError。"""
    missing = [k for k in _NEEDED if not str(params.get(k, "")).strip()]
    if missing:
        raise ValueError("检查 SPS 需要参数：" + "、".join(missing))

    origin_line = vb_val(params["SWSL"])
    origin_point = vb_val(params["SWSP"])
    origin_x = vb_val(params["SWPEasting"])
    origin_y = vb_val(params["SWPNorthing"])
    sl_int = int(vb_val(params["SLInterval"]))
    min_sp, max_sp = int(vb_val(params["MinSP"])), int(vb_val(params["MaxSP"]))
    offset_max = vb_val(params["MaxOffset"])
    if sl_int < 1:
        raise ValueError("SLInterval 必须大于 0")

    # 工区范围：炮线 SWSL（起算炮线）～MaxSL，炮点 MinSP～MaxSP
    min_line, max_line = origin_line, vb_val(params["MaxSL"])
    min_sp, max_sp = int(vb_val(params["MinSP"])), int(vb_val(params["MaxSP"]))

    # 原版 Originalvp()：MinSP..MaxSP 步长 SLInterval 的炮点号集合
    designed = set(range(min_sp, max_sp + 1, sl_int))

    out_dir = os.path.join(os.path.dirname(sps_file), OUT_DIR)
    os.makedirs(out_dir, exist_ok=True)

    # ---- 一次性读入并预解析（字段位置与 preplan.py 一致）----
    records = []
    for line in read_lines(sps_file):
        if not line.startswith("S"):
            continue
        sl1 = vb_val(line[1:11])
        sp1 = vb_val(line[11:21])
        corx = line[47:55]      # 原文保留：原版直接拼原始字段再补 ".00"
        cory = line[56:65]
        realsl = (vb_val(cory) - origin_y) / GRID + origin_line
        realsp = (vb_val(corx) - origin_x) / GRID + origin_point
        records.append((realsl, realsp, sl1, sp1, corx, cory,
                        (realsp - sp1) * GRID, (realsl - sl1) * GRID))

    rep, bad, infill_sps, infill_all = [], [], [], []
    counts, spans = {}, {}             # counts=行数；spans=result.txt 里的行区间，UI 点开时切片
    open_sec, sec_start = [None], [0]     # 闭包可变状态：当前节标题与起始行号

    def section(title):
        """开一节；下一节开始时回填上一节写进去的行数（不含节头两行）。"""
        if open_sec[0] is not None:
            counts[open_sec[0]] = len(rep) - sec_start[0] - 2
            spans[open_sec[0]] = (sec_start[0], len(rep))
        open_sec[0], sec_start[0] = title, len(rep)
        rep.append("")
        rep.append(_header(title))

    # ---- 1. 同一实际位置上的重复炮点 ----
    section(SEC_REPEAT)
    by_pos = {}
    for rec in records:
        by_pos.setdefault((rec[0], rec[1]), []).append(rec)
    for group in by_pos.values():
        if len(group) > 1:
            for rec in group:
                rep.append(_row(rec))
                bad.append(_r_rec(rec[2], rec[3], rec[4], rec[5], "1"))

    # ---- 2. 不在 12.5m 网格上的炮点 ----
    section(SEC_GRID)
    for rec in records:
        if (rec[0] - origin_line) % 1 != 0 or (rec[1] - origin_point) % 1 != 0:
            rep.append(_s_rec(rec[0], rec[1], rec[4], rec[5]))

    # ---- 3. 炮线 / 炮点号超出工区范围 ----
    section(SEC_BOUNDARY)
    occupied = set()
    for rec in records:
        if (rec[0] < min_line or rec[0] > max_line
                or rec[1] < min_sp or rec[1] > max_sp):
            rep.append(_row(rec))
        else:
            occupied.add((int(round(rec[0] - origin_line)), int(round(rec[1] - origin_point))))

    # ---- 4. 相邻炮点间距过密 ----
    section(SEC_INTERVAL)
    for i, j in sorted(occupied):
        if (i, j + 2) in occupied:
            a, b = i + origin_line, j + origin_point
            x, y = j * GRID + origin_x, i * GRID + origin_y
            rep.append("%s  %s  %s  %s" % (vb_str(a), vb_str(b), vb_str(x), vb_str(y)))
            bad.append(_r_rec(a, b, vb_str(x), vb_str(y), "2"))

    # ---- 5. 同一设计炮线/炮点号的重复 ----
    section(SEC_ORIG_REPEAT)
    by_des = {}
    for rec in records:
        by_des.setdefault((rec[2], rec[3]), []).append(rec)
    for group in by_des.values():
        if len(group) > 1:
            for rec in group:
                rep.append(_row(rec))
                bad.append(_r_rec(rec[2], rec[3], rec[4], rec[5], "3"))

    # ---- 6. 炮点号不在 MinSP + n*SLInterval 上 ----
    section(SEC_NOT_DESIGNED)
    for rec in records:
        #if (rec[2] - min_sp) % sl_int != 0:
        if (rec[2] - min_sp) % 2 != 0:
            rep.append(_row(rec))

    # ---- 7. infill 点 ----
    section(SEC_INFILL_ON_POINT)
    for rec in records:
        if rec[7] != 0:
            rep.append(_row(rec))
            bad.append(_r_rec(rec[2], rec[3], rec[4], rec[5], "4"))

    # ---- 8. 分类计数 ----
    section(SEC_STATISTIC)
    ovp = off1 = off2 = infill = over2 = 0
    for rec in records:
        inline, cross = rec[6], rec[7]
        if inline == 0 and cross == 0:
            ovp += 1
        if 0 < abs(inline) <= offset_max / 2 and cross == 0:
            off1 += 1
        if abs(inline) > 100 and abs(inline) <= offset_max and cross == 0:
            off2 += 1
        if abs(inline) > offset_max or cross != 0:
            infill += 1
            infill_sps.append(_s_rec(rec[0], rec[1], rec[4], rec[5]))
            infill_all.append(_row(rec))
        if abs(inline) > offset_max and cross == 0:
            over2 += 1          # 原版只打印这些行、不计数，这里补上计数
            rep.append(_s_rec(rec[0], rec[1], rec[4], rec[5], "offset >2 salvo"))

    # ---- 9. 同一炮线上写的炮点号往回走（原版比的是 field3 = sp1）----
    section(SEC_WRONG_OFFSET)
    cand = [rec for rec in records if abs(rec[6]) <= offset_max and rec[7] == 0]
    cand.sort(key=lambda rec: (rec[0], rec[1]))   # 原版按字符串排序，这里按数值排，结果一致且不会串线
    for prev, cur in zip(cand, cand[1:]):
        if prev[0] == cur[0] and cur[3] < prev[3]:
            rep.append(_row(prev))
            rep.append(_row(cur))
            rep.append("")
            bad.append(_r_rec(prev[2], prev[3], prev[4], prev[5], "5"))
            bad.append(_r_rec(cur[2], cur[3], cur[4], cur[5], "5"))

    # 先回填最后一节，再追加统计行——否则统计行会被算进最后一节的计数
    if open_sec[0] is not None:
        counts[open_sec[0]] = len(rep) - sec_start[0] - 2
        spans[open_sec[0]] = (sec_start[0], len(rep))

    # ---- 统计 ----
    rep.append("")
    rep.append("Total VPs for check : %d" % len(records))
    rep.append("Original VPs : %d" % ovp)
    rep.append("Offset VPs less 50m : %d" % off1)
    rep.append("Offset VPs more 200m : %d" % off2)
    rep.append("Infill VPs : %d" % infill)
    rep.append("Offset VPs > 2 salvo : %d" % over2)

    # 报表用 UTF-8（含中文说明）；三个 .sps 用 latin-1，与源文件逐字节一致
    for name, lines, enc in (("result.txt", rep, "utf-8"),
                             ("infill.sps", infill_sps, "latin-1"),
                             ("infill all.sps", infill_all, "latin-1"),
                             ("WrongOffset.sps", bad, "latin-1")):
        with open(os.path.join(out_dir, name), "w", encoding=enc, newline="") as f:
            f.write("".join(line + "\r\n" for line in lines))

    return {"output_dir": out_dir,
            "result_file": os.path.join(out_dir, "result.txt"),
            "total": len(records), "original": ovp,
            "offset_half": off1, "offset_far": off2, "infill": infill,
            "over2": over2,      # 偏移 > 2 炮线长度（原版没有这个计数器）
            # 每项检查挑出的记录数（key 见 CHECK_ITEMS）
            "counts": {k: counts.get(k, 0) for k, _ in CHECK_ITEMS},
            # 每项在 result.txt 里的行区间（含节头两行）
            "spans": spans}