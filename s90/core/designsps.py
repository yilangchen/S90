"""
designsps.py —— 理论设计（预设计），对应原 `Theo SPS Deisgn.vb` 的 Button1_Click

不读任何实测数据，纯按观测系统几何算出「应该怎么放炮」，产出 `run_preplan`
要吃的预设计文件（SPS/<swath>.sps|.xps|.rps）加给 DSS 的三个 txt。
SCR 绘图脚本没做（全是给看图软件排的硬编码偏移，VB :403 的 90 与 :437 的 900 还打架）。

拆成两个函数：derive() 只算不写文件，跑之前用它亮出规模；run_design() 内部先调它。

⚠ 标了 VB 行号的地方是原程序自己不一致的地方，照抄才能和 VB 的输出对得上，
  别顺手「修」——每条都要单独决定（见 CLAUDE.md 的 ⑧）。
"""

import math
import os

from s90.core.sps_utils import SpsWriter, clng, fmt1, fmt2, x_line

GEOMETRY_WAS1 = "WAS-1"
GEOMETRY_WAS15 = "WAS-1.5"
GEOMETRIES = (GEOMETRY_WAS1, GEOMETRY_WAS15)

# 间距（米）→ 号增量。VB 里这四个是 Integer（Theo SPS Deisgn.vb:52），除不尽
# 12.5 会被 CLng 悄悄四舍五入（101m → 8.08 → 8），所以给警告而不是报错。
INTERVALS = (("RLInterval", "接收线距"), ("RPInterval", "接收点距"),
             ("SLInterval", "炮线距"), ("SPInterval", "炮点距"))

# 必填。原 VB 读不到的 key 静默留 0（:62-140 一整串 If 没有 else），
# 那会拿 0 去算坐标——Python 版反过来，缺 key 就报错。
REQUIRED = ("Oline", "Opoint", "Ox", "Oy", "FirstSwath", "Spread", "Channel",
            "Xmin", "Xmax", "Ymin", "Ymax")

PAD15 = " " * 15
PAD21 = " " * 21


def _fix(x):
    """VB 的 Fix()：朝零取整，不是朝下。"""
    return int(x)


def _align(v, origin, step, down):
    """对齐到以 origin 为起点、step 为步长的网格。

    VB :164-190 / :201-227 那 22 行 Fix(...) 分支看着吓人，其实等价于
    floor / ceil 各一句（Fix 朝零取整，靠 ±Rlineincrece 补偿负方向）。
    先按 10 位小数舍一下再取整，免得差一条线。
    """
    t = round((v - origin) / step, 10)
    return int(math.floor(t) if down else math.ceil(t)) * step + origin


def _num(params, key, default=None):
    """读一个数值参数。缺 key / 空串 → default（没给就报错）。"""
    v = params.get(key)
    if v is None or str(v).strip() == "":
        if default is None:
            raise ValueError("缺少参数 %s" % key)
        return default
    try:
        return float(str(v).strip())
    except ValueError:
        raise ValueError("参数 %s 不是数字：%r" % (key, v))


