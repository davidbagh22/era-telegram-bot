"""Drop three tables that no code has ever written to.

Each table is dropped only while it is empty. A table that turns out to hold
rows is kept as is, so no collected data can be lost.
"""
import logging

from alembic import op
import sqlalchemy as sa

revision = "0079_drop_unused_tables"
down_revision = "0078_points_certificate"
branch_labels = None
depends_on = None

logger = logging.getLogger("alembic.runtime.migration")

UNUSED_TABLES = ("partner_tasks", "recommendations", "analytics_snapshots")


def _table_names() -> set[str]:
    return set(sa.inspect(op.get_bind()).get_table_names())


def _timestamps() -> list[sa.Column]:
    return [
        sa.Column(name, sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False)
        for name in ("created_at", "updated_at")
    ]


def upgrade() -> None:
    bind = op.get_bind()
    existing = _table_names()
    for table in UNUSED_TABLES:
        if table not in existing:
            continue
        if bind.dialect.name == "postgresql":
            op.execute(f"LOCK TABLE {table} IN ACCESS EXCLUSIVE MODE")
        if bind.scalar(sa.text(f"SELECT EXISTS (SELECT 1 FROM {table})")):
            logger.warning("0079: %s is not empty, keeping it", table)
            continue
        op.drop_table(table)
        logger.info("0079: dropped empty table %s", table)


def downgrade() -> None:
    existing = _table_names()
    if "partner_tasks" not in existing:
        op.create_table(
            "partner_tasks",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("partner_id", sa.Integer(), sa.ForeignKey("partners.id"), nullable=False, index=True),
            sa.Column("title", sa.String(255), nullable=False, index=True),
            sa.Column("description", sa.Text(), nullable=False),
            sa.Column("source_url", sa.String(500)),
            sa.Column("points", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("deadline", sa.DateTime(timezone=True), index=True),
            sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true(), index=True),
            sa.Column("is_archived", sa.Boolean(), nullable=False, server_default=sa.false(), index=True),
            *_timestamps(),
        )
    if "recommendations" not in existing:
        op.create_table(
            "recommendations",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("semantic_tag", sa.String(64), nullable=False, unique=True, index=True),
            sa.Column("family", sa.String(64), nullable=False, index=True),
            sa.Column("title", sa.String(255), nullable=False),
            sa.Column("experiment", sa.Text(), nullable=False),
            sa.Column("active", sa.Boolean(), nullable=False, index=True),
            *_timestamps(),
        )
    if "analytics_snapshots" not in existing:
        op.create_table(
            "analytics_snapshots",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("period", sa.String(32), nullable=False, index=True),
            sa.Column("cohort_key", sa.String(128), nullable=False, index=True),
            sa.Column("sample_size", sa.Integer(), nullable=False),
            sa.Column("payload_json", sa.JSON(), nullable=False),
            *_timestamps(),
        )
