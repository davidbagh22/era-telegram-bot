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
from html import escape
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
from app.utils.constants import CURRENT_DEPARTMENTS

PROJECTS_PRACTICE = ("У участника есть идея проекта, но пока нет команды и бюджета. До запуска — 30 дней.\n\n"
                     "Как ты поможешь ему начать? Расскажи, где вы найдёте людей, что сможете сделать без бюджета "
                     "и как распределите работу по неделям.")
# Hours per week and the practical task. Deputies have no approved workload yet: it is agreed at the interview.
ROLE_INFO = {
    "projects": ("5–7", PROJECTS_PRACTICE),
    "projects_dep": (None, PROJECTS_PRACTICE),
    "external": ("4–6", "Выбери трёх партнёров, опиши взаимную пользу и составь первое обращение к одному из них."),
    "external_dep": (None, "Выбери трёх партнёров, опиши взаимную пользу и составь первое обращение к одному из них."),
    "community": ("5–7", "Из 30 новичков остались активными пять. Предложи план возвращения и способ проверки результата."),
    "community_dep": (None, "Из 30 новичков остались активными пять. Предложи план возвращения и способ проверки "
                      "результата."),
    "press": ("6–8", "Подготовь план освещения события через две недели, пример публикации и критерии успеха."),
    "people": ("3–5", "У трёх руководителей повторяются пропуски и задержки. Как выяснить причины и помочь команде?"),
    "secretary": ("3–4", "По учебному описанию встречи составь протокол с решениями, исполнителями и сроками."),
    "legal": ("согласуется отдельно", "Предложи порядок приёма и передачи обращений с учётом конфиденциальности "
              "и компетенции команды."),
}
TITLES = {
    "projects": "Руководитель департамента проектной деятельности",
    "projects_dep": "Заместитель руководителя департамента проектной деятельности",
    "external": "Руководитель департамента внешних связей",
    "external_dep": "Заместитель руководителя департамента внешних связей",
    "community": "Руководитель департамента развития сообщества",
    "community_dep": "Заместитель руководителя департамента развития сообщества",
    "press": "Руководитель пресс-службы",
    "people": "Руководитель по кадровому развитию",
    "secretary": "Ответственный секретарь Совета «ЭРА»",
}
# Menu: three departments with a head and a deputy, then single positions.
DEPARTMENTS = tuple(CURRENT_DEPARTMENTS.items())
SINGLES = (("press", "Пресс-служба"), ("people", "Кадровое развитие"), ("secretary", "Совет «ЭРА»"))
DEPUTY_OF = {f"{key}_dep": key for key, _ in DEPARTMENTS}
SECTION = {**{k: label for k, label in DEPARTMENTS}, **{f"{k}_dep": label for k, label in DEPARTMENTS},
           **{k: label for k, label in SINGLES}}
DEPUTY_NOTE = ("Ты ведёшь участок работы, который согласуешь с руководителем департамента. "
               "За план департамента в целом отвечает руководитель.")
# Card wording. Approved for «projects» and the deputies; other positions show their approved goals as is.
CARDS = {
    "projects": {
        "quote": "«У меня есть идея, но я не знаю, с чего начать».",
        "intro": "Твоя задача — помочь автору идеи собрать команду, составить план и запустить первый проект. "
                 "А со временем научить его самостоятельно руководить командой.",
        "goals": ["Собрать не менее 40 проектных идей и реализовать не менее 25 проектов.",
                  "Подготовить не менее 8 новых руководителей проектов.",
                  "Провести 3 встречи, на которых участники доработают свои идеи.",
                  "Запустить не менее 3 проектов по инициативе новичков."],
        "work": "На рассмотрение каждой идеи у команды есть 7 дней. После каждого проекта вы готовите итоговый отчёт.",
    },
    "projects_dep": {"intro": "Ты помогаешь авторам собрать команду и подготовиться к запуску. Вместе с "
                              "руководителем выбираешь проекты, которые будешь сопровождать лично."},
    "external_dep": {"intro": "Ты находишь партнёров для конкретных идей, готовишь встречи и следишь за тем, "
                              "чтобы у каждой договорённости был следующий шаг."},
    "community_dep": {"intro": "Ты встречаешь новичков, знакомишь их с командой и помогаешь выбрать первую "
                               "задачу. После неё узнаёшь, что получилось и чем хочется заняться дальше."},
}
GOALS_TITLE = "Что предстоит сделать вместе с командой до 30 июня 2027 года"
CONDITIONS = ("Срок полномочий — год со дня назначения. Каждый понедельник ты отправляешь отчёт о работе команды. "
              "Раз в четыре месяца подводим итоги и оцениваем результаты.")
