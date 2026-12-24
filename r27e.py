import asyncio,sys
from datetime import datetime,timezone
from sqlalchemy import select,func
from app.config import get_settings
from app.database.session import create_engine_and_sessionmaker
from app.database.recruitment_2027 import RecruitmentApplication as A,RecruitmentDelivery as D,RecruitmentCampaign as C
from app.services import recruitment_2027 as r
from app.services.audit_service import audit
G=sys.argv[1] if len(sys.argv)>1 else ""
EXPECTED={"projects","projects_dep","external","external_dep","community","community_dep","press","people","secretary"}
T="""<b>{name}какая роль в «ЭРЕ» твоя?</b>

Набор в руководящую команду на 2027 год ещё открыт. Посмотри, что тебе ближе:

🚀 <b>Запускать идеи</b>
Проектная деятельность: помогать авторам собрать команду и довести проект до результата.

🤝 <b>Договариваться</b>
Внешние связи: находить партнёров и строить сотрудничество.

💬 <b>Объединять людей</b>
Развитие сообщества: встречать новичков и помогать им найти своё дело.

📸 <b>Рассказывать</b>
Пресс-служба: показывать, чем живёт «ЭРА».

🌱 <b>Растить команду</b>
Кадровое развитие: поддерживать руководителей и помогать им расти.

🗂 <b>Держать всё в порядке</b>
Ответственный секретарь Совета: следить за решениями и сроками.

В каждом из трёх департаментов (проекты, внешние связи, сообщество) нужны и руководитель, и заместитель.

В анкете 10 вопросов. Ответы сохраняются, так что можно начать сегодня, а закончить позже.

<b>Заявки принимаем до 30 декабря, 20:00 по Еревану.</b>"""
def kb(group):
    b=[row for row in r.buttons(1,group=group)][::-1]
    return [[{**b[0][0],"text":"Выбрать должность"}],b[1]]
async def m():
    s=get_settings();e,f=create_engine_and_sessionmaker(s.database_url)
    async with f() as db:
        c=await db.get(C,1,with_for_update=True)
        taken=await r.occupied(db,s)&EXPECTED
        state=r.status(c,datetime.now(timezone.utc));until=r.deadline(c.closes)
        applied={x for x in await db.scalars(select(A.user_id).where(A.campaign_id==1,A.status!="draft"))}
        people=[u for u in (await r.audience(db))[0] if u.id not in applied]
        mine=D.delivery_key.like("r27:1:invite3:%")|(D.delivery_key=="r27:1:group3")
        new=await db.scalar(select(func.count()).select_from(D).where(mine))
        print("STATE",state,until,"OPEN_OK",set(c.positions)==EXPECTED,"TAKEN",sorted(taken),"AUDIENCE",len(people),"APPLIED",len(applied),"CHAT",bool(s.general_chat_id),"DELIVERY",s.recruitment_2027_delivery_enabled,"NEW_ROWS",new)
        ok=state=="open" and until=="30 декабря, 20:00" and set(c.positions)==EXPECTED and not taken and s.general_chat_id and s.recruitment_2027_delivery_enabled and not new
        if G=="go":
            if not ok:
                print("ABORT")
            else:
                db.add(D(campaign_id=1,delivery_key="r27:1:group3",chat_id=s.general_chat_id,kind="group",text=T.replace("{name}какая","Какая"),payload={"parse_mode":"HTML","buttons":kb(True)},status="queued"))
                for u in people:
                    db.add(D(campaign_id=1,delivery_key=f"r27:1:invite3:{u.id}",chat_id=u.telegram_id,user_id=u.id,kind="invite",text=r.personalize(T,u),payload={"parse_mode":"HTML","buttons":kb(False)},status="queued"))
                await audit(db,actor_id=10,action="recruitment2027.reinvite",entity_type="era_recruitment_campaign",entity_id=1,new_value={"recipients":len(people),"round":3})
                await db.commit();print("QUEUED",len(people))
        if G=="st":
            print("NEW",(await db.execute(select(D.kind,D.status,D.error,func.count()).where(mine).group_by(D.kind,D.status,D.error))).all())
    await e.dispose()
asyncio.run(m())
