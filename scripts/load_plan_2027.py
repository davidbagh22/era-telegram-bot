"""Load the leaders' task plan from a spreadsheet. Without --apply nothing is saved and nothing is sent.

Usage: PYTHONPATH=/app python scripts/load_plan_2027.py <plan.xlsx> <plan_name> [--apply]
The tasks are written on behalf of the chair (ERA_CHAIR_USER_ID). With --apply every leader who already
holds a seat gets one message with the list; tasks of a free seat wait for the appointment.
"""
from __future__ import annotations

import argparse
import asyncio
from collections import Counter
from datetime import datetime

from app.config import get_settings
from app.database.models import User
from app.database.session import create_engine_and_sessionmaker
from app.services.goals_2027 import roster
from app.services.goals_2027_plan import YEREVAN
from app.services.leader_space import UNITS
from app.services.plan_import_2027 import PlanError, load_plan, read_plan


async def main(path: str, plan: str, apply: bool) -> int:
    settings = get_settings()
    now = datetime.now(YEREVAN)
    engine, session_factory = create_engine_and_sessionmaker(settings.database_url)
    try:
        rows = read_plan(path, now)
        async with session_factory() as session:
            people = await roster(session, settings, now.date())
            actor = await session.get(User, settings.era_chair_user_id) if settings.era_chair_user_id else None
            if actor is None:
                raise PlanError("ERA_CHAIR_USER_ID не настроен.")
            added, assigned = await load_plan(session, actor, people, now, plan, rows)
            if apply:
                await session.commit()
            else:
                await session.rollback()
    except PlanError as exc:
        print(f"refused:\n{exc}")
        return 1
    finally:
        await engine.dispose()
    print("SAVED" if apply else "DRY RUN, nothing saved")
    print(f"rows={len(rows)} added={len(added)} already_there={len(rows) - len(added)} assigned_to_people={assigned}")
    for unit, count in Counter(row.unit for row in added).items():
        print(f"{UNITS[unit].title}: {count}")
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("path")
    parser.add_argument("plan")
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    raise SystemExit(asyncio.run(main(args.path, args.plan, args.apply)))
