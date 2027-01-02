from aiogram import F, Bot, Router
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.database.models import Event, EventActivity, EventActivitySubmission, User
from app.keyboards.participant import open_page_button
from app.services.notification_service import notify_admins, safe_answer_media, safe_send
from app.utils import texts
from app.utils.callback_ids import positive_pg_int_callback
from app.utils.constants import ApplicationStatus, PRIVILEGED_ROLES

router = Router(name="leader_event_activities_block7")


def is_leader(user: User | None) -> bool:
    app_status = getattr(user, "application_status", None)
    return bool(
        user
        and not getattr(user, "is_blocked", False)
        and not getattr(user, "is_archived", False)
        and (app_status is None or app_status == ApplicationStatus.APPROVED)
        and user.role in PRIVILEGED_ROLES
    )


def review_buttons(sub_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="✅ Лидер принял", callback_data=f"leader:activity:approve:{sub_id}")],
        [InlineKeyboardButton(text="❌ Лидер отклонил", callback_data=f"leader:activity:reject:{sub_id}")],
    ])


async def guard(call: CallbackQuery, user: User | None) -> bool:
    await call.answer()
    if not is_leader(user):
        await call.message.answer(texts.NO_ACCESS)
        return False
    return True


_ACTIVITY_STATUS_LABELS = {
    "pending": "на проверке",
    "leader_approved": "подтверждено лидером, ждёт финальной проверки",
    "approved": "принято",
    "rejected": "отклонено",
}


async def send_card(call: CallbackQuery, session: AsyncSession, sub: EventActivitySubmission) -> None:
    activity = await session.get(EventActivity, sub.activity_id)
    target = await session.get(User, sub.user_id)
    if not activity or not target:
        return
    status_label = _ACTIVITY_STATUS_LABELS.get(sub.status, "статус уточняется")
    await call.message.answer(
        f"✨ Активность на проверку\n\n{activity.title}\n"
        f"Участник: {target.first_name} {target.last_name or ''}\n"
        f"Статус: {status_label}\nБаллы: {activity.points}\n\n"
        f"{sub.text or 'материал прикреплён файлом'}",
        reply_markup=review_buttons(sub.id),
    )
    if sub.file_id:
        if not await safe_answer_media(
            call.message,
            sub.file_id,
            media_type=sub.file_type,
            caption="Материал участника",
        ):
            await call.message.answer("Файл не удалось открыть повторно")


@router.callback_query(F.data == "leader:event_activities")
async def list_for_leader(call: CallbackQuery, user: User | None, session: AsyncSession) -> None:
    if not await guard(call, user):
        return
    events = (await session.scalars(select(Event).where(Event.responsible_id == user.id))).all()
    event_ids = [event.id for event in events]
    if not event_ids:
        await call.message.answer("У Вас пока нет мероприятий для проверки активностей")
        return
    activities = (await session.scalars(select(EventActivity).where(EventActivity.event_id.in_(event_ids)))).all()
    activity_ids = [activity.id for activity in activities]
    items = (await session.scalars(select(EventActivitySubmission).where(EventActivitySubmission.activity_id.in_(activity_ids or [-1]), EventActivitySubmission.status == "pending").order_by(EventActivitySubmission.created_at).limit(50))).all()
    if not items:
        await call.message.answer("Новых активностей на лидерской проверке нет")
        return
    await call.message.answer(f"Активности на проверке: {len(items)}")
    for sub in items:
        await send_card(call, session, sub)


async def _owned_submission(
    call: CallbackQuery,
    user: User,
    session: AsyncSession,
    prefix: str,
) -> tuple[EventActivitySubmission, EventActivity | None] | None:
    sub_id = positive_pg_int_callback(call.data, prefix)
    if sub_id is None:
        await call.message.answer("Ответ не найден")
        return None
    sub = await session.get(EventActivitySubmission, sub_id)
    if not sub:
        await call.message.answer("Ответ не найден")
        return None
    activity = await session.get(EventActivity, sub.activity_id)
    event = await session.get(Event, activity.event_id) if activity else None
    if event is None or event.responsible_id != user.id:
        await call.message.answer(texts.NO_ACCESS)
        return None
    if sub.status != "pending":
        await call.message.answer("Ответ уже проверен")
        return None
    return sub, activity


@router.callback_query(F.data.startswith("leader:activity:approve:"))
async def leader_approve(call: CallbackQuery, user: User | None, settings: Settings, session: AsyncSession, bot: Bot) -> None:
    if not await guard(call, user):
        return
    resolved = await _owned_submission(call, user, session, "leader:activity:approve:")
    if resolved is None:
        return
    sub, activity = resolved
    target = await session.get(User, sub.user_id)
    sub.status = "leader_approved"
    sub.reviewed_by = user.id
    await call.message.answer("Активность принята лидером и отправлена админу на финальное начисление.")
    if activity:
        await notify_admins(bot, settings, f"✨ Активность прошла лидерскую проверку\n\n{activity.title}\nТеперь админ может финально начислить баллы.", reply_markup=open_page_button(settings.effective_miniapp_url, "admin?events-activities", "Открыть проверку") or InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="📥 Открыть проверку", callback_data="admin:event_activities:review")]]))
    if target and activity:
        await safe_send(bot, target.telegram_id, f"Ваш результат «{activity.title}» принят лидером и передан админу на финальное подтверждение.")


@router.callback_query(F.data.startswith("leader:activity:reject:"))
async def leader_reject(call: CallbackQuery, user: User | None, session: AsyncSession, bot: Bot) -> None:
    if not await guard(call, user):
        return
    resolved = await _owned_submission(call, user, session, "leader:activity:reject:")
    if resolved is None:
        return
    sub, activity = resolved
    target = await session.get(User, sub.user_id)
    sub.status = "rejected"
    sub.reviewed_by = user.id
    if target and activity:
        await safe_send(bot, target.telegram_id, f"Результат «{activity.title}» не прошёл лидерскую проверку.")
    await call.message.answer("Активность отклонена лидером.")
