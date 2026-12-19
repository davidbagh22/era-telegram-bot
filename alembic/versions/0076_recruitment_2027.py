"""Private 2027 selection campaigns and delivery receipts. No data writes."""
from alembic import op
import sqlalchemy as sa

revision = "0076_recruitment_2027"
down_revision = "0075_council_minutes"
branch_labels = None
depends_on = None


def _create_table(name, *columns, **kw):
    # 0001_initial runs Base.metadata.create_all(); fresh databases already have these tables.
    if not sa.inspect(op.get_bind()).has_table(name):
        op.create_table(name, *columns, **kw)


def _drop_table(name):
    if sa.inspect(op.get_bind()).has_table(name):
        op.drop_table(name)


def timestamps():
    return [sa.Column(key, sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False)
            for key in ("created_at", "updated_at")]


def upgrade() -> None:
    _create_table(
        "era_recruitment_campaigns",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("created_by", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("preview_key", sa.String(64), unique=True, nullable=False),
        sa.Column("positions", sa.JSON(), nullable=False),
        sa.Column("opens", sa.DateTime(timezone=True), nullable=False),
        sa.Column("closes", sa.DateTime(timezone=True), nullable=False),
        sa.Column("review_until", sa.DateTime(timezone=True), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        *timestamps(),
    )
    _create_table(
        "era_recruitment_applications",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("campaign_id", sa.Integer(), sa.ForeignKey("era_recruitment_campaigns.id"), nullable=False),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False, index=True),
        sa.Column("position", sa.String(20), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("answers", sa.JSON(), nullable=False),
        sa.Column("terms", sa.Boolean(), nullable=False),
        sa.Column("consent", sa.Boolean(), nullable=False),
        sa.Column("reserve_consent", sa.Boolean(), nullable=False),
        sa.Column("submitted_at", sa.DateTime(timezone=True)),
        sa.Column("interview_at", sa.DateTime(timezone=True)),
        sa.Column("practice_due", sa.DateTime(timezone=True)),
        sa.Column("practice_at", sa.DateTime(timezone=True)),
        sa.Column("practice", sa.Text(), nullable=False),
        sa.Column("scores", sa.JSON(), nullable=False),
        sa.Column("recused_ids", sa.JSON(), nullable=False),
        sa.Column("notes", sa.Text(), nullable=False),
        sa.Column("feedback", sa.Text(), nullable=False),
        sa.Column("recommended_by", sa.Integer(), sa.ForeignKey("users.id")),
        sa.Column("decided_by", sa.Integer(), sa.ForeignKey("users.id")),
        *timestamps(),
        sa.UniqueConstraint("campaign_id", "user_id", "position"),
    )
    _create_table(
        "era_recruitment_referrals",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("campaign_id", sa.Integer(), sa.ForeignKey("era_recruitment_campaigns.id"), nullable=False),
        sa.Column("position", sa.String(20), nullable=False),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("author_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        *timestamps(),
        sa.UniqueConstraint("campaign_id", "position", "user_id", "author_id"),
    )
    _create_table(
        "era_recruitment_deliveries",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("campaign_id", sa.Integer(), sa.ForeignKey("era_recruitment_campaigns.id"),
                  nullable=True, index=True),
        sa.Column("delivery_key", sa.String(240), unique=True, nullable=False),
        sa.Column("chat_id", sa.BigInteger(), nullable=False),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id")),
        sa.Column("kind", sa.String(32), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("status", sa.String(20), nullable=False, index=True),
        sa.Column("error", sa.Text()),
        *timestamps(),
    )


def downgrade() -> None:
    for suffix in ("deliveries", "referrals", "applications", "campaigns"):
        _drop_table("era_recruitment_" + suffix)