APPROVALS = ("Без решения председателя нельзя брать на себя финансовые обязательства, подписывать договоры, "
             "публиковать персональные данные или закрытые поручения.")
NO_GUARANTEE = "Назначение не гарантирует вознаграждения, поездок или участия в международных программах."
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
    return LEGAL_TITLE if key == "legal" else TITLES[key]


def hours(key: str) -> str:
    value = ROLE_INFO[key][0]
    return f"{value} часов в неделю" if value and value[0].isdigit() else "Нагрузку обсудим на собеседовании"


def card(key: str) -> dict:
    """Card blocks shared by the bot and the Mini App."""
    data = dict(CARDS.get(key, {}))
    if key in DEPUTY_OF:
        data.setdefault("note", DEPUTY_NOTE)
        data.setdefault("goals", [])
    elif key == "legal":
        data.setdefault("goals", LEGAL_GOALS)
    else:
        data.setdefault("goals", POSITIONS[key][1])
    return {"title": title(key), "meta": f"{hours(key)} · Срок полномочий — один год", "quote": data.get("quote"),
            "intro": data.get("intro"), "note": data.get("note"), "goals_title": GOALS_TITLE, "goals": data["goals"],
            "work": data.get("work"), "conditions": CONDITIONS, "approvals": APPROVALS, "no_guarantee": NO_GUARANTEE,
            "practice": ROLE_INFO[key][1]}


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
    """A head's appointment does not close the deputy's vacancy and vice versa."""
    taken = await occupied(session, settings)
    rows = []
    for key, (_load, practice) in ROLE_INFO.items():
        rows.append({"key": key, "title": title(key), "hours": hours(key), "practice": practice,
                     "goals": card(key)["goals"], "limits": LIMITS, "terms": TERMS, "card": card(key),
                     "section": SECTION.get(key, LEGAL_TITLE), "deputy_of": DEPUTY_OF.get(key),
                     "vacant": key == "legal" or key not in taken})
    return rows


def menu(positions: list[str]) -> list[dict]:
    """Bot and Mini App menu: departments with head/deputy, then single positions; empty sections hidden."""
    items = []
    for key, label in DEPARTMENTS:
        keys = [k for k in (key, f"{key}_dep") if k in positions]
        if keys:
            items.append({"label": label, "positions": keys})
    for key, label in SINGLES:
        if key in positions:
            items.append({"label": label, "positions": [key]})
    if "legal" in positions:  # separate legal-aid campaign
        items.append({"label": LEGAL_TITLE, "positions": ["legal"]})
    return items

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
    return {"id": a.id, "number": f"{a.id:03d}", "campaign_id": a.campaign_id, "position": a.position, "name": name, "user_id": a.user_id,
            "answers": a.answers, "reserve_consent": a.reserve_consent, "status": visible, "practice": a.practice,
            "practice_due": a.practice_due and utc(a.practice_due).isoformat(),
            "feedback": a.feedback if a.status in FINAL | {"approved", "reserve"} else "",
            "interview_at": a.interview_at and utc(a.interview_at).isoformat(),
            "submitted_at": a.submitted_at and utc(a.submitted_at).isoformat(),
            "revision": a.revision or 0, "applicant_name": a.applicant_name}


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


def deadline(closes: datetime) -> str:
    local = utc(closes).astimezone(YEREVAN)
    months = ("января", "февраля", "марта", "апреля", "мая", "июня", "июля", "августа", "сентября", "октября",
              "ноября", "декабря")
    return f"{local.day} {months[local.month - 1]}, {local:%H:%M}"


def _openings(positions: list[str]) -> str:
    """Only open positions. A full department set uses the approved wording, otherwise each department is listed."""
    full = [label for key, label in DEPARTMENTS if key in positions and f"{key}_dep" in positions]
    partial = [(key, label) for key, label in DEPARTMENTS
               if (key in positions) != (f"{key}_dep" in positions)]
    blocks = []
    if full and not partial and len(full) == len(DEPARTMENTS):
        blocks.append("В трёх департаментах открыты должности <b>руководителей и их заместителей</b>\n\n"
                      + "\n".join("• " + label for label in full))
    else:
        lines = [f"• {label} — руководитель и заместитель" for label in full]
        lines += [f"• {label} — {'руководитель' if key in positions else 'заместитель руководителя'}"
                  for key, label in partial]
        if lines:
            blocks.append("<b>В департаментах открыты должности</b>\n\n" + "\n".join(lines))
    singles = [TITLES[key] for key, _ in SINGLES if key in positions]
    if singles:
        head = "<b>Также в команду нужны</b>" if blocks else "<b>В команду нужны</b>"
        blocks.append(head + "\n\n" + "\n".join("• " + item for item in singles))
    return "\n\n".join(blocks)


