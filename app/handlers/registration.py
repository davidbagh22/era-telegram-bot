import html
import logging
from datetime import datetime
from urllib.parse import urlparse

from aiogram import F, Bot, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.database.models import User
from app.database.socials import SocialLink, SocialProfile
from app.keyboards.common import registration_keyboard, subscription_keyboard
from app.keyboards.registration import (
    DIRECTION_OPTIONS,
    consent_keyboard,
    directions_keyboard,
    pending_registration_keyboard,
    registration_resume_keyboard,
    registration_review_keyboard,
    time_keyboard,
    desired_path_keyboard,
)
from app.keyboards.participant import main_inline_keyboard
from app.repositories.users import create_user_from_registration, resubmit_user_registration
from app.services.admin_user_card import send_admin_application_cards
from app.services.audit_service import audit
from app.services.consent_policy import CONSENT_SUMMARY, consent_full_chunks
from app.services.consent_service import CURRENT_POLICY_VERSION
from app.services.notification_service import admin_notification_recipients, safe_answer_photo, safe_send
from app.services.points_service import add_points
from app.services.subscription_service import SubscriptionCheckError, is_channel_member
from app.states.registration import RegistrationStates
from app.utils import texts
from app.utils.constants import ApplicationStatus, PRIVILEGED_ROLES, Role
from app.utils.validators import clean_text, normalize_email, parse_age

router = Router(name="registration")
router.message.filter(F.chat.type == "private")
router.callback_query.filter(F.message.chat.type == "private")
logger = logging.getLogger(__name__)

TIME_VALUES = {
    "1-2": "1–2 часа в неделю",
    "3-5": "3–5 часов в неделю",
    "active": "Готов активно включаться",
}

PLATFORMS = {
    "t.me": "Telegram",
    "telegram.me": "Telegram",
    "instagram.com": "Instagram",
    "vk.com": "VK",
    "linkedin.com": "LinkedIn",
    "facebook.com": "Facebook",
    "tiktok.com": "TikTok",
    "youtube.com": "YouTube",
    "youtu.be": "YouTube",
}


def application_status_message(status: str) -> str:
    """Return a truthful participant-facing application status.

    Rejection reasons remain internal-only: this presenter exposes the status,
    never the admin comment/reason stored with the application review.
    """
    if status == ApplicationStatus.APPROVED:
        return texts.APPLICATION_APPROVED
    if status == ApplicationStatus.REJECTED:
        return (
            "Статус заявки: не одобрена.\n\n"
            "Доступ участника к закрытым разделам и чатам ЭРА не открыт. "
            "Если вы считаете, что произошла ошибка, напишите команде ЭРА."
        )
    if status == ApplicationStatus.NEEDS_INFO:
        return (
            "Статус заявки: нужно уточнение.\n\n"
            "Команда ЭРА запросила дополнительную информацию. "
            "Проверьте последние сообщения от бота и ответьте на запрос администратора."
        )
    return texts.APPLICATION_PENDING


def can_ask_as_rejected(user: User | None) -> bool:
    """Rejected (not blocked/archived) applicants may ask the team a question."""
    return bool(
        user is not None
        and user.application_status == ApplicationStatus.REJECTED
        and not user.is_blocked
        and not user.is_archived
    )


async def answer_unapproved_status(message: Message, user: User | None, settings: Settings | None = None) -> None:
    """Answer a non-approved profile with its real application status.

    Pending (and blocked/archived) profiles keep the plain pending text; only
    ``needs_info``/``rejected`` get the truthful status plus the reapply
    keyboard, mirroring ``/start``.
    """
    status = getattr(user, "application_status", None)
    if (
        user is None
        or user.is_blocked
        or user.is_archived
        or status not in {ApplicationStatus.REJECTED, ApplicationStatus.NEEDS_INFO}
    ):
        await message.answer(texts.APPLICATION_PENDING)
        return
    markup = (
        pending_registration_keyboard(
            settings.era_channel_url, can_reapply=True,
            can_ask=status == ApplicationStatus.REJECTED,
        )
        if settings is not None
        else None
    )
    await message.answer(application_status_message(status), reply_markup=markup)


def _platform_from_url(url: str) -> str:
    host = urlparse(url).netloc.lower().removeprefix("www.")
    for domain, platform in PLATFORMS.items():
        if host == domain or host.endswith("." + domain):
            return platform
    return "Сайт"


def _normalize_url(value: str) -> str | None:
    value = " ".join((value or "").split()).strip()
    if not value or len(value) > 500:
        return None
    if "://" not in value:
        value = "https://" + value
    parsed = urlparse(value)
    if parsed.scheme not in {"http", "https"} or "." not in parsed.netloc:
        return None
    return value


