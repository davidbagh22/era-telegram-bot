"""ERA 2027 leadership selection.

Nothing here appoints anyone or sends anything on its own. The chair confirms a
preview before a campaign exists; deliveries are queued in an outbox and only
sent by ``deliver_due`` when ``RECRUITMENT_2027_DELIVERY_ENABLED`` is on. Every
message uses ``safe_send_once`` so an uncertain result is never repeated.
"""
from __future__ import annotations

import hashlib
import io
import json
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.database.models import Office, Task, User, UserOffice
from app.database.recruitment_2027 import (
    RecruitmentApplication, RecruitmentCampaign, RecruitmentDelivery, RecruitmentReferral,
)
from app.services.goals_2027 import eligible
from app.services.goals_2027_plan import POSITIONS, YEREVAN
from app.services.leadership_permission_service import is_assignment_active

ROLE_INFO = {
    "projects": ("5–7", "Помоги участнику с идеей без команды и бюджета запустить проект за 30 дней."),
    "external": ("4–6", "Выбери трёх партнёров, опиши взаимную пользу и составь первое обращение к одному из них."),
    "community": ("5–7", "Из 30 новичков остались активными пять. Предложи план возвращения и способ проверки результата."),
    "press": ("6–8", "Подготовь план освещения события через две недели, пример публикации и критерии успеха."),
    "people": ("3–5", "У трёх руководителей повторяются пропуски и задержки. Как выяснить причины и помочь команде?"),
    "secretary": ("3–4", "По учебному описанию встречи составь протокол с решениями, исполнителями и сроками."),
    "legal": ("согласуется отдельно", "Предложи порядок приёма и передачи обращений с учётом конфиденциальности "
              "и компетенции команды."),
}
LEGAL_TITLE = "Команда правовой помощи"
LEGAL_GOALS = ["Принимать обращения участников и передавать их по компетенции.",
               "Соблюдать конфиденциальность и сроки ответа.",
               "Готовить памятки по типовым вопросам."]
TERMS = ("Срок полномочий — год с даты назначения. Отчёт по понедельникам, оценка каждые четыре месяца. "
         "Назначение не гарантирует вознаграждение, поездки или международные программы.")
LIMITS = ("Без решения председателя нельзя брать финансовые обязательства, подписывать договоры, "
          "публиковать персональные данные и закрытые поручения.")

QUESTIONS = [
    "Почему ты выбрал эту должность?",
    "Что бы ты первым делом изменил в ЭРА и почему?",
    "Вспомни задачу, за которую ты отвечал лично. Что получилось и с какими сложностями ты столкнулся?",
    "Давид и Елена недоступны три дня. По твоему направлению нужно срочное решение. "
    "Что ты решишь самостоятельно, а что отложишь до согласования?",
    "Сколько часов в неделю ты готов выделять и когда доступен? До 2, 3–5, 6–8, 9–12, больше 12 часов.",
    "Какие три действия ты выполнишь за первые 30 дней? Как поймёшь, что каждое из них помогло?",
    "Участник второй раз срывает срок. Как ты с ним поговоришь и что сделаешь дальше?",
    "По каким результатам через год поймёшь, что справился?",
    "Готов ли ты рассмотреть другую должность или место в команде?",
    "Что ещё нам важно знать? По желанию добавь ссылку на портфолио, резюме или проект.",
]
OPTIONAL = {9}  # the tenth answer may stay empty
ANSWER_LIMIT = 2000
# Selection criteria and maxima: 10+15+15+15+20+15+10 = 100.
CRITERIA = [("Понимание целей ЭРА", 10), ("Мотивация и ответственность", 15), ("Самостоятельность", 15),
            ("План первых 30 дней", 15), ("Практика", 20), ("Работа с людьми", 15), ("Доступность", 10)]
FINAL = {"appointed", "withdrawn", "rejected"}
DECISIONS = {"interview", "recommended", "reserve", "rejected", "approved"}
CHAIR_ONLY = {"approved", "rejected"}
PRACTICE_HOURS = 48


class RecruitmentError(ValueError):
    """Message is shown to the user as is."""


