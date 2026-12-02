from aiogram import F, Router
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message
from sqlalchemy import select
from sqlalchemy import delete
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.database.models import AppSetting, User
from app.content.literature_issues import ISSUES, get_issue, render_issue
from app.services.book_club_service import (
    configured_start_date,
    eligible,
    format_literature_stats,
    last_readable_issue_number,
    literature_stats,
    mark_progress,
    progress,
    publication_number,
    reflection_summary,
    save_reflection,
    series_status,
    yerevan_today,
)
from app.services.authorization_service import is_full_admin


class ReflectionStates(StatesGroup):
    answer = State()

router = Router(name='book_club')
router.message.filter(F.chat.type == 'private')
router.callback_query.filter(F.message.chat.type == 'private')


def button(text, callback):
    return InlineKeyboardButton(text=text, callback_data=callback)


def _keyboard(
    subscribed: bool = False,
    discussion_url: str = '',
    *,
    latest_number: int | None = None,
) -> InlineKeyboardMarkup:
    rows = []
    if latest_number:
        rows.append([button(f'📗 Последний выпуск · №{latest_number}', f'bookclub:issue:{latest_number}')])
    rows.extend([
        [button('📖 Архив · 48 законов власти', 'bookclub:list:0')],
        [button('📊 Мой прогресс', 'bookclub:progress')],
        [button('📝 Мои ответы и итоги', 'bookclub:reflections')],
        [button('🔕 Отписаться' if subscribed else '🔔 Подписаться',
                'bookclub:unsubscribe' if subscribed else 'bookclub:subscribe')],
    ])
    if discussion_url:
        rows.append([InlineKeyboardButton(text='💬 Обсуждение в сообществе', url=discussion_url)])
    rows.append([InlineKeyboardButton(text='📖 Найти книгу в РГБ', url=READ_BOOK_URL)])
    rows.append([button('← Досуг', 'leisure:home')])
    return InlineKeyboardMarkup(inline_keyboard=rows)


AUDIOBOOK_URL = 'https://t.me/audiobook900'
READ_BOOK_URL = 'https://search.rsl.ru/ru/record/02000010666'


def issue_keyboard(number: int, *, max_number: int = 48) -> InlineKeyboardMarkup:
    nav = []
    if number > 1:
        nav.append(button('← Предыдущий', f'bookclub:issue:{number - 1}'))
    if number < max_number:
        nav.append(button('Следующий →', f'bookclub:issue:{number + 1}'))
    return InlineKeyboardMarkup(inline_keyboard=[
        [button('✅ Прочитано', f'bookclub:read:{number}'), button('📝 Задание выполнено', f'bookclub:task:{number}')],
        [button('💭 Ответить для себя', f'bookclub:reflect:{number}')],
        [InlineKeyboardButton(text='📖 Найти книгу в РГБ', url=READ_BOOK_URL)],
        [InlineKeyboardButton(text='🎧 Слушать аудио', url=AUDIOBOOK_URL)],
        nav, [button('← Все выпуски', f'bookclub:list:{(number - 1) // 8}')],
        [button('📚 Литература', 'bookclub:home'), button('🔕 Отписаться', 'bookclub:unsubscribe')],
        [button('← Досуг', 'leisure:home')],
    ])