def _parse_skills(value: str) -> list[str]:
    """Turn a natural Telegram answer into a clean, compact skills list."""
    raw_value = (value or "")[:1000]
    if not clean_text(raw_value, 1000):
        return []
    result: list[str] = []
    seen: set[str] = set()
    normalized_separators = raw_value.replace("\r\n", "\n").replace("\r", "\n")
    for raw_item in normalized_separators.replace(";", ",").replace("\n", ",").split(","):
        item = clean_text(raw_item, 120)
        if not item:
            continue
        identity = item.casefold()
        if identity in seen:
            continue
        seen.add(identity)
        result.append(item)
        if len(result) >= 20:
            break
    return result


async def _fallback_registration_notice(
    bot: Bot,
    settings: Settings,
    user,
    *,
    auto_approved_admin: bool,
) -> None:
    """Best-effort fallback after the registration is already committed.

    Notification failures must never be able to erase a valid registration.
    Logs intentionally contain only the internal user id, not personal data.
    """
    try:
        recipients = set(await admin_notification_recipients(settings))
    except Exception:
        logger.exception(
            "Failed to resolve registration-notification recipients for user_id=%s",
            user.id,
        )
        recipients = set(settings.admin_ids)

    if not recipients:
        logger.error("No admin recipients configured for registration user_id=%s", user.id)
        return

    status_text = (
        "автоодобрено — системный администратор"
        if auto_approved_admin
        else "ожидает рассмотрения"
    )
    full_name = f"{user.first_name} {user.last_name or ''}".strip()
    text = (
        "🆕 Новая регистрация ЭРА\n\n"
        f"{full_name}\n"
        f"Статус: {status_text}.\n\n"
        "Регистрация уже сохранена в базе."
    )
    for admin_id in recipients:
        try:
            await safe_send(bot, admin_id, text)
        except Exception:
            logger.exception(
                "Fallback registration notification failed for user_id=%s",
                user.id,
            )


async def _notify_admins_registration(
    bot: Bot,
    settings: Settings,
    session: AsyncSession,
    user,
    *,
    auto_approved_admin: bool,
    notification_revision: int | None = None,
) -> None:
    """Notify admins without letting Telegram affect registration durability."""
    if auto_approved_admin:
        await _fallback_registration_notice(
            bot,
            settings,
            user,
            auto_approved_admin=True,
        )
        return

    try:
        if notification_revision is None:
            await send_admin_application_cards(bot, settings, session, user)
        else:
            await send_admin_application_cards(bot, settings, session, user, notification_revision=notification_revision)
        return
    except Exception:
        logger.exception(
            "Rich admin registration card failed for user_id=%s; sending fallback",
            user.id,
        )

    try:
        await _fallback_registration_notice(
            bot,
            settings,
            user,
            auto_approved_admin=False,
        )
    except Exception:
        logger.exception(
            "All registration notifications failed for user_id=%s",
            user.id,
        )


def _quick_enabled(settings, telegram_id: int) -> bool:
    flag = getattr(settings, 'feature_quick_registration', 'OFF')
    return flag == 'ALL' or (flag == 'TESTERS' and telegram_id in getattr(settings, 'quick_registration_tester_ids', []))


async def offer_registration_resume(message: Message, state: FSMContext) -> bool:
    getter = getattr(state, 'get_state', None)
    current = await getter() if getter else None
    if not isinstance(current, str) or not current.startswith('RegistrationStates:'):
        return False
    await message.answer('У Вас осталась незавершённая анкета. Продолжим с сохранённого шага?',
                         reply_markup=registration_resume_keyboard())
    return True


async def _begin_registration(message, state, settings, telegram_id):
    # One complete questionnaire, including installations where the old quick flag remains on.
    await state.update_data(registration_mode='full', registration_form_version=2)
    await state.set_state(RegistrationStates.full_name)
    await message.answer(texts.REGISTRATION_INTRO, parse_mode="HTML")