def derive(params):
    """只算不写文件：号增量、四个范围、swath 数、预计规模、警告。

    params 的 key 就是 ui_desigsps.py 的 GROUPS（保存目录、观测系统、起算点、
    间距（米）、排列、工区范围、测量原点）。
    """
    geo = str(params.get("geometry", "")).strip()
    if geo not in GEOMETRIES:
        raise ValueError("观测系统必须是 %s 之一，现在=%r"
                         % ("/".join(GEOMETRIES), params.get("geometry")))
    warn = []

    meters = {}
    for key, name in INTERVALS:
        m = _num(params, key)
        if m <= 0:
            raise ValueError("%s（%s）必须大于 0，现在=%g" % (key, name, m))
        n = clng(m / 12.5)
        if n <= 0:
            raise ValueError("%s（%s）换算成号增量是 0，请填不小于 12.5 的数" % (key, name))
        if abs(m / 12.5 - n) > 1e-9:
            warn.append("%s %g m 不是 12.5 的整数倍，按 CLng 取成 %d 号（%g m）"
                        % (name, m, n, n * 12.5))
        meters[key] = m
    ri = clng(meters["RLInterval"] / 12.5)     # Rlineincrece  接收线号增量
    rpi = clng(meters["RPInterval"] / 12.5)    # Rpointincrece 接收点号增量
    sli = clng(meters["SLInterval"] / 12.5)    # Slineincrece  炮线号增量
    spi = clng(meters["SPInterval"] / 12.5)    # Spointincrece 炮点号增量

    Oline = clng(_num(params, "Oline"))
    Opoint = clng(_num(params, "Opoint"))
    Ox = _num(params, "Ox")
    Oy = _num(params, "Oy")
    Xmin = _num(params, "Xmin"); Xmax = _num(params, "Xmax")
    Ymin = _num(params, "Ymin"); Ymax = _num(params, "Ymax")
    spread = clng(_num(params, "Spread"))          # xpslines
    channel = clng(_num(params, "Channel"))        # Totalchannel
    first_swath = clng(_num(params, "FirstSwath"))
    # 炮点侧起算留空则沿用接收起算（⑦ 第 1 条）
    SOx = _num(params, "SOx", default=Ox)
    SOpoint = clng(_num(params, "SOpoint", default=Opoint))
    BOline = clng(_num(params, "BOline", default=0))
    BOpoint = clng(_num(params, "BOpoint", default=0))
    BOx = _num(params, "BOx", default=0)
    BOy = _num(params, "BOy", default=0)

    if spread <= 0 or channel <= 0:
        raise ValueError("Spread 与总道数必须大于 0")
    if spread % 2:
        warn.append("Spread %d 是奇数：分段判断用 Spread/2，会算出半条线（建议取偶数）" % spread)
    if channel % 4:
        warn.append("总道数 %d 不是 4 的倍数：炮点范围的余量 Totalchannel/4*Rpointincrece 会取整" % channel)

    # ---- 北边界 → 接收线范围（:157-231）----------------------------------------
    line1 = (Ymin - Oy) * ri / meters["RLInterval"] + Oline
    line2 = (Ymax - Oy) * ri / meters["RLInterval"] + Oline
    # 往外扩：WAS-1.5 扩 Spread*3/4 条（:155），WAS-1 扩 Spread/2 条（:173）
    pad = spread / 4 * 3 if geo == GEOMETRY_WAS15 else spread / 2
    FirstRline = _align(clng(line1 - pad * ri + ri), Oline, ri, True)
    LastRline = _align(clng(line2 + pad * ri - ri), Oline, ri, False)

    # ---- 东边界 → 炮点范围（:234-280）------------------------------------------
    point1 = (Xmin - SOx) * spi / meters["SPInterval"] + SOpoint
    point2 = (Xmax - SOx) * spi / meters["SPInterval"] + SOpoint
    slack = channel / 4 * rpi        # 余量不提前取整：VB 是整个表达式算完才赋给 Integer
    p1 = _fix(point1)
    if _fix((p1 - SOpoint) / spi) == (p1 - SOpoint) / spi:
        FirstSpoint = clng(p1 - slack)
    elif p1 < SOpoint:
        u = (SOpoint - p1) / spi
        FirstSpoint = clng(SOpoint - _fix(u) * spi - slack
                           - (0 if u - _fix(u) <= 0.5 else spi))
    else:   # p1 > SOpoint（p1 == SOpoint 时上面第一支必成立）
        v = (p1 - SOpoint) / spi
        FirstSpoint = clng(SOpoint + _fix(v) * spi - slack
                           + (0 if v - _fix(v) < 0.5 else spi))   # ⚠ :254 用 <0.5、:245 用 <=0.5
    w = (_fix(point2) - FirstSpoint) / spi
    # ⚠ :267-272 拿 FirstSpoint 当锚点，改 Xmin 会连带把 Xmax 那端挪一个步长
    LastSpoint = clng(FirstSpoint + _fix(w) * spi + slack
                      + (0 if w - _fix(w) <= 0.5 else spi))

    # ---- 一行推剩下的（:277-282）-----------------------------------------------
    FirstSline = FirstRline - ri + 1
    LastSline = LastRline + ri - 1
    FirstRpoint = FirstSpoint + 1        # 炮点与接收点错开一个 12.5m 步长，不共点
    LastRpoint = LastSpoint - 1
    Lastswath = clng(first_swath + (LastRline - FirstRline) / ri + 1)

    sxmin = (FirstSpoint - SOpoint) * meters["SPInterval"] / spi + SOx
    sxmax = (LastSpoint - SOpoint) * meters["SPInterval"] / spi + SOx
    symin = (FirstSline - Oline) * meters["RLInterval"] / ri + Oy
    symax = (LastSline - Oline) * meters["RLInterval"] / ri + Oy
    perline = (LastSpoint - FirstSpoint) / spi + 1     # 每条炮线的炮点数
    totalsw = Lastswath - first_swath + 1
    totalrp = clng(((LastRpoint - FirstRpoint) / rpi + 1) * ((LastRline - FirstRline) / ri + 1))
    if geo == GEOMETRY_WAS15:
        totalsp = clng((totalsw - spread * 2) * (perline * ri / sli * 3)
                       + 1.5 * spread * (perline * ri / sli * 2))
        fymin = symin + (ri - 1) * meters["SLInterval"] / 2 + (spread / 4 * 3 - 1) * meters["RLInterval"]
        fymax = symax - (ri - 1) * meters["SLInterval"] / 2 - (spread / 4 * 3 - 1) * meters["RLInterval"]
    else:
        totalsp = clng((totalsw - spread / 2) * (perline * ri / sli * 2))
        fymin = symin + (ri - 1) * meters["SLInterval"] / 2 + (spread / 2 - 1) * meters["RLInterval"]
        fymax = symax - (ri - 1) * meters["SLInterval"] / 2 - (spread / 2 - 1) * meters["RLInterval"]
    fxmin = sxmin + channel / 4 * meters["RPInterval"] - meters["SPInterval"] / 2
    fxmax = sxmax - channel / 4 * meters["RPInterval"] + meters["SPInterval"] / 2

    # ---- ⑥ 跑之前挡掉 -----------------------------------------------------------
    if FirstRline < 1:
        raise ValueError("算出的接收线范围 FirstRline=%d < 1，请检查起算点与北边界" % FirstRline)
    if LastSpoint <= FirstSpoint:
        raise ValueError("炮点范围算不出来：LastSpoint=%d 不大于 FirstSpoint=%d" % (LastSpoint, FirstSpoint))
    if totalsw <= 0:
        raise ValueError("swath 数算出来是 %d，请检查北边界" % totalsw)

    return {
        "geometry": geo, "prefix": str(params.get("prefix", "")).strip(),
        "meters": meters,
        "Rlineincrece": ri, "Rpointincrece": rpi, "Slineincrece": sli, "Spointincrece": spi,
        "Oline": Oline, "Opoint": Opoint, "Ox": Ox, "Oy": Oy,
        "SOx": SOx, "SOpoint": SOpoint,
        "BOline": BOline, "BOpoint": BOpoint, "BOx": BOx, "BOy": BOy,
        "Xmin": Xmin, "Xmax": Xmax, "Ymin": Ymin, "Ymax": Ymax,
        "FirstRline": FirstRline, "LastRline": LastRline,
        "FirstSpoint": FirstSpoint, "LastSpoint": LastSpoint,
        "FirstSline": FirstSline, "LastSline": LastSline,
        "FirstRpoint": FirstRpoint, "LastRpoint": LastRpoint,
        "FirstSwath": first_swath, "LastSwath": Lastswath, "Swaths": totalsw,
        "Spread": spread, "Channel": channel,
        "sxmin": sxmin, "sxmax": sxmax, "symin": symin, "symax": symax,
        "fxmin": fxmin, "fxmax": fxmax, "fymin": fymin, "fymax": fymax,
        "totalrp": totalrp, "totalsp": totalsp,
        "warnings": warn,
    }


