"""Read-only summary of recruitment campaign 1. Prints to the terminal, writes nothing."""
import asyncio
from collections import Counter
from datetime import datetime, timezone

from sqlalchemy import select, text

from app.config import get_settings
from app.database.models import User
from app.database.recruitment_2027 import RecruitmentApplication as A, RecruitmentCampaign as C
from app.database.session import create_engine_and_sessionmaker as make
from app.services import recruitment_2027 as r
from app.services.goals_2027_plan import YEREVAN


async def main():
    settings = get_settings()
    engine, factory = make(settings.database_url)
    async with factory() as s:
        await s.execute(text("SET TRANSACTION READ ONLY"))
        for c in await s.scalars(select(C).order_by(C.id)):
            print("CAMPAIGN", c.id, c.status, r.status(c, datetime.now(timezone.utc)), "closes",
                  r.utc(c.closes).astimezone(YEREVAN), "review", r.utc(c.review_until).astimezone(YEREVAN), len(c.positions))
        people = await r.reviewers(s, settings)
        for uid, roles in people.items():
            u = await s.get(User, uid)
            print("HOLDS", roles, uid, u.first_name, u.last_name or "")
        apps = (await s.execute(select(A, User).join(User, User.id == A.user_id)
                                .order_by(A.campaign_id, A.position, A.submitted_at))).all()
        for a, u in apps:
            if a.status == "draft":
                continue
            done, late = await r.candidate_facts(s, u.id)
            when = a.submitted_at and r.utc(a.submitted_at).astimezone(YEREVAN).strftime("%d.%m %H:%M")
            name = (a.snapshot or {}).get("name") or f"{u.first_name} {u.last_name or ''}".strip()
            print(f"APP {a.id} c{a.campaign_id} {a.position} | {a.status} | {name} u{u.id} | {when} | score={r.total(a.scores)}"
                  f" practice={'y' if a.practice else 'n'} interview={'y' if a.interview_at else 'n'}"
                  f" due={a.practice_due and r.utc(a.practice_due).astimezone(YEREVAN).strftime('%d.%m %H:%M')}"
                  f" reserve={'y' if a.reserve_consent else 'n'} done={done} late={late}")
        print("WITHDRAWN", sum(a.status == "withdrawn" for a, _ in apps))
        print("DRAFTS", dict(Counter(a.position for a, _ in apps if a.status == "draft")),
              "people", len({a.user_id for a, _ in apps if a.status == "draft"}))
    await engine.dispose()

asyncio.run(main())
