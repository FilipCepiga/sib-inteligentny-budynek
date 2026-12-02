"""Komponent „Alarmy” – wykrywanie (UC-15) i cykl życia alarmu (Rys. 7; UC-03, UC-04, UC-05)."""
from datetime import datetime, timedelta

from sqlalchemy.orm import Session

from .. import clock
from .. import domain as d
from ..errors import ApiError
from ..events import hub
from ..models import Alarm, Device, HistoryEvent, Room, User
from . import history, notifications, schedules
from .ids import next_number

ACTIVE = (d.ZGLOSZONY, d.POTWIERDZONY, d.PRZEKAZANY)
DEFAULT_T = 300


def active_alarm(db: Session, type_: str, room_id: int | None = None, device_id: str | None = None) -> Alarm | None:
    q = db.query(Alarm).filter(Alarm.type == type_, Alarm.state.in_(ACTIVE))
    if room_id is not None:
        q = q.filter(Alarm.room_id == room_id)
    if device_id is not None:
        q = q.filter(Alarm.device_id == device_id)
    return q.first()


def raise_alarm(db: Session, type_: str, room: Room | None, device: Device | None, now: datetime) -> Alarm:
    rule = notifications.rule_for(db, type_)
    t = rule.reaction_s if rule else DEFAULT_T
    n = next_number(db, f"alarm-{now.year}")
    alarm = Alarm(id=f"A-{now.year}-{n:05d}", type=type_, room_id=room.id if room else None,
                  device_id=device.id if device else None, location=room.location if room else "",
                  detected_at=now, reaction_deadline=now + timedelta(seconds=t), state=d.ZGLOSZONY)
    db.add(alarm)
    db.flush()
    src = f" (urządzenie {device.id})" if device else ""
    history.log(db, d.EV_ALARM, f"Wykryto alarm: {d.ALARM_LABEL[type_]}{src}", room=room, alarm_id=alarm.id)
    hub.emit("alarm.raised", {
        "alarmId": alarm.id, "type": type_, "state": alarm.state, "roomId": alarm.room_id,
        "floorId": room.floor_id if room else None, "reactionDeadline": clock.iso(alarm.reaction_deadline),
        "location": alarm.location,
    })
    return alarm


def check_reading(db: Session, dev: Device, room: Room, value: float, now: datetime) -> None:
    """UC-15: dym albo ruch poza godzinami dozwolonego ruchu."""
    if dev.kind == d.CZ_DYM and value >= 1:
        if active_alarm(db, d.DYM, room_id=room.id) is None:
            raise_alarm(db, d.DYM, room, dev, now)
    elif dev.kind == d.RUCH and value >= 1 and not schedules.motion_allowed(room, now):
        if active_alarm(db, d.RUCH_POZA_GODZINAMI, room_id=room.id) is None:
            raise_alarm(db, d.RUCH_POZA_GODZINAMI, room, dev, now)


def raise_connection_lost(db: Session, dev: Device, now: datetime) -> None:
    if active_alarm(db, d.UTRATA_LACZNOSCI, device_id=dev.id) is None:
        raise_alarm(db, d.UTRATA_LACZNOSCI, dev.room, dev, now)


def check_deadlines(db: Session, now: datetime, only: Alarm | None = None) -> None:
    """Zdarzenie czasowe after(T): automatyczne przekazanie alarmu służbom (UC-04, scenariusz 1a)."""
    q = db.query(Alarm).filter(Alarm.state == d.ZGLOSZONY, Alarm.reaction_deadline <= now,
                               Alarm.overdue.is_(False))
    if only is not None:
        q = q.filter(Alarm.id == only.id)
    for alarm in q.all():
        rule = notifications.rule_for(db, alarm.type)
        if rule and rule.auto_notify and rule.contacts:
            notifications.notify(db, alarm, [c.id for c in rule.contacts], None, automatic=True, user=None)
        else:
            alarm.overdue = True
            history.log(db, d.EV_ALARM, "Upłynął czas reakcji – reguła nie przewiduje automatycznego powiadomienia",
                        room=alarm.room, alarm_id=alarm.id, location=alarm.location)
            hub.emit("alarm.stateChanged", {"alarmId": alarm.id, "state": alarm.state, "changedBy": None,
                                            "automatic": True})


def available_actions(alarm: Alarm) -> list[str]:
    return {
        d.ZGLOSZONY: ["CONFIRM"],
        d.POTWIERDZONY: ["NOTIFY_SERVICES", "CLOSE"],
        d.PRZEKAZANY: ["CLOSE"],
    }.get(alarm.state, [])


def user_dto(u: User | None) -> dict | None:
    return None if u is None else {"userId": u.id, "login": u.login, "fullName": u.full_name}


