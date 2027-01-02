"""Shared working space of the 2027 leadership: own area, tasks and requests to each other, projects.

Everything is an ordinary ``Task`` (so «Мои задачи», reminders and statistics keep working) marked with a
unit in ``audience_filter_json``. A task given to a unit follows its current lead: when the seat changes
hands, ``route`` moves the open work. Personal tasks belong to a position and never enter the feed.
"""
from __future__ import annotations

import secrets
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.database.models import Department, Direction, Event, Project, Task, TaskParticipant, TaskSubmission, User
from app.database.recruitment_2027 import RecruitmentDelivery
from app.services.activity_scoring_service import score_task_completion
from app.services.audit_service import audit
from app.services.goals_2027 import eligible, utc
from app.services.goals_2027_plan import END, POSITIONS, START, YEREVAN
from app.utils.constants import EventStatus, ProjectStatus, Role, TaskStatus


class SpaceError(ValueError):
    """The message is shown to the leader as is."""


class SpaceDenied(PermissionError):
    pass


@dataclass(frozen=True)
class Unit:
    title: str
    seats: tuple[str, ...]          # the first occupied seat leads the unit
    department: str | None = None


UNITS: dict[str, Unit] = {
    "projects": Unit("Проектная деятельность", ("projects", "projects_dep"), department="Проектная деятельность"),
    "external": Unit("Внешние связи", ("external", "external_dep"), department="Внешние связи"),
    "community": Unit("Развитие сообщества", ("community", "community_dep"), department="Развитие сообщества"),
    "press": Unit("Пресс-служба", ("press",)),
    "people": Unit("Кадровое развитие", ("people",)),
    "secretary": Unit("Секретарь Совета", ("secretary",)),
    "legal": Unit("Правовая помощь", ("chair",)),
    "deputy": Unit("Заместитель председателя", ("deputy",)),
    "chair": Unit("Председатель", ("chair",)),
}
# Directions were abolished on 24.12.2026: their open work belongs to the departments.
RETIRED = {"media": "press", "culture": "projects", "leadership": "people", "interactive": "projects",
           "social": "community", "international": "external"}
RETIRED_NAMES = {"Медиа": "press", "Культура": "projects", "Лидерство": "people", "Интерактив": "projects",
                 "Социальные инициативы": "community", "Международное направление": "external"}
AUTHORS = {"projects", "projects_dep", "chair", "deputy"}
HEADS = {"chair", "deputy"}
OPEN = (TaskStatus.NEW, TaskStatus.IN_PROGRESS, TaskStatus.REVIEW, TaskStatus.OVERDUE)
STATUS = {TaskStatus.NEW: "Новая", TaskStatus.IN_PROGRESS: "В работе", TaskStatus.REVIEW: "Ждёт проверки",
          TaskStatus.OVERDUE: "Просрочена", TaskStatus.COMPLETED: "Готово", TaskStatus.CANCELLED: "Отменена",
          TaskStatus.PUBLISHED: "Открыта для участников"}
HISTORY = timedelta(days=14)
UNIT = Task.audience_filter_json["unit"].as_string()
POSITION = Task.audience_filter_json["position"].as_string()


def holders(people: dict[int, list[str]]) -> dict[str, int]:
    return {seat: uid for uid, seats in people.items() for seat in seats}


def lead_of(unit: str, seats: dict[str, int]) -> int | None:
    return next((seats[seat] for seat in UNITS[unit].seats if seat in seats), None)


def my_units(uid: int, people: dict[int, list[str]]) -> set[str]:
    seats = holders(people)
    return {key for key, item in UNITS.items()
            if lead_of(key, seats) == uid or set(item.seats) & set(people.get(uid, []))}


def scope(task: Task) -> dict:
    return task.audience_filter_json or {}


def mark(task: Task, **changes) -> None:
    """JSON columns are saved only when a new object is assigned."""
    task.audience_filter_json = {k: v for k, v in {**scope(task), **changes}.items() if v is not None}


def name_of(user: User | None) -> str | None:
    return f"{user.first_name} {user.last_name or ''}".strip() if user else None


def due_text(value: datetime | None) -> str:
    return f"{utc(value).astimezone(YEREVAN):%d.%m.%Y в %H:%M} по Еревану" if value else "не указан"


LOG_LIMIT = 40
CAPTION = 1000
# A photo or a document may come with these; the file itself stays in Telegram, the task keeps its id.
WITH_FILE = ("comment", "done", "return")
PING_PAUSE = timedelta(hours=3)


def note(task: Task, uid: int, kind: str, text: str, now: datetime, file: dict | None = None) -> None:
    """The conversation inside the task: results, returns, dates and plain messages in one line."""
    entry = {"by": uid, "at": utc(now).isoformat(), "kind": kind, **({"text": text} if text else {}),
             **({"file": {**file, "key": secrets.token_hex(6)}} if file else {})}
    mark(task, log=[*scope(task).get("log", []), entry][-LOG_LIMIT:])


def can_finish(task: Task, uid: int) -> bool:
    return (task.assignee_id == uid and task.status in OPEN and task.status != TaskStatus.REVIEW
            and not (scope(task).get("kind") == "request" and task.status == TaskStatus.NEW))


def checker(task: Task, people: dict[int, list[str]]) -> int | None:
    """The author checks the result. Work a leader gave to themselves is checked by the deputy or chair."""
    seats, doer = holders(people), task.assignee_id
    if task.creator_id != doer and task.creator_id in people:
        return task.creator_id
    return seats.get("chair") if doer == seats.get("deputy") else seats.get("deputy") or seats.get("chair")


QUICK = {"accept": "Беру в работу", "approve": "Принять результат", "move_yes": "Согласиться на новый срок"}


