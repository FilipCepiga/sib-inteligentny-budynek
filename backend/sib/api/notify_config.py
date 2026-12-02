"""Reguły powiadamiania, kontakty służb, kanały i test kanału (UC-10, US-3)."""
from typing import Literal, Optional

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from .. import clock, security
from .. import domain as d
from ..db import get_db
from ..errors import ApiError
from ..models import Channel, Contact, ContactAddress, NotificationRule, User
from ..services import history, notifications

router = APIRouter(tags=["Powiadamianie"])
STAFF = (d.OPERATOR, d.ADMINISTRATOR)
ADMIN = security.require(d.ADMINISTRATOR)


# ---------------------------------------------------------------- reguły

class RuleIn(BaseModel):
    alarmType: Literal["DYM", "RUCH_POZA_GODZINAMI", "UTRATA_ŁĄCZNOŚCI"]
    reactionS: int = Field(ge=10, le=24 * 3600)
    autoNotify: bool = True
    contactIds: list[int] = Field(default_factory=list)


def rule_dto(r: NotificationRule) -> dict:
    return {"ruleId": r.id, "alarmType": r.alarm_type, "alarmLabel": d.ALARM_LABEL.get(r.alarm_type),
            "reactionS": r.reaction_s, "autoNotify": r.auto_notify,
            "contactIds": [c.id for c in r.contacts],
            "contacts": [{"contactId": c.id, "name": c.name} for c in r.contacts]}


def _contacts(db: Session, ids: list[int]) -> list[Contact]:
    out = []
    for cid in dict.fromkeys(ids):
        c = db.get(Contact, cid)
        if c is None:
            raise ApiError(422, "CONTACT_NOT_FOUND", f"Kontakt {cid} nie istnieje.")
        out.append(c)
    return out


@router.get("/notification-rules", summary="Reguły powiadamiania (czas T, kontakty)")
async def list_rules(_u: User = Depends(security.require(*STAFF)), db: Session = Depends(get_db)):
    return [rule_dto(r) for r in db.query(NotificationRule).order_by(NotificationRule.id).all()]


@router.post("/notification-rules", status_code=201, summary="Dodaje regułę")
async def add_rule(body: RuleIn, user: User = Depends(ADMIN), db: Session = Depends(get_db)):
    if notifications.rule_for(db, body.alarmType):
        raise ApiError(409, "RULE_EXISTS", "Reguła dla tego rodzaju alarmu już istnieje – zmień ją.")
    r = NotificationRule(alarm_type=body.alarmType, reaction_s=body.reactionS, auto_notify=body.autoNotify,
                         contacts=_contacts(db, body.contactIds))
    db.add(r)
    db.flush()
    history.log(db, d.EV_KONFIGURACJA, f"Dodano regułę powiadamiania: {d.ALARM_LABEL[r.alarm_type]}, "
                                       f"T = {r.reaction_s} s", user=user)
    db.commit()
    return rule_dto(r)


@router.put("/notification-rules/{ruleId}", summary="Zmienia regułę")
async def put_rule(ruleId: int, body: RuleIn, user: User = Depends(ADMIN), db: Session = Depends(get_db)):
    r = db.get(NotificationRule, ruleId)
    if r is None:
        raise ApiError(404, "RULE_NOT_FOUND", "Reguła nie istnieje.")
    other = notifications.rule_for(db, body.alarmType)
    if other is not None and other.id != r.id:
        raise ApiError(409, "RULE_EXISTS", "Reguła dla tego rodzaju alarmu już istnieje.")
    r.alarm_type, r.reaction_s, r.auto_notify = body.alarmType, body.reactionS, body.autoNotify
    r.contacts = _contacts(db, body.contactIds)
    history.log(db, d.EV_KONFIGURACJA, f"Zmieniono regułę powiadamiania: {d.ALARM_LABEL[r.alarm_type]}, "
                                       f"T = {r.reaction_s} s, automatycznie: {'tak' if r.auto_notify else 'nie'}",
                user=user)
    db.commit()
    return rule_dto(r)


