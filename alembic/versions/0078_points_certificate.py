"""Allow certificates without an event: the automatic «Участник ЭРА» at 1000 points."""
from alembic import op
import sqlalchemy as sa

revision = "0078_points_certificate"
down_revision = "0077_recruitment_documents"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("certificate_issues") as batch:
        batch.alter_column("event_id", existing_type=sa.Integer(), nullable=True)


def downgrade() -> None:
    # Never deletes issued documents: refuse while event-less certificates exist.
    count = op.get_bind().scalar(sa.text("SELECT count(*) FROM certificate_issues WHERE event_id IS NULL"))
    if count:
        raise RuntimeError(f"{count} points certificates have no event; downgrade would lose them")
    with op.batch_alter_table("certificate_issues") as batch:
        batch.alter_column("event_id", existing_type=sa.Integer(), nullable=False)