@router.callback_query(F.data == 'registration:resume')
async def registration_resume(call: CallbackQuery, state: FSMContext, settings: Settings, user=None):
    await call.answer()
    if user is not None and (user.is_archived or user.is_blocked or user.application_status in {ApplicationStatus.APPROVED, ApplicationStatus.PENDING}):
        await call.message.answer(application_status_message(user.application_status))
        return
    current = await state.get_state()
    if current == RegistrationStates.first_name.state:
        # Older referral cards opened a retired state with no input handler.
        # Resume the current full-name question without losing the invite code.
        current = RegistrationStates.full_name.state
        await state.set_state(RegistrationStates.full_name)
    prompts = {
        RegistrationStates.full_name.state: texts.REGISTRATION_INTRO,
        RegistrationStates.age.state: texts.REG_AGE,
        RegistrationStates.country.state: texts.REG_COUNTRY,
        RegistrationStates.region.state: texts.REG_REGION,
        RegistrationStates.email.state: texts.REG_EMAIL,
        RegistrationStates.education_work.state: texts.REG_EDUCATION,
        RegistrationStates.occupation.state: texts.REG_OCCUPATION,
        RegistrationStates.skills.state: texts.REG_SKILLS,
        RegistrationStates.experience.state: texts.REG_EXPERIENCE_SIMPLE,
        RegistrationStates.motivation.state: texts.REG_MOTIVATION,
    }
    if current == RegistrationStates.mode.state:
        await _begin_registration(call.message, state, settings, call.from_user.id)
    elif current == RegistrationStates.review.state:
        await _show_registration_review(call.message, state)
    elif current == RegistrationStates.profile_photo.state:
        # Legacy applicants may have been trapped on the once-required photo step.
        # Resume the review instead: uploading a photo is optional.
        await _show_registration_review(call.message, state)
    elif current == RegistrationStates.consent.state:
        await state.update_data(consent_policy_version=CURRENT_POLICY_VERSION)
        await call.message.answer(CONSENT_SUMMARY, reply_markup=consent_keyboard())
    elif current == RegistrationStates.directions.state:
        data = await state.get_data()
        await call.message.answer(texts.REG_DIRECTION_SIMPLE, parse_mode="HTML", reply_markup=directions_keyboard('both', set(data.get('selected_directions', []))))
    elif current == RegistrationStates.desired_path.state:
        await call.message.answer(texts.REG_PATH, reply_markup=desired_path_keyboard())
    elif current == RegistrationStates.social_url.state:
        await call.message.answer(_SOCIAL_PROMPT, reply_markup=_social_keyboard())
    elif current == RegistrationStates.available_time.state:
        await call.message.answer(texts.REG_TIME, parse_mode="HTML", reply_markup=time_keyboard())
    elif current in prompts:
        await call.message.answer(prompts[current], parse_mode="HTML")
    else:
        data = await state.get_data()
        if isinstance(current, str) and current.startswith('RegistrationStates:'):
            if await _ensure_complete(call.message, state, data):
                await _show_registration_review(call.message, state)
        else:
            await call.message.answer('Незавершённая анкета не найдена. Откройте регистрацию через главное меню.')


@router.callback_query(RegistrationStates.mode, F.data.in_({'reg:mode:quick', 'reg:mode:full'}))
async def registration_mode(call: CallbackQuery, state: FSMContext, settings: Settings, user=None):
    if user is not None and (user.is_archived or user.is_blocked or user.application_status in {ApplicationStatus.APPROVED, ApplicationStatus.PENDING}):
        await call.answer('Анкета уже отправлена.', show_alert=True)
        return
    await call.answer()
    await _begin_registration(call.message, state, settings, call.from_user.id)


@router.callback_query(F.data.in_({'registration:start', 'registration:reapply'}))
async def registration_start(
    call: CallbackQuery,
    state: FSMContext,
    bot: Bot,
    settings: Settings,
    user,
) -> None:
    await call.answer()
    if user is not None:
        if (call.data == 'registration:reapply' and not user.is_blocked and not user.is_archived
            and user.application_status in {ApplicationStatus.REJECTED, ApplicationStatus.NEEDS_INFO}):
            try:
                subscribed = await is_channel_member(bot, call.from_user.id, settings)
            except SubscriptionCheckError:
                subscribed = False
            if not subscribed:
                await call.message.answer(texts.SUBSCRIPTION_REQUIRED, reply_markup=subscription_keyboard(settings.era_channel_url))
                return
            if await offer_registration_resume(call.message, state):
                return
            await state.clear()
            await state.update_data(resubmission=True)
            await _begin_registration(call.message, state, settings, call.from_user.id)
            return
        await call.message.answer(application_status_message(user.application_status),
            reply_markup=pending_registration_keyboard(settings.era_channel_url, can_reapply=user.application_status in {
                ApplicationStatus.REJECTED, ApplicationStatus.NEEDS_INFO}) if user.application_status != ApplicationStatus.APPROVED else None)
        if user.application_status == ApplicationStatus.APPROVED:
            await call.message.answer(
                texts.MAIN_MENU,
                reply_markup=main_inline_keyboard(
                    privileged=user.role in PRIVILEGED_ROLES,
                    admin=user.role == Role.ADMIN,
                    miniapp_url=settings.effective_miniapp_url,
                ),
            )
        return
    try:
        subscribed = await is_channel_member(bot, call.from_user.id, settings)
    except SubscriptionCheckError:
        await call.message.answer(
            getattr(
                texts,
                "SUBSCRIPTION_CHECK_UNAVAILABLE",
                "Проверка подписки временно недоступна. Попробуйте позже или напишите администратору.",
            ),
            reply_markup=subscription_keyboard(settings.era_channel_url),
        )
        return
    if not subscribed:
        await call.message.answer(
            texts.SUBSCRIPTION_REQUIRED,
            reply_markup=subscription_keyboard(settings.era_channel_url),
        )
        return
    if await offer_registration_resume(call.message, state):
        return
    await state.clear()
    await _begin_registration(call.message, state, settings, call.from_user.id)


