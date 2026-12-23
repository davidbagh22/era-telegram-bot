"""Read models shared by the leadership screen and the participant home."""
from collections import defaultdict
from datetime import date, datetime, time, timedelta, timezone

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.database.goals_2027_models import ConfirmedOutcome, LeadershipAssessment, LeadershipSeat
from app.database.media_models import MediaContentItem
from app.database.models import (
    AuditLog, Department, Direction, LeadershipReport, Office, PortfolioItem, Project, ProjectMember,
    Task, TaskSubmission, User, UserOffice,
)
from app.database.partners import Partner, PartnerInitiative
from app.services.appointments_2027 import within_term
from app.services.goals_2027_calendar import task_reminders, upcoming
from app.services.goals_2027_plan import BASELINE, END, GOALS, POSITIONS, PROGRESS, START, WEIGHTS, YEREVAN
from app.services.leadership_permission_service import is_assignment_active
from app.utils.constants import ApplicationStatus, ProjectStatus, TaskStatus


def utc(value: datetime) -> datetime:
    # SQLite drops timezone info from UTC timestamps.
    return value.astimezone(timezone.utc) if value.tzinfo else value.replace(tzinfo=timezone.utc)


def midnight(day: date) -> datetime:
    return datetime.combine(day, time.min, YEREVAN).astimezone(timezone.utc)


def eligible():
    return (
        User.application_status == ApplicationStatus.APPROVED,
        User.is_blocked.is_(False), User.is_archived.is_(False),
    )


async def seat_links(session: AsyncSession, settings: Settings) -> dict[str, int]:
    links = dict(settings.goals_2027_appointments)
    for seat in await session.scalars(select(LeadershipSeat).execution_options(populate_existing=True)):
        links.pop(seat.position, None)
        if seat.chair_id == settings.era_chair_user_id and seat.appointment_id:
            links[seat.position] = seat.appointment_id
    return links


async def appointment_choices(session: AsyncSession, chair_id: int, today: date) -> list[dict]:
    rows = await session.execute(
        select(UserOffice, Office.title, User.first_name, User.last_name)
        .join(Office, Office.id == UserOffice.office_id).join(User, User.id == UserOffice.user_id)
        .where(UserOffice.appointed_by == chair_id, Office.is_active.is_(True),
               UserOffice.is_active.is_(True), *eligible())
        .order_by(Office.title, User.first_name, UserOffice.id)
    )
    return [{"id": a.id, "label": f"{first} {last or ''} · {office} · №{a.id}"}
            for a, office, first, last in rows if is_assignment_active(a, today=today)]


async def roster(session: AsyncSession, settings: Settings, today: date) -> dict[int, list[str]]:
    """Explicit appointment IDs prevent a renamed office or legacy role granting access."""
    chair = settings.era_chair_user_id
    if not chair:
        return {}
    result = defaultdict(list)
    if await session.scalar(select(User.id).where(User.id == chair, *eligible())):
        result[chair].append("chair")
    mapping = await seat_links(session, settings)
    if not mapping:
        return dict(result)
    rows = await session.scalars(
        select(UserOffice).join(Office, Office.id == UserOffice.office_id)
        .join(User, User.id == UserOffice.user_id)
        .where(UserOffice.id.in_(list(mapping.values())), UserOffice.appointed_by == chair,
               Office.is_active.is_(True), *eligible())
        .execution_options(populate_existing=True)
    )
    for row in rows:
        keys = [key for key, value in mapping.items() if value == row.id]
        if len(keys) != 1 or keys[0] == "chair" or keys[0] not in POSITIONS:
            continue
        # A stale term or ended appointment never keeps 2027 access, whatever the old link says.
        if is_assignment_active(row, today=today) and within_term(keys[0], row.starts_at, today):
            result[row.user_id].append(keys[0])
    return dict(result)


# The source, not an editable total, is the unit of confirmation.
SOURCES = {
    "projects": (Project, Project.status == ProjectStatus.COMPLETED),
    "initiatives": (PartnerInitiative, PartnerInitiative.opportunity_type == "external"),
    "partners": (Partner, Partner.is_active.is_(True) & Partner.is_archived.is_(False)),
    "international": (PartnerInitiative, (PartnerInitiative.category == "international")
                      & (PartnerInitiative.opportunity_type == "external")),
    "reach": (MediaContentItem, MediaContentItem.status == "published"),
}


