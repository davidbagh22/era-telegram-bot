"""Partner cards of the leadership: organisations and the people to write to there.

Organisations are the ordinary ``Partner`` rows. ``notes`` and every contact are internal: members see only
the name, description and link, and only after Давид or Елена open the card for them (``is_active``).
"""
from __future__ import annotations

import re

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models import User
from app.database.partners import Partner, PartnerContact, PartnerInitiative
from app.services.audit_service import audit
from app.services.leader_space import HEADS, SpaceDenied, SpaceError

MANAGERS = HEADS | {"external", "external_dep"}
ISSUER = "issuer"  # kept by recognition_catalog: its name and description belong to the certificates
PUBLIC = ("name", "description", "source_url")
CONTACT = ("name", "position", "phone", "telegram", "email", "note")
TELEGRAM = re.compile(r"(?:https?://)?(?:t(?:elegram)?\.me/|@)?([A-Za-z]\w{3,31})/?", re.ASCII)


def manages(actor: User, people: dict[int, list[str]]) -> bool:
    return bool(MANAGERS & set(people[actor.id]))


def clean_contact(data: dict) -> dict:
    result = {key: (data.get(key) or "").strip() or None for key in CONTACT}
    if not result["name"]:
        raise SpaceError("Укажите имя контакта.")
    if result["phone"]:
        digits = re.sub(r"\D", "", result["phone"])
        if not 6 <= len(digits) <= 15 or re.search(r"[^\d\s()+.\-]", result["phone"]):
            raise SpaceError("Проверьте телефон: нужен номер целиком, например +374 91 123456.")
        result["phone"] = ("+" if result["phone"].startswith("+") else "") + digits
    if result["telegram"]:
        found = TELEGRAM.fullmatch(result["telegram"])
        if not found:
            raise SpaceError("Проверьте Telegram: нужен ник, например @username.")
        result["telegram"] = found[1]
    if result["email"] and not re.fullmatch(r"[^@\s?&]+@[^@\s?&]+\.[^@\s?&]+", result["email"]):
        raise SpaceError("Проверьте почту.")
    return result


async def find(session: AsyncSession, partner_id: int) -> Partner:
    partner = await session.get(Partner, partner_id)
    if partner is None or partner.is_archived:
        raise SpaceError("Этой карточки уже нет. Обновите список.")
    return partner


async def board(session: AsyncSession, actor: User, people: dict[int, list[str]]) -> dict:
    partners = list(await session.scalars(select(Partner).where(Partner.is_archived.is_(False))))
    contacts: dict[int, list[PartnerContact]] = {}
    for contact in await session.scalars(select(PartnerContact).order_by(PartnerContact.id)):
        contacts.setdefault(contact.partner_id, []).append(contact)
    manager = manages(actor, people)
    return {
        "can": {"publish": bool(HEADS & set(people[actor.id]))},
        "partners": [{
            "id": p.id, "name": p.name, "description": p.description, "url": p.source_url, "notes": p.notes,
            "public": p.is_active, "issuer": p.status == ISSUER,
            "can_rename": p.status != ISSUER and (manager or not p.is_active),
            "can_remove": p.status != ISSUER and (manager or (p.created_by == actor.id and not p.is_active)),
            "contacts": [{"id": c.id, **{key: getattr(c, key) for key in CONTACT},
                          "can_remove": manager or c.created_by == actor.id} for c in contacts.get(p.id, [])],
        } for p in sorted(partners, key=lambda p: p.name.casefold())],
    }


