"""Komponent „Konfiguracja” – struktura budynku, urządzenia, walidacja i aktywacja (UC-07, UC-08, UC-12).

Nowe kondygnacje, pomieszczenia i urządzenia są szkicem (active = False) do czasu
„Sprawdź i aktywuj”. Konsola operatora pokazuje wyłącznie konfigurację aktywną.
"""
import re

from sqlalchemy.orm import Session

from .. import clock, config, runtime
from .. import domain as d
from ..errors import ApiError
from ..events import hub
from ..models import Building, Device, Floor, Room, SettingProfile, Unit, User
from . import control, geometry, history
from .ids import slug

CONFIG_TOPIC = "sib/konfiguracja/urzadzenia"


def building(db: Session) -> Building:
    b = db.query(Building).first()
    if b is None:
        raise ApiError(404, "BUILDING_NOT_FOUND", "Budynek nie został skonfigurowany.")
    return b


def mark_dirty(db: Session) -> None:
    b = db.query(Building).first()
    if b is not None:
        b.config_dirty = True


def find_room_at(floor: Floor, x: float, y: float) -> Room | None:
    """Pomieszczenie, w którego obrysie leży punkt (przypisanie urządzenia – Proces 2, krok 3)."""
    for room in floor.rooms:
        if room.polygon and geometry.point_in_polygon((x, y), [tuple(p) for p in room.polygon]):
            return room
    return None


def next_room_number(floor: Floor) -> str:
    nums = [int(m.group(1)) for r in floor.rooms if (m := re.search(r"(\d+)$", r.number))]
    return f"pok{(max(nums) + 1) if nums else 1}"


def _unit_segment(room: Room) -> str:
    if room.unit is None:
        return f"wspolne-k{room.floor.number}"
    digits = re.sub(r"\D", "", room.unit.number)
    return f"lokal{digits}" if digits else slug(room.unit.number)


def make_device_identity(db: Session, room: Room, kind: str) -> tuple[str, str]:
    """Identyfikator (np. L7-P2-CT1) i adres host:port/lokal7/pok2/temperatura."""
    prefix = room.unit.number if room.unit else f"K{room.floor.number}"
    rdigits = re.sub(r"\D", "", room.number) or str(room.id)
    base_id = f"{prefix}-P{rdigits}-{d.KOD_ID[kind]}"
    n = 1
    while db.get(Device, f"{base_id}{n}") is not None:
        n += 1
    dev_id = f"{base_id}{n}"
    seg = d.SEGMENT_TEMATU[kind] + ("" if n == 1 else f"-{n}")
    address = f"{config.BROKER_ADDRESS}/{_unit_segment(room)}/{slug(room.number)}/{seg}"
    while db.query(Device).filter(Device.address == address).first() is not None:
        n += 1
        address = f"{config.BROKER_ADDRESS}/{_unit_segment(room)}/{slug(room.number)}/{d.SEGMENT_TEMATU[kind]}-{n}"
    return dev_id, address