def _thousands(n):
    """汇总表里 1,234,567 的分位写法（VB :517/:522 那一长串 Fix + Format）。"""
    million = _fix(n / 1000000)
    rest = n - million * 1000000
    thousand = _fix(rest / 1000)
    return "%d,%03d,%03d" % (million, thousand, rest - thousand * 1000)


def _summary_sheet(path, d):
    """人读的 PREPLAN SUMMARY SHEET（VB :474-529）。"""
    lines = []
    add = lines.append
    add("%s (%s) PREPLAN SUMMARY SHEET" % (d["prefix"], d["prefix"]))   # VB 用 Block，改用文件名前缀
    add(""); add("Full Fold Coordinates (Original):"); add("")
    for e, n in ((d["Xmin"], d["Ymax"]), (d["Xmax"], d["Ymax"]),
                 (d["Xmax"], d["Ymin"]), (d["Xmin"], d["Ymin"]), (d["Xmin"], d["Ymax"])):
        add("E%s N%s" % (fmt2(e), fmt2(n)))
    add(""); add("Full Fold Coordinates (Proposed):"); add("")
    for e, n in ((d["fxmin"], d["fymax"]), (d["fxmax"], d["fymax"]),
                 (d["fxmax"], d["fymin"]), (d["fxmin"], d["fymin"]), (d["fxmin"], d["fymax"])):
        add("E%s N%s" % (fmt2(e), fmt2(n)))
    add(""); add("Surface Boundary Coordinates:"); add("")
    for e, n in ((d["sxmin"], d["symax"]), (d["sxmax"], d["symax"]),
                 (d["sxmax"], d["symin"]), (d["sxmin"], d["symin"]), (d["sxmin"], d["symax"])):
        add("E%s N%s" % (fmt2(e), fmt2(n)))
    add("")
    add("Swath Range: %d to %d (%d Swaths)" % (d["FirstSwath"], d["LastSwath"], d["Swaths"]))
    add("")
    add("Source Line Range: %d to %d" % (d["FirstSline"], d["LastSline"]))
    add("")
    add("Receiver Line Range: %d to %d" % (d["FirstRline"], d["LastRline"]))
    add("")
    add("Source Station Range: %d to %d" % (d["FirstSpoint"], d["LastSpoint"]))
    add("")
    add("Receiver Station Range: %d to %d" % (d["FirstRpoint"], d["LastRpoint"]))
    add("")
    sp = d["totalsp"]
    if sp >= 1000000:
        add("Total VPs: " + _thousands(sp))
    elif sp >= 1000:
        add("Total VPs: %d,%03d" % (_fix(sp / 1000), sp - _fix(sp / 1000) * 1000))
    rp = d["totalrp"]
    # ⚠ :533 的标签是从 totalsp 那段拷过来忘了改（写成 "Total VPs:"）——照抄，别顺手修
    if rp >= 1000000:
        add("Total VPs: " + _thousands(rp))
    elif rp >= 1000:
        add("Total Receiver Station: %d,%03d" % (_fix(rp / 1000), rp - _fix(rp / 1000) * 1000))
    add("")
    add("First Source:   %d%d E%s N%s" % (d["FirstSline"], d["FirstSpoint"],
                                          fmt2(d["sxmin"]), fmt2(d["symin"])))
    add("")
    add("First Receiver: %d%d E%s N%s" % (d["FirstRline"], d["FirstRpoint"],
                                          fmt2(d["sxmin"] + d["meters"]["RPInterval"] / 2),
                                          fmt2(d["symin"] + (d["Rlineincrece"] - 1)
                                               * d["meters"]["RPInterval"] / 2)))
    add("")
    add("Survey Origin:  %d%d E%s N%s" % (d["BOline"], d["BOpoint"], fmt2(d["BOx"]), fmt2(d["BOy"])))
    add("")
    with SpsWriter(path) as f:
        for line in lines:
            f.line(line)


