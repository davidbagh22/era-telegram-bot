from __future__ import annotations

from sqlalchemy import BigInteger, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base


class KeyValueEntry(Base):
    """Bot dialogue state and session-revocation markers (formerly in Redis)."""

    __tablename__ = "key_value_entries"

    key: Mapped[str] = mapped_column(Text, primary_key=True)
    value: Mapped[str] = mapped_column(Text)
    expires_at_ms: Mapped[int | None] = mapped_column(BigInteger)
