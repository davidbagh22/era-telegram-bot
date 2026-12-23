"""Drop leadership_recurring_templates, whose code was removed with 0079.

Dropped only while empty; a table holding rows is kept as is.
"""
import logging

from alembic import op
import sqlalchemy as sa

revision = "0080_drop_recurring_templates"
down_revision = "0079_drop_unused_tables"
branch_labels = None
depends_on = None

logger = logging.getLogger("alembic.runtime.migration")

TABLE = "leadership_recurring_templates"


def _table_exists() -> bool:
    return TABLE in sa.inspect(op.get_bind()).get_table_names()


def upgrade() -> None:
    if not _table_exists():
        return
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute(f"LOCK TABLE {TABLE} IN ACCESS EXCLUSIVE MODE")
    if bind.scalar(sa.text(f"SELECT EXISTS (SELECT 1 FROM {TABLE})")):
        logger.warning("0080: %s is not empty, keeping it", TABLE)
        return
    op.drop_table(TABLE)
    logger.info("0080: dropped empty table %s", TABLE)


def downgrade() -> None:
    if _table_exists():
        return
    op.create_table(
        TABLE,
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("office_id", sa.Integer(), sa.ForeignKey("offices.id"), index=True),
        sa.Column("title", sa.String(255), nullable=False),
        sa.Column("description", sa.Text()),
        sa.Column("frequency", sa.String(16), nullable=False, server_default="monthly"),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true(), index=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
