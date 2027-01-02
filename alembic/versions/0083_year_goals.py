"""Annual goals with contributions of the leaders, and the daily value of the ERA coefficient."""
from alembic import op
import sqlalchemy as sa

revision = "0083_year_goals"
# Partner cards (0082) are in a parallel pull request: whoever merges second points at the other one.
down_revision = "0081_key_value_entries"
branch_labels = None
depends_on = None


def _tables() -> set[str]:
    return set(sa.inspect(op.get_bind()).get_table_names())


def _stamps() -> list[sa.Column]:
    return [sa.Column(name, sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False)
            for name in ("created_at", "updated_at")]


def upgrade() -> None:
    # On an empty database the initial migration creates every current model.
    if "era_year_goals" in _tables():
        return
    op.create_table(
        "era_year_goals",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("year", sa.Integer(), nullable=False),
        sa.Column("slug", sa.String(40), unique=True),
        sa.Column("owner", sa.String(24), nullable=False),
        sa.Column("title", sa.String(120), nullable=False),
        sa.Column("unit", sa.String(32), nullable=False),
        sa.Column("start", sa.Integer(), nullable=False),
        sa.Column("target", sa.Integer(), nullable=False),
        sa.Column("source", sa.String(16)),
        sa.Column("draft", sa.Boolean(), nullable=False),
        sa.Column("archived", sa.Boolean(), nullable=False),
        *_stamps(),
    )
    op.create_index("ix_era_year_goals_year", "era_year_goals", ["year"])
    op.create_table(
        "era_year_goal_entries",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("goal_id", sa.Integer(), sa.ForeignKey("era_year_goals.id", ondelete="CASCADE"), nullable=False),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id")),
        sa.Column("amount", sa.Integer(), nullable=False),
        sa.Column("note", sa.String(300), nullable=False),
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("token", sa.String(64), nullable=False, unique=True),
        *_stamps(),
    )
    op.create_index("ix_era_year_goal_entries_goal_id", "era_year_goal_entries", ["goal_id"])
    op.create_table(
        "era_index_days",
        sa.Column("day", sa.Date(), primary_key=True),
        sa.Column("value", sa.Integer(), nullable=False),
        sa.Column("parts", sa.JSON(), nullable=False),
        *_stamps(),
    )


def downgrade() -> None:
    present = _tables()
    for table in ("era_index_days", "era_year_goal_entries", "era_year_goals"):
        if table in present:
            op.drop_table(table)
