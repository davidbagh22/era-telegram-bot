"""«Выгрузить»: own results as PDF and own tasks as Excel, for the requester's private chat only.

Never includes other people's contacts, reviewer comments or finance documents.
"""
from __future__ import annotations

import io
from datetime import date, datetime, time
from html import escape

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models import PortfolioItem, Task, User
from app.services.goals_2027_plan import YEREVAN

STATUS = {"new": "Новая", "published": "Опубликована", "in_progress": "В работе", "review": "На проверке",
          "completed": "Выполнена", "overdue": "Просрочена", "cancelled": "Отменена", "draft": "Черновик"}


def bounds(start: date, end: date) -> tuple[datetime, datetime]:
    return (datetime.combine(start, time.min, tzinfo=YEREVAN), datetime.combine(end, time.max, tzinfo=YEREVAN))


async def collect(session: AsyncSession, user: User, start: date, end: date) -> tuple[list[Task], list[PortfolioItem]]:
    lo, hi = bounds(start, end)
    tasks = list(await session.scalars(select(Task).where(
        Task.assignee_id == user.id,
        or_(Task.deadline.between(lo, hi), Task.created_at.between(lo, hi)),
    ).order_by(Task.deadline.is_(None), Task.deadline, Task.id)))
    items = list(await session.scalars(select(PortfolioItem).where(
        PortfolioItem.user_id == user.id, PortfolioItem.created_at.between(lo, hi)).order_by(PortfolioItem.id)))
    return tasks, items


def local(value: datetime | None) -> str:
    if value is None:
        return ""
    if value.tzinfo is None:
        from datetime import timezone
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(YEREVAN).strftime("%d.%m.%Y %H:%M")


def excel(tasks: list[Task]) -> bytes:
    from openpyxl import Workbook
    book = Workbook()
    sheet = book.active
    sheet.title = "Задачи"
    sheet.append(["№", "Задача", "Статус", "Срок (Ереван)", "Баллы"])
    for t in tasks:
        sheet.append([t.id, t.title, STATUS.get(t.status, t.status), local(t.deadline), t.points])
    buffer = io.BytesIO()
    book.save(buffer)
    return buffer.getvalue()


def pdf(user: User, start: date, end: date, tasks: list[Task], items: list[PortfolioItem]) -> bytes:
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.platypus import Paragraph, SimpleDocTemplate

    from app.services.council_minutes import register_font
    font = register_font()
    body = ParagraphStyle("b", fontName=font, fontSize=11, leading=16)
    head = ParagraphStyle("h", parent=body, fontSize=17, leading=24, spaceAfter=10)
    label = ParagraphStyle("l", parent=body, fontSize=12, leading=18, spaceBefore=10)
    done = [t for t in tasks if t.status == "completed"]
    story = [Paragraph(escape(f"ЭРА · Мои результаты · {user.first_name} {user.last_name or ''}".strip()), head),
             Paragraph(f"Период: {start:%d.%m.%Y} — {end:%d.%m.%Y}", body),
             Paragraph(f"Выполнено задач: {len(done)} из {len(tasks)}", body),
             Paragraph("Выполненные задачи", label)]
    story += [Paragraph(escape(f"• {t.title} · {local(t.deadline)}"), body) for t in done] or [Paragraph("—", body)]
    story.append(Paragraph("Портфолио", label))
    story += [Paragraph(escape(f"• {i.title}"), body) for i in items] or [Paragraph("—", body)]
    stream = io.BytesIO()
    SimpleDocTemplate(stream, pagesize=A4, title="ЭРА · Мои результаты").build(story)
    return stream.getvalue()
