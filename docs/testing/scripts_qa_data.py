# -*- coding: utf-8 -*-
"""QA：核对 rating / progress 越界值对 book 平均分的污染范围"""
import os
import sqlite3
import sys

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
DB = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "fastapi-app", "data", "demo.sqlite3")
con = sqlite3.connect(DB)
cur = con.cursor()
print("== book.rating > 5 或 < 0（满分 5 分制被污染）")
for r in cur.execute("select id, title, rating, ratingCount from book where rating > 5 or rating < 0 order by rating desc limit 12"):
    print("   id=%-4s rating=%-7s count=%-6s %s" % r)
print("\n== book_shelf 越界记录")
for r in cur.execute("select userId, bookId, rating, progress, substr(comment,1,26) from book_shelf "
                     "where rating > 5 or rating < 0 or progress > 100 or progress < 0 order by id desc limit 12"):
    print("   user=%-3s book=%-4s rating=%-6s progress=%-6s comment=%s" % r)
print("\n== book_shelf.rating 分布")
for r in cur.execute("select rating, count(*) from book_shelf group by rating order by rating desc limit 8"):
    print("   rating=%s count=%s" % r)
print("\n== comment 最长")
for r in cur.execute("select length(comment), userId, bookId from book_shelf order by length(comment) desc limit 3"):
    print("   len=%s user=%s book=%s" % r)
print("\n== reading_plan 一致性（days / totalMinutes vs 任务求和）")
for r in cur.execute("""select p.id, p.days, p.dailyMinutes, p.totalMinutes, t.task_cnt, t.min_sum
                        from reading_plan p join (select planId, count(*) task_cnt, sum(minutes) min_sum
                        from plan_task group by planId) t on t.planId = p.id
                        order by p.id desc limit 8"""):
    flag = "OK" if (r[3] or 0) == (r[5] or 0) else "MISMATCH"
    print("   plan=%-4s days=%-4s daily=%-5s totalMinutes=%-7s tasks=%-4s sum(minutes)=%-7s %s" % (r + (flag,)))
print("\n== plan_task.dayIndex 是否超出 plan.days")
for r in cur.execute("""select p.id, p.days, max(t.dayIndex), count(distinct t.dayIndex)
                        from reading_plan p join plan_task t on t.planId = p.id
                        group by p.id having max(t.dayIndex) > p.days order by p.id desc limit 8"""):
    print("   plan=%s days=%s maxDayIndex=%s distinctDays=%s" % r)
print("\n== date 为空的逐日任务")
print("   ", list(cur.execute("select count(*) from plan_task where date is null or date = ''"))[0][0])
con.close()