def validate(db: Session) -> list[dict]:
    """UC-07 krok 10: obrysy nie nachodzą na siebie, numery unikalne, obrysy w granicach rzutu."""
    errors: list[dict] = []
    b = db.query(Building).first()
    if b is None:
        return [{"code": "BUILDING_MISSING", "message": "Brak danych budynku."}]
    if db.query(SettingProfile).count() == 0:
        errors.append({"code": "NO_DEFAULT_PROFILE",
                       "message": "Brak profilu nastaw automatyki – dodaj profil domyślny (UC-09)."})
    seen_floor: dict[int, Floor] = {}
    for f in b.floors:
        if f.number in seen_floor:
            errors.append({"code": "FLOOR_NUMBER_DUPLICATE", "floorId": f.id,
                           "message": f"Numer kondygnacji {f.number} występuje więcej niż raz."})
        seen_floor[f.number] = f
    seen_unit: set[str] = set()
    for u in b.units:
        if u.number in seen_unit:
            errors.append({"code": "UNIT_NUMBER_DUPLICATE", "message": f"Numer lokalu {u.number} powtarza się."})
        seen_unit.add(u.number)
    for f in b.floors:
        numbers: dict[str, Room] = {}
        polys: list[tuple[Room, list]] = []
        for r in f.rooms:
            poly = [tuple(p) for p in (r.polygon or [])]
            if r.number in numbers:
                errors.append({"code": "ROOM_NUMBER_DUPLICATE", "floorId": f.id, "roomIds": [numbers[r.number].id, r.id],
                               "message": f"{f.name}: numer pomieszczenia {r.number} nie jest unikalny."})
            numbers[r.number] = r
            if not geometry.is_simple(poly):
                errors.append({"code": "ROOM_POLYGON_INVALID", "floorId": f.id, "roomIds": [r.id],
                               "message": f"{f.name}: obrys pomieszczenia {r.number} jest niepoprawny."})
                continue
            if not geometry.within_bounds(poly, f.plan_width, f.plan_height):
                errors.append({"code": "ROOM_OUTSIDE_PLAN", "floorId": f.id, "roomIds": [r.id],
                               "message": f"{f.name}: obrys pomieszczenia {r.number} wychodzi poza rzut."})
            polys.append((r, poly))
        for i in range(len(polys)):
            for j in range(i + 1, len(polys)):
                if geometry.polygons_overlap(polys[i][1], polys[j][1]):
                    ri, rj = polys[i][0], polys[j][0]
                    errors.append({"code": "ROOM_OVERLAP", "floorId": f.id, "roomIds": [ri.id, rj.id],
                                   "message": f"{f.name}: obrysy {ri.number} i {rj.number} nachodzą na siebie."})
    for dev in db.query(Device).all():
        if dev.room_id is None:
            errors.append({"code": "DEVICE_OUTSIDE_ROOM", "floorId": dev.floor_id, "deviceId": dev.id,
                           "message": f"Urządzenie {dev.id} nie leży w żadnym pomieszczeniu."})
    return errors


def device_config_payload(db: Session) -> dict:
    """Lista urządzeń dla bram (wysyłana przy aktywacji konfiguracji)."""
    devs = db.query(Device).filter(Device.active.is_(True)).order_by(Device.id).all()
    out = []
    for dev in devs:
        state = {}
        if dev.kind == d.OSWIETLENIE:
            state = {"on": dev.light_on, "brightness": dev.brightness}
        elif dev.kind == d.OGRZEWANIE:
            state = {"on": dev.heating_on, "setpoint": dev.setpoint, "valveOpening": dev.valve_opening}
        out.append({
            "deviceId": dev.id, "kind": dev.kind, "topic": dev.topic, "roomKey": dev.topic.rsplit("/", 1)[0],
            "interfaceType": dev.interface_type, "readPeriod": dev.read_period_s,
            "office": bool(dev.room and dev.room.unit_id), "state": state,
        })
    return {"generatedAt": clock.iso(clock.now()), "devices": out}


def publish_device_config(db: Session) -> None:
    runtime.bus.publish(CONFIG_TOPIC, device_config_payload(db), retain=True)


def activate(db: Session, user: User) -> dict:
    """UC-07 kroki 9–11 / scenariusz 10a."""
    errors = validate(db)
    b = building(db)
    if errors:
        b.config_dirty = True
        db.commit()
        raise ApiError(422, "CONFIGURATION_INVALID",
                       "Konfiguracja zawiera błędy – zmiany zapisano jako szkic.", {"errors": errors})
    counts = {"floors": 0, "rooms": 0, "devices": 0}
    for f in b.floors:
        if not f.active:
            f.active = True
            counts["floors"] += 1
        for r in f.rooms:
            if r.default_profile_id is None:
                from .schedules import default_profile
                prof = default_profile(db)
                r.default_profile_id = prof.id if prof else None
            if not r.active:
                r.active = True
                counts["rooms"] += 1
    new_devices = []
    for dev in db.query(Device).all():
        if not dev.active:
            dev.active = True
            counts["devices"] += 1
            new_devices.append(dev)
    b.config_dirty = False
    b.config_activated_at = clock.now()
    history.log(db, d.EV_KONFIGURACJA,
                f"Aktywowano konfigurację budynku (nowe: kondygnacje {counts['floors']}, pomieszczenia "
                f"{counts['rooms']}, urządzenia {counts['devices']})", user=user)
    db.commit()
    publish_device_config(db)
    # Proces 2, krok 4: sprawdzenie łączności z urządzeniami jeszcze niesprawdzonymi
    for dev in db.query(Device).filter(Device.active.is_(True), Device.connection_state == d.NIESPRAWDZONE).all():
        control.request_reading(dev)
    hub.emit("config.activated", {"activatedAt": clock.iso(b.config_activated_at), **counts})
    return {"activatedAt": clock.iso(b.config_activated_at), "activated": counts, "errors": []}
