from collections.abc import Iterable

from aiogram.types import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    WebAppInfo,
)

from app.utils.deep_links import (
    miniapp_admin_url,
    miniapp_community_url,
    miniapp_events_url,
    miniapp_leader_url,
    miniapp_opportunities_url,
    miniapp_path_url,
    miniapp_profile_url,
    miniapp_projects_url,
    miniapp_tasks_url,
)
from app.utils.constants import CURRENT_DEPARTMENTS


def main_inline_keyboard(
    privileged: bool = False, admin: bool = False, miniapp_url: str = ""
) -> InlineKeyboardMarkup:
    """The bot's one and only "main menu" surface. Used everywhere the bot
    used to send a persistent ReplyKeyboardMarkup main menu (/start,
    registration/role-change approvals, "← Главное меню" back-buttons) —
    that keyboard is gone (see
    app/middlewares/legacy_keyboard_cleanup.py for the one-time
    ReplyKeyboardRemove migration for users who already have it cached).
    PR 36 (Bot/Mini App role split): when miniapp_url is configured,
    🔥 Открыть ЭРА is the primary action; the old "👤 Личный
    кабинет"/"⚙️ Панель" bot-side menu tree only appears as a fallback for
    when the Mini App isn't configured (e.g. local dev) — see
    docs/BOT_VS_MINIAPP_AUDIT.md.

    2026-08 redesign brief section 36 ("бот не должен дублировать
    приложение"): the three separate quick-access buttons this used to
    carry (📅 Ближайшее / ✅ Мои задачи / ⭐ Возможности, each a direct
    WebApp deep link) collapsed into one 🧭 Навигация button — a bot
    message that explains what's in the app and links out to it, rather
    than the bot itself trying to be a second, parallel set of shortcuts
    into the same screens. See navigation_guide_keyboard() and
    app/handlers/participant/navigation.py's nav_guide_callback for what
    that button opens."""
    rows: list[list[InlineKeyboardButton]] = []
    if miniapp_url:
        rows.append(
            [InlineKeyboardButton(text="🔥 Открыть ЭРА", web_app=WebAppInfo(url=miniapp_url))]
        )
    rows.extend(menu_section_rows(admin=admin, leaders=privileged or admin))
    return InlineKeyboardMarkup(inline_keyboard=rows)


def menu_section_rows(
    *, admin: bool = False, leaders: bool = False, media_chair: bool = False
) -> list[list[InlineKeyboardButton]]:
    """The bot's one menu: four sections for everyone plus «Управление» by role.

    Every older entry lives inside one of these sections: «Я» holds the
    vector, points, badges, rating, portfolio, opportunities and leisure;
    «Команда и чаты» holds departments, offices and chats; «Вопросы и связь»
    holds FAQ, questions, requests, rules and the bot guide; «Управление»
    opens the admin hub (statistics, applications, leaders) or the leaders'
    workspace."""
    rows = [
        [
            InlineKeyboardButton(text="📅 Афиша", callback_data="events:list"),
            InlineKeyboardButton(text="👤 Я", callback_data="cabinet:open"),
        ],
        [
            InlineKeyboardButton(text="👥 Команда и чаты", callback_data="team:menu"),
            InlineKeyboardButton(text="💬 Вопросы и связь", callback_data="contact:menu"),
        ],
    ]
    role_row: list[InlineKeyboardButton] = []
    if admin:
        role_row.append(InlineKeyboardButton(text="⚙️ Управление", callback_data="admin:hub:open"))
    elif leaders:
        role_row.append(InlineKeyboardButton(text="⚙️ Управление", callback_data="wc:home"))
    if media_chair:
        role_row.append(InlineKeyboardButton(text="🎬 Медиа", callback_data="media:leader"))
    if role_row:
        rows.append(role_row)
    return rows


def open_page_button(miniapp_url: str, path: str, label: str) -> InlineKeyboardMarkup | None:
    """Opens the exact Mini App page: ``goals-2027``, ``space/12``, ``admin/events/3`` or ``admin?broadcast``.

    The part after ``?`` is an admin section, see ``initialAdminRoute`` in AdminScreen.tsx.
    """
    route, _, section = path.partition("?")
    return open_app_button(miniapp_path_url(
        miniapp_url, route, {"adminSection": section} if section else None), label)


def with_page(markup: InlineKeyboardMarkup, miniapp_url: str, path: str, label: str) -> InlineKeyboardMarkup:
    """Quick decisions stay in the chat, one more row opens the exact page."""
    page = open_page_button(miniapp_url, path, label)
    return InlineKeyboardMarkup(inline_keyboard=[*markup.inline_keyboard, *(page.inline_keyboard if page else [])])


