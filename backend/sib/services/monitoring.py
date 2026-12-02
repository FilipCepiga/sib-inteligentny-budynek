"""Komponent „Monitorowanie” (UC-01, UC-13; Rys. 9).

Przyjmuje odczyty z adaptera MQTT, zapisuje obiekty Odczyt, śledzi stan łączności
urządzeń i udostępnia stan pomieszczeń (4.5.3).
"""
from datetime import datetime, timedelta

from sqlalchemy.orm import Session

from .. import clock, config
from .. import domain as d
from ..db import session_scope
from ..events import hub
from ..models import Alarm, Device, Reading, Room
from . import alarms, control, history, schedules


def handle_reading(_topic: str, payload: dict) -> None:
    """Komunikat odczyt (4.5.7): czujnik → Odczyt; siłownik → stan urządzenia."""
    dev_id = str(payload.get("deviceId", ""))
    emit: list[tuple[str, dict, int | None]] = []
    with session_scope() as db:
        dev = db.get(Device, dev_id)
        if dev is None or not dev.active:
            return
        now = clock.now()
        try:
            measured = clock.parse(payload["measuredAt"])
        except (KeyError, ValueError, TypeError):
            measured = now
        prev = dev.connection_state
        dev.last_contact = now
        room = dev.room
        if prev in (d.NIESPRAWDZONE, d.NIEDOSTEPNE):
            dev.connection_state = d.AKTYWNE
            if prev == d.NIEDOSTEPNE:
                history.log(db, d.EV_LACZNOSC, f"Odzyskano łączność z urządzeniem {dev.id}", room=room)
            emit.append(("device.connection", {"deviceId": dev.id, "roomId": dev.room_id,
                                               "connectionState": d.AKTYWNE}, dev.room_id))
        if dev.is_sensor:
            try:
                value = float(payload["value"])
            except (KeyError, ValueError, TypeError):
                return
            unit = payload.get("unit")
            changed = dev.last_value is None or abs(dev.last_value - value) > 1e-9
            if changed or dev.last_stored_at is None or \
                    (now - dev.last_stored_at).total_seconds() >= config.READING_STORE_EVERY_S:
                db.add(Reading(device_id=dev.id, time=measured, value=value, unit=unit))
                dev.last_stored_at = now
            dev.last_value = value
            dev.last_value_at = measured
            if dev.connection_state != d.W_SERWISIE and room is not None and room.active:
                alarms.check_reading(db, dev, room, value, now)
                if dev.kind == d.RUCH and value >= 1:
                    control.on_motion(db, room, now)
            emit.append(("reading.new", {"deviceId": dev.id, "roomId": dev.room_id, "kind": dev.kind,
                                         "value": value, "unit": unit, "measuredAt": clock.iso(measured),
                                         "changed": changed}, dev.room_id))
        else:
            st = payload.get("state") or {}
            before = (dev.light_on, dev.brightness, dev.setpoint, dev.valve_opening, dev.heating_on)
            if dev.kind == d.OSWIETLENIE:
                dev.light_on = bool(st.get("on", dev.light_on))
                dev.brightness = int(st.get("brightness", dev.brightness))
            else:
                if st.get("setpoint") is not None:
                    dev.setpoint = float(st["setpoint"])
                dev.valve_opening = int(st.get("valveOpening", dev.valve_opening))
                dev.heating_on = bool(st.get("on", dev.heating_on))
            if before != (dev.light_on, dev.brightness, dev.setpoint, dev.valve_opening, dev.heating_on):
                emit.append(("room.changed", {"roomId": dev.room_id, "deviceId": dev.id}, dev.room_id))
    for type_, data, room_id in emit:
        hub.emit(type_, data, room_id=room_id)


def check_connectivity(db: Session) -> None:
    """Trzy kolejne okresy bez odczytu → NIEDOSTĘPNE i alarm UTRATA_ŁĄCZNOŚCI (4.5.7)."""
    now = clock.now()
    devs = db.query(Device).filter(Device.active.is_(True), Device.connection_state == d.AKTYWNE).all()
    for dev in devs:
        if dev.last_contact is None:
            continue
        limit = config.MISSED_PERIODS * dev.read_period_s + 2
        if (now - dev.last_contact).total_seconds() > limit:
            dev.connection_state = d.NIEDOSTEPNE
            history.log(db, d.EV_LACZNOSC,
                        f"Utrata łączności z urządzeniem {dev.id} (brak odczytu od {dev.last_contact:%H:%M:%S})",
                        room=dev.room)
            alarms.raise_connection_lost(db, dev, now)
            hub.emit("device.connection", {"deviceId": dev.id, "roomId": dev.room_id,
                                           "connectionState": d.NIEDOSTEPNE}, room_id=dev.room_id)


# ---------------------------------------------------------------- stan pomieszczeń

def active_alarms_by_room(db: Session) -> dict[int, list[Alarm]]:
    out: dict[int, list[Alarm]] = {}
    for a in db.query(Alarm).filter(Alarm.state.in_(alarms.ACTIVE)).all():
        if a.room_id is not None:
            out.setdefault(a.room_id, []).append(a)
    return out


def room_status(room: Room, room_alarms: list[Alarm]) -> str:
    if room_alarms:
        return d.ST_ALARM
    if room.mode == d.MANUALNY:
        return d.ST_MANUALNY
    if any(dev.active and dev.connection_state == d.NIEDOSTEPNE for dev in room.devices):
        return d.ST_BRAK_LACZNOSCI
    return d.ST_NORMALNY


