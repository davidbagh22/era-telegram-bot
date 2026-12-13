from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup
from aiogram.utils.keyboard import InlineKeyboardBuilder


DEPARTMENT_OPTIONS = {
    "internal": "Внутренние связи",
    "external": "Внешние связи",
    "both": "Оба департамента",
    "unsure": "Пока не знаю",
}

DIRECTION_OPTIONS = {
    "leadership": "Лидерство",
    "culture": "Культура",
    "interactive": "Интерактив",
    "international": "Международное направление",
    "media": "Медиа",
    "social": "Социальные инициативы",
    "participate": "Пока хочу просто участвовать",
}


def department_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text=label, callback_data=f"reg:dept:{key}")]
            for key, label in DEPARTMENT_OPTIONS.items()
        ]
    )


def directions_keyboard(
    scope: str, selected: set[str] | None = None
) -> InlineKeyboardMarkup:
    selected = selected or set()
    if scope == "internal":
        keys = ["leadership", "culture", "interactive"]
    elif scope == "external":
        keys = ["international", "media", "social"]
    elif scope == "both":
        keys = [
            "leadership",
            "culture",
            "interactive",
            "international",
            "media",
            "social",
        ]
    else:
        keys = [
            "leadership",
            "media",
            "culture",
            "interactive",
            "social",
            "international",
        ]

    keys.append("participate")

    builder = InlineKeyboardBuilder()
    for key in keys:
        mark = "✓ " if key in selected else ""
        builder.button(
            text=mark + DIRECTION_OPTIONS[key], callback_data=f"reg:dir:{key}"
        )
    builder.adjust(1)
    builder.row(InlineKeyboardButton(text="Продолжить", callback_data="reg:dir:done"))
    return builder.as_markup()


def time_keyboard() -> InlineKeyboardMarkup:
    values = (
        ("1–2 часа в неделю", "1-2"),
        ("3–5 часов в неделю", "3-5"),
        ("Готов активно включаться", "active"),
    )
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text=label, callback_data=f"reg:time:{key}")]
            for label, key in values
        ]
    )


def desired_path_keyboard() -> InlineKeyboardMarkup:
    values = (
        "Участник — знакомиться и участвовать",
        "Активист — брать задачи и помогать",
        "Лидер — вести направление и команду",
        "Руководитель — отвечать за департамент",
        "Совет — участвовать в развитии ЭРА",
    )
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text=value, callback_data=f"reg:path:{index}")]
            for index, value in enumerate(values)
        ]
    )


def referral_code_keyboard(prefill: str | None = None) -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []
    if prefill:
        rows.append(
            [
                InlineKeyboardButton(
                    text=f"Использовать код {prefill}",
                    callback_data="reg:ref:use",
                )
            ]
        )
        rows.append(
            [
                InlineKeyboardButton(
                    text="Ввести другой код",
                    callback_data="reg:ref:change",
                )
            ]
        )
    rows.append(
        [
            InlineKeyboardButton(
                text="У меня нет кода",
                callback_data="reg:ref:skip",
            )
        ]
    )
    rows.append(
        [
            InlineKeyboardButton(
                text="← Вернуться к регистрации",
                callback_data="reg:ref:back",
            )
        ]
    )
    return InlineKeyboardMarkup(inline_keyboard=rows)



def registration_review_keyboard(*, has_photo: bool = False) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="📷 Заменить фото" if has_photo else "📷 Добавить фото (необязательно)", callback_data="reg:photo:add")],
            [
                InlineKeyboardButton(
                    text="✅ Всё верно — продолжить" if has_photo else "✅ Продолжить без фото",
                    callback_data="reg:review:ok",
                )
            ],
            [
                InlineKeyboardButton(
                    text="↩️ Заполнить заново",
                    callback_data="reg:review:restart",
                )
            ],
        ]
    )

def consent_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="✅ Согласен и продолжить",
                    callback_data="reg:consent:yes",
                )
            ],
            [
                InlineKeyboardButton(
                    text="📄 Полные условия",
                    callback_data="reg:consent:full",
                )
            ],
            [InlineKeyboardButton(text="Не согласен", callback_data="reg:consent:no")],
        ]
    )


def registration_mode_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="⚡ Быстрая заявка", callback_data="reg:mode:quick")],
        [InlineKeyboardButton(text="📝 Полная анкета", callback_data="reg:mode:full")],
    ])


def registration_resume_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="↩️ Продолжить анкету", callback_data="registration:resume")],
        [InlineKeyboardButton(text="Заполнить заново", callback_data="reg:review:restart")],
    ])


def pending_registration_keyboard(
    channel_url: str, *, can_reapply: bool = False, can_ask: bool = False,
) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=([
            [InlineKeyboardButton(text="✏️ Дополнить и подать повторно", callback_data="registration:reapply")]
        ] if can_reapply else []) + ([
            [InlineKeyboardButton(text="❓ Задать вопрос", callback_data="question:start")]
        ] if can_ask else []) + [
            [
                InlineKeyboardButton(
                    text="Проверить статус заявки",
                    callback_data="registration:status",
                )
            ],
            [InlineKeyboardButton(text="Перейти на канал ЭРА", url=channel_url)],
        ]
    )
