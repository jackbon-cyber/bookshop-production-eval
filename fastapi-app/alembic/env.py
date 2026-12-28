"""Alembic 迁移环境。

**为什么不用 SQLAlchemy metadata 自动比对**：本项目使用 Tortoise ORM，
其模型元数据不是 SQLAlchemy MetaData；且生产库已有 `recommendation_system.sql` 基线。
因此采用显式 DDL 版本脚本，保证升级动作可审计、不误改既有 13 张表。
"""
import sys
from logging.config import fileConfig

from alembic import context
from sqlalchemy import create_engine, text

import settings

config = context.config
# pytest 捕获 stdout 时 fileConfig 会重绑 root handler 造成退出挂起；测试内跳过。
if config.config_file_name is not None and "pytest" not in sys.modules:
    fileConfig(config.config_file_name)

# 从 settings 读取真实 DSN，保证 CLI / API / 测试三条路径使用同一数据库。
# Windows 绝对路径需转换为 SQLAlchemy 的 sqlite:///D:/... 形式。
CONFIG_URL = config.get_main_option("sqlalchemy.url") or settings.DB_URL
CONFIG_URL = CONFIG_URL.replace("\\", "/")
if CONFIG_URL.startswith("sqlite://D:/"):
    CONFIG_URL = "sqlite:///D:/" + CONFIG_URL[len("sqlite://D:/"):]
# 依赖锁文件只含 PyMySQL，故 MySQL 显式指定 pymysql 驱动，避免默认 MySQLdb 缺失。
if CONFIG_URL.startswith("mysql://"):
    CONFIG_URL = "mysql+pymysql://" + CONFIG_URL[len("mysql://"):]
config.set_main_option("sqlalchemy.url", CONFIG_URL)


def run_migrations_offline() -> None:
    """离线模式生成 SQL 脚本。"""
    context.configure(
        url=CONFIG_URL,
        target_metadata=None,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """在线模式执行 DDL。"""
    connectable = create_engine(CONFIG_URL, pool_pre_ping=True)
    with connectable.connect() as connection:
        connection.execute(text("SELECT 1"))
        # 避免 SQLite 的 WAL 与 autobegin 干扰：在独立事务中执行迁移并显式提交。
        connection.commit()
        context.configure(connection=connection, target_metadata=None)
        with context.begin_transaction():
            context.run_migrations()
        connection.commit()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