async def confirmed_totals(session: AsyncSession, day: date, *, public: bool) -> dict[str, int]:
    result = {}
    for key, (model, valid) in SOURCES.items():
        if public and key not in BASELINE:
            continue
        query = (
            select(func.sum(ConfirmedOutcome.amount)).select_from(ConfirmedOutcome)
            .join(model, model.id == ConfirmedOutcome.source_id)
            .where(ConfirmedOutcome.kind == key, valid, ConfirmedOutcome.occurred_on.between(START, day))
        )
        result[key] = int(await session.scalar(query) or 0)
    return result


async def first_leads(session: AsyncSession, until: datetime) -> dict[int, datetime]:
    """First *confirmed* leadership in the complete history, before filtering H1.
    Do not infer leadership from authorship, attendance or generic membership.
    """
    query = (
        select(ProjectMember.user_id, func.min(ProjectMember.contribution_confirmed_at))
        .join(Project, Project.id == ProjectMember.project_id)
        .where(
            Project.status.in_([ProjectStatus.IN_PROGRESS, ProjectStatus.COMPLETED]),
            ProjectMember.contribution_status == "confirmed",
            ProjectMember.contribution_confirmed_by.is_not(None),
            ProjectMember.contribution_confirmed_at < until,
            func.trim(ProjectMember.contribution_role_title).in_(
                ["Руководитель проекта", "руководитель проекта"]
            ),
        ).group_by(ProjectMember.user_id)
    )
    return {uid: utc(at) for uid, at in await session.execute(query)}


async def base_metrics(session: AsyncSession, now: datetime, *, public: bool) -> dict:
    end = min(now, midnight(END + timedelta(days=1)))
    day = min(now.astimezone(YEREVAN).date(), END)
    facts = await confirmed_totals(session, day, public=public)
    leads = await first_leads(session, end)
    facts["leaders"] = sum(at >= midnight(START) for at in leads.values())
    facts["members"] = int(await session.scalar(select(func.count(User.id)).where(*eligible())) or 0)
    if public:
        return {
            "projects": BASELINE["projects"] + facts["projects"],
            "initiatives": BASELINE["initiatives"] + facts["initiatives"],
            "leaders": facts["leaders"], "members": facts["members"],
        }
    facts.update(await activity(session, now, end, leads))
    return facts


def ratio(n: int, d: int) -> float | None:
    return round(100 * n / d, 1) if d else None