def texts(positions: list[str], closes: datetime) -> tuple[str, str]:
    """Approved 2027 wording (HTML). ``{name}`` is filled per recipient; no commands in the text."""
    until = deadline(closes)
    if positions == ["legal"]:
        group = ("<b>Открываем отдельный набор в команду правовой помощи ЭРА</b>\n\n"
                 f"<b>Заявки принимаем до {until} по Еревану.</b>")
        return group, ("<b>{name}хочешь помогать участникам в команде правовой помощи «ЭРЫ»?</b>\n\n"
                       f"<b>Заявки принимаем до {until} по Еревану.</b>")
    body = ("За первый год нас стало 260. Вместе мы провели больше 70 мероприятий.\n\n"
            "В 2027 году ты можешь вместе с командой решать, какие проекты мы запустим, с кем будем сотрудничать "
            "и как поможем новичкам найти своё место в «ЭРЕ».\n\n" + _openings(positions) + "\n\n"
            "Если у тебя уже есть идея, что в «ЭРЕ» можно сделать лучше, расскажи в анкете, с чего начнёшь.\n\n"
            f"<b>Заявки принимаем до {until} по Еревану.</b>")
    group = "<b>Открыт набор в руководящую команду «ЭРЫ» на 2027 год</b>\n\n" + body
    personal = "<b>{name}хочешь войти в руководящую команду «ЭРЫ»?</b>\n\n" + body
    return group, personal


def buttons(campaign_id: int, *, group: bool) -> list[list[dict]]:
    """Short buttons in separate rows. In the group chat both lead to the private dialogue."""
    if group:
        return [[{"text": "Подать заявку", "url": "https://t.me/{bot}?start=r27_apply"}],
                [{"text": "О должностях", "url": "https://t.me/{bot}?start=r27_roles"}]]
    return [[{"text": "Подать заявку", "callback_data": f"r27:apply:{campaign_id}"}],
            [{"text": "О должностях", "callback_data": f"r27:roles:{campaign_id}"}]]


def personalize(template: str, user: User) -> str:
    name = escape((user.first_name or "").strip())
    if name:
        return template.replace("{name}", name + ", ", 1)
    text = template.replace("{name}", "", 1)
    # Capitalise the first visible letter after a leading tag.
    i = text.find(">") + 1 if text.startswith("<") else 0
    return text[:i] + text[i:i + 1].upper() + text[i + 1:]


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
            "personal": personal, "group_buttons": buttons(0, group=True),
            "personal_buttons": buttons(0, group=False), "recipients": len(people), "unavailable": unavailable,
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
                                        payload={"parse_mode": "HTML", "buttons": buttons(campaign.id, group=True)},
                                        status="queued"))
    people, _ = await audience(session)
    for user in people:
        session.add(RecruitmentDelivery(campaign_id=campaign.id, delivery_key=f"r27:{campaign.id}:invite:{user.id}",
                                        chat_id=user.telegram_id, user_id=user.id, kind="invite",
                                        text=personalize(shown["personal"], user),
                                        payload={"parse_mode": "HTML", "buttons": buttons(campaign.id, group=False)},
                                        status="queued"))
    return campaign


async def extend(session: AsyncSession, settings: Settings, campaign_id: int, positions: list[str],
                 key: str | None, now: datetime) -> dict:
    """Add positions to the running campaign: same number, dates and applications.

    Without ``key`` this is a preview. With the matching key, the positions are added and only invitations
    still in the queue get the new text; delivered ones are never sent again.
    """
    campaign = await session.get(RecruitmentCampaign, campaign_id, with_for_update=True)
    if campaign is None or status(campaign, now) not in {"scheduled", "open"}:
        raise RecruitmentError("Добавить должности можно только в действующий набор.")
    merged = [p for p in ROLE_INFO if p in set(campaign.positions) | set(positions)]
    schedule_check(merged, campaign.opens, campaign.closes)
    group, personal = texts(merged, campaign.closes)
    queued = list(await session.scalars(select(RecruitmentDelivery).where(
        RecruitmentDelivery.campaign_id == campaign_id, RecruitmentDelivery.status == "queued",
        RecruitmentDelivery.kind.in_(("group", "invite")))))
    shown = {"positions": merged, "added": [p for p in merged if p not in campaign.positions],
             "group": group, "personal": personal, "group_buttons": buttons(campaign_id, group=True),
             "personal_buttons": buttons(campaign_id, group=False), "queued": len(queued)}
    shown["key"] = preview_key(merged, campaign.opens, campaign.closes, group, personal, len(queued))
    if key is None:
        return shown
    if key != shown["key"]:
        raise RecruitmentError("Текст или очередь изменились. Откройте предпросмотр снова.")
    campaign.positions = merged
    for row in queued:
        if row.kind == "group":
            row.text = group
        else:
            user = await session.get(User, row.user_id)
            row.text = personalize(personal, user)
        row.payload = {"parse_mode": "HTML", "buttons": buttons(campaign_id, group=row.kind == "group")}
    return shown


