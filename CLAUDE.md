# CLAUDE.md — S90 地震勘探放炮预设计工具（Python + PySide6）

> 业务规则 / 算法细节：见 [docs/geometry.md](docs/geometry.md)。用法见 [README.md](README.md)。
> 原版是 VB.NET WinForms（`Form1.vb`；DesignSPS 的原版是根目录未提交的 `Theo SPS Deisgn.vb`），
> Python 版用 `s90/` 包重写。

## 快速上手

- 启动 GUI：`python main.py`（需 PySide6，见 `pyproject.toml`；用 uv 时 `uv run python main.py`）
- `s90.core` 纯标准库，可脱离 GUI 直接调用：
  ```python
  from s90.core.preplan import run_preplan
  r = run_preplan(first_swath, last_swath, "local_data/SPSB5.S", "local_data/RPSB5.R", params=params, emit=print)
  ```
- 没有测试套件：改动后用真实数据跑单 swath（如 SW5000）对比输出文件。

## 目录结构（按职责分层）

```
main.py                  入口：PySide6 主窗口 MainWindow（QStackedWidget：欢迎页 / 工作区）
s90/
  core/                  纯算法层（无 Qt 依赖，可独立调用）
    sps_utils.py         VB 语义模拟（vb_val / vb_str / clng）、SPS 格式常量、SpsWriter / read_lines
    preplan.py           核心算法 run_preplan：逐 swath 分类、生成关系文件、震源分块、统计
    designsps.py         理论设计 derive() / run_design()：按观测系统几何出预设计 SPS/XPS/RPS
  data/                  数据与持久化
    project_manager.py   项目（projects/<名>/project.json）创建/加载/列表、参数文件解析/写出
    recdb.py             Rec SPS 库（项目文件夹下 recsps.db，sqlite）：存每次给仪器的 SPS 炮点坐标
  config/                参数定义
    param_schema.py      参数分组、中文标签、默认值、必需项 REQUIRED_KEYS、validate_params()
  ui/                    界面层（PySide6）
    ui_style.py          界面语义令牌 + GLOBAL_QSS：Apple 风（平 + 大圆角）。浅色 / 深色两套
                      令牌，导入时读 Windows 注册表（AppsUseLightTheme）挑一套，非 Windows
                      退回深色——所以主题在启动时定死，中途换系统主题要重启才生效。
                      画布 BG（浅 #f5f5f7）托白卡片 SURFACE，单一强调色 ACCENT；描边
                      STROKE 是 1px 半透明（#AARRGGBB），侧栏 / 顶栏用半透明 GLASS；
                      圆角同心 R_CARD = R_CTRL + PAD_CARD（8 + 16 = 24），卡片是
                      squircle_path() 的超椭圆路径（QSS border-radius 只能画圆弧）；
                      阴影走 card() 的 QGraphicsDropShadowEffect（Qt 只能一层，很轻）；
                      主按钮 #primary 放大一档（PAD_PRIMARY）。间距按 8px 栅格。QWidget
                      默认透明（底色由 QStackedWidget / QDialog 画），别在页面里写
                      QWidget { background } 的局部样式，会盖掉子按钮。
                      颜色只在这里定义，界面文件不要写死 hex；自检 tests/test_style.py
    ui_home.py           WelcomePage / WorkspacePage / PlaceholderPage
    ui_params.py         ParameterPage：参数表单、载入/保存/校验
    ui_recsps.py         RecSpsPage：检查 SPS → 产生 SPS → 修改 XPS
    ui_desigsps.py       DesignSpsPage：观测系统参数表单（理论 / 预设计的输入），
                      字段表数据驱动 GROUPS、换算提示 increce_line() 是纯函数
    ui_recmap.py         RecLibPage / RecMapView / render_image / split：Rec SPS 库页与可缩放点图
                      （黄=早先放过、蓝=这次入库且位置对得上、红=这次入库但库里没有）
docs/
  geometry.md            观测系统、分类逻辑、XPS、vib 分块（业务规则）
  sample_parameter_NIBANB5.txt              参数文件样例（新格式）
  sample_parameter_NIBANB5_legacy_format.txt 原 VB 样例（含废弃 key）
local_data/              本地实测数据 SPSB5.S / RPSB5.R 等（git 忽略）
```

