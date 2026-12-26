# CLAUDE.md — S90 地震勘探放炮预设计工具（Python + PySide6）

> 业务规则 / 算法细节：见 [docs/geometry.md](docs/geometry.md)。用法见 [README.md](README.md)。
> 原版是 VB.NET WinForms（`Form1.vb`），Python 版用 `s90/` 包重写。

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
  data/                  数据与持久化
    project_manager.py   项目（projects/<名>/project.json）创建/加载/列表、参数文件解析/写出
    recdb.py             Rec SPS 库（项目文件夹下 recsps.db，sqlite）：存每次给仪器的 SPS 炮点坐标
  config/                参数定义
    param_schema.py      参数分组、中文标签、默认值、必需项 REQUIRED_KEYS、validate_params()
  ui/                    界面层（PySide6）
    ui_style.py          界面语义令牌 + GLOBAL_QSS：macOS / Apple HIG 风。浅色 / 深色两套
                      令牌，导入时读 Windows 注册表（AppsUseLightTheme）挑一套，非 Windows
                      退回深色——所以主题在启动时定死，中途换系统主题要重启才生效。
                      圆角固定两档 R_CTRL（控件）/ R_CARD（卡片）；Qt 的 QSS 不支持
                      box-shadow，卡片的柔和阴影走 card() 里的 QGraphicsDropShadowEffect。
                      颜色只在这里定义，界面文件不要写死 hex；自检 tests/test_style.py
    ui_home.py           WelcomePage / WorkspacePage / PlaceholderPage
    ui_params.py         ParameterPage：参数表单、载入/保存/校验
    ui_recsps.py         RecSpsPage：检查 SPS → 产生 SPS → 修改 XPS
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
- **项目工作区**：顶部栏（项目名 + 参数文件名）、左侧导航（参数设置 / DesignSPS /
  RecSPS / DailySPS / Rec SPS 库），右侧内容区；参数未配置时工作页禁用。
  `ui_home.py` 的 `NO_PARAM` 里的页不要求参数（Rec SPS 库只读项目文件夹里的 `recsps.db`），
  加新页时照这个写法。
- **参数设置页**：填写 / 载入参数文件（逗号或冒号格式自动识别）/ 选保存位置 /
  保存并校验；未知 key 原样保留；未保存离开会询问。保存后写 `param_file`、`param` 缓存、`configured`。
- **配置目录**：Windows `%APPDATA%\Shooting preplan support\`，macOS
  `~/Library/Application Support/Shooting preplan support/`，Linux `~/.config/Shooting preplan support/`；
  `projects/` 放项目，`last_project.txt` 记录上次打开的项目（启动自动恢复）。
- **RecSPS 页**（`ui_recsps.py`）：
  - 输入：实测 SPS / RPS 路径、起止 swath、震源分块数（保存在 `project.json` 的 `recsps` 字段）。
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
- DesignSPS / DailySPS 目前是占位页（`PlaceholderPage`）。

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
- ⏳ DesignSPS / DailySPS 页面待实现。
- ⏳ Rec SPS 库已跑通（自检 `tests/test_recdb.py`），但还没用真实 SPS 试过。速度：50 万点
  全图约 1.1s，放大后重画约 7ms——慢的只有「全图」和范围选得很宽的时候。
  「不一致」只按坐标全等判，库里不存炮线/炮点号，所以同一位置换了号看不出来。
