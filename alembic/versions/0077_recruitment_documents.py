"""Recruitment 2027: draft revision, submission snapshot and chair document delivery. Additive only."""
from alembic import op
import sqlalchemy as sa

revision = "0077_recruitment_documents"
down_revision = "0076_recruitment_2027"
branch_labels = None
depends_on = None

APPLICATIONS = "era_recruitment_applications"
DELIVERIES = "era_recruitment_deliveries"


def _columns(table: str) -> set[str]:
    return {c["name"] for c in sa.inspect(op.get_bind()).get_columns(table)}


def _add(table: str, column: sa.Column) -> None:
    # 0001_initial runs Base.metadata.create_all(); fresh databases already have these columns.
    if column.name not in _columns(table):
        op.add_column(table, column)


def _drop(table: str, name: str) -> None:
    if name in _columns(table):
        with op.batch_alter_table(table) as batch:
            batch.drop_column(name)


def upgrade() -> None:
    _add(APPLICATIONS, sa.Column("revision", sa.Integer(), nullable=False, server_default="0"))
    _add(APPLICATIONS, sa.Column("applicant_name", sa.String(160), nullable=True))
    _add(APPLICATIONS, sa.Column("snapshot", sa.JSON(), nullable=True))
    _add(DELIVERIES, sa.Column("application_id", sa.Integer(), sa.ForeignKey(f"{APPLICATIONS}.id"), nullable=True))
    _add(DELIVERIES, sa.Column("payload", sa.JSON(), nullable=True))
    _add(DELIVERIES, sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"))
    _add(DELIVERIES, sa.Column("next_attempt_at", sa.DateTime(timezone=True), nullable=True))
    _add(DELIVERIES, sa.Column("message_id", sa.BigInteger(), nullable=True))
    _add(DELIVERIES, sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True))
    index = "ix_era_recruitment_deliveries_application_id"
    if index not in {i["name"] for i in sa.inspect(op.get_bind()).get_indexes(DELIVERIES)}:
        op.create_index(index, DELIVERIES, ["application_id"])


def downgrade() -> None:
    index = "ix_era_recruitment_deliveries_application_id"
    if index in {i["name"] for i in sa.inspect(op.get_bind()).get_indexes(DELIVERIES)}:
        op.drop_index(index, table_name=DELIVERIES)
    for name in ("sent_at", "message_id", "next_attempt_at", "attempts", "payload", "application_id"):
        _drop(DELIVERIES, name)
    for name in ("snapshot", "applicant_name", "revision"):
        _drop(APPLICATIONS, name)