依赖方向：`ui → core/data/config`；`data → core`；`core` 不依赖任何上层。
新增 UI 页面放 `s90/ui/`，在 `s90/ui/ui_home.py` 的 `PAGES` 里登记，在 `main.py` 的
`_page_for()` 里返回实例。

## 界面流程（codex 桌面风格）

- **欢迎页**：新建项目 / 最近项目列表（双击打开）。
- **项目工作区**：顶部栏只有项目名；左侧导航分两组——「工作计划」（DesignSPS /
  RecSPS / DailySPS / Rec SPS 库）和底部「参数」（参数设置 / 切换项目 / 参数文件提示），
  右侧内容区；参数未配置时工作页禁用。切换项目按钮在侧栏里（顶栏不再重复放）。
  `ui_home.py` 的 `NO_PARAM` 里的页不要求参数（Rec SPS 库只读项目文件夹里的 `recsps.db`），
  加新页时照这个写法。
- **参数设置页**：填写 / 载入参数文件（逗号或冒号格式自动识别）/ 选保存位置 /
  保存并校验；未知 key 原样保留；未保存离开会询问。保存后写 `param_file`、`param` 缓存、`configured`。
  排版同 DesignSPS 页：每张卡片两列、标签在输入框上面，只有 `Path` 占整行、保留「选择目录…」。
