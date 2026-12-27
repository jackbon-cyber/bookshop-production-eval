# -*- coding: utf-8 -*-
"""由 models.py + seed_data.py 生成两份 MySQL 脚本，保证 SQL 与代码不漂移。

    python scripts/gen_sql.py

产物：
    <repo>/recommendation_system.sql        仅管理员表 sys_admin（仓库根）
    <repo>/fastapi-app/sql/book_system.sql  其余全部业务表 + 种子数据
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import settings  # noqa: E402
from common.security import hash_password  # noqa: E402
from models import (Admin, AgentRunLog, Book, ChatMessage, LlmConfig, MemoryRecord,  # noqa: E402
                    Notice, PlanTask, PromptTemplate, ReadingPlan, Shelf, User)
from seed_data import ADMIN, LLM_CONFIGS, NOTICES, READERS, book_rows, shelf_rows  # noqa: E402

REPO_ROOT = os.path.dirname(settings.BASE_DIR)
SQL_DIR = os.path.join(settings.BASE_DIR, "sql")

# 表级注释 + 额外索引（列名 -> 索引名）
TABLES = [
    (Admin, "管理员（登录后台）", [("idx_status", ["status"])]),
    (User, "读者用户", [("idx_status", ["status"]), ("idx_createTime", ["createTime"])]),
    (Book, "图书主表", [("idx_category", ["category"]), ("idx_heat", ["heat"]), ("idx_rating", ["rating"])]),
    (Shelf, "读者书架（想读/在读/已读）", [("idx_user", ["userId"]), ("idx_book", ["bookId"]),
                                          ("uk_user_book", ["userId", "bookId"])]),
    (ReadingPlan, "阅读计划", [("idx_user", ["userId"]), ("idx_status", ["status"])]),
    (PlanTask, "阅读计划逐日任务", [("idx_plan", ["planId"]), ("idx_user_date", ["userId", "date"])]),
    (ChatMessage, "AI 对话消息", [("idx_user_session", ["userId", "sessionId"]), ("idx_createTime", ["createTime"])]),
    (AgentRunLog, "Agent 节点执行轨迹", [("idx_run", ["runId"]), ("idx_node", ["node"]),
                                        ("idx_createTime", ["createTime"])]),
    (MemoryRecord, "跨会话长期记忆", [("idx_user_weight", ["userId", "weight"]), ("idx_type", ["type"])]),
    (Notice, "系统公告", [("idx_top", ["top", "createTime"])]),
    (LlmConfig, "大模型配置（管理端可视化维护，热生效）", []),
    (PromptTemplate, "Prompt 模板（DB 优先于内置默认）", []),
]

TYPE_MAP = {
    "IntField": "int",
    "SmallIntField": "smallint",
    "BigIntField": "bigint",
    "CharField": None,      # varchar(n)
    "TextField": "text",
    "FloatField": "double",
    "DecimalField": "decimal(10,2)",
    "DatetimeField": "datetime",
    "DateField": "date",
    "JSONField": "json",
    "BooleanField": "tinyint(1)",
    "UUIDField": "char(36)",
}


def quote(value):
    if value is None:
        return "NULL"
    if isinstance(value, bool):
        return "1" if value else "0"
    if isinstance(value, (int, float)):
        return str(value)
    if isinstance(value, RawSQL):
        return value.sql
    text = str(value).replace("\\", "\\\\").replace("'", "''").replace("\n", "\\n")
    return f"'{text}'"


class RawSQL:
    def __init__(self, sql):
        self.sql = sql


def column_lines(model):
    lines = []
    for name, field in model._meta.fields_map.items():
        kind = type(field).__name__
        if kind == "DataIntField":
            kind = "IntField"
        if getattr(field, "pk", False):
            pk_type = "bigint" if kind == "BigIntField" else "int"
            lines.append(f"  `{name}` {pk_type} NOT NULL AUTO_INCREMENT COMMENT '主键'")
            continue
        sql_type = TYPE_MAP.get(kind)
        if sql_type is None:
            length = getattr(field, "max_length", None) or 255
            sql_type = f"varchar({length})"
        null = "NULL" if field.null else "NOT NULL"
        lines.append(f"  `{name}` {sql_type} {null}")
    return lines


def index_lines(extra):
    out = []
    for index_name, cols in extra:
        unique = "UNIQUE " if index_name.startswith("uk_") else ""
        cols_sql = ", ".join(f"`{c}`" for c in cols)
        out.append(f"  {unique}INDEX `{index_name}` ({cols_sql})")
    return out


def create_table(model, comment, extra) -> str:
    table = model._meta.db_table
    lines = column_lines(model)
    lines.append("  PRIMARY KEY (`id`)")
    # 模型上声明的 unique 字段（username / key / pkey）
    for name, field in model._meta.fields_map.items():
        if getattr(field, "unique", False) and not getattr(field, "pk", False):
            lines.append(f"  UNIQUE INDEX `uk_{name}` (`{name}`)")
    lines.extend(index_lines(extra))
    body = ",\n".join(lines)
    return (
        f"DROP TABLE IF EXISTS `{table}`;\n"
        f"CREATE TABLE `{table}` (\n{body}\n) "
        f"ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci COMMENT='{comment}';\n"
    )


def insert_sql(table, columns, rows) -> str:
    if not rows:
        return ""
    cols = ", ".join(f"`{c}`" for c in columns)
    values = []
    for row in rows:
        values.append("  (" + ", ".join(quote(row.get(c)) for c in columns) + ")")
    return f"INSERT INTO `{table}` ({cols}) VALUES\n" + ",\n".join(values) + ";\n"


def now_expr(days_ago: int = 0) -> RawSQL:
    if days_ago <= 0:
        return RawSQL("NOW()")
    return RawSQL(f"DATE_SUB(NOW(), INTERVAL {days_ago} DAY)")


def build_book_system():
    parts = [
        "-- ============================================================\n"
        "-- 多 Agent 图书推荐与阅读规划系统 · 业务库脚本\n"
        "-- 生成方式：python fastapi-app/scripts/gen_sql.py（请勿手工编辑结构部分）\n"
        "-- 导入顺序：先 recommendation_system.sql（管理员表），再本文件\n"
        "--   mysql -uroot -p --default-character-set=utf8mb4 recommendation_system < sql/book_system.sql\n"
        "-- ============================================================\n\n"
        "SET NAMES utf8mb4;\nSET FOREIGN_KEY_CHECKS = 0;\n\n"
    ]
    for model, comment, extra in TABLES:
        if model is Admin:
            continue
        parts.append(f"-- ---------- {model._meta.db_table} · {comment} ----------\n")
        parts.append(create_table(model, comment, extra))
        parts.append("\n")

    parts.append("-- ============================================================\n-- 种子数据\n-- ============================================================\n")

    # 图书
    books = book_rows()
    for i, row in enumerate(books, start=1):
        row["id"] = i
    parts.append(f"-- 图书 {len(books)} 本\n")
    parts.append(insert_sql(
        "book",
        ["id", "title", "author", "publisher", "category", "tags", "isbn", "pages", "price",
         "rating", "ratingCount", "heat", "difficulty", "description", "cover", "coverSource",
         "status", "createTime", "updateTime"],
        [dict(row, createTime=now_expr(), updateTime=now_expr()) for row in books],
    ))

    # 读者
    readers = []
    for i, reader in enumerate(READERS, start=1):
        readers.append({
            "id": i, "username": reader["username"], "password": hash_password(reader["password"]),
            "nickname": reader["nickname"], "avatar": "", "phone": reader["phone"],
            "signature": reader["signature"], "role": "reader", "status": reader.get("status", 1),
            "profileVersion": 0, "profileText": "", "createTime": now_expr(), "updateTime": now_expr(),
        })
    parts.append(f"\n-- 读者 {len(readers)} 位（统一密码：123456，pbkdf2 摘要）\n")
    parts.append(insert_sql(
        "app_user",
        ["id", "username", "password", "nickname", "avatar", "phone", "signature", "role", "status",
         "profileVersion", "profileText", "createTime", "updateTime"], readers,
    ))

    # 书架
    shelves = []
    for i, row in enumerate(shelf_rows(), start=1):
        days = row.pop("daysAgo")
        shelves.append(dict(row, id=i, createTime=now_expr(days), updateTime=now_expr(days)))
    parts.append(f"\n-- 书架记录 {len(shelves)} 条\n")
    parts.append(insert_sql("book_shelf", ["id", "userId", "bookId", "status", "rating", "progress",
                                           "comment", "createTime", "updateTime"], shelves))

    # 公告
    notices = []
    for i, (title, content, type_, top, days) in enumerate(NOTICES, start=1):
        notices.append({"id": i, "title": title, "content": content, "type": type_, "top": top,
                        "status": 1, "views": days * 7, "publisher": "admin",
                        "createTime": now_expr(days), "updateTime": now_expr(days)})
    parts.append(f"\n-- 系统公告 {len(notices)} 条\n")
    parts.append(insert_sql("sys_notice", ["id", "title", "content", "type", "top", "status", "views",
                                           "publisher", "createTime", "updateTime"], notices))

    # 模型配置
    configs = [{"id": i, "key": key, "value": value, "remark": remark, "secret": secret, "editable": 1,
                "createTime": now_expr(), "updateTime": now_expr()}
               for i, (key, value, remark, secret) in enumerate(LLM_CONFIGS, start=1)]
    parts.append(f"\n-- 大模型配置 {len(configs)} 项（apiKey 留空 = 离线规则引擎）\n")
    parts.append(insert_sql("llm_config", ["id", "key", "value", "remark", "secret", "editable",
                                           "createTime", "updateTime"], configs))

    # Prompt 模板
    from agent import prompts as prompt_center

    rows = []
    for i, (pkey, meta) in enumerate(prompt_center.DEFAULTS.items(), start=1):
        rows.append({"id": i, "pkey": pkey, "name": meta["name"], "node": meta["node"],
                     "content": meta["content"], "enabled": 1, "remark": meta.get("remark", ""),
                     "createTime": now_expr(), "updateTime": now_expr()})
    parts.append(f"\n-- Prompt 模板 {len(rows)} 个（管理端可在线编辑并热生效）\n")
    parts.append(insert_sql("prompt_template", ["id", "pkey", "name", "node", "content", "enabled",
                                                "remark", "createTime", "updateTime"], rows))

    parts.append("\n-- 阅读计划 / 逐日任务 / 对话 / 轨迹 / 记忆 由运行时产生，无需种子\n")
    parts.append("SET FOREIGN_KEY_CHECKS = 1;\n")
    return "\n".join(parts)


def build_admin_sql():
    parts = [
        "-- ============================================================\n"
        "-- 多 Agent 图书推荐与阅读规划系统 · 管理员表（仓库根脚本）\n"
        "-- 与 recommendation_system/ 目录同级，需先于 sql/book_system.sql 导入\n"
        "--   mysql -uroot -p --default-character-set=utf8mb4 < recommendation_system.sql\n"
        "-- ============================================================\n\n"
        "CREATE DATABASE IF NOT EXISTS `recommendation_system` DEFAULT CHARSET utf8mb4;\n"
        "USE `recommendation_system`;\n\n"
    ]
    comment = "管理员（登录后台）"
    parts.append(f"-- ---------- sys_admin · {comment} ----------\n")
    parts.append(create_table(Admin, comment, [("idx_status", ["status"])]))
    row = dict(ADMIN, id=1, password=hash_password(ADMIN["password"]),
                avatar="", createTime=now_expr(), updateTime=now_expr())
    parts.append("\n-- 默认管理员：admin / admin（仅本地演示，password 列为 pbkdf2_sha256 摘要，登录后请立即改用 /updatePassword）\n")
    parts.append(insert_sql("sys_admin", ["id", "username", "password", "nickname", "role", "avatar",
                                          "phone", "status", "createTime", "updateTime"], [row]))
    return "\n".join(parts)


def verify(sql_text):
    """校验模型字段是否全部出现在建表语句中（防止手改漂移）"""
    missing = []
    for table in sql_text.split("CREATE TABLE")[1:]:
        name = table.split("`")[1]
        model = next((m for m, _c, _e in TABLES if m._meta.db_table == name), None)
        if not model:
            continue
        block = table.split("ENGINE=")[0]
        for field in model._meta.fields_map:
            if f"`{field}`" not in block:
                missing.append(f"{name}.{field}")
    return missing


def main():
    os.makedirs(SQL_DIR, exist_ok=True)

    business = build_book_system()
    drift = verify(business)
    if drift:
        raise SystemExit(f"字段漂移，请检查 models.py 与生成逻辑：{drift}")

    admin = build_admin_sql()
    b_path = os.path.join(SQL_DIR, "book_system.sql")
    a_path = os.path.join(REPO_ROOT, "recommendation_system.sql")
    with open(b_path, "w", encoding="utf-8") as fp:
        fp.write(business)
    with open(a_path, "w", encoding="utf-8") as fp:
        fp.write(admin)
    print(f"written: {b_path} ({len(business)} chars)")
    print(f"written: {a_path} ({len(admin)} chars)")
    print(f"tables: {len([t for t in TABLES if t[0] is not Admin]) + 1}, books: {len(book_rows())}, "
          f"readers: {len(READERS)}, shelves: {len(shelf_rows())}, notices: {len(NOTICES)}, "
          f"llmConfigs: {len(LLM_CONFIGS)}, prompts: {len(__import__('agent.prompts', fromlist=['DEFAULTS']).DEFAULTS)}")


if __name__ == "__main__":
    main()
