# -*- coding: utf-8 -*-
"""QA：核对 chat_message 中带图记录的 refs 结构（用于验证前端历史图片不回显缺陷）"""
import json
import os
import sqlite3
import sys

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
DB = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "fastapi-app", "data", "demo.sqlite3")
con = sqlite3.connect(DB)
cur = con.cursor()
cols = [c[1] for c in cur.execute("pragma table_info(chat_message)")]
print("chat_message cols:", cols)
rows = list(cur.execute("select id, userId, sessionId, role, hasImage, refs, substr(content,1,40) "
                        "from chat_message where hasImage=1 order by id desc limit 5"))
print("hasImage=1 rows:", len(rows))
for r in rows:
    print("  id=%s userId=%r session=%s role=%s hasImage=%s refs=%s content=%s" % (r[0], r[1], r[2], r[3], r[4], r[5], r[6]))
nulls = list(cur.execute("select count(*) from chat_message where userId is null"))[0][0]
zero = list(cur.execute("select count(*) from chat_message where userId=0"))[0][0]
print("userId IS NULL rows:", nulls, " userId=0 rows:", zero)
print("distinct userId:", [r[0] for r in cur.execute("select distinct userId from chat_message")])
con.close()