def buttons(user: User, task: Task | None, quick: str | None) -> dict:
    """One tap in the chat for a plain «yes», everything else opens the exact task in the Mini App.

    The step number is part of the button, so a tap under an old message never accepts a newer result.
    """
    leader = user.role not in (Role.PARTICIPANT, Role.ACTIVIST)
    path = "space" if leader else "tasks"
    rows = []
    involved = task and user.id in (task.assignee_id, task.creator_id, *scope(task).get("team", []))
    if task and quick and leader:
        rows.append([{"text": QUICK[quick], "style": "success",
                      "callback_data": f"space:{quick}:{task.id}:{int(scope(task).get('step', 0))}"}])
    if task and task.status in OPEN and (quick or involved):
        # An answer in one message, without leaving the chat.
        reply = [{"text": "Написать", "callback_data": f"space:say:{task.id}"}]
        if can_finish(task, user.id):
            reply.insert(0, {"text": "Сдать результат", "style": "success", "callback_data": f"space:done:{task.id}"})
        rows.append(reply)
    label = "Открыть задание" if task else "Открыть пространство руководителей"
    rows.append([{"text": label, "app": f"{path}/{task.id}" if task else path, **({} if rows else {"style": "primary"})}])
    return {"buttons": rows}


async def tell(session: AsyncSession, uid: int | None, key: str, text: str, actor_id: int | None = None,
               task: Task | None = None, quick: str | None = None, payload: dict | None = None,
               file: dict | None = None) -> None:
    """One private message through the once-only outbox. Nobody is told about their own action."""
    if not uid or uid == actor_id:
        return
    from app.services.recruitment_2027 import queue_message
    key = f"space:{key}:{uid}"
    user = await session.get(User, uid)
    if user is None or user.is_blocked or user.is_archived or await session.scalar(
            select(RecruitmentDelivery.id).where(RecruitmentDelivery.delivery_key == key)):
        return
    payload = payload or buttons(user, task, quick)
    if task and actor_id:
        payload = {**payload, "task": task.id, "from": actor_id}
    if file:
        attached = {"file": {"type": file["type"], "id": file["id"]}}
        if len(text) > CAPTION:
            # Telegram allows 1024 characters under an attachment: a long text goes first, the file follows.
            queue_message(session, key, user, "space", text, payload=payload)
            key, text, payload = f"{key}:file", "Файл к сообщению выше", {
                k: payload[k] for k in ("task", "from") if k in payload}
        payload = {**payload, **attached}
    queue_message(session, key, user, "space", text, payload=payload)


async def not_delivered(session: AsyncSession, row: RecruitmentDelivery) -> None:
    """Telegram refused the message: whoever wrote it learns this at once instead of waiting for an answer."""
    data = row.payload or {}
    task, person = await session.get(Task, data.get("task") or 0), await session.get(User, row.user_id or 0)
    author = await session.get(User, data.get("from") or 0)
    if task is None or person is None or author is None:
        return
    await tell(session, author.id, f"undelivered:{task.id}:{person.id}",
               f"Сообщение не дошло: {name_of(person)}\n\n{task.title}\n\n"
               "Telegram не принял сообщение. Чаще всего это значит, что бот у человека закрыт. "
               "Напишите лично и попросите открыть бота и нажать «Старт». В приложении задание видно.",
               task=task)


async def unreached(session: AsyncSession) -> set[int]:
    """People whose latest leadership message was refused by Telegram."""
    latest = select(func.max(RecruitmentDelivery.id)).where(
        RecruitmentDelivery.kind == "space", RecruitmentDelivery.status.in_(("sent", "failed"))
    ).group_by(RecruitmentDelivery.user_id)
    return set(await session.scalars(select(RecruitmentDelivery.user_id).where(
        RecruitmentDelivery.id.in_(latest), RecruitmentDelivery.status == "failed")))


def set_reminder(task: Task, people: dict[int, list[str]]) -> None:
    """Seat holders get the 2027 digest. Everyone else, and dates outside it, use the ordinary reminder."""
    digest = task.assignee_id in people and not scope(task).get("team") and task.deadline and START <= utc(task.deadline).astimezone(
        YEREVAN).date() <= END
    task.remind_at = utc(task.deadline) - timedelta(days=1) if task.deadline and not digest else None
    task.reminder_count = 0


async def retire_areas(session: AsyncSession) -> None:
    """Move tasks and project drafts of abolished directions to the departments. Repeating it changes nothing."""
    for task in await session.scalars(select(Task).where(UNIT.in_(RETIRED))):
        unit = RETIRED[scope(task)["unit"]]
        mark(task, unit=unit)
        task.department_id, task.direction_id = await department_of(session, unit), None
    for project in await session.scalars(select(Project).where(
            Project.form_data["space"].is_not(None), Project.status == ProjectStatus.DRAFT)):
        data = space_project(project)
        if not data or not any(p["unit"] in RETIRED for p in data["parts"]):
            continue
        parts: dict[str, dict] = {}
        for part in data["parts"]:
            unit = RETIRED.get(part["unit"], part["unit"])
            same = parts.get(unit)
            parts[unit] = {"unit": unit, "what": f"{same['what']}\n{part['what']}" if same else part["what"],
                           "deadline": min(same["deadline"], part["deadline"]) if same else part["deadline"]}
        project.form_data = {**project.form_data, "space": {**data, "parts": list(parts.values())}}


async def route(session: AsyncSession, people: dict[int, list[str]], chair: int | None) -> int:
    """Open unit and position tasks follow whoever holds the seat now."""
    seats = holders(people)
    received: dict[int, list[Task]] = {}
    for task in await session.scalars(select(Task).where(UNIT.is_not(None), Task.status.in_(OPEN))
                                      .order_by(Task.deadline, Task.id)):
        data = scope(task)
        if data.get("via") == "seat":
            target = seats.get(data.get("seat"))
        elif data.get("via") == "lead" and data["unit"] in UNITS:
            target = lead_of(data["unit"], seats)
        else:
            continue
        if target == task.assignee_id:
            continue
        task.assignee_id = target
        set_reminder(task, people)
        if target and target != task.creator_id:
            received.setdefault(target, []).append(task)
    for uid, tasks in received.items():
        if len(tasks) == 1:
            await announce(session, tasks[0], None)
        else:
            lines = "\n".join(f"• {t.title} — до {utc(t.deadline).astimezone(YEREVAN):%d.%m}" if t.deadline
                              else f"• {t.title}" for t in tasks[:20])
            more = f"\nИ ещё {len(tasks) - 20}." if len(tasks) > 20 else ""
            await tell(session, uid, f"batch:{min(t.id for t in tasks)}-{max(t.id for t in tasks)}",
                       f"Вам переданы задачи: {len(tasks)}\n\n{lines}{more}")
    await session.flush()
    return sum(map(len, received.values()))


