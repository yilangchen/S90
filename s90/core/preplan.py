"""
preplan.py —— 核心主算法（对应原 Form1.vb 的 Button1_Click）

功能：
  1. 读取 MESA 实测炮点(sps)与实测接收点(rps)
  2. 逐 swath 把炮点坐标换算成线号/点号，分类为正点 / 偏移(1 salvo/2 salvo) / infill
  3. 计算 skip（预设计点 − 实际匹配点）
  4. 生成 rps/sps/xps 关系文件、震源分块、统计 CSV
"""

import bisect
import os
import shutil

from s90.core.designsps import GEOMETRY_WAS1, GEOMETRY_WAS15
from s90.core.sps_utils import (H00_LINE, SpsWriter, read_lines, load_parameters,
                                vb_val, vb_str, clng, fmt1, fmt2, fmt4,
                                x_line as _x_line)


def run_preplan(first_swath, last_swath, sps_file, rps_file, params=None,
                progress_callback=None, vib_blocks=1, emit=None,
                geometry=GEOMETRY_WAS15, cancel=None):
    """执行主算法。

    first_swath/last_swath : int，处理的 swath 范围
    sps_file              : MESA 炮点实测 sps 文件路径
    rps_file              : 接收点实测 rps 文件路径
    params                : dict，参数（不传则自动读取参数文件）
    progress_callback     : 可选，每处理完一个 swath 回调一次(已处理个数)
    vib_blocks            : 震源分块数（Low/Mid/High 各按东坐标均分成几块），默认 1
    geometry              : 观测系统。WAS-1.5 双边滚 L/M/H 三排（默认），
                            WAS-1.0 单边滚 L/H 两排。下面「炮点排定义」两套各写各的
    emit                  : 可选，日志回调 emit(line)，GUI 用来显示运行日志
    cancel                : 可选，逐 swath 调一次，返回 True 就停下来

    返回 dict：统计结果（stopped_at = 被取消时停下的 swath，没取消为 None）。
    """
    if params is None:
        params, _ = load_parameters()
    if geometry not in (GEOMETRY_WAS1, GEOMETRY_WAS15):
        raise ValueError("观测系统必须是 %s 之一，现在=%r"
                         % ("/".join((GEOMETRY_WAS1, GEOMETRY_WAS15)), geometry))
    emit = emit or (lambda _line: None)

    # ---- 起算点 / 观测系统参数 -------------------------------------------------
    Originalline = vb_val(params['SWSL'])
    Originalpoint = vb_val(params['SWSP'])
    Originalcorx = vb_val(params['SWPEasting'])
    Originalcory = vb_val(params['SWPNorthing'])
    Rlineincrece = vb_val(params['RLInterval'])
    Totalchannel = vb_val(params['RLChannel'])
    # 接收站范围（替代原 Designrps 文本文件）：
    #   接收线 MinRL..MaxRL，每条接收线的接收点范围统一为 [MinRP, MaxRP]
    MinRL = vb_val(params['MinRL'])
    MaxRL = vb_val(params['MaxRL'])
    MinRP = vb_val(params['MinRP'])
    MaxRP = vb_val(params['MaxRP'])
    Rlperswath = vb_val(params['RLSpreadinOneSW'])   # 注意参数文件 key 是 RLSpreadinOneSW
    preplansps = params['Path']
    offsetmax = vb_val(params['MaxOffset'])
    # 工区边界 swath（中炮范围用），去除硬编码 5882
    minsw = vb_val(params['MinSW'])
    maxsw = vb_val(params['MaxSW'])
    # 线号换算 / 中炮的基准 swath：旧参数文件单独给 MinDoubleSW(5020)；
    # 新参数不再提供时按 MinSW + Rlperswath/2 推导（5000 + 40/2 = 5020，与旧值一致）。
    MinDoubleSW = vb_val(params.get('MinDoubleSW', str(minsw + Rlperswath / 2)))

    # ---- 目录结构 ----------------------------------------------------------------
    address = os.path.dirname(sps_file)
    address1 = os.path.join(address, "SW%d-SW%d" % (first_swath, last_swath))
    address3 = os.path.join(address1, "design sps")
    address4 = os.path.join(address1, "rec")
    address5 = os.path.join(address1, "vib")
    address6 = os.path.join(address1, "Offset files")
    address7 = os.path.join(address1, "skip")
    address8 = os.path.join(address1, "infill")
    address9 = os.path.join(address1, "withoutinfill sps")
    address10 = os.path.join(address1, "combine sps")

    for d in (address1, address3, address4, address5, address6, address7,
              address8, address9, address10):
        os.makedirs(d, exist_ok=True)

    csvfile = os.path.join(address1, "SW%d-SW%d.csv" % (first_swath, last_swath))
    statfile = os.path.join(address1, "SW%d-SW%d_statistics.csv" % (first_swath, last_swath))
    swathinfo = os.path.join(address1, "SW%d-SW%d Swath ID.txt" % (first_swath, last_swath))

    RLSpreadinOneSW = (Rlperswath - 1) * Rlineincrece

    # ---- 接收站边界直接由参数给出（规则矩形），不再读取 Designrps 文件 ----------
    #   接收线号落在 [MinRL, MaxRL] 内，每条接收线的接收点边界统一为 [MinRP, MaxRP]；
    #   原 VB 按接收线号逐条查询的 minrlp/maxrlp 字典因此不再需要。

    # ---- 一次性读入并预解析实测文件（原 VB 每个 swath 都重读，这里只读一次）----
    all_sps_lines = read_lines(sps_file)
    all_rps_lines = read_lines(rps_file)

    # 炮点预解析：(sl1, sp1, corx, cory, realsl, realsp, 原始行)
    parsed_sps = []
    for line in all_sps_lines:
        if line.startswith('S'):
            sl1 = vb_val(line[1:11])
            sp1 = vb_val(line[11:21])
            corx = vb_val(line[47:55])
            cory = vb_val(line[56:65])
            realsl = (cory - Originalcory) / 12.5 + Originalline
            realsp = (corx - Originalcorx) / 12.5 + Originalpoint
            parsed_sps.append((sl1, sp1, corx, cory, realsl, realsp, line))
    del all_sps_lines

    # 按 sl1（设计炮线）和 realsl（实际炮线）排序的索引：
    # 逐 swath 时先用二分取相关炮点，避免每个 swath 都扫描全部炮点。
    sps_by_sl1 = sorted(range(len(parsed_sps)), key=lambda i: parsed_sps[i][0])
    sl1_vals = [parsed_sps[i][0] for i in sps_by_sl1]
    sps_by_realsl = sorted(range(len(parsed_sps)), key=lambda i: parsed_sps[i][4])
    realsl_vals = [parsed_sps[i][4] for i in sps_by_realsl]

    # 接收点预解析并预先拼好 rec 行，按接收线号建索引（原文件一般已按线号有序）
    rps_by_rl = {}
    rps_sorted = True
    prev_rl = None
    for r_idx, line in enumerate(all_rps_lines):
        if line.startswith('R'):
            Rline = vb_val(line[1:11])
            Rpoint = vb_val(line[11:21])
            if prev_rl is not None and Rline < prev_rl:
                rps_sorted = False
            prev_rl = Rline
            rec = "R  %s  %s  1G1%s%s" % (fmt2(Rline), fmt2(Rpoint), " " * 21, line[47:80])
            rps_by_rl.setdefault(Rline, []).append((r_idx, rec))
    del all_rps_lines
    rps_keys = sorted(rps_by_rl)

    def rps_recs_in_range(lo, hi):
        """接收线号在 [lo, hi] 内的 rec 行（保持原文件顺序）。"""
        a = bisect.bisect_left(rps_keys, lo)
        b = bisect.bisect_right(rps_keys, hi)
        if rps_sorted:
            for k in rps_keys[a:b]:
                for (_, rec) in rps_by_rl[k]:
                    yield rec
        else:
            sel = []
            for k in rps_keys[a:b]:
                sel.extend(rps_by_rl[k])
            sel.sort(key=lambda t: t[0])
            for (_, rec) in sel:
                yield rec

    combinerps = os.path.join(address10, "sw%d-%d to recorder.rps" % (first_swath, last_swath))
    combinesps = os.path.join(address10, "sw%d-%d to recorder.sps" % (first_swath, last_swath))
    combinexps = os.path.join(address10, "sw%d-%d to recorder.xps" % (first_swath, last_swath))

    f_combinerps = SpsWriter(combinerps)
    f_combinesps = SpsWriter(combinesps)
    f_combinexps = SpsWriter(combinexps)
    f_combinerps.line(H00_LINE)
    f_combinesps.line(H00_LINE)
    f_combinexps.line(H00_LINE)

    Rpointincrece = 2

    f_csv = SpsWriter(csvfile)
    f_csv.line("Swath,Total VPs Original Designed,VPs Offset<=1 salvo,"
               "VPs Offset>1 salvo and VPs Offset<=2 salvo,VPs Infill,"
               "VPs Skipped,Total VPs Preplanned,VPs Skipped+Total VPs Preplanned")

    # ---- 复制预设计文件到 design 目录 -------------------------------------------
    emit("复制预设计文件：SW%d-SW%d" % (first_swath, last_swath))
    for i in range(first_swath, last_swath + 1):
        for ext in ('.rps', '.sps', '.xps'):
            shutil.copy(os.path.join(preplansps, "%d%s" % (i, ext)),
                        os.path.join(address3, "%d%s" % (i, ext)))

    # ---- 震源分块汇总文件（_L1.._Ln / _M1.._Mn / _H1.._Hn 的 .s）----------------
    # 用户直接指定分块数 nblocks，Low/Mid/High 各按东坐标均分成 nblocks 块
    nblocks = int(vib_blocks)
    if nblocks < 1:
        nblocks = 1

    low_vib_writers = {}
    mid_vib_writers = {}
    high_vib_writers = {}
    for j in range(1, nblocks + 1):
        w = SpsWriter(os.path.join(address5, "sw%d-sw%d_L%d_sps_for_vib.s"
                                   % (first_swath, last_swath, j)))
        w.line(H00_LINE)
        low_vib_writers[j] = w
    for j in range(1, nblocks + 1):
        w = SpsWriter(os.path.join(address5, "sw%d-sw%d_M%d_sps_for_vib.s"
                                   % (first_swath, last_swath, j)))
        w.line(H00_LINE)
        mid_vib_writers[j] = w
    for j in range(1, nblocks + 1):
        w = SpsWriter(os.path.join(address5, "sw%d-sw%d_H%d_sps_for_vib.s"
                                   % (first_swath, last_swath, j)))
        w.line(H00_LINE)
        high_vib_writers[j] = w

    f_swathinfo = SpsWriter(swathinfo)
    f_swathinfo.line("#23456789012345678901234567890")

    comfirstrl = (first_swath - MinDoubleSW) * Rlineincrece + MinRL
    comlsstrl = (last_swath - MinDoubleSW) * Rlineincrece + MinRL + RLSpreadinOneSW

    # ---- 输出 combine rps：接收线落在范围内的接收点 -----------------------------
    for rec in rps_recs_in_range(comfirstrl, comlsstrl):
        f_combinerps.line(rec)

    f_combinerps.close()

    # ---- 统计累加器 --------------------------------------------------------------
    total_VPs = 0
    total_Offset = 0
    total_Infill = 0
    total_Skip = 0
    total_pre = 0
    total_one_salvo = 0
    total_two_salvo = 0

    # ---- 逐 swath 处理 -------------------------------------------------------------
    stopped_at = None
    for swath in range(first_swath, last_swath + 1):
        if cancel is not None and cancel():
            stopped_at = swath
            emit("已在 SW%d 停下（SW%d 之前的 swath 已写完）" % (swath, swath - 1))
            break
        designspsfile = os.path.join(address3, "%d.sps" % swath)
        dspsline = []
        for eachline in read_lines(designspsfile):
            if eachline.startswith('S'):
                dspsline.append("%s,%s,%s" % (vb_str(vb_val(eachline[1:11])),
                                              vb_str(vb_val(eachline[11:21])),
                                              eachline))

        FORREC = os.path.join(address4, "sw%d_sps_for_recorder" % swath)
        os.makedirs(FORREC, exist_ok=True)
        recrps = os.path.join(FORREC, "sw%d to recorder.rps" % swath)
        recsps = os.path.join(FORREC, "sw%d to recorder.sps" % swath)
        recxps = os.path.join(FORREC, "sw%d to recorder.xps" % swath)

        inrecrps = os.path.join(address9, "sw%d to recorder.rps" % swath)
        inrecsps = os.path.join(address9, "sw%d to recorder.sps" % swath)
        inrecxps = os.path.join(address9, "sw%d to recorder.xps" % swath)

        offset = os.path.join(address6, "sw%d.off" % swath)
        skip = os.path.join(address7, "sw%d.skip" % swath)
        infill = os.path.join(address8, "sw%d.infill" % swath)
        infillsps = os.path.join(address8, "sw%d infill.sps" % swath)

        firstRL = (swath - MinDoubleSW) * Rlineincrece + MinRL
        lastRL = firstRL + RLSpreadinOneSW

        f_infill = SpsWriter(infill)
        f_infill.line("PreplanLine PreplanPoint                   infillLine infillPoint    inline    croseline")
        f_infillsps = SpsWriter(infillsps)
        f_recrps = SpsWriter(recrps)
        f_recrps.line(H00_LINE)
        f_inrecrps = SpsWriter(inrecrps)
        f_inrecrps.line(H00_LINE)

        # ---- 写 rec rps（接收线范围内）----------------------------------------
        for rec in rps_recs_in_range(firstRL, lastRL):
            f_recrps.line(rec)
            f_inrecrps.line(rec)
        f_inrecrps.close()
        f_recrps.close()

        # ---- 炮点排定义 ----------------------------------------------------------
        # 两套观测系统各写各的。排距 D = RLSpreadinOneSW + Rlineincrece
        # = Rlperswath × Rlineincrece（一个排列宽）；
        # firstRL = (swath - MinDoubleSW)*Rlineincrece + MinRL 是排列窗的下沿线号。
        # 这套观测系统没有的那一排一律给 0 —— 下面的循环靠 (fsp, lsp) 自己跳过，
        # 中炮本来就是这么做的。
        if geometry == GEOMETRY_WAS1:
            # WAS-1.0 单边滚，L / H 两排（Theo SPS Deisgn.vb:942-945）：
            #   L = firstRL - 线距 + 1        H = firstRL + D - 线距 + 1
            # 滚进段只有前排 H，滚出段只有后排 L
            Lf = (swath - MinDoubleSW) * Rlineincrece + MinRL - Rlineincrece + 1
            Hf = (swath - MinDoubleSW) * Rlineincrece + MinRL + RLSpreadinOneSW + 1
            if swath < minsw + Rlperswath / 2:               # 单边滚进，只 H
                LowFsp, LowLsp = 0, 0
                middleFsp, middleLsp = 0, 0
                HighFsp, HighLsp = Hf, Hf + Rlineincrece - 2
            elif swath > maxsw - Rlperswath / 2:             # 单边滚出，只 L
                LowFsp, LowLsp = Lf, Lf + Rlineincrece - 2
                middleFsp, middleLsp = 0, 0
                HighFsp, HighLsp = 0, 0
            else:                                            # 满排列双边，L + H
                LowFsp, LowLsp = Lf, Lf + Rlineincrece - 2
                middleFsp, middleLsp = 0, 0
                HighFsp, HighLsp = Hf, Hf + Rlineincrece - 2
        elif geometry == GEOMETRY_WAS15:
            # WAS-1.5 双边滚，L / M / H 三排；工区两端各让出半个排列宽没有中炮
            LowFsp = ((swath - MinDoubleSW) * Rlineincrece + MinRL
                      - (0.5 * Rlperswath * Rlineincrece) - Rlineincrece + 1)
            LowLsp = LowFsp + Rlineincrece - 2

            # 中炮范围：minsw + Rlperswath/2 < swath < maxsw - Rlperswath/2 （去除硬编码）
            if swath > minsw + Rlperswath / 2 and swath < maxsw - Rlperswath / 2:
                middleFsp = LowFsp + RLSpreadinOneSW + Rlineincrece
                middleLsp = LowLsp + RLSpreadinOneSW + Rlineincrece
            else:
                middleFsp = 0
                middleLsp = 0

            HighFsp = LowFsp + (RLSpreadinOneSW + Rlineincrece) * 2
            HighLsp = LowLsp + (RLSpreadinOneSW + Rlineincrece) * 2

        acdsps = []
        actuldesps = []
        offsetsps1 = []
        offsetsps2 = []
        infillspsline = []
        vibsps = []

        f_skip = SpsWriter(skip)
        f_offset = SpsWriter(offset)
        f_offset.line("PreplanLine PreplanPoint                   OffsetLine OffsetPoint")
        f_recsps = SpsWriter(recsps)
        f_recsps.line(H00_LINE)
        f_inrecsps = SpsWriter(inrecsps)
        f_inrecsps.line(H00_LINE)

        # ---- 主炮点循环（只取可能落入本 swath 三排炮范围的炮点）-------------------
        cand = set()
        for (lo_r, hi_r) in ((LowFsp, LowLsp), (middleFsp, middleLsp), (HighFsp, HighLsp)):
            if hi_r < lo_r:
                continue
            a = bisect.bisect_left(sl1_vals, lo_r)
            b = bisect.bisect_right(sl1_vals, hi_r)
            for p in range(a, b):
                cand.add(sps_by_sl1[p])
            a = bisect.bisect_left(realsl_vals, lo_r)
            b = bisect.bisect_right(realsl_vals, hi_r)
            for p in range(a, b):
                cand.add(sps_by_realsl[p])
        for idx in sorted(cand):
            (sl1, sp1, corx, cory, realsl, realsp, Myline) = parsed_sps[idx]
            inlineoffset = abs((realsp - sp1) * 12.5)
            croselineoffsst = abs((realsl - sl1) * 12.5)

            s_line = "S  %s  %s%s%s %s%s" % (fmt2(realsl), fmt2(realsp), " " * 26,
                                             fmt1(corx), fmt1(cory), " " * 15)

            # ---- infill 判断（crossline 偏移 > 0 或 inline 偏移 > offsetmax）-----
            infill_cond_low = (realsl <= LowLsp and realsl >= LowFsp
                               and (croselineoffsst > 0
                                    or (inlineoffset > offsetmax and croselineoffsst == 0)))
            infill_cond_mid = (realsl <= middleLsp and realsl >= middleFsp
                               and (croselineoffsst > 0
                                    or (inlineoffset > offsetmax and croselineoffsst == 0)))
            infill_cond_high = (realsl <= HighLsp and realsl >= HighFsp
                                and (croselineoffsst > 0
                                     or (inlineoffset > offsetmax and croselineoffsst == 0)))

            # 注意：VB 原逻辑把 crossline>0 与 (inline>max 且 crossline==0) 分开写，
            # 这里合并为等价判断，避免 infill 点被重复输出。
            if infill_cond_low or infill_cond_mid or infill_cond_high:
                f_infill.line("S%s       %s          Infill       %s       %s   %s   %s"
                              % (vb_str(sl1), vb_str(sp1), vb_str(realsl), vb_str(realsp),
                                 vb_str(inlineoffset), vb_str(croselineoffsst)))
                f_infillsps.line(s_line)
                f_recsps.line(s_line)
                vibsps.append((s_line[1:11], s_line[11:21], s_line[47:55],
                               s_line[56:65], s_line))
                f_combinesps.line(s_line)
                f_swathinfo.line("     %s00     %s00 %d" % (vb_str(realsl), vb_str(realsp), swath))
                infillspsline.append("%s,%s" % (vb_str(realsl), vb_str(realsp)))

            # ---- 三排炮分别判断正点 / 偏移 ---------------------------------------
            for (fsp, lsp) in ((LowFsp, LowLsp), (middleFsp, middleLsp), (HighFsp, HighLsp)):
                if not (sl1 >= fsp and sl1 <= lsp):
                    continue
                if sl1 == realsl and sp1 == realsp:
                    # 无偏移正点
                    f_recsps.line(s_line)
                    vibsps.append((s_line[1:11], s_line[11:21], s_line[47:55],
                                   s_line[56:65], s_line))
                    f_combinesps.line(s_line)
                    f_inrecsps.line(s_line)
                    f_swathinfo.line("     %s00     %s00 %d" % (vb_str(realsl), vb_str(realsp), swath))
                    acdsps.append("%s,%s" % (vb_str(sl1), vb_str(sp1)))
                    actuldesps.append("%s,%s" % (vb_str(sl1), vb_str(sp1)))

                if realsl != sl1 or realsp != sp1:
                    if inlineoffset <= offsetmax and croselineoffsst == 0:
                        f_offset.line("S%s       %s          Offset Source       %s       %s."
                                      % (vb_str(sl1), vb_str(sp1), vb_str(realsl), vb_str(realsp)))
                        f_inrecsps.line(s_line)
                        f_recsps.line(s_line)
                        vibsps.append((s_line[1:11], s_line[11:21], s_line[47:55],
                                       s_line[56:65], s_line))
                        f_combinesps.line(s_line)
                        f_swathinfo.line("     %s00     %s00 %d" % (vb_str(realsl), vb_str(realsp), swath))
                        acdsps.append("%s,%s" % (vb_str(sl1), vb_str(sp1)))
                        if inlineoffset <= offsetmax / 2:
                            offsetsps1.append("%s,%s" % (vb_str(sl1), vb_str(sp1)))
                        if inlineoffset > offsetmax / 2:
                            offsetsps2.append("%s,%s" % (vb_str(sl1), vb_str(sp1)))

        # ---- skip = 预设计点 − 实际匹配点 ----------------------------------------
        acdsps_keys = set()
        for a in acdsps:
            p = a.split(',')
            acdsps_keys.add(p[0] + p[1])

        matched_dspsline = set()
        for d in dspsline:
            p = d.split(',', 2)
            if p[0] + p[1] in acdsps_keys:
                matched_dspsline.add(d)

        skipsps = [d for d in dspsline if d not in matched_dspsline]
        for s in skipsps:
            f_skip.line(s.split(',', 2)[2])

        f_skip.close()
        f_inrecsps.close()
        f_recsps.close()
        f_offset.close()
        f_infillsps.close()
        f_infill.close()

        # ---- XPS 关系文件 ----------------------------------------------------------
        xps = os.path.join(address3, "%d.xps" % swath)
        xps_lines = []
        for eachline in read_lines(xps):
            if eachline.startswith('X'):
                xps_lines.append((eachline[19:24], eachline[29:34], eachline))

        xpsrang = [vb_str(vb_val(eachline[51:56])) for (_, _, eachline) in xps_lines]
        maxrline = int(max(xpsrang))
        minrline = int(min(xpsrang))
        # 接收线号裁剪到接收站范围 [MinRL, MaxRL]
        if minrline < MinRL:
            minrline = MinRL
        if maxrline > MaxRL:
            maxrline = MaxRL

        f_recxps = SpsWriter(recxps)
        f_recxps.line(H00_LINE)
        f_inrecxps = SpsWriter(inrecxps)
        f_inrecxps.line(H00_LINE)

        # 读 offset 文件（本次 swath 刚写入），用 dict 做 O(1) 查找
        offset_map = {}
        for Myline in read_lines(offset):
            if Myline.startswith('S'):
                offset_map[(vb_val(Myline[1:6]), vb_val(Myline[13:18]))] = \
                    (vb_val(Myline[48:53]), vb_val(Myline[60:65]))

        # 偏移炮点的 X 记录：用实际坐标替换
        if offset_map:
            for (raw_sl, raw_sp, eachline) in xps_lines:
                key = (vb_val(raw_sl), vb_val(raw_sp))
                if key in offset_map:
                    Rsl_i, Rsp_i = offset_map[key]
                    x_line = "X%s%s.00  %s%s" % (" " * 18, vb_str(Rsl_i), vb_str(Rsp_i),
                                                  eachline[34:80])
                    f_recxps.line(x_line)
                    f_combinexps.line(x_line)
                    f_inrecxps.line(x_line)

        # 无偏移炮点的 X 记录：直接输出
        actuldesps_keys = set()
        for a in actuldesps:
            p = a.split(',')
            actuldesps_keys.add(p[0] + p[1])

        for (raw_sl, raw_sp, eachline) in xps_lines:
            key = raw_sl + raw_sp
            if key in actuldesps_keys:
                f_recxps.line(eachline)
                f_combinexps.line(eachline)
                f_inrecxps.line(eachline)

        # ---- infill 炮点的 X 记录：按接收线逐线生成道号 --------------------------
        totalrpline = int((maxrline - minrline) / Rlineincrece + 1)
        for s in infillspsline:
            fchannel = 0
            parts = s.split(',')
            infillspsl = clng(vb_val(parts[0]))
            infillspsp = clng(vb_val(parts[1]))

            for x in range(1, totalrpline + 1):
                xpsfrp = infillspsp - (Totalchannel / 2) * Rpointincrece + 1
                xpslrp = infillspsp + (Totalchannel / 2) * Rpointincrece - 1
                if Rpointincrece == 1:
                    xpslrp = infillspsp + (Totalchannel / 2) * Rpointincrece

                xpsrl = int(minrline + (x - 1) * Rlineincrece)
                FirstRpoint = MinRP
                LastRpoint = MaxRP

                if xpsfrp < FirstRpoint:
                    xpsfrp = FirstRpoint
                if xpslrp > LastRpoint:
                    xpslrp = LastRpoint

                if fchannel == 0:
                    fchannel = (x - 1) * ((xpslrp - xpsfrp) / Rpointincrece + 1) + 1
                else:
                    fchannel = lchannel + 1

                lchannel = fchannel + ((xpslrp - xpsfrp) / 2)
                if Rpointincrece == 1:
                    lchannel = fchannel + (xpslrp - xpsfrp)

                x_line = _x_line(infillspsl, infillspsp, fchannel, lchannel,
                                xpsrl, xpsfrp, xpslrp)
                f_recxps.line(x_line)
                f_combinexps.line(x_line)

        f_inrecxps.close()
        f_recxps.close()

        # ---- 统计本 swath ----------------------------------------------------------
        total = len(actuldesps) + len(offsetsps1) + len(offsetsps2) + len(infillspsline)
        f_csv.line("%d,%d,%d,%d,%d,%d,%d,%d"
                   % (swath, len(actuldesps), len(offsetsps1), len(offsetsps2),
                      len(infillspsline), len(skipsps), total,
                      len(skipsps) + total - len(infillspsline)))

        total_VPs += len(actuldesps)
        total_Offset += len(offsetsps1) + len(offsetsps2)
        total_Infill += len(infillspsline)
        total_Skip += len(skipsps)
        total_pre += len(skipsps) + total - len(infillspsline)
        total_one_salvo += len(offsetsps1)
        total_two_salvo += len(offsetsps2)

        # ---- 震源分块（vibsps 已在主循环内缓存，无需回读 recsps 文件）--------------
        lowvibsps = []
        midvibsps = []
        highvibsps = []
        for (sl, sp, corx, cory, full) in vibsps:
            if vb_val(sl) > lastRL:
                highvibsps.append(corx)
            if vb_val(sl) > firstRL and vb_val(sl) < lastRL:
                midvibsps.append(corx)
            if vb_val(sl) < firstRL:
                lowvibsps.append(corx)

        lowmincorx = Originalcorx - 2.5
        middlemincorx = lowmincorx
        highmincorx = lowmincorx
        # 某组没有炮点时（如工区边缘 swath）max 为空，回退到最小东坐标，
        # 这样该组的分块文件只有表头、不会报错。
        lowmaxcorx = max(vb_val(x) for x in lowvibsps) if lowvibsps else lowmincorx
        middlemaxcorx = max(vb_val(x) for x in midvibsps) if midvibsps else middlemincorx
        highmaxcorx = max(vb_val(x) for x in highvibsps) if highvibsps else highmincorx

        # 分块子目录
        for k in range(1, nblocks + 1):
            os.makedirs(os.path.join(address5, "sw%d-sw%d_L%d_sps_for_vib"
                                     % (first_swath, last_swath, k)), exist_ok=True)
        for k in range(1, nblocks + 1):
            os.makedirs(os.path.join(address5, "sw%d-sw%d_M%d_sps_for_vib"
                                     % (first_swath, last_swath, k)), exist_ok=True)
        for k in range(1, nblocks + 1):
            os.makedirs(os.path.join(address5, "sw%d-sw%d_H%d_sps_for_vib"
                                     % (first_swath, last_swath, k)), exist_ok=True)

        def vib_line(sl, sp, full):
            P1 = "S   %s.0   %s.0" % (vb_str(vb_val(sl)), vb_str(vb_val(sp)))
            P2 = full[47:65]
            return "%s   E1   0 0.0   0 0   0.0 %s   0.0  1235959" % (P1, P2)

        # 低炮（realsl < firstRL），按东坐标均分成 nblocks 块
        lowwidth = (lowmaxcorx - lowmincorx) / nblocks
        for i in range(1, nblocks + 1):
            out = SpsWriter(os.path.join(
                address5, "sw%d-sw%d_L%d_sps_for_vib" % (first_swath, last_swath, i),
                "sw%d_L%d for vibrator.s" % (swath, i)))
            out.line(H00_LINE)
            lo = lowmincorx + (i - 1) * lowwidth
            hi = lowmincorx + i * lowwidth
            for (sl, sp, corx, cory, full) in vibsps:
                if vb_val(sl) < firstRL:
                    c = vb_val(corx)
                    if c >= lo and (c < hi if i < nblocks else c <= lowmaxcorx):
                        ln = vib_line(sl, sp, full)
                        out.line(ln)
                        low_vib_writers[i].line(ln)
            out.close()

        # 中炮（firstRL < realsl < lastRL），按东坐标均分成 nblocks 块
        middlewidth = (middlemaxcorx - middlemincorx) / nblocks
        for i in range(1, nblocks + 1):
            out = SpsWriter(os.path.join(
                address5, "sw%d-sw%d_M%d_sps_for_vib" % (first_swath, last_swath, i),
                "sw%d_M%d for vibrator.s" % (swath, i)))
            out.line(H00_LINE)
            lo = middlemincorx + (i - 1) * middlewidth
            hi = middlemincorx + i * middlewidth
            for (sl, sp, corx, cory, full) in vibsps:
                if vb_val(sl) < lastRL and vb_val(sl) > firstRL:
                    c = vb_val(corx)
                    if c >= lo and (c < hi if i < nblocks else c <= middlemaxcorx):
                        ln = vib_line(sl, sp, full)
                        out.line(ln)
                        mid_vib_writers[i].line(ln)
            out.close()

        # 高炮（realsl > lastRL），按东坐标均分成 nblocks 块
        highwidth = (highmaxcorx - highmincorx) / nblocks
        for i in range(1, nblocks + 1):
            out = SpsWriter(os.path.join(
                address5, "sw%d-sw%d_H%d_sps_for_vib" % (first_swath, last_swath, i),
                "sw%d_H%d for vibrator.s" % (swath, i)))
            out.line(H00_LINE)
            lo = highmincorx + (i - 1) * highwidth
            hi = highmincorx + i * highwidth
            for (sl, sp, corx, cory, full) in vibsps:
                if vb_val(sl) > lastRL:
                    c = vb_val(corx)
                    if c >= lo and (c < hi if i < nblocks else c <= highmaxcorx):
                        ln = vib_line(sl, sp, full)
                        out.line(ln)
                        high_vib_writers[i].line(ln)
            out.close()

        emit("SW%d 完成：正点 %d / 偏移 %d / infill %d / skip %d"
             "（预设计 X 记录 %d 行）"
             % (swath, len(actuldesps), len(offsetsps1) + len(offsetsps2),
                len(infillspsline), len(skipsps), len(xps_lines)))
        if progress_callback:
            progress_callback(swath - first_swath + 1)

    # ---- 收尾 ------------------------------------------------------------------------
    f_csv.close()
    f_combinesps.close()
    f_combinexps.close()
    f_swathinfo.close()
    for w in low_vib_writers.values():
        w.close()
    for w in mid_vib_writers.values():
        w.close()
    for w in high_vib_writers.values():
        w.close()

    # ---- 统计文件 ---------------------------------------------------------------
    def pct(n):
        return fmt4(n / total_pre * 100) if total_pre else "0.00"

    f_stat = SpsWriter(statfile)
    f_stat.line(",GDAD Offset Compliance Level,Number Of VPs,Percentage")
    f_stat.line("Theoretical Points,The ideal geometry source location as defined in the "
                "theoretical pre-plan as per the parameter letter,%d,%s%%"
                % (total_VPs, pct(total_VPs)))
    f_stat.line("Option1,Source point offset within a half of Surface bin size or within a "
                "CMP bin size\x0b(Half of surface bin size:12.5m x 12.5m),0,0.00%")
    f_stat.line("Option2,Source point offset within Surface bin dimension\x0b"
                "(Surface bin size: 25m X 25m),0,0.00%")
    f_stat.line("Option3,Source point offset in receiver line direction\x0b"
                "(Offset along inline direction <= 1 salvo),%d,%s%%"
                % (total_one_salvo, pct(total_one_salvo)))
    f_stat.line("Option4,Source point offset in receiver line direction\x0b"
                "(Offset along inline direction <= 2 salvo),%d,%s%%"
                % (total_two_salvo, pct(total_two_salvo)))
    f_stat.line("Option5,In fill Source Points,%d,%s%%"
                % (total_Infill, pct(total_Infill)))
    f_stat.line("Option6,Relocation of source locations to an adjacent swath in x-line direction,0,0.00%")
    f_stat.line("Option7,Relocating source point using combination of in-Iine and x-line offset,0,0.00%")
    f_stat.line("Option8,Skip Source,%d,%s%%"
                % (total_Skip, pct(total_Skip)))
    f_stat.line("")
    f_stat.line("")
    f_stat.line("Total Original VPs Without Offset,No. of Offsets,No. of Offsets Xline,"
                "No. of Infills ,No. of Skips,Total PostPlan VPs,")
    f_stat.line("%d,%d,0,%d,%d,%d" % (total_VPs, total_Offset, total_Infill, total_Skip, total_pre))
    f_stat.close()

    return {
        'total_VPs': total_VPs,
        'total_Offset': total_Offset,
        'total_Infill': total_Infill,
        'total_Skip': total_Skip,
        'total_pre': total_pre,
        'total_one_salvo': total_one_salvo,
        'total_two_salvo': total_two_salvo,
        'stopped_at': stopped_at,
        'output_dir': address1,
        'statfile': statfile,
    }