async def show_home(
    message: Message,
    user: User | None,
    settings: Settings,
    session: AsyncSession | None = None,
):
    today = yerevan_today()
    start_day = await configured_start_date(session) if session is not None else None
    today_number = publication_number(today, start_day) if start_day is not None else publication_number(today)
    latest = last_readable_issue_number(today, start_day) if start_day is not None else last_readable_issue_number(today)
    status_line = ''
    if session is not None:
        status = await series_status(session, settings, on_date=today)
        if today_number is None:
            status_line = f'Сегодня: {status["label"]}. Открыт архив до выпуска №{latest}.\n\n'
        elif status['published']:
            status_line = f'Сегодня вышел выпуск №{today_number}. Статус рассылки: {status["label"]}.\n\n'
        elif status.get('would_public_send'):
            status_line = f'Сегодняшний выпуск №{today_number} запланирован на 19:00. Пока читайте архив.\n\n'
        elif status.get('label') == 'Нужна проверка':
            status_line = (
                f'Сегодняшний выпуск №{today_number}: нужна проверка. '
                f'{status.get("reason") or "Публикация временно приостановлена."} '
                f'Доступен архив · №{latest}.\n\n'
            )
        elif status.get('approved'):
            status_line = (
                f'Сегодняшний выпуск №{today_number} одобрен, но пока не запланирован. '
                f'{status.get("reason") or ""} Доступен архив · №{latest}.\n\n'
            )
        else:
            status_line = (
                f'Сегодняшнего пуша ещё нет (№{today_number} ждёт согласования редакции). '
                f'Доступен предыдущий/текущий текст в архиве · №{latest}.\n\n'
            )
    else:
        if today_number is None:
            status_line = f'Серия по календарю завершена или ещё не началась. Архив до №{latest}.\n\n'
        else:
            status_line = f'Актуальный выпуск для чтения: №{latest}/48.\n\n'
    await message.answer(
        '📚 ЭРА | Литература\n\n'
        + status_line
        + 'Книга Роберта Грина «48 законов власти» — авторские критические разборы, '
        'не текст книги и не советы по манипуляции.\n\n'
        'Подписка: один закон в день в 19:00 по Еревану (с 10.10.2026), только после '
        'согласования редакции. Пропуски открываются в архиве. Отписка в любой момент; '
        'прогресс сохраняется.',
        reply_markup=_keyboard(
            bool(user and user.book_club_subscribed),
            settings.general_chat_url,
            latest_number=latest,
        ),
    )


@router.message(F.text.in_({'📖 Книжный клуб', '📚 Литература'}))
async def book_club(message: Message, user: User | None, settings: Settings, session: AsyncSession) -> None:
    await show_home(message, user, settings, session)


@router.callback_query(F.data == 'bookclub:home')
async def home(call: CallbackQuery, user: User | None, settings: Settings, session: AsyncSession):
    await call.answer()
    await show_home(call.message, user, settings, session)


@router.callback_query(F.data.in_({'bookclub:subscribe', 'bookclub:unsubscribe'}))
async def change_subscription(call: CallbackQuery, user: User | None, session: AsyncSession) -> None:
    subscribed = call.data == 'bookclub:subscribe'
    if user is None or (subscribed and not eligible(user)):
        await call.answer('Подписка доступна после одобрения регистрации.', show_alert=True)
        return
    user = await session.scalar(select(User).where(User.id == user.id).with_for_update().execution_options(populate_existing=True))
    user.book_club_subscribed = subscribed
    await session.commit()
    await call.answer('Подписка включена' if subscribed else 'Подписка отключена')
    await call.message.answer(
        '✅ Подписка включена. Выпуски приходят ежедневно в 19:00 по Еревану.' if subscribed
        else '🔕 Подписка отключена. Новых рассылок не будет. История чтения сохранена.',
        reply_markup=_keyboard(subscribed),
    )


@router.callback_query(F.data.startswith('bookclub:reflect:'))
async def begin_reflection(call: CallbackQuery, user: User | None, state: FSMContext):
    if not eligible(user):
        await call.answer('Сначала завершите регистрацию.', show_alert=True)
        return
    try:
        issue = get_issue(int(call.data.rsplit(':', 1)[1]))
    except (ValueError, IndexError):
        await call.answer('Выпуск не найден.', show_alert=True)
        return
    await state.set_state(ReflectionStates.answer)
    await state.update_data(reflection_number=issue.number)
    await call.answer()
    await call.message.answer(
        f'💭 {issue.reflection_question}\n\nОтветьте одним сообщением (до 3000 символов). '
        'Отправляя ответ, вы сохраняете его в своём дневнике бота. '
        'В чате он не публикуется; администратор видит только число ответов. '
        'Не указывайте чужие личные данные. Ответы можно удалить кнопкой «Удалить мои ответы». '
        'Это саморефлексия, не психологическая диагностика.',
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[[button('Отмена', 'bookclub:reflect_cancel')]]))


@router.callback_query(F.data == 'bookclub:reflect_cancel')
async def cancel_reflection(call: CallbackQuery, state: FSMContext):
    await state.clear()
    await call.answer('Отменено')


@router.message(ReflectionStates.answer)
async def receive_reflection(message: Message, user: User | None, state: FSMContext, session: AsyncSession):
    if not eligible(user):
        await state.clear()
        return
    data = await state.get_data()
    answer = message.text or ''
    if not answer.strip() or len(answer) > 3000:
        await message.answer('Отправьте текст до 3000 символов.')
        return
    await save_reflection(session, user, data['reflection_number'], answer)
    await state.clear()
    await message.answer('Ответ сохранён. Изменения можно увидеть в «Мои ответы и итоги».', reply_markup=_keyboard(user.book_club_subscribed))


