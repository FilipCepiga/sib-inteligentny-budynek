"""Struktura budynku, pomieszczenia, sterowanie i aktywacja konfiguracji (UC-01, UC-02, UC-07, UC-09, UC-11)."""
import secrets
from typing import Literal, Optional

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.orm import Session

from .. import clock, config, security
from .. import domain as d
from ..db import get_db
from ..errors import ApiError
from ..events import hub
from ..models import Device, Floor, Room, Schedule, SettingProfile, Unit, User
from ..services import configuration, control, history, monitoring

router = APIRouter(tags=["Budynek i pomieszczenia"])
STAFF = (d.OPERATOR, d.ADMINISTRATOR)


# ---------------------------------------------------------------- pomocnicze

def get_floor(db: Session, floor_id: int) -> Floor:
    f = db.get(Floor, floor_id)
    if f is None:
        raise ApiError(404, "FLOOR_NOT_FOUND", "Kondygnacja nie istnieje.")
    return f


def get_room(db: Session, room_id: int, user: User | None = None) -> Room:
    r = db.get(Room, room_id)
    if r is None or (not r.active and (user is None or user.role != d.ADMINISTRATOR)):
        raise ApiError(404, "ROOM_NOT_FOUND", "Pomieszczenie nie istnieje lub nie należy do aktywnej konfiguracji.")
    if user is not None:
        security.check_room_access(user, r)
    return r


def floor_dto(db: Session, f: Floor, include_draft: bool) -> dict:
    by_room = monitoring.active_alarms_by_room(db)
    rooms = [monitoring.room_summary(r, by_room.get(r.id, [])) for r in f.rooms if include_draft or r.active]
    devs = db.query(Device).filter(Device.floor_id == f.id).order_by(Device.id).all()
    return {
        "floorId": f.id, "number": f.number, "name": f.name, "active": f.active,
        "plan": {"width": f.plan_width, "height": f.plan_height,
                 "imageUrl": f"/api/v1/floors/{f.id}/plan/image?v={f.plan_image}" if f.plan_image else None},
        "rooms": rooms,
        "devices": [monitoring.device_dto(x) for x in devs if include_draft or x.active],
    }


def reassign_devices(db: Session, floor: Floor) -> None:
    for dev in db.query(Device).filter(Device.floor_id == floor.id).all():
        room = configuration.find_room_at(floor, dev.x, dev.y)
        dev.room_id = room.id if room else None


def _check_polygon(poly: list[list[float]]) -> list[list[float]]:
    if len(poly) < 3:
        raise ApiError(400, "VALIDATION_ERROR", "Obrys musi mieć co najmniej 3 wierzchołki.")
    return [[round(float(p[0]), 2), round(float(p[1]), 2)] for p in poly]


# ---------------------------------------------------------------- budynek

class BuildingIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    address: str = Field(default="", max_length=300)
    timezone: str = Field(default="Europe/Warsaw", max_length=64)


@router.get("/building", summary="Dane budynku i lista kondygnacji")
async def get_building(user: User = Depends(security.current_user), db: Session = Depends(get_db)):
    b = configuration.building(db)
    by_room = monitoring.active_alarms_by_room(db)
    admin = user.role == d.ADMINISTRATOR
    floors = []
    for f in b.floors:
        if not (admin or f.active):
            continue
        floors.append({"floorId": f.id, "number": f.number, "name": f.name, "active": f.active,
                       "alarmCount": sum(len(by_room.get(r.id, [])) for r in f.rooms),
                       "roomCount": sum(1 for r in f.rooms if admin or r.active)})
    return {"buildingId": b.id, "name": b.name, "address": b.address, "timezone": b.timezone,
            "floors": floors, "configDirty": b.config_dirty,
            "configActivatedAt": clock.iso(b.config_activated_at), "serverTime": clock.iso(clock.now()),
            "timeOffsetMin": clock.offset_minutes()}


@router.put("/building", summary="Zmiana danych budynku")
async def put_building(body: BuildingIn, user: User = Depends(security.require(d.ADMINISTRATOR)),
                       db: Session = Depends(get_db)):
    b = configuration.building(db)
    b.name, b.address, b.timezone = body.name, body.address, body.timezone
    clock.set_timezone(body.timezone)
    history.log(db, d.EV_KONFIGURACJA, f"Zmieniono dane budynku: {b.name}", user=user)
    db.commit()
    return await get_building(user, db)


