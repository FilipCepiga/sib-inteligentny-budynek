"""Urządzenia: rozmieszczenie na planie, dane techniczne, test łączności, serwis, odczyty (UC-08, UC-12, UC-13)."""
import asyncio
import re
from typing import Literal, Optional

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from .. import clock, security
from .. import domain as d
from ..db import SessionLocal, get_db
from ..errors import ApiError
from ..events import hub
from ..models import Device, Floor, User
from ..services import configuration, control, history, monitoring

router = APIRouter(tags=["Urządzenia"])
STAFF = (d.OPERATOR, d.ADMINISTRATOR)
ADDRESS_RE = re.compile(r"^[^/\s]+(/[^/\s]+){3,}$")
Kind = Literal["TEMPERATURA", "RUCH", "DYM", "OŚWIETLENIE", "OGRZEWANIE"]
Interface = Literal["MODBUS_RTU", "DALI", "WEJŚCIE_CYFROWE"]


def get_device(db: Session, device_id: str) -> Device:
    dev = db.get(Device, device_id)
    if dev is None:
        raise ApiError(404, "DEVICE_NOT_FOUND", "Urządzenie nie istnieje.")
    return dev


def _check_address(db: Session, address: str, exclude: str | None = None) -> str:
    address = address.strip()
    if not ADDRESS_RE.match(address):
        raise ApiError(400, "ADDRESS_INVALID", "Adres musi mieć postać host:port/lokal/pomieszczenie/urządzenie.")
    q = db.query(Device).filter(Device.address == address)
    if exclude:
        q = q.filter(Device.id != exclude)
    if q.first() is not None:
        raise ApiError(409, "ADDRESS_TAKEN", "Adres sieciowy jest już używany przez inne urządzenie.")
    return address


class DeviceIn(BaseModel):
    floorId: int
    kind: Kind
    x: float
    y: float
    id: Optional[str] = Field(default=None, max_length=40)
    address: Optional[str] = Field(default=None, max_length=200)
    interfaceType: Optional[Interface] = None
    readPeriod: Optional[int] = Field(default=None, ge=1, le=3600)
    holdS: Optional[int] = Field(default=None, ge=0, le=3600)
    accuracy: Optional[float] = Field(default=None, ge=0, le=10)
    sensitivity: Optional[int] = Field(default=None, ge=1, le=10)


class DevicePut(BaseModel):
    x: Optional[float] = None
    y: Optional[float] = None
    address: Optional[str] = Field(default=None, max_length=200)
    interfaceType: Optional[Interface] = None
    readPeriod: Optional[int] = Field(default=None, ge=1, le=3600)
    holdS: Optional[int] = Field(default=None, ge=0, le=3600)
    accuracy: Optional[float] = Field(default=None, ge=0, le=10)
    sensitivity: Optional[int] = Field(default=None, ge=1, le=10)


@router.get("/devices", summary="Lista urządzeń")
async def list_devices(roomId: Optional[int] = None, connectionState: Optional[str] = None,
                       floorId: Optional[int] = None, kind: Optional[str] = None,
                       _user: User = Depends(security.require(*STAFF)), db: Session = Depends(get_db)):
    q = db.query(Device)
    if roomId is not None:
        q = q.filter(Device.room_id == roomId)
    if connectionState:
        q = q.filter(Device.connection_state == connectionState)
    if floorId is not None:
        q = q.filter(Device.floor_id == floorId)
    if kind:
        q = q.filter(Device.kind == kind)
    out = []
    for dev in q.order_by(Device.floor_id, Device.room_id, Device.id).all():
        item = monitoring.device_dto(dev)
        item["location"] = dev.room.location if dev.room else "poza pomieszczeniem"
        out.append(item)
    return out


