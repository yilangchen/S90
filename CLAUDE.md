# CLAUDE.md — 地震勘探放炮预设计工具（SPS 处理）

## 项目概述

这是一个**地震勘探采集放炮预设计 / SPS 格式数据处理**工具。原版是 VB.NET WinForms（`Form1.vb`），
现在正在用 **Python + PySide6（Qt）** 重写核心主算法（原 `Button1_Click`）。

核心功能：把 MESA 实测炮点坐标与预设计网格对比，按偏差做合规分类（正点/偏移/infill/skip），
并生成下游软件（如 MESA）可读的 SPS 关系文件。

SPS 三种文件：
- `.sps` — 炮点（Source）
- `.rps` — 接收点（Receiver）
- `.xps` — 炮点↔接收道关系（Relation/Cross）

---

## 观测系统（acquisition geometry）——最重要

### 类型与方向

**正交线束型（orthogonal swath）**：

- 接收线（RL）沿 **inline = 东西方向** 铺设，接收点（RP）沿接收线排列。
- 接收线沿 **crossline = 南北方向** 逐条排列。
- 炮点沿东西方向按炮点距排列，炮线（SL）沿南北分布。

代码里的换算直接体现这一点——**用北坐标算线号、用东坐标算点号**：

```
realsl = (cory - Originalcory) / 12.5 + Originalline   # 炮线号 ← 北坐标
realsp = (corx - Originalcorx) / 12.5 + Originalpoint   # 炮点号 ← 东坐标
```

### 网格 / 面元

- 面元（bin）= **25m × 25m**；半个面元 = 12.5m。
- 线号 / 点号最小增量 1 = **12.5m**（所以换算除以 12.5）。
- 起算点（原点）由参数文件定义：`SWSL`（起算炮线）、`SWSP`（起算炮点）、
  `SWPEasting`（起算东坐标）、`SWPNorthing`（起算北坐标）。

### 接收系统

| 要素 | 变量 / 参数 key | 含义 |
|---|---|---|
| 接收线距 | `Rlineincrece` / `RLInterval` | 相邻接收线号差 |
| 接收点距 | `Rpointincrece = 2`（硬编码） | 相邻接收点点号差 2 = 25m |
| 单 swath 接收线数 | `Rlperswath` / `RLSpreadinOneSW` | ⚠ 参数 key 是 `RLSpreadinOneSW`，但存进 `Rlperswath` |
| 排列宽度 | `RLSpreadinOneSW = (Rlperswath-1)*Rlineincrece` | 一条 swath 从首到尾接收线的距离 |
| 总道数 | `Totalchannel` / `RLChannel` | |
| 接收站范围 | `MinRL` / `MaxRL` / `MinRP` / `MaxRP` | 接收线号范围 + 每条线统一的接收点范围（规则矩形，替代原 `Designrps` 文件） |

### 炮点系统

| 要素 | 变量 / 参数 key | 含义 |
|---|---|---|
| 炮点距 | `SLInterval` | 炮点号增量 |
| 允许最大 inline 偏移 | `offsetmax` / `MaxOffset` | = 2 salvo；1 salvo = `offsetmax/2` |
| 工区边界 swath | `minsw` / `maxsw` / `MinSW` `MaxSW` | 中炮范围用（**新增，去除硬编码**） |
| 中炮线号 | `MinDoubleSW` | 中炮的基准线号；缺省自动按 `MinSW + Rlperswath/2` 推导（5000+40/2=5020） |

### 炮排布置（每 swath 三排炮）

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

### 中炮（Middle 排）存在的条件 —— 关键，已去除硬编码

```
minsw + Rlperswath/2  <  swath  <  maxsw - Rlperswath/2
```

- 工区两端各让出 **半个排列宽（Rlperswath/2 个 swath）** 没有中炮。
- 原 VB 代码写死 `swath <= 5882 And swath >= MinDoubleSW`（`5882` 是工区硬编码）；
  现已改为从参数文件读 `MinSW` / `MaxSW`（即 `minsw` / `maxsw`）。
- 不满足条件时 `middleFsp = middleLsp = 0`（即无中排炮）。

### 炮点偏差分类（核心判定逻辑）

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

### XPS 关系生成

- 每个炮点对应 `Totalchannel` 道，沿接收线向两侧展开。
- 对每条接收线，用 `MinRP/MaxRP` 把接收点截断到接收站范围，逐线编道号 `fchannel/lchannel`。
- 接收线号范围从该 swath 的 xps 文件解析，并裁剪到 `[MinRL, MaxRL]`。
- infill 炮点需按 `totalrpline = (maxrline - minrline)/Rlineincrece + 1` 逐线生成关系。

### 震源分块（vib 分块）

