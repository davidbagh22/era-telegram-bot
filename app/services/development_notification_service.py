from __future__ import annotations

from datetime import datetime, time, timedelta, timezone

from aiogram import Bot
from sqlalchemy import desc, select

from app.config import Settings
from app.database.development_models import (
    AssessmentConsent,
    DevelopmentAuditLog,
    MonthlyCheckin,
    WeeklyPulse,
)
from app.database.models import User
from app.database.participation_models import ParticipationLifecycle
from app.services.assessment_service import completed_core_tests, core_tests_for
from app.services.bot_notification_service import PrimaryAction, send_bot_notification
from app.utils.constants import ApplicationStatus
from app.utils.deep_links import miniapp_path_url

REMINDER_ACTION = "development.monthly_checkin_reminder.sent"
WEEKLY_PULSE_ACTION = "development.weekly_pulse_reminder.sent"
TEST_INVITE_ACTION = "development.test_invite.sent"
TEST_INVITE_EVERY = timedelta(days=7)
# Never two «Мой вектор» messages within this window.
TEST_INVITE_GAP = timedelta(days=2)


async def _eligible_users(session) -> list[User]:
    return list(
        (
            await session.scalars(
                select(User).where(
                    User.application_status == ApplicationStatus.APPROVED,
                    User.is_archived.is_(False),
                    User.is_blocked.is_(False),
                )
            )
        ).all()
    )


async def _has_active_consent(session, user_id: int) -> bool:
    consent = await session.scalar(
        select(AssessmentConsent)
        .where(AssessmentConsent.user_id == user_id)
        .order_by(desc(AssessmentConsent.created_at), desc(AssessmentConsent.id))
        .limit(1)
    )
    return bool(consent and consent.accepted)


async def send_monthly_development_reminders(
    bot: Bot,
    settings: Settings,
    session_factory,
) -> None:
    """Send monthly Check-in reminders, then run the idempotent weekly pulse pass."""
    now = datetime.now(timezone.utc)
    month = now.strftime("%Y-%m")
    month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)

    async with session_factory() as session:
        for user in await _eligible_users(session):
            if not await _has_active_consent(session, user.id):
                continue
            completed = await session.scalar(
                select(MonthlyCheckin.id).where(
                    MonthlyCheckin.user_id == user.id,
                    MonthlyCheckin.month == month,
                    MonthlyCheckin.status == "completed",
                )
            )
            if completed is not None:
                continue
            already_sent = await session.scalar(
                select(DevelopmentAuditLog.id).where(
                    DevelopmentAuditLog.target_user_id == user.id,
                    DevelopmentAuditLog.action == REMINDER_ACTION,
                    DevelopmentAuditLog.created_at >= month_start,
                )
            )
            if already_sent is not None:
                continue

            sent = await send_bot_notification(
                bot,
                user.telegram_id,
                emoji="🧭",
                title="Новый месяц — новая карта вектора",
                body=(
                    "Ты уже прошёл путь, который не виден снаружи. "
                    "Короткая отметка в «Мой вектор» покажет сдвиг по энергии, "
                    "действию и направлению — и подскажет один следующий шаг."
                ),
                footer="Без оценок и штрафов. Можно начать сейчас и дописать позже.",
                action=PrimaryAction(label="Пройти отметку", callback_data="vector:start"),
                settings=settings,
                delivery_key=f"development-monthly:{month}:{user.id}",
                notification_type="development_monthly_checkin",
            )
            if not sent:
                continue
            session.add(
                DevelopmentAuditLog(
                    actor_user_id=None,
                    target_user_id=user.id,
                    action=REMINDER_ACTION,
                    metadata_json={"month": month},
                )
            )
        await session.commit()

    await send_vector_test_invites(bot, settings, session_factory)

    # The scheduler already runs this function daily. The weekly pass reuses a
    # stable delivery key, so a restart between Telegram send and audit commit
    # completes the marker without creating a second message.
    await send_weekly_development_pulses(bot, settings, session_factory)


