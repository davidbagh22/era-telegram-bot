"""Private Council agenda decisions and their frozen PDF."""
from alembic import op
import sqlalchemy as sa

revision = "0075_council_minutes"
down_revision = "0074_leadership_seats"
branch_labels = None
depends_on = None


def _create_table(name, *columns, **kw):
    # 0001_initial runs Base.metadata.create_all(); fresh databases already have these tables.
    if not sa.inspect(op.get_bind()).has_table(name):
        op.create_table(name, *columns, **kw)


def _drop_table(name):
    if sa.inspect(op.get_bind()).has_table(name):
        op.drop_table(name)


def upgrade() -> None:
    _create_table(
        "era_council_minutes",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("reference", sa.String(80), unique=True, nullable=False),
        sa.Column("meeting_date", sa.Date(), nullable=False),
        sa.Column("author_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("data", sa.JSON(), nullable=False),
        sa.Column("decision", sa.JSON()),
        sa.Column("task_id", sa.Integer(), sa.ForeignKey("tasks.id"), unique=True),
        sa.Column("pdf", sa.LargeBinary()),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )


def downgrade() -> None:
    _drop_table("era_council_minutes")
