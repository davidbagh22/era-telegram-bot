"""Leadership space: feed, tasks and requests, projects by direction. Seat holders only."""
from io import BytesIO
from pathlib import PurePath
from datetime import date, datetime, time as clock_time
from typing import Annotated, Literal

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError, TelegramBadRequest
from aiogram.types import BufferedInputFile
from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, Response, UploadFile
from pydantic import AfterValidator, BaseModel, ConfigDict, Field

from app.api.deps import get_bot, get_current_user
from app.api.feature_gate import require_feature
from app.api.rate_limit import enforce_rate_limit
from app.api.v1.goals_2027 import Actor, Config, Now, PositiveId, Roster, Session
from app.database.models import User
from app.services import leader_space as space
from app.services.feature_flags import Feature
from app.services.goals_2027_plan import YEREVAN


async def limited(request: Request, user: User = Depends(get_current_user)) -> None:
    await enforce_rate_limit(request, key_prefix="leader_space", limit=40, window_seconds=60)


router = APIRouter(prefix="/leader-space", tags=["leader-space"],
                   dependencies=[Depends(require_feature(Feature.GOALS_2027))])
Limited = [Depends(limited)]


def local(value: datetime | None) -> datetime | None:
    """A time without a zone comes from the date picker and means Yerevan."""
    return value.replace(tzinfo=YEREVAN) if value and not value.tzinfo else value


When = Annotated[datetime, AfterValidator(local)]
PersonId = Annotated[int, Field(gt=0)]