# ---------------------------------------------------------------- kondygnacje

class FloorIn(BaseModel):
    number: int = Field(ge=-5, le=200)
    name: str = Field(min_length=1, max_length=100)
    width: float = Field(default=40, gt=1, le=1000)
    height: float = Field(default=20, gt=1, le=1000)


class FloorPut(BaseModel):
    number: Optional[int] = Field(default=None, ge=-5, le=200)
    name: Optional[str] = Field(default=None, min_length=1, max_length=100)
    width: Optional[float] = Field(default=None, gt=1, le=1000)
    height: Optional[float] = Field(default=None, gt=1, le=1000)


@router.post("/floors", status_code=201, summary="Dodaje kondygnację")
async def add_floor(body: FloorIn, user: User = Depends(security.require(d.ADMINISTRATOR)),
                    db: Session = Depends(get_db)):
    b = configuration.building(db)
    if any(f.number == body.number for f in b.floors):
        raise ApiError(409, "FLOOR_NUMBER_TAKEN", f"Kondygnacja o numerze {body.number} już istnieje.")
    f = Floor(building_id=b.id, number=body.number, name=body.name, plan_width=body.width,
              plan_height=body.height, active=False)
    db.add(f)
    db.flush()
    b.config_dirty = True
    history.log(db, d.EV_KONFIGURACJA, f"Dodano kondygnację {f.name} (szkic)", user=user)
    db.commit()
    return floor_dto(db, f, True)


@router.get("/floors/{floorId}", summary="Kondygnacja z rzutem i obrysami pomieszczeń")
async def read_floor(floorId: int, draft: bool = False, user: User = Depends(security.require(*STAFF)),
                     db: Session = Depends(get_db)):
    f = get_floor(db, floorId)
    include_draft = draft and user.role == d.ADMINISTRATOR
    if not f.active and not include_draft:
        raise ApiError(404, "FLOOR_NOT_FOUND", "Kondygnacja nie należy do aktywnej konfiguracji.")
    return floor_dto(db, f, include_draft)


@router.put("/floors/{floorId}", summary="Zmiana kondygnacji")
async def put_floor(floorId: int, body: FloorPut, user: User = Depends(security.require(d.ADMINISTRATOR)),
                    db: Session = Depends(get_db)):
    f = get_floor(db, floorId)
    if body.number is not None and body.number != f.number:
        if db.query(Floor).filter(Floor.number == body.number, Floor.id != f.id).first():
            raise ApiError(409, "FLOOR_NUMBER_TAKEN", f"Kondygnacja o numerze {body.number} już istnieje.")
        f.number = body.number
    if body.name is not None:
        f.name = body.name
    if body.width is not None:
        f.plan_width = body.width
    if body.height is not None:
        f.plan_height = body.height
    configuration.mark_dirty(db)
    history.log(db, d.EV_KONFIGURACJA, f"Zmieniono kondygnację {f.name}", user=user)
    db.commit()
    return floor_dto(db, f, True)


@router.delete("/floors/{floorId}", status_code=204, summary="Usunięcie kondygnacji")
async def delete_floor(floorId: int, user: User = Depends(security.require(d.ADMINISTRATOR)),
                       db: Session = Depends(get_db)):
    f = get_floor(db, floorId)
    devs = db.query(Device.id).filter(Device.floor_id == f.id).all()
    if devs:
        raise ApiError(409, "FLOOR_HAS_DEVICES", "Na kondygnacji są urządzenia – najpierw je usuń (UC-08).",
                       {"deviceIds": [x[0] for x in devs]})
    name = f.name
    db.delete(f)
    configuration.mark_dirty(db)
    history.log(db, d.EV_KONFIGURACJA, f"Usunięto kondygnację {name}", user=user)
    db.commit()


