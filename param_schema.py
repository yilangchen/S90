"""
param_schema.py —— 参数定义（分组、名称、校验规则、必需项）

字段：
  key, label, group, default（新建参数时预填）, required（运行必需）,
  kind: "number"（数值）| "path"（路径，可为相对路径）
"""

import os

REQUIRED_KEYS = [
    "SWSL", "SWSP", "SWPEasting", "SWPNorthing", "RLInterval", "RLChannel",
    "MinRL", "MaxRL", "MinRP", "MaxRP", "RLSpreadinOneSW", "Path",
    "SLInterval", "MaxOffset", "MinSW", "MaxSW",
]

# (group title, [(key, label, kind, default, required), ...])
GROUPS = [
    ("起算点 / 原点（SW 起算炮线炮点）", [
        ("SWSL", "起算炮线 SWSL", "number", "29251", True),
        ("SWSP", "起算炮点 SWSP", "number", "45961", True),
        ("SWPEasting", "起算东坐标 SWPEasting (m)", "number", "0", True),
        ("SWPNorthing", "起算北坐标 SWPNorthing (m)", "number", "0", True),
    ]),
    ("接收系统", [
        ("RLInterval", "接收线距 RLInterval", "number", "10", True),
        ("RLChannel", "总道数 RLChannel", "number", "600", True),
        ("RLSpreadinOneSW", "单 swath 接收线数 RLSpreadinOneSW", "number", "40", True),
        ("MinRL", "最小接收线号 MinRL", "number", "0", True),
        ("MaxRL", "最大接收线号 MaxRL", "number", "0", True),
        ("MinRP", "最小接收点号 MinRP", "number", "0", True),
        ("MaxRP", "最大接收点号 MaxRP", "number", "0", True),
    ]),
    ("炮点系统", [
        ("SLInterval", "炮点距 SLInterval", "number", "8", True),
        ("MaxOffset", "允许最大 inline 偏移 MaxOffset (m)", "number", "200", True),
        ("MinSW", "工区最小 swath MinSW", "number", "5000", True),
        ("MaxSW", "工区最大 swath MaxSW", "number", "5902", True),
        ("MinDoubleSW", "换算基准 swath MinDoubleSW（可选，缺省 MinSW+Rlperswath/2）", "number", "", False),
        ("MaxSL", "最大炮线号 MaxSL（可选）", "number", "", False),
        ("MinSP", "最小炮点号 MinSP（可选）", "number", "", False),
        ("MaxSP", "最大炮点号 MaxSP（可选）", "number", "", False),
    ]),
    ("预设计文件", [
        ("Path", "预设计目录 Path（<swath>.sps/.xps 所在目录）", "path", "", True),
    ]),
]

_SCHEMA = [(k, label, kind, default) for _, items in GROUPS
           for (k, label, kind, default, _required) in items]
LABELS = {k: label for (k, label, _, _) in _SCHEMA}
KINDS = {k: kind for (k, _, kind, _) in _SCHEMA}
DEFAULTS = {k: default for (k, _, _, default) in _SCHEMA}


def validate_params(params):
    """校验参数：返回 (错误文字列表, 警告文字列表)。"""
    errors, warnings = [], []
    for k in REQUIRED_KEYS:
        v = str(params.get(k, "")).strip()
        if not v:
            errors.append("缺少必需参数：%s" % LABELS.get(k, k))
    for k, v in params.items():
        if k not in KINDS:
            continue
        v = str(v).strip()
        if not v:
            continue
        kind = KINDS[k]
        if kind == "number":
            try:
                float(v)
            except ValueError:
                errors.append("%s 必须是数字（当前：%s）" % (LABELS.get(k, k), v))

    # 逻辑检查
    try:
        if params.get("MinSW") and params.get("MaxSW") and \
                float(params["MinSW"]) >= float(params["MaxSW"]):
            errors.append("MinSW 必须小于 MaxSW")
        if params.get("MinRL") and params.get("MaxRL") and \
                float(params["MinRL"]) > float(params["MaxRL"]):
            errors.append("MinRL 不能大于 MaxRL")
        if params.get("MinRP") and params.get("MaxRP") and \
                float(params["MinRP"]) > float(params["MaxRP"]):
            errors.append("MinRP 不能大于 MaxRP")
        if params.get("RLInterval") and float(params["RLInterval"]) <= 0:
            errors.append("RLInterval 必须大于 0")
        if params.get("RLSpreadinOneSW") and float(params["RLSpreadinOneSW"]) <= 0:
            errors.append("RLSpreadinOneSW 必须大于 0")
        vo = float(params.get("MaxOffset") or 0)
        if vo <= 0:
            errors.append("MaxOffset 必须大于 0")
    except (ValueError, TypeError):
        pass
    if params.get("Path") and not os.path.isdir(str(params["Path"])):
        warnings.append("预设计目录不存在（运行时可能找不到预设计文件）：%s" % params["Path"])
    return errors, warnings

