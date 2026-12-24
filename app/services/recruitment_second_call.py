"""Second 2027 recruitment invitation, approved by the owner on 24.12.2026.

One private message to every eligible member without a submitted application and one general chat post.
Rows go to the recruitment outbox once: the group row marks the round as queued, unique delivery keys and
the campaign lock stop a second run. Remove this module after the campaign closes on 30.12.2026.
"""
import logging
from datetime import datetime, timezone
from html import escape

from aiogram.exceptions import TelegramAPIError, TelegramForbiddenError
from sqlalchemy import func, select

from app.config import Settings
from app.database.models import User
from app.database.recruitment_2027 import RecruitmentApplication, RecruitmentCampaign, RecruitmentDelivery
from app.services import recruitment_2027 as r
from app.services.audit_service import audit
from app.services.goals_2027_plan import YEREVAN

logger = logging.getLogger(__name__)
CAMPAIGN_ID = 1
GROUP_KEY = "r27:1:group3"
INVITE_KEY = "r27:1:invite3:"
REPORT_KEY = "r27:1:undelivered3"
UNTIL = "30 декабря, 20:00"
# The text names every one of these positions, so all of them must still be open.
POSITIONS = {"projects", "projects_dep", "external", "external_dep", "community", "community_dep", "press",
             "people", "secretary"}
TEXT = f"""<b>{{name}}какая роль в «ЭРЕ» твоя?</b>

Набор в руководящую команду на 2027 год ещё открыт. Посмотри, что тебе ближе:

🚀 <b>Запускать идеи</b>
Проектная деятельность: помогать авторам собрать команду и довести проект до результата.

🤝 <b>Договариваться</b>
Внешние связи: находить партнёров и строить сотрудничество.

💬 <b>Объединять людей</b>
Развитие сообщества: встречать новичков и помогать им найти своё дело.

📸 <b>Рассказывать</b>
Пресс-служба: показывать, чем живёт «ЭРА».

🌱 <b>Растить команду</b>
Кадровое развитие: поддерживать руководителей и помогать им расти.

🗂 <b>Держать всё в порядке</b>
Ответственный секретарь Совета: следить за решениями и сроками.

В каждом из трёх департаментов (проекты, внешние связи, сообщество) нужны и руководитель, и заместитель.

В анкете 10 вопросов. Ответы сохраняются, так что можно начать сегодня, а закончить позже.

<b>Заявки принимаем до {UNTIL} по Еревану.</b>"""


def payload(*, group: bool) -> dict:
    apply, roles = r.buttons(CAMPAIGN_ID, group=group)
    return {"parse_mode": "HTML", "buttons": [[{**roles[0], "text": "Выбрать должность"}], apply]}


async def queue_second_call(settings: Settings, session_factory, now: datetime | None = None) -> int:
    """Queue the approved round once. Returns the number of private invitations queued now."""
    now = now or datetime.now(timezone.utc)
    async with session_factory() as session:
        campaign = await session.get(RecruitmentCampaign, CAMPAIGN_ID, with_for_update=True)
        ours = RecruitmentDelivery.delivery_key.like(f"{INVITE_KEY}%") | (RecruitmentDelivery.delivery_key == GROUP_KEY)
        done = (await session.execute(select(RecruitmentDelivery.kind, RecruitmentDelivery.status, func.count())
                                      .where(ours).group_by(RecruitmentDelivery.kind, RecruitmentDelivery.status))).all()
        if done:
            logger.info("Recruitment second call status: %s", [tuple(row) for row in done])
            return 0
        if r.status(campaign, now) != "open" or not 10 <= now.astimezone(YEREVAN).hour < 21:
            return 0
        taken = await r.occupied(session, settings) & POSITIONS
        if (taken or set(campaign.positions) != POSITIONS or r.deadline(campaign.closes) != UNTIL
                or not settings.general_chat_id or not settings.recruitment_2027_delivery_enabled):
            logger.warning("Recruitment second call held: taken=%s positions=%s closes=%s", sorted(taken),
                           campaign.positions, r.deadline(campaign.closes))
            return 0
        applied = set(await session.scalars(select(RecruitmentApplication.user_id).where(
            RecruitmentApplication.campaign_id == CAMPAIGN_ID, RecruitmentApplication.status != "draft")))
        people = [user for user in (await r.audience(session))[0] if user.id not in applied]
        session.add(RecruitmentDelivery(
            campaign_id=CAMPAIGN_ID, delivery_key=GROUP_KEY, chat_id=settings.general_chat_id, kind="group",
            text=TEXT.replace("{name}какая", "Какая"), payload=payload(group=True), status="queued"))
        for user in people:
            r.queue_message(session, f"{INVITE_KEY}{user.id}", user, "invite", r.personalize(TEXT, user),
                            CAMPAIGN_ID, payload(group=False))
        await audit(session, actor_id=settings.era_chair_user_id, action="recruitment2027.reinvite",
                    entity_type="era_recruitment_campaign", entity_id=CAMPAIGN_ID,
                    new_value={"recipients": len(people), "round": 3})
        await session.commit()
        logger.info("Recruitment second call queued: recipients=%s applied=%s", len(people), len(applied))
        return len(people)


async def refusal(bot, chat_id: int) -> str:
    """Why Telegram refuses this chat now. The probe shows no message even when it succeeds."""
    try:
        await bot.send_chat_action(chat_id, "typing")
    except TelegramForbiddenError as exc:
        text = str(exc).casefold()
        if "deactivated" in text:
            return "аккаунт удалён"
        if "blocked" in text:
            return "бот заблокирован"
        return "Telegram не разрешает писать"
    except TelegramAPIError:
        return "причину узнать не удалось"
    return "сейчас бот снова может писать"


async def report_undelivered(bot, settings: Settings, session_factory) -> int:
    """Send the chair, once and privately, the names behind the undelivered invitations."""
    async with session_factory() as session:
        if await session.scalar(select(RecruitmentDelivery.id).where(RecruitmentDelivery.delivery_key == REPORT_KEY)):
            return 0
        invites = (await session.execute(
            select(RecruitmentDelivery.status, User).join(User, User.id == RecruitmentDelivery.user_id)
            .where(RecruitmentDelivery.delivery_key.like(f"{INVITE_KEY}%")).order_by(User.id))).all()
        chair = await r.chair_recipient(session, settings)
        failed = [user for state, user in invites if state == "failed"]
        if chair is None or not failed or any(state in {"queued", "sending"} for state, _ in invites):
            return 0
        lines = []
        for number, user in enumerate(failed, 1):
            name = f'<a href="tg://user?id={user.telegram_id}">{escape(r.display_name(user))}</a>'
            handle = f" (@{escape(user.username)})" if user.username else ""
            lines.append(f"{number}. {name}{handle}: {await refusal(bot, user.telegram_id)}")
        r.queue_message(session, REPORT_KEY, chair, "chair_card",
                        "<b>Кому не дошло приглашение 24 декабря</b>\n\n" + "\n".join(lines),
                        CAMPAIGN_ID, {"parse_mode": "HTML"})
        await session.commit()
        logger.info("Recruitment second call report queued: undelivered=%s", len(failed))
        return len(failed)
