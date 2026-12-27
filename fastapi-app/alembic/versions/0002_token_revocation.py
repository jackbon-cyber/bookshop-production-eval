"""新增 token_revocation 表，支撑登出/改密/停用账号的即时吊销。"""
from alembic import op
import sqlalchemy as sa

revision = "0002_token_revocation"
down_revision = "0001_baseline"
branch_labels = None
depends_on = None

TABLE_NAME = "token_revocation"


def upgrade() -> None:
    op.create_table(
        TABLE_NAME,
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        # Token 里的随机 nonce，唯一标识一次签发；不存完整 token 原文
        sa.Column("token_nonce", sa.String(length=32), nullable=False, unique=True),
        sa.Column("role", sa.String(length=16), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("expires_at", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_token_revocation_role_user", TABLE_NAME, ["role", "user_id"])


def downgrade() -> None:
    op.drop_index("ix_token_revocation_role_user", table_name=TABLE_NAME)
    op.drop_table(TABLE_NAME)
