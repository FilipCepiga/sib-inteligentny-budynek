"""Historia zdarzeń (UC-06) oraz archiwizacja i usuwanie danych historycznych (UC-16)."""
import json
import re
from datetime import datetime, time
from typing import Optional

from fastapi import APIRouter, Depends, Query
from fastapi.responses import FileResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session

from .. import clock, config, security
from .. import domain as d
from ..db import get_db
from ..errors import ApiError
from ..models import Alarm, Command, HistoryEvent, Reading, User
from ..services import alarms, history, notifications

router = APIRouter(tags=["Historia zdarzeń"])
STAFF = (d.OPERATOR, d.ADMINISTRATOR)
ARCHIVE_DIR = config.DATA_DIR / "archive"


def _parse(value: str | None, end: bool = False) -> datetime | None:
    if not value:
        return None
    try:
        if len(value) == 10:  # sama data
            day = datetime.fromisoformat(value).date()
            return datetime.combine(day, time.max if end else time.min, tzinfo=clock.tz())
        return clock.parse(value)
    except ValueError:
        raise ApiError(400, "VALIDATION_ERROR", "Niepoprawny format daty (ISO 8601).")


@router.get("/events", summary="Historia zdarzeń z filtrowaniem")
async def list_events(from_: Optional[str] = Query(default=None, alias="from"), to: Optional[str] = None,
                      type: Optional[str] = None, roomId: Optional[int] = None, alarmId: Optional[str] = None,
                      q: Optional[str] = None, limit: int = 100, offset: int = 0,
                      _u: User = Depends(security.require(*STAFF)), db: Session = Depends(get_db)):
    query = db.query(HistoryEvent)
    if (since := _parse(from_)) is not None:
        query = query.filter(HistoryEvent.time >= since)
    if (until := _parse(to, end=True)) is not None:
        query = query.filter(HistoryEvent.time <= until)
    if type:
        query = query.filter(HistoryEvent.type == type)
    if roomId is not None:
        query = query.filter(HistoryEvent.room_id == roomId)
    if alarmId:
        query = query.filter(HistoryEvent.alarm_id == alarmId)
    if q:
        like = f"%{q.strip()}%"
        query = query.filter(HistoryEvent.description.ilike(like) | HistoryEvent.location.ilike(like)
                             | HistoryEvent.user_login.ilike(like))
    total = query.count()
    limit = max(1, min(limit, 500))
    rows = query.order_by(HistoryEvent.time.desc(), HistoryEvent.id.desc()).offset(max(0, offset)).limit(limit).all()
    return {"total": total, "offset": offset, "limit": limit, "items": [history.event_dto(e) for e in rows]}


class ArchiveIn(BaseModel):
    before: str


@router.post("/events/archive", summary="Archiwizuje i usuwa wpisy oraz odczyty starsze niż podana data (UC-16)")
async def archive(body: ArchiveIn, user: User = Depends(security.require(d.ADMINISTRATOR)),
                  db: Session = Depends(get_db)):
    before = _parse(body.before)
    if before is None or before > clock.now():
        raise ApiError(400, "VALIDATION_ERROR", "Data graniczna musi być w przeszłości.")
    readings = db.query(Reading).filter(Reading.time < before).all()
    commands = db.query(Command).filter(Command.time < before).all()
    closed = db.query(Alarm).filter(Alarm.state == d.ZAMKNIETY, Alarm.closed_at < before).all()
    events = db.query(HistoryEvent).filter(HistoryEvent.time < before).all()
    dump = {
        "archivedAt": clock.iso(clock.now()), "before": clock.iso(before), "archivedBy": user.login,
        "readings": [{"deviceId": r.device_id, "time": clock.iso(r.time), "value": r.value, "unit": r.unit}
                     for r in readings],
        "commands": [{"commandId": c.id, "deviceId": c.device_id, "time": clock.iso(c.time), "action": c.action,
                      "value": c.value, "source": c.source, "confirmed": c.confirmed, "result": c.result}
                     for c in commands],
        "alarms": [{**alarms.alarm_dto(a), "notifications": [notifications.notification_dto(n)
                                                              for n in a.notifications]} for a in closed],
        "events": [history.event_dto(e) for e in events],
    }
    ARCHIVE_DIR.mkdir(parents=True, exist_ok=True)
    name = f"archiwum-{clock.now():%Y%m%d-%H%M%S}.json"
    (ARCHIVE_DIR / name).write_text(json.dumps(dump, ensure_ascii=False, indent=1), encoding="utf-8")
    counts = {"readings": len(readings), "commands": len(commands), "alarms": len(closed), "events": len(events)}
    for obj in readings + commands + closed + events:
        db.delete(obj)
    db.flush()
    history.log(db, d.EV_KONFIGURACJA,
                f"Archiwizacja danych sprzed {before:%d.%m.%Y %H:%M} do pliku {name}: odczyty {counts['readings']}, "
                f"polecenia {counts['commands']}, alarmy {counts['alarms']}, wpisy historii {counts['events']}",
                user=user)
    db.commit()
    return {"file": name, "downloadUrl": f"/api/v1/events/archive/{name}", "counts": counts}


@router.get("/events/archive", summary="Lista plików archiwum")
async def list_archives(_u: User = Depends(security.require(d.ADMINISTRATOR))):
    if not ARCHIVE_DIR.exists():
        return []
    files = sorted(ARCHIVE_DIR.glob("archiwum-*.json"), reverse=True)
    return [{"file": f.name, "size": f.stat().st_size, "downloadUrl": f"/api/v1/events/archive/{f.name}"}
            for f in files]


@router.get("/events/archive/{name}", summary="Pobranie pliku archiwum")
async def download_archive(name: str, _u: User = Depends(security.require(d.ADMINISTRATOR))):
    if not re.fullmatch(r"archiwum-\d{8}-\d{6}\.json", name) or not (ARCHIVE_DIR / name).exists():
        raise ApiError(404, "ARCHIVE_NOT_FOUND", "Plik archiwum nie istnieje.")
    return FileResponse(ARCHIVE_DIR / name, media_type="application/json", filename=name)
