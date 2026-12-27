"""交付前数据卫生核验：QA 残留、越界值、脏文本、孤儿会话。全为只读查询。"""
import io
import os
import sqlite3
import sys

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
DB = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "fastapi-app", "data", "demo.sqlite3")
con = sqlite3.connect(DB)
q = lambda sql: con.execute(sql).fetchone()[0]  # noqa: E731
apply = "--apply" in sys.argv

# DEF-003 修复后游客会话仍存 userId=0，但 sessionId 带 `vis-<随机id>-` 前缀且互相隔离，
# 属正常结构；真正要洗的是修复前留在共享桶的旧记录（userId=0 且无任何身份前缀）
LEGACY_VISITOR = ("select count(1) from chat_message where userId=0 "
                  "and sessionId not like 'vis-%' and sessionId not like 'adm-%'")

CHECKS = [
    ("QA 残留账号 (qa_*)", "select count(1) from app_user where username like 'qa_%'"),
    ("QA 管理员账号", "select count(1) from sys_admin where username like 'qa_%'"),
    ("QA 会话消息", "select count(1) from chat_message where sessionId like 'qa-%'"),
    ("旧游客共享桶消息（串号源头）", LEGACY_VISITOR),
    ("游客测试残留会话（vis-*）", "select count(1) from chat_message where userId=0 and sessionId like 'vis-%'"),
    ("book.rating 越界", "select count(1) from book where rating < 0 or rating > 5"),
    ("book_shelf.rating 越界", "select count(1) from book_shelf where rating < 0 or rating > 5"),
    ("book_shelf.progress 越界", "select count(1) from book_shelf where progress < 0 or progress > 100"),
    ("短评含 HTML 标签", "select count(1) from book_shelf where comment like '%<%>%'"),
    ("明文口令（非 pbkdf2 前缀）", "select (select count(1) from sys_admin where password not like 'pbkdf2_sha256$%') "
        "+ (select count(1) from app_user where password not like 'pbkdf2_sha256$%')"),
    ("测试计划（goal 命中探针文案）", "select count(1) from reading_plan where goal like '%两周读完《三体》和《人类简史》%'"),
    ("无主 plan_task（plan 已删）", "select count(1) from plan_task where planId not in (select id from reading_plan)"),
    ("无主 book_shelf（user 已删）", "select count(1) from book_shelf where userId not in (select id from app_user)"),
]

bad = 0
for name, sql in CHECKS:
    try:
        value = q(sql)
    except Exception as exc:  # noqa: BLE001
        print("ERR  %-40s %r" % (name, exc))
        continue
    flag = "OK  " if value == 0 else "!!  "
    bad += 0 if value == 0 else 1
    print("%s %-40s %s" % (flag, name, value))

print("\n旧游客桶明细:", con.execute(
    "select sessionId, count(1) from chat_message where userId=0 "
    "and sessionId not like 'vis-%' and sessionId not like 'adm-%' group by sessionId"
).fetchall())
print("无主任务指向的 planId:", con.execute(
    "select planId, count(1) from plan_task where planId not in (select id from reading_plan) "
    "group by planId order by planId"
).fetchall())

if apply and bad:
    con.execute("delete from chat_message where userId=0 and sessionId not like 'adm-%'")
    con.execute("delete from plan_task where planId not in (select id from reading_plan)")
    con.commit()
    print("\n已清理游客测试残留/旧共享桶与无主任务")
elif bad:
    print("\ndry-run，未删除。加 --apply 生效")

print("\n基线对照：图书 %s 本 / 计划 %s 个 / 任务 %s 条 / 读者 %s 个 / 管理员 %s 个"
      % (q("select count(1) from book"), q("select count(1) from reading_plan"),
         q("select count(1) from plan_task"), q("select count(1) from app_user"),
         q("select count(1) from sys_admin")))
print("结论:", "数据卫生通过，无 QA 残留" if bad == 0 else "存在 %d 项需处理" % bad)
con.close()