def _split_full_name(value: str) -> tuple[str, str] | None:
    parts = [item for item in value.split() if item]
    if len(parts) < 2 or len(parts[0]) > 100 or len(' '.join(parts[1:])) > 100:
        return None
    return parts[0], " ".join(parts[1:])


@router.message(RegistrationStates.full_name)
async def registration_full_name(message: Message, state: FSMContext) -> None:
    value = clean_text(message.text or "", 180)
    parsed = _split_full_name(value or "")
    if parsed is None:
        await message.answer(texts.REG_FULL_NAME_ERROR, parse_mode="HTML")
        return
    first_name, last_name = parsed
    await state.update_data(first_name=first_name, last_name=last_name)
    await state.set_state(RegistrationStates.age)
    await message.answer(texts.REG_AGE, parse_mode="HTML")


@router.message(RegistrationStates.age)
async def registration_age(message: Message, state: FSMContext) -> None:
    value = parse_age(message.text or "")
    if value is None:
        await message.answer(texts.REG_AGE_ERROR, parse_mode="HTML")
        return
    await state.update_data(age=value, birth_date=None)
    await state.set_state(RegistrationStates.country)
    await message.answer(texts.REG_COUNTRY, parse_mode="HTML")


@router.message(RegistrationStates.country)
async def registration_country(message: Message, state: FSMContext) -> None:
    value = clean_text(message.text or "", 100)
    if not value:
        await message.answer("Напишите название страны текстом.")
        return
    await state.update_data(country=value)
    await state.set_state(RegistrationStates.region)
    await message.answer(texts.REG_REGION, parse_mode="HTML")


@router.message(RegistrationStates.region)
async def registration_region(message: Message, state: FSMContext) -> None:
    value = clean_text(message.text or "", 120)
    if not value:
        await message.answer("Напишите регион или город текстом.")
        return
    await state.update_data(region=value, city=value[:100])
    await state.set_state(RegistrationStates.email)
    await message.answer(texts.REG_EMAIL, parse_mode="HTML")


@router.message(RegistrationStates.email)
async def registration_email(message: Message, state: FSMContext) -> None:
    value = normalize_email(message.text or "")
    if value is None:
        await message.answer(texts.REG_EMAIL_ERROR, parse_mode="HTML")
        return
    await state.update_data(email=value)
    await state.set_state(RegistrationStates.education_work)
    await message.answer(texts.REG_EDUCATION, parse_mode="HTML")


@router.message(RegistrationStates.education_work)
async def registration_education(message: Message, state: FSMContext) -> None:
    value = clean_text(message.text or "", 255)
    if not value:
        await message.answer(texts.INVALID_INPUT)
        return
    await state.update_data(education_work=value)
    await state.set_state(RegistrationStates.occupation)
    await message.answer(texts.REG_OCCUPATION, parse_mode="HTML")


@router.message(RegistrationStates.occupation)
async def registration_occupation(message: Message, state: FSMContext) -> None:
    value = clean_text(message.text or "", 255)
    if not value:
        await message.answer(texts.INVALID_INPUT)
        return
    await state.update_data(occupation=value)
    await state.set_state(RegistrationStates.skills)
    await message.answer(texts.REG_SKILLS, parse_mode="HTML")


@router.message(RegistrationStates.skills)
async def registration_skills(message: Message, state: FSMContext) -> None:
    skills = _parse_skills(message.text or "")
    if not skills:
        await message.answer("Перечислите навыки или напишите, чему хотите научиться.")
        return
    await state.update_data(skills=skills)
    await state.set_state(RegistrationStates.directions)
    await message.answer(
        texts.REG_DIRECTION_SIMPLE, parse_mode="HTML",
        reply_markup=directions_keyboard("both"),
    )


