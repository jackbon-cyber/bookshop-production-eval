# -*- coding: utf-8 -*-
"""QA 辅助：查看表名 / 敏感字段存储形态 / 清理 QA 产生的垃圾数据"""
import os
import sqlite3
import sys

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
DB = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "fastapi-app", "data", "demo.sqlite3")
con = sqlite3.connect(DB)
cur = con.cursor()
tables = [r[0] for r in cur.execute("select name from sqlite_master where type='table' order by name")]
print("TABLES:", tables)
for t in tables:
    try:
        cols = [c[1] for c in cur.execute("pragma table_info(%s)" % t)]
    except Exception as e:
        print(t, "ERR", e)
        continue
    if any("password" in c.lower() for c in cols):
        rows = list(cur.execute("select id, username, password, role, status from %s" % t))
        print("\n== %s (%d rows) cols=%s" % (t, len(rows), cols))
        for r in rows:
            pw = str(r[2])
            print("   id=%s user=%s pw_head=%s len=%d scheme=%s" % (
                r[0], r[1], pw[:20], len(pw),
                "pbkdf2" if pw.startswith("pbkdf2_") else ("plain:" if pw.startswith("plain:") else "PLAINTEXT")))
print("\n== shelf/user id space check")
for t in tables:
    try:
        n = list(cur.execute("select count(*) from %s" % t))[0][0]
        print("   %-16s %d" % (t, n))
    except Exception:
        pass
con.close()