def _shot_rows(swath, d):
    """这个 swath 有几排炮：[(第一条炮线, 最后一条炮线, V 码)]，按 VB 的输出顺序。

    排距 = Spread × Rlineincrece = Rlperswath × Rlineincrece，和 preplan.py 的
    LowFsp/MiddleFsp/HighFsp 是同一套公式。SPS 里的 V 码就是排号：
    1V1 中排、1V2 前排(H)、1V3 后排(L)；每排 (Rlineincrece-Slineincrece)/Slineincrece+1 条炮线。
    """
    ri, sli, spread = d["Rlineincrece"], d["Slineincrece"], d["Spread"]
    first, last = d["FirstSwath"], d["LastSwath"]
    D = spread * ri                                        # 排距 = 一个排列宽
    if d["geometry"] == GEOMETRY_WAS15:
        # WAS-1.5 双边滚，L / M / H 三排，五段（:567-920）
        H1 = clng((swath - first) * ri + d["FirstSline"] + D)
        M1 = H1 - D
        L1 = H1 - D * 2
        if swath < first + spread / 2:                       # 大滚进，只 H
            rows = [(H1, 2)]
        elif swath < first + spread:                         # 中滚进，M+H
            rows = [(M1, 1), (H1, 2)]
        elif swath <= last - spread:                         # 满排列，M+H+L
            rows = [(M1, 1), (H1, 2), (L1, 3)]
        elif swath <= last - spread / 2:                     # 中小滚出，M+L
            rows = [(M1, 1), (L1, 3)]
        else:                                                # 小滚出，只 L
            rows = [(L1, 3)]
    elif d["geometry"] == GEOMETRY_WAS1:
        # WAS-1.0 单边滚，L / H 两排，三段（:930-1094）：前排 H 只挪半个排列宽（:942）
        H1 = clng((swath - first) * ri + d["FirstSline"] + D / 2)
        L1 = H1 - D
        if swath < first + spread / 2:                       # 单边滚进，只 H
            rows = [(H1, 2)]
        elif swath <= last - spread / 2:                     # 满排列双边，L+H
            rows = [(L1, 3), (H1, 2)]
        else:                                                # 单边滚出，只 L
            rows = [(L1, 3)]
    return [(sl1, sl1 + ri - sli, v) for sl1, v in rows]


