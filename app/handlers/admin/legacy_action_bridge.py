from __future__ import annotations

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from app.config import Settings
from app.keyboards.participant import open_app_button
from app.utils import texts
from app.utils.deep_links import miniapp_admin_section_url, miniapp_admin_url

router = Router(name="admin_legacy_action_bridge")

# These callback values still exist in historical bot keyboards/messages. The
# full operational surface now lives in Admin Mini App, so stale buttons must
# remain useful without reviving a second bot-native admin implementation.
# The value is the exact section of the Mini App, empty for its first screen.
LEGACY_ADMIN_ACTIONS = {
    "admin:maintenance": "comms-chats",
    "admin:settings": "comms-chats",
    "admin:broadcast": "broadcast",
    "admin:greetings": "comms-greetings",
    "admin:questions": "",
    "admin:office:new": "offices",
    "admin:permissions": "appoint-leader",
    "admin:points": "participants",
    "admin:portfolio": "career",
    "admin:proposals": "",
    "admin:rewards": "offers",
    "admin:goals": "team-goals",
    "admin:contacts": "team-contacts",
    "admin:structure": "team-structure",
    "admin:surveys": "surveys",
    "admin:menu:activity": "events",
    "admin:menu:communications": "broadcast-history",
    "admin:participants": "participants",
    "admin:task:new": "create-task",
    "admin:menu:users": "people",
    "admin:people:ages": "participants",
    "admin:people:cities": "participants",
    "admin:people:directions": "participants",
    "admin:people:list:all:0:0": "participants",
    "admin:people:roles": "participants",
    "admin:people:search": "participants",
}


def _admin_url(settings: Settings, section: str = "") -> str:
    url = settings.effective_miniapp_url
    return miniapp_admin_section_url(url, section) if section else miniapp_admin_url(url)


@router.message(Command("panel"))
async def panel_launcher(message: Message, settings: Settings, state: FSMContext) -> None:
    """Keep /panel as a compatibility launcher, not a second Admin OS."""
    await state.clear()
    await message.answer(
        texts.ADMIN_PANEL_MOVED,
        reply_markup=open_app_button(_admin_url(settings)),
    )


@router.callback_query(F.data.in_(LEGACY_ADMIN_ACTIONS))
async def open_admin_miniapp(call: CallbackQuery, settings: Settings) -> None:
    """Give every retained legacy button one deterministic safe destination."""
    await call.answer()
    await call.message.answer(
        texts.ADMIN_PANEL_MOVED,
        reply_markup=open_app_button(_admin_url(settings, LEGACY_ADMIN_ACTIONS.get(call.data, ""))),
    )
