# 观测系统与算法说明

> 算法与业务规则参考。代码结构见 [CLAUDE.md](../CLAUDE.md)，用法见 [README.md](../README.md)。


> 前面的各节讲 `run_preplan`：拿实测 SPS/RPS，按几何分类，出关系文件。
> 最后一节讲它的**上游**——理论设计器 `Theo SPS Deisgn.vb`：不读任何实测数据，
> 纯按观测系统几何算出「应该怎么放炮」。


## 类型与方向

**正交线束型（orthogonal swath）**：

- 接收线（RL）沿 **inline = 东西方向** 铺设，接收点（RP）沿接收线排列。
- 接收线沿 **crossline = 南北方向** 逐条排列。
- 炮点沿东西方向按炮点距排列，炮线（SL）沿南北分布。

代码里的换算直接体现这一点——**用北坐标算线号、用东坐标算点号**：

```
realsl = (cory - Originalcory) / 12.5 + Originalline   # 炮线号 ← 北坐标
realsp = (corx - Originalcorx) / 12.5 + Originalpoint   # 炮点号 ← 东坐标
```

## 网格 / 面元

- 面元（bin）= **25m × 25m**；半个面元 = 12.5m。
- 线号 / 点号最小增量 1 = **12.5m**（所以换算除以 12.5）。
- 起算点（原点）由参数文件定义：`SWSL`（起算炮线）、`SWSP`（起算炮点）、
  `SWPEasting`（起算东坐标）、`SWPNorthing`（起算北坐标）。

## 接收系统

| 要素 | 变量 / 参数 key | 含义 |
|---|---|---|
| 接收线距 | `Rlineincrece` / `RLInterval` | 相邻接收线号差 |
| 接收点距 | `Rpointincrece = 2`（硬编码） | 相邻接收点点号差 2 = 25m |
| 单 swath 接收线数 | `Rlperswath` / `RLSpreadinOneSW` | ⚠ 参数 key 是 `RLSpreadinOneSW`，但存进 `Rlperswath` |
| 排列宽度 | `RLSpreadinOneSW = (Rlperswath-1)*Rlineincrece` | 一条 swath 从首到尾接收线的距离 |
| 总道数 | `Totalchannel` / `RLChannel` | |
| 接收站范围 | `MinRL` / `MaxRL` / `MinRP` / `MaxRP` | 接收线号范围 + 每条线统一的接收点范围（规则矩形，替代原 `Designrps` 文件） |

## 炮点系统

| 要素 | 变量 / 参数 key | 含义 |
|---|---|---|
| 炮点距 | `SLInterval` | 炮点号增量 |
| 允许最大 inline 偏移 | `offsetmax` / `MaxOffset` | = 2 salvo；1 salvo = `offsetmax/2` |
| 工区边界 swath | `minsw` / `maxsw` / `MinSW` `MaxSW` | 中炮范围用（**新增，去除硬编码**） |
| 中炮线号 | `MinDoubleSW` | 中炮的基准线号；缺省自动按 `MinSW + Rlperswath/2` 推导（5000+40/2=5020） |

## 炮排布置（每 swath 三排炮）

```
crossline(北) ↑
  High 炮排  ●●●   HighFsp = LowFsp + 2×(RLSpreadinOneSW + Rlineincrece)   (realsl > lastRL)
  ────────── lastRL ─┐
  ──────────         │ ← 排列内部
  ──────────         │  Middle 炮排 ●●●  (firstRL < realsl < lastRL)
  ──────────         │
  ────────── firstRL ┘
  Low 炮排   ●●●   LowFsp = firstRL - 0.5×Rlperswath×Rlineincrece - Rlineincrece + 1   (realsl < firstRL)
```

排距 = `RLSpreadinOneSW + Rlineincrece` = **Rlperswath × Rlineincrece**。

其中：
- `firstRL = (swath - MinDoubleSW) × Rlineincrece + MinRL`
- `lastRL  = firstRL + RLSpreadinOneSW`
- `LowLsp  = LowFsp + Rlineincrece - 2`

## 中炮（Middle 排）存在的条件 —— 关键，已去除硬编码

```
minsw + Rlperswath/2  <  swath  <  maxsw - Rlperswath/2
```

- 工区两端各让出 **半个排列宽（Rlperswath/2 个 swath）** 没有中炮。
- 原 VB 代码写死 `swath <= 5882 And swath >= MinDoubleSW`（`5882` 是工区硬编码）；
  现已改为从参数文件读 `MinSW` / `MaxSW`（即 `minsw` / `maxsw`）。
