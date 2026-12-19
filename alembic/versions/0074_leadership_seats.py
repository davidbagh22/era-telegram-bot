"""Map existing appointments to approved positions without changing legacy roles."""
from alembic import op
import sqlalchemy as sa

revision = "0074_leadership_seats"
down_revision = "0073_department_chats"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "era_leadership_seats",
        sa.Column("position", sa.String(24), primary_key=True),
        sa.Column("appointment_id", sa.Integer(), sa.ForeignKey("user_offices.id"), nullable=True, unique=True),
        sa.Column("chair_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("era_leadership_seats")
