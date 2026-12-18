"""Opt-in destinations for department challenges. No default routes."""
from alembic import op
import sqlalchemy as sa

revision = "0073_department_chats"
down_revision = "0072_goals_2027"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "era_department_chats",
        sa.Column("department_id", sa.Integer(), sa.ForeignKey("departments.id"), primary_key=True),
        sa.Column("chat_id", sa.BigInteger(), nullable=False),
        sa.Column("topic_id", sa.Integer(), nullable=False),
        sa.Column("title", sa.String(255), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column("revision", sa.String(32), nullable=False),
        sa.Column("bound_by", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("chat_id", "topic_id", name="uq_era_department_destination"),
    )


def downgrade() -> None:
    op.drop_table("era_department_chats")
