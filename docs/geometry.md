# 观测系统与算法说明

> 算法与业务规则参考。代码结构见 [CLAUDE.md](../CLAUDE.md)，用法见 [README.md](../README.md)。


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