@router.put("/floors/{floorId}/plan", summary="Wczytuje plik rzutu albo tworzy pusty rzut o podanych wymiarach")
async def put_plan(floorId: int, request: Request, user: User = Depends(security.require(d.ADMINISTRATOR)),
                   db: Session = Depends(get_db)):
    f = get_floor(db, floorId)
    ctype = request.headers.get("content-type", "")
    if ctype.startswith("multipart/form-data"):
        form = await request.form()
        upload = form.get("file")
        if upload is None or not hasattr(upload, "filename"):
            raise ApiError(400, "VALIDATION_ERROR", "Brak pliku rzutu.")
        ext = "." + (upload.filename or "").rsplit(".", 1)[-1].lower() if "." in (upload.filename or "") else ""
        data = await upload.read()
        if ext not in config.PLAN_FORMATS or len(data) > config.PLAN_MAX_BYTES:
            raise ApiError(415 if ext not in config.PLAN_FORMATS else 413, "PLAN_FORMAT_UNSUPPORTED",
                           "Nieobsługiwany format lub zbyt duży plik. Obsługiwane formaty: PNG, JPG, SVG; "
                           f"maksymalny rozmiar: {config.PLAN_MAX_BYTES // (1024 * 1024)} MB.",
                           {"formats": ["PNG", "JPG", "SVG"], "maxBytes": config.PLAN_MAX_BYTES})
        plans = config.DATA_DIR / "plans"
        plans.mkdir(parents=True, exist_ok=True)
        name = f"floor-{f.id}-{secrets.token_hex(4)}{ext}"
        (plans / name).write_bytes(data)
        f.plan_image = name
        for key, attr in (("width", "plan_width"), ("height", "plan_height")):
            if form.get(key):
                try:
                    setattr(f, attr, max(1.0, float(form.get(key))))
                except ValueError:
                    pass
        desc = f"Wczytano rzut kondygnacji {f.name} ({upload.filename})"
    else:
        body = await request.json()
        try:
            f.plan_width = max(1.0, float(body.get("width", f.plan_width)))
            f.plan_height = max(1.0, float(body.get("height", f.plan_height)))
        except (TypeError, ValueError):
            raise ApiError(400, "VALIDATION_ERROR", "Niepoprawne wymiary rzutu.")
        if body.get("clearImage"):
            f.plan_image = None
        desc = f"Narysowano rzut kondygnacji {f.name} ({f.plan_width:g} × {f.plan_height:g} m)"
    configuration.mark_dirty(db)
    history.log(db, d.EV_KONFIGURACJA, desc, user=user)
    db.commit()
    return floor_dto(db, f, True)


@router.get("/floors/{floorId}/plan/image", include_in_schema=False)
async def plan_image(floorId: int, _user: User = Depends(security.require(*STAFF)), db: Session = Depends(get_db)):
    f = get_floor(db, floorId)
    if not f.plan_image:
        raise ApiError(404, "PLAN_NOT_FOUND", "Kondygnacja nie ma wczytanego rzutu.")
    path = config.DATA_DIR / "plans" / f.plan_image
    if not path.exists():
        raise ApiError(404, "PLAN_NOT_FOUND", "Plik rzutu nie istnieje.")
    ext = path.suffix.lower()
    return FileResponse(path, media_type=config.PLAN_FORMATS.get(ext, "application/octet-stream"))


# ---------------------------------------------------------------- lokale

class UnitIn(BaseModel):
    number: str = Field(min_length=1, max_length=20)
    name: str = Field(default="", max_length=200)


def unit_dto(u: Unit) -> dict:
    return {"unitId": u.id, "number": u.number, "name": u.name, "roomCount": len(u.rooms),
            "tenants": [t.login for t in u.tenants]}


@router.get("/units", summary="Lista lokali")
async def list_units(_user: User = Depends(security.require(*STAFF)), db: Session = Depends(get_db)):
    return [unit_dto(u) for u in configuration.building(db).units]


@router.post("/units", status_code=201, summary="Dodaje lokal")
async def add_unit(body: UnitIn, user: User = Depends(security.require(d.ADMINISTRATOR)),
                   db: Session = Depends(get_db)):
    b = configuration.building(db)
    if any(u.number == body.number for u in b.units):
        raise ApiError(409, "UNIT_NUMBER_TAKEN", f"Lokal {body.number} już istnieje.")
    u = Unit(building_id=b.id, number=body.number, name=body.name)
    db.add(u)
    db.flush()
    history.log(db, d.EV_KONFIGURACJA, f"Dodano lokal {u.number} {u.name}", user=user)
    db.commit()
    return unit_dto(u)