- 不满足条件时 `middleFsp = middleLsp = 0`（即无中排炮）。

## 炮点偏差分类（核心判定逻辑）

炮点实测落点相对设计落点，拆成两个正交分量：

```
inlineoffset   = |(realsp - sp1) × 12.5|    # 沿测线（东西）方向
croselineoffsst = |(realsl - sl1) × 12.5|   # 垂直测线（南北）方向
```

分类：

| 类别 | 条件 | 去向 |
|---|---|---|
| 正点 | `sl1==realsl 且 sp1==realsp` | recsps / inrecsps / combinesps |
| 偏移 ≤1 salvo | `inlineoffset<=offsetmax/2 且 crossline==0` | offsetsps1 |
| 偏移 ≤2 salvo | `offsetmax/2 < inlineoffset<=offsetmax 且 crossline==0` | offsetsps2 |
| infill | `crossline>0` 或 `inlineoffset>offsetmax` | infill 文件 + 重新生成 XPS |
| skip | 预设计点 − 实际匹配点 | skip 文件 |

统计输出对应 "GDAD Offset Compliance Level" 的 8 个 Option（理论点/半面元/面元/1 salvo/2 salvo/infill/x-line 偏移/组合/skip）。

## XPS 关系生成

- 每个炮点对应 `Totalchannel` 道，沿接收线向两侧展开。
- 对每条接收线，用 `MinRP/MaxRP` 把接收点截断到接收站范围，逐线编道号 `fchannel/lchannel`。
- 接收线号范围从该 swath 的 xps 文件解析，并裁剪到 `[MinRL, MaxRL]`。
- infill 炮点需按 `totalrpline = (maxrline - minrline)/Rlineincrece + 1` 逐线生成关系。

## 震源分块（vib 分块）

- 先按炮点相对接收排列的位置分三组：`Low`(realsl<firstRL) / `Mid`(firstRL<realsl<lastRL) / `High`(realsl>lastRL)。
- 每组再按**东坐标 corx** 均分成 `nblocks` 块，输出 `_L1.._Ln`、`_M1.._Mn`、`_H1.._Hn`。
- `nblocks` 由用户在界面上直接输入（默认 1），**不再读取 `Splitvib` 文件**。
- 分界：每组从 `mincorx = Originalcorx - 2.5` 到 `maxcorx = max(组内 corx)` 均分，
  第 i 块 `[mincorx+(i-1)w, mincorx+i w)`，最后一块右端闭到 `maxcorx`（`w=(max-min)/n`）。

## 理论设计侧（`Theo SPS Deisgn.vb`）

设计侧和 `run_preplan` 共用同一套编号↔坐标换算、同一套三排炮排距；差别只在
**范围怎么定**、以及**设计文件没有 `H00` 头**。下面行号都指根目录的 `Theo SPS Deisgn.vb`。

### 两种观测系统

界面上选（原 `ComboBox1`），决定每 swath 有几排炮、怎么滚进滚出：

| | 炮排 | 排距 | 滚进 → 滚出分段 |
|---|---|---|---|
| **WAS-1**（单边滚） | L、H 两排 | `Spread × Rlineincrece` | 只H → L+H → 只L |
| **WAS-1.5**（双边滚） | L、M、H 三排 | `Spread × Rlineincrece` | 只H → M+H → M+H+L → M+L → 只L |

`Spread` = 原 `Spread` 参数 = 项目参数 `RLSpreadinOneSW`（单 swath 接收线数，40）。
分段边界都是 `Firstswath + Spread/2` 与 `Lastswath - Spread/2`；WAS-1.5 中间再多
两个边界 `+Spread` / `-Spread`（`:611`、`:650`、`:714`、`:809`、`:873`）。

### 三排炮在设计侧的位置

`:580-585`（WAS-1.5）、`:942-945`（WAS-1）。`sl1` 是每排第一条炮线号，
每排最后一条 = `sl1 + Rlineincrece - Slineincrece`：

```
WAS-1.5   H1 = (swath-Firstswath)×Rlineincrece + FirstSline + Spread×Rlineincrece
          M1 = H1 - Spread×Rlineincrece          L1 = H1 - 2×Spread×Rlineincrece
WAS-1     H1 = (swath-Firstswath)×Rlineincrece + FirstSline + Spread×Rlineincrece/2
          L1 = H1 - Spread×Rlineincrece          （无 M）
```