async def announce(session: AsyncSession, task: Task, actor_id: int | None) -> None:
    data = scope(task)
    author = name_of(await session.get(User, task.creator_id))
    head = "Новый запрос" if data.get("kind") == "request" else "Новая задача"
    await tell(session, task.assignee_id, f"new:{task.id}",
               f"{head} · {UNITS[data['unit']].title}\n\n{task.title}\n{task.description}\n\n"
               f"От: {author}\nСрок: {due_text(task.deadline)}"[:3500], actor_id, task,
               "accept" if data.get("kind") == "request" and task.status == TaskStatus.NEW else None)


async def department_of(session: AsyncSession, unit: str) -> int | None:
    from app.services.department_chats import team_name
    title = UNITS[unit].department
    rows = await session.execute(select(Department.id, Department.name)) if title else ()
    return next((did for did, name in rows if team_name(name) == team_name(title)), None)


async def create_task(session: AsyncSession, actor: User, people: dict[int, list[str]], now: datetime, *,
                      unit: str, title: str, description: str, deadline: datetime | None, kind: str = "task",
                      person_id: int | None = None, seat: str | None = None, project_id: int | None = None,
                      points: int = 0, places: int | None = None, daily: bool = False) -> Task:
    seats = holders(people)
    head = bool(HEADS & set(people[actor.id]))
    if unit not in UNITS:
        raise SpaceError("Выберите, кому отправить.")
    if deadline and utc(deadline) <= utc(now):
        raise SpaceError("Срок должен быть в будущем.")
    if kind == "task" and not deadline:
        raise SpaceError("Укажите срок задачи.")
    if seat:
        if not head:
            raise SpaceDenied("Личные задачи ставят Давид и Елена.")
        if seat not in UNITS[unit].seats or kind != "task" or person_id:
            raise SpaceError("Эта должность не относится к выбранному подразделению.")
        via, target = "seat", seats.get(seat)
    elif person_id:
        # A leader shares out work inside their own area; other areas get it through their lead.
        if not head and unit not in my_units(actor.id, people):
            raise SpaceDenied("Людям другого подразделения задачи раздаёт его руководитель.")
        if not await session.scalar(select(User.id).where(User.id == person_id, *eligible())):
            raise SpaceError("Выберите действующего участника.")
        via, target = "person", person_id
    else:
        via, target = "lead", lead_of(unit, seats)
    if points and (not head or seat or kind != "task"):
        raise SpaceError("Баллы указывают Давид и Елена, и только для общей задачи.")
    if places and seat:
        raise SpaceError("Личную задачу выполняет один человек.")
    project = await session.get(Project, project_id) if project_id else None
    if project_id and (project is None or not space_project(project) or project.status != ProjectStatus.IN_PROGRESS):
        raise SpaceError("Проект ещё не запущен.")
    department_id = await department_of(session, unit)
    task = Task(creator_id=actor.id, assignee_id=target, title=title, description=description or title,
                deadline=utc(deadline) if deadline else None, status=TaskStatus.NEW, task_type="private", points=points,
                max_participants=places,
                department_id=department_id, project_id=project_id,
                audience_filter_json={"unit": unit, "kind": kind, "via": via, **({"seat": seat} if seat else {}),
                                      **({"daily": True} if daily else {})})
    set_reminder(task, people)
    session.add(task)
    await session.flush()
    await announce(session, task, actor.id)
    await audit(session, actor_id=actor.id, action="leader_space.created", entity_type="task", entity_id=task.id,
                new_value={"unit": unit, "kind": kind})
    return task


def address(target: int, people: dict[int, list[str]], unit: str | None = None) -> tuple[str | None, str | None]:
    """The area and position through which a leader receives work: their own first, then the one they lead.

    Someone with several positions can be addressed by area, so the work stays with the right seat.
    """
    seats, mine = holders(people), people.get(target, [])
    options = [(key, seat) for seat in mine for key, item in UNITS.items()
               if seat in item.seats and unit in (None, key)]
    options.sort(key=lambda o: (o[0] != o[1], lead_of(o[0], seats) != target))
    return options[0] if options else (None, None)


def reachable(uid: int, target: int, people: dict[int, list[str]], area: str | None = None) -> bool:
    """A department deputy gets work from the head of that department, Давид or Елена."""
    unit, _ = address(target, people, area)
    return unit is not None and (lead_of(unit, holders(people)) == target or bool(HEADS & set(people[uid]))
                                 or unit in my_units(uid, people))


async def give(session: AsyncSession, actor: User, people: dict[int, list[str]], now: datetime, *,
               people_ids: list[int], units: list[str], title: str, text: str, deadline: datetime | None,
               kind: str = "task", personal: bool = False, points: int = 0, places: int | None = None,
               unit: str | None = None, daily: bool = False) -> list[Task]:
    """One form for everyone: a separate task for each leader, vacant area or member. All or nothing."""
    targets: list[dict] = []
    seats = holders(people)
    for key in dict.fromkeys(units):
        if key not in UNITS:
            raise SpaceError("Выберите, кому отправить.")
        targets.append({"unit": key, **({"seat": UNITS[key].seats[0]} if personal else {})})
    for uid in dict.fromkeys(people_ids):
        if uid not in people:
            if personal:
                raise SpaceError("Лично, без общей ленты, можно поставить задачу только руководителю.")
            targets.append({"unit": unit or next((k for k in UNITS if k in my_units(actor.id, people)), ""),
                            "person_id": uid})
            continue
        chosen = unit if address(uid, people, unit)[0] else None
        if not reachable(actor.id, uid, people, chosen):
            raise SpaceDenied("Этому заместителю задачи даёт его руководитель.")
        area, seat = address(uid, people, chosen)
        targets.append({"unit": area, **({"seat": seat} if personal else
                                         {} if lead_of(area, seats) == uid else {"person_id": uid})})
    if not targets:
        raise SpaceError("Выберите, кому отправить.")
    return [await create_task(session, actor, people, now, title=title, description=text, deadline=deadline,
                              kind=kind, points=points, places=places, daily=daily, **target) for target in targets]


