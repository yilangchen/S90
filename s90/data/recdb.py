"""
recdb.py —— 项目级 Rec SPS 库（sqlite）

每次给仪器的 SPS 都存一份炮点位置，文件放在项目文件夹下的 recsps.db。
之后拿库里的点画图核对位置：早先入库的画黄点，最近一次入库的画蓝点，
用来看北炮放过的地方南炮再放到那里时对不对得上。
"""

import os
import sqlite3
from datetime import datetime

from s90.core.sps_utils import read_lines, vb_val

DB_NAME = "recsps.db"


def db_path(project):
    """本项目的库文件路径。"""
    return os.path.join(project.dir, DB_NAME)


def _connect(project):
    """打开本项目的库，没有就建表。"""
    con = sqlite3.connect(db_path(project))
    con.execute("CREATE TABLE IF NOT EXISTS shot(imp INT, x REAL, y REAL)")
    con.execute("CREATE INDEX IF NOT EXISTS shot_imp ON shot(imp)")
    con.execute("CREATE TABLE IF NOT EXISTS import(id INTEGER PRIMARY KEY, file TEXT, at TEXT)")
    return con


def add_sps(project, sps_file):
    """把一个 SPS 的炮点入库，返回 (入库号, 炮点数)。"""
    if not os.path.isfile(sps_file):
        raise OSError("SPS 文件不存在：%s" % sps_file)
    # 只存坐标：字段位置与 preplan.py / sps_check.py 一致，47..55 东坐标、56..65 北坐标
    pts = [(vb_val(ln[47:55]), vb_val(ln[56:65]))
           for ln in read_lines(sps_file) if ln.startswith("S")]
    if not pts:
        raise ValueError("这个文件里没有 S 记录：%s" % sps_file)
    con = _connect(project)
    try:
        cur = con.execute("INSERT INTO import(file, at) VALUES (?, ?)",
                          (sps_file, datetime.now().strftime("%Y-%m-%d %H:%M:%S")))
        con.executemany("INSERT INTO shot(imp, x, y) VALUES (?, ?, ?)",
                        [(cur.lastrowid, x, y) for x, y in pts])
        con.commit()
    finally:
        con.close()
    return cur.lastrowid, len(pts)


def imports(project):
    """库里每次入库的记录，按先后排：[(入库号, 文件名, 时间, 炮点数), ...]。"""
    con = _connect(project)
    try:
        return con.execute(
            "SELECT i.id, i.file, i.at,"
            " (SELECT COUNT(*) FROM shot WHERE imp = i.id) AS n"
            " FROM import i ORDER BY i.id").fetchall()
    finally:
        con.close()


def points(project, imps=None):
    """炮点坐标，按入库号排好：[(入库号, 东坐标, 北坐标), ...]。imps 给了就只取这几次的。"""
    con = _connect(project)
    try:
        if imps is None:
            return con.execute("SELECT imp, x, y FROM shot ORDER BY imp").fetchall()
        if not imps:
            return []
        return con.execute("SELECT imp, x, y FROM shot WHERE imp IN (%s) ORDER BY imp"
                           % ",".join("?" * len(imps)), imps).fetchall()
    finally:
        con.close()


def delete(project, imp):
    """删掉第 imp 次入库（它的炮点连同那条记录），返回删掉的炮点数。"""
    con = _connect(project)
    try:
        n = con.execute("DELETE FROM shot WHERE imp = ?", (imp,)).rowcount
        con.execute("DELETE FROM import WHERE id = ?", (imp,))
        con.commit()
    finally:
        con.close()
    return n