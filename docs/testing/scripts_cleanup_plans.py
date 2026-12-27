"""清理历次回归脚本遗留的测试计划/任务（早期版本 plan_id 取空导致未清理）。"""
import io
import os
import sqlite3
import sys

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
HERE = os.path.dirname(os.path.abspath(__file__))
DB = os.path.join(HERE, "..", "..", "fastapi-app", "data", "demo.sqlite3")
apply = "--apply" in sys.argv

# 这些 goal 由 scripts_qa_regress.py / 早期手工探针写入，不属于演示种子
PATTERNS = ("%两周读完《三体》和《人类简史》%", "%qa 回归探针%", "%类似三体的硬科幻%")

con = sqlite3.connect(DB)
try:
    where = " or ".join("goal like ?" for _ in PATTERNS)
    args = tuple(PATTERNS)
    rows = con.execute(f"select id, userId, name, goal, days, totalMinutes, source, createTime "  # noqa: S608
                       f"from reading_plan where {where} order by id", args).fetchall()
    print("命中测试计划:", len(rows))
    for r in rows:
        tasks = con.execute("select count(1) from plan_task where planId=?", (r[0],)).fetchone()[0]
        print("  plan#%-4s user=%-3s days=%-3s total=%-5s tasks=%-3s %s | %s"
              % (r[0], r[1], r[4], r[5], tasks, str(r[7])[:16], (r[2] or "")[:24]))

    other = con.execute("select id, userId, count(1) from reading_plan group by id order by id").fetchall()
    print("\n全库计划数:", len(other), "任务总数:", con.execute("select count(1) from plan_task").fetchone()[0])
    if not apply:
        print("\ndry-run，未删除。加 --apply 生效")
    else:
        ids = [r[0] for r in rows]
        for pid in ids:
            con.execute("delete from plan_task where planId=?", (pid,))
            con.execute("delete from reading_plan where id=?", (pid,))
        con.commit()
        print("已删除计划:", ids)
finally:
    con.close()
