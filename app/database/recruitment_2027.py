"""Campaign-specific consent, selection records and transactional outbox.

Office and UserOffice remain authoritative for actual appointments. No application
or recommendation grants access. Drafts are private to the applicant.
"""
from datetime import datetime

from sqlalchemy import BigInteger, DateTime, ForeignKey, JSON, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base, TimestampMixin


class RecruitmentCampaign(TimestampMixin, Base):
    __tablename__ = "era_recruitment_campaigns"

    id: Mapped[int] = mapped_column(primary_key=True)
    created_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    preview_key: Mapped[str] = mapped_column(String(64), unique=True)
    positions: Mapped[list[str]] = mapped_column(JSON)
    opens: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    closes: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    review_until: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(16), default="active")


class RecruitmentApplication(TimestampMixin, Base):
    __tablename__ = "era_recruitment_applications"
    __table_args__ = (UniqueConstraint("campaign_id", "user_id", "position"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    campaign_id: Mapped[int] = mapped_column(ForeignKey("era_recruitment_campaigns.id"))
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    position: Mapped[str] = mapped_column(String(20))
    status: Mapped[str] = mapped_column(String(16), default="draft")
    answers: Mapped[list[str]] = mapped_column(JSON)
    terms: Mapped[bool] = mapped_column(default=False)
    consent: Mapped[bool] = mapped_column(default=False)
    reserve_consent: Mapped[bool] = mapped_column(default=False)
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    interview_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    practice_due: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    practice_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    practice: Mapped[str] = mapped_column(Text, default="")
    scores: Mapped[list[int]] = mapped_column(JSON, default=list)
    recused_ids: Mapped[list[int]] = mapped_column(JSON, default=list)
    notes: Mapped[str] = mapped_column(Text, default="")
    feedback: Mapped[str] = mapped_column(Text, default="")
    recommended_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    decided_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    # Draft revision guards fresh answers against an older autosave from another device.
    revision: Mapped[int] = mapped_column(default=0, server_default="0")
    applicant_name: Mapped[str | None] = mapped_column(String(160))
    # Frozen at submission: name, username, Telegram ID and the question wording answered.
    snapshot: Mapped[dict | None] = mapped_column(JSON)


class RecruitmentReferral(TimestampMixin, Base):
    __tablename__ = "era_recruitment_referrals"
    __table_args__ = (UniqueConstraint("campaign_id", "position", "user_id", "author_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    campaign_id: Mapped[int] = mapped_column(ForeignKey("era_recruitment_campaigns.id"))
    position: Mapped[str] = mapped_column(String(20))
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    author_id: Mapped[int] = mapped_column(ForeignKey("users.id"))


class RecruitmentDelivery(TimestampMixin, Base):
    __tablename__ = "era_recruitment_deliveries"

    id: Mapped[int] = mapped_column(primary_key=True)
    campaign_id: Mapped[int | None] = mapped_column(ForeignKey("era_recruitment_campaigns.id"), index=True)
    delivery_key: Mapped[str] = mapped_column(String(240), unique=True)
    chat_id: Mapped[int] = mapped_column(BigInteger)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    kind: Mapped[str] = mapped_column(String(32))
    text: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20), default="queued", index=True)
    error: Mapped[str | None] = mapped_column(Text)
    application_id: Mapped[int | None] = mapped_column(ForeignKey("era_recruitment_applications.id"), index=True)
    # Parse mode and inline buttons; never personal answers.
    payload: Mapped[dict | None] = mapped_column(JSON)
    attempts: Mapped[int] = mapped_column(default=0, server_default="0")
    next_attempt_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    message_id: Mapped[int | None] = mapped_column(BigInteger)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
