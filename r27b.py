import asyncio,sys
from datetime import datetime,timezone
from sqlalchemy import select,func
from app.config import get_settings
from app.database.session import create_engine_and_sessionmaker
from app.database.models import User
from app.database.recruitment_2027 import RecruitmentApplication as A,RecruitmentDelivery as D,RecruitmentCampaign as C
from app.services import recruitment_2027 as r
from app.services.audit_service import audit
G=sys.argv[1] if len(sys.argv)>1 else ""
async def m():
    s=get_settings();e,f=create_engine_and_sessionmaker(s.database_url);n=datetime.now(timezone.utc)
    async with f() as db:
        ch=await r.chair_recipient(db,s);print("CHAIR",ch and ch.id,"FLAGS",s.recruitment_2027_delivery_enabled,s.recruitment_2027_chair_delivery_enabled)
        have={x for x in await db.scalars(select(D.application_id).where(D.kind==r.CHAIR_DOC))}
        apps=[a for a in await db.scalars(select(A).where(A.status!="draft").order_by(A.id)) if a.id not in have]
        for a in apps:
            u=await db.get(User,a.user_id);print("APP",a.id,a.position,a.status,len(a.answers or []),bool(a.snapshot),r.display_name(u,a.applicant_name))
        c=await db.get(C,1);g,p=r.texts(list(c.positions),c.closes);print("CAMP",c.status,c.positions,c.closes)
        if G=="docs" and ch:
            for a in apps:
                u=await db.get(User,a.user_id)
                if not a.snapshot:
                    a.snapshot={"name":r.display_name(u,a.applicant_name) or "Кандидат","username":u.username or None,"telegram_id":u.telegram_id,"questions":list(r.QUESTIONS),"version":1}
                db.add(D(campaign_id=a.campaign_id,application_id=a.id,delivery_key=f"r27:{a.campaign_id}:doc:{a.id}",chat_id=ch.telegram_id,user_id=ch.id,kind=r.CHAIR_DOC,text="",status="queued"))
            await audit(db,actor_id=10,action="recruitment2027.backfill_docs",entity_type="era_recruitment_campaign",entity_id=1,new_value={"applications":[a.id for a in apps]})
            await db.commit();print("DOCS_QUEUED",len(apps))
        if G=="preview" and ch:
            t=int(n.timestamp());h="<b>Предпросмотр рассылки (видите только вы)</b>\n\nНиже 1) личное сообщение каждому участнику, 2) пост в общем чате. Кнопки рабочие. Рассылки ещё не было."
            r.queue_message(db,f"r27:pv:{t}:0",ch,"chair_card",h,payload={"parse_mode":"HTML"})
            r.queue_message(db,f"r27:pv:{t}:1",ch,"chair_card",r.personalize(p,ch),payload={"parse_mode":"HTML","buttons":r.buttons(1,group=False)})
            r.queue_message(db,f"r27:pv:{t}:2",ch,"chair_card",g,payload={"parse_mode":"HTML","buttons":r.buttons(1,group=True)})
            await db.commit();print("PREVIEW_QUEUED")
        if G=="st":
            print("DLV",(await db.execute(select(D.kind,D.status,func.count()).where(D.updated_at>datetime(2026,12,21,10,tzinfo=timezone.utc)).group_by(D.kind,D.status))).all())
            print("DOCS",(await db.execute(select(D.application_id,D.status,D.error,D.message_id).where(D.kind==r.CHAIR_DOC))).all())
    await e.dispose()
asyncio.run(m())