async def cancel(session: AsyncSession, campaign_id: int) -> int:
    campaign = await session.get(RecruitmentCampaign, campaign_id, with_for_update=True)
    if campaign is None:
        raise RecruitmentError("Набор не найден.")
    campaign.status = "cancelled"
    rows = await session.scalars(select(RecruitmentDelivery).where(
        RecruitmentDelivery.campaign_id == campaign_id, RecruitmentDelivery.status == "queued",
        RecruitmentDelivery.kind != CHAIR_DOC))
    count = 0
    for row in rows:
        row.status = "cancelled"
        count += 1
    return count


CHAIR_DOC = "chair_doc"
# Chair-panel labels. Application status and delivery status are kept apart.
DOC_LABELS = {"queued": "В очереди", "sending": "В очереди", "sent": "Отправлено", "failed": "Ошибка",
              "uncertain": "Требуется проверка", "setup": "Требуется настройка"}
STUCK_AFTER = timedelta(minutes=10)
MAX_DOC_ATTEMPTS = 5


async def delivery_stats(session: AsyncSession, campaign_id: int | None) -> dict[str, int]:
    """Member mailings of the campaign. Chair documents are reported by ``document_stats``."""
    if campaign_id is None:
        return {}
    rows = await session.execute(select(RecruitmentDelivery.status, func.count()).where(
        RecruitmentDelivery.campaign_id == campaign_id, RecruitmentDelivery.kind != CHAIR_DOC)
        .group_by(RecruitmentDelivery.status))
    return {k: int(v) for k, v in rows}


def doc_state(row: RecruitmentDelivery | None, now: datetime) -> str | None:
    if row is None:
        return None
    if row.status == "sending" and row.updated_at and now - utc(row.updated_at) > STUCK_AFTER:
        return "uncertain"
    return row.status


async def document_stats(session: AsyncSession, settings: Settings, now: datetime) -> dict:
    rows = list(await session.scalars(select(RecruitmentDelivery).where(RecruitmentDelivery.kind == CHAIR_DOC)))
    counts: dict[str, int] = {}
    reasons: dict[str, int] = {}
    for row in rows:
        label = DOC_LABELS[doc_state(row, now) or "queued"]
        counts[label] = counts.get(label, 0) + 1
        if row.error and row.status in {"failed", "uncertain", "setup"}:
            reasons[row.error] = reasons.get(row.error, 0) + 1
    return {"counts": counts, "reasons": reasons, "enabled": settings.recruitment_2027_chair_delivery_enabled,
            "recipient_ready": await chair_recipient(session, settings) is not None}


def queue_message(session: AsyncSession, key: str, user: User, kind: str, text: str,
                  campaign_id: int | None = None, payload: dict | None = None) -> None:
    if user.telegram_id:
        session.add(RecruitmentDelivery(campaign_id=campaign_id, delivery_key=key, chat_id=user.telegram_id,
                                        user_id=user.id, kind=kind, text=text, status="queued", payload=payload))


RECRUITMENT_KINDS = ("group", "invite", "referral", "question", "chair_card", "practice", "decision")
# Leadership notices share the outbox but follow the governance switch.
GOVERNANCE_KINDS = ("welcome", "risk", "council_task", "space")


def allowed_kinds(settings: Settings) -> tuple[str, ...]:
    kinds: tuple[str, ...] = ()
    if settings.recruitment_2027_delivery_enabled:
        kinds += RECRUITMENT_KINDS
    if settings.goals_2027_reminders_enabled:
        kinds += GOVERNANCE_KINDS
    return kinds


def outcome(result) -> str:
    """Only a confirmed refusal is a failure; anything unknown needs a manual check and is never repeated."""
    if result.sent:
        return "sent"
    if result.status in {"failed", "blocked", "unreachable"}:
        return "failed"
    return "uncertain"