def rights(uid: int, people: dict[int, list[str]]) -> list[str]:
    """What the position allows, in plain words. Built from the same sets that the checks use."""
    roles = set(people.get(uid, []))
    result = []
    if HEADS & roles:
        result += ["Даёт задачи всем и лично", "Принимает результаты и назначает баллы",
                   "Запускает проекты" if "chair" in roles else "Запускает проекты без расходов"]
    else:
        areas = [UNITS[k].title for k in UNITS if k in my_units(uid, people)]
        result += [f"Ведёт: {', '.join(areas)}"] if areas else []
        result += ["Даёт задачи своим людям и руководителям", "Принимает результаты по своим задачам"]
        if AUTHORS & roles:
            result.append("Предлагает проекты")
    if {"secretary", "chair"} & roles:
        result.append("Ведёт протоколы Совета")
    return result


def on_board(task: Task, now: datetime) -> bool:
    """Is the task in the leadership space now: open, or closed not long ago. The same rule as in ``board``."""
    return task.status in OPEN or (task.status in (TaskStatus.COMPLETED, TaskStatus.CANCELLED)
                                   and utc(task.updated_at) >= utc(now) - HISTORY)


def adds_to_result(task: Task, uid: int, now: datetime) -> bool:
    """The other photos of an album whose first photo has just closed the task."""
    last = next((e for e in reversed(scope(task).get("log", [])) if e["kind"] == "done"), None)
    return bool(task.status == TaskStatus.COMPLETED and last and last["by"] == uid
                and utc(now) - datetime.fromisoformat(last["at"]) < timedelta(minutes=5))


def actions(task: Task, uid: int, people: dict[int, list[str]]) -> list[str]:
    """What this person may do now. The same list drives the buttons and the server check."""
    data, status = scope(task), task.status
    if status not in OPEN:
        return []
    roles = set(people.get(uid, []))
    chair, head, mine = "chair" in roles, bool(HEADS & roles), task.assignee_id == uid
    author = task.creator_id == uid
    result = []
    if data.get("kind") == "request" and status == TaskStatus.NEW:
        if mine:
            result += ["accept", "decline"]
    elif can_finish(task, uid):
        result.append("done")
    if status == TaskStatus.REVIEW and (head or author) and (not mine or chair):
        result += ["approve", "return"]
    if task.deadline and status != TaskStatus.REVIEW:
        if author or head:
            result.append("move")
        elif mine and not data.get("move"):
            result.append("ask_move")
    if data.get("move") and (author or head) and data["move"].get("by") != uid:
        result += ["move_yes", "move_no"]
    if data.get("via") != "seat" and status != TaskStatus.REVIEW and (head or data.get("unit") in my_units(uid, people)):
        result.append("assign")
        if len(data.get("team", [])) < (task.max_participants or 0):
            result.append("team_add")
        if data.get("team"):
            result.append("team_remove")
    if (author or head) and not mine and task.assignee_id and status != TaskStatus.REVIEW:
        result += ["remind", "daily"]
    if author or head:
        result.append("cancel")
    return [*result, "comment"]


TALK = ("comment", "remind", "daily")


async def talk(session: AsyncSession, task: Task, action: str, actor: User, people: dict[int, list[str]],
               now: datetime, text: str, file: dict | None = None) -> None:
    """Messages and reminders change nothing in the work itself, so buttons already sent stay valid."""
    data, me = scope(task), name_of(actor)
    team = data.get("team", [])
    if action == "daily":
        mark(task, daily=None if data.get("daily") else True)
        await audit(session, actor_id=actor.id, action="leader_space.daily", entity_type="task", entity_id=task.id,
                    new_value={"daily": not data.get("daily")})
        await session.flush()
        return
    count = int(data.get("talk", 0)) + 1
    if action == "remind":
        last = data.get("pinged")
        if last and utc(now) - datetime.fromisoformat(last) < PING_PAUSE:
            at = datetime.fromisoformat(last).astimezone(YEREVAN)
            raise SpaceError(f"Уже напомнили в {at:%H:%M}. Следующее напоминание можно отправить через 3 часа после него.")
        mark(task, pinged=utc(now).isoformat())
        targets = {task.assignee_id, *team}
        message = f"{me} напоминает о задании\n\n{task.title}\nСрок: {due_text(task.deadline)}"
    else:
        if not text and not file:
            raise SpaceError("Напишите сообщение.")
        # Whoever wrote here before gets the answer too, if the task is still theirs to see.
        targets = {task.assignee_id, task.creator_id, *team, *(
            e["by"] for e in data.get("log", []) if e["kind"] == "comment")}
        targets = {uid for uid in targets if uid and visible(task, uid, people)}
        message = f"{me} · {task.title}\n\n{text}".strip()
    mark(task, talk=count)
    note(task, actor.id, action, text, now, file)
    for uid in targets:
        await tell(session, uid, f"{action}:{task.id}:{count}", message, actor.id, task, file=file)
    await audit(session, actor_id=actor.id, action=f"leader_space.{action}", entity_type="task", entity_id=task.id)
    await session.flush()


