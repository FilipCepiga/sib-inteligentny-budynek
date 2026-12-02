"""Harmonogramy i profile nastaw automatyki (UC-09)."""
from typing import Literal, Optional

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.orm import Session

from .. import security
from .. import domain as d
from ..db import get_db
from ..errors import ApiError
from ..models import Room, Schedule, SchedulePeriod, SettingProfile, User
from ..services import history

router = APIRouter(tags=["Harmonogramy i nastawy"])
STAFF = (d.OPERATOR, d.ADMINISTRATOR)
HHMM = r"^([01]\d|2[0-3]):[0-5]\d$|^24:00$"


class PeriodIn(BaseModel):
    days: list[Literal["PN", "WT", "ŚR", "CZ", "PT", "SO", "ND"]] = Field(min_length=1)
    timeFrom: str = Field(pattern=HHMM)
    timeTo: str = Field(pattern=HHMM)
    profileId: Optional[int] = None

    @field_validator("timeTo")
    @classmethod
    def _not_equal(cls, v, info):
        if info.data.get("timeFrom") == v:
            raise ValueError("początek i koniec okresu nie mogą być równe")
        return v


class ScheduleIn(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    kind: Literal["GODZINY_PRACY", "DOZWOLONY_RUCH"]
    periods: list[PeriodIn] = Field(default_factory=list)


def schedule_dto(db: Session, s: Schedule) -> dict:
    used = db.query(Room.id).filter((Room.work_schedule_id == s.id) | (Room.motion_schedule_id == s.id)).count()
    return {"scheduleId": s.id, "name": s.name, "kind": s.kind, "roomCount": used,
            "periods": [{"periodId": p.id, "days": p.days, "timeFrom": p.time_from, "timeTo": p.time_to,
                         "profileId": p.profile_id, "profileName": p.profile.name if p.profile else None}
                        for p in s.periods]}


def _periods(db: Session, body: ScheduleIn) -> list[SchedulePeriod]:
    out = []
    for p in body.periods:
        if p.profileId is not None and db.get(SettingProfile, p.profileId) is None:
            raise ApiError(422, "PROFILE_NOT_FOUND", "Profil nastaw wskazany w okresie nie istnieje.")
        days = [x for x in d.DNI if x in p.days]
        out.append(SchedulePeriod(days=days, time_from=p.timeFrom, time_to=p.timeTo,
                                  profile_id=p.profileId if body.kind == d.GODZINY_PRACY else None))
    return out


@router.get("/schedules", summary="Lista harmonogramów")
async def list_schedules(_u: User = Depends(security.require(*STAFF)), db: Session = Depends(get_db)):
    return [schedule_dto(db, s) for s in db.query(Schedule).order_by(Schedule.id).all()]


@router.post("/schedules", status_code=201, summary="Dodaje harmonogram z okresami")
async def add_schedule(body: ScheduleIn, user: User = Depends(security.require(d.ADMINISTRATOR)),
                       db: Session = Depends(get_db)):
    s = Schedule(name=body.name, kind=body.kind, periods=_periods(db, body))
    db.add(s)
    db.flush()
    history.log(db, d.EV_KONFIGURACJA, f"Dodano harmonogram „{s.name}”", user=user)
    db.commit()
    return schedule_dto(db, s)


@router.put("/schedules/{scheduleId}", summary="Zmienia harmonogram")
async def put_schedule(scheduleId: int, body: ScheduleIn, user: User = Depends(security.require(d.ADMINISTRATOR)),
                       db: Session = Depends(get_db)):
    s = db.get(Schedule, scheduleId)
    if s is None:
        raise ApiError(404, "SCHEDULE_NOT_FOUND", "Harmonogram nie istnieje.")
    s.name, s.kind = body.name, body.kind
    s.periods.clear()
    db.flush()
    s.periods.extend(_periods(db, body))
    history.log(db, d.EV_KONFIGURACJA, f"Zmieniono harmonogram „{s.name}”", user=user)
    db.commit()
    return schedule_dto(db, s)


@router.delete("/schedules/{scheduleId}", status_code=204, summary="Usuwa harmonogram")
async def delete_schedule(scheduleId: int, user: User = Depends(security.require(d.ADMINISTRATOR)),
                          db: Session = Depends(get_db)):
    s = db.get(Schedule, scheduleId)
    if s is None:
        raise ApiError(404, "SCHEDULE_NOT_FOUND", "Harmonogram nie istnieje.")
    for r in db.query(Room).filter((Room.work_schedule_id == s.id) | (Room.motion_schedule_id == s.id)).all():
        if r.work_schedule_id == s.id:
            r.work_schedule_id = None
        if r.motion_schedule_id == s.id:
            r.motion_schedule_id = None
    name = s.name
    db.delete(s)
    history.log(db, d.EV_KONFIGURACJA, f"Usunięto harmonogram „{name}”", user=user)
    db.commit()


class ProfileIn(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    temperature: float = Field(ge=5, le=30)
    hysteresis: float = Field(default=0.5, ge=0.1, le=5)
    lightOffAfterMin: int = Field(default=15, ge=1, le=600)
    isDefault: bool = False


def profile_dto(db: Session, p: SettingProfile) -> dict:
    return {"profileId": p.id, "name": p.name, "temperature": p.temperature, "hysteresis": p.hysteresis,
            "lightOffAfterMin": p.light_off_after_min, "isDefault": p.is_default,
            "roomCount": db.query(Room.id).filter(Room.default_profile_id == p.id).count(),
            "periodCount": db.query(SchedulePeriod.id).filter(SchedulePeriod.profile_id == p.id).count()}


def _apply_profile(db: Session, p: SettingProfile, body: ProfileIn) -> None:
    p.name, p.temperature, p.hysteresis = body.name, body.temperature, body.hysteresis
    p.light_off_after_min = body.lightOffAfterMin
    if body.isDefault:
        db.query(SettingProfile).filter(SettingProfile.id != (p.id or -1)).update({"is_default": False})
        p.is_default = True
    elif p.is_default and db.query(SettingProfile).filter(SettingProfile.is_default.is_(True),
                                                          SettingProfile.id != (p.id or -1)).count() == 0:
        raise ApiError(409, "PROFILE_IS_DEFAULT", "Musi istnieć profil domyślny – wskaż najpierw inny profil.")
    else:
        p.is_default = False


@router.get("/setting-profiles", summary="Profile NastawyAutomatyki")
async def list_profiles(_u: User = Depends(security.require(*STAFF)), db: Session = Depends(get_db)):
    return [profile_dto(db, p) for p in db.query(SettingProfile).order_by(SettingProfile.id).all()]


@router.post("/setting-profiles", status_code=201, summary="Dodaje profil nastaw")
async def add_profile(body: ProfileIn, user: User = Depends(security.require(d.ADMINISTRATOR)),
                      db: Session = Depends(get_db)):
    p = SettingProfile(name=body.name, temperature=body.temperature)
    db.add(p)
    db.flush()
    _apply_profile(db, p, body)
    history.log(db, d.EV_KONFIGURACJA, f"Dodano profil nastaw „{p.name}” ({p.temperature:g} °C)", user=user)
    db.commit()
    return profile_dto(db, p)


@router.put("/setting-profiles/{profileId}", summary="Zmienia profil nastaw")
async def put_profile(profileId: int, body: ProfileIn, user: User = Depends(security.require(d.ADMINISTRATOR)),
                      db: Session = Depends(get_db)):
    p = db.get(SettingProfile, profileId)
    if p is None:
        raise ApiError(404, "PROFILE_NOT_FOUND", "Profil nastaw nie istnieje.")
    _apply_profile(db, p, body)
    history.log(db, d.EV_KONFIGURACJA, f"Zmieniono profil nastaw „{p.name}” ({p.temperature:g} °C)", user=user)
    db.commit()
    return profile_dto(db, p)


@router.delete("/setting-profiles/{profileId}", status_code=204, summary="Usuwa profil nastaw")
async def delete_profile(profileId: int, user: User = Depends(security.require(d.ADMINISTRATOR)),
                         db: Session = Depends(get_db)):
    p = db.get(SettingProfile, profileId)
    if p is None:
        raise ApiError(404, "PROFILE_NOT_FOUND", "Profil nastaw nie istnieje.")
    if p.is_default:
        raise ApiError(409, "PROFILE_IS_DEFAULT", "Nie można usunąć profilu domyślnego.")
    db.query(Room).filter(Room.default_profile_id == p.id).update({"default_profile_id": None})
    db.query(SchedulePeriod).filter(SchedulePeriod.profile_id == p.id).update({"profile_id": None})
    name = p.name
    db.delete(p)
    history.log(db, d.EV_KONFIGURACJA, f"Usunięto profil nastaw „{name}”", user=user)
    db.commit()