@router.post("/devices", status_code=201, summary="Dodaje urządzenie na planie (UC-08, UC-12)")
async def add_device(body: DeviceIn, user: User = Depends(security.require(d.ADMINISTRATOR)),
                     db: Session = Depends(get_db)):
    floor = db.get(Floor, body.floorId)
    if floor is None:
        raise ApiError(404, "FLOOR_NOT_FOUND", "Kondygnacja nie istnieje.")
    room = configuration.find_room_at(floor, body.x, body.y)
    if room is None:
        raise ApiError(422, "DEVICE_OUTSIDE_ROOM", "Umieść urządzenie wewnątrz obrysu pomieszczenia.")
    dev_id, address = configuration.make_device_identity(db, room, body.kind)
    if body.id:
        if db.get(Device, body.id.strip()) is not None:
            raise ApiError(409, "DEVICE_ID_TAKEN", "Urządzenie o takim identyfikatorze już istnieje.")
        dev_id = body.id.strip()
    if body.address:
        address = _check_address(db, body.address)
    dev = Device(
        id=dev_id, floor_id=floor.id, room_id=room.id, kind=body.kind, address=address,
        interface_type=body.interfaceType or d.INTERFEJS_DOMYSLNY[body.kind],
        x=round(body.x, 2), y=round(body.y, 2), read_period_s=body.readPeriod or d.OKRES_DOMYSLNY[body.kind],
        hold_s=body.holdS if body.holdS is not None else (120 if body.kind == d.RUCH else None),
        accuracy=body.accuracy if body.accuracy is not None else (0.2 if body.kind == d.TEMPERATURA else None),
        sensitivity=body.sensitivity if body.sensitivity is not None else (3 if body.kind == d.CZ_DYM else None),
        active=False,
    )
    db.add(dev)
    configuration.mark_dirty(db)
    history.log(db, d.EV_KONFIGURACJA, f"Dodano urządzenie {dev.id} ({d.KLASA_URZADZENIA[dev.kind]}, "
                                       f"{dev.address}) – szkic", room=room, user=user)
    db.commit()
    return monitoring.device_dto(dev)


@router.get("/devices/{deviceId}", summary="Dane urządzenia")
async def read_device(deviceId: str, _user: User = Depends(security.require(*STAFF)), db: Session = Depends(get_db)):
    dev = get_device(db, deviceId)
    return {**monitoring.device_dto(dev), "location": dev.room.location if dev.room else None}


@router.put("/devices/{deviceId}", summary="Zmiana urządzenia (położenie, adres, parametry)")
async def put_device(deviceId: str, body: DevicePut, user: User = Depends(security.require(d.ADMINISTRATOR)),
                     db: Session = Depends(get_db)):
    dev = get_device(db, deviceId)
    sent = body.model_fields_set
    republish = False
    if ("x" in sent or "y" in sent) and body.x is not None and body.y is not None:
        floor = db.get(Floor, dev.floor_id)
        room = configuration.find_room_at(floor, body.x, body.y)
        if room is None:
            raise ApiError(422, "DEVICE_OUTSIDE_ROOM", "Umieść urządzenie wewnątrz obrysu pomieszczenia.")
        dev.x, dev.y, dev.room_id = round(body.x, 2), round(body.y, 2), room.id
        republish = True
    if "address" in sent and body.address:
        dev.address = _check_address(db, body.address, exclude=dev.id)
        republish = True
    if "interfaceType" in sent and body.interfaceType:
        dev.interface_type = body.interfaceType
    if "readPeriod" in sent and body.readPeriod:
        dev.read_period_s = body.readPeriod
        republish = True
    for f, attr in (("holdS", "hold_s"), ("accuracy", "accuracy"), ("sensitivity", "sensitivity")):
        if f in sent:
            setattr(dev, attr, getattr(body, f))
    db.flush()
    history.log(db, d.EV_KONFIGURACJA, f"Zmieniono urządzenie {dev.id}", room=dev.room, user=user)
    db.commit()
    if republish and dev.active:
        configuration.publish_device_config(db)
    hub.emit("room.changed", {"roomId": dev.room_id, "deviceId": dev.id}, room_id=dev.room_id)
    return monitoring.device_dto(dev)


@router.delete("/devices/{deviceId}", status_code=204, summary="Usunięcie urządzenia")
async def delete_device(deviceId: str, user: User = Depends(security.require(d.ADMINISTRATOR)),
                        db: Session = Depends(get_db)):
    dev = get_device(db, deviceId)
    was_active, room = dev.active, dev.room
    history.log(db, d.EV_KONFIGURACJA, f"Usunięto urządzenie {dev.id} ({dev.address})", room=room, user=user)
    db.delete(dev)
    db.commit()
    if was_active:
        configuration.publish_device_config(db)


