"""Map existing appointments to approved positions without changing legacy roles."""
from alembic import op
import sqlalchemy as sa

revision = "0074_leadership_seats"
down_revision = "0073_department_chats"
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
        "era_leadership_seats",
        sa.Column("position", sa.String(24), primary_key=True),
        sa.Column("appointment_id", sa.Integer(), sa.ForeignKey("user_offices.id"), nullable=True, unique=True),
        sa.Column("chair_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )


def downgrade() -> None:
    _drop_table("era_leadership_seats")