async def activity(session: AsyncSession, now: datetime, end: datetime, leads: dict) -> dict:
    """Only accepted work counts. Retries and coexisting task/submission rows collapse."""
    begin = midnight(START)
    if end <= begin:
        return dict(new_members=0, active=0, timely=None, returning=None, cohort=None)
    joined = func.min(AuditLog.created_at)
    arrivals = dict((await session.execute(
        select(AuditLog.entity_id, joined).where(
            AuditLog.action == "user.approved", AuditLog.entity_type == "user",
            AuditLog.entity_id.is_not(None),
        ).group_by(AuditLog.entity_id).having(joined >= begin, joined < end)
    )).all())
    month = midnight(min(now.astimezone(YEREVAN).date(), END).replace(day=1))
    active = set(await session.scalars(
        select(ProjectMember.user_id).where(
            ProjectMember.contribution_status == "confirmed",
            ProjectMember.contribution_confirmed_by.is_not(None),
            ProjectMember.contribution_confirmed_at >= month, ProjectMember.contribution_confirmed_at < end,
        ).distinct()
    ))
    work = {}
    accepted = (
        select(TaskSubmission.user_id, TaskSubmission.task_id, func.min(TaskSubmission.updated_at))
        .join(Task, Task.id == TaskSubmission.task_id)
        .where(TaskSubmission.status == "approved", TaskSubmission.reviewed_by.is_not(None),
               Task.status != TaskStatus.CANCELLED, TaskSubmission.updated_at < end)
        .group_by(TaskSubmission.user_id, TaskSubmission.task_id)
        .having(func.min(TaskSubmission.updated_at) >= begin)
    )
    for user_id, task_id, at in await session.execute(accepted):
        work[(user_id, task_id)] = utc(at)
    tasks = await session.execute(
        select(Task.assignee_id, Task.id, Task.updated_at, Task.deadline, Task.status)
        .where(Task.assignee_id.is_not(None), Task.status.notin_([TaskStatus.CANCELLED, TaskStatus.DRAFT]),
               or_(Task.deadline.between(begin, end), (Task.status == TaskStatus.COMPLETED)
                   & (Task.updated_at >= begin) & (Task.updated_at < end)))
    )
    due = on_time = 0
    for uid, task_id, changed, deadline, status in tasks:
        if status == TaskStatus.COMPLETED and begin <= utc(changed) < end:
            work.setdefault((uid, task_id), utc(changed))
        if deadline and begin <= utc(deadline) < end:
            due += 1
            at = work.get((uid, task_id))
            on_time += int(at is not None and at <= utc(deadline))
    window = timedelta(days=90)
    cohort = {uid: utc(at) for uid, at in arrivals.items() if utc(at) + window <= end}
    counts = defaultdict(int)
    for (uid, _), at in work.items():
        if at >= month:
            active.add(uid)
        if uid in cohort and cohort[uid] <= at < cohort[uid] + window:
            counts[uid] += 1
    second = sum(n >= 2 for n in counts.values())
    return {
        "new_members": len(arrivals), "active": len(active), "timely": ratio(on_time, due),
        "returning": ratio(second, len(cohort)),
        "cohort": {
            "size": len(cohort), "first": len(counts), "second": second,
            "led": sum(uid in leads and at <= leads[uid] < at + window for uid, at in cohort.items()),
        } if cohort else None,
    }


def team_progress(facts: dict) -> int:
    ratios = []
    for key in PROGRESS:
        minimum = 90 if key == "new_members" else GOALS[key][1]
        ratios.append(min(facts[key] / minimum, 1))
    return round(100 * sum(ratios) / len(ratios))


def evaluate(ratings: dict[str, int]) -> dict:
    total = sum(ratings[key] * weight for key, (_, weight) in WEIGHTS.items()) / 100
    status = ("Высокая эффективность" if total >= 90 else "Хороший результат" if total >= 75
              else "Требуется улучшение" if total >= 60 else "Индивидуальный разбор")
    return {"score": total, "status": status, "ratings": ratings}


async def my_tasks(session: AsyncSession, uid: int, now: datetime) -> dict:
    day = now.astimezone(YEREVAN).date()
    monday = day - timedelta(days=day.weekday())
    groups = {"month": [], "week": [], "review": [], "late": [], "completed": []}
    query = select(Task.id, Task.title, Task.status, Task.deadline, Task.updated_at).where(
        Task.assignee_id == uid, Task.status.notin_([TaskStatus.DRAFT, TaskStatus.CANCELLED]),
        or_(Task.status != TaskStatus.COMPLETED,
            (Task.updated_at >= midnight(START)) & (Task.updated_at < midnight(END + timedelta(days=1)))),
    ).order_by(Task.deadline.asc().nulls_last(), Task.id)
    for task_id, title, status, deadline, changed in await session.execute(query):
        local = utc(deadline).astimezone(YEREVAN) if deadline else None
        row = {"id": task_id, "title": title, "due": local.isoformat() if local else None}
        if status == TaskStatus.COMPLETED:
            if utc(changed) <= now:
                # On Monday the draft should include work done before the weekend.
                since = now - timedelta(days=7) if day.weekday() == 0 else midnight(monday)
                row["report_result"] = utc(changed) >= since
                groups["completed"].append(row)
            continue
        if status == TaskStatus.REVIEW:
            groups["review"].append(row)
        if not local:
            if status == TaskStatus.OVERDUE:
                groups["late"].append(row)
            continue
        if (local.year, local.month) == (day.year, day.month):
            groups["month"].append(row)
        if monday <= local.date() < monday + timedelta(days=7):
            groups["week"].append(row)
        if now > local and status != TaskStatus.REVIEW:
            groups["late"].append(row)
        if status != TaskStatus.REVIEW:
            row["reminders"] = task_reminders(local)
    return groups