def _aware(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def _invite_text(done: int, total: int) -> tuple[str, str]:
    if done == 0:
        return (
            "Узнай себя за 2 минуты",
            "Тесты «Моего вектора» покажут, как ты сейчас, что тебе интересно, "
            "чего не хватает и в чём твоя сила. В первом всего пять вопросов.",
        )
    left = total - done
    tail = "Остался последний тест." if left == 1 else f"Осталось тестов: {left}."
    return (
        f"Пройдено {done} из {total}",
        f"{tail} Ответы сохраняются сразу, можно отвечать по одному вопросу.",
    )


async def send_vector_test_invites(
    bot: Bot,
    settings: Settings,
    session_factory,
    *,
    now: datetime | None = None,
) -> int:
    """Invite participants who have not finished the core tests, once a week at most."""
    limit = settings.vector_test_invite_limit
    if limit < 1 or not settings.effective_miniapp_url:
        return 0
    now = now or datetime.now(timezone.utc)
    sent_count = 0
    async with session_factory() as session:
        resting = set(
            (
                await session.scalars(
                    select(ParticipationLifecycle.user_id).where(
                        ParticipationLifecycle.participation_mode.in_(("PAUSED", "OBSERVER", "EXITED"))
                    )
                )
            ).all()
        )
        for user in await _eligible_users(session):
            if user.id in resting:
                continue
            available = core_tests_for(user)
            completed = await completed_core_tests(session, user.id)
            done = sum(code in completed for code in available)
            if done >= len(available):
                continue
            history = list(
                (
                    await session.execute(
                        select(
                            DevelopmentAuditLog.action,
                            DevelopmentAuditLog.created_at,
                            DevelopmentAuditLog.metadata_json,
                        ).where(
                            DevelopmentAuditLog.target_user_id == user.id,
                            DevelopmentAuditLog.action.in_(
                                (REMINDER_ACTION, WEEKLY_PULSE_ACTION, TEST_INVITE_ACTION)
                            ),
                        )
                    )
                ).all()
            )
            if any(now - _aware(row.created_at) < TEST_INVITE_GAP for row in history):
                continue
            invites = [row for row in history if row.action == TEST_INVITE_ACTION]
            if any(now - _aware(row.created_at) < TEST_INVITE_EVERY - timedelta(hours=1) for row in invites):
                continue
            # A finished test moves `done` forward and so renews the allowance,
            # except in the single-message mode, which is one message per person.
            counted = [row for row in invites if limit == 1 or (row.metadata_json or {}).get("done") == done]
            if len(counted) >= limit:
                continue

            title, body = _invite_text(done, len(available))
            sent = await send_bot_notification(
                bot,
                user.telegram_id,
                emoji="🪐",
                title=title,
                body=body,
                footer="Здесь нет правильных ответов. Личные ответы не влияют на рейтинг и роли.",
                action=PrimaryAction(
                    label="Пройти тест" if done == 0 else "Продолжить",
                    web_app_url=miniapp_path_url(settings.effective_miniapp_url, "profile"),
                ),
                settings=settings,
                delivery_key=f"vector-tests:{now.date().isoformat()}:{user.id}",
                notification_type="vector_test_invite",
            )
            if not sent:
                continue
            sent_count += 1
            session.add(
                DevelopmentAuditLog(
                    actor_user_id=None,
                    target_user_id=user.id,
                    action=TEST_INVITE_ACTION,
                    metadata_json={"done": done},
                    created_at=now,
                )
            )
        await session.commit()
    return sent_count


async def send_weekly_development_pulses(
    bot: Bot,
    settings: Settings,
    session_factory,
) -> None:
    """Offer one optional energy pulse each week to consenting participants."""
    now = datetime.now(timezone.utc)
    today = now.date()
    week_start = today - timedelta(days=today.weekday())
    week_start_dt = datetime.combine(week_start, time.min, tzinfo=timezone.utc)

    async with session_factory() as session:
        for user in await _eligible_users(session):
            if not await _has_active_consent(session, user.id):
                continue
            existing_pulse = await session.scalar(
                select(WeeklyPulse.id).where(
                    WeeklyPulse.user_id == user.id,
                    WeeklyPulse.week_start == week_start,
                )
            )
            if existing_pulse is not None:
                continue
            already_sent = await session.scalar(
                select(DevelopmentAuditLog.id).where(
                    DevelopmentAuditLog.target_user_id == user.id,
                    DevelopmentAuditLog.action == WEEKLY_PULSE_ACTION,
                    DevelopmentAuditLog.created_at >= week_start_dt,
                )
            )
            if already_sent is not None:
                continue
            # One «Мой вектор» message a week: the test invitation replaces the pulse.
            invited = await session.scalar(
                select(DevelopmentAuditLog.id).where(
                    DevelopmentAuditLog.target_user_id == user.id,
                    DevelopmentAuditLog.action == TEST_INVITE_ACTION,
                    DevelopmentAuditLog.created_at >= now - TEST_INVITE_EVERY,
                )
            )
            if invited is not None:
                continue

            # Prefer the monthly vector survey when it is still open — that is
            # what reshapes the radar. Otherwise offer a one-tap energy pulse.
            month = now.strftime("%Y-%m")
            monthly_done = await session.scalar(
                select(MonthlyCheckin.id).where(
                    MonthlyCheckin.user_id == user.id,
                    MonthlyCheckin.month == month,
                    MonthlyCheckin.status == "completed",
                )
            )
            if monthly_done is None:
                sent = await send_bot_notification(
                    bot,
                    user.telegram_id,
                    emoji="🧭",
                    title="Твой вектор ждёт новую точку",
                    body=(
                        "За неделю многое могло сдвинуться — энергия, связи, "
                        "направление. Три минуты в «Мой вектор», и карта снова "
                        "станет честной: без оценок, без гонки, только ты и рост."
                    ),
                    footer="Можно остановиться в любой момент и продолжить позже.",
                    action=PrimaryAction(label="Обновить вектор", callback_data="vector:start"),
                    settings=settings,
                    delivery_key=f"development-weekly:{week_start.isoformat()}:{user.id}",
                    notification_type="development_weekly_pulse",
                )
            else:
                sent = await send_bot_notification(
                    bot,
                    user.telegram_id,
                    emoji="⚡",
                    title="Пульс недели",
                    body=(
                        "Месячная отметка уже есть — круто. "
                        "Один короткий ответ про энергию удержит динамику живой."
                    ),
                    footer="Необязательно. Только для твоей личной карты.",
                    action=PrimaryAction(label="Отметить состояние", callback_data="vector:pulse:start"),
                    settings=settings,
                    delivery_key=f"development-weekly:{week_start.isoformat()}:{user.id}",
                    notification_type="development_weekly_pulse",
                )
            if not sent:
                continue
            session.add(
                DevelopmentAuditLog(
                    actor_user_id=None,
                    target_user_id=user.id,
                    action=WEEKLY_PULSE_ACTION,
                    metadata_json={"week_start": week_start.isoformat()},
                )
            )
        await session.commit()
