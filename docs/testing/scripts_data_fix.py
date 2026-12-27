# -*- coding: utf-8 -*-
"""污染数据修复（对应 DEF-006 / DEF-030 的历史遗留数据）。

默认 dry-run，只打印将要改动的内容；追加 --apply 才真正写库。

修复项：
  [1] book.rating / ratingCount —— 旧版滚动平均把《流浪地球》刷成 51.75，中间版又会在读者
      删除评分时把编辑基线刷成 0。代码侧已改为「读时合成、不回写」（api/book.py apply_rating），
      这里把库里已被覆盖的基线按 seed_data.BOOKS 恢复回去（seed_data 是图书字段的单一数据源，
      ratingCount = 2000 + pages*3 也是确定式生成，可与库内 pages 交叉校验）。
  [2] book_shelf.comment —— 清洗 XSS 验证时写入的 HTML 标签，保留纯文本。
  [3] QA 残留 —— qa_* 前缀测试读者及其名下数据、userId=0 的孤儿会话消息。
      只删明确带 qa 标记的行，reader / alice 等演示账号一律不动。
"""
import os
import re
import sqlite3
import sys

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

_here = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(_here))
DB = os.path.join(ROOT, "fastapi-app", "data", "demo.sqlite3")
sys.path.insert(0, os.path.join(ROOT, "fastapi-app"))

from seed_data import book_rows  # noqa: E402  复用后端的种子定义作为基线来源

APPLY = "--apply" in sys.argv
TAG = re.compile(r"<[^>]+>")


def main():
    print(f"db: {DB} exists={os.path.exists(DB)}  mode={'APPLY' if APPLY else 'DRY-RUN'}")
    con = sqlite3.connect(DB)
    con.row_factory = sqlite3.Row
    try:
        tables = {r[0] for r in con.execute("select name from sqlite_master where type='table'")}
        fix_ratings(con)
        fix_comments(con, tables)
        clean_qa(con, tables)
        if APPLY:
            con.commit()
            print("\n== 已提交 ==")
        else:
            con.rollback()
            print("\n== dry-run 未写库，追加 --apply 生效 ==")
    finally:
        con.close()


def fix_ratings(con):
    print("\n[1] book.rating / ratingCount 恢复编辑基线")
    baseline = {r["title"]: r for r in book_rows()}
    rows = con.execute("select id, title, pages, rating, ratingCount from book").fetchall()
    hit = 0
    for r in rows:
        seed = baseline.get(r["title"])
        if not seed:
            print(f"  book#{r['id']} {r['title']}: 不在种子表内，跳过（可能是管理端新增）")
            continue
        if (seed["pages"] or 0) != (r["pages"] or 0):
            print(f"  book#{r['id']} {r['title']}: pages {r['pages']} 与种子 {seed['pages']} 不一致，"
                  f"视为已被运营改动，跳过")
            continue
        want_rating, want_count = float(seed["rating"]), int(seed["ratingCount"])
        if abs((r["rating"] or 0) - want_rating) < 0.005 and (r["ratingCount"] or 0) == want_count:
            continue
        hit += 1
        print(f"  book#{r['id']} {r['title']}: rating {r['rating']} -> {want_rating},"
              f" ratingCount {r['ratingCount']} -> {want_count}")
        if APPLY:
            con.execute("update book set rating=?, ratingCount=? where id=?",
                        (want_rating, want_count, r["id"]))
    print(f"  需恢复 {hit} 本 / 共 {len(rows)} 本")
    if APPLY:
        out = con.execute("select id, title, rating from book where rating<0 or rating>5").fetchall()
        print(f"  写库后越界（rating 不在 0~5）: {[(o['id'], o['rating']) for o in out] or '无'}")


def fix_comments(con, tables):
    print("\n[2] book_shelf.comment 去 HTML 标签")
    if "book_shelf" not in tables:
        print("  表 book_shelf 不存在，跳过")
        return
    rows = con.execute("select id, comment from book_shelf where comment is not null and comment<>''").fetchall()
    hit = 0
    for r in rows:
        text = TAG.sub("", r["comment"]).strip()[:120]
        if text == r["comment"]:
            continue
        hit += 1
        print(f"  shelf#{r['id']}: {r['comment'][:50]!r} -> {text[:50]!r}")
        if APPLY:
            con.execute("update book_shelf set comment=? where id=?", (text, r["id"]))
    print(f"  需清洗 {hit} 条 / 共 {len(rows)} 条有短评")


def clean_qa(con, tables):
    print("\n[3] QA 残留清理")
    users = con.execute("select id, username from app_user where username like 'qa%'").fetchall()
    ids = [u["id"] for u in users]
    print(f"  qa* 测试读者: {[(u['id'], u['username']) for u in users] or '无'}")
    if ids:
        ph = ",".join("?" * len(ids))
        for table in ("book_shelf", "reading_plan", "chat_message", "memory_record"):
            if table not in tables or not _has_col(con, table, "userId"):
                continue
            cur = con.execute(f"delete from {table} where userId in ({ph})", ids)  # noqa: S608
            print(f"    {'已删' if APPLY else '待删'} {table}: {cur.rowcount} 行")
        if "plan_task" in tables and not _has_col(con, "plan_task", "userId"):
            cur = con.execute(
                f"delete from plan_task where planId in "  # noqa: S608
                f"(select id from reading_plan where userId in ({ph}))", ids)
            print(f"    {'已删' if APPLY else '待删'} plan_task(按 planId): {cur.rowcount} 行")
        cur = con.execute(f"delete from app_user where id in ({ph})", ids)  # noqa: S608
        print(f"    {'已删' if APPLY else '待删'} app_user: {cur.rowcount} 行")

    if "chat_message" in tables:
        orphans = con.execute(
            "select sessionId, count(1) c from chat_message where userId=0 group by sessionId").fetchall()
        names = [o["sessionId"] for o in orphans]
        print(f"  孤儿消息 userId=0: {[(o['sessionId'], o['c']) for o in orphans] or '无'}")
        if names:
            ph = ",".join("?" * len(names))
            cur = con.execute(
                f"delete from chat_message where userId=0 and sessionId in ({ph})", names)  # noqa: S608
            print(f"    {'已删' if APPLY else '待删'} chat_message: {cur.rowcount} 行")


def _has_col(con, table, col) -> bool:
    return any(r["name"] == col for r in con.execute(f"pragma table_info({table})"))


if __name__ == "__main__":
    main()