排距 `Spread × Rlineincrece` = `Rlperswath × Rlineincrece`（下面记作 **D**，一个排列宽），
跟 `run_preplan` 里「炮点排定义」那段同一套公式（WAS-1.5 / WAS-1.0 两套 if）。
`firstRL` = 该 swath 排列窗的下沿线号。

| | L 排 | M 排 | H 排 |
|---|---|---|---|
| **WAS-1.5**（三排） | `firstRL - D/2 - 线距 + 1` | L + D | L + 2D |
| **WAS-1.0**（两排） | `firstRL - 线距 + 1` | — | `firstRL + D - 线距 + 1` |

滚进 / 滚出段缺排：WAS-1.5 工区两端各让出半个排列宽没有 M；WAS-1.0 滚进段（`swath <`
`Firstswath + Spread/2`）只写 H、滚出段（`swath > Lastswath - Spread/2`）只写 L。

⚠ WAS-1.0 这两排比 WAS-1.5 的 L/M 偏**北半个排列宽**（不是落在 Middle 上）。
还没用真实数据验证过。

### 每排几条炮线 + V 码

```
每排炮线数 = (Rlineincrece - Slineincrece) / Slineincrece + 1
```

SPS 记录里的 V 码就是排号，DSS `sv_src` 文件的 `PointCd` 同值：

| 排 | SPS | DSS `PointCd` | 相对排列的位置 |
|---|---|---|---|
| Middle 中排 | `1V1` | 1 | `firstRL < realsl < lastRL` |
| High 前排 | `1V2` | 2 | `realsl > lastRL` |
| Low 后排 | `1V3` | 3 | `realsl < firstRL` |

### 排列窗（每 swath 的接收线范围）

`:587-595` / `:947-954`，两端裁到 `[FirstRline, LastRline]`：

```
frl = (swath - Firstswath - Spread/2) × Rlineincrece + FirstRline
lrl = (swath - Firstswath + Spread/2 - 1) × Rlineincrece + FirstRline
```

窗宽 = `Spread` 条接收线，随 swath 号向北滑。

### 范围怎么从工区边界推出来

设计侧不直接填线号/点号范围，而是从**满覆盖矩形** `Full Xmin/Xmax/Ymin/Ymax` 反推
（`:148-282`）。四步：

**1. 间距 → 号增量**（`:148-151`）

```
Rpointincrece = RP Intervel / 12.5        Rlineincrece = RL Intervel / 12.5
Spointincrece = SP Intervel / 12.5        Slineincrece = SL Intervel / 12.5
```

⚠ 设计参数文件里这四个间距是**米**，项目参数 `RLInterval`/`SLInterval` 是**号增量**——
两套单位并存。而且 VB 里这四个变量声明成 `Integer`（`:52`），**除不尽会悄悄四舍五入**
（101m → 8.08 → 8）；移植时用 `clng()`，并给警告而不是报错。

**2. 北边界 → 接收线范围**（`:157-231`）

```
line1 = (Full Ymin - Oy) × Rlineincrece / RL Intervel + Oline
line2 = (Full Ymax - Oy) × Rlineincrece / RL Intervel + Oline

往外扩：  WAS-1 扩 Spread/2 条；WAS-1.5 扩 Spread×3/4 条
FirstRline = 向下对齐到接收线网格        LastRline = 向上对齐
```

那 22 行 `Fix(...)` 分支（`:164-190`、`:201-227`）看着吓人，其实等价于 `floor`/`ceil`
各一句——VB 的 `Fix` 朝零取整，靠 `±Rlineincrece` 补偿负方向。移植时浮点先按 10 位
小数舍一下再取整，免得差一条线。

**3. 东边界 → 炮点范围**（`:234-280`）

```
point1 = (Full Xmin - SOx) × Spointincrece / SP Intervel + SOpoint
point2 = (Full Xmax - SOx) × Spointincrece / SP Intervel + SOpoint

FirstSpoint = 朝西对齐到炮点网格，再往西扩 Totalchannel/4 × Rpointincrece 个点号
LastSpoint  = 朝东对齐，再往东扩同样多
```

用的是**炮点侧起算** `SOx`/`SOpoint`，不是 `Ox`/`Opoint`。
⚠ `LastSpoint` 拿 `FirstSpoint` 当锚点算（`:267-272`），改 `Xmin` 会连带把 `Xmax`
那端挪一个步长；东西两侧的 `.5` 临界值还不一致（`:245` 用 `<=0.5`、`:254` 用 `<0.5`）。