@router.callback_query(F.data.in_({'bookclub:reflections', 'bookclub:delete_answers', 'bookclub:delete_confirm'}))
async def my_reflections(call: CallbackQuery, user: User | None, session: AsyncSession, state: FSMContext):
    if not eligible(user):
        await call.answer('Сначала завершите регистрацию.', show_alert=True)
        return
    await state.clear()
    await call.answer()
    if call.data == 'bookclub:delete_answers':
        await call.message.answer('Удалить все ваши личные ответы?', reply_markup=InlineKeyboardMarkup(inline_keyboard=[[button('Да, удалить', 'bookclub:delete_confirm'), button('Сохранить', 'bookclub:home')]]))
        return
    if call.data == 'bookclub:delete_confirm':
        await session.execute(delete(AppSetting).where(AppSetting.key.like(f'book-reflection:{user.id}:%')))
        await session.commit()
        await call.message.answer('Все личные ответы удалены.', reply_markup=_keyboard(user.book_club_subscribed))
        return
    answers = await reflection_summary(session, user)
    counts = await progress(session, user)
    await call.message.answer(f'📊 Ваш путь чтения\nПрочитано: {counts["read"]}/48\nПрактических отметок: {counts["task"]}/48\nЛичных ответов: {len(answers)}/48\n\nСравните свои первые и последние ответы: что изменилось в решениях и общении? Это обзор вашей активности, не оценка личности.', reply_markup=InlineKeyboardMarkup(inline_keyboard=[[button('Удалить мои ответы', 'bookclub:delete_answers')], [button('📚 Литература', 'bookclub:home')]]))
    for number, answer in answers[-5:]:
        await call.message.answer(f'Выпуск {number} · {get_issue(number).title}\n\n{answer}')


@router.callback_query(F.data.startswith('bookclub:'))
async def navigate(call: CallbackQuery, user: User | None, session: AsyncSession):
    parts = call.data.split(':')
    action = parts[1]
    if action == 'progress':
        if not eligible(user):
            await call.answer('Сначала завершите регистрацию.', show_alert=True)
            return
        counts = await progress(session, user)
        await call.answer()
        await call.message.answer(f'📊 Ваши отметки\nПрочитано: {counts["read"]}/48\nЗаданий выполнено: {counts["task"]}/48\n\nЗадание: +5 баллов за первую отметку выполнения каждого закона. Отметка самостоятельная, без проверки содержания.', reply_markup=_keyboard(user.book_club_subscribed))
        return
    try:
        number = int(parts[2])
        if action == 'list':
            if not 0 <= number < 6:
                raise ValueError
            rows = [[button(f'{i.number}. {i.title}', f'bookclub:issue:{i.number}')] for i in ISSUES[number * 8:number * 8 + 8]]
            pages = []
            if number:
                pages.append(button('←', f'bookclub:list:{number - 1}'))
            if number < 5:
                pages.append(button('→', f'bookclub:list:{number + 1}'))
            rows += [pages, [button('📚 Литература', 'bookclub:home')]]
            await call.answer()
            await call.message.answer(f'📖 48 законов власти · страница {number + 1}/6', reply_markup=InlineKeyboardMarkup(inline_keyboard=rows))
        elif action == 'issue':
            start_day = await configured_start_date(session)
            max_readable = last_readable_issue_number(yerevan_today(), start_day)
            if not 1 <= number <= max_readable:
                raise ValueError
            text = render_issue(number)
            await call.answer()
            await call.message.answer(text, parse_mode='HTML', reply_markup=issue_keyboard(number, max_number=max_readable))
        elif action in {'read', 'task'}:
            if not eligible(user):
                await call.answer('Сначала завершите регистрацию.', show_alert=True)
                return
            await mark_progress(session, user, number, action)
            await call.answer('Отметка сохранена · за первое выполнение задания +5 баллов' if action == 'task' else 'Отметка сохранена')
        else:
            raise ValueError
    except (ValueError, IndexError):
        await call.answer('Откройте актуальный каталог литературы.', show_alert=True)


@router.message(F.text == '/literature_stats')
async def admin_literature_stats(message: Message, user: User | None, settings: Settings, session: AsyncSession):
    if not is_full_admin(user, settings, message.from_user.id):
        return
    stats = await literature_stats(session)
    await message.answer(format_literature_stats(stats), parse_mode='HTML')
