"""Komponent „Historia zdarzeń” – zapis niezmiennych wpisów ZdarzenieHistorii."""
from sqlalchemy.orm import Session

from .. import clock
from ..events import hub
from ..models import HistoryEvent, Room, User


def log(db: Session, type_: str, description: str, *, room: Room | None = None,
        alarm_id: str | None = None, user: User | None = None, location: str | None = None) -> HistoryEvent:
    ev = HistoryEvent(
        time=clock.now(), type=type_, description=description,
        location=location if location is not None else (room.location if room else ""),
        room_id=room.id if room else None, alarm_id=alarm_id,
        user_id=user.id if user else None, user_login=user.login if user else None,
    )
    db.add(ev)
    db.flush()
    hub.emit("history.new", {"eventId": ev.id, "type": type_}, room_id=None if room is None else room.id)
    return ev


def event_dto(ev: HistoryEvent) -> dict:
    return {
        "eventId": ev.id, "time": clock.iso(ev.time), "type": ev.type, "description": ev.description,
        "location": ev.location, "roomId": ev.room_id, "alarmId": ev.alarm_id,
        "user": ev.user_login, "automatic": ev.user_id is None,
    }
