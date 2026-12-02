"""Harmonogramy: okres obowiązujący teraz, początek kolejnego okresu, profil nastaw."""
from datetime import datetime, timedelta

from sqlalchemy.orm import Session

from .. import domain as d
from ..models import Room, Schedule, SchedulePeriod, SettingProfile


def _hm(s: str) -> tuple[int, int]:
    h, m = s.split(":")
    return int(h), int(m)


def period_active(p: SchedulePeriod, now: datetime) -> bool:
    day = d.DNI[now.weekday()]
    t = now.strftime("%H:%M")
    if p.time_from <= p.time_to:
        return day in p.days and p.time_from <= t < p.time_to
    # okres przez północ, np. 22:00–06:00
    prev_day = d.DNI[(now.weekday() - 1) % 7]
    return (day in p.days and t >= p.time_from) or (prev_day in p.days and t < p.time_to)


def active_period(schedule: Schedule | None, now: datetime) -> SchedulePeriod | None:
    if schedule is None:
        return None
    for p in schedule.periods:
        if period_active(p, now):
            return p
    return None


def next_period_start(schedule: Schedule | None, now: datetime) -> datetime | None:
    if schedule is None or not schedule.periods:
        return None
    best = None
    for offset in range(0, 8):
        day = (now + timedelta(days=offset))
        code = d.DNI[day.weekday()]
        for p in schedule.periods:
            if code not in p.days:
                continue
            h, m = _hm(p.time_from)
            start = day.replace(hour=h, minute=m, second=0, microsecond=0)
            if start > now and (best is None or start < best):
                best = start
        if best is not None:
            return best
    return best


def default_profile(db: Session) -> SettingProfile | None:
    return (db.query(SettingProfile).filter(SettingProfile.is_default.is_(True)).first()
            or db.query(SettingProfile).order_by(SettingProfile.id).first())


def current_profile(db: Session, room: Room, now: datetime) -> SettingProfile | None:
    """Profil z okresu harmonogramu godzin pracy, a poza okresami – profil domyślny pomieszczenia."""
    p = active_period(room.work_schedule, now)
    if p is not None and p.profile is not None:
        return p.profile
    return room.default_profile or default_profile(db)


def motion_allowed(room: Room, now: datetime) -> bool:
    """Brak harmonogramu dozwolonego ruchu = ruch zawsze dozwolony."""
    if room.motion_schedule is None:
        return True
    return active_period(room.motion_schedule, now) is not None


def manual_until_for(room: Room, now: datetime) -> datetime | None:
    """Koniec trybu manualnego wg powrótDoAutoPo i powrótNaPoczątkuOkresu (wcześniejszy z terminów)."""
    candidates = []
    if room.return_after_min:
        candidates.append(now + timedelta(minutes=room.return_after_min))
    if room.return_at_period_start:
        nps = next_period_start(room.work_schedule, now)
        if nps is not None:
            candidates.append(nps)
    return min(candidates) if candidates else None