def device_dto(dev: Device) -> dict:
    base = {
        "deviceId": dev.id, "kind": dev.kind, "className": d.KLASA_URZADZENIA.get(dev.kind),
        "roomId": dev.room_id, "floorId": dev.floor_id, "x": dev.x, "y": dev.y,
        "address": dev.address, "topic": dev.topic, "interfaceType": dev.interface_type,
        "connectionState": dev.connection_state, "lastContact": clock.iso(dev.last_contact),
        "readPeriod": dev.read_period_s, "active": dev.active,
    }
    if dev.kind == d.RUCH:
        base["holdS"] = dev.hold_s
    if dev.kind == d.TEMPERATURA:
        base["accuracy"] = dev.accuracy
    if dev.kind == d.CZ_DYM:
        base["sensitivity"] = dev.sensitivity
    if dev.is_sensor:
        base.update({"value": dev.last_value, "unit": d.JEDNOSTKA.get(dev.kind),
                     "measuredAt": clock.iso(dev.last_value_at)})
    elif dev.kind == d.OSWIETLENIE:
        base.update({"on": dev.light_on, "brightness": dev.brightness})
    else:
        base.update({"on": dev.heating_on, "setpoint": dev.setpoint, "valveOpening": dev.valve_opening})
    return base


def unit_dto(room: Room) -> dict | None:
    return {"unitId": room.unit.id, "number": room.unit.number, "name": room.unit.name} if room.unit else None


def room_summary(room: Room, room_alarms: list[Alarm]) -> dict:
    return {
        "roomId": room.id, "number": room.number, "name": room.name, "floorId": room.floor_id,
        "floor": {"floorId": room.floor.id, "number": room.floor.number, "name": room.floor.name},
        "unit": unit_dto(room), "polygon": room.polygon, "active": room.active,
        "status": room_status(room, room_alarms), "mode": room.mode, "manualUntil": clock.iso(room.manual_until),
        "temperature": control.room_temperature(room),
        "alarmCount": len(room_alarms),
        "defaultProfileId": room.default_profile_id, "workScheduleId": room.work_schedule_id,
        "motionScheduleId": room.motion_schedule_id, "returnAfterMin": room.return_after_min,
        "returnAtPeriodStart": room.return_at_period_start,
    }


def _actuator(dev: Device | None, fields: dict) -> dict | None:
    if dev is None:
        return None
    return {"deviceId": dev.id, **fields, "connectionState": dev.connection_state,
            "lastContact": clock.iso(dev.last_contact)}


def room_state(db: Session, room: Room) -> dict:
    """GET /rooms/{roomId}/state – struktura odpowiedzi z rozdz. 4.5.3."""
    now = clock.now()
    room_alarms = active_alarms_by_room(db).get(room.id, [])
    light = control.room_device(room, d.OSWIETLENIE)
    heat = control.room_device(room, d.OGRZEWANIE)
    prof = schedules.current_profile(db, room, now)
    period = schedules.active_period(room.work_schedule, now)
    sensors = [{
        "deviceId": s.id, "type": s.kind, "value": s.last_value, "unit": d.JEDNOSTKA.get(s.kind),
        "measuredAt": clock.iso(s.last_value_at), "connectionState": s.connection_state,
        "lastContact": clock.iso(s.last_contact),
    } for s in room.devices if s.is_sensor and s.active]
    return {
        "roomId": room.id, "number": room.number, "name": room.name,
        "floor": {"floorId": room.floor.id, "number": room.floor.number, "name": room.floor.name},
        "unit": unit_dto(room),
        "status": room_status(room, room_alarms),
        "mode": room.mode, "manualUntil": clock.iso(room.manual_until),
        "lighting": _actuator(light, {"on": light.light_on, "brightness": light.brightness} if light else {}),
        "heating": _actuator(heat, {"setpoint": heat.setpoint, "valveOpening": heat.valve_opening,
                                    "on": heat.heating_on} if heat else {}),
        "sensors": sensors,
        "activeAlarms": [{"alarmId": a.id, "type": a.type, "state": a.state, "detectedAt": clock.iso(a.detected_at),
                          "reactionDeadline": clock.iso(a.reaction_deadline)} for a in room_alarms],
        # pola pomocnicze dla panelu najemcy i konsoli (UC-11 krok 5)
        "automation": {
            "profile": {"profileId": prof.id, "name": prof.name, "temperature": prof.temperature,
                        "hysteresis": prof.hysteresis, "lightOffAfterMin": prof.light_off_after_min} if prof else None,
            "inWorkPeriod": period is not None,
            "manualUntilPreview": clock.iso(schedules.manual_until_for(room, now)),
            "returnAfterMin": room.return_after_min, "returnAtPeriodStart": room.return_at_period_start,
            "lastMotionAt": clock.iso(room.last_motion_at),
        },
        "generatedAt": clock.iso(now),
    }


def latest_readings(db: Session, device_id: str, since: datetime | None, until: datetime | None,
                    limit: int = 2000) -> list[Reading]:
    q = db.query(Reading).filter(Reading.device_id == device_id)
    if since:
        q = q.filter(Reading.time >= since)
    if until:
        q = q.filter(Reading.time <= until)
    return list(reversed(q.order_by(Reading.time.desc()).limit(limit).all()))


def default_since() -> datetime:
    return clock.now() - timedelta(hours=2)
