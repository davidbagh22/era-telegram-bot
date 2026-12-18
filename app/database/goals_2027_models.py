"""H1 confirmations reference existing records. No independent editable totals."""
from datetime import date

from sqlalchemy import Date, ForeignKey, Integer, JSON, String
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
