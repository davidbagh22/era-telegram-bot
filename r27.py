import asyncio,sys
from datetime import datetime,timezone
from sqlalchemy import select,func
from aiogram import Bot
from aiogram.types import BufferedInputFile
from app.config import get_settings
from app.database.session import create_engine_and_sessionmaker
from app.database.recruitment_2027 import RecruitmentApplication as A,RecruitmentDelivery as D
from app.services import recruitment_2027 as r,recruitment_pdf as pdf
from app.services.audit_service import audit
G=sys.argv[1] if len(sys.argv)>1 else ""
P=["projects_dep","external_dep","community_dep"]
async def m():
    s=get_settings();e,f=create_engine_and_sessionmaker(s.database_url);n=datetime.now(timezone.utc)
    async with f() as db:
        print("APP",(await db.execute(select(A.position,A.status,func.count()).group_by(A.position,A.status))).all())
        print("DLV",(await db.execute(select(D.kind,D.status,func.count()).group_by(D.kind,D.status))).all())
        v=await r.extend(db,s,1,P,None,n);print("EXT",v["added"],v["queued"])
        if G=="go" and v["added"]:
            await r.extend(db,s,1,P,v["key"],n)
            await audit(db,actor_id=10,action="recruitment2027.extend",entity_type="era_recruitment_campaign",entity_id=1,new_value={"positions":v["positions"]})
            await db.commit();print("EXTENDED")
        c=await r.chair_recipient(db,s);print("CHAIR",c and c.id)
    await e.dispose()
    if G=="pdf" and c:
        a=["Хочу помогать авторам идей запускать первые проекты.","Договаривалась бы о следующем шаге сразу после презентации идеи.","Организовала книжный обмен: нашли новую площадку за день, пришли 23 человека.","Сама распределю задачи, а деньги и договоры оставлю до согласования.","6–8 часов в неделю: вторник, четверг и суббота.","Встречусь с авторами, проведу встречу для поиска команды, помогу провести первое мероприятие.","Поговорю наедине, выясню причину и договорюсь о ближайшем шаге.","Сколько авторов провели первый проект и собрали команду сами.","Да, интересна должность заместителя.",""]
        d=pdf.render(application_id=1,name="Анна Арамян",username="example_candidate",position_title=r.title("projects"),submitted_at=n,questions=r.QUESTIONS,answers=a,terms=True,consent=True,reserve=True)
        t=f"<b>Проверка доставки · вымышленные данные</b>\n\n<b>Анна Арамян</b> · <a href=\"https://t.me/example_candidate\">@example_candidate</a>\n{r.title('projects')}\nЗаявка №001 · {pdf.when(n)} по Еревану"
        b=Bot(s.bot_token)
        msg=await b.send_document(c.telegram_id,BufferedInputFile(d,filename=pdf.filename(1,"Анна Арамян","projects")),caption=t,parse_mode="HTML")
        print("SENT",msg.message_id,bool(msg.document));await b.session.close()
asyncio.run(m())