@router.put("/units/{unitId}", summary="Zmienia lokal")
async def put_unit(unitId: int, body: UnitIn, user: User = Depends(security.require(d.ADMINISTRATOR)),
                   db: Session = Depends(get_db)):
    u = db.get(Unit, unitId)
    if u is None:
        raise ApiError(404, "UNIT_NOT_FOUND", "Lokal nie istnieje.")
    if db.query(Unit).filter(Unit.number == body.number, Unit.id != u.id).first():
        raise ApiError(409, "UNIT_NUMBER_TAKEN", f"Lokal {body.number} już istnieje.")
    u.number, u.name = body.number, body.name
    history.log(db, d.EV_KONFIGURACJA, f"Zmieniono lokal {u.number} {u.name}", user=user)
    db.commit()
    return unit_dto(u)


@router.delete("/units/{unitId}", status_code=204, summary="Usuwa lokal (pomieszczenia stają się częścią wspólną)")
async def delete_unit(unitId: int, user: User = Depends(security.require(d.ADMINISTRATOR)),
                      db: Session = Depends(get_db)):
    u = db.get(Unit, unitId)
    if u is None:
        raise ApiError(404, "UNIT_NOT_FOUND", "Lokal nie istnieje.")
    if u.tenants:
        raise ApiError(409, "UNIT_HAS_TENANTS", "Do lokalu są przypisane konta najemców – zmień je najpierw (UC-10).")
    for r in u.rooms:
        r.unit_id = None
    label = f"{u.number} {u.name}"
    db.delete(u)
    configuration.mark_dirty(db)
    history.log(db, d.EV_KONFIGURACJA, f"Usunięto lokal {label}", user=user)
    db.commit()


# ---------------------------------------------------------------- pomieszczenia

class RoomIn(BaseModel):
    number: Optional[str] = Field(default=None, max_length=30)
    name: str = Field(default="", max_length=200)
    unitId: Optional[int] = None
    polygon: list[list[float]]
    defaultProfileId: Optional[int] = None


class RoomPut(BaseModel):
    number: Optional[str] = Field(default=None, min_length=1, max_length=30)
    name: Optional[str] = Field(default=None, max_length=200)
    unitId: Optional[int] = None
    polygon: Optional[list[list[float]]] = None
    defaultProfileId: Optional[int] = None
    workScheduleId: Optional[int] = None
    motionScheduleId: Optional[int] = None
    returnAfterMin: Optional[int] = Field(default=None, ge=0, le=24 * 60)
    returnAtPeriodStart: Optional[bool] = None


def _check_ref(db: Session, model, id_: int | None, code: str, msg: str):
    if id_ is not None and db.get(model, id_) is None:
        raise ApiError(422, code, msg)


@router.post("/floors/{floorId}/rooms", status_code=201, summary="Dodaje pomieszczenie z obrysem na planie")
async def add_room(floorId: int, body: RoomIn, user: User = Depends(security.require(d.ADMINISTRATOR)),
                   db: Session = Depends(get_db)):
    f = get_floor(db, floorId)
    _check_ref(db, Unit, body.unitId, "UNIT_NOT_FOUND", "Wybrany lokal nie istnieje.")
    _check_ref(db, SettingProfile, body.defaultProfileId, "PROFILE_NOT_FOUND", "Profil nastaw nie istnieje.")
    from ..services.schedules import default_profile
    prof_id = body.defaultProfileId or (p.id if (p := default_profile(db)) else None)
    number = (body.number or "").strip() or configuration.next_room_number(f)
    r = Room(floor_id=f.id, unit_id=body.unitId, number=number, name=body.name.strip() or number,
             polygon=_check_polygon(body.polygon), default_profile_id=prof_id, active=False)
    db.add(r)
    db.flush()
    db.refresh(f)
    reassign_devices(db, f)
    configuration.mark_dirty(db)
    history.log(db, d.EV_KONFIGURACJA, f"Dodano pomieszczenie {r.number} na kondygnacji {f.name} (szkic)", user=user)
    db.commit()
    return monitoring.room_summary(r, [])


@router.get("/rooms", summary="Lista pomieszczeń; wyszukiwanie po numerze lub nazwie lokalu")
async def list_rooms(floorId: Optional[int] = None, unitId: Optional[int] = None, q: Optional[str] = None,
                     draft: bool = False, user: User = Depends(security.current_user), db: Session = Depends(get_db)):
    query = db.query(Room)
    if user.role == d.NAJEMCA:
        query = query.filter(Room.unit_id == (user.unit_id or -1))
    elif unitId is not None:
        query = query.filter(Room.unit_id == unitId)
    if floorId is not None:
        query = query.filter(Room.floor_id == floorId)
    if not (draft and user.role == d.ADMINISTRATOR):
        query = query.filter(Room.active.is_(True))
    rooms = query.order_by(Room.floor_id, Room.id).all()
    if q:
        needle = q.strip().lower()
        rooms = [r for r in rooms if needle in " ".join(
            [r.number, r.name, r.unit.number if r.unit else "część wspólna", r.unit.name if r.unit else ""]).lower()]
    by_room = monitoring.active_alarms_by_room(db)
    return [monitoring.room_summary(r, by_room.get(r.id, [])) for r in rooms]


