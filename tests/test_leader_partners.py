"""Partner cards over isolated ASGI + SQLite: who sees contacts, who changes what, what members never get."""
import json

from sqlalchemy import select

from app.api.v1.leader_partners import router
from app.database.models import AuditLog
from app.database.partners import Partner, PartnerContact, PartnerInitiative
from app.services.recognition_catalog import seed_recognition_catalog
from tests.test_leader_space import CHAIR, MEMBER, PRESS, PROJECTS, SpaceTests as Base

URL = "/partners"
PERSON = {"name": "Анна Иванова", "position": "Заместитель директора", "phone": "+374 (91) 00-00-00",
          "telegram": "https://t.me/anna_test", "email": "anna@example.com"}


class PartnerTests(Base):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.app.include_router(router)

    async def cards(self):
        return (await self.api.get(URL)).json()["partners"]

    async def test_leader_adds_a_card_and_others_find_the_contact(self):
        self.uid = PRESS
        made = await self.api.post(URL, json={"name": "Фонд", "notes": "Пишем на вы", "contact": PERSON})
        self.assertEqual(made.status_code, 200, made.text)
        self.uid = PROJECTS
        card, = await self.cards()
        contact, = card["contacts"]
        self.assertEqual((contact["phone"], contact["telegram"]), ("+37491000000", "anna_test"))
        self.assertEqual((card["notes"], card["public"], contact["can_remove"]), ("Пишем на вы", False, False))
        # A duplicate would split the contacts of one organisation.
        self.assertEqual((await self.api.post(URL, json={"name": "ФОНД"})).status_code, 409)
        one = f"{URL}/{card['id']}/contacts/{contact['id']}"
        self.assertEqual((await self.api.put(one, json={**PERSON, "position": "Директор"})).status_code, 200)
        self.assertEqual((await self.api.delete(one)).status_code, 403)
        self.uid = CHAIR
        self.assertEqual((await self.api.delete(one)).status_code, 200)
        self.assertIsNone(await self.db.scalar(select(PartnerContact)))
        journal = json.dumps([row.new_value for row in await self.db.scalars(select(AuditLog))], ensure_ascii=False)
        self.assertNotIn("374", journal)
        self.assertNotIn("anna", journal.lower())

    async def test_only_seat_holders_read_contacts(self):
        self.uid = MEMBER
        self.assertEqual((await self.api.get(URL)).status_code, 403)
        self.assertEqual((await self.api.post(URL, json={"name": "Фонд"})).status_code, 403)

    async def test_bad_values_are_refused_and_nothing_is_saved(self):
        for bad in ({"phone": "12"}, {"phone": "позвонить"}, {"telegram": "a b"}, {"email": "нет"}):
            answer = await self.api.post(URL, json={"name": "Фонд", "contact": {"name": "Анна", **bad}})
            self.assertEqual(answer.status_code, 409, bad)
        self.assertEqual((await self.api.post(URL, json={"name": "Фонд", "url": "javascript:alert(1)"})).status_code, 422)
        self.assertEqual(await self.cards(), [])

    async def test_public_card_is_opened_by_heads_and_kept_by_managers(self):
        self.uid = PRESS
        pid = (await self.api.post(URL, json={"name": "Фонд", "description": "Стажировки"})).json()["id"]
        body = {"name": "Фонд", "description": "Стажировки", "public": True}
        self.assertEqual((await self.api.put(f"{URL}/{pid}", json=body)).status_code, 403)
        self.uid = CHAIR
        self.assertEqual((await self.api.put(f"{URL}/{pid}", json={**body, "description": ""})).status_code, 409)
        self.assertEqual((await self.api.put(f"{URL}/{pid}", json=body)).status_code, 200)
        self.uid = PRESS
        self.assertEqual((await self.api.put(f"{URL}/{pid}", json={**body, "name": "Другой"})).status_code, 403)
        self.assertEqual((await self.api.put(f"{URL}/{pid}", json={**body, "notes": "Звонить утром"})).status_code, 200)
        self.assertEqual((await self.api.delete(f"{URL}/{pid}")).status_code, 403)
        self.uid = CHAIR
        offer = PartnerInitiative(partner_id=pid, title="Стажировка", description="Лето")
        self.db.add(offer)
        await self.db.commit()
        self.assertEqual((await self.api.delete(f"{URL}/{pid}")).status_code, 409)
        offer.is_archived = True
        await self.db.commit()
        self.assertEqual((await self.api.delete(f"{URL}/{pid}")).status_code, 200)
        self.assertEqual(await self.cards(), [])

    async def test_certificate_issuers_keep_their_name_but_take_contacts(self):
        await seed_recognition_catalog(self.db)
        await self.db.commit()
        house = next(card for card in await self.cards() if card["name"] == "Русский дом")
        same = {"name": house["name"], "description": house["description"], "public": True}
        path = f"{URL}/{house['id']}"
        self.assertEqual((await self.api.put(path, json={**same, "name": "Другое имя"})).status_code, 409)
        self.assertEqual((await self.api.delete(path)).status_code, 409)
        self.assertEqual((await self.api.put(path, json={**same, "notes": "Приёмная до 17"})).status_code, 200)
        self.assertEqual((await self.api.post(path + "/contacts", json=PERSON)).status_code, 200)
        await seed_recognition_catalog(self.db)
        await self.db.commit()
        again = next(card for card in await self.cards() if card["id"] == house["id"])
        self.assertEqual((again["notes"], len(again["contacts"])), ("Приёмная до 17", 1))
        self.assertEqual(len(list(await self.db.scalars(select(Partner).where(Partner.name == "Русский дом")))), 1)


# Only the setup of the base class is needed here, its own tests run in their own module.
for name in [n for n in dir(Base) if n.startswith("test_")]:
    setattr(PartnerTests, name, None)
del Base