@router.callback_query(RegistrationStates.directions, F.data.startswith("reg:dir:"))
async def registration_directions(call: CallbackQuery, state: FSMContext) -> None:
    await call.answer()
    key = call.data.rsplit(":", 1)[-1]
    data = await state.get_data()
    selected = set(data.get("selected_directions", []))

    if key == "done":
        if not selected:
            await call.message.answer(texts.REG_DIRECTION_REQUIRED, parse_mode="HTML")
            return
        names = [DIRECTION_OPTIONS[item] for item in selected if item != "participate"]
        departments: list[str] = []
        if any(item in selected for item in ("leadership", "culture", "interactive")):
            departments.append("Внутренние связи")
        if any(item in selected for item in ("international", "media", "social")):
            departments.append("Внешние связи")
        await state.update_data(directions=names, departments=departments)
        await state.set_state(RegistrationStates.experience)
        await call.message.answer(texts.REG_EXPERIENCE_SIMPLE, parse_mode="HTML")
        return

    if key not in DIRECTION_OPTIONS:
        return
    if key == "participate":
        selected = {"participate"} if "participate" not in selected else set()
    else:
        selected.discard("participate")
        if key in selected:
            selected.remove(key)
        else:
            selected.add(key)
    await state.update_data(selected_directions=list(selected))
    await call.message.edit_reply_markup(
        reply_markup=directions_keyboard("both", selected)
    )


@router.message(RegistrationStates.experience)
async def registration_experience(message: Message, state: FSMContext) -> None:
    value = clean_text(message.text or "", 1200)
    if not value:
        await message.answer(texts.INVALID_INPUT)
        return
    await state.update_data(experience=value)
    await state.set_state(RegistrationStates.available_time)
    await message.answer(texts.REG_TIME, parse_mode="HTML", reply_markup=time_keyboard())


@router.callback_query(
    RegistrationStates.available_time,
    F.data.startswith("reg:time:"),
)
async def registration_available_time(call: CallbackQuery, state: FSMContext) -> None:
    await call.answer()
    key = call.data.rsplit(":", 1)[-1]
    if key not in TIME_VALUES:
        return
    await state.update_data(available_time=TIME_VALUES[key])
    await state.set_state(RegistrationStates.desired_path)
    await call.message.answer(texts.REG_PATH, reply_markup=desired_path_keyboard())


@router.callback_query(RegistrationStates.desired_path, F.data.startswith('reg:path:'))
async def registration_desired_path(call: CallbackQuery, state: FSMContext) -> None:
    choices = ['Участник', 'Активист', 'Лидер', 'Руководитель', 'Совет']
    key = call.data.rsplit(':', 1)[-1]
    if not key.isdigit() or not 0 <= int(key) < len(choices):
        await call.answer('Выберите вариант кнопкой.', show_alert=True)
        return
    await call.answer()
    await state.update_data(desired_path=choices[int(key)])
    await state.set_state(RegistrationStates.motivation)
    await call.message.answer(texts.REG_MOTIVATION, parse_mode="HTML")


def _registration_review_text(data: dict) -> str:
    directions = ", ".join(data.get("directions") or []) or "Пока просто участвовать"
    full_name = f"{data.get('first_name', '')} {data.get('last_name', '')}".strip()
    return (
        f"{texts.REG_REVIEW_TITLE}\n\n"
        f"Имя: <b>{html.escape(full_name)}</b>\n"
        f"Возраст: {html.escape(str(data.get('age') or '—'))}\n"
        f"Страна: {html.escape(str(data.get('country') or '—'))}\n"
        f"Регион / город: {html.escape(str(data.get('region') or '—'))}\n"
        f"Email: {html.escape(str(data.get('email') or '—'))}\n"
        + (f"Соцсеть / портфолио: {html.escape(str(data['social_url']))}\n" if data.get('social_url') else "")
        + (f"Телефон: {html.escape(str(data['phone']))}\n" if data.get('phone') else "")
        +
        f"Учёба / работа: {html.escape(str(data.get('education_work') or '—'))}\n"
        f"Занятие: {html.escape(str(data.get('occupation') or '—'))}\n"
        f"Навыки: {html.escape(', '.join(data.get('skills') or []) or '—')}\n"
        f"Интересы: {html.escape(directions)}\n"
        f"Время: {html.escape(str(data.get('available_time') or '—'))}\n"
        f"Формат участия: {html.escape(str(data.get('desired_path') or '—'))}\n\n"
        f"Фото: {'добавлено' if data.get('profile_photo_file_id') else 'не добавлено (необязательно)'}\n\n"
        f"<b>Опыт / чем полезны</b>\n{html.escape(str(data.get('experience') or '—'))}\n\n"
        f"<b>Почему ЭРА</b>\n{html.escape(str(data.get('motivation') or '—'))}"
    )


def _review_chunks(text):
    """Split on complete HTML lines; count decoded UTF-16, Telegram's real limit."""
    chunks, current, units = [], '', 0
    for line in text.splitlines(keepends=True):
        plain = html.unescape(line.replace('<b>', '').replace('</b>', ''))
        size = len(plain.encode('utf-16-le')) // 2
        if current and units + size > 3500:
            chunks.append(current.rstrip())
            current, units = '', 0
        current += line
        units += size
    if current.strip():
        chunks.append(current.rstrip())
    return chunks