async def act(session: AsyncSession, task_id: int, action: str, actor: User, people: dict[int, list[str]],
              now: datetime, *, text: str = "", deadline: datetime | None = None,
              person_id: int | None = None, file: dict | None = None, album: bool = False) -> Task:
    task = await session.scalar(select(Task).where(Task.id == task_id, UNIT.is_not(None)).with_for_update()
                                .execution_options(populate_existing=True))
    if task is None or not visible(task, actor.id, people):
        raise SpaceError("Задача не найдена.")
    if action not in actions(task, actor.id, people) and not (
            album and action == "comment" and adds_to_result(task, actor.id, now)):
        raise SpaceDenied("Сейчас это действие недоступно. Обновите экран.")
    if file and action not in WITH_FILE:
        raise SpaceError("К этому действию файл не прикладывается.")
    team = scope(task).get("team", [])
    text, me, data = text.strip(), name_of(actor), scope(task)
    if action in TALK:
        await talk(session, task, action, actor, people, now, text, file)
        return task
    # Every step has its own message, so a repeated return or a second date request is not swallowed.
    step = int(data.get("step", 0)) + 1
    mark(task, step=step)
    key = f"{action}:{task.id}:{step}"
    old = task.status

    async def say(uid: int | None, name: str, message: str, actor_id: int | None = None, quick: str | None = None) -> None:
        await tell(session, uid, name, message, actor_id, task, quick, file=file)

    if action in ("decline", "return", "done", "ask_move") and not text and not file:
        raise SpaceError("Напишите, что сделано." if action == "done" else "Напишите пару слов почему.")
    if action in ("move", "ask_move") and (deadline is None or utc(deadline) <= utc(now)):
        raise SpaceError("Укажите новый срок в будущем.")
    if action == "accept":
        task.status = TaskStatus.IN_PROGRESS
        await say(task.creator_id, key, f"{me} берёт в работу ваш запрос: {task.title}", actor.id)
    elif action == "decline":
        task.status = TaskStatus.CANCELLED
        mark(task, answer=text)
        await say(task.creator_id, key, f"{me} не может взять запрос: {task.title}\n\n{text}", actor.id)
    elif action == "done":
        mark(task, answer=text or "Результат в файле", move=None)
        text = text or "результат в файле"
        if data.get("kind") == "request" or "chair" in people.get(actor.id, []):
            task.status = TaskStatus.COMPLETED
            await say(task.creator_id, key, f"Готово: {task.title}\n{me}: {text}", actor.id)
        else:
            task.status = TaskStatus.REVIEW
            await say(checker(task, people), key, f"Проверьте результат: {task.title}\n{me}: {text}", actor.id, "approve")
    elif action == "approve":
        await approve(session, task, actor)
        await say(task.assignee_id, key, f"Результат принят: {task.title}", actor.id)
        for uid in team:
            await say(uid, key, f"Результат принят: {task.title}"
                       + (f"\nНачислено баллов: {task.points}" if task.points else ""))
    elif action == "return":
        task.status = TaskStatus.IN_PROGRESS
        submission = await pending_submission(session, task)
        if submission:
            submission.status, submission.reviewed_by, submission.admin_comment = "needs_revision", actor.id, text
        await say(task.assignee_id, key, f"Нужно доработать: {task.title}\n\n{text}", actor.id)
    elif action == "ask_move":
        mark(task, move={"to": utc(deadline).isoformat(), "why": text, "by": actor.id})
        target = task.creator_id if task.creator_id in people else holders(people).get("chair")
        await say(target, key, f"{me} просит перенести срок: {task.title}\n"
                   f"Было: {due_text(task.deadline)}\nПросит: {due_text(deadline)}\n\n{text}", actor.id, "move_yes")
    elif action in ("move", "move_yes"):
        task.deadline = utc(deadline if action == "move" else datetime.fromisoformat(data["move"]["to"]))
        mark(task, move=None)
        if task.status == TaskStatus.OVERDUE and task.deadline > utc(now):
            task.status = TaskStatus.IN_PROGRESS
        set_reminder(task, people)
        for uid in {task.assignee_id, *team}:
            await say(uid, key, f"Новый срок: {task.title}\n{due_text(task.deadline)}", actor.id)
    elif action == "move_no":
        mark(task, move=None)
        await say(task.assignee_id, key, f"Срок остаётся прежним: {task.title}\n{due_text(task.deadline)}"
                   + (f"\n\n{text}" if text else ""), actor.id)
    elif action == "assign":
        if not person_id or not await session.scalar(select(User.id).where(User.id == person_id, *eligible())):
            raise SpaceError("Выберите действующего участника.")
        previous, task.assignee_id = task.assignee_id, person_id
        mark(task, via="person", move=None)
        set_reminder(task, people)
        await say(person_id, key, f"Вам передана задача · {UNITS[data['unit']].title}\n\n{task.title}\n"
                   f"{task.description}\n\nСрок: {due_text(task.deadline)}"[:3500], actor.id)
        await say(previous, key + ":from", f"Задачу «{task.title}» передали другому человеку.", actor.id)
    elif action == "team_add":
        if person_id in team or person_id == task.assignee_id:
            raise SpaceError("Этот человек уже в задаче.")
        if not person_id or not await session.scalar(select(User.id).where(User.id == person_id, *eligible())):
            raise SpaceError("Выберите действующего участника.")
        row = await membership(session, task, person_id)
        if row:
            row.status = "joined"
        else:
            session.add(TaskParticipant(task_id=task.id, user_id=person_id, status="joined"))
        mark(task, team=[*team, person_id])
        set_reminder(task, people)
        await say(person_id, key, f"Вы в команде задачи · {UNITS[data['unit']].title}\n\n{task.title}\n"
                   f"{task.description}\n\nСрок: {due_text(task.deadline)}"[:3300]
                   + (f"\nБаллы после проверки: {task.points}" if task.points else ""), actor.id)
    elif action == "team_remove":
        row = await membership(session, task, person_id) if person_id in team else None
        if row is None:
            raise SpaceError("Этого человека нет в команде.")
        row.status = "left"
        mark(task, team=[uid for uid in team if uid != person_id] or None)
        set_reminder(task, people)
        await say(person_id, key, f"Вы больше не в команде задачи: {task.title}", actor.id)
    elif action == "cancel":
        task.status = TaskStatus.CANCELLED
        mark(task, move=None)
        for uid in {task.assignee_id, *team}:
            await say(uid, key, f"Задача отменена: {task.title}", actor.id)
    moved = action in ("ask_move", "move", "move_yes")
    asked = deadline if action == "ask_move" else task.deadline
    who = name_of(await session.get(User, person_id)) if person_id and action in ("assign", "team_add", "team_remove") else None
    note(task, actor.id, action, "\n".join(filter(None, [f"До {due_text(asked)}" if moved else who, text])), now, file)
    await audit(session, actor_id=actor.id, action=f"leader_space.{action}", entity_type="task", entity_id=task.id,
                old_value={"status": str(old)}, new_value={"status": str(task.status)})
    await session.flush()
    return task