def run_design(params, out_dir=None, emit=None, cancel=None):
    """按观测系统几何生成预设计文件。

    out_dir  : 保存目录（不传就用 params["out_dir"]）；底下建 SPS\\ 与 Upload to DSS\\
    emit     : 日志回调 emit(line)
    cancel   : 可选，逐 swath 调一次，返回 True 就停下来

    ⚠ 同名文件直接覆盖（VB 是 FileOpen Output），跑之前请自己确认。
    """
    d = derive(params)
    out_dir = str(out_dir or params.get("out_dir") or "").strip()
    if not out_dir:
        raise ValueError("没有保存目录")
    prefix = d["prefix"] = d["prefix"] or "preplan"
    emit = emit or (lambda _line: None)

    geo = d["geometry"]
    ri, rpi, sli, spi = d["Rlineincrece"], d["Rpointincrece"], d["Slineincrece"], d["Spointincrece"]
    m_rl, m_rp, m_sl, m_sp = (d["meters"]["RLInterval"], d["meters"]["RPInterval"],
                              d["meters"]["SLInterval"], d["meters"]["SPInterval"])
    Oline, Opoint, Ox, Oy = d["Oline"], d["Opoint"], d["Ox"], d["Oy"]
    frl_all, lrl_all = d["FirstRline"], d["LastRline"]
    frp, lrp = d["FirstRpoint"], d["LastRpoint"]
    fsp, lsp = d["FirstSpoint"], d["LastSpoint"]
    first_swath, last_swath = d["FirstSwath"], d["LastSwath"]
    spread = d["Spread"]

    sps_dir = os.path.join(out_dir, "SPS")
    dss_dir = os.path.join(out_dir, "Upload to DSS")
    os.makedirs(sps_dir, exist_ok=True)
    os.makedirs(dss_dir, exist_ok=True)

    # ---- 接收点：每条接收线都是同一套点号 ---------------------------------------
    rp_grid = list(range(frp, lrp + 1, rpi))
    rp_mid = ["%d.00  1G1%s%s " % (rp, PAD21, fmt1((rp - Opoint) * m_rp / rpi + Ox))
              for rp in rp_grid]
    # 各 swath 的排列窗反复用到同一条接收线，缓存省掉重复格式化。
    # shortcut: 全部缓存，接收线上万条时占几百 MB；那种工区改成只缓存当前 swath 的窗
    r_block = {rl: ["R  %d.00  " % rl + m + fmt1((rl - Oline) * m_rl / ri + Oy) + PAD15
                    for m in rp_mid]
               for rl in range(frl_all, lrl_all + 1, ri)}

    # ---- 炮点：坐标 + XPS 两端的接收点号 ----------------------------------------
    slack = d["Channel"] / 2 * rpi
    sp_col = {}
    for sp in range(fsp, lsp + 1, spi):
        sx = (sp - Opoint) * m_sp / spi + Ox
        a = clng(sp - slack + 1)
        if geo == GEOMETRY_WAS15:
            # WAS-1.5：右端固定 -1，没有 Rpointincrece==1 的特例
            b = clng(sp + slack - 1)
        elif geo == GEOMETRY_WAS1:
            # WAS-1.0：Rpointincrece == 1 时右端不 -1（Theo SPS Deisgn.vb:981/1013/1041/1070）
            b = clng(sp + slack) if rpi == 1 else clng(sp + slack - 1)
        a = a if a > frp else frp
        b = b if b < lrp else lrp
        # nper = /Rpointincrece+1；half = 写死 /2 的那一档（只有 WAS-1.5 的大滚进段用）
        sp_col[sp] = (fmt1(sx), fmt2(sx), clng((b - a) / rpi + 1), clng((b - a) / 2 + 1), a, b)
    n_sp = len(sp_col)
    emit("炮点 %d 个（%d～%d）、接收点 %d 个/线 × %d 条线、%d 个 swath"
         % (n_sp, fsp, lsp, len(rp_grid), (lrl_all - frl_all) // ri + 1,
            last_swath - first_swath + 1))

    f_src = SpsWriter(os.path.join(dss_dir, "%s_sv_src_preplan.txt" % prefix))
    f_src.line("Line,Station,PointCd,Easting,Northing,Swath")
    _summary_sheet(os.path.join(dss_dir, "%s_sv_pplan_doc.txt" % prefix), d)

    shots = xps_lines = rps_lines = rec_lines = 0
    stopped_at = None
    for swath in range(first_swath, last_swath + 1):
        if cancel is not None and cancel():
            stopped_at = swath
            emit("已在 SW%d 停下（SW%d 之前的 swath 已写完）" % (swath, swath - 1))
            break

        # 排列窗，两端裁到 [FirstRline, LastRline]（:587-595 / :947-954）
        w0 = max(clng(swath - first_swath - spread / 2) * ri + frl_all, frl_all)
        w1 = min(clng(swath - first_swath + spread / 2 - 1) * ri + frl_all, lrl_all)
        nwin = (w1 - w0) // ri + 1                 # 窗里的接收线数 = VB 的 x 上限

        rows = _shot_rows(swath, d)
        n_shot = sum(len(range(sl1, sl2 + 1, sli)) for sl1, sl2, _v in rows) * n_sp

        with SpsWriter(os.path.join(sps_dir, "%d.sps" % swath)) as f_sps, \
                SpsWriter(os.path.join(sps_dir, "%d.xps" % swath)) as f_xps, \
                SpsWriter(os.path.join(sps_dir, "%d.rps" % swath)) as f_rps:
            for rl in range(w0, w1 + 1, ri):
                for line in r_block[rl]:
                    f_rps.line(line)
            rps_lines += nwin * len(rp_grid)

            for sl1, sl2, v in rows:
                for sl in range(sl1, sl2 + 1, sli):
                    # SPS 用一位小数（Format(x,"0.0")），DSS 用两位（"0.00"）——别混
                    sy1 = fmt1((sl - Oline) * m_sl / sli + Oy)
                    sy2 = fmt2((sl - Oline) * m_sl / sli + Oy)
                    for sp in sp_col:
                        sx1, sx2, nper, half, a, b = sp_col[sp]
                        f_src.line("%d,%d,%d,%s,%s,%d" % (sl, sp, v, sx2, sy2, swath))
                        f_sps.line("S  %d.00  %d.00  1V%d%s%s %s%s"
                                   % (sl, sp, v, PAD21, sx1, sy1, PAD15))
                        shots += 1
                        if geo == GEOMETRY_WAS15:
                            # WAS-1.5（Theo SPS Deisgn.vb:611-641 等 5 段）：
                            # 只有大滚进段道号写死 /2（:636），其余段是 /Rpointincrece+1
                            n = half if swath < first_swath + spread / 2 else nper
                            for x in range(1, nwin + 1):
                                f_xps.line(x_line(sl, sp, (x - 1) * n + 1, x * n,
                                                  w0 + (x - 1) * ri, a, b))
                                xps_lines += 1
                        elif geo == GEOMETRY_WAS1:
                            # WAS-1.0（Theo SPS Deisgn.vb:960-1094 三段）：
                            # 全段都是 /Rpointincrece+1，没有 /2 那一档
                            for x in range(1, nwin + 1):
                                f_xps.line(x_line(sl, sp, (x - 1) * nper + 1, x * nper,
                                                  w0 + (x - 1) * ri, a, b))
                                xps_lines += 1
        emit("SW%d：炮点 %d、XPS %d 行、RPS %d 行" % (swath, n_shot, n_shot * nwin,
                                                     nwin * len(rp_grid)))

    f_src.close()

    # ---- 全部设计接收点（:1096-1104）--------------------------------------------
    f_rec = SpsWriter(os.path.join(dss_dir, "%s_sv_rec_preplan.txt" % prefix))
    f_rec.line("Line,Station,IndexCd,Easting,Northing")
    for rl in range(frl_all, lrl_all + 1, ri):
        ry = fmt2((rl - Oline) * m_rl / ri + Oy)
        for rp in rp_grid:
            f_rec.line("%d,%d,1,%s,%s" % (rl, rp, fmt2((rp - Opoint) * m_rp / rpi + Ox), ry))
            rec_lines += 1
    f_rec.close()

    emit("完成：%s（炮点 %d、XPS %d 行、接收点文件 %d 行）"
         % (out_dir, shots, xps_lines, rec_lines))
    return {"output_dir": out_dir, "sps_dir": sps_dir, "dss_dir": dss_dir,
            "shots": shots, "xps_lines": xps_lines, "rps_lines": rps_lines,
            "rec_lines": rec_lines, "stopped_at": stopped_at, **d}