@router.message(RegistrationStates.motivation)
async def registration_motivation(message: Message, state: FSMContext) -> None:
    value = clean_text(message.text or "", 1200)
    if not value:
        await message.answer(texts.INVALID_INPUT)
        return
    await state.update_data(motivation=value)
    await state.set_state(RegistrationStates.social_url)
    await message.answer(_SOCIAL_PROMPT, reply_markup=_social_keyboard())


async def _show_registration_review(message: Message, state: FSMContext) -> None:
    data = await state.get_data()
    await state.set_state(RegistrationStates.review)
    if data.get('profile_photo_file_id'):
        if not await safe_answer_photo(message, data['profile_photo_file_id'], caption='Фото для анкеты'):
            await message.answer('Фото не удалось показать. Добавьте его заново кнопкой ниже.')
    chunks = _review_chunks(_registration_review_text(data))
    for index, chunk in enumerate(chunks):
        await message.answer(chunk, parse_mode='HTML',
            reply_markup=registration_review_keyboard(has_photo=bool(data.get('profile_photo_file_id'))) if index == len(chunks)-1 else None)


_PHOTO_PROMPT = '📷 Фото для анкеты — по желанию. Пришлите обычное фото в Telegram или нажмите «Продолжить без фото». Снимок увидит только команда, рассматривающая заявку. Это не согласие на публичную публикацию фотографии.'
_SOCIAL_PROMPT = 'Ссылка на Ваш профиль или портфолио (необязательно). Отправьте https-ссылку или пропустите этот шаг.'


def _social_keyboard():
    return InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text='Пропустить', callback_data='reg:social:skip')]])


async def _after_social(message, state):
    # Photo is optional: all answers go straight to review. The review
    # offers a separate upload action without blocking submission.
    await _show_registration_review(message, state)


@router.callback_query(RegistrationStates.social_url, F.data == 'reg:social:skip')
async def registration_social_skip(call: CallbackQuery, state: FSMContext):
    await call.answer()
    # A skipped question never erases a previously entered link.
    await state.update_data(social_step_completed=True)
    await _after_social(call.message, state)


@router.message(RegistrationStates.social_url)
async def registration_social(message: Message, state: FSMContext):
    url = _normalize_url(message.text or '')
    if not url:
        await message.answer('Проверьте ссылку или нажмите «Пропустить».', reply_markup=_social_keyboard())
        return
    await state.update_data(social_url=url, social_step_completed=True)
    await _after_social(message, state)


async def _ensure_complete(message, state, data):
    # Old review/consent buttons and in-flight quick forms must collect missing answers,
    # preserving every existing field and referral instead of restarting the registration.
    requirements = [
        ('first_name', RegistrationStates.full_name, texts.REGISTRATION_INTRO),
        ('last_name', RegistrationStates.full_name, texts.REGISTRATION_INTRO),
        ('age', RegistrationStates.age, texts.REG_AGE),
        ('country', RegistrationStates.country, texts.REG_COUNTRY),
        ('region', RegistrationStates.region, texts.REG_REGION),
        ('email', RegistrationStates.email, texts.REG_EMAIL),
        ('education_work', RegistrationStates.education_work, texts.REG_EDUCATION),
        ('occupation', RegistrationStates.occupation, texts.REG_OCCUPATION),
        ('skills', RegistrationStates.skills, texts.REG_SKILLS),
        ('experience', RegistrationStates.experience, texts.REG_EXPERIENCE_SIMPLE),
        ('available_time', RegistrationStates.available_time, texts.REG_TIME),
        ('desired_path', RegistrationStates.desired_path, texts.REG_PATH),
        ('motivation', RegistrationStates.motivation, texts.REG_MOTIVATION),
    ]
    for key, target, prompt in requirements:
        present = data.get('region') or data.get('city') if key == 'region' else data.get(key)
        if not present:
            await state.set_state(target)
            markup = time_keyboard() if key == 'available_time' else desired_path_keyboard() if key == 'desired_path' else None
            await message.answer('Перед отправкой нужно дополнить анкету. Сохранённые ответы остаются в ней.')
            await message.answer(prompt, parse_mode='HTML', reply_markup=markup)
            return False
    return True


def _photo_back_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text='✅ Продолжить без фото', callback_data='reg:photo:skip')],
        [InlineKeyboardButton(text='← Вернуться к анкете', callback_data='reg:photo:back')],
    ])


@router.callback_query(RegistrationStates.review, F.data == 'reg:photo:add')
async def registration_photo_start(call: CallbackQuery, state: FSMContext) -> None:
    await call.answer()
    await state.set_state(RegistrationStates.profile_photo)
    await call.message.answer(_PHOTO_PROMPT, reply_markup=_photo_back_keyboard())