async def pending_submission(session: AsyncSession, task: Task) -> TaskSubmission | None:
    return await session.scalar(select(TaskSubmission).where(
        TaskSubmission.task_id == task.id, TaskSubmission.status == "pending")
        .order_by(TaskSubmission.id.desc()).limit(1).with_for_update())


async def approve(session: AsyncSession, task: Task, actor: User) -> None:
    """A result sent through the bot has its own card: close it together with the task."""
    submission = await pending_submission(session, task)
    if submission:
        submission.status, submission.reviewed_by = "approved", actor.id
    await pay(session, task, actor)
    task.status = TaskStatus.COMPLETED


async def membership(session: AsyncSession, task: Task, uid: int | None) -> TaskParticipant | None:
    return await session.scalar(select(TaskParticipant).where(
        TaskParticipant.task_id == task.id, TaskParticipant.user_id == uid))


async def pay(session: AsyncSession, task: Task, actor: User) -> int:
    """Each team member gets the full amount once; without a team, whoever did the work gets it."""
    if not task.points:
        return 0
    for uid in scope(task).get("team") or [task.assignee_id]:
        person = await session.get(User, uid) if uid else None
        if person:
            await score_task_completion(session, task, person, submission_id=None, approved_by_id=actor.id)
    return task.points


def visible(task: Task, uid: int, people: dict[int, list[str]]) -> bool:
    """A personal task: its holder, its author and, only when a decision is needed, the chair and deputy."""
    if scope(task).get("via") == "seat":
        return uid in (task.assignee_id, task.creator_id) or bool(
            HEADS & set(people.get(uid, [])) and (task.status == TaskStatus.REVIEW or scope(task).get("move")))
    return uid in people or uid == task.assignee_id or uid in scope(task).get("team", [])


def shown(file: dict | None) -> dict | None:
    """Telegram ids stay on the server: the screen gets a key that works only inside this task."""
    return {"key": file["key"], "name": file["name"], "image": file["type"] == "photo"} if file else None


async def find_file(session: AsyncSession, task_id: int, key: str, actor: User, people: dict[int, list[str]]) -> dict:
    task = await session.scalar(select(Task).where(Task.id == task_id, UNIT.is_not(None)))
    if task is not None and visible(task, actor.id, people):
        found = next((e["file"] for e in scope(task).get("log", []) if e.get("file") and e["file"]["key"] == key), None)
        if found:
            return found
        if key[:1] == "s" and key[1:].isdecimal():
            row = await session.scalar(select(TaskSubmission).where(
                TaskSubmission.id == int(key[1:]), TaskSubmission.task_id == task.id))
            if row and row.file_id:
                return {"type": "document", "id": row.file_id, "name": "Файл"}
    raise SpaceError("Файл не найден.")


async def check(session: AsyncSession, task_id: int, action: str, actor: User, people: dict[int, list[str]]) -> Task:
    """May this person do it now? Asked before a file is accepted, ``act`` decides again under a lock."""
    task = await session.scalar(select(Task).where(Task.id == task_id, UNIT.is_not(None)))
    if task is None or not visible(task, actor.id, people):
        raise SpaceError("Задача не найдена.")
    if action not in WITH_FILE or action not in actions(task, actor.id, people):
        raise SpaceDenied("Сейчас это действие недоступно. Обновите экран.")
    return task


async def conversation(session: AsyncSession, task_id: int, actor: User, people: dict[int, list[str]]) -> dict:
    """What was said and sent inside one task, oldest first. Results sent through «Задания» are included."""
    task = await session.scalar(select(Task).where(Task.id == task_id, UNIT.is_not(None)))
    if task is None or not visible(task, actor.id, people):
        raise SpaceError("Задача не найдена.")
    items = [{**e, "file": shown(e.get("file"))} for e in scope(task).get("log", [])]
    for row in await session.scalars(select(TaskSubmission).where(TaskSubmission.task_id == task.id)):
        items.append({"by": row.user_id, "at": utc(row.created_at).isoformat(), "kind": "done",
                      "text": row.text or "", "file": {"key": f"s{row.id}", "name": "Файл", "image": False} if row.file_id else None})
    names = {u.id: name_of(u) for u in await session.scalars(select(User).where(User.id.in_({e["by"] for e in items})))}
    return {"items": [{"at": e["at"], "kind": e["kind"], "text": e.get("text", ""), "file": e["file"], "who": names.get(e["by"]),
                       "me": e["by"] == actor.id} for e in sorted(items, key=lambda e: e["at"])]}


# --- Projects: a project and an event are one thing for the leader ---

def space_project(project: Project) -> dict | None:
    return (project.form_data or {}).get("space")


def can_launch(project: Project, uid: int, people: dict[int, list[str]]) -> bool:
    roles = set(people.get(uid, []))
    costs = (space_project(project) or {}).get("costs")
    return project.status == ProjectStatus.DRAFT and ("chair" in roles or ("deputy" in roles and not costs))