- 先按炮点相对接收排列的位置分三组：`Low`(realsl<firstRL) / `Mid`(firstRL<realsl<lastRL) / `High`(realsl>lastRL)。
- 每组再按**东坐标 corx** 均分成 `nblocks` 块，输出 `_L1.._Ln`、`_M1.._Mn`、`_H1.._Hn`。
- `nblocks` 由用户在界面上直接输入（默认 1），**不再读取 `Splitvib` 文件**。
- 分界：每组从 `mincorx = Originalcorx - 2.5` 到 `maxcorx = max(组内 corx)` 均分，
  第 i 块 `[mincorx+(i-1)w, mincorx+i w)`，最后一块右端闭到 `maxcorx`（`w=(max-min)/n`）。

---

## 代码结构（Python 重写）

| 文件 | 职责 | 对应原 VB |
|---|---|---|
| `sps_utils.py` | 参数读取、`Val`/`CStr`/`CLng` 模拟、SPS 格式常量、文件读写 | `Form1_Load` + 各 `PrintLine` 字面量 |
| `preplan.py` | 核心主算法 `run_preplan()`：逐 swath 分类、生成关系文件、震源分块、统计 | `Button1_Click` |
| `main.py` | PySide6 主窗口 `MainWindow`：`QStackedWidget` 在欢迎页 / 工作区之间切换，恢复上次项目、参数页未保存确认 | `Form1` |
| `ui_home.py` | `WelcomePage`（新建项目 / 最近项目列表）、`WorkspacePage`（左侧导航 + 顶部栏 + 右侧内容区）、`PlaceholderPage`（DesignSPS / RecSPS / DailySPS 占位） | — |
| `ui_params.py` | `ParameterPage`：表单填写、载入参数文件、选择保存位置与格式（逗号/冒号）、保存并校验 | — |
| `ui_recsps.py` | `RecSpsPage`：选实测 SPS/RPS → 线束范围 → 检查 SPS → 产生 SPS（后台线程调 `run_preplan`）→ 修改 XPS（合并各 swath 的 recorder xps 到 `combine sps/sw<first>-<last> to recorder.xps`） | — |
| `ui_style.py` | 深色主题 QSS 常量、`muted_label()` | — |
| `project_manager.py` | 项目（= `projects/<名>/project.json`）创建/加载/列表、参数文件解析与写出（UTF-8；兼容 `Key,Value` 与 `Key: Value`） | — |
| `param_schema.py` | 参数分组、中文标签、默认值、必需项（`REQUIRED_KEYS`）与 `validate_params()` | — |

界面流程（codex 桌面版风格）：
- 欢迎页输入名称 → **新建项目** → 自动进入参数设置页；最近项目双击/打开。
- 项目工作区：顶部栏显示项目名 + 参数文件名（未配置为黄色提示），左侧导航为
  参数设置 / DesignSPS / RecSPS / DailySPS；参数未配置时三个工作页禁用。
- 参数设置页：可填写、**载入参数文件**（逗号或冒号格式自动识别）、选择保存路径
  （默认 `<配置目录>/parameters/parameter_<项目名>.txt`）、保存并校验；未知 key 原样保留；
  未保存离开会询问。保存后 `project.json` 里写入 `param_file`、`param` 缓存与 `configured`。