def alarm_dto(alarm: Alarm, now: datetime | None = None) -> dict:
    now = now or clock.now()
    room = alarm.room
    return {
        "alarmId": alarm.id, "type": alarm.type, "typeLabel": d.ALARM_LABEL.get(alarm.type, alarm.type),
        "state": alarm.state, "roomId": alarm.room_id, "floorId": room.floor_id if room else None,
        "location": alarm.location,
        "room": {"number": room.number, "name": room.name} if room else None,
        "unit": ({"unitId": room.unit.id, "number": room.unit.number, "name": room.unit.name}
                 if room and room.unit else None),
        "device": ({"deviceId": alarm.device.id, "kind": alarm.device.kind, "address": alarm.device.address}
                   if alarm.device else ({"deviceId": alarm.device_id} if alarm.device_id else None)),
        "detectedAt": clock.iso(alarm.detected_at), "reactionDeadline": clock.iso(alarm.reaction_deadline),
        "remainingS": max(0, int((alarm.reaction_deadline - now).total_seconds())) if alarm.state == d.ZGLOSZONY else None,
        "overdue": alarm.overdue, "autoNotified": alarm.auto_notified,
        "confirmedBy": user_dto(alarm.confirmed_by), "confirmedAt": clock.iso(alarm.confirmed_at),
        "description": alarm.description, "closedAt": clock.iso(alarm.closed_at),
        "availableActions": available_actions(alarm),
    }


def confirm(db: Session, alarm: Alarm, user: User, comment: str | None) -> dict:
    """UC-03 kroki 2–5 oraz scenariusze 3a i 3b (4.5.4)."""
    now = clock.now()
    if alarm.state == d.ZAMKNIETY:
        raise ApiError(409, "ALARM_CLOSED", "Alarm jest już zamknięty.")
    if alarm.state == d.ZGLOSZONY and alarm.reaction_deadline <= now:
        check_deadlines(db, now, only=alarm)  # licznik T mógł minąć przed obsługą przez zadanie czasowe
    if alarm.confirmed_by_id is not None:
        raise ApiError(409, "ALARM_ALREADY_CONFIRMED", "Alarm został już potwierdzony przez innego operatora.",
                       {"confirmedBy": alarm.confirmed_by.login if alarm.confirmed_by else None,
                        "confirmedAt": clock.iso(alarm.confirmed_at)})
    note = f" Uwaga: {comment.strip()}" if comment and comment.strip() else ""
    alarm.confirmed_by_id = user.id
    alarm.confirmed_by = user
    alarm.confirmed_at = now
    if alarm.state == d.ZGLOSZONY:
        alarm.state = d.POTWIERDZONY
        stopped, auto = True, False
        desc = f"Alarm potwierdzony przez {user.full_name} – licznik czasu reakcji zatrzymany.{note}"
    else:  # PRZEKAZANY – scenariusz 3a
        stopped, auto = False, alarm.auto_notified
        desc = f"Potwierdzenie operatora {user.full_name} po automatycznym powiadomieniu służb.{note}"
    ev = history.log(db, d.EV_ALARM, desc, room=alarm.room, alarm_id=alarm.id, user=user, location=alarm.location)
    hub.emit("alarm.stateChanged", {"alarmId": alarm.id, "state": alarm.state, "changedBy": user.login,
                                    "automatic": False})
    return {
        "alarmId": alarm.id, "state": alarm.state, "confirmedBy": user_dto(user),
        "confirmedAt": clock.iso(now), "reactionTimerStopped": stopped, "autoNotified": auto,
        "availableActions": ["NOTIFY_SERVICES", "CLOSE"] if stopped else ["CLOSE"],
        "historyEventId": ev.id,
    }


def close(db: Session, alarm: Alarm, user: User, description: str) -> dict:
    """UC-05: zamknięcie alarmu z obowiązkowym opisem zdarzenia."""
    if alarm.state == d.ZAMKNIETY:
        raise ApiError(409, "ALARM_CLOSED", "Alarm jest już zamknięty.")
    if alarm.state == d.ZGLOSZONY:
        raise ApiError(409, "ALARM_NOT_CONFIRMED", "Alarm należy najpierw potwierdzić (UC-03).")
    desc = (description or "").strip()
    if not desc:
        raise ApiError(400, "DESCRIPTION_REQUIRED", "Opis zdarzenia jest wymagany przy zamknięciu alarmu.")
    now = clock.now()
    alarm.state = d.ZAMKNIETY
    alarm.description = desc
    alarm.closed_at = now
    ev = history.log(db, d.EV_ALARM, f"Alarm zamknięty: {desc}", room=alarm.room, alarm_id=alarm.id, user=user,
                     location=alarm.location)
    hub.emit("alarm.stateChanged", {"alarmId": alarm.id, "state": alarm.state, "changedBy": user.login,
                                    "automatic": False})
    return {**alarm_dto(alarm, now), "historyEventId": ev.id}


def alarm_history(db: Session, alarm: Alarm) -> list[dict]:
    evs = db.query(HistoryEvent).filter(HistoryEvent.alarm_id == alarm.id).order_by(HistoryEvent.time).all()
    return [history.event_dto(e) for e in evs]
