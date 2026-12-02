"""Komponent „Sterowanie i automatyka” (UC-02, UC-11, UC-14; Rys. 8).

Tworzy PoleceniaSterowania, publikuje je w temacie {temat urządzenia}/polecenie
i przyjmuje potwierdzenia z tematu {temat urządzenia}/potwierdzenie.
"""
import asyncio
import secrets
from datetime import datetime, timedelta

from sqlalchemy.orm import Session

from .. import clock, config, runtime
from .. import domain as d
from ..db import SessionLocal, session_scope
from ..events import hub
from ..models import Command, Device, Room, User
from . import history, schedules
from .ids import next_number


# ---------------------------------------------------------------- polecenia

def send_command(db: Session, device: Device, action: str, value: float | None = None,
                 source: str = d.AUTOMATYKA, user: User | None = None) -> Command:
    n = next_number(db, "polecenie")
    cmd = Command(id=f"C-{n:05d}", device_id=device.id, time=clock.now(), action=action, value=value,
                  source=source, user_id=user.id if user else None)
    db.add(cmd)
    db.flush()
    runtime.bus.publish(f"{device.topic}/polecenie", {
        "commandId": cmd.id, "deviceId": device.id, "issuedAt": clock.iso(cmd.time),
        "action": action, "value": value, "source": source,
    })
    return cmd


def request_reading(device: Device) -> None:
    """Zapytanie o odczyt (Rys. 1) – brama odpowiada komunikatem odczyt; nie jest to PolecenieSterowania."""
    runtime.bus.publish(f"{device.topic}/polecenie", {
        "commandId": f"Q-{secrets.token_hex(4)}", "deviceId": device.id, "issuedAt": clock.iso(clock.now()),
        "action": d.ODCZYT, "value": None, "source": d.AUTOMATYKA,
    })


def apply_state(dev: Device, cmd: Command) -> None:
    if dev.kind == d.OSWIETLENIE:
        if cmd.action == d.WLACZ:
            dev.light_on = True
            if cmd.value is not None:
                dev.brightness = int(cmd.value)
            elif dev.brightness == 0:
                dev.brightness = 80
        elif cmd.action == d.WYLACZ:
            dev.light_on = False
        elif cmd.action == d.USTAW and cmd.value is not None:
            dev.brightness = int(cmd.value)
            dev.light_on = cmd.value > 0
    elif dev.kind == d.OGRZEWANIE:
        if cmd.action == d.WLACZ:
            dev.heating_on = True
        elif cmd.action == d.WYLACZ:
            dev.heating_on = False
            dev.valve_opening = 0
        elif cmd.action == d.USTAW and cmd.value is not None:
            dev.setpoint = float(cmd.value)


def handle_confirmation(_topic: str, payload: dict) -> None:
    """Komunikat potwierdzenie (4.5.7) – ustawia PolecenieSterowania.potwierdzone."""
    with session_scope() as db:
        cmd = db.get(Command, str(payload.get("commandId", "")))
        if cmd is None:
            return
        dev = cmd.device
        ok = payload.get("result") == d.WYKONANO
        cmd.confirmed = ok
        cmd.result = d.WYKONANO if ok else d.BLAD
        dev.last_contact = clock.now()
        if ok:
            apply_state(dev, cmd)
        room_id = dev.room_id
        data = {"roomId": room_id, "deviceId": dev.id, "commandId": cmd.id, "confirmed": ok}
    hub.emit("room.changed", data, room_id=room_id)


def sweep_timeouts(db: Session) -> None:
    cutoff = clock.now() - timedelta(seconds=config.COMMAND_TIMEOUT_S)
    for cmd in db.query(Command).filter(Command.result.is_(None), Command.time < cutoff).all():
        cmd.result = d.BRAK_POTWIERDZENIA


def command_dto(cmd: Command) -> dict:
    return {
        "commandId": cmd.id, "deviceId": cmd.device_id, "kind": cmd.device.kind if cmd.device else None,
        "action": cmd.action, "value": cmd.value, "source": cmd.source, "issuedAt": clock.iso(cmd.time),
        "confirmed": cmd.confirmed, "result": cmd.result,
    }


async def wait_confirmations(ids: list[str], timeout: float = config.COMMAND_TIMEOUT_S) -> list[dict]:
    """Czeka na potwierdzenia siłowników (UC-11 kroki 8–9, scenariusz 8a)."""
    if not ids:
        return []
    loop = asyncio.get_running_loop()
    deadline = loop.time() + timeout
    while True:
        with SessionLocal() as db:
            cmds = db.query(Command).filter(Command.id.in_(ids)).all()
            pending = [c for c in cmds if c.result is None]
            for c in pending:  # urządzenie bez łączności – nie ma na co czekać
                if c.device.connection_state == d.NIEDOSTEPNE:
                    c.result = d.BRAK_POTWIERDZENIA
            if any(c.result is None for c in cmds) and loop.time() < deadline:
                db.commit()
            else:
                for c in cmds:
                    if c.result is None:
                        c.result = d.BRAK_POTWIERDZENIA
                db.commit()
                order = {i: n for n, i in enumerate(ids)}
                return [command_dto(c) for c in sorted(cmds, key=lambda c: order[c.id])]
        await asyncio.sleep(0.15)