@router.post("/devices/{deviceId}/test", summary="Test łączności urządzenia przez bramę")
async def test_device(deviceId: str, user: User = Depends(security.require(d.ADMINISTRATOR)),
                      db: Session = Depends(get_db)):
    dev = get_device(db, deviceId)
    if not dev.active:
        raise ApiError(409, "DEVICE_NOT_ACTIVE",
                       "Urządzenie jest w szkicu konfiguracji – aktywuj konfigurację, aby brama je obsługiwała.")
    started = clock.now()
    control.request_reading(dev)
    db.commit()
    ok = False
    for _ in range(40):  # do 6 s
        await asyncio.sleep(0.15)
        with SessionLocal() as s:
            fresh = s.get(Device, deviceId)
            if fresh.last_contact is not None and fresh.last_contact >= started:
                ok = True
                break
    db.expire_all()
    dev = get_device(db, deviceId)
    if not ok and dev.connection_state in (d.NIESPRAWDZONE, d.AKTYWNE):
        dev.connection_state = d.NIEDOSTEPNE
        history.log(db, d.EV_LACZNOSC, f"Test łączności {dev.id}: brak odpowiedzi", room=dev.room, user=user)
    else:
        history.log(db, d.EV_KONFIGURACJA, f"Test łączności {dev.id}: {'odpowiedź poprawna' if ok else 'brak odpowiedzi'}",
                    room=dev.room, user=user)
    db.commit()
    hub.emit("room.changed", {"roomId": dev.room_id, "deviceId": dev.id}, room_id=dev.room_id)
    return {"deviceId": dev.id, "result": "AKTYWNE" if ok else "BRAK_ODPOWIEDZI",
            "connectionState": dev.connection_state, "lastContact": clock.iso(dev.last_contact),
            "testedAt": clock.iso(started)}


class ServiceIn(BaseModel):
    inService: bool


@router.put("/devices/{deviceId}/service", summary="Włącza lub wyłącza stan W_SERWISIE")
async def set_service(deviceId: str, body: ServiceIn, user: User = Depends(security.require(d.ADMINISTRATOR)),
                      db: Session = Depends(get_db)):
    dev = get_device(db, deviceId)
    if body.inService:
        dev.connection_state = d.W_SERWISIE
        desc = f"Urządzenie {dev.id} przełączone w stan W_SERWISIE (wyłączone z automatyki i alarmów)"
    else:
        dev.connection_state = d.NIESPRAWDZONE
        desc = f"Urządzenie {dev.id} przywrócone z serwisu – oczekuje na test łączności"
    history.log(db, d.EV_KONFIGURACJA, desc, room=dev.room, user=user)
    db.commit()
    if not body.inService and dev.active:
        control.request_reading(dev)
    hub.emit("device.connection", {"deviceId": dev.id, "roomId": dev.room_id,
                                   "connectionState": dev.connection_state}, room_id=dev.room_id)
    return monitoring.device_dto(dev)


@router.get("/devices/{deviceId}/readings", summary="Odczyty urządzenia z zadanego okresu")
async def readings(deviceId: str, from_: Optional[str] = Query(default=None, alias="from"),
                   to: Optional[str] = None, user: User = Depends(security.current_user),
                   db: Session = Depends(get_db)):
    dev = get_device(db, deviceId)
    if dev.room is not None:
        security.check_room_access(user, dev.room)
    elif user.role == d.NAJEMCA:
        raise ApiError(403, "FORBIDDEN_UNIT", "Urządzenie nie należy do Twojego lokalu.")
    try:
        since = clock.parse(from_) if from_ else monitoring.default_since()
        until = clock.parse(to) if to else None
    except ValueError:
        raise ApiError(400, "VALIDATION_ERROR", "Niepoprawny format daty (ISO 8601).")
    rows = monitoring.latest_readings(db, dev.id, since, until)
    return {"deviceId": dev.id, "kind": dev.kind, "unit": d.JEDNOSTKA.get(dev.kind),
            "readings": [{"time": clock.iso(r.time), "value": r.value} for r in rows]}
