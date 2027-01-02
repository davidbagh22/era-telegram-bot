"""The only record shared with an executor is the resulting private Task."""
from datetime import datetime, timedelta
from html import escape
from io import BytesIO
from pathlib import Path
from typing import Annotated

from fastapi import HTTPException
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.goals_2027_models import CouncilMinutes
from app.database.models import Task, User
from app.services.audit_service import audit
from app.services.goals_2027 import eligible
from app.services.goals_2027_plan import START, YEAR_END, YEREVAN
from app.services.recruitment_2027 import queue_message
from app.utils.constants import TaskStatus


class Item(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    reference: str = Field(min_length=1, max_length=80)
    meeting: AwareDatetime
    circulated: AwareDatetime
    participants: str = Field(min_length=1, max_length=1600)
    speaker: str = Field(min_length=1, max_length=160)
    materials: str = Field(min_length=1, max_length=1000)
    proposal: str = Field(min_length=1, max_length=1500)
    votes: Annotated[list[Annotated[int, Field(ge=0, le=7, strict=True)]], Field(min_length=4, max_length=4)]


class Decision(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    approve: bool = Field(strict=True)
    reason: str = Field(default="", max_length=1500)
    title: str = Field(default="", max_length=255)
    result: str = Field(default="", max_length=2000)
    executor: int | None = Field(default=None, gt=0)
    deadline: AwareDatetime | None = None


def require_access(roles: list[str], *, write=False) -> None:
    if not set(roles).intersection({"chair", "secretary"} if write else {"chair", "deputy", "secretary"}):
        raise HTTPException(403, "council_access_required")


def register_font() -> str:
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    if "EraCouncil" not in pdfmetrics.getRegisteredFontNames():
        fonts = ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
                 "/usr/share/fonts/truetype/macos/Inter-Regular.ttf",
                 "/System/Library/Fonts/Supplemental/Arial.ttf")
        font = next((path for path in fonts if Path(path).is_file()), None)
        if font is None:
            raise HTTPException(503, "pdf_font_missing")
        pdfmetrics.registerFont(TTFont("EraCouncil", font))
    return "EraCouncil"


def pdf_record(item: CouncilMinutes) -> bytes:
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.pagesizes import A4
    from reportlab.platypus import Paragraph, SimpleDocTemplate

    register_font()
    stream = BytesIO()
    doc = SimpleDocTemplate(stream, pagesize=A4, title="ЭРА · Протокол Совета",
                            topMargin=46, bottomMargin=45, leftMargin=48, rightMargin=48)
    label = ParagraphStyle("label", fontName="EraCouncil", fontSize=9, leading=14,
                           textColor="#6C5233", spaceBefore=8, keepWithNext=True)
    body = ParagraphStyle("body", fontName="EraCouncil", fontSize=11, leading=16, textColor="#172443")
    heading = ParagraphStyle("title", parent=body, fontSize=19, leading=26, spaceAfter=12)
    story = [Paragraph("ЭРА · Протокол Совета · " + escape(item.reference), heading)]
    data, decision = item.data, item.decision
    fields = [
        ("Заседание · время Еревана", data["meeting"]),
        ("Участники", data["participants"]), ("Подготовил", data["author"]),
        ("Материалы", data["materials"]), ("Переданы", data["circulated"]),
        ("Срок рассылки", "Нарушен срок 24 часа" if data["late"] else "Соблюдён"),
        ("Срок протокола", "Оформлен позже 48 часов" if data.get("protocol_late") else "Соблюдён"),
        ("Докладчик", data["speaker"]), ("Предложение", data["proposal"]),
        ("За / против / воздержались / самоотводы", " / ".join(map(str, data["votes"]))),
        ("Решение председателя", "Утверждено" if decision["approve"] else "Отклонено"),
        ("Обоснование", decision["reason"]),
    ]
    if item.task_id:
        fields.extend([(f"Поручение №{item.task_id}", decision["title"]), ("Исполнитель", decision["name"]),
                       ("Срок", decision["deadline"]), ("Ожидаемый результат", decision["result"])])
    fields.append(("Версия 1 · утверждено", decision["by"] + " · " + decision["at"]))
    for name, value in fields:
        if value:
            story += [Paragraph(escape(name), label), Paragraph(escape(value).replace("\n", "<br/>"), body)]
    doc.build(story)
    return stream.getvalue()


def stamp(at: datetime):
    return at.astimezone(YEREVAN).strftime("%d.%m.%Y, %H:%M")


async def propose(session: AsyncSession, body: Item, actor: User, now: datetime) -> CouncilMinutes:
    day = body.meeting.astimezone(YEREVAN).date()
    if (sum(body.votes) > 7 or not START <= day <= YEAR_END or body.meeting > now
            or body.circulated > now):
        raise HTTPException(422, "check_meeting_time_and_votes")
    data = body.model_dump(mode="json")
    data.update(meeting=stamp(body.meeting), circulated=stamp(body.circulated),
                late=body.meeting - body.circulated < timedelta(hours=24),
                protocol_late=now - body.meeting > timedelta(hours=48),
                author=f"{actor.first_name} {actor.last_name or ''}".strip())
    existing = await session.scalar(select(CouncilMinutes).where(CouncilMinutes.reference == body.reference))
    if existing:
        if existing.data != data or existing.author_id != actor.id:
            raise HTTPException(409, "reference_taken")
        return existing
    item = CouncilMinutes(reference=body.reference, meeting_date=day, data=data, author_id=actor.id)
    session.add(item)
    await session.flush()
    await audit(session, actor_id=actor.id, action="council.proposed", entity_type="minutes", entity_id=item.id)
    return item


async def decide(session: AsyncSession, item_id: int, actor: User, body: Decision, now: datetime) -> dict:
    item = await session.get(CouncilMinutes, item_id, with_for_update=True, populate_existing=True)
    if not item:
        raise HTTPException(404, "minutes_not_found")
    if item.decision:
        if item.decision["input"] != body.model_dump(mode="json"):
            raise HTTPException(409, "decision_final")
        return {"task_id": item.task_id, "changed": False}
    yes, no, _, _ = item.data["votes"]
    if ((yes > no and not body.approve) or (no > yes and body.approve)) and not body.reason:
        raise HTTPException(422, "explanation_required")
    decision = {"approve": body.approve, "reason": body.reason, "at": stamp(now),
                "by": f"{actor.first_name} {actor.last_name or ''}".strip(), "input": body.model_dump(mode="json")}
    if body.approve:
        if not body.title or not body.result or not body.executor or not body.deadline or body.deadline <= now:
            raise HTTPException(422, "incomplete_task")
        person = await session.scalar(select(User).where(User.id == body.executor, *eligible()))
        if not person:
            raise HTTPException(422, "invalid_executor")
        task = Task(creator_id=actor.id, assignee_id=person.id, title=body.title, description=body.result,
                    deadline=body.deadline, status=TaskStatus.NEW, task_type="private")
        session.add(task)
        await session.flush()
        item.task_id = task.id
        queue_message(session, f"r27:council:{item.id}:{task.id}", person, "council_task",
                      f"Поручение Совета {item.reference}: {body.title}\nСрок: {stamp(body.deadline)} по Еревану.\n"
                      f"Ожидаемый результат: {body.result}",
                      payload={"buttons": [[{"text": "Открыть задание", "app": f"tasks/{task.id}", "style": "primary"}]]})
        decision.update(title=body.title, result=body.result, deadline=stamp(body.deadline),
                        name=f"{person.first_name} {person.last_name or ''}".strip())
    item.decision = decision
    item.pdf = pdf_record(item)
    await audit(session, actor_id=actor.id, action="council.decided", entity_type="minutes", entity_id=item.id,
                new_value={"task_id": item.task_id})
    return {"task_id": item.task_id, "changed": True}
