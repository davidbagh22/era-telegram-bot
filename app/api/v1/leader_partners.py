"""Partner cards with contacts. Seat holders only, like the rest of the leadership space."""
from fastapi import APIRouter, Depends
from pydantic import Field, field_validator

from app.api.feature_gate import require_feature
from app.api.v1.goals_2027 import Actor, PositiveId, Roster, Session
from app.api.v1.leader_space import Body, Limited, guarded
from app.services import leader_partners as partners
from app.services.feature_flags import Feature

router = APIRouter(prefix="/leader-space/partners", tags=["leader-partners"],
                   dependencies=[Depends(require_feature(Feature.GOALS_2027))])


class ContactBody(Body):
    name: str = Field(min_length=1, max_length=160)
    position: str = Field(default="", max_length=160)
    phone: str = Field(default="", max_length=32)
    telegram: str = Field(default="", max_length=64)
    email: str = Field(default="", max_length=160)
    note: str = Field(default="", max_length=1000)


class PartnerBody(Body):
    name: str = Field(min_length=2, max_length=255)
    description: str = Field(default="", max_length=2000)
    url: str = Field(default="", max_length=500)
    notes: str = Field(default="", max_length=4000)
    public: bool = False

    @field_validator("url")
    @classmethod
    def web_address(cls, value: str) -> str:
        """Opened by a tap, so only ordinary web addresses are kept."""
        if not value or value.lower().startswith(("http://", "https://")):
            return value
        if ":" in value.split("/")[0]:
            raise ValueError("web address expected")
        return f"https://{value}"


class NewPartner(PartnerBody):
    contact: ContactBody | None = None


@router.get("")
async def read(session: Session, actor: Actor, people: Roster) -> dict:
    return await partners.board(session, actor, people)


@router.post("", dependencies=Limited)
async def create(body: NewPartner, session: Session, actor: Actor, people: Roster) -> dict:
    partner = await guarded(partners.save(session, actor, people, body.model_dump(exclude={"contact"})))
    if body.contact:
        await guarded(partners.save_contact(session, actor, partner.id, body.contact.model_dump()))
    return {"id": partner.id}


@router.put("/{partner_id}", dependencies=Limited)
async def update(partner_id: PositiveId, body: PartnerBody, session: Session, actor: Actor, people: Roster) -> dict:
    return {"id": (await guarded(partners.save(session, actor, people, body.model_dump(), partner_id))).id}


@router.delete("/{partner_id}", dependencies=Limited)
async def remove(partner_id: PositiveId, session: Session, actor: Actor, people: Roster) -> dict:
    await guarded(partners.remove(session, actor, people, partner_id))
    return {"ok": True}


@router.post("/{partner_id}/contacts", dependencies=Limited)
async def add_contact(partner_id: PositiveId, body: ContactBody, session: Session, actor: Actor,
                      people: Roster) -> dict:
    return {"id": (await guarded(partners.save_contact(session, actor, partner_id, body.model_dump()))).id}


@router.put("/{partner_id}/contacts/{contact_id}", dependencies=Limited)
async def update_contact(partner_id: PositiveId, contact_id: PositiveId, body: ContactBody, session: Session,
                         actor: Actor, people: Roster) -> dict:
    return {"id": (await guarded(
        partners.save_contact(session, actor, partner_id, body.model_dump(), contact_id))).id}


@router.delete("/{partner_id}/contacts/{contact_id}", dependencies=Limited)
async def remove_contact(partner_id: PositiveId, contact_id: PositiveId, session: Session, actor: Actor,
                         people: Roster) -> dict:
    await guarded(partners.remove_contact(session, actor, people, partner_id, contact_id))
    return {"ok": True}