@router.put("/rooms/{roomId}", summary="Zmienia pomieszczenie (obrys, lokal, profil nastaw, zasady powrotu)")
async def put_room(roomId: int, body: RoomPut, user: User = Depends(security.require(d.ADMINISTRATOR)),
                   db: Session = Depends(get_db)):
    r = get_room(db, roomId, user)
    sent = body.model_fields_set
    structural = False
    if "number" in sent and body.number:
        r.number = body.number.strip()
        structural = True
    if "name" in sent and body.name is not None:
        r.name = body.name.strip()
    if "unitId" in sent:
        _check_ref(db, Unit, body.unitId, "UNIT_NOT_FOUND", "Wybrany lokal nie istnieje.")
        r.unit_id = body.unitId
        structural = True
    if "polygon" in sent and body.polygon is not None:
        r.polygon = _check_polygon(body.polygon)
        structural = True
    if "defaultProfileId" in sent:
        _check_ref(db, SettingProfile, body.defaultProfileId, "PROFILE_NOT_FOUND", "Profil nastaw nie istnieje.")
        r.default_profile_id = body.defaultProfileId
    for field, attr in (("workScheduleId", "work_schedule_id"), ("motionScheduleId", "motion_schedule_id")):
        if field in sent:
            _check_ref(db, Schedule, getattr(body, field), "SCHEDULE_NOT_FOUND", "Harmonogram nie istnieje.")
            setattr(r, attr, getattr(body, field))
    if "returnAfterMin" in sent:
        r.return_after_min = body.returnAfterMin or None
    if "returnAtPeriodStart" in sent and body.returnAtPeriodStart is not None:
        r.return_at_period_start = body.returnAtPeriodStart
    db.flush()
    if structural:
        db.refresh(r)
        reassign_devices(db, r.floor)
        configuration.mark_dirty(db)
    history.log(db, d.EV_KONFIGURACJA, f"Zmieniono pomieszczenie {r.number}", room=r, user=user)
    db.commit()
    db.refresh(r)
    hub.emit("room.changed", {"roomId": r.id}, room_id=r.id)
    return monitoring.room_summary(r, monitoring.active_alarms_by_room(db).get(r.id, []))


@router.delete("/rooms/{roomId}", status_code=204, summary="Usuwa pomieszczenie")
async def delete_room(roomId: int, user: User = Depends(security.require(d.ADMINISTRATOR)),
                      db: Session = Depends(get_db)):
    r = get_room(db, roomId, user)
    if r.devices:
        raise ApiError(409, "ROOM_HAS_DEVICES",
                       "W pomieszczeniu są urządzenia – przenieś je lub usuń przed usunięciem pomieszczenia (UC-08).",
                       {"deviceIds": [x.id for x in r.devices]})
    label, floor = r.location, r.floor
    db.delete(r)
    db.flush()
    configuration.mark_dirty(db)
    history.log(db, d.EV_KONFIGURACJA, f"Usunięto pomieszczenie {label}", user=user, location=label)
    db.commit()


@router.get("/rooms/{roomId}/state", summary="Bieżący stan pomieszczenia (4.5.3)")
async def room_state(roomId: int, user: User = Depends(security.current_user), db: Session = Depends(get_db)):
    return monitoring.room_state(db, get_room(db, roomId, user))


# ---------------------------------------------------------------- tryb pracy i sterowanie

class LightingIn(BaseModel):
    on: bool = True
    brightness: Optional[int] = Field(default=None, ge=0, le=100)


class HeatingIn(BaseModel):
    on: bool = True
    setpoint: Optional[float] = Field(default=None, ge=10, le=30)


class ModeIn(BaseModel):
    mode: Literal["AUTOMATYCZNY", "MANUALNY"]
    lighting: Optional[LightingIn] = None
    heating: Optional[HeatingIn] = None


