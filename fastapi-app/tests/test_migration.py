"""B6 数据库迁移测试：happy path 与幂等失败路径。"""
import os
import sqlite3
import sys

from alembic.config import Config
from alembic import command

APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if APP_DIR not in sys.path:
    sys.path.insert(0, APP_DIR)


def _migration_config(db_path) -> Config:
    cfg = Config(os.path.join(APP_DIR, "alembic.ini"))
    cfg.set_main_option("script_location", os.path.join(APP_DIR, "alembic"))
    cfg.set_main_option("sqlalchemy.url", f"sqlite:///{str(db_path).replace(chr(92), '/')}")
    return cfg


def test_alembic_migration_creates_revocation_table(tmp_path):
    db_path = tmp_path / "migration.sqlite3"
    command.upgrade(_migration_config(db_path), "head")

    conn = sqlite3.connect(db_path)
    tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert "token_revocation" in tables
    assert "alembic_version" in tables
    version = conn.execute("SELECT version_num FROM alembic_version").fetchone()[0]
    assert version == "0002_token_revocation"
    conn.close()


def test_alembic_upgrade_is_idempotent(tmp_path):
    db_path = tmp_path / "idem.sqlite3"
    cfg = _migration_config(db_path)
    command.upgrade(cfg, "head")
    command.upgrade(cfg, "head")  # 第二次不应抛异常
