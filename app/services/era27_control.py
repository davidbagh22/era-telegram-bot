"""Read-only projections. No Telegram calls, writes, secrets or names in results."""
import asyncio
import time

FEATURES = ("chair", "onboarding", "activity", "digest", "diagnostics", "readiness")


def flags(env):
    return {key for key in FEATURES if env.get("ERA27_" + key.upper()) == "1"}


def private_chair(user, chair_id, sender, chat):
    return bool(user and chair_id and user.id == chair_id and sender == chat == user.telegram_id
                and not user.is_archived and not user.is_blocked and user.application_status == "approved")


def stage(day):
    if not 0 <= day <= 90:
        return None
    return next(message for start, message in (
        (90, "Обсуди с руководителем, какую ответственность ты готов взять."),
        (60, "Предложи свой проект и собери команду."),
        (30, "Расскажи руководителю, что получилось и чему хочешь научиться."),
        (14, "Выбери проект, в котором хочешь поработать с командой."),
        (7, "Если что-то мешает начать, напиши руководителю."),
        (3, "Открой «Задачи» и выбери первое небольшое поручение."),
        (0, "Познакомься с командой и выбери, что тебе интересно в ЭРЕ."),
    ) if day >= start)


def dashboard_sql():
    # One aggregate per member, even with many submissions. Activity is a
    # submission signal only, not an official attendance or retention KPI.
    return """
    WITH last_work AS (
        SELECT user_id, MAX(created_at) AS latest FROM task_submissions
        WHERE created_at >= :prior AND created_at <= :now GROUP BY user_id
    )
    SELECT count(*), count(CASE WHEN latest >= :recent THEN 1 END),
           count(CASE WHEN latest < :recent THEN 1 END),
           (SELECT count(*) FROM tasks WHERE deadline < :now
            AND status IN ('new','published','in_progress','overdue')),
           (SELECT count(*) FROM tasks WHERE status='review')
    FROM users u LEFT JOIN last_work w ON w.user_id=u.id
    WHERE NOT u.is_archived AND NOT u.is_blocked AND u.application_status='approved'
    """


async def readiness(state):
    issues = []
    if not state.settings.effective_base_url or not state.settings.effective_webhook_secret:
        issues.append("webhook")
    # APScheduler 3: .running includes STATE_PAUSED (2).
    if not state.scheduler or not state.scheduler.running or getattr(state.scheduler, "state", None) == 2:
        issues.append("scheduler")
    supervisor = getattr(state, "scheduler_supervisor", None)
    if supervisor is not None and supervisor.done():
        issues.append("supervisor")
    worker = getattr(state, "inbox_task", None)
    queue = getattr(state, "webhook_inbox", None)
    if worker is not None and (worker.done() or (queue and time.monotonic() - queue.last_progress > 150)):
        issues.append("inbox")
    redis = getattr(state.dispatcher.storage, "redis", None)
    if redis is not None and hasattr(redis, "ping"):
        try:
            if not await asyncio.wait_for(redis.ping(), timeout=1.5):
                issues.append("redis")
        except Exception:  # noqa: BLE001 - health probe intentionally omits exception data
            issues.append("redis")
    return issues


def membership_gaps(wanted, memberships):
    active = {(user, department) for user, department, status in memberships if status == "active"}
    return len(wanted - active)


async def department_review(session, settings, now):
    """Mirror existing seat mapping for the private chair. Never grant or revoke access."""
    from sqlalchemy import select
    from app.database.models import UserDepartment
    from app.services.goals_2027 import roster
    from app.services.goals_2027_plan import YEREVAN
    from app.services.leader_access_2027 import seat_department_ids
    people = await roster(session, settings, now.astimezone(YEREVAN).date())
    wanted = set()
    for uid, keys in people.items():
        if uid != settings.era_chair_user_id:
            for did in await seat_department_ids(session, keys):
                wanted.add((uid, did))
    if not wanted:
        return 0
    rows = await session.execute(select(
        UserDepartment.user_id, UserDepartment.department_id, UserDepartment.status
    ).where(UserDepartment.user_id.in_(list(people))))
    return membership_gaps(wanted, rows)
