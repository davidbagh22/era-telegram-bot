"""New Year greeting, text approved by the owner on 02.01.2027.

One private message to every active member. Rows go to the existing outbox once: any stored row of this
round stops a second run, and unique delivery keys stop parallel ones. Remove this module after 02.01.2027.
"""
import logging
from datetime import date, datetime, time, timezone

from sqlalchemy import func, select

from app.config import Settings
from app.database.recruitment_2027 import RecruitmentDelivery
from app.services import recruitment_2027 as r
from app.services.audit_service import audit
from app.services.goals_2027_plan import YEREVAN

logger = logging.getLogger(__name__)
KEY = "new-year-2027:"
DAY, FROM, TO = date(2027, 1, 2), time(18, 10), time(21)
TEXT = """<b>С Новым годом, ЭРА!</b> 🔥

Пусть 2027-й принесёт смелые идеи, верных друзей и дела, которыми хочется гордиться.

Пока все отдыхают, мы делаем ЭРА удобнее. Теперь её можно вывести на экран телефона и открывать одним касанием:

1. Откройте приложение ЭРА в боте
2. Перейдите в раздел «Я»
3. Нажмите «ЭРА на экран телефона»
4. Подтвердите добавление

Хороших праздников. Впереди наш год!"""
PAYLOAD = {"parse_mode": "HTML", "buttons": [[{"text": "Открыть ЭРА", "app": "home"}]]}


async def queue_greeting(settings: Settings, session_factory, now: datetime | None = None) -> int:
    """Queue the greeting once, in the approved evening only. Returns the number of messages queued now."""
    local = (now or datetime.now(timezone.utc)).astimezone(YEREVAN)
    async with session_factory() as session:
        done = (await session.execute(select(RecruitmentDelivery.status, func.count()).where(
            RecruitmentDelivery.delivery_key.like(f"{KEY}%")).group_by(RecruitmentDelivery.status))).all()
        if done:
            logger.info("New Year greeting status: %s", [tuple(row) for row in done])
            return 0
        if (local.date() != DAY or not FROM <= local.time() < TO
                or not settings.recruitment_2027_delivery_enabled
                or not settings.effective_miniapp_url.startswith("https://")):
            return 0
        people, unavailable = await r.audience(session)
        for user in people:
            # The outbox only sends known kinds; "invite" is its ordinary private member message.
            r.queue_message(session, f"{KEY}{user.id}", user, "invite", TEXT, None, PAYLOAD)
        await audit(session, actor_id=settings.era_chair_user_id, action="new_year_2027.greeting",
                    entity_type="broadcast", entity_id=None, new_value={"recipients": len(people)})
        await session.commit()
        logger.info("New Year greeting queued: recipients=%s unavailable=%s", len(people), unavailable)
        return len(people)