def open_app_button(
    miniapp_url: str, label: str = "Открыть в приложении ЭРА"
) -> InlineKeyboardMarkup | None:
    """A single WebApp button, used on admin notifications that used to
    carry admin: callback buttons (approve/reject/etc.) — that review now
    happens in the Mini App, not in a bot chat flow. Returns None (send no
    keyboard) rather than a broken one if the Mini App isn't configured,
    mirroring the `if miniapp_url:` guard already used in
    main_inline_keyboard() above."""
    if not miniapp_url:
        return None
    return InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text=label, web_app=WebAppInfo(url=miniapp_url))]]
    )


def navigation_guide_keyboard(
    miniapp_url: str, admin: bool = False, privileged: bool = False
) -> InlineKeyboardMarkup:
    """Buttons under the "🧭 Навигация" bot message (2026-08 redesign
    brief section 36) — direct WebApp deep links into the five participant
    areas plus quick task/opportunity shortcuts, and one extra row into
    the admin/leader workspace when the user actually has one. Every
    button here just opens the Mini App at a specific screen; none of
    them re-implement that screen's content in the bot."""
    rows = [
        [
            InlineKeyboardButton(
                text="Проекты", web_app=WebAppInfo(url=miniapp_projects_url(miniapp_url))
            ),
            InlineKeyboardButton(
                text="События", web_app=WebAppInfo(url=miniapp_events_url(miniapp_url))
            ),
        ],
        [
            InlineKeyboardButton(
                text="Сообщество",
                web_app=WebAppInfo(url=miniapp_community_url(miniapp_url)),
            ),
            InlineKeyboardButton(
                text="Профиль", web_app=WebAppInfo(url=miniapp_profile_url(miniapp_url))
            ),
        ],
        [
            InlineKeyboardButton(
                text="Мои задачи", web_app=WebAppInfo(url=miniapp_tasks_url(miniapp_url))
            ),
            InlineKeyboardButton(
                text="Возможности", web_app=WebAppInfo(url=miniapp_opportunities_url(miniapp_url))
            ),
        ],
    ]
    if admin:
        rows.append(
            [
                InlineKeyboardButton(
                    text="⚙️ Режим администратора",
                    web_app=WebAppInfo(url=miniapp_admin_url(miniapp_url)),
                )
            ]
        )
    elif privileged:
        rows.append(
            [
                InlineKeyboardButton(
                    text="🧭 Режим лидера",
                    web_app=WebAppInfo(url=miniapp_leader_url(miniapp_url)),
                )
            ]
        )
    rows.append([InlineKeyboardButton(text="💬 Связь", callback_data="contact:menu")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def about_keyboard() -> InlineKeyboardMarkup:
    """Legacy fallback menu (Mini App off). Keep short — one job per row."""
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="👤 Кабинет", callback_data="cabinet:open"),
                InlineKeyboardButton(text="📅 Афиша", callback_data="events:list"),
            ],
            [
                InlineKeyboardButton(text="✅ Задачи", callback_data="cabinet:tasks"),
                InlineKeyboardButton(text="💡 Проекты", callback_data="projects:menu"),
            ],
            [InlineKeyboardButton(text="⭐ Возможности", callback_data="offers:menu")],
            [InlineKeyboardButton(text="💬 Связь", callback_data="contact:menu")],
        ]
    )


def contact_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="❓ Задать вопрос", callback_data="question:start")],
            [InlineKeyboardButton(text="👥 Команда ЭРА", callback_data="team:menu")],
            [InlineKeyboardButton(text="ℹ️ О боте", callback_data="about:open")],
            [InlineKeyboardButton(text="📜 Правила", callback_data="rules:open")],
            [InlineKeyboardButton(text="← Главное меню", callback_data="menu:main")],
        ]
    )


