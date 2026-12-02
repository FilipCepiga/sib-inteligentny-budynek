"""Alarmy: lista, szczegóły, potwierdzenie, powiadomienie służb, zamknięcie (UC-01, UC-03, UC-04, UC-05)."""
from typing import Optional

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from .. import clock, security
from .. import domain as d
from ..db import get_db
from ..errors import ApiError
from ..models import Alarm, Notification, User
from ..services import alarms, notifications

router = APIRouter(tags=["Alarmy"])
STAFF = (d.OPERATOR, d.ADMINISTRATOR)
TYPE_ORDER = {d.DYM: 0, d.RUCH_POZA_GODZINAMI: 1, d.UTRATA_LACZNOSCI: 2}


def get_alarm(db: Session, alarm_id: str) -> Alarm:
    a = db.get(Alarm, alarm_id)
    if a is None:
        raise ApiError(404, "ALARM_NOT_FOUND", "Alarm o podanym identyfikatorze nie istnieje.")
    return a


@router.get("/alarms", summary="Lista alarmów (domyślnie aktywnych)")
async def list_alarms(state: Optional[str] = None, type: Optional[str] = None, floorId: Optional[int] = None,
                      limit: int = 200, _user: User = Depends(security.require(*STAFF)),
                      db: Session = Depends(get_db)):
    q = db.query(Alarm)
    q = q.filter(Alarm.state == state) if state else q.filter(Alarm.state.in_(alarms.ACTIVE))
    if type:
        q = q.filter(Alarm.type == type)
    items = q.order_by(Alarm.detected_at.desc()).limit(max(1, min(limit, 1000))).all()
    if floorId is not None:
        items = [a for a in items if a.room is not None and a.room.floor_id == floorId]
    now = clock.now()
    if not state:  # US-2: alarmy DYM zawsze przed innymi rodzajami
        items.sort(key=lambda a: (TYPE_ORDER.get(a.type, 9), -a.detected_at.timestamp()))
    return [alarms.alarm_dto(a, now) for a in items]


@router.get("/alarms/{alarmId}", summary="Szczegóły alarmu z historią obsługi")
async def read_alarm(alarmId: str, _user: User = Depends(security.require(*STAFF)), db: Session = Depends(get_db)):
    a = get_alarm(db, alarmId)
    return {**alarms.alarm_dto(a), "history": alarms.alarm_history(db, a),
            "notifications": [notifications.notification_dto(n) for n in a.notifications]}


class ConfirmIn(BaseModel):
    comment: Optional[str] = Field(default=None, max_length=500)


@router.post("/alarms/{alarmId}/confirm", summary="Potwierdza alarm (4.5.4)")
async def confirm(alarmId: str, body: ConfirmIn | None = None, user: User = Depends(security.require(d.OPERATOR)),
                  db: Session = Depends(get_db)):
    a = get_alarm(db, alarmId)
    out = alarms.confirm(db, a, user, body.comment if body else None)
    db.commit()
    return out


@router.get("/alarms/{alarmId}/recipients",
            summary="Kontakty z reguły powiadamiania z adresem w kanale o najwyższym priorytecie")
async def recipients(alarmId: str, _user: User = Depends(security.require(*STAFF)), db: Session = Depends(get_db)):
    a = get_alarm(db, alarmId)
    return {"alarmId": a.id, "recipients": notifications.recipients(db, a),
            "previewText": notifications.build_text(db, a, None)}


class NotifyIn(BaseModel):
    contactIds: list[int] = Field(default_factory=list)
    note: Optional[str] = Field(default=None, max_length=300)


@router.post("/alarms/{alarmId}/notifications", status_code=201, summary="Powiadamia służby (4.5.5)")
async def notify(alarmId: str, body: NotifyIn, response: Response,
                 user: User = Depends(security.require(d.OPERATOR)), db: Session = Depends(get_db)):
    a = get_alarm(db, alarmId)
    if not body.contactIds:
        raise ApiError(400, "NO_CONTACT_SELECTED", "Wybierz co najmniej jeden kontakt.")
    if a.state == d.ZGLOSZONY:
        raise ApiError(409, "ALARM_NOT_CONFIRMED", "Alarm jest w stanie ZGŁOSZONY – należy go najpierw potwierdzić.")
    if a.state in (d.PRZEKAZANY, d.ZAMKNIETY):
        raise ApiError(409, "ALARM_ALREADY_NOTIFIED", "Alarm został już przekazany służbom lub jest zamknięty.",
                       {"state": a.state})
    allowed = {r["contactId"] for r in notifications.recipients(db, a) if r["available"]}
    bad = [cid for cid in body.contactIds if cid not in allowed]
    if bad:
        raise ApiError(422, "CONTACT_NOT_IN_RULE",
                       "Kontakt spoza reguły powiadamiania dla rodzaju alarmu albo bez adresu w aktywnym kanale.",
                       {"contactIds": bad})
    result = notifications.notify(db, a, list(dict.fromkeys(body.contactIds)), body.note, automatic=False, user=user)
    db.commit()
    response.headers["Location"] = f"/api/v1/alarms/{a.id}/notifications"
    dtos = [notifications.notification_dto(n) for n in result]
    return {"alarmId": a.id, "state": a.state, "notifications": dtos,
            "summary": {"delivered": sum(1 for n in result if n.delivered),
                        "failed": sum(1 for n in result if not n.delivered)}}


@router.get("/alarms/{alarmId}/notifications", summary="Lista powiadomień wysłanych dla alarmu ze statusem")
async def list_notifications(alarmId: str, _user: User = Depends(security.require(*STAFF)),
                             db: Session = Depends(get_db)):
    a = get_alarm(db, alarmId)
    return [notifications.notification_dto(n) for n in
            db.query(Notification).filter(Notification.alarm_id == a.id).order_by(Notification.id).all()]


class CloseIn(BaseModel):
    description: str = Field(default="", max_length=2000)


@router.post("/alarms/{alarmId}/close", summary="Zamyka alarm z opisem zdarzenia (UC-05)")
async def close(alarmId: str, body: CloseIn, user: User = Depends(security.require(d.OPERATOR)),
                db: Session = Depends(get_db)):
    a = get_alarm(db, alarmId)
    out = alarms.close(db, a, user, body.description)
    db.commit()
    return out
