import asyncio,sys
from datetime import datetime,timezone
from sqlalchemy import select,func
from aiogram import Bot
from app.config import get_settings
from app.database.session import create_engine_and_sessionmaker
from app.database.system_models import NotificationDelivery as N
from app.database.recruitment_2027 import RecruitmentApplication as A,RecruitmentDelivery as D,RecruitmentCampaign as C
from app.services import recruitment_2027 as r
from app.services.audit_service import audit
G=sys.argv[1] if len(sys.argv)>1 else ""
async def m():
    s=get_settings();e,f=create_engine_and_sessionmaker(s.database_url)
    async with f() as db:
        old=(await db.execute(select(N.chat_id,N.message_id).where(N.delivery_key.like("r27:1:invite:%")|(N.delivery_key=="r27:1:group"),N.message_id.is_not(None)))).all()
        c=await db.get(C,1);g,p=r.texts(list(c.positions),c.closes)
        people,_=await r.audience(db);applied={x for x in await db.scalars(select(A.user_id).where(A.status!="draft"))}
        people=[u for u in people if u.id not in applied]
        new=await db.scalar(select(func.count()).select_from(D).where(D.delivery_key.like("r27:1:invite2:%")|(D.delivery_key=="r27:1:group2")))
        print("OLD_WITH_ID",len(old),"AUDIENCE",len(people),"APPLIED",len(applied),"CHAT",bool(s.general_chat_id),"NEW_ROWS",new)
        if G=="go" and not new:
            if s.general_chat_id:
                db.add(D(campaign_id=1,delivery_key="r27:1:group2",chat_id=s.general_chat_id,kind="group",text=g,payload={"parse_mode":"HTML","buttons":r.buttons(1,group=True)},status="queued"))
            for u in people:
                db.add(D(campaign_id=1,delivery_key=f"r27:1:invite2:{u.id}",chat_id=u.telegram_id,user_id=u.id,kind="invite",text=r.personalize(p,u),payload={"parse_mode":"HTML","buttons":r.buttons(1,group=False)},status="queued"))
            await audit(db,actor_id=10,action="recruitment2027.reinvite",entity_type="era_recruitment_campaign",entity_id=1,new_value={"recipients":len(people)})
            await db.commit();print("QUEUED",len(people))
        if G=="st":
            print("NEW",(await db.execute(select(D.kind,D.status,func.count()).where(D.delivery_key.like("r27:1:invite2:%")|(D.delivery_key=="r27:1:group2")).group_by(D.kind,D.status))).all())
    await e.dispose()
    if G=="del":
        b=Bot(s.bot_token);ok=bad=0
        for chat,mid in old:
            try:
                await b.delete_message(chat,mid);ok+=1
            except Exception as x:
                bad+=1;print("ERR",chat==s.general_chat_id,type(x).__name__,str(x)[:60])
            await asyncio.sleep(0.07)
        await b.session.close();print("DELETED",ok,"FAILED",bad)
asyncio.run(m())