**4. 一行推剩下的**（`:277-282`）

```
FirstSline  = FirstRline - Rlineincrece + 1       LastSline = LastRline + Rlineincrece - 1
FirstRpoint = FirstSpoint + 1                     LastRpoint = LastSpoint - 1
Lastswath   = Firstswath + (LastRline - FirstRline) / Rlineincrece + 1
```

炮点和接收点错开一个 12.5m 步长（`+1` / `-1`），所以设计上两者不共点。
`Lastswath` 是算出来的，不是输入。

### 设计侧的 XPS 道号

和 `preplan.py` 里 infill 炮点的 X 记录同一套逐线算法（`designsps.py` 的做法；
原 VB `:623-641` 等 13 处是同一套的拷贝，差别只在 `/ Rpointincrece` 与 `/2` 那档）：

```
xpsfrp = sp - Totalchannel/2 × Rpointincrece + 1
xpslrp = sp + Totalchannel/2 × Rpointincrece - 1     （Rpointincrece==1 时右端不 -1）
两端裁到 [FirstRpoint, LastRpoint]

x = 1..(lrl-frl)/Rlineincrece+1                      每条接收线一行
fchannel = 1（第一条线）；之后 = 上一条的 lchannel + 1  道号跨接收线连编
lchannel = fchannel + (xpslrp - xpsfrp) / 2          （Rpointincrece==1 时 + (xpslrp - xpsfrp)）
```

行格式与 `preplan.py:477-486` 的 `x_line` **逐字符相同**（`"X"` + 16 空格 + 10/10/6/5 +
`"1"` + 10/10/10 + `"1"`），移植时抽成共用函数。

### 设计输出文件

| 文件 | 内容 |
|---|---|
| `SPS/<swath>.sps` / `.xps` / `.rps` | **就是参数 `Path` 指向的预设计文件**，`run_preplan` 逐 swath 读它 |
| `Upload to DSS/<前缀>_sv_src_preplan.txt` | `Line,Station,PointCd,Easting,Northing,Swath`，全部设计炮点 |
| `Upload to DSS/<前缀>_sv_rec_preplan.txt` | `Line,Station,IndexCd,Easting,Northing`，全部设计接收点 |
| `Upload to DSS/<前缀>_sv_pplan_doc.txt` | 人读的 `PREPLAN SUMMARY SHEET` |
| `SCR Files/<前缀>_Script_*.scr` ×3 | 绘图脚本（边框 / 线号标注 / `SW####L·H·M` 标注） |

⚠ 设计侧的 SPS/RPS **没有 `H00` 头**（VB 直接 `FileOpen` 写记录），坐标用
`Format(x,"0.0")` 一位小数；`run_preplan` 的输出有 80 列 `H00` 头、坐标两位小数。两边别混。

### 设计参数对照（原 `Preplan Parameter.txt` ↔ 项目参数）

`!` 分隔的 `Key=Value`，和项目参数文件（逗号分隔）是两套：

| 设计侧 key | 项目参数 | 备注 |
|---|---|---|
| `Oline` `Opoint` `Ox` `Oy` | `SWSL` `SWSP` `SWPEasting` `SWPNorthing` | 同一个原点 |
| `Spread` | `RLSpreadinOneSW` | 40 |
| `Active RP`（`Totalchannel`） | `RLChannel` | 600 |
| `First Swath` | `MinSW` | `Lastswath` 是算出来的 |
| `RL Intervel` | `RLInterval` | ⚠ 米 vs 号增量 |
| `RP Intervel` | 硬编码 2 | `preplan.py:158` 也硬编码 |
| `SP Intervel` | `SLInterval` | 100m ↔ 8 号 |
| `SL Intervel` | **没有** | 炮线距，按 VB 注释例子是 25m ↔ 2 号 |
| `Full Xmin/Xmax/Ymin/Ymax` | **没有** | 满覆盖矩形 |
| `SOx` `SOpoint` | **没有** | 炮点侧起算 |
| `Linecount` | 项目名 | 只做文件名前缀 |
| `Block` | 项目名 | 只进汇总表抬头 |
| `BOline` `BOpoint` `BOx` `BOy` | 没有 | 只进汇总表 `Survey Origin:` 一行 |
| `SOy` `SOline` | 没有 | ⚠ **VB 读了但全程没用**（只出现在 `:116-123` 的赋值里） |
