"""Verified outcomes and private assessments. No data backfill or scheduled jobs."""
from alembic import op
import sqlalchemy as sa

revision = "0072_goals_2027"
down_revision = "0071_expert_platform"
branch_labels = None
depends_on = None


def _create_table(name, *columns, **kw):
    # 0001_initial runs Base.metadata.create_all(); fresh databases already have these tables.
    if not sa.inspect(op.get_bind()).has_table(name):
        op.create_table(name, *columns, **kw)


def _drop_table(name):
    if sa.inspect(op.get_bind()).has_table(name):
        op.drop_table(name)


def _timestamps():
    return [
        sa.Column(name, sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False)
        for name in ("created_at", "updated_at")
    ]


def upgrade() -> None:
    _create_table(
        "era_confirmed_outcomes",
        sa.Column("kind", sa.String(24), primary_key=True),
        sa.Column("source_id", sa.Integer(), primary_key=True),
        sa.Column("occurred_on", sa.Date(), nullable=False, index=True),
        sa.Column("amount", sa.Integer(), nullable=False),
        sa.Column("confirmed_by", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        *_timestamps(),
    )
    _create_table(
        "era_leadership_assessments",
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), primary_key=True),
        sa.Column("period_start", sa.Date(), primary_key=True),
        sa.Column("ratings", sa.JSON(), nullable=False),
        sa.Column("reviewer_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        *_timestamps(),
    )


def downgrade() -> None:
    _drop_table("era_leadership_assessments")
    _drop_table("era_confirmed_outcomes")