def utc(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def title(key: str) -> str:
    return LEGAL_TITLE if key == "legal" else POSITIONS[key][0]


def band(total: int | None) -> str | None:
    if total is None:
        return None
    if total >= 85:
        return "К назначению"
    if total >= 70:
        return "Дополнительное рассмотрение"
    if total >= 55:
        return "Кадровый резерв или команда направления при согласии кандидата"
    return "Индивидуальные рекомендации по развитию"


def total(scores: list[float] | None) -> int | None:
    """Only the final score is rounded."""
    if not scores or len(scores) != len(CRITERIA):
        return None
    return int(sum(scores) + 0.5)


def practice_points(marks: list[int]) -> float:
    """Concreteness, realism, usefulness: 0–2 each, scaled to the 20-point criterion."""
    if len(marks) != 3 or any(m not in (0, 1, 2) for m in marks):
        raise RecruitmentError("Практику оценивают по трём критериям от 0 до 2.")
    return sum(marks) * 20 / 6


def validate_scores(scores: list[float]) -> list[float]:
    if len(scores) != len(CRITERIA):
        raise RecruitmentError("Нужно оценить все семь критериев.")
    for value, (_, top) in zip(scores, CRITERIA, strict=True):
        if not 0 <= float(value) <= top:
            raise RecruitmentError("Балл выходит за пределы критерия.")
    return [float(v) for v in scores]


def status(campaign: RecruitmentCampaign | None, now: datetime) -> str | None:
    if campaign is None:
        return None
    if campaign.status == "cancelled":
        return "cancelled"
    if now < utc(campaign.opens):
        return "scheduled"
    if now < utc(campaign.closes):
        return "open"
    if now < utc(campaign.review_until):
        return "review"
    return "closed"


async def occupied(session: AsyncSession, settings: Settings) -> set[str]:
    from app.services.goals_2027 import roster
    people = await roster(session, settings, datetime.now(YEREVAN).date())
    return {role for roles in people.values() for role in roles}


async def vacancies(session: AsyncSession, settings: Settings) -> list[dict]:
    taken = await occupied(session, settings)
    rows = []
    for key, (hours, practice) in ROLE_INFO.items():
        goals = LEGAL_GOALS if key == "legal" else POSITIONS[key][1]
        rows.append({"key": key, "title": title(key), "hours": hours, "practice": practice, "goals": goals,
                     "limits": LIMITS, "terms": TERMS, "vacant": key == "legal" or key not in taken})
    return rows


async def current(session: AsyncSession) -> RecruitmentCampaign | None:
    return await session.scalar(
        select(RecruitmentCampaign).where(RecruitmentCampaign.status != "cancelled")
        .order_by(RecruitmentCampaign.id.desc()).limit(1)
    )


def campaign_dict(c: RecruitmentCampaign | None, now: datetime) -> dict | None:
    if c is None:
        return None
    return {"id": c.id, "opens": utc(c.opens).isoformat(), "closes": utc(c.closes).isoformat(),
            "review_until": utc(c.review_until).isoformat(), "positions": c.positions, "status": status(c, now)}


def application_dict(a: RecruitmentApplication, name: str = "") -> dict:
    visible = a.status if a.status != "recommended" else "recommended"
    return {"id": a.id, "position": a.position, "name": name, "user_id": a.user_id, "answers": a.answers,
            "reserve_consent": a.reserve_consent, "status": visible, "practice": a.practice,
            "practice_due": a.practice_due and utc(a.practice_due).isoformat(),
            "feedback": a.feedback if a.status in FINAL | {"approved", "reserve"} else "",
            "interview_at": a.interview_at and utc(a.interview_at).isoformat(),
            "submitted_at": a.submitted_at and utc(a.submitted_at).isoformat()}


# ----- launch -------------------------------------------------------------------------------

def schedule_check(positions: list[str], opens: datetime, closes: datetime) -> None:
    if not positions or any(p not in ROLE_INFO for p in positions):
        raise RecruitmentError("Выберите должности из списка.")
    if "chair" in positions:
        raise RecruitmentError("Вакансию председателя не публикуем.")
    if "legal" in positions and len(positions) > 1:
        raise RecruitmentError("Набор в команду правовой помощи ведётся отдельно.")
    days = (utc(closes) - utc(opens)).total_seconds() / 86400
    if not 7 <= days <= 10:
        raise RecruitmentError("Заявки принимаются от 7 до 10 дней.")


async def audience(session: AsyncSession) -> tuple[list[User], int]:
    users = list(await session.scalars(select(User).where(*eligible()).order_by(User.id)))
    reachable = [u for u in users if u.telegram_id]
    return reachable, len(users) - len(reachable)


def texts(positions: list[str], closes: datetime) -> tuple[str, str]:
    """Wording from the 2027 ToR. Only open directions are listed. ``{name}`` is filled per recipient."""
    roles = "\n".join("• " + title(p) for p in positions)
    local = utc(closes).astimezone(YEREVAN)
    when = f"{local:%d.%m.%Y}, {local:%H:%M}"
    if positions == ["legal"]:
        group = ("Открываем отдельный набор в команду правовой помощи ЭРА.\n\n" + roles +
                 f"\n\nЗаявки принимаем до {when} по Еревану.")
        return group, ("{name}Открыт набор в команду правовой помощи ЭРА. "
                       f"Подать заявку можно до {when} по Еревану.")
    group = ("Кто возьмёт на себя следующее направление ЭРА?\n\n"
             "Открываем набор в команду ЭРА на 2027 год. Можно помогать новичкам найти своё место, вести проекты "
             "или договариваться с партнёрами. В каждой карточке видно, за что вы будете отвечать и сколько "
             "времени это займёт.\n\n" + roles +
             f"\n\nВыберите роль и расскажите, с чего начнёте. Заявки принимаем до {when} по Еревану.")
    personal = ("{name}какую задачу в ЭРА тебе хотелось бы взять на себя? Мы открыли набор. Посмотри, где сейчас "
                "нужна помощь, и предложи свой первый шаг.\n\n" + roles +
                f"\n\nПодать заявку можно до {when} по Еревану. Выбрать роль — /recruit или Mini App.")
    return group, personal


def personalize(template: str, user: User) -> str:
    name = (user.first_name or "").strip()
    if name:
        return template.replace("{name}", name + ", ", 1)
    text = template.replace("{name}", "", 1)
    return text[:1].upper() + text[1:]


def preview_key(positions: list[str], opens: datetime, closes: datetime, group: str, personal: str,
                recipients: int) -> str:
    raw = json.dumps([sorted(positions), utc(opens).isoformat(), utc(closes).isoformat(), group, personal,
                      recipients], ensure_ascii=False)
    return hashlib.sha256(raw.encode()).hexdigest()


async def preview(session: AsyncSession, settings: Settings, positions: list[str], opens: datetime,
                  closes: datetime) -> dict:
    schedule_check(positions, opens, closes)
    group, personal = texts(positions, closes)
    people, unavailable = await audience(session)
    active = await current(session)
    return {"key": preview_key(positions, opens, closes, group, personal, len(people)), "group": group,
            "personal": personal, "recipients": len(people), "unavailable": unavailable,
            "chat": "Общий чат ЭРА" if settings.general_chat_id else "Общий чат не настроен",
            "can_launch": status(active, datetime.now(timezone.utc)) in {"closed", None}}


async def launch(session: AsyncSession, settings: Settings, chair: User, positions: list[str], opens: datetime,
                 closes: datetime, key: str) -> RecruitmentCampaign:
    """One campaign, one group post and one personal invitation per reachable member."""
    shown = await preview(session, settings, positions, opens, closes)
    if shown["key"] != key:
        raise RecruitmentError("Аудитория или текст изменились. Откройте предпросмотр снова.")
    if not shown["can_launch"]:
        raise RecruitmentError("Предыдущий набор ещё не завершён.")
    campaign = RecruitmentCampaign(created_by=chair.id, preview_key=key, positions=positions, opens=utc(opens),
                                   closes=utc(closes), review_until=utc(closes) + timedelta(days=7),
                                   status="active")
    session.add(campaign)
    await session.flush()
    if settings.general_chat_id:
        session.add(RecruitmentDelivery(campaign_id=campaign.id, delivery_key=f"r27:{campaign.id}:group",
                                        chat_id=settings.general_chat_id, kind="group", text=shown["group"],
                                        status="queued"))
    people, _ = await audience(session)
    for user in people:
        session.add(RecruitmentDelivery(campaign_id=campaign.id, delivery_key=f"r27:{campaign.id}:invite:{user.id}",
                                        chat_id=user.telegram_id, user_id=user.id, kind="invite",
                                        text=personalize(shown["personal"], user), status="queued"))
    return campaign


async def cancel(session: AsyncSession, campaign_id: int) -> int:
    campaign = await session.get(RecruitmentCampaign, campaign_id, with_for_update=True)
    if campaign is None:
        raise RecruitmentError("Набор не найден.")
    campaign.status = "cancelled"
    rows = await session.scalars(select(RecruitmentDelivery).where(
        RecruitmentDelivery.campaign_id == campaign_id, RecruitmentDelivery.status == "queued"))
    count = 0
    for row in rows:
        row.status = "cancelled"
        count += 1
    return count


async def delivery_stats(session: AsyncSession, campaign_id: int | None) -> dict[str, int]:
    if campaign_id is None:
        return {}
    rows = await session.execute(select(RecruitmentDelivery.status, func.count()).where(
        RecruitmentDelivery.campaign_id == campaign_id).group_by(RecruitmentDelivery.status))
    return {k: int(v) for k, v in rows}


def queue_message(session: AsyncSession, key: str, user: User, kind: str, text: str,
                  campaign_id: int | None = None) -> None:
    if user.telegram_id:
        session.add(RecruitmentDelivery(campaign_id=campaign_id, delivery_key=key, chat_id=user.telegram_id,
                                        user_id=user.id, kind=kind, text=text, status="queued"))


RECRUITMENT_KINDS = ("group", "invite", "referral", "question", "chair_card", "practice", "decision")
# Leadership notices share the outbox but follow the governance switch.
GOVERNANCE_KINDS = ("welcome", "risk", "council_task")


def allowed_kinds(settings: Settings) -> tuple[str, ...]:
    kinds: tuple[str, ...] = ()
    if settings.recruitment_2027_delivery_enabled:
        kinds += RECRUITMENT_KINDS
    if settings.goals_2027_reminders_enabled:
        kinds += GOVERNANCE_KINDS
    return kinds


async def deliver_due(session_factory, bot, settings: Settings, limit: int = 25,
                      now: datetime | None = None) -> int:
    """Send queued messages once. Unknown outcomes are stored as ``uncertain`` and never repeated."""
    kinds = allowed_kinds(settings)
    if not kinds:
        return 0
    from app.services.notification_service import safe_send_once
    async with session_factory() as session:
        # A campaign launched ahead of time stays silent until it opens.
        now = now or datetime.now(timezone.utc)
        scheduled = [c.id for c in await session.scalars(select(RecruitmentCampaign).where(
            RecruitmentCampaign.status == "active")) if utc(c.opens) > now]
        query = select(RecruitmentDelivery).where(
            RecruitmentDelivery.status == "queued", RecruitmentDelivery.kind.in_(kinds))
        if scheduled:
            query = query.where(RecruitmentDelivery.campaign_id.is_(None)
                                | RecruitmentDelivery.campaign_id.not_in(scheduled))
        rows = list(await session.scalars(query.order_by(RecruitmentDelivery.id).limit(limit)
                                          .with_for_update(skip_locked=True)))
        for row in rows:
            row.status = "sending"
        await session.commit()
    sent = 0
    for row in rows:
        try:
            result = await safe_send_once(bot, settings, row.chat_id, row.text, delivery_key=row.delivery_key,
                                          notification_type="recruitment_2027", max_attempts=1)
            outcome = "sent" if result.sent else ("failed" if result.status == "failed" else "uncertain")
            error = result.error_code
        except Exception as exc:  # noqa: BLE001 - an unknown outcome must not be replayed
            outcome, error = "uncertain", type(exc).__name__
        async with session_factory() as session:
            stored = await session.get(RecruitmentDelivery, row.id)
            stored.status, stored.error = outcome, error
            await session.commit()
        sent += outcome == "sent"
    return sent


async def retry_failed(session: AsyncSession, campaign_id: int) -> int:
    """Requeue only deliveries confirmed as failed. Uncertain ones stay as they are."""
    rows = await session.scalars(select(RecruitmentDelivery).where(
        RecruitmentDelivery.campaign_id == campaign_id, RecruitmentDelivery.status == "failed"))
    count = 0
    for row in rows:
        row.status, row.delivery_key, count = "queued", row.delivery_key + ":r", count + 1
    return count


# ----- applicant -----------------------------------------------------------------------------

async def open_campaign(session: AsyncSession, campaign_id: int, now: datetime) -> RecruitmentCampaign:
    campaign = await session.get(RecruitmentCampaign, campaign_id)
    if campaign is None or status(campaign, now) != "open":
        raise RecruitmentError("Приём заявок сейчас закрыт.")
    return campaign


async def save(session: AsyncSession, settings: Settings, user: User, campaign_id: int, position: str,
               answers: list[str], *, submit: bool, terms: bool, consent: bool, reserve_consent: bool,
               now: datetime) -> RecruitmentApplication:
    campaign = await open_campaign(session, campaign_id, now)
    if position not in campaign.positions:
        raise RecruitmentError("Эта должность не входит в текущий набор.")
    if position not in {v["key"] for v in await vacancies(session, settings) if v["vacant"]}:
        raise RecruitmentError("Должность уже занята.")
    answers = [str(a or "").strip()[:ANSWER_LIMIT] for a in (answers or [])][:len(QUESTIONS)]
    answers += [""] * (len(QUESTIONS) - len(answers))
    app = await session.scalar(select(RecruitmentApplication).where(
        RecruitmentApplication.campaign_id == campaign_id, RecruitmentApplication.user_id == user.id,
        RecruitmentApplication.position == position).with_for_update())
    if app is None:
        app = RecruitmentApplication(campaign_id=campaign_id, user_id=user.id, position=position, status="draft",
                                     answers=answers, practice="", scores=[], recused_ids=[], notes="",
                                     feedback="", terms=False, consent=False, reserve_consent=False)
        session.add(app)
    elif app.status != "draft":
        raise RecruitmentError("Заявка уже отправлена. Повторная заявка на эту должность не создаётся.")
    app.answers, app.reserve_consent = answers, bool(reserve_consent)
    if submit:
        missing = [i + 1 for i, a in enumerate(answers) if not a and i not in OPTIONAL]
        if missing:
            raise RecruitmentError("Ответьте на вопросы: " + ", ".join(map(str, missing)) + ".")
        if not (terms and consent):
            raise RecruitmentError("Подтвердите условия и согласие на обработку данных для отбора.")
        app.terms, app.consent, app.status, app.submitted_at = True, True, "submitted", now
        await session.flush()
        chair = settings.era_chair_user_id and await session.get(User, settings.era_chair_user_id)
        if chair:
            body = "\n".join(f"{i + 1}. {a or '—'}" for i, a in enumerate(answers))
            queue_message(session, f"r27:{campaign_id}:card:{app.id}", chair, "chair_card",
                          f"Новая заявка: {user.first_name} {user.last_name or ''} — «{title(position)}»\n\n"
                          + body[:3500], campaign_id)
    await session.flush()
    return app


async def mine(session: AsyncSession, user: User, application_id: int) -> RecruitmentApplication:
    app = await session.get(RecruitmentApplication, application_id, with_for_update=True)
    if app is None or app.user_id != user.id:
        raise RecruitmentError("Заявка не найдена.")
    return app


async def withdraw(session: AsyncSession, user: User, application_id: int) -> None:
    app = await mine(session, user, application_id)
    if app.status in FINAL:
        raise RecruitmentError("Отбор по заявке уже завершён.")
    app.status = "withdrawn"


async def submit_practice(session: AsyncSession, user: User, application_id: int, text: str,
                          now: datetime) -> None:
    app = await mine(session, user, application_id)
    if app.status != "interview" or app.practice_due is None:
        raise RecruitmentError("Практическое задание ещё не выдано.")
    if now > utc(app.practice_due):
        raise RecruitmentError("Срок практического задания истёк.")
    text = (text or "").strip()
    if not text or len(text) > 4000:
        raise RecruitmentError("Ответ должен занимать не больше одной страницы.")
    app.practice, app.practice_at = text, now


async def recommend(session: AsyncSession, author: User, campaign_id: int, position: str, user_id: int,
                    now: datetime) -> None:
    campaign = await open_campaign(session, campaign_id, now)
    if position not in campaign.positions or user_id == author.id:
        raise RecruitmentError("Рекомендация недоступна.")
    target = await session.scalar(select(User).where(User.id == user_id, *eligible()))
    if target is None:
        raise RecruitmentError("Участник не найден.")
    exists = await session.scalar(select(RecruitmentReferral.id).where(
        RecruitmentReferral.campaign_id == campaign_id, RecruitmentReferral.position == position,
        RecruitmentReferral.user_id == user_id, RecruitmentReferral.author_id == author.id))
    if exists:
        raise RecruitmentError("Вы уже рекомендовали этого участника.")
    session.add(RecruitmentReferral(campaign_id=campaign_id, position=position, user_id=user_id,
                                    author_id=author.id))
    # One voluntary invitation per person and position, however many people recommend them.
    key = f"r27:{campaign_id}:ref:{position}:{user_id}"
    if not await session.scalar(select(RecruitmentDelivery.id).where(RecruitmentDelivery.delivery_key == key)):
        queue_message(session, key, target, "referral",
                      f"Вас рекомендовали на должность «{title(position)}». Подать заявку можно добровольно "
                      "в Mini App, раздел «Набор 2027», или командой /recruit.", campaign_id)


async def question(session: AsyncSession, settings: Settings, author: User, campaign_id: int, position: str,
                   text: str, now: datetime) -> None:
    await open_campaign(session, campaign_id, now)
    text = (text or "").strip()[:1000]
    chair = settings.era_chair_user_id and await session.get(User, settings.era_chair_user_id)
    if not text or not chair:
        raise RecruitmentError("Вопрос не отправлен.")
    stamp = int(now.timestamp())
    queue_message(session, f"r27:{campaign_id}:q:{author.id}:{stamp}", chair, "question",
                  f"Вопрос по должности «{title(position)}» от {author.first_name} {author.last_name or ''}:\n{text}",
                  campaign_id)


# ----- review --------------------------------------------------------------------------------

async def reviewers(session: AsyncSession, settings: Settings) -> dict[int, list[str]]:
    from app.services.goals_2027 import roster
    return await roster(session, settings, datetime.now(YEREVAN).date())


async def candidate_facts(session: AsyncSession, user_id: int) -> tuple[int, int]:
    done = await session.scalar(select(func.count(Task.id)).where(
        Task.assignee_id == user_id, Task.status == "completed"))
    late = await session.scalar(select(func.count(Task.id)).where(
        Task.assignee_id == user_id, Task.status == "overdue"))
    return int(done or 0), int(late or 0)


async def review_queue(session: AsyncSession, reviewer: User, campaign_id: int | None) -> list[dict]:
    if campaign_id is None:
        return []
    rows = await session.execute(
        select(RecruitmentApplication, User.first_name, User.last_name)
        .join(User, User.id == RecruitmentApplication.user_id)
        .where(RecruitmentApplication.campaign_id == campaign_id,
               RecruitmentApplication.status.notin_(("draft", "withdrawn")),
               RecruitmentApplication.user_id != reviewer.id)
        .order_by(RecruitmentApplication.position, RecruitmentApplication.submitted_at)
    )
    items = []
    for app, first, last in rows:
        recused = reviewer.id in (app.recused_ids or [])
        refs = await session.scalar(select(func.count(RecruitmentReferral.id)).where(
            RecruitmentReferral.campaign_id == campaign_id, RecruitmentReferral.user_id == app.user_id,
            RecruitmentReferral.position == app.position))
        done, late = await candidate_facts(session, app.user_id)
        item = application_dict(app, f"{first} {last or ''}".strip())
        item.update(feedback=app.feedback, scores=[] if recused else app.scores or [],
                    total=None if recused else total(app.scores), notes="" if recused else app.notes,
                    recommendations=int(refs or 0), achievements=[], completed=done, late=late, recused=recused,
                    band=None if recused else band(total(app.scores)))
        if recused:
            item["answers"], item["practice"] = [], ""
        items.append(item)
    return items


async def assess(session: AsyncSession, reviewer: User, roles: list[str], application_id: int, data: dict,
                 now: datetime) -> RecruitmentApplication:
    app = await session.get(RecruitmentApplication, application_id, with_for_update=True)
    if app is None or app.user_id == reviewer.id or app.status in {"draft", "withdrawn", "appointed"}:
        raise RecruitmentError("Заявка недоступна для оценки.")
    if data.get("recused"):
        app.recused_ids = sorted(set(app.recused_ids or []) | {reviewer.id})
        return app
    if reviewer.id in (app.recused_ids or []):
        raise RecruitmentError("Вы взяли самоотвод по этой кандидатуре.")
    if app.status in CHAIR_ONLY and "chair" not in roles:
        raise RecruitmentError("Решение председателя уже принято.")
    decision = data.get("status")
    if decision not in DECISIONS:
        raise RecruitmentError("Неизвестное решение.")
    if decision in CHAIR_ONLY and "chair" not in roles:
        raise RecruitmentError("Итоговое решение принимает председатель.")
    if data.get("scores") is not None:
        scores = list(data["scores"])
        if data.get("practice_marks") is not None and len(scores) == len(CRITERIA):
            scores[4] = practice_points(list(data["practice_marks"]))
        app.scores = validate_scores(scores)
    if data.get("notes") is not None:
        app.notes = str(data["notes"])[:4000]
    if decision == "interview":
        when = data.get("interview_at")
        app.interview_at = utc(datetime.fromisoformat(when)) if when else app.interview_at
        if app.practice_due is None:
            app.practice_due = now + timedelta(hours=PRACTICE_HOURS)
            await notify(session, app, "practice",
                         f"Практическое задание по должности «{title(app.position)}»: "
                         f"{ROLE_INFO[app.position][1]}\nСрок — 48 часов, до одной страницы. "
                         "Ответ отправьте в Mini App, раздел «Набор 2027».")
    if decision in CHAIR_ONLY | {"reserve"}:
        feedback = str(data.get("feedback") or "").strip()
        if not feedback:
            raise RecruitmentError("Добавьте личное объяснение для кандидата.")
        if decision == "reserve" and not app.reserve_consent:
            raise RecruitmentError("Кандидат не давал согласия на кадровый резерв.")
        app.feedback = feedback[:4000]
        app.decided_by = reviewer.id
        await notify(session, app, "decision", f"Решение по заявке на должность «{title(app.position)}»:\n{feedback}",
                     stage=decision)
    if decision == "recommended":
        app.recommended_by = reviewer.id
    app.status = decision
    return app


async def notify(session: AsyncSession, app: RecruitmentApplication, kind: str, text: str,
                 stage: str = "") -> None:
    user = await session.get(User, app.user_id)
    key = f"r27:{app.campaign_id}:{kind}:{app.id}" + (f":{stage}" if stage else "")
    if user and not await session.scalar(select(RecruitmentDelivery.id).where(RecruitmentDelivery.delivery_key == key)):
        queue_message(session, key, user, kind, text, app.campaign_id)


async def link_appointment(session: AsyncSession, application_id: int, user_office_id: int, chair: User) -> None:
    """Mark an approved candidate appointed only after the chair created the real UserOffice."""
    app = await session.get(RecruitmentApplication, application_id, with_for_update=True)
    office = await session.get(UserOffice, user_office_id)
    if app is None or app.status != "approved" or office is None or office.user_id != app.user_id \
            or office.appointed_by != chair.id or not is_assignment_active(office):
        raise RecruitmentError("Назначение не подтверждено.")
    app.status = "appointed"


async def export_xlsx(session: AsyncSession, reviewer: User, campaign_id: int | None) -> bytes:
    from openpyxl import Workbook
    book = Workbook()
    sheet = book.active
    sheet.title = "Отбор 2027"
    sheet.append(["Должность", "Кандидат", "Статус", *[c for c, _ in CRITERIA], "Итог", "Рекомендация",
                  "Рекомендаций", "Резерв"])
    for item in await review_queue(session, reviewer, campaign_id):
        if item["recused"]:
            continue
        scores = item["scores"] or [None] * len(CRITERIA)
        sheet.append([title(item["position"]), item["name"], item["status"], *scores, item["total"],
                      item["band"], item["recommendations"], "да" if item["reserve_consent"] else "нет"])
    buffer = io.BytesIO()
    book.save(buffer)
    return buffer.getvalue()


async def offices_for(session: AsyncSession) -> list[Office]:
    return list(await session.scalars(select(Office).where(Office.is_active.is_(True))))
