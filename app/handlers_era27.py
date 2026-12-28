"""Opt-in read-only Telegram views. No scheduled or unsolicited messages."""
import os
from datetime import datetime, timedelta, timezone

from aiogram import Router
from aiogram.filters import Command
from sqlalchemy import text

from app.services.era27_control import dashboard_sql, flags, private_chair, stage


def controls():
    router = Router(name="era27_control")
    enabled = flags(os.environ)

    commands = []
    if "diagnostics" in enabled:
        commands.append("diagnostics")
    if "onboarding" in enabled:
        commands.append("my_next")
    if enabled.intersection({"chair", "activity", "digest"}):
        commands.append("chair_today")
    if not commands:
        return router

    @router.message(Command(*commands))
    async def report(message, user, settings, session, command, dispatcher):
        if message.chat.type != "private" or not message.from_user or not user:
            return
        now = datetime.now(timezone.utc)
        if command.command == "my_next":
            if ("onboarding" not in enabled or user.is_blocked or user.is_archived
                    or user.application_status != "approved" or user.telegram_id != message.from_user.id):
                return
            created = user.created_at
            if created.tzinfo is None:
                created = created.replace(tzinfo=timezone.utc)
            await message.answer(stage((now-created).days) or "Выбери следующий проект в ЭРЕ.")
            return
        if not private_chair(user, settings.era_chair_user_id, message.from_user.id, message.chat.id):
            return
        if command.command == "diagnostics":
            if "diagnostics" not in enabled:
                return
            from app.services.leadership_weekly_service import _pulse_delivery_topic
            from app.database.recruitment_2027 import RecruitmentDelivery
            from sqlalchemy import func, select
            try:
                await _pulse_delivery_topic(session, settings)
                pulse = "маршрут подтверждён в базе"
            except ValueError:
                pulse = "нужна сверка /leaders_diag"
            pending = await session.scalar(select(func.count()).select_from(RecruitmentDelivery).where(
                RecruitmentDelivery.status.in_(("sending","uncertain")),
                RecruitmentDelivery.updated_at < now - timedelta(minutes=30)))
            from app.services.era27_control import department_review, readiness
            gaps = await department_review(session, settings, now)
            state = dispatcher.get("era27_state")
            problems = await readiness(state) if state is not None else ["нет данных"]
            await message.answer("\n".join([
                "Диагностика ЭРЫ", "База данных доступна", f"Пульс — {pulse}",
                f"Назначения без активного членства в департаменте — {gaps}",
                f"Набор и уведомления на сверку старше 30 мин — {pending}",
                "Проверить — " + ", ".join(problems) if problems else "Настройки вебхука и фоновые службы в норме",
            ]))
            return
        if not enabled.intersection({"chair", "activity", "digest"}):
            return
        total, active, drop, late, review = (await session.execute(text(dashboard_sql()), {
            "now":now, "recent":now-timedelta(days=30), "prior":now-timedelta(days=60)})).one()
        lines = ["ЭРА · Сегодня"]
        if "chair" in enabled:
            lines.extend([f"Участники — {total} из 350", f"Сдали работы за 30 дней — {active}"])
        if "activity" in enabled:
            lines.append(f"Сдавали работы 31–60 дней назад, но не за последние 30 дней — {drop}")
        if "digest" in enabled:
            if late:
                lines.append(f"Сначала проверь просроченные задачи — {late}")
            if review:
                lines.append(f"Ожидают проверки — {review}")
            if not late and not review:
                lines.append("Просроченных задач и работ на проверке нет.")
        await message.answer("\n".join(lines))

    return router