def team_keyboard(general_chat_url: str | None = None) -> InlineKeyboardMarkup:
    """Legacy team menu. One offices entry — no duplicate labels for team:offices."""
    rows = [
        [InlineKeyboardButton(text="🏛 Департаменты", callback_data="departments:menu")],
        [InlineKeyboardButton(text="📞 К кому обратиться", callback_data="team:offices")],
        [InlineKeyboardButton(text="💬 Чаты департаментов", callback_data="department:chats")],
    ]
    if general_chat_url:
        rows.append([InlineKeyboardButton(text="💬 Общий чат ЭРА", url=general_chat_url)])
    rows.append([InlineKeyboardButton(text="← Связь", callback_data="contact:menu")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def journey_keyboard(
    internal_chat_url: str | None = None,
    external_chat_url: str | None = None,
) -> InlineKeyboardMarkup:
    """Participant cabinet root — no extra points-hub hop."""
    del internal_chat_url, external_chat_url
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="🧭 Мой вектор", callback_data="vector:home"),
                InlineKeyboardButton(text="✅ Задачи", callback_data="cabinet:tasks"),
            ],
            [
                InlineKeyboardButton(text="⭐ Баллы", callback_data="cabinet:points"),
                InlineKeyboardButton(text="🏆 Рейтинг", callback_data="cabinet:rating"),
            ],
            [
                InlineKeyboardButton(text="🎓 Портфолио", callback_data="cabinet:portfolio"),
                InlineKeyboardButton(text="⚙️ Мои данные", callback_data="cabinet:profile"),
            ],
            [InlineKeyboardButton(text="← Главное меню", callback_data="menu:main")],
        ]
    )


def points_hub_keyboard() -> InlineKeyboardMarkup:
    """Kept for cabinet:points_hub deep links; same destinations as journey."""
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="⭐ Баллы и история", callback_data="cabinet:points")],
            [InlineKeyboardButton(text="🏅 Знаки", callback_data="cabinet:achievements")],
            [InlineKeyboardButton(text="🏆 Рейтинг", callback_data="cabinet:rating")],
            [InlineKeyboardButton(text="← Личный кабинет", callback_data="cabinet:open")],
        ]
    )


def opportunities_hub_keyboard() -> InlineKeyboardMarkup:
    """Single opportunities menu for reply-keyboard and offers:menu."""
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="🤝 Партнёрские предложения", callback_data="offers:list")],
            [InlineKeyboardButton(text="🔨 Аукцион", callback_data="auctions:list")],
            [InlineKeyboardButton(text="📜 Мои заявки", callback_data="offers:mine")],
            [InlineKeyboardButton(text="🎁 Каталог за баллы", callback_data="rewards:menu")],
            [InlineKeyboardButton(text="← Главное меню", callback_data="menu:main")],
        ]
    )


def profile_sections_keyboard(
    internal_chat_url: str | None = None,
    external_chat_url: str | None = None,
) -> InlineKeyboardMarkup:
    del internal_chat_url, external_chat_url
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="✏️ Изменить данные", callback_data="profile:settings")],
            [InlineKeyboardButton(text="📅 Мероприятия", callback_data="cabinet:events")],
            [InlineKeyboardButton(text="💡 Проекты", callback_data="cabinet:projects")],
            [
                InlineKeyboardButton(text="🎓 Портфолио", callback_data="cabinet:portfolio"),
                InlineKeyboardButton(text="📄 Скачать PDF", callback_data="portfolio:resume"),
            ],
            [InlineKeyboardButton(text="🧩 Департаменты", callback_data="cabinet:departments")],
            [InlineKeyboardButton(text="← Личный кабинет", callback_data="cabinet:open")],
        ]
    )


def profile_settings_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="Имя", callback_data="profile:edit:first_name"),
                InlineKeyboardButton(text="Фамилия", callback_data="profile:edit:last_name"),
            ],
            [
                InlineKeyboardButton(text="Дата рождения", callback_data="profile:birth_date"),
                InlineKeyboardButton(text="Телефон", callback_data="profile:phone"),
            ],
            [
                InlineKeyboardButton(text="Эл. почта", callback_data="profile:email"),
                InlineKeyboardButton(text="Город", callback_data="profile:edit:city"),
            ],
            [InlineKeyboardButton(text="Учёба / работа", callback_data="profile:edit:education_work")],
            [InlineKeyboardButton(text="Занятость", callback_data="profile:edit:occupation")],
            [InlineKeyboardButton(text="Фото", callback_data="profile:photo")],
            [InlineKeyboardButton(text="Соцсети", callback_data="profile:socials")],
            [InlineKeyboardButton(text="← Мои данные", callback_data="cabinet:profile")],
        ]
    )


