"""Change one person's role from the Render shell, the same way the admin panel does.

Usage: PYTHONPATH=/app python scripts/grant_role.py <user_id> <telegram_id> <role> <actor_user_id>
The telegram_id must match the user row; the actor must be allowed to change roles.
Writes an audit record, syncs chat access and sends the usual role notice.
"""
from __future__ import annotations

import asyncio
import sys

from aiogram import Bot

from app.config import get_settings
from app.database.models import User
from app.database.session import create_engine_and_sessionmaker
from app.services.role_change_notice import announce_role_change
from app.services.user_management_service import change_role
from app.utils.constants import Role


async def main(user_id: int, telegram_id: int, role: Role, actor_user_id: int) -> int:
    settings = get_settings()
    engine, session_factory = create_engine_and_sessionmaker(settings.database_url)
    bot = Bot(settings.bot_token)
    try:
        async with session_factory() as session:
            actor = await session.get(User, actor_user_id)
            target = await session.get(User, user_id)
            if actor is None or target is None or target.telegram_id != telegram_id:
                print("refused: user/actor not found or telegram_id mismatch")
                return 1
            if target.role == role.value:
                print("nothing to do: role already set, no messages sent")
                return 0
            decision = await change_role(
                session, actor=actor, actor_telegram_id=int(actor.telegram_id),
                target=target, new_role=role, settings=settings,
            )
            if not decision.allowed:
                print(f"refused: {decision.reason}")
                return 1
            await session.commit()
            print(f"role set: {role.value}")
            await announce_role_change(bot, settings, session, target, role)
            await session.commit()
            print("notice sent")
            return 0
    finally:
        await bot.session.close()
        await engine.dispose()


if __name__ == "__main__":
    uid, tid, raw_role, actor_id = sys.argv[1:5]
    raise SystemExit(asyncio.run(main(int(uid), int(tid), Role(raw_role), int(actor_id))))