async def save_project(session: AsyncSession, actor: User, people: dict[int, list[str]], now: datetime, *,
                       title: str, description: str, day: date | None, at: time | None, place: str, costs: str,
                       parts: list[dict], project_id: int | None = None) -> Project:
    roles = set(people[actor.id])
    if not AUTHORS & roles:
        raise SpaceDenied("Проекты вносит руководитель проектной деятельности.")
    if not parts:
        raise SpaceError("Отметьте хотя бы один департамент или службу и напишите, что нужно сделать.")
    if len({p["unit"] for p in parts}) != len(parts) or any(p["unit"] not in UNITS for p in parts):
        raise SpaceError("Каждое подразделение указывается один раз.")
    if day and day < now.astimezone(YEREVAN).date():
        raise SpaceError("Дата проекта уже прошла.")
    if any(utc(p["deadline"]) <= utc(now) for p in parts):
        raise SpaceError("Срок каждой части должен быть в будущем.")
    if project_id:
        project = await session.get(Project, project_id, with_for_update=True, populate_existing=True)
        if project is None or not space_project(project) or project.status != ProjectStatus.DRAFT:
            raise SpaceError("Запущенный проект уже не меняется здесь: добавьте в него задачу.")
    else:
        project = Project(author_id=actor.id, status=ProjectStatus.DRAFT)
        session.add(project)
    project.title, project.short_description = title, description
    project.proposed_date, project.proposed_time = day, at
    project.department_id = await department_of(session, "projects")
    rev = int((space_project(project) or {}).get("rev", 0)) + 1
    project.form_data = {"idea": title, "space": {
        "place": place, "costs": costs, "rev": rev,
        "parts": [{"unit": p["unit"], "what": p["what"], "deadline": utc(p["deadline"]).isoformat()} for p in parts]}}
    await session.flush()
    seats = holders(people)
    for seat in ("chair",) if costs else ("deputy", "chair"):
        await tell(session, seats.get(seat), f"project:{project.id}:{rev}",
                   f"Проект ждёт запуска: {title}\nВнёс(ла): {name_of(actor)}"
                   + (f"\nРасходы: {costs}" if costs else ""), actor.id)
    await audit(session, actor_id=actor.id, action="leader_space.project_saved", entity_type="project",
                entity_id=project.id, new_value={"parts": len(parts), "costs": bool(costs)})
    return project


async def launch_project(session: AsyncSession, project_id: int, actor: User, people: dict[int, list[str]],
                         now: datetime) -> dict:
    project = await session.get(Project, project_id, with_for_update=True, populate_existing=True)
    data = space_project(project) if project else None
    if not data or project.status != ProjectStatus.DRAFT:
        raise SpaceError("Проект уже запущен или закрыт.")
    if not can_launch(project, actor.id, people):
        raise SpaceDenied("Проект с расходами запускает только Давид." if data.get("costs")
                          else "Проект запускают Давид или Елена.")
    if any(datetime.fromisoformat(p["deadline"]) <= utc(now) for p in data["parts"]):
        raise SpaceError("У части проекта срок уже прошёл. Измените проект и запустите снова.")
    project.status = ProjectStatus.IN_PROGRESS
    await session.flush()
    author = await session.get(User, project.author_id)
    # The author stays responsible for the parts even if another person pressed «Запустить».
    creator = author if author and author.id in people else actor
    for part in data["parts"]:
        await create_task(session, creator, people, now, unit=part["unit"],
                          title=f"{project.title}: {UNITS[part['unit']].title}"[:255], description=part["what"],
                          deadline=datetime.fromisoformat(part["deadline"]), project_id=project.id)
    event = None
    if project.proposed_date:
        event = Event(title=project.title, description=project.short_description, event_date=project.proposed_date,
                      event_time=project.proposed_time or time(12), location=data.get("place") or "", format="Событие",
                      points_for_visit=0, project_id=project.id, department_id=project.department_id,
                      responsible_id=creator.id, status=EventStatus.DRAFT, created_by=actor.id)
        session.add(event)
        await session.flush()
    await tell(session, project.author_id, f"launched:{project.id}",
               f"Проект запущен: {project.title}\nЗадачи департаментам отправлены."
               + ("\nВ Афише создан черновик, его публикуют Давид или Елена." if event else ""), actor.id)
    await audit(session, actor_id=actor.id, action="leader_space.project_launched", entity_type="project",
                entity_id=project.id, new_value={"event_id": event.id if event else None})
    return {"id": project.id, "event_id": event.id if event else None}


async def close_project(session: AsyncSession, project_id: int, actor: User, people: dict[int, list[str]],
                        text: str) -> None:
    """Decline a draft. A launched project is finished in the ordinary project flow."""
    project = await session.get(Project, project_id, with_for_update=True, populate_existing=True)
    if project is None or not space_project(project) or project.status != ProjectStatus.DRAFT:
        raise SpaceError("Проект уже запущен или закрыт.")
    if not HEADS & set(people[actor.id]) and project.author_id != actor.id:
        raise SpaceDenied("Отклонить проект могут Давид или Елена.")
    if project.author_id != actor.id and not text.strip():
        raise SpaceError("Напишите пару слов почему.")
    project.status, project.admin_comment = ProjectStatus.CANCELLED, text.strip() or None
    await tell(session, project.author_id, f"closed:{project.id}",
               f"Проект не запущен: {project.title}\n\n{text.strip()}", actor.id)
    await audit(session, actor_id=actor.id, action="leader_space.project_closed", entity_type="project",
                entity_id=project.id)


# --- Read model ---

def is_late(task: Task, now: datetime) -> bool:
    return bool(task.status == TaskStatus.OVERDUE or (task.deadline and utc(task.deadline) < utc(now)
                and task.status in (TaskStatus.NEW, TaskStatus.IN_PROGRESS)))