def event_list_keyboard(events: Iterable) -> InlineKeyboardMarkup:
    rows = [
        [InlineKeyboardButton(text=event.title[:50], callback_data=f"event:view:{event.id}")]
        for event in events
    ]
    rows.append([InlineKeyboardButton(text="← Главное меню", callback_data="menu:main")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def event_card_keyboard(event_id: int, can_register: bool = True) -> InlineKeyboardMarkup:
    rows = []
    if can_register:
        rows.append(
            [
                InlineKeyboardButton(
                    text="Зарегистрироваться", callback_data=f"event:join:{event_id}"
                )
            ]
        )
    rows.append([InlineKeyboardButton(text="← Афиша", callback_data="events:list")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def project_menu_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="💡 Создать проект", callback_data="project:new:guided")],
            [InlineKeyboardButton(text="📁 Мои проекты", callback_data="cabinet:projects")],
            [InlineKeyboardButton(text="📝 Черновики", callback_data="projects:drafts")],
            [InlineKeyboardButton(text="← Главное меню", callback_data="menu:main")],
        ]
    )


def project_result_keyboard(project_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="Отправить на рассмотрение",
                    callback_data=f"project:submit:{project_id}",
                )
            ],
            [
                InlineKeyboardButton(
                    text="Изменить ответы", callback_data=f"project:resume:{project_id}"
                )
            ],
            [
                InlineKeyboardButton(
                    text="Сохранить как черновик",
                    callback_data=f"project:pause:{project_id}",
                )
            ],
            [InlineKeyboardButton(text="← К проектам", callback_data="projects:menu")],
        ]
    )


def project_question_keyboard(index: int) -> InlineKeyboardMarkup:
    rows = [[InlineKeyboardButton(text="Сохранить и выйти", callback_data="project:pause")]]
    if index > 0:
        rows.append(
            [InlineKeyboardButton(text="← Предыдущий вопрос", callback_data="project:previous")]
        )
    return InlineKeyboardMarkup(inline_keyboard=rows)


def project_drafts_keyboard(projects: Iterable) -> InlineKeyboardMarkup:
    rows = [
        [
            InlineKeyboardButton(
                text=f"Продолжить: {project.title[:35]}",
                callback_data=f"project:resume:{project.id}",
            )
        ]
        for project in projects
    ]
    rows.append([InlineKeyboardButton(text="← К проектам", callback_data="projects:menu")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def departments_keyboard(general_chat_url: str | None = None) -> InlineKeyboardMarkup:
    rows = [
        *([InlineKeyboardButton(text=name, callback_data=f"department:view:{key}")]
          for key, name in CURRENT_DEPARTMENTS.items()),
        [InlineKeyboardButton(text="👥 Кто за что отвечает", callback_data="team:offices")],
    ]
    if general_chat_url:
        rows.append([InlineKeyboardButton(text="💬 Общий чат ЭРА", url=general_chat_url)])
    rows.append([InlineKeyboardButton(text="← Связь", callback_data="contact:menu")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def department_keyboard(chat_url: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="Присоединиться к чату", url=chat_url)],
            [InlineKeyboardButton(text="← Команда ЭРА", callback_data="team:menu")],
        ]
    )


def rewards_keyboard(rewards: Iterable, auctions: Iterable) -> InlineKeyboardMarkup:
    rows = [
        [
            InlineKeyboardButton(
                text=f"🎁 {reward.name} · {reward.point_cost} баллов",
                callback_data=f"reward:view:{reward.id}",
            )
        ]
        for reward in rewards
    ]
    rows.extend(
        [InlineKeyboardButton(text=f"🔨 {auction.title}", callback_data=f"auction:view:{auction.id}")]
        for auction in auctions
    )
    rows.append([InlineKeyboardButton(text="← Личный кабинет", callback_data="cabinet:open")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def portfolio_keyboard(items: Iterable = ()) -> InlineKeyboardMarkup:
    del items
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="👁 Что войдёт в портфолио", callback_data="portfolio:view")],
            [InlineKeyboardButton(text="📎 Добавить достижение", callback_data="portfolio:upload")],
            [InlineKeyboardButton(text="📄 Скачать резюме", callback_data="portfolio:resume")],
            [InlineKeyboardButton(text="Мои сертификаты ЭРА", callback_data="cert:list:0")],
            [InlineKeyboardButton(text="← Личный кабинет", callback_data="cabinet:open")],
        ]
    )


def tasks_keyboard(tasks: Iterable, joined_ids: set[int]) -> InlineKeyboardMarkup:
    rows = []
    for task in tasks:
        if task.id in joined_ids:
            callback = f"task:view:{task.id}"
            label = f"✅ {task.title[:38]}"
        else:
            callback = f"task:join:{task.id}"
            label = f"🙌 Хочу помочь: {task.title[:28]}"
        rows.append([InlineKeyboardButton(text=label, callback_data=callback)])
    rows.append([InlineKeyboardButton(text="← Личный кабинет", callback_data="cabinet:open")])
    return InlineKeyboardMarkup(inline_keyboard=rows)
