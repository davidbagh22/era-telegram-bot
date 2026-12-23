# read-only: find Elena's Telegram ID
import asyncio
from sqlalchemy import select, or_
from app.config import get_settings
from app.database.session import create_engine_and_sessionmaker
from app.database.models import User

async def main():
    eng, sf = create_engine_and_sessionmaker(get_settings().database_url)
    async with sf() as s:
        rows = (await s.execute(select(User.id, User.telegram_id, User.username, User.first_name, User.last_name, User.role).where(or_(User.username.ilike("lllllenochkaa"), User.last_name.ilike("%арапетян%"))))).all()
        for r in rows:
            print("ROW", tuple(r))
    await eng.dispose()

asyncio.run(main())
