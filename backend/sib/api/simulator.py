"""Symulator (narzędzie demonstracyjne, poza zakresem systemu z rozdz. 1).

Wywołuje zdarzenia w symulowanej bramie urządzeń i w symulowanym systemie
powiadamiania, aby można było pokazać scenariusze przypadków użycia:
dym (UC-15, UC-03, UC-04), ruch poza godzinami, utratę łączności, awarię kanału
(UC-04 6a/6b) oraz pracę poza godzinami (przesunięcie zegara – aktor Czas).
"""
from datetime import timedelta
from typing import Literal, Optional

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from .. import clock, runtime, security
from .. import domain as d
from ..db import get_db
from ..errors import ApiError
from ..events import hub
from ..models import Device, Room, User
from ..services import notifications

router = APIRouter(prefix="/sim", tags=["Symulator (demonstracja)"])
STAFF = security.require(d.OPERATOR, d.ADMINISTRATOR)


def _gateway():
    if runtime.gateway is None:
        raise ApiError(503, "SIMULATOR_DISABLED",
                       "Symulator bramy nie działa w tym wdrożeniu (brama urządzeń działa jako osobny proces).")
    return runtime.gateway


def _room_key(db: Session, room_id: int) -> str:
    room = db.get(Room, room_id)
    if room is None:
        raise ApiError(404, "ROOM_NOT_FOUND", "Pomieszczenie nie istnieje.")
    dev = next((x for x in room.devices if x.active), None)
    if dev is None:
        raise ApiError(409, "ROOM_WITHOUT_DEVICES", "W pomieszczeniu nie ma aktywnych urządzeń.")
    return dev.topic.rsplit("/", 1)[0]


@router.get("/status")
async def status(_u: User = Depends(STAFF)):
    p = notifications.provider
    return {
        "enabled": runtime.gateway is not None, "timeOffsetMin": clock.offset_minutes(),
        "now": clock.iso(clock.now()),
        "provider": {"name": p.name, "downTypes": sorted(getattr(p, "down_types", [])),
                     "failingAddresses": sorted(getattr(p, "failing_addresses", [])),
                     "outbox": list(getattr(p, "outbox", []))[:40]},
        "gateway": runtime.gateway.status() if runtime.gateway else None,
    }


class SmokeIn(BaseModel):
    roomId: int
    on: bool = True


@router.post("/smoke")
async def smoke(body: SmokeIn, _u: User = Depends(STAFF), db: Session = Depends(get_db)):
    _gateway().set_smoke(_room_key(db, body.roomId), body.on)
    return {"ok": True}


class MotionIn(BaseModel):
    roomId: int
    seconds: int = Field(default=120, ge=5, le=3600)


@router.post("/motion")
async def motion(body: MotionIn, _u: User = Depends(STAFF), db: Session = Depends(get_db)):
    _gateway().trigger_motion(_room_key(db, body.roomId), body.seconds)
    return {"ok": True}


class TempIn(BaseModel):
    roomId: int
    value: float = Field(ge=-10, le=50)


@router.post("/temperature")
async def temperature(body: TempIn, _u: User = Depends(STAFF), db: Session = Depends(get_db)):
    _gateway().set_temperature(_room_key(db, body.roomId), body.value)
    return {"ok": True}


class DeviceFaultIn(BaseModel):
    deviceId: str
    offline: bool


@router.post("/device")
async def device_fault(body: DeviceFaultIn, _u: User = Depends(STAFF), db: Session = Depends(get_db)):
    gw = _gateway()
    if db.get(Device, body.deviceId) is None or body.deviceId not in gw.devices:
        raise ApiError(404, "DEVICE_NOT_FOUND", "Urządzenie nie jest obsługiwane przez bramę.")
    gw.set_offline(body.deviceId, body.offline)
    return {"ok": True}


class TimeIn(BaseModel):
    offsetMin: Optional[int] = Field(default=None, ge=-7 * 24 * 60, le=7 * 24 * 60)
    setTime: Optional[str] = Field(default=None, pattern=r"^([01]\d|2[0-3]):[0-5]\d$")


@router.post("/time")
async def set_time(body: TimeIn, _u: User = Depends(STAFF), db: Session = Depends(get_db)):
    before = clock.offset_minutes()
    if body.setTime:
        real = clock.now() - timedelta(minutes=clock.offset_minutes())
        h, m = map(int, body.setTime.split(":"))
        target = real.replace(hour=h, minute=m, second=0, microsecond=0)
        if target < real:
            target += timedelta(days=1)
        clock.set_offset(int((target - real).total_seconds() // 60))
    else:
        clock.set_offset(body.offsetMin or 0)
    # Przesunięcie zegara nie jest upływem czasu dla łączności – inaczej wszystkie
    # urządzenia „zestarzałyby się” naraz i powstałyby fałszywe alarmy utraty łączności.
    delta = timedelta(minutes=clock.offset_minutes() - before)
    if delta:
        for dev in db.query(Device).filter(Device.last_contact.is_not(None)).all():
            dev.last_contact = dev.last_contact + delta
        db.commit()
    hub.emit("clock.changed", {"now": clock.iso(clock.now()), "offsetMin": clock.offset_minutes()})
    return {"now": clock.iso(clock.now()), "offsetMin": clock.offset_minutes()}


class ChannelFaultIn(BaseModel):
    type: Literal["SMS", "EMAIL", "TELEFON"]
    down: bool


@router.post("/channel")
async def channel_fault(body: ChannelFaultIn, _u: User = Depends(STAFF)):
    p = notifications.provider
    if not hasattr(p, "down_types"):
        raise ApiError(503, "SIMULATOR_DISABLED", "Używany jest rzeczywisty system powiadamiania.")
    (p.down_types.add if body.down else p.down_types.discard)(body.type)
    return {"downTypes": sorted(p.down_types)}


class AddressFaultIn(BaseModel):
    address: str
    failing: bool


@router.post("/address")
async def address_fault(body: AddressFaultIn, _u: User = Depends(STAFF)):
    p = notifications.provider
    if not hasattr(p, "failing_addresses"):
        raise ApiError(503, "SIMULATOR_DISABLED", "Używany jest rzeczywisty system powiadamiania.")
    (p.failing_addresses.add if body.failing else p.failing_addresses.discard)(body.address.strip())
    return {"failingAddresses": sorted(p.failing_addresses)}