def markup(payload: dict | None, bot_name: str, app_url: str = ""):
    from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup, WebAppInfo
    from app.utils.deep_links import miniapp_path_url

    def button(item: dict) -> InlineKeyboardButton | None:
        item = {k: (v.replace("{bot}", bot_name) if k == "url" else v) for k, v in item.items()}
        path = item.pop("app", None)
        if path is None:
            return InlineKeyboardButton(**item)
        # Telegram refuses the whole message if a web app address is not https.
        if not (app_url or "").startswith("https://"):
            return None
        return InlineKeyboardButton(**item, web_app=WebAppInfo(url=miniapp_path_url(app_url, path)))

    rows = [[b for b in map(button, row) if b] for row in (payload or {}).get("buttons") or []]
    rows = [row for row in rows if row]
    return InlineKeyboardMarkup(inline_keyboard=rows) if rows else None


async def chair_recipient(session: AsyncSession, settings: Settings) -> User | None:
    """Only ERA_CHAIR_USER_ID (internal User.id) with a verified private Telegram ID. Never by name or role."""
    if not settings.era_chair_user_id:
        return None
    chair = await session.get(User, settings.era_chair_user_id)
    return chair if chair and chair.telegram_id and not chair.is_blocked else None


async def deliver_documents(session_factory, bot, settings: Settings, now: datetime | None = None,
                            limit: int = 10) -> int:
    """Priority queue: one PDF per submitted application to the chair's private chat."""
    if not settings.recruitment_2027_chair_delivery_enabled:
        return 0
    from aiogram.types import BufferedInputFile
    from app.services.notification_service import safe_send_once
    now = now or datetime.now(timezone.utc)
    async with session_factory() as session:
        chair = await chair_recipient(session, settings)
        for row in await session.scalars(select(RecruitmentDelivery).where(
                RecruitmentDelivery.kind == CHAIR_DOC, RecruitmentDelivery.status.in_(("setup", "sending")))
                .with_for_update(skip_locked=True)):
            if row.status == "setup" and chair is not None:
                row.status, row.chat_id, row.user_id, row.error = "queued", chair.telegram_id, chair.id, None
            elif row.status == "sending" and doc_state(row, now) == "uncertain":
                row.status, row.error = "uncertain", "delivery_outcome_unknown"
        rows = list(await session.scalars(select(RecruitmentDelivery).where(
            RecruitmentDelivery.kind == CHAIR_DOC, RecruitmentDelivery.status == "queued")
            .order_by(RecruitmentDelivery.id).limit(limit).with_for_update(skip_locked=True)))
        rows = [r for r in rows if r.next_attempt_at is None or utc(r.next_attempt_at) <= now]
        jobs = []
        for row in rows:
            if chair is None or row.chat_id != chair.telegram_id:
                row.status, row.error = "setup", "recipient_not_configured"
                continue
            app = await session.get(RecruitmentApplication, row.application_id)
            try:
                data, caption, name = document(app)
            except Exception as exc:  # noqa: BLE001 - a broken render must stay visible, not be retried blindly
                row.status, row.error = "failed", "pdf_" + type(exc).__name__
                continue
            row.status, row.attempts = "sending", row.attempts + 1
            jobs.append((row.id, row.chat_id, f"{row.delivery_key}:a{row.attempts}", data, caption, name,
                         row.attempts))
        await session.commit()
    sent = 0
    for row_id, chat_id, key, data, caption, name, attempts in jobs:
        try:
            result = await safe_send_once(bot, settings, chat_id, caption, delivery_key=key,
                                          notification_type="recruitment_2027_document", parse_mode="HTML",
                                          document=BufferedInputFile(data, filename=name), max_attempts=1)
            state, error = outcome(result), result.error_code
        except Exception as exc:  # noqa: BLE001
            result, state, error = None, "uncertain", type(exc).__name__
        async with session_factory() as session:
            stored = await session.get(RecruitmentDelivery, row_id)
            stored.error = error
            if state == "sent":
                stored.status, stored.sent_at = "sent", datetime.now(timezone.utc)
                stored.message_id = getattr(result, "message_id", None)
                sent += 1
            elif error == "telegram_retry_after" and attempts < MAX_DOC_ATTEMPTS:
                # Telegram confirmed it did not accept the file: retry later with a growing interval.
                stored.status = "queued"
                stored.next_attempt_at = datetime.now(timezone.utc) + timedelta(minutes=2 ** attempts)
            else:
                stored.status = state
            await session.commit()
    return sent


# Telegram or our own ledger confirmed that nothing was sent, so a repeat cannot create a second message.
NOT_ACCEPTED = {"telegram_retry_after", "delivery_ledger_unavailable"}
MAX_ATTEMPTS = 5
# Only recent leadership notices come back by themselves: an old mailing must never start again.
RECOVER_WITHIN = timedelta(days=1)


