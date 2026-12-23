"""H1 confirmations reference existing records. No independent editable totals."""
from datetime import date

from sqlalchemy import BigInteger, Boolean, Date, ForeignKey, Integer, JSON, LargeBinary, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base, TimestampMixin


class ConfirmedOutcome(TimestampMixin, Base):
    __tablename__ = "era_confirmed_outcomes"

    kind: Mapped[str] = mapped_column(String(24), primary_key=True)
    source_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    occurred_on: Mapped[date] = mapped_column(Date, index=True)
    amount: Mapped[int] = mapped_column(Integer)
    confirmed_by: Mapped[int] = mapped_column(ForeignKey("users.id"))


class LeadershipAssessment(TimestampMixin, Base):
    __tablename__ = "era_leadership_assessments"

    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), primary_key=True)
    period_start: Mapped[date] = mapped_column(Date, primary_key=True)
    ratings: Mapped[dict[str, int]] = mapped_column(JSON)
    reviewer_id: Mapped[int] = mapped_column(ForeignKey("users.id"))


class DepartmentChat(TimestampMixin, Base):
    __tablename__ = "era_department_chats"
    __table_args__ = (UniqueConstraint("chat_id", "topic_id", name="uq_era_department_destination"),)

    department_id: Mapped[int] = mapped_column(ForeignKey("departments.id"), primary_key=True)
    chat_id: Mapped[int] = mapped_column(BigInteger)
    topic_id: Mapped[int] = mapped_column(Integer, default=0)
    title: Mapped[str] = mapped_column(String(255))
    enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    revision: Mapped[str] = mapped_column(String(32))
    bound_by: Mapped[int] = mapped_column(ForeignKey("users.id"))


class LeadershipSeat(TimestampMixin, Base):
    """Explicit link to an existing appointment, including an explicit revocation."""
    __tablename__ = "era_leadership_seats"

    position: Mapped[str] = mapped_column(String(24), primary_key=True)
    appointment_id: Mapped[int | None] = mapped_column(ForeignKey("user_offices.id"), unique=True)
    chair_id: Mapped[int] = mapped_column(ForeignKey("users.id"))


class CouncilMinutes(TimestampMixin, Base):
    """One immutable agenda item per meeting/reference. Approval seals version one."""
    __tablename__ = "era_council_minutes"

    id: Mapped[int] = mapped_column(primary_key=True)
    reference: Mapped[str] = mapped_column(String(80), unique=True)
    meeting_date: Mapped[date] = mapped_column(Date)
    author_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    data: Mapped[dict] = mapped_column(JSON)
    decision: Mapped[dict | None] = mapped_column(JSON)
    task_id: Mapped[int | None] = mapped_column(ForeignKey("tasks.id"), unique=True)
    pdf: Mapped[bytes | None] = mapped_column(LargeBinary, deferred=True)