@router.callback_query(RegistrationStates.profile_photo, F.data.in_({'reg:photo:back', 'reg:photo:skip'}))
async def registration_photo_back(call: CallbackQuery, state: FSMContext) -> None:
    await call.answer()
    await _show_registration_review(call.message, state)


@router.message(RegistrationStates.profile_photo, F.photo)
@router.message(RegistrationStates.review, F.photo)
async def registration_photo(message: Message, state: FSMContext) -> None:
    await state.update_data(profile_photo_file_id=message.photo[-1].file_id)
    await _show_registration_review(message, state)


@router.message(RegistrationStates.profile_photo)
async def registration_photo_invalid(message: Message) -> None:
    await message.answer('Можно отправить фотографию обычным фото Telegram или продолжить без неё.',
                         reply_markup=_photo_back_keyboard())


@router.callback_query(F.data == "reg:review:restart")
async def registration_review_restart(call: CallbackQuery, state: FSMContext) -> None:
    await call.answer()
    data = await state.get_data()
    current = await state.get_state()
    if not isinstance(current, str) or not current.startswith('RegistrationStates:'):
        await call.message.answer('Анкета уже закрыта. Начните регистрацию через главное меню.')
        return
    await state.clear()
    await state.update_data(**{key: data[key] for key in ('resubmission', 'registration_mode') if key in data})
    await state.set_state(RegistrationStates.full_name)
    await call.message.answer(texts.REGISTRATION_INTRO, parse_mode="HTML")


@router.callback_query(RegistrationStates.review, F.data == "reg:review:ok")
async def registration_review_ok(call: CallbackQuery, state: FSMContext) -> None:
    await call.answer()
    if not await _ensure_complete(call.message, state, await state.get_data()):
        return
    await state.update_data(consent_policy_version=CURRENT_POLICY_VERSION)
    await state.set_state(RegistrationStates.consent)
    await call.message.answer(CONSENT_SUMMARY, reply_markup=consent_keyboard())


@router.callback_query(RegistrationStates.consent, F.data == "reg:consent:full")
async def full_consent(call: CallbackQuery) -> None:
    await call.answer()
    chunks = consent_full_chunks()
    for index, chunk in enumerate(chunks):
        await call.message.answer(
            chunk,
            reply_markup=consent_keyboard() if index == len(chunks) - 1 else None,
        )


@router.callback_query(RegistrationStates.consent, F.data == "reg:consent:no")
async def no_consent(call: CallbackQuery, state: FSMContext) -> None:
    await call.answer()
    await state.clear()
    await call.message.answer(
        texts.REG_NO_CONSENT, parse_mode="HTML", reply_markup=registration_keyboard()
    )