# ---------------------------------------------------------------- tryb pracy

def room_device(room: Room, kind: str) -> Device | None:
    for dev in room.devices:
        if dev.kind == kind and dev.active:
            return dev
    return None


def room_temperature(room: Room) -> float | None:
    dev = room_device(room, d.TEMPERATURA)
    if dev is None or dev.last_value is None or dev.connection_state not in (d.AKTYWNE,):
        return None
    return dev.last_value


def has_pending(db: Session, device: Device) -> bool:
    return db.query(Command.id).filter(Command.device_id == device.id, Command.result.is_(None)).first() is not None


def set_manual(db: Session, room: Room, user: User, source: str,
               lighting: dict | None, heating: dict | None) -> list[Command]:
    now = clock.now()
    was = room.mode
    room.mode = d.MANUALNY
    room.manual_until = schedules.manual_until_for(room, now)
    cmds: list[Command] = []
    light = room_device(room, d.OSWIETLENIE)
    if lighting is not None and light is not None:
        if lighting.get("on") is False or lighting.get("brightness") == 0:
            cmds.append(send_command(db, light, d.WYLACZ, None, source, user))
        else:
            b = lighting.get("brightness") or light.brightness or 80
            cmds.append(send_command(db, light, d.USTAW, float(b), source, user))
    heat = room_device(room, d.OGRZEWANIE)
    if heating is not None and heat is not None:
        if heating.get("setpoint") is not None:
            cmds.append(send_command(db, heat, d.USTAW, float(heating["setpoint"]), source, user))
        on = heating.get("on", True)
        cmds.append(send_command(db, heat, d.WLACZ if on else d.WYLACZ, None, source, user))
    parts = []
    if was != d.MANUALNY:
        parts.append("tryb MANUALNY")
    if lighting is not None:
        parts.append("oświetlenie " + ("wył." if lighting.get("on") is False or lighting.get("brightness") == 0
                                       else f"{lighting.get('brightness') or light and light.brightness}%"))
    if heating is not None and heating.get("setpoint") is not None:
        parts.append(f"ogrzewanie {heating['setpoint']:.1f}°C")
    until = f" do {room.manual_until.strftime('%d.%m %H:%M')}" if room.manual_until else " (bez terminu)"
    history.log(db, d.EV_UZYTKOWNIK, f"Ręczne nastawy: {', '.join(parts)}{until}", room=room, user=user)
    return cmds


def set_auto(db: Session, room: Room, user: User | None, reason: str | None = None) -> list[Command]:
    room.mode = d.AUTOMATYCZNY
    room.manual_until = None
    cmds = room_automation(db, room, clock.now(), restore=True)
    history.log(db, d.EV_UZYTKOWNIK, reason or "Przywrócono tryb AUTOMATYCZNY", room=room, user=user)
    return cmds


def room_automation(db: Session, room: Room, now: datetime, restore: bool = False) -> list[Command]:
    """UC-14: sterowanie wg harmonogramu, progów i obecności (tylko tryb automatyczny)."""
    if room.mode != d.AUTOMATYCZNY or not room.active:
        return []
    prof = schedules.current_profile(db, room, now)
    if prof is None:
        return []
    cmds: list[Command] = []
    heat = room_device(room, d.OGRZEWANIE)
    if heat is not None and heat.connection_state == d.AKTYWNE and not has_pending(db, heat):
        if heat.setpoint is None or abs(heat.setpoint - prof.temperature) > 0.01:
            cmds.append(send_command(db, heat, d.USTAW, prof.temperature))
        temp = room_temperature(room)
        if temp is not None:
            if temp < prof.temperature - prof.hysteresis and not heat.heating_on:
                cmds.append(send_command(db, heat, d.WLACZ))
            elif temp > prof.temperature + prof.hysteresis and heat.heating_on:
                cmds.append(send_command(db, heat, d.WYLACZ))
        elif restore and not heat.heating_on:
            cmds.append(send_command(db, heat, d.WLACZ))
    light = room_device(room, d.OSWIETLENIE)
    if light is not None and light.connection_state == d.AKTYWNE and not has_pending(db, light):
        occupied = room.last_motion_at is not None and \
            (now - room.last_motion_at).total_seconds() < prof.light_off_after_min * 60
        if occupied and not light.light_on:
            cmds.append(send_command(db, light, d.WLACZ))
        elif not occupied and light.light_on:
            cmds.append(send_command(db, light, d.WYLACZ))
    return cmds


def on_motion(db: Session, room: Room, now: datetime) -> None:
    room.last_motion_at = now
    room_automation(db, room, now)


def automation_tick(db: Session) -> None:
    now = clock.now()
    for room in db.query(Room).filter(Room.active.is_(True)).all():
        if room.mode == d.MANUALNY:
            if room.manual_until is not None and room.manual_until <= now:
                room.mode = d.AUTOMATYCZNY
                room.manual_until = None
                history.log(db, d.EV_UZYTKOWNIK, "Automatyczny powrót do trybu AUTOMATYCZNY (koniec trybu manualnego)",
                            room=room)
                hub.emit("room.changed", {"roomId": room.id, "mode": d.AUTOMATYCZNY}, room_id=room.id)
                room_automation(db, room, now, restore=True)
        else:
            room_automation(db, room, now)
