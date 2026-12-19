"""2027 project governance on top of the existing project review flow.

Active only when ``FEATURE_GOALS_2027=ALL``: launch approval belongs to the
deputy or chair, a project with stated costs needs the chair, and every
idea gets an answer within seven days (overdue ones reach the morning digest).
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.database.models import Project, User
from app.services.goals_2027 import roster, utc
from app.services.goals_2027_plan import YEREVAN

REVIEW_DAYS = 7
REVIEWING = ("pending_review", "initial_review", "venue_review")
MONEY = re.compile(r"\d[\d\s.,]*\s*(драм|amd|руб|₽|\$|usd|€|eur|дол)", re.IGNORECASE)


def active(settings: Settings) -> bool:
    return str(settings.feature_goals_2027).upper() == "ALL" and bool(settings.era_chair_user_id)


def has_costs(project: Project) -> bool:
    """Stated amounts or contracts need the chair's separate approval."""
    data = project.form_data or {}
    text = " ".join(str(data.get(key) or "") for key in ("budget", "resources", "partners"))
    return bool(MONEY.search(text) or "договор" in text.lower())


async def check_decision(session: AsyncSession, settings: Settings, project: Project, actor: User,
                         action: str) -> None:
    if not active(settings) or action != "venue_approve":
        return
    roles = set((await roster(session, settings, datetime.now(YEREVAN).date())).get(actor.id, []))
    if not roles & {"deputy", "chair"}:
        raise PermissionError("deputy_approval_required")
    if has_costs(project) and "chair" not in roles:
        raise PermissionError("chair_budget_approval_required")


async def overdue_reviews(session: AsyncSession, now: datetime) -> list[str]:
    limit = utc(now) - timedelta(days=REVIEW_DAYS)
    rows = await session.scalars(select(Project).where(
        Project.status.in_(REVIEWING), Project.submitted_at.is_not(None), Project.submitted_at < limit,
    ).order_by(Project.submitted_at))
    return [f"Идея ждёт ответа больше 7 дней · «{p.title}» · №{p.id}" for p in rows]