- **配置目录**：Windows `%APPDATA%\Shooting preplan support\`，macOS
  `~/Library/Application Support/Shooting preplan support/`，Linux `~/.config/Shooting preplan support/`；
  `projects/` 放项目，`last_project.txt` 记录上次打开的项目（启动自动恢复）。
- **DesignSPS 页**（理论 / 预设计；移植自根目录 `Theo SPS Deisgn.vb` 的
  `Button1_Click`）：不读实测数据，纯按观测系统几何算出「应该怎么放炮」，产出
  `run_preplan` 要吃的预设计文件——它是 RecSPS 页的上游。

  **⓪ 原程序长什么样**（`Theo SPS Deisgn.vb`，1123 行）
  一个类、一个按钮处理函数干完所有事：`Button1_Click`（`:28-1122`）顺序读参数 →
  算范围 → 逐 swath 写文件，没有任何函数拆分。外围就五处：
  - `Form1_Load`（`:10-17`）硬创建 `D:\Preplan`，不存在就 `MkDir` 然后 `Exit Sub`。
  - 保存目录靠 `TextBox1` **双击**弹 `FolderBrowserDialog`（`:19-27`）存进 `address`；
    没选就 `MsgBox("Please select the folder for saving!")`（`:36`）。
  - 参数文件路径写死 `D:\Preplan\Preplan Parameter.txt`（`:61`），`!` 分隔，一整串
    `If para(0) = "..." Then` 逐 key 读（`:62-140`）——**读不到的 key 静默留 0**，
    没有任何校验。
  - 没选观测系统就 `MsgBox("Please select the GEOMETRY!")` 退出（`:1117`），跑完弹
    `MsgBox("FINISH!")`（`:1115`）。没有进度、没有中断、没有错误处理。
  - 文件句柄：1 参数、2 `sv_src`、3 `sv_rec`、4/5/6 当前 swath 的 sps/xps/rps、
    11/12/13 三个 SCR、20 汇总表。四个输出目录都只在**不存在时** `MkDir`
    （`:13`/`:33`/`:370`/`:464`），存在就直接覆盖同名文件。

  **① 输入（页面上填，存进 `project.json` 的 `designsps` 字段）**
  照 `RecSpsPage` 存 `recsps` 字段的写法（`ui_recsps.py:290`），**不碰项目参数文件**——
  那是另一套参数世界，混进 `param_schema.py` 的 `GROUPS` 会乱。
  **已建成**六张卡片、24 个框（`s90/ui/ui_desigsps.py` 的 `GROUPS`，照 `ui_params.py`
  的 `card()` + `QFormLayout` 循环写法），按推导顺序摆（用户从上往下填 = 数据流方向）：
  - 保存与观测系统：保存目录（`TextBox1`）· 观测系统 `WAS-1`/`WAS-1.5`（`ComboBox1`）·
    文件名前缀（`Linecount`）
  - 起算点：起算线号 `Oline` · 起算点号 `Opoint` · 起算东坐标 `Ox` · 起算北坐标 `Oy`
  - 间距（**米**，不是号增量）：接收线距 · 接收点距 · 炮线距 · 炮点距
    （`RL`/`RP`/`SL`/`SP Intervel`）
  - 排列：单 swath 接收线数 `Spread` · 总道数 `Active RP`
  - 工区范围：起始 swath `First Swath` · 东最小/东最大 `Full Xmin` `Full Xmax` ·
    北最小/北最大 `Full Ymin` `Full Ymax`

  不做的框：`Lastswath`（是算出来的，`:282`）、`SOy` `SOline`（VB 读了全程没用）、
  `Block`（用项目名代替，改用「文件名前缀」）。
  `BOline/BOpoint/BOx/BOy` 单独一张卡片标「可选」，只进汇总表 `Survey Origin:` 一行。
  `SOx` `SOpoint` 做进「工区范围」卡片，占位写「留空则沿用 `Ox` / `Opoint`」——
  这样 ⑦ 第 1 条就不用等用户拍板了。

  **② 推导链**（`Theo SPS Deisgn.vb:148-282`；完整公式、两种观测系统的分段、
  参数对照表见 [docs/geometry.md](docs/geometry.md) 的「理论设计侧」一节）
  1. **间距 → 号增量**：`Rpointincrece = RP距/12.5` 等四个。⚠ VB 里这四个是 `Integer`
     （`:52`），除不尽会**悄悄四舍五入**（101m → 8.08 → 8），用现成的 `clng()`，
     给警告而不是报错。
  2. **北边界 → 接收线范围**：`line1/line2` 由 `Full Ymin/Ymax` 换算，往外扩
     `Spread/2`（WAS-1）或 `Spread*3/4`（WAS-1.5）条接收线，`FirstRline` 向下对齐网格、
     `LastRline` 向上对齐。那 22 行 `Fix(...)` 分支（`:164-190`、`:201-227`）看着吓人，
     其实等价于 `math.floor` / `math.ceil` 各一句——VB 的 `Fix` 朝零取整，靠
     `±Rlineincrece` 补偿负方向。浮点先按 10 位小数舍一下再取整，免得差一条线。
  3. **东边界 → 炮点范围**：`point1/point2` 由 `Full Xmin/Xmax` 换算（用**炮点侧**起算
     `SOx`/`SOpoint`），朝外对齐到炮点网格后各扩 `Totalchannel/4 * Rpointincrece` 个点号。
     ⚠ `LastSpoint` 是拿 `FirstSpoint` 当锚点算的（`:267-272`），改 `Xmin` 会连带把
     `Xmax` 那端挪一个步长。这段东西两侧的 `.5` 临界值不一致（`:245` 用 `<=0.5`、
     `:254` 用 `<0.5`）。
  4. **一行推剩下的**：`FirstSline = FirstRline - Rlineincrece + 1`、
     `LastSline = LastRline + Rlineincrece - 1`、`FirstRpoint = FirstSpoint + 1`、
     `LastRpoint = LastSpoint - 1`（炮点与接收点错开一个 12.5m 步长，不共点）、
     `Lastswath = Firstswath + (LastRline - FirstRline)/Rlineincrece + 1`。
  5. **逐 swath**（`:567-920` WAS-1.5、`:930-1094` WAS-1）：排列窗 `[frl, lrl]` 共
     `Spread` 条接收线，两端裁到 `[FirstRline, LastRline]`；三排炮 L/M/H 的排距 =
     排列宽 = `Rlperswath × Rlineincrece`，跟 `preplan.py` 里 `run_preplan` 的
     「炮点排定义」是同一套公式（那段按观测系统分 WAS-1.5 / WAS-1.0 两套 if）。WAS-1 只有 L、H 两排（滚进段只写 H、
     滚出段只写 L）；WAS-1.5 有 L/M/H 三排，五段：只H → M+H → M+H+L → M+L → 只L。
     每排含 `(Rlineincrece - Slineincrece)/Slineincrece + 1` 条炮线。
     SPS 里的 V 码 = 排号：`1V1` 中排、`1V2` 前排(H)、`1V3` 后排(L)，
     DSS `sv_src` 文件的 `PointCd` 同值。

  **③ 输出**（写到保存目录下）
  - `SPS/<swath>.sps` / `.xps` / `.rps` —— **就是参数 `Path` 指向的预设计文件**，
    RecSPS 页吃它。⚠ 设计文件**没有 `H00` 头**（VB 直接 `FileOpen` 写 S 记录），
    坐标用 `Format(x,"0.0")` 一位小数——和 `run_preplan` 输出的两位小数不一样，别混。
  - `Upload to DSS/<前缀>_sv_src_preplan.txt`（`Line,Station,PointCd,Easting,Northing,Swath`，
    全部设计炮点）、`_sv_rec_preplan.txt`（全部设计接收点，坐标 `"0.00"`）、
    `_sv_pplan_doc.txt`（人读的 `PREPLAN SUMMARY SHEET`：满覆盖矩形原始/建议、
    地表边界、swath 范围、线/点号范围、总 VP 数、首炮首收、测量原点）。
  - `SCR Files/<前缀>_Script_*.scr` 三个绘图脚本 —— **暂不做**：全是给看图软件排的硬编码
    偏移（350/425/460/62.5/1300），且 `:403` 的 `90` 与 `:437` 的 `900` 不一致；要用再补。

  **④ 代码怎么分**
  - `s90/core/designsps.py`（纯标准库、无 Qt）：**已建**。`derive(params)` 只算不写文件，
    返回号增量、四个范围、swath 数、预计炮点数 / 接收点数与警告；`run_design(params,
    out_dir, emit, cancel)` 内部先调 `derive` 再逐 swath 写文件。拆成两个函数是为了
    「跑之前先亮规模」那个确认框零重复代码。
  - `s90/ui/ui_desigsps.py` → `DesignSpsPage`：**已建**。卡片表单 + 间距换算提示 +
    「生成预设计」（primary）/「停止」两个按钮 + 运行结果卡片 + 日志区。**没有**单独的
    「保存参数」按钮——跑的时候顺手把表单写进 `project.data["designsps"]`（照
    `RecSpsPage` 存 `recsps` 的写法），下次打开还在。接线也做了：`main.py::_page_for()`
    返回真页面并留 `design_page` 引用（关窗口时 `shutdown()` 等后台线程停）、`ui_home.py` 的
    `PAGES` 描述改掉、`DesignSPS` 加进 `NO_PARAM`（它自己收一整套参数，不读项目参数文件）。
    字段表是数据驱动的（`GROUPS`），换算逻辑 `increce_line()` 是纯函数，
    自检 `tests/test_desigsps.py` 不启 Qt 就能跑。
    排版：两列、标签在输入框**上面**（放左边会把输入框挤窄），只有保存目录占整行；
    格子容器必须 `QSizePolicy.Expanding`——`QComboBox` 横向不拉伸，不设的话 grid
    会把左列压窄、右列吃掉剩余空间（带下拉框那张最明显）。
  - XPS 那 10 行固定列宽的拼装（VB 里有 5 处几乎一样的拷贝）与 `preplan.py` 里的那份
    **逐字符相同**，已抽成 `sps_utils.py` 的 `x_line()` 两边共用——这是约定 1
    （逐字符一致）该做的。`clng()` 也搬进了 `sps_utils.py`（`preplan.py` 改成 import）。

  **⑤ 交互要点**
  - 没有单独的「试算」按钮：「生成预设计」跑之前弹一个确认框，把 swath 范围与个数、
    预计炮点数 / 接收点数、以及「目录里已有 N 个 .sps，会被覆盖」一起亮出来（目录里
    已有 `<swath>.sps` 就覆盖，VB 是 `FileOpen` Output）。按 NIBANB5 粗算全工区是上亿行、
    十几 GB——**必须分批**，这个框就是防止手滑把整个工区一次性跑下去。
  - 间距框下面实时显示换算出的号增量（用户填米、代码用号增量，这是最容易错的一步）。
  - `QThread` 后台跑（照 `ui_recsps.py` 的 `_RunThread` 写法），「停止」按钮置一个
    `threading.Event`，`run_design` 逐 swath 查一次；跑的时候输入框置只读。

  **⑥ 校验（跑之前挡掉）**
  四个间距 > 0 且是 12.5 的整数倍（否则警告「会按 `clng` 四舍五入到 N」）；`Spread` 建议取
  偶数（`Spread/2` 用在分段判断里，奇数会算出半条线）；`Totalchannel` 建议能被 4 整除
  （`Totalchannel/4 * Rpointincrece` 是炮点范围的余量）；算出的 `FirstRline ≥ 1`、
  `LastSpoint > FirstSpoint`、swath 数 > 0。

  **⑦ 待定（没定之前不写代码）**
  1. ~~`SOx` / `SOpoint` 能否砍掉、复用起算点那组~~ 已按「留空则沿用 `Ox`/`Opoint`」
     做进表单。若你们工区里炮点起算和接收起算从来就是同一个，这两个框可以直接删。
  2. ~~间距填「米」还是「号增量」~~ 已按「米」做（照 VB），框下面实时显示换算出的
     号增量（`increce_line()`），不是 12.5 的整数倍时变橙色警告。
  3. `FirstSpoint` 那段朝外对齐要不要化简成一句：照抄还是统一东西两侧的 `.5` 临界值。
  4. 有没有这个 VB 跑出来的现成预设计目录可以拿来逐字符对齐验证；没有的话只能照公式
     反推，对不对得上诉诸人工核对。

  **⑧ 原程序里的坑（照抄还是修，逐条定）**
  这几处是原程序自己不一致的地方。照抄才能和 VB 的输出对得上，修掉才不会出现奇怪的
  道号——每条都得单独决定，别顺手改掉：
  - **`:636` 的 `lchannel` 写死 `/2`**：13 处 `lchannel = x * (...)` 里，只有 WAS-1.5 的
    「大滚进」分支是 `(xpslrp - xpsfrp) / 2 + 1`，其余 12 处都是 `/ Rpointincrece + 1`
    （`:674`、`:704`、`:738`、`:768`、`:799`、`:833`、`:863`、`:898`、`:992`、`:1024`、
    `:1052`、`:1081`）。`Rpointincrece == 2` 时两者相同，≠2 时这一段道号会算错。
  - **SCR 文字旋转角两个分支不一样**：WAS-1.5 那 8 行用 `90 0`（`:403-416`），WAS-1 那
    6 行用 `900 0`（`:437-446`）。各自整块一致，看不出是笔误还是有意。
  - **汇总表标签错位**：`:533` 的 `totalrp` 走 `≥ 1000000` 分支时标签写成
    `"Total VPs: "`，而 `:538` 的 `< 1000000` 分支写的是 `"Total Receiver Station: "`——
    前者是从 `totalsp` 那段（`:517`/`:522`）拷过来忘了改标签。
  - **`Fix` 朝零取整，不是朝下**：`:164-231` 那 4 段靠 `±Rlineincrece` 补偿负方向才
    等价于 `floor`/`ceil`。照抄时别把 VB 的 `Fix` 翻成 Python 的 `int()`（那也是朝零），
    要用 `math.floor`/`math.ceil` 并保留那个补偿项。
  - **只有 WAS-1 有 `If Rpointincrece = 1` 的分支**：`:981`/`:1013`/`:1041`/`:1070`
    四处算 `xpslrp` 时，接收点距 = 1 号（12.5m）就不 `-1`；WAS-1.5 那 5 处**没有**这个
    分支。照抄了。
  - **参数缺 key 静默留 0**（`:62-140` 一整串 `If` 没有 else）：Python 版反过来——
    缺 key 就报错，别拿 0 去算坐标。

- **RecSPS 页**（`ui_recsps.py`）：
  - 输入：实测 SPS / RPS 路径、起止 swath、震源分块数、观测系统（`combo_geo`，选项跟
    DesignSPS 共用 `ui_desigsps.GEOMETRIES`，传给 `run_preplan(..., geometry=)`）。
    都保存在 `project.json` 的 `recsps` 字段。
    分块数传给 `run_preplan(..., vib_blocks=N)`：Low/Mid/High 各按东坐标均分成 N 块
    （N=1 就是不分块）。
  - **检查 SPS**（`s90/core/sps_check.py`，移植自原版 `Button2_Click`）：只要选了实测
    SPS / RPS 就能跑，不需要线束范围。逐条检查实测炮点：重复、不在 12.5m 网格上、
    炮线/炮点号超出工区范围（`SWSL`～`MaxSL`、`MinSP`～`MaxSP`）、点距过密、
    非设计点号、infill 落在设计点、偏移交叉，结果写到
    `<sps 所在目录>/CheckSPS_Allresult/`（`result.txt` / `infill.sps` /
    `infill all.sps` / `WrongOffset.sps`）。返回值里的 `counts` 是按检查项的计数
    （key 见 `CHECK_ITEMS`），RecSPS 页的「检查结果」小卡片直接用它填数；改检查项时
    同步更新 `CHECK_ITEMS`。自检：`uv run python -m unittest discover -s tests -t .`。
  - **产生 SPS**：检查通过后才可用；`QThread` 里调 `run_preplan(..., params=项目参数,
    emit=日志回调)`，输出到 `<sps 所在目录>/SW<first>-SW<last>/`，界面显示统计与日志。
  - **观测系统选 `geometry`**：`run_preplan(..., geometry=)`，在「炮点排定义」那一段
    按观测系统分两套 if，各算各的 `LowFsp/LowLsp/middleFsp/middleLsp/HighFsp/HighLsp`，
    没有的那一排给 0（下游循环本来就靠 0 跳过）。排距 `D = RLSpreadinOneSW + Rlineincrece`
    = `Rlperswath × Rlineincrece`，`firstRL = (swath - MinDoubleSW)×Rlineincrece + MinRL`
    是排列窗下沿线号。
    - `WAS-1.5` 三排 L/M/H：`L = firstRL - D/2 - 线距 + 1`，M / H 各往上一个 D；
      工区两端各让出半个排列宽没有中炮（原样，一字没改）。
    - `WAS-1.0` 两排 L/H（照 `Theo SPS Deisgn.vb:942-945`）：`L = firstRL - 线距 + 1`、
      `H = firstRL + D - 线距 + 1`；滚进段（`swath < minsw + Spread/2`）只有 H，
      滚出段（`swath > maxsw - Spread/2`）只有 L。
    ⚠ WAS-1.0 这条**还没用真实数据跑过**——它跟 WAS-1.5 的排号差半个排列宽，
    能不能对上得看 DesignSPS 出的预设计文件。
  - **修改 XPS**：确认 `combine sps/sw<first>-<last> to recorder.xps` 已生成并显示行数
    （该文件由 `run_preplan` 直接写出，不重复生成）。
- **Rec SPS 库**（第 4 个导航页，`ui_recmap.py` 的 `RecLibPage` + `s90/data/recdb.py`）：
  与上面三步无关，不用参数。「入 SPS 到库…」弹文件框，把选中的 SPS 里每条 S 记录的东/北
  坐标存进 `<项目文件夹>/recsps.db`（只存坐标，不存炮线/炮点号）。清单列出每次入库，选中
  一行点「删除这次」就删掉那次（连同它的炮点）；「画从第几次到第几次」两个数选画哪几次，
  范围内最新的一次当「这次」。「全图」回到全部点。
  点图分三色：黄=早先放过、蓝=这次入库且坐标和库里某个点完全一样、红=这次入库但库里没有
  这个位置（`split()` 判的就是坐标全等，炮点都落在 12.5m 网格上）。`RecMapView` 的交互：
  滚轮以光标为中心缩放、左键拖动平移、**右键**拖动框选放大。视图框铺满整幅画面（东西撑满宽、
  南北撑满高，各自算比例，会拉伸变形）。点按格子分桶（`CELLS`），缩放/平移只翻框内的格子；
  视图盖住全部点时跳过挑点、直接画原始分组。
- DailySPS 目前是占位页（`PlaceholderPage`）；DesignSPS 见上面那一大段。

## 关键约定（改动时务必保持）

1. **输出逐字符一致**：SPS 固定列宽，下游严格解析。文件头 80 列、`"  1G1"` 后 21 空格、
   `"X"` 后 18 空格、S 记录 `"S  "+%.2f+...` 按 VB 字面量还原；行尾 CRLF。
2. **VB 语义模拟**（`s90/core/sps_utils.py`）：`vb_val()`≈`Val()`、`vb_str()`≈`CStr(Double)`
   （整数去 `.0`）、`clng()`≈`CLng()`（银行家舍入）。这三处不对输出就会错。
3. **固定小数**：`fmt2`=`Format(x,"0.00")`、`fmt1`=`Format(x,"0.0")`、`fmt4`=`Format(x,"0.0000")`。
4. **XPS 正点匹配**用原始 5 字符（`Mid(line,20,5)+Mid(line,30,5)`）做 Join 键，不是 `vb_str` 后的值。
5. **效率**：实测 sps/rps 只读一次并预解析；炮点按 `sl1`/`realsl` 排序索引、逐 swath 二分；
   接收点按接收线号索引；`vb_val` 先 `float()` 快路径；XPS 偏移匹配用 dict。
6. 项目名不能含路径分隔符（替换为 `_`）；参数文件被移走时退回 `param` 缓存。

## 运行输出

- 输出根 = `os.path.dirname(sps_file)`，写 `<根>/SW<first>-SW<last>/`：`design sps/`、`rec/`、
  `withoutinfill sps/`、`Offset files/`、`skip/`、`infill/`、`combine sps/`、`vib/`，
  以及 `SW<first>-SW<last>.csv`、`_statistics.csv`、` Swath ID.txt`。
- 预设计目录 `Path` 需含 `<swath>.sps/.rps/.xps`（逐 swath 读取）；单 swath 首次运行慢主要是复制预设计文件。

## 状态 / 待办

- ✅ `run_preplan` 核心算法 + 界面（欢迎页 / 参数页 / RecSPS 页）已用真实数据跑通：
  SW5000、SW5100、SW5001-SW5003（140 万炮点、111 万接收点）；单 swath 约 6-12s，后续 swath 约 0.1s。
- ⚠ 参数样例 `docs/sample_parameter_NIBANB5.txt` 中的 `Path` 旧写法 `Z:\03_SPS design\012 ...`
  少了/多个前导 0，实际为 `Z:\03_SPS design\12 NIBAN-JAWB Block5\SPS`。
- ⏳ 尚未与 VB 原程序逐字节对比（真实数据全为正点，offset/infill 分支未被真实数据触发过）。
- ✅ DesignSPS：界面 + 算法都做了（`designsps.py` 的 `derive()` / `run_design()`，
  `ui_desigsps.py` 的 24 个框 + 「生成预设计」/「停止」，自检 `tests/test_desigsps.py`
  共 42 项全过）。⚠ **还没跟 VB 的输出对过**——没有现成预设计目录可比（⑦ 第 4 条），
  只能用公式反推，对不对得上诉诸人工核对。SCR 绘图脚本没做。⑦ 里剩下第 3、4 条没定。
  DailySPS 还没设计。
- ⏳ Rec SPS 库已跑通（自检 `tests/test_recdb.py`），但还没用真实 SPS 试过。速度：50 万点
  全图约 1.1s，放大后重画约 7ms——慢的只有「全图」和范围选得很宽的时候。
  「不一致」只按坐标全等判，库里不存炮线/炮点号，所以同一位置换了号看不出来。
