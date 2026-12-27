"""基线版本：对应 recommendation_system.sql 已创建的 13 张业务表。

**为什么是空操作**：已有生产/演示库是通过 SQL 文件初始化的，
执行 `alembic stamp 0001_baseline` 声明当前库处于基线，再 upgrade 到 0002 仅新增一张表，
避免重复建表或误改列类型。
"""
from alembic import op

revision = "0001_baseline"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    # 基线由 recommendation_system.sql 或 bootstrap.ensure_schema_and_seed 建立。
    pass


def downgrade() -> None:
    # 不删除基线业务表。
    pass