@router.delete("/notification-rules/{ruleId}", status_code=204, summary="Usuwa regułę")
async def delete_rule(ruleId: int, user: User = Depends(ADMIN), db: Session = Depends(get_db)):
    r = db.get(NotificationRule, ruleId)
    if r is None:
        raise ApiError(404, "RULE_NOT_FOUND", "Reguła nie istnieje.")
    label = d.ALARM_LABEL.get(r.alarm_type, r.alarm_type)
    db.delete(r)
    history.log(db, d.EV_KONFIGURACJA, f"Usunięto regułę powiadamiania: {label}", user=user)
    db.commit()


# ---------------------------------------------------------------- kontakty

class AddressIn(BaseModel):
    addressId: Optional[int] = None
    channelId: int
    address: str = Field(min_length=3, max_length=200)


class ContactIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    serviceType: Literal["OCHRONA", "STRAŻ_POŻARNA", "SERWIS"]
    addresses: list[AddressIn] = Field(default_factory=list)


def contact_dto(db: Session, c: Contact) -> dict:
    rules = [r.alarm_type for r in db.query(NotificationRule).all() if c in r.contacts]
    return {"contactId": c.id, "name": c.name, "serviceType": c.service_type, "ruleTypes": rules,
            "addresses": [{"addressId": a.id, "channelId": a.channel_id, "channel": notifications.channel_dto(a.channel),
                           "address": a.address, "testState": a.test_state, "testAt": clock.iso(a.test_at),
                           "testError": a.test_error} for a in sorted(c.addresses, key=lambda a: a.channel.priority)]}


def _apply_addresses(db: Session, c: Contact, items: list[AddressIn]) -> None:
    keep = {}
    for item in items:
        if db.get(Channel, item.channelId) is None:
            raise ApiError(422, "CHANNEL_NOT_FOUND", "Kanał nie istnieje.")
        existing = next((a for a in c.addresses if a.id == item.addressId), None) if item.addressId else None
        if existing is not None:
            if existing.address != item.address.strip() or existing.channel_id != item.channelId:
                existing.test_state, existing.test_at, existing.test_error = None, None, None
            existing.channel_id, existing.address = item.channelId, item.address.strip()
            keep[existing.id] = existing
        else:
            a = ContactAddress(channel_id=item.channelId, address=item.address.strip())
            c.addresses.append(a)
    for a in list(c.addresses):
        if a.id is not None and a.id not in keep:
            c.addresses.remove(a)


@router.get("/contacts", summary="Kontakty służb z adresami w kanałach")
async def list_contacts(_u: User = Depends(security.require(*STAFF)), db: Session = Depends(get_db)):
    return [contact_dto(db, c) for c in db.query(Contact).order_by(Contact.id).all()]


@router.post("/contacts", status_code=201, summary="Dodaje kontakt")
async def add_contact(body: ContactIn, user: User = Depends(ADMIN), db: Session = Depends(get_db)):
    c = Contact(name=body.name, service_type=body.serviceType)
    db.add(c)
    _apply_addresses(db, c, body.addresses)
    db.flush()
    history.log(db, d.EV_KONFIGURACJA, f"Dodano kontakt służby „{c.name}”", user=user)
    db.commit()
    return contact_dto(db, c)


@router.put("/contacts/{contactId}", summary="Zmienia kontakt")
async def put_contact(contactId: int, body: ContactIn, user: User = Depends(ADMIN), db: Session = Depends(get_db)):
    c = db.get(Contact, contactId)
    if c is None:
        raise ApiError(404, "CONTACT_NOT_FOUND", "Kontakt nie istnieje.")
    c.name, c.service_type = body.name, body.serviceType
    _apply_addresses(db, c, body.addresses)
    db.flush()
    history.log(db, d.EV_KONFIGURACJA, f"Zmieniono kontakt służby „{c.name}”", user=user)
    db.commit()
    db.refresh(c)
    return contact_dto(db, c)


