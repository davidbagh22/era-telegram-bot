"""Contact people of partner organisations, visible to the leadership only."""
from alembic import op
import sqlalchemy as sa

revision = "0082_partner_contacts"
down_revision = "0081_key_value_entries"
branch_labels = None
depends_on = None


def _table_exists() -> bool:
    return "partner_contacts" in sa.inspect(op.get_bind()).get_table_names()


def upgrade() -> None:
    # On an empty database the initial migration creates every current model.
    if _table_exists():
        return
    op.create_table(
        "partner_contacts",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("partner_id", sa.Integer(), sa.ForeignKey("partners.id"), nullable=False),
        sa.Column("name", sa.String(160), nullable=False),
        sa.Column("position", sa.String(160)),
        sa.Column("phone", sa.String(32)),
        sa.Column("telegram", sa.String(32)),
        sa.Column("email", sa.String(160)),
        sa.Column("note", sa.Text()),
        sa.Column("created_by", sa.Integer(), sa.ForeignKey("users.id")),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_partner_contacts_partner_id", "partner_contacts", ["partner_id"])


def downgrade() -> None:
    if _table_exists():
        op.drop_table("partner_contacts")