async def area_tasks(session: AsyncSession, now: datetime) -> list[dict]:
    """Open department and direction tasks for every seat holder. Tasks without an area stay personal."""
    rows = await session.execute(
        select(Task.id, Task.title, Task.status, Task.deadline, Department.name, Direction.name,
               User.first_name, User.last_name)
        .outerjoin(Department, Department.id == Task.department_id)
        .outerjoin(Direction, Direction.id == Task.direction_id)
        .outerjoin(User, User.id == Task.assignee_id)
        .where(or_(Task.department_id.is_not(None), Task.direction_id.is_not(None)),
               Task.status.in_([TaskStatus.NEW, TaskStatus.IN_PROGRESS, TaskStatus.REVIEW, TaskStatus.OVERDUE,
                                TaskStatus.PUBLISHED]),
               # An open call past its deadline takes no more people: it is history, not work.
               or_(Task.status != TaskStatus.PUBLISHED, Task.deadline.is_(None), Task.deadline > utc(now)))
        .order_by(Task.deadline.asc().nulls_last(), Task.id).limit(200))
    result = []
    for task_id, title, status, deadline, department, direction, first, last in rows:
        local = utc(deadline).astimezone(YEREVAN) if deadline else None
        late = status == TaskStatus.OVERDUE or bool(local and local < now and status != TaskStatus.REVIEW)
        result.append({"id": task_id, "title": title, "area": direction or department,
                       "due": local.isoformat() if local else None,
                       "who": f"{first} {last or ''}".strip() if first else None,
                       "status": "Просрочена" if late else AREA_STATUS[status]})
    return result


AREA_STATUS = {TaskStatus.NEW: "Новая", TaskStatus.IN_PROGRESS: "В работе", TaskStatus.REVIEW: "На проверке",
               TaskStatus.PUBLISHED: "Открыта для участников"}


async def dashboard(session: AsyncSession, uid: int, roles: list[str], now: datetime) -> dict:
    facts = await base_metrics(session, now, public=False)
    review = await session.get(LeadershipAssessment, (uid, START))
    portfolio = await session.scalars(
        select(PortfolioItem.title).where(PortfolioItem.user_id == uid, PortfolioItem.status == "verified")
        .order_by(PortfolioItem.issued_at.desc().nulls_last(), PortfolioItem.id.desc())
    )
    reports = await session.execute(
        select(LeadershipReport.period_start, LeadershipReport.main_result)
        .where(LeadershipReport.owner_id == uid, LeadershipReport.period_start.between(START - timedelta(days=START.weekday()), END),
               LeadershipReport.submitted_at.is_not(None)).order_by(LeadershipReport.period_start.desc())
    )
    projects = await session.scalars(
        select(Project.title).join(ConfirmedOutcome, ConfirmedOutcome.source_id == Project.id)
        .where(ConfirmedOutcome.kind == "projects", Project.status == ProjectStatus.COMPLETED,
               ConfirmedOutcome.occurred_on.between(START, min(now.astimezone(YEREVAN).date(), END)))
        .order_by(ConfirmedOutcome.occurred_on.desc(), Project.id.desc())
    )
    return {
        "as_of": now, "roles": roles, "projects": list(projects), "progress": team_progress(facts),
        "indicators": [{"key": k, "label": GOALS[k][0] if k in GOALS else "Новые участники",
                        "value": facts[k], "minimum": GOALS[k][1] if k in GOALS else 90} for k in PROGRESS],
        "goals": [{"key": k, "label": label, "minimum": low, "target": high, "value": facts[k],
                   "unit": "%" if k in ("timely", "returning") else ""}
                  for k, (label, low, high) in GOALS.items()],
        "cohort": facts["cohort"], "tasks": await my_tasks(session, uid, now),
        "positions": [{"key": k, "title": label, "goals": goals} for k, (label, goals) in POSITIONS.items()],
        "calendar": upcoming(now.astimezone(YEREVAN).date()),
        "portfolio": list(portfolio), "reports": [{"start": start, "title": title} for start, title in reports],
        "weights": [{"key": k, "label": label, "weight": w} for k, (label, w) in WEIGHTS.items()],
        "assessment": evaluate(review.ratings) if review else None,
        "can_review": bool({"chair", "deputy"}.intersection(roles)),
    }
