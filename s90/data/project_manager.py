"""
project_manager.py —— 项目（工作区）管理

一个项目 = 一个文件夹，里面固定有 project.json：
  {
    "name": "NIBAN Block5",
    "param_file": ".../parameter.txt",      # 参数文件（缺失/null 表示未配置）
    "param": { "SWSL": "29251", ... },       # 参数缓存（参数文件被移走时仍可用）
    "param_format": "comma",                 # 参数文件格式：comma(逗号) / colon(冒号, 原 VB 参数文件格式)
  }

配置目录：
  Windows   %APPDATA%\\Shooting preplan support\\projects\\<项目文件夹>
  其他      ~/Library/Application Support/Shooting preplan support/projects/  (macOS)
            ~/.config/Shooting preplan support/projects/                       (Linux)
"""

import json
import os

from s90.core.sps_utils import read_lines

PROJECT_FILENAME = "project.json"


def base_dir():
    """配置根目录（跨平台）。"""
    home = os.path.expanduser("~")
    if os.name == "nt":
        return os.path.join(os.environ.get("APPDATA", home), "Shooting preplan support")
    if os.uname().sysname == "Darwin":  # noqa: os.uname 只在 Unix 上存在
        return os.path.join(home, "Library", "Application Support", "Shooting preplan support")
    return os.path.join(home, ".config", "Shooting preplan support")


def projects_dir():
    return os.path.join(base_dir(), "projects")


def default_share_dir():
    """参数文件的默认存放位置。"""
    return os.path.join(base_dir(), "parameters")


# ---------------------------------------------------------------------------
# 参数文件读写
# ---------------------------------------------------------------------------

def param_file_ext(fmt):
    return ".txt" if fmt == "comma" else ".ini"


def detect_format(lines):
    """根据内容判断参数文件格式。"""
    has_colon = any(":" in ln for ln in lines)
    has_comma = any("," in ln for ln in lines)
    if has_colon and not has_comma:
        return "colon"
    return "comma"


def _parse_sep(line, sep):
    line = line.strip()
    if not line or line.startswith(";") or line.startswith("#") or line.startswith("["):
        return None
    if sep not in line:
        return None
    key, value = line.split(sep, 1)
    key = key.strip()
    if not key:
        return None
    return key, value.strip()


def parse_parameter_file(path):
    """读取参数文件，返回 (params, fmt)。兼容 逗号 与 冒号 两种格式。"""
    lines = read_lines(path)
    fmt = detect_format(lines)
    sep = "," if fmt == "comma" else ":"
    params = {}
    for ln in lines:
        parsed = _parse_sep(ln, sep)
        if parsed:
            params[parsed[0]] = parsed[1]
    return params, fmt


def write_parameter_file(path, params, fmt="comma"):
    """按给定格式写参数文件（UTF-8，每行 Key<分隔符>Value）。"""
    sep = "," if fmt == "comma" else ":"
    parent = os.path.dirname(os.path.abspath(path))
    if parent:
        os.makedirs(parent, exist_ok=True)
    # 保留原 key 顺序（dict 有序）
    with open(path, "w", encoding="utf-8", newline="") as f:
        for k, v in params.items():
            f.write("%s%s%s\n" % (k, sep, v))


# ---------------------------------------------------------------------------
# 项目读写
# ---------------------------------------------------------------------------

def empty_project(name):
    return {
        "name": name,
        "param_file": None,
        "param": None,
        "param_format": "comma",
    }


def _project_dir_for(name):
    safe = "".join(c if (c.isalnum() or c in "-_. ") else "_" for c in name).strip(" .") or "untitled"
    base = projects_dir()
    path = os.path.join(base, safe)
    i = 2
    while os.path.exists(path):
        path = os.path.join(base, "%s (%d)" % (safe, i))
        i += 1
    return path


class Project:
    def __init__(self, directory, data):
        self.dir = directory
        self.data = data

    @property
    def name(self):
        return self.data.get("name") or os.path.basename(self.dir)

    @property
    def param_file(self):
        return self.data.get("param_file")

    @property
    def param(self):
        return self.data.get("param") or {}

    def param_ready(self):
        """参数是否已配置完整（'comma'/'colon'）。"""
        return bool(self.data.get("configured"))

    def param_display_name(self):
        pf = self.data.get("param_file")
        if pf:
            return os.path.basename(pf)
        return None

    def save(self):
        os.makedirs(self.dir, exist_ok=True)
        tmp = os.path.join(self.dir, PROJECT_FILENAME + ".tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self.data, f, ensure_ascii=False, indent=2)
        os.replace(tmp, os.path.join(self.dir, PROJECT_FILENAME))

    @staticmethod
    def create(name):
        directory = _project_dir_for(name)
        os.makedirs(directory, exist_ok=True)
        p = Project(directory, empty_project(name))
        p.save()
        return p

    @staticmethod
    def load(directory):
        path = os.path.join(directory, PROJECT_FILENAME)
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError):
            return None
        p = Project(directory, data)
        # 参数文件被移走时，退回到缓存内容
        if p.data.get("param_file") and not os.path.exists(p.data["param_file"]) and p.param:
            p.data["param_file"] = None
        return p


def list_projects():
    """列出所有项目，按最近修改时间倒序。返回 (可读取的列表, 损坏目录名列表)。"""
    base = projects_dir()
    if not os.path.isdir(base):
        return [], []
    found, broken = [], []
    for entry in os.listdir(base):
        d = os.path.join(base, entry)
        if not os.path.isdir(d):
            continue
        p = Project.load(d)
        if p is None:
            broken.append(entry)
        else:
            found.append(p)

    def mtime(p):
        try:
            return os.path.getmtime(os.path.join(p.dir, PROJECT_FILENAME))
        except OSError:
            return 0

    found.sort(key=mtime, reverse=True)
    return found, broken


def last_project_path():
    """上次打开的项目目录（重启后恢复）。"""
    path = os.path.join(base_dir(), "last_project.txt")
    try:
        with open(path, "r", encoding="utf-8") as f:
            d = f.read().strip()
        return d if d and os.path.isdir(d) else ""
    except OSError:
        return ""


def set_last_project(directory):
    try:
        os.makedirs(base_dir(), exist_ok=True)
        with open(os.path.join(base_dir(), "last_project.txt"), "w", encoding="utf-8") as f:
            f.write(directory or "")
    except OSError:
        pass