- 配置目录：Windows `%APPDATA%\Shooting preplan support\`，macOS
  `~/Library/Application Support/Shooting preplan support/`，Linux `~/.config/Shooting preplan support/`；
  其中 `projects/` 放项目，`last_project.txt` 记录上次打开的项目（启动自动恢复）。
- 注意：项目名不能含路径分隔符（会被替换为 `_`）；参数文件被移走时退回 `param` 缓存。
- RecSPS 页（`ui_recsps.py`）：输入（SPS/RPS 路径、起止 swath）保存在 `project.json` 的 `recsps` 字段；
  「检查 SPS」校验文件存在 + 预设计目录 `<swath>.sps/.xps` 齐全；「产生 SPS」通过后才可用，
  在 `QThread` 里调 `run_preplan(..., params=项目参数, emit=日志回调)`，输出在 `<sps 所在目录>/SW<first>-SW<last>/`；
  「修改 XPS」把各 swath `rec/sw<N>_sps_for_recorder/sw<N> to recorder.xps` 的 `X` 行合并到
  `combine sps/sw<first>-<last> to recorder.xps`（只含 X 行，与 run_preplan 的 combine xps 相同语义）。
- `run_preplan` 新增可选参数 `emit(line)` 日志回调，返回 dict 增加 `first_swath` / `last_swath`。

### 关键约定（重写时务必保持）

1. **输出逐字符一致**：SPS 是固定列宽，下游软件严格解析。文件头 80 列、
   `"  1G1"` 后 21 空格、`"X"` 后 18 空格、S 记录 `"S  "+%.2f+...` 等都已按 VB 字面量还原；行尾用 CRLF。
2. **VB 语义模拟**（`sps_utils.py`）：
   - `vb_val()` ≈ `Val()`：解析字符串开头数字，空串返回 0。
   - `vb_str()` ≈ `CStr(Double)`：整数 `29241.0` → `"29241"`（去 `.0`），非整数 `12.5` → `"12.5"`。
   - `clng()` ≈ `CLng()`：银行家舍入到整数。
   - 这三处不处理对，输出就会错。
3. **固定小数**：`fmt2`=`Format(x,"0.00")`、`fmt1`=`Format(x,"0.0")`、`fmt4`=`Format(x,"0.0000")`。
4. **XPS 正点匹配**用原始 5 字符（`Mid(line,20,5)+Mid(line,30,5)`）做 Join 键，不是 `vb_str` 后的值——忠实复现 VB 的 LINQ Join 语义。
5. **效率优化**：
   - 实测 sps/rps 只在函数开头读一次并预解析（原 VB 每个 swath 都重读一遍）；
   - 炮点按 `sl1`（设计炮线）和 `realsl`（实际炮线）排序建索引，逐 swath 用二分只取落入三排炮范围的候选，不再全量扫描 140 万条；
   - 接收点按接收线号建索引（预先拼好 rec 行），逐 swath 二分取范围；
   - `vb_val` 先走 `float()` 快路径，失败才回退预编译正则；
   - 震源分块所需的炮点记录在主循环内直接缓存，不再回读 recsps 文件；XPS 偏移匹配用 dict 做 O(1) 查找。

---

## 运行 / 输出 / 调试

- `python main.py` — 启动 GUI（需 PySide6）。`preplan.py`/`sps_utils.py` 纯标准库，
  可脱离 GUI 直接调用：
  ```python
  from preplan import run_preplan
  r = run_preplan(first_swath, last_swath, "SPSB5.S", "RPSB5.R", vib_blocks=1)
  ```
  （`params=None` 时自动读参数文件；不传 `progress_callback` 则无进度回调）
- 没有测试套件；改动后用真实数据跑单个 swath（如 SW5000）冒烟验证，比对输出文件即可。
- 输出根目录 = `os.path.dirname(sps_file)`，所有结果写到 `<根>/SW<first>-SW<last>/`：
  `design sps/`（预设计 .sps/.rps/.xps 副本，`Path` 目录里按 `<swath>.sps` 等复制）、
  `rec/`（按 swath 分子目录 `sw<N>_sps_for_recorder/`，含 recsps/recrps/recxps）、
  `withoutinfill sps/`、`Offset files/*.off`、`skip/*.skip`、`infill/*.infill*`、
  `combine sps/`（`sw%first-%last to recorder.{sps,rps,xps}`）、
  `vib/`（`_L/_M/_H<i>_sps_for_vib` 子目录）、`SW<first>-SW<last>.csv`、
  `SW<first>-SW<last>_statistics.csv`、`SW<first>-SW<last> Swath ID.txt`。
- 读取 `design sps/<swath>.xps` 与 `designspsfile` 是逐 swath 的，路径依赖 `Path` 下的预设计文件存在；
  单 swath 首次运行慢主要就是这部分文件复制/读取。

## 当前状态 / 待办

- ✅ 三个 Python 文件已写完，语法/import 检查通过，工具函数单测通过，GUI 冒烟测试通过。
- ✅ 已用真实数据（`SPSB5.S` 115MB / `RPSB5.R` 91MB，140 万炮点、111 万接收点）跑通：
  SW5000、SW5100、SW5001-SW5003。单 swath 约 6-12s（含从 Z 盘复制预设计文件），
  连续范围时后续 swath 约 0.1s。二分候选集与全量扫描结果已比对一致。
- ⚠ 参数文件 `Path` 写的是 `Z:\03_SPS design\012 NIBAN-JAWB Block5\SPS`，
  实际目录是 `Z:\03_SPS design\12 NIBAN-JAWB Block5\SPS`（没有前导 0），需要改。
- 参数文件位置：`%APPDATA%\Shooting preplan support\NIBANB5.txt`
  （`sps_utils.parameter_file_path()`；库里根目录另有一份同名样例 `NIBANB5.txt`，其 `Path` 指向 `D:\000_NIBAN-JAWB Block5\06_Original`）
  需要的 key：
  `SWSL, SWSP, SWPEasting, SWPNorthing, RLInterval, RLChannel, MinRL, MaxRL, MinRP, MaxRP, RLSpreadinOneSW, Path, MaxSL, MinSP, MaxSP, SLInterval, MaxOffset, MinSW, MaxSW`
  （`Designsps` / `Designrps` / `Splitvib` 已不再需要；`MinDoubleSW` 可选，缺省 = `MinSW + Rlperswath/2`）
- ⏳ 尚未与 VB 原程序的输出逐字节对比（真实数据都是满正点，offset/infill 分支还没被真实数据触发过）。