async def board(session: AsyncSession, settings: Settings, actor: User, people: dict[int, list[str]],
                now: datetime) -> dict:
    seats, roles, mine = holders(people), set(people[actor.id]), my_units(actor.id, people)
    departments = {did: key for key in UNITS if UNITS[key].department
                   for did in [await department_of(session, key)] if did}
    directions = {did: RETIRED_NAMES[name] for did, name in await session.execute(
        select(Direction.id, Direction.name).where(Direction.name.in_(RETIRED_NAMES)))}
    fresh = utc(now) - HISTORY
    tasks = [t for t in await session.scalars(
        select(Task).where(
            or_(UNIT.is_not(None), Task.department_id.is_not(None), Task.direction_id.is_not(None)),
            or_(Task.status.in_(OPEN),
                # An open call past its deadline takes no more people: it is history, not work.
                (Task.status == TaskStatus.PUBLISHED) & or_(Task.deadline.is_(None), Task.deadline > utc(now)),
                (Task.status == TaskStatus.COMPLETED) & (Task.updated_at >= fresh),
                (Task.status == TaskStatus.CANCELLED) & UNIT.is_not(None) & (Task.updated_at >= fresh)))
        .order_by(Task.id.desc()).limit(400)) if visible(t, actor.id, people)]
    # Half-year tasks of a position belong to no area. Their holder, Давид and Елена see them here, others do not.
    tasks += await session.scalars(select(Task).where(
        UNIT.is_(None), Task.department_id.is_(None), Task.direction_id.is_(None), Task.status.in_(OPEN),
        POSITION.is_not(None), Task.assignee_id.in_(people if HEADS & roles else [actor.id]))
        .order_by(Task.deadline, Task.id))
    projects = [p for p in await session.scalars(
        select(Project).where(Project.form_data["space"].is_not(None),
                              Project.status.in_([ProjectStatus.DRAFT, ProjectStatus.IN_PROGRESS]))
        .order_by(Project.id.desc()).limit(100)) if space_project(p)]
    wanted = {t.assignee_id for t in tasks} | {t.creator_id for t in tasks} | set(people) | {
        uid for t in tasks for uid in scope(t).get("team", [])} | {
        p.author_id for p in projects}
    names = {uid: f"{first} {last or ''}".strip() for uid, first, last in await session.execute(
        select(User.id, User.first_name, User.last_name).where(User.id.in_(wanted - {None})))}

    silent = await unreached(session)

    def row(task: Task) -> dict:
        data = scope(task)
        known = data.get("unit") in UNITS
        unit = data["unit"] if known else directions.get(task.direction_id) or departments.get(task.department_id)
        late = is_late(task, now)
        move = data.get("move")
        return {"id": task.id, "title": task.title, "text": task.description, "unit": unit,
                "kind": data.get("kind", "task"), "personal": data.get("via") == "seat",
                "position": bool(data.get("position")) and not known, "native": known,
                "who": names.get(task.assignee_id), "who_id": task.assignee_id, "author": names.get(task.creator_id),
                "for_me": task.assignee_id == actor.id, "from_me": task.creator_id == actor.id,
                "unreached": task.assignee_id in silent and task.status in OPEN,
                "due": utc(task.deadline).isoformat() if task.deadline else None, "late": late,
                "open": task.status in OPEN, "status": "Просрочена" if late else STATUS[task.status],
                "points": task.points if known else 0, "places": task.max_participants if known else None,
                "team": [{"id": uid, "name": names.get(uid)} for uid in data.get("team", [])],
                "answer": data.get("answer"), "daily": bool(data.get("daily")), "pinged": data.get("pinged"),
                "replies": sum(e["kind"] == "comment" for e in data.get("log", [])), "project": task.project_id,
                "move": {"to": move["to"], "why": move["why"]} if move else None,
                "actions": actions(task, actor.id, people) if known else []}

    def leader(uid: int) -> dict:
        theirs = [t for t in tasks if t.assignee_id == uid and t.status in OPEN]
        return {"id": uid, "name": names.get(uid), "me": uid == actor.id, "unreached": uid in silent,
                "posts": [POSITIONS[s][0].split(" — ")[0] for s in people[uid]],
                # A short label: «Внешние связи», «Заместитель, Внешние связи».
                "area": ("Заместитель, " if people[uid][0].endswith("_dep") else "") + UNITS[address(uid, people)[0]].title,
                "units": [k for k, item in UNITS.items() if set(item.seats) & set(people[uid])],
                "rights": rights(uid, people), "can_give": reachable(actor.id, uid, people),
                "review": sum(t.status == TaskStatus.REVIEW for t in theirs),
                "late": sum(is_late(t, now) for t in theirs), "open": len(theirs)}

    order = list(POSITIONS)
    return {
        "leaders": [leader(uid) for uid in sorted(people, key=lambda u: min(order.index(s) for s in people[u]))],
        "vacant": [{"unit": next((k for k, item in UNITS.items() if seat in item.seats), None),
                    "title": POSITIONS[seat][0]} for seat in order if seat not in seats],
        "units": [{"key": key, "title": item.title, "mine": key in mine, "lead": names.get(lead_of(key, seats)),
                   "seats": [s for s in item.seats if s != "chair"]}
                  for key, item in UNITS.items()],
        "tasks": [row(t) for t in tasks],
        "projects": [{"id": p.id, "title": p.title, "text": p.short_description, "author": names.get(p.author_id),
                      "day": p.proposed_date, "time": f"{p.proposed_time:%H:%M}" if p.proposed_time else None,
                      "place": space_project(p).get("place"), "costs": space_project(p).get("costs"),
                      "parts": space_project(p)["parts"], "launched": p.status == ProjectStatus.IN_PROGRESS,
                      "can_launch": can_launch(p, actor.id, people),
                      "can_edit": p.status == ProjectStatus.DRAFT and bool(AUTHORS & roles),
                      "can_close": p.status == ProjectStatus.DRAFT and (bool(HEADS & roles) or p.author_id == actor.id)}
                     for p in projects],
        "can": {"project": bool(AUTHORS & roles), "personal": bool(HEADS & roles)},
    }
