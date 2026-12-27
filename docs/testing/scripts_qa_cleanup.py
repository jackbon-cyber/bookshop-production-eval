# -*- coding: utf-8 -*-
"""QA 收尾：清理本次 XSS 链路验证写入的游客会话数据（仅 QA 数据，不动业务种子数据）"""
import os
import sqlite3
import sys

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
DB = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "fastapi-app", "data", "demo.sqlite3")
con = sqlite3.connect(DB)
cur = con.cursor()
print("before qa-xss-chain rows:", cur.execute(
    "select count(1) from chat_message where sessionId='qa-xss-chain'").fetchone()[0])
cur.execute("delete from chat_message where sessionId='qa-xss-chain'")
print("deleted:", cur.rowcount)
con.commit()
print("after  qa-xss-chain rows:", cur.execute(
    "select count(1) from chat_message where sessionId='qa-xss-chain'").fetchone()[0])
print("remaining userId=0 sessions:", list(cur.execute(
    "select sessionId, count(1) from chat_message where userId=0 group by sessionId")))
con.close()