async def recover_stuck(session: AsyncSession, kinds: tuple[str, ...], now: datetime) -> None:
    """A restart in the middle of sending leaves rows in ``sending``. The ledger says what really happened.

    No ledger record means Telegram was never called: the message is queued again. An unfinished record means
    the outcome is unknown: it is marked for a manual check and never repeated.
    """
    from app.database.system_models import NotificationDelivery
    for row in await session.scalars(select(RecruitmentDelivery).where(
            RecruitmentDelivery.status == "sending", RecruitmentDelivery.kind.in_(kinds),
            RecruitmentDelivery.updated_at < now - STUCK_AFTER).with_for_update(skip_locked=True)):
        record = await session.scalar(select(NotificationDelivery).where(
            NotificationDelivery.delivery_key == row.delivery_key))
        fresh = row.kind in GOVERNANCE_KINDS and now - utc(row.updated_at) < RECOVER_WITHIN
        if fresh and (record is None or (record.status == "failed" and record.error_code in NOT_ACCEPTED)):
            row.status, row.error = "queued", None
        elif record is None:
            row.status, row.error = "uncertain", "delivery_outcome_unknown"
        elif record.status == "sent":
            row.status, row.sent_at, row.message_id = "sent", record.sent_at, record.message_id
        elif record.status in {"failed", "blocked", "unreachable"}:
            row.status, row.error = "failed", record.error_code
        else:
            row.status, row.error = "uncertain", "delivery_outcome_unknown"


async def deliver_due(session_factory, bot, settings: Settings, limit: int = 25,
                      now: datetime | None = None) -> int:
    """Send queued messages once. Unknown outcomes are stored as ``uncertain`` and never repeated."""
    sent = await deliver_documents(session_factory, bot, settings, now)
    kinds = allowed_kinds(settings)
    if not kinds:
        return sent
    from app.services.notification_service import safe_send_once
    async with session_factory() as session:
        # A campaign launched ahead of time stays silent until it opens.
        await recover_stuck(session, kinds, datetime.now(timezone.utc))
        now = now or datetime.now(timezone.utc)
        scheduled = [c.id for c in await session.scalars(select(RecruitmentCampaign).where(
            RecruitmentCampaign.status == "active")) if utc(c.opens) > now]
        query = select(RecruitmentDelivery).where(
            RecruitmentDelivery.status == "queued", RecruitmentDelivery.kind.in_(kinds),
            RecruitmentDelivery.next_attempt_at.is_(None) | (RecruitmentDelivery.next_attempt_at <= now))
        if scheduled:
            query = query.where(RecruitmentDelivery.campaign_id.is_(None)
                                | RecruitmentDelivery.campaign_id.not_in(scheduled))
        rows = list(await session.scalars(query.order_by(RecruitmentDelivery.id).limit(limit)
                                          .with_for_update(skip_locked=True)))
        for row in rows:
            row.status, row.attempts = "sending", row.attempts + 1
        await session.commit()
    bot_name = ""
    if any("{bot}" in json.dumps(row.payload or {}) for row in rows):
        bot_name = settings.bot_username or (await bot.me()).username
    for row in rows:
        try:
            payload = row.payload or {}
            file = payload.get("file") or {}
            result = await safe_send_once(bot, settings, row.chat_id, row.text, delivery_key=row.delivery_key,
                                          notification_type="recruitment_2027", max_attempts=1,
                                          parse_mode=payload.get("parse_mode"),
                                          **({file["type"]: file["id"]} if file else {}),
                                          reply_markup=markup(payload, bot_name, settings.effective_miniapp_url))
            state, error = outcome(result), result.error_code
            message_id = getattr(result, "message_id", None)
        except Exception as exc:  # noqa: BLE001 - an unknown outcome must not be replayed
            state, error, message_id = "uncertain", type(exc).__name__, None
        async with session_factory() as session:
            stored = await session.get(RecruitmentDelivery, row.id)
            stored.status, stored.error = state, error
            if state == "sent":
                stored.sent_at, stored.message_id = datetime.now(timezone.utc), message_id
            elif error in NOT_ACCEPTED and stored.attempts < MAX_ATTEMPTS:
                stored.status = "queued"
                stored.next_attempt_at = now + timedelta(minutes=2 ** stored.attempts)
            elif state == "failed" and stored.kind == "space":
                from app.services.leader_space import not_delivered
                await not_delivered(session, stored)
            await session.commit()
        sent += state == "sent"
    return sent