class Body(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class NewTask(Body):
    unit: str = Field(max_length=32)
    kind: Literal["task", "request"] = "task"
    title: str = Field(min_length=3, max_length=255)
    text: str = Field(default="", max_length=2000)
    deadline: When | None = None
    person_id: int | None = Field(default=None, gt=0)
    seat: str | None = Field(default=None, max_length=32)
    project_id: int | None = Field(default=None, gt=0)
    points: int = Field(default=0, ge=0, le=200)
    places: int | None = Field(default=None, ge=1, le=50)


class Give(Body):
    """One form: leaders, members and areas that still wait for a leader."""
    people: list[PersonId] = Field(default_factory=list, max_length=20)
    units: list[str] = Field(default_factory=list, max_length=len(space.UNITS))
    unit: str | None = Field(default=None, max_length=32)
    title: str = Field(min_length=3, max_length=255)
    text: str = Field(default="", max_length=2000)
    deadline: When | None = None
    kind: Literal["task", "request"] = "task"
    personal: bool = False
    points: int = Field(default=0, ge=0, le=200)
    places: int | None = Field(default=None, ge=1, le=50)
    daily: bool = False


class Step(Body):
    action: Literal["accept", "decline", "done", "approve", "return", "ask_move", "move", "move_yes", "move_no",
                    "assign", "cancel", "team_add", "team_remove", "comment", "remind", "daily"]
    text: str = Field(default="", max_length=2000)
    deadline: When | None = None
    person_id: int | None = Field(default=None, gt=0)


class Part(Body):
    unit: str = Field(max_length=32)
    what: str = Field(min_length=3, max_length=2000)
    deadline: When


class ProjectBody(Body):
    title: str = Field(min_length=3, max_length=200)
    description: str = Field(min_length=3, max_length=4000)
    day: date | None = None
    at: clock_time | None = None
    place: str = Field(default="", max_length=255)
    costs: str = Field(default="", max_length=500)
    parts: list[Part] = Field(min_length=1, max_length=len(space.UNITS))


class Reason(Body):
    text: str = Field(default="", max_length=2000)


async def guarded(call):
    try:
        return await call
    except space.SpaceDenied as exc:
        raise HTTPException(403, str(exc)) from exc
    except space.SpaceError as exc:
        raise HTTPException(409, str(exc)) from exc


@router.get("")
async def read(session: Session, settings: Config, actor: Actor, people: Roster, now: Now) -> dict:
    return await space.board(session, settings, actor, people, now)


@router.post("/tasks", dependencies=Limited)
async def create(body: NewTask, session: Session, actor: Actor, people: Roster, now: Now) -> dict:
    task = await guarded(space.create_task(
        session, actor, people, now, unit=body.unit, kind=body.kind, title=body.title, description=body.text,
        deadline=body.deadline, person_id=body.person_id, seat=body.seat, project_id=body.project_id,
        points=body.points, places=body.places))
    return {"id": task.id}


@router.post("/give", dependencies=Limited)
async def give(body: Give, session: Session, actor: Actor, people: Roster, now: Now) -> dict:
    tasks = await guarded(space.give(
        session, actor, people, now, people_ids=body.people, units=body.units, unit=body.unit, title=body.title,
        text=body.text, deadline=body.deadline, kind=body.kind, personal=body.personal, points=body.points,
        places=body.places, daily=body.daily))
    return {"ids": [task.id for task in tasks]}


@router.get("/tasks/{task_id}")
async def conversation(task_id: PositiveId, session: Session, actor: Actor, people: Roster) -> dict:
    return await guarded(space.conversation(session, task_id, actor, people))


@router.post("/tasks/{task_id}", dependencies=Limited)
async def step(task_id: PositiveId, body: Step, session: Session, actor: Actor, people: Roster, now: Now) -> dict:
    task = await guarded(space.act(session, task_id, body.action, actor, people, now, text=body.text,
                                   deadline=body.deadline, person_id=body.person_id))
    return {"id": task.id, "status": task.status}


MAX_FILE = 10 * 1024 * 1024
IMAGES = {"image/jpeg": b"\xff\xd8\xff", "image/png": b"\x89PNG\r\n\x1a\n", "image/webp": b"RIFF"}
NO_TELEGRAM = "Telegram сейчас не принимает файл. Попробуйте ещё раз или отправьте его в чате бота."


def image_type(content: bytes) -> str | None:
    """By the bytes, not by the name or the declared type."""
    kind = next((mime for mime, head in IMAGES.items() if content.startswith(head)), None)
    return None if kind == "image/webp" and content[8:12] != b"WEBP" else kind


async def keep(bot: Bot | None, user: User, content: bytes, name: str, title: str) -> dict:
    """The sender gets a copy in the bot chat, and Telegram keeps the file. Nothing is stored in the database."""
    if bot is None:
        raise HTTPException(409, NO_TELEGRAM)
    caption = f"Файл к заданию: {title[:200]}"
    try:
        if image_type(content):
            try:
                sent = await bot.send_photo(user.telegram_id, BufferedInputFile(content, name), caption=caption, parse_mode=None)
                return {"type": "photo", "id": sent.photo[-1].file_id, "name": name}
            except TelegramBadRequest:
                pass  # too large or too narrow for a photo: goes as a document
        sent = await bot.send_document(user.telegram_id, BufferedInputFile(content, name), caption=caption, parse_mode=None,
                                       disable_content_type_detection=True)
        return {"type": "document", "id": sent.document.file_id, "name": name}
    except (TelegramAPIError, AttributeError) as exc:
        raise HTTPException(409, NO_TELEGRAM) from exc


@router.post("/tasks/{task_id}/file", dependencies=Limited)
async def reply_with_file(task_id: PositiveId, session: Session, actor: Actor, people: Roster, now: Now,
                          action: Annotated[Literal["comment", "done", "return"], Form()],
                          upload: Annotated[UploadFile, File()], text: Annotated[str, Form(max_length=2000)] = "",
                          bot: Bot | None = Depends(get_bot)) -> dict:
    task = await guarded(space.check(session, task_id, action, actor, people))
    content = await upload.read(MAX_FILE + 1)
    if not content:
        raise HTTPException(409, "Файл пустой.")
    if len(content) > MAX_FILE:
        raise HTTPException(409, "Файл больше 10 МБ. Отправьте его в чате бота или пришлите ссылку.")
    name = "".join(c for c in PurePath((upload.filename or "").replace("\\", "/")).name if c.isprintable())[-80:] or "file"
    file = await keep(bot, actor, content, name, task.title)
    task = await guarded(space.act(session, task_id, action, actor, people, now, text=text, file=file))
    return {"id": task.id, "status": task.status}


@router.get("/tasks/{task_id}/file/{key}")
async def picture(task_id: PositiveId, key: str, session: Session, actor: Actor, people: Roster,
                  bot: Bot | None = Depends(get_bot)) -> Response:
    """Only pictures are shown on the screen. Every other file is sent to the chat."""
    file = await guarded(space.find_file(session, task_id, key, actor, people))
    if bot is None or file["type"] != "photo":
        raise HTTPException(404, "not_a_picture")
    buffer = BytesIO()
    try:
        await bot.download(file["id"], destination=buffer)
    except (TelegramAPIError, OSError) as exc:
        raise HTTPException(502, "telegram_unavailable") from exc
    mime = image_type(buffer.getvalue())
    if mime is None:
        raise HTTPException(404, "not_a_picture")
    return Response(buffer.getvalue(), media_type=mime, headers={
        "Cache-Control": "private, max-age=3600", "X-Content-Type-Options": "nosniff"})


@router.post("/tasks/{task_id}/file/{key}", dependencies=Limited)
async def send_to_chat(task_id: PositiveId, key: str, session: Session, actor: Actor, people: Roster,
                       bot: Bot | None = Depends(get_bot)) -> dict:
    file = await guarded(space.find_file(session, task_id, key, actor, people))
    if bot is None:
        raise HTTPException(409, NO_TELEGRAM)
    first, second = (bot.send_photo, bot.send_document) if file["type"] == "photo" else (bot.send_document, bot.send_photo)
    try:
        try:
            await first(actor.telegram_id, file["id"])
        except TelegramBadRequest:
            await second(actor.telegram_id, file["id"])  # old results do not say which kind the file is
    except TelegramAPIError as exc:
        raise HTTPException(409, NO_TELEGRAM) from exc
    return {"ok": True}


async def store(body: ProjectBody, session, actor, people, now, project_id=None) -> dict:
    project = await guarded(space.save_project(
        session, actor, people, now, title=body.title, description=body.description, day=body.day, at=body.at,
        place=body.place, costs=body.costs, parts=[p.model_dump() for p in body.parts], project_id=project_id))
    return {"id": project.id}


@router.post("/projects", dependencies=Limited)
async def add_project(body: ProjectBody, session: Session, actor: Actor, people: Roster, now: Now) -> dict:
    return await store(body, session, actor, people, now)


@router.put("/projects/{project_id}", dependencies=Limited)
async def edit_project(project_id: PositiveId, body: ProjectBody, session: Session, actor: Actor, people: Roster,
                       now: Now) -> dict:
    return await store(body, session, actor, people, now, project_id)


@router.post("/projects/{project_id}/launch", dependencies=Limited)
async def launch(project_id: PositiveId, session: Session, actor: Actor, people: Roster, now: Now) -> dict:
    return await guarded(space.launch_project(session, project_id, actor, people, now))


@router.post("/projects/{project_id}/close", dependencies=Limited)
async def close(project_id: PositiveId, body: Reason, session: Session, actor: Actor, people: Roster) -> dict:
    await guarded(space.close_project(session, project_id, actor, people, body.text))
    return {"ok": True}
