# -*- coding: utf-8 -*-
"""只读排查：库内公告类型分布，用于对齐前后端白名单。"""
import os
import sqlite3
import sys

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
db = os.path.join(_root, "fastapi-app", "data", "demo.sqlite3")
print("db:", db, os.path.exists(db))
con = sqlite3.connect(db)
try:
    tables = [r[0] for r in con.execute("select name from sqlite_master where type='table'")]
    print("tables:", tables)
    for name in ("sys_notice", "notice"):
        if name in tables:
            for row in con.execute(f"select type, count(*) from {name} group by type"):  # noqa: S608
                print(f"{name}.type:", row)
            for row in con.execute(f"select id, title from {name}"):  # noqa: S608
                print(f"{name} row:", row)
    if "book" in tables:
        for row in con.execute("select id,title,rating,ratingCount from book order by rating desc limit 5"):
            print("book top rating:", row)
finally:
    con.close()
