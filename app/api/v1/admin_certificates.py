"""Admin manual certificate PDF rendering (no DB issue, no Telegram delivery)."""
from __future__ import annotations

import asyncio
import base64
import re
from datetime import UTC, date, datetime

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, field_validator

from app.api.deps import get_current_user, get_settings
from app.config import Settings
from app.database.models import User
from app.services.authorization_service import active_global_permissions, is_full_admin
from app.services.certificate_pdf_service import build_certificate_pdf
from app.services.certificate_service import (
    DEFAULT_PARTICIPATION_SIGNATORY,
    TEMPLATE_VERSION,
)

router = APIRouter(prefix="/admin/certificates", tags=["admin-certificates"])

_MAX_RECIPIENTS = 20
_MAX_TITLE = 240
_MAX_NAME = 160


class ManualRenderIn(BaseModel):
    """Cream certificate fields entered manually in admin."""

    event_title: str = Field(..., min_length=2, max_length=_MAX_TITLE, description="«За что»")
    event_date: date
    recipients: list[str] = Field(..., min_length=1, max_length=_MAX_RECIPIENTS)
    signatory: str | None = Field(default=None, max_length=120)

    @field_validator("event_title")
    @classmethod
    def _clean_title(cls, value: str) -> str:
        title = " ".join(str(value or "").split())
        if len(title) < 2:
            raise ValueError("event_title_required")
        return title

    @field_validator("recipients")
    @classmethod
    def _clean_recipients(cls, values: list[str]) -> list[str]:
        cleaned: list[str] = []
        seen: set[str] = set()
        for raw in values:
            name = " ".join(str(raw or "").split())
            if not name:
                continue
            if len(name) > _MAX_NAME:
                raise ValueError("recipient_name_too_long")
            key = name.casefold()
            if key in seen:
                continue
            seen.add(key)
            cleaned.append(name)
        if not cleaned:
            raise ValueError("recipients_required")
        if len(cleaned) > _MAX_RECIPIENTS:
            raise ValueError("too_many_recipients")
        return cleaned


def _require_review_permission(user: User, settings: Settings) -> None:
    if is_full_admin(user, settings, user.telegram_id):
        return
    if not user.is_blocked and not user.is_archived and "portfolio.review" in active_global_permissions(user):
        return
    raise HTTPException(status_code=403, detail="permission_required:portfolio.review")


def _safe_filename(value: str) -> str:
    name = re.sub(r"[^A-Za-zА-Яа-яЁё0-9._ -]+", "_", value.strip())
    return (name[:80] or "participant").strip(" ._") or "participant"


@router.post("/render")
async def render_manual_certificates(
    payload: ManualRenderIn,
    user: User = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> dict:
    """Build cream PDFs for typed ФИО list. Does not issue DB certificates or send Telegram."""
    _require_review_permission(user, settings)

    signatory = " ".join((payload.signatory or DEFAULT_PARTICIPATION_SIGNATORY).split()) or DEFAULT_PARTICIPATION_SIGNATORY
    issued_at = datetime.now(UTC)
    files: list[dict] = []

    for index, full_name in enumerate(payload.recipients, start=1):
        snapshot = {
            "full_name": full_name,
            "event_title": payload.event_title,
            "event_date": payload.event_date.isoformat(),
            "signatory": signatory,
            "template_version": TEMPLATE_VERSION,
        }
        # Cosmetic local id only — not a persisted CertificateIssue number.
        number = f"ERA-CERT-ADMIN-{index:03d}"
        # PDF render is CPU-bound; keep the event loop free for webhooks/ready.
        pdf = await asyncio.to_thread(
            build_certificate_pdf,
            snapshot,
            number=number,
            issued_at=issued_at,
            revoked=False,
        )
        filename = f"certificate-{_safe_filename(full_name)}.pdf"
        files.append(
            {
                "full_name": full_name,
                "filename": filename,
                "document_number": number,
                "pdf_base64": base64.b64encode(pdf).decode("ascii"),
            }
        )

    return {
        "event_title": payload.event_title,
        "event_date": payload.event_date.isoformat(),
        "signatory": signatory,
        "count": len(files),
        "persisted": False,
        "delivered": False,
        "files": files,
    }