async def _finish(db: Session, room: Room, cmds) -> dict:
    ids = [c.id for c in cmds]
    db.commit()  # przed oczekiwaniem – inne zadania muszą móc zapisywać
    results = await control.wait_confirmations(ids)
    db.expire_all()
    room = db.get(Room, room.id)
    unconfirmed = [c["deviceId"] for c in results if not c["confirmed"]]
    return {"room": monitoring.room_state(db, room), "commands": results, "unconfirmedDevices": unconfirmed,
            "manualUntil": clock.iso(room.manual_until)}


@router.put("/rooms/{roomId}/mode", summary="Zmienia tryb pracy i nastawy trybu manualnego (UC-11)")
async def put_mode(roomId: int, body: ModeIn, user: User = Depends(security.require(d.NAJEMCA, d.OPERATOR)),
                   db: Session = Depends(get_db)):
    room = get_room(db, roomId, user)
    source = d.NAJEMCA if user.role == d.NAJEMCA else d.OPERATOR
    if body.mode == d.MANUALNY:
        cmds = control.set_manual(db, room, user, source,
                                  body.lighting.model_dump() if body.lighting else None,
                                  body.heating.model_dump() if body.heating else None)
    else:
        cmds = control.set_auto(db, room, user)
    hub.emit("room.changed", {"roomId": room.id, "mode": room.mode}, room_id=room.id)
    return await _finish(db, room, cmds)


class CommandIn(BaseModel):
    target: Literal["OŚWIETLENIE", "OGRZEWANIE"]
    action: Literal["WŁĄCZ", "WYŁĄCZ", "USTAW"]
    value: Optional[float] = None
    switchToManual: bool = False

    @field_validator("value")
    @classmethod
    def _range(cls, v):
        if v is not None and not (0 <= v <= 100):
            raise ValueError("wartość poza zakresem 0–100")
        return v


@router.post("/rooms/{roomId}/commands", summary="Wydaje polecenie sterowania oświetleniem lub ogrzewaniem (UC-02)")
async def post_command(roomId: int, body: CommandIn, user: User = Depends(security.require(d.OPERATOR)),
                       db: Session = Depends(get_db)):
    room = get_room(db, roomId, user)
    dev = control.room_device(room, body.target)
    if dev is None:
        raise ApiError(404, "DEVICE_NOT_FOUND", "W pomieszczeniu nie ma takiego sterownika.")
    if body.action == d.USTAW and body.value is None:
        raise ApiError(400, "VALIDATION_ERROR", "Akcja USTAW wymaga wartości.")
    if body.target == d.OGRZEWANIE and body.action == d.USTAW and not (10 <= body.value <= 30):
        raise ApiError(400, "VALIDATION_ERROR", "Temperatura zadana musi mieścić się w zakresie 10–30 °C.")
    if room.mode == d.AUTOMATYCZNY:
        if not body.switchToManual:
            raise ApiError(409, "ROOM_IN_AUTO_MODE",
                           "Pomieszczenie pracuje w trybie automatycznym – sterowanie ręczne przełączy je w tryb "
                           "manualny.", {"mode": room.mode})
        control.set_manual(db, room, user, d.OPERATOR, None, None)
    cmd = control.send_command(db, dev, body.action, body.value, d.OPERATOR, user)
    label = {d.WLACZ: "włącz", d.WYLACZ: "wyłącz", d.USTAW: f"ustaw {body.value:g}" if body.value is not None else ""}
    history.log(db, d.EV_UZYTKOWNIK, f"Sterowanie ręczne: {body.target.lower()} – {label[body.action]}",
                room=room, user=user)
    hub.emit("room.changed", {"roomId": room.id}, room_id=room.id)
    return await _finish(db, room, [cmd])


# ---------------------------------------------------------------- konfiguracja

@router.post("/configuration/validate", summary="Sprawdza spójność konfiguracji")
async def validate(_user: User = Depends(security.require(d.ADMINISTRATOR)), db: Session = Depends(get_db)):
    errors = configuration.validate(db)
    return {"valid": not errors, "errors": errors}


@router.post("/configuration/activate", summary="Aktywuje konfigurację i wysyła listy urządzeń do bram")
async def activate(user: User = Depends(security.require(d.ADMINISTRATOR)), db: Session = Depends(get_db)):
    return configuration.activate(db, user)