async def save(session: AsyncSession, actor: User, people: dict[int, list[str]], data: dict,
               partner_id: int | None = None) -> Partner:
    """Create or change an organisation. Any leader fills cards; what members see is changed by managers."""
    partner = await find(session, partner_id) if partner_id else Partner(
        name="", description="", is_active=False, created_by=actor.id)
    values = {"name": data["name"], "description": data["description"], "source_url": data["url"] or None,
              "notes": data["notes"] or None, "is_active": data["public"]}
    changed = [key for key, value in values.items() if (getattr(partner, key) or "") != (value or "")]
    if partner.status == ISSUER and {*PUBLIC, "is_active"} & {*changed}:
        raise SpaceError("Эта организация выдаёт сертификаты ЭРА, поэтому меняются только заметки и контакты.")
    if "is_active" in changed and not HEADS & set(people[actor.id]):
        raise SpaceDenied("Карточку участникам открывают Давид и Елена.")
    if partner.is_active and {*PUBLIC} & {*changed} and not manages(actor, people):
        raise SpaceDenied("Эту карточку видят участники. Описание меняют Давид, Елена и внешние связи.")
    if values["is_active"] and not values["description"] and changed:
        raise SpaceError("Добавьте описание: его увидят участники.")
    if "name" in changed:
        # Compared in Python: SQLite does not lower Cyrillic, and the list is short.
        names = await session.execute(select(Partner.id, Partner.name).where(Partner.is_archived.is_(False)))
        if any(pid != partner_id and name.strip().casefold() == values["name"].casefold() for pid, name in names):
            raise SpaceError("Такая организация уже есть. Откройте её карточку и добавьте контакт.")
    for key in changed:
        setattr(partner, key, values[key])
    session.add(partner)
    await session.flush()
    await audit(session, actor_id=actor.id, action="partner.updated" if partner_id else "partner.created",
                entity_type="partner", entity_id=partner.id, new_value={"name": partner.name, "changed": changed})
    return partner


async def remove(session: AsyncSession, actor: User, people: dict[int, list[str]], partner_id: int) -> None:
    """Hidden, not erased: an admin can bring the row back."""
    partner = await find(session, partner_id)
    if partner.status == ISSUER:
        raise SpaceError("Эта организация выдаёт сертификаты ЭРА, её нельзя убрать.")
    if not manages(actor, people) and (partner.is_active or partner.created_by != actor.id):
        raise SpaceDenied("Убрать карточку могут её автор, Давид, Елена и внешние связи.")
    if await session.scalar(select(func.count(PartnerInitiative.id)).where(
            PartnerInitiative.partner_id == partner.id, PartnerInitiative.is_archived.is_(False))):
        raise SpaceError("У партнёра есть предложения для участников. Сначала уберите их.")
    partner.is_active, partner.is_archived = False, True
    await audit(session, actor_id=actor.id, action="partner.archived", entity_type="partner", entity_id=partner.id,
                new_value={"name": partner.name})


async def save_contact(session: AsyncSession, actor: User, partner_id: int, data: dict,
                       contact_id: int | None = None) -> PartnerContact:
    partner = await find(session, partner_id)
    values = clean_contact(data)
    if contact_id:
        contact = await find_contact(session, partner_id, contact_id)
    else:
        contact = PartnerContact(partner_id=partner.id, created_by=actor.id)
    changed = [key for key in CONTACT if getattr(contact, key) != values[key]]
    for key in changed:
        setattr(contact, key, values[key])
    session.add(contact)
    await session.flush()
    # The journal is copied into chats, so it says what was changed but never the phone or the address.
    await audit(session, actor_id=actor.id, action="partner.contact_saved", entity_type="partner",
                entity_id=partner.id, new_value={"partner": partner.name, "changed": changed})
    return contact


async def find_contact(session: AsyncSession, partner_id: int, contact_id: int) -> PartnerContact:
    contact = await session.get(PartnerContact, contact_id)
    if contact is None or contact.partner_id != partner_id:
        raise SpaceError("Этого контакта уже нет. Обновите список.")
    return contact


async def remove_contact(session: AsyncSession, actor: User, people: dict[int, list[str]], partner_id: int,
                         contact_id: int) -> None:
    """Erased for good: this is somebody's personal data."""
    partner = await find(session, partner_id)
    contact = await find_contact(session, partner_id, contact_id)
    if not manages(actor, people) and contact.created_by != actor.id:
        raise SpaceDenied("Удалить контакт могут его автор, Давид, Елена и внешние связи.")
    await session.delete(contact)
    await audit(session, actor_id=actor.id, action="partner.contact_removed", entity_type="partner",
                entity_id=partner.id, new_value={"partner": partner.name})