async def retry_failed(session: AsyncSession, campaign_id: int) -> int:
    """Requeue only member messages confirmed as failed. Uncertain ones stay as they are."""
    rows = await session.scalars(select(RecruitmentDelivery).where(
        RecruitmentDelivery.campaign_id == campaign_id, RecruitmentDelivery.status == "failed",
        RecruitmentDelivery.kind != CHAIR_DOC))
    count = 0
    for row in rows:
        row.status, row.delivery_key, count = "queued", row.delivery_key + ":r", count + 1
        row.attempts, row.next_attempt_at = 0, None
    return count


async def redeliver(session: AsyncSession, application_id: int) -> None:
    """Chair-confirmed repeat of one document after a failure or a manual check."""
    row = await session.scalar(select(RecruitmentDelivery).where(
        RecruitmentDelivery.kind == CHAIR_DOC, RecruitmentDelivery.application_id == application_id)
        .with_for_update())
    if row is None:
        raise RecruitmentError("Документ по этой заявке не найден.")
    if doc_state(row, datetime.now(timezone.utc)) not in {"failed", "uncertain"}:
        raise RecruitmentError("Повтор доступен только после ошибки или проверки.")
    row.status, row.error, row.next_attempt_at = "queued", None, None


def document(app: RecruitmentApplication, fallback: dict | None = None) -> tuple[bytes, str, str]:
    """PDF, caption and file name, always from the stored submission.

    ``fallback`` names an applicant whose application predates submission snapshots; it is not stored.
    """
    from app.services import recruitment_pdf as pdf
    snap = app.snapshot or fallback or {}
    name = snap.get("name") or "Кандидат"
    username = snap.get("username")
    position = title(app.position)
    data = pdf.render(application_id=app.id, name=name, username=username, position_title=position,
                      submitted_at=utc(app.submitted_at), questions=snap.get("questions") or QUESTIONS,
                      answers=app.answers, terms=app.terms, consent=app.consent, reserve=app.reserve_consent)
    if username:
        handle = f'<a href="https://t.me/{escape(username)}">@{escape(username)}</a>'
    elif snap.get("telegram_id"):
        handle = f'Ник не указан · <a href="tg://user?id={int(snap["telegram_id"])}">профиль</a>'
    else:
        handle = "Ник не указан"
    caption = (f"<b>{escape(name)}</b> · {handle}\n{escape(position)}\n"
               f"Заявка №{pdf.number(app.id)} · {pdf.when(utc(app.submitted_at))} по Еревану")
    return data, caption, pdf.filename(app.id, name, app.position)


# ----- applicant -----------------------------------------------------------------------------

async def open_campaign(session: AsyncSession, campaign_id: int, now: datetime) -> RecruitmentCampaign:
    campaign = await session.get(RecruitmentCampaign, campaign_id)
    if campaign is None or status(campaign, now) != "open":
        raise RecruitmentError("Приём заявок сейчас закрыт.")
    return campaign


class StaleDraft(RecruitmentError):
    """A newer draft was saved from another device."""


def display_name(user: User, override: str | None = None) -> str:
    return (override or f"{user.first_name or ''} {user.last_name or ''}").strip()


def check_answers(answers: list[str] | None) -> list[str]:
    answers = [str(a or "").strip() for a in (answers or [])]
    if len(answers) > len(QUESTIONS):
        raise RecruitmentError("В анкете 10 вопросов.")
    for index, answer in enumerate(answers):
        if len(answer) > ANSWER_LIMIT:
            raise RecruitmentError(f"Ответ на вопрос {index + 1} длиннее {ANSWER_LIMIT} символов. Сократите его.")
    return answers + [""] * (len(QUESTIONS) - len(answers))