@router.callback_query(RegistrationStates.consent, F.data == "reg:consent:yes")
async def finish_registration(
    call: CallbackQuery,
    state: FSMContext,
    session: AsyncSession,
    bot: Bot,
    settings: Settings,
) -> None:
    await call.answer()
    data = await state.get_data()
    if data.get("consent_policy_version") != CURRENT_POLICY_VERSION:
        # A long-running Telegram FSM can survive a deploy. Never record
        # consent against a new policy version when the participant only
        # saw the previous one: show the current text and require a fresh
        # explicit click instead.
        await state.update_data(consent_policy_version=CURRENT_POLICY_VERSION)
        await call.message.answer(
            "Условия обработки данных обновились. Пожалуйста, ознакомьтесь "
            "с актуальной версией и подтвердите её ещё раз.\n\n"
            f"{CONSENT_SUMMARY}",
            reply_markup=consent_keyboard(),
        )
        return
    if not await _ensure_complete(call.message, state, data):
        return
    # A consent callback can survive an admin block/archive while the
    # registration FSM remains open. Lock the persisted identity before
    # creating/resubmitting it: configured ADMIN_IDS must not silently
    # re-approve an inactive account through a stale callback.
    existing_user = await session.scalar(
        select(User)
        .where(User.telegram_id == call.from_user.id)
        .with_for_update()
    )
    if existing_user is not None and (existing_user.is_blocked or existing_user.is_archived):
        await state.clear()
        await call.message.answer(
            "Регистрация недоступна для заблокированной или архивированной "
            "учётной записи. Обратитесь к администрации ЭРА."
        )
        return
    resubmitted = False
    if data.get('resubmission'):
        user, resubmitted = await resubmit_user_registration(session, telegram_id=call.from_user.id,
                                                            username=call.from_user.username, data=data)
        created = False
        if not resubmitted:
            await state.clear()
            await call.message.answer('Заявка уже изменилась. Проверьте её текущий статус.')
            return
    else:
        user, created = await create_user_from_registration(
            session, telegram_id=call.from_user.id, username=call.from_user.username, data=data)
    if created:
        now = datetime.now().astimezone()
        session.add(
            SocialProfile(
                user_id=user.id,
                photo_file_id=data.get("profile_photo_file_id"),
                contact_email=user.email,
                created_at=now,
                updated_at=now,
            )
        )
        if data.get("social_url"):
            session.add(
                SocialLink(
                    user_id=user.id,
                    url=data["social_url"],
                    platform=_platform_from_url(data["social_url"]),
                    created_at=now,
                    updated_at=now,
                )
            )

    elif resubmitted and data.get('profile_photo_file_id'):
        profile = await session.scalar(select(SocialProfile).where(SocialProfile.user_id == user.id))
        if profile is None:
            profile = SocialProfile(user_id=user.id)
            session.add(profile)
        profile.photo_file_id = data['profile_photo_file_id']
        profile.contact_email = user.email
        if data.get('social_url'):
            existing_link = await session.scalar(select(SocialLink).where(SocialLink.user_id == user.id, SocialLink.url == data['social_url']))
            if existing_link is None:
                session.add(SocialLink(user_id=user.id, url=data['social_url'], platform=_platform_from_url(data['social_url'])))

    auto_approved_admin = call.from_user.id in settings.admin_ids
    if auto_approved_admin:
        # Preserve bootstrap/admin access semantics, but do not silently
        # hide the registration event: after commit admins receive an
        # explicit "auto-approved" registration notice.
        user.role = Role.ADMIN
        user.application_status = ApplicationStatus.APPROVED
        if created:
            await add_points(
                session,
                user_id=user.id,
                points=5,
                reason="Регистрация в боте",
                approved_by=user.id,
                source_type="registration",
                source_id=user.id,
                idempotency_key=f"registration:{user.id}",
            )
    if created:
        await audit(
            session,
            actor_id=user.id,
            action="user.registered",
            entity_type="user",
            entity_id=user.id,
            new_value={"telegram_id": user.telegram_id},
        )

    # Critical durability boundary: the registration, consent, profile,
    # social link, role/status and audit event are committed BEFORE any
    # Telegram notification or success screen is attempted. The outer bot
    # middleware may later roll back a new transaction if Telegram fails,
    # but it can no longer erase this already-committed registration.
    await session.flush()
    await session.commit()
    await state.clear()

    from app.services.media_membership_service import intent_key, send_welcome
    from app.database.models import AppSetting
    media_intent = await session.scalar(select(AppSetting).where(AppSetting.key == intent_key(user.telegram_id)))
    if media_intent and isinstance(media_intent.value, dict) and media_intent.value.get("status") == "joined":
        await send_welcome(bot, settings, user)

    if user.application_status == ApplicationStatus.APPROVED:
        await call.message.answer(texts.APPLICATION_APPROVED)
        from app.services.application_review_service import send_approval_general_chat_invite

        await send_approval_general_chat_invite(
            bot, settings, user.telegram_id, user_id=user.id,
        )
        await call.message.answer(
            texts.MAIN_MENU,
            reply_markup=main_inline_keyboard(
                privileged=user.role in PRIVILEGED_ROLES,
                admin=user.role == Role.ADMIN,
                miniapp_url=settings.effective_miniapp_url,
            ),
        )
    else:
        await call.message.answer(
            texts.REG_DONE, parse_mode="HTML",
            reply_markup=pending_registration_keyboard(settings.era_channel_url),
        )
    from app.services.event_entry_service import registration_followup
    followup = await registration_followup(
        session, call.from_user.id, approved=user.application_status == ApplicationStatus.APPROVED
    )
    if followup is not None:
        await call.message.answer(followup[0], reply_markup=followup[1])

    if created or resubmitted:
        from app.services.application_review_service import application_review_version
        revision = await application_review_version(session, user.id) if resubmitted else None
        await _notify_admins_registration(
            bot,
            settings,
            session,
            user,
            auto_approved_admin=auto_approved_admin,
            notification_revision=revision,
        )


@router.callback_query(F.data == "registration:status")
async def registration_status(call: CallbackQuery, user, settings: Settings) -> None:
    await call.answer()
    if user is None:
        await call.message.answer(texts.WELCOME)
        return
    if user.application_status == ApplicationStatus.APPROVED:
        await call.message.answer(
            application_status_message(user.application_status),
            reply_markup=main_inline_keyboard(
                privileged=user.role in PRIVILEGED_ROLES,
                admin=user.role == Role.ADMIN,
                miniapp_url=settings.effective_miniapp_url,
            ),
        )
        return
    await call.message.answer(
        application_status_message(user.application_status),
        reply_markup=(
            pending_registration_keyboard(settings.era_channel_url,
                can_reapply=user.application_status in {ApplicationStatus.REJECTED, ApplicationStatus.NEEDS_INFO},
                can_ask=can_ask_as_rejected(user))
        ),
    )
