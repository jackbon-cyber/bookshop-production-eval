# -*- coding: utf-8 -*-
"""交付前自检：9.1 状态计数是否与 STATUS 映射一致 + 诊断脚本的列名修正是否可跑通。全为只读。"""
import io
import os
import re
import sqlite3
import sys

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

src = open(os.path.join(HERE, "scripts_mark_fixed.py"), encoding="utf-8").read()
kinds = re.findall(r'"(DEF-0\d\d)": \("(\w+)"', src)
tally = {}
for cid, kind in kinds:
    tally[kind] = tally.get(kind, 0) + 1
print("STATUS 映射条目:", len(kinds), "去重后:", len(set(c for c, _ in kinds)))
print("分类计数:", tally)
print("与 9.1 一致性:",
      "OK" if (len(kinds) == 40 and tally.get("FIXED") == 37
               and tally.get("DESIGN") == 2 and tally.get("PART") == 1) else "!! 需改文档")

# 每个 DEF 标题都应在正文出现（缺陷正文 + 修复标注），防止漏标
doc = open(os.path.join(HERE, "defects.md"), encoding="utf-8").read()
marks = len(re.findall(r"🔧 \*\*修复\*\*", doc))
rows = len(re.findall(r"^\| DEF-0\d\d \|", doc, re.M))
print("defects.md 标注：标题内 blockquote %s 条 + P3 表格行 %s 条 = %s（应为 40）" % (marks, rows, marks + rows))
print("DEF-041/042/043 是否入文:", all(f"DEF-0{n}" in doc for n in (41, 42, 43)))

db = os.path.join(HERE, "..", "..", "fastapi-app", "data", "demo.sqlite3")
con = sqlite3.connect(db)
cols = [r[1] for r in con.execute("pragma table_info(agent_run_log)")]
print("\nagent_run_log 列:", cols)
print("createTime 存在:", "createTime" in cols, "/ createdAt 存在:", "createdAt" in cols)
print("distinct runId:", con.execute("select count(distinct runId) from agent_run_log").fetchone()[0])
con.close()
