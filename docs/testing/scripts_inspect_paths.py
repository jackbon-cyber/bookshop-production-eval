# -*- coding: utf-8 -*-
"""QA 辅助：只读查看库内文件路径字段的分布，用于判断静态挂载策略。"""
import os
import sqlite3
import sys

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
DB = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "fastapi-app", "data", "demo.sqlite3")
con = sqlite3.connect(DB)

for table, col in (("book", "cover"), ("app_user", "avatar"), ("sys_admin", "avatar"),
                   ("notice", "image"), ("chat_message", "refs")):
    try:
        rows = list(con.execute(
            f"select substr({col}, 1, 18) pfx, count(*) from {table} group by pfx order by 2 desc"
        ))
        print(f"{table}.{col}: {rows}")
    except Exception as exc:
        print(f"{table}.{col}: ERR {exc}")

print("files tree:")
root = os.path.join(os.path.dirname(DB), "..", "files")
for dirpath, dirs, names in os.walk(root):
    rel = os.path.relpath(dirpath, root).replace("\\", "/")
    print(" ", rel or ".", len(names), "files")
