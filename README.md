# S90 — 地震勘探放炮预设计工具

把 MESA 实测炮点坐标与预设计网格对比，按偏差分类（正点 / 偏移 / infill / skip），
生成下游软件（如 MESA 接收仪器）可读的 SPS 关系文件（`.sps` 炮点、`.rps` 接收点、`.xps` 炮点↔接收道关系）。
从 VB.NET WinForms 原版重写为 Python + PySide6，界面为 codex 桌面风格。

## 运行

```bash
# 安装依赖（任选其一）
uv sync              # 推荐，按 uv.lock 创建虚拟环境
pip install pyside6

# 启动 GUI
python main.py
```

核心算法 `s90.core` 不依赖 Qt，可单独调用：

```python
from s90.core.preplan import run_preplan
r = run_preplan(first_swath=5000, last_swath=5001,
                sps_file="local_data/SPSB5.S", rps_file="local_data/RPSB5.R",
                params=params,       # dict，可省略（读 sps_utils.load_parameters()）
                emit=print)          # 可选日志回调
```

> 注意：当前 `params=None` 时从旧路径 `%APPDATA%\Shooting preplan support\NIBANB5.txt` 读取；
> 通过 GUI 使用时参数来自项目的 `project.json`。

## 使用流程

1. 欢迎页 **新建项目**（或打开最近项目）→ 自动进入 **参数设置**。
2. 参数设置页填写或 **载入参数文件**（`Key,Value` 或 `Key: Value` 格式均可），选保存位置，保存并校验。
   参数样例见 [`docs/sample_parameter_NIBANB5.txt`](docs/sample_parameter_NIBANB5.txt)。
3. 左侧导航进入 **RecSPS**：
   1. 选择实测炮点 SPS 文件、实测接收点 RPS 文件，填起止 swath；
   2. 点 **检查 SPS** — 校验文件与预设计目录 `<swath>.sps/.xps` 是否齐全；
   3. 点 **产生 SPS** — 后台运行算法，输出到 `<sps 所在目录>/SW<first>-SW<last>/`；
   4. 点 **修改 XPS** — 确认合并的 `combine sps/sw<first>-<last> to recorder.xps`。

输出目录内容：`design sps/`（预设计副本）、`rec/`（各 swath 的 recorder sps/rps/xps）、
`combine sps/`（整个线束范围合并版）、`vib/`（震源分块）、`Offset files/`、`infill/`、`skip/`、
`withoutinfill sps/` 及统计 CSV / Swath ID 文本。

## 项目结构

```
main.py          GUI 入口
s90/
  core/          纯算法：run_preplan 与 SPS 工具函数（无 Qt 依赖）
  data/          项目/参数文件读写
  config/        参数定义与校验
  ui/            PySide6 界面（欢迎页、参数设置、RecSPS…）
docs/
  geometry.md    观测系统 / 分类规则 / XPS / 震源分块（业务说明）
  sample_parameter_NIBANB5.txt   参数文件样例（新格式）
  sample_parameter_NIBANB5_legacy_format.txt  原 VB 参数文件样例（含已废弃的 Designsps/Designrps/Splitvib）
local_data/      本地实测数据（*.S / *.R，大文件，git 忽略）
```

## 文档

- [CLAUDE.md](CLAUDE.md) — 开发约定、目录职责、关键事项
- [docs/geometry.md](docs/geometry.md) — 观测系统与算法（线号/点号换算、三排炮、分类、XPS、vib 分块）