@router.delete("/contacts/{contactId}", status_code=204, summary="Usuwa kontakt")
async def delete_contact(contactId: int, user: User = Depends(ADMIN), db: Session = Depends(get_db)):
    c = db.get(Contact, contactId)
    if c is None:
        raise ApiError(404, "CONTACT_NOT_FOUND", "Kontakt nie istnieje.")
    name = c.name
    db.delete(c)
    history.log(db, d.EV_KONFIGURACJA, f"Usunięto kontakt służby „{name}”", user=user)
    db.commit()


# ---------------------------------------------------------------- kanały

class ChannelIn(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    type: Literal["SMS", "EMAIL", "TELEFON"]
    priority: int = Field(ge=1, le=99)
    active: bool = True


class ChannelPut(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=100)
    priority: Optional[int] = Field(default=None, ge=1, le=99)
    active: Optional[bool] = None


@router.get("/channels", summary="Kanały powiadomień z priorytetami")
async def list_channels(_u: User = Depends(security.require(*STAFF)), db: Session = Depends(get_db)):
    return [notifications.channel_dto(c) for c in db.query(Channel).order_by(Channel.priority, Channel.id).all()]


@router.post("/channels", status_code=201, summary="Dodaje kanał")
async def add_channel(body: ChannelIn, user: User = Depends(ADMIN), db: Session = Depends(get_db)):
    ch = Channel(name=body.name, type=body.type, priority=body.priority, active=body.active)
    db.add(ch)
    db.flush()
    history.log(db, d.EV_KONFIGURACJA, f"Dodano kanał powiadomień „{ch.name}” (priorytet {ch.priority})", user=user)
    db.commit()
    return notifications.channel_dto(ch)


@router.put("/channels/{channelId}", summary="Zmienia priorytet lub aktywność kanału")
async def put_channel(channelId: int, body: ChannelPut, user: User = Depends(ADMIN), db: Session = Depends(get_db)):
    ch = db.get(Channel, channelId)
    if ch is None:
        raise ApiError(404, "CHANNEL_NOT_FOUND", "Kanał nie istnieje.")
    if body.name is not None:
        ch.name = body.name
    if body.priority is not None:
        ch.priority = body.priority
    if body.active is not None:
        ch.active = body.active
    history.log(db, d.EV_KONFIGURACJA, f"Zmieniono kanał „{ch.name}”: priorytet {ch.priority}, "
                                       f"{'aktywny' if ch.active else 'wyłączony'}", user=user)
    db.commit()
    return notifications.channel_dto(ch)


@router.delete("/channels/{channelId}", status_code=204, summary="Usuwa kanał wraz z adresami w tym kanale")
async def delete_channel(channelId: int, user: User = Depends(ADMIN), db: Session = Depends(get_db)):
    ch = db.get(Channel, channelId)
    if ch is None:
        raise ApiError(404, "CHANNEL_NOT_FOUND", "Kanał nie istnieje.")
    db.query(ContactAddress).filter(ContactAddress.channel_id == ch.id).delete()
    name = ch.name
    db.delete(ch)
    history.log(db, d.EV_KONFIGURACJA, f"Usunięto kanał powiadomień „{name}”", user=user)
    db.commit()


class ChannelTestIn(BaseModel):
    addressId: int


@router.post("/channels/{channelId}/test", summary="Wysyła wiadomość testową na wskazany adres (US-3)")
async def test_channel(channelId: int, body: ChannelTestIn, user: User = Depends(ADMIN),
                       db: Session = Depends(get_db)):
    addr = db.get(ContactAddress, body.addressId)
    if addr is None or addr.channel_id != channelId:
        raise ApiError(404, "ADDRESS_NOT_FOUND", "Adres kontaktowy nie istnieje w tym kanale.")
    out = notifications.test_address(db, addr, user)
    db.commit()
    return out