async def save(session: AsyncSession, settings: Settings, user: User, campaign_id: int, position: str,
               answers: list[str] | None, *, submit: bool, terms: bool, consent: bool, reserve_consent: bool,
               now: datetime, revision: int | None = None, index: int | None = None,
               name: str | None = None) -> RecruitmentApplication:
    """Save a draft or submit it.

    ``index`` patches one answer (bot), otherwise the whole list is replaced (Mini App, guarded by ``revision``).
    Submission stores the application, a snapshot of name, username and questions, the consents and one
    delivery job for the chair in the caller's transaction. Drafts never reach the chair.
    """
    campaign = await open_campaign(session, campaign_id, now)
    if position not in campaign.positions:
        raise RecruitmentError("Эта должность не входит в текущий набор.")
    if position not in {v["key"] for v in await vacancies(session, settings) if v["vacant"]}:
        raise RecruitmentError("Должность уже занята.")
    app = await session.scalar(select(RecruitmentApplication).where(
        RecruitmentApplication.campaign_id == campaign_id, RecruitmentApplication.user_id == user.id,
        RecruitmentApplication.position == position).with_for_update())
    if app is None:
        app = RecruitmentApplication(campaign_id=campaign_id, user_id=user.id, position=position, status="draft",
                                     answers=[""] * len(QUESTIONS), practice="", scores=[], recused_ids=[],
                                     notes="", feedback="", terms=False, consent=False, reserve_consent=False,
                                     revision=0)
        session.add(app)
    elif app.status != "draft":
        raise RecruitmentError("Заявка уже отправлена. Повторная заявка на эту должность не создаётся.")
    if revision is not None and revision != (app.revision or 0):
        raise StaleDraft("Анкету изменили на другом устройстве. Обновите её, ответы сохранены.")
    if index is not None:
        if not 0 <= index < len(QUESTIONS):
            raise RecruitmentError("Такого вопроса нет.")
        current = check_answers(app.answers)
        current[index] = check_answers([answers[0] if answers else ""])[0]
        app.answers = current
    elif answers is not None:
        app.answers = check_answers(answers)
    if name is not None:
        name = " ".join(str(name).split())[:160]
        app.applicant_name = name or None
    app.reserve_consent = bool(reserve_consent)
    app.revision = (app.revision or 0) + 1
    if submit:
        answers = check_answers(app.answers)
        missing = [i + 1 for i, a in enumerate(answers) if not a and i not in OPTIONAL]
        if missing:
            raise RecruitmentError("Ответьте на вопросы: " + ", ".join(map(str, missing)) + ".")
        if not terms:
            raise RecruitmentError("Подтвердите условия работы.")
        if not consent:
            raise RecruitmentError("Подтвердите согласие на обработку данных для отбора.")
        full = display_name(user, app.applicant_name)
        if not full:
            raise RecruitmentError("Укажите имя и фамилию для анкеты.")
        app.answers, app.terms, app.consent, app.status, app.submitted_at = answers, True, True, "submitted", now
        app.snapshot = {"name": full, "username": user.username or None, "telegram_id": user.telegram_id,
                        "questions": list(QUESTIONS), "version": 1}
        await session.flush()
        chair = await chair_recipient(session, settings)
        session.add(RecruitmentDelivery(
            campaign_id=campaign_id, application_id=app.id, delivery_key=f"r27:{campaign_id}:doc:{app.id}",
            chat_id=chair.telegram_id if chair else 0, user_id=chair.id if chair else None, kind=CHAIR_DOC,
            text="", status="queued" if chair else "setup", error=None if chair else "recipient_not_configured"))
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
                      f"Тебя рекомендовали на должность «{escape(title(position))}». Подать заявку можно "
                      f"добровольно до {deadline(campaign.closes)} по Еревану.", campaign_id,
                      payload={"parse_mode": "HTML", "buttons": [
                          [{"text": "Подать заявку", "callback_data": f"r27:pos:{campaign_id}:{position}"}],
                          [{"text": "О должностях", "callback_data": f"r27:roles:{campaign_id}"}]]})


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


async def review_queue(session: AsyncSession, reviewer: User, campaign_id: int | None,
                       now: datetime | None = None) -> list[dict]:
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
        item = application_dict(app, (app.snapshot or {}).get("name") or f"{first} {last or ''}".strip())
        doc = await session.scalar(select(RecruitmentDelivery).where(
            RecruitmentDelivery.kind == CHAIR_DOC, RecruitmentDelivery.application_id == app.id))
        state = doc_state(doc, now or datetime.now(timezone.utc))
        item["document"] = state and {"status": state, "label": DOC_LABELS[state], "error": doc.error}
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
            from app.services.recruitment_pdf import when
            await notify(session, app, "practice",
                         f"Практическое задание по должности «{title(app.position)}»\n\n"
                         f"{ROLE_INFO[app.position][1]}\n\nОтвет принимаем до {when(app.practice_due)} по Еревану. "
                         "Объём — до одной страницы. Отправить ответ можно в разделе «Мои заявки».")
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


async def appoint(session: AsyncSession, settings: Settings, application_id: int, chair: User, now: datetime) -> dict:
    """«Назначить»: appointment, seat, tasks, role and department rights for an approved candidate at once."""
    from app.services import leader_access_2027 as access
    app = await session.get(RecruitmentApplication, application_id, with_for_update=True, populate_existing=True)
    if app is None or app.status != "approved":
        raise RecruitmentError("Назначить можно только одобренного кандидата.")
    try:
        result = await access.appoint_person(session, settings, app.position, app.user_id, chair,
                                             now.astimezone(YEREVAN).date())
    except access.SeatError as exc:
        raise RecruitmentError(str(exc)) from exc
    app.status = "appointed"
    return result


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
