"""Store bot dialogues and session-revocation markers in PostgreSQL."""
from alembic import op
import sqlalchemy as sa

revision = "0081_key_value_entries"
down_revision = "0080_drop_recurring_templates"
branch_labels = None
depends_on = None


def _table_exists() -> bool:
    return "key_value_entries" in sa.inspect(op.get_bind()).get_table_names()


def upgrade() -> None:
    # On an empty database the initial migration creates every current model.
    if _table_exists():
        return
    op.create_table(
        "key_value_entries",
        sa.Column("key", sa.Text(), primary_key=True),
        sa.Column("value", sa.Text(), nullable=False),
        sa.Column("expires_at_ms", sa.BigInteger(), nullable=True),
    )


def downgrade() -> None:
    if not _table_exists():
        return
    op.drop_table("key_value_entries")
