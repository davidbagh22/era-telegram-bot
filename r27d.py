import asyncio
from datetime import datetime,timezone,timedelta
from sqlalchemy import select,func
from app.config import get_settings
from app.database.session import create_engine_and_sessionmaker
from app.database.recruitment_2027 import RecruitmentApplication as A,RecruitmentDelivery as D
from app.database.system_models import NotificationDelivery as N
async def m():
    s=get_settings();e,f=create_engine_and_sessionmaker(s.database_url);n=datetime.now(timezone.utc)
    async with f() as db:
        print("APPS",(await db.execute(select(A.position,A.status,func.count()).group_by(A.position,A.status))).all())
        print("DOCS",(await db.execute(select(D.status,D.error,func.count()).where(D.kind=="chair_doc").group_by(D.status,D.error))).all())
        print("OUTBOX24",(await db.execute(select(D.kind,D.status,func.count()).where(D.updated_at>n-timedelta(hours=8),D.kind!="chair_doc").group_by(D.kind,D.status))).all())
        print("STUCK",await db.scalar(select(func.count()).select_from(D).where(D.status.in_(("queued","sending")),D.updated_at<n-timedelta(minutes=15))))
        print("NOTIF8H",(await db.execute(select(N.status,func.count()).where(N.updated_at>n-timedelta(hours=8)).group_by(N.status))).all())
    await e.dispose()
asyncio.run(m())
