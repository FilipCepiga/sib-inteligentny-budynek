"""Konta użytkowników i uprawnienia (UC-10)."""
from typing import Literal, Optional

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from .. import security
from .. import domain as d
from ..db import get_db
from ..errors import ApiError
from ..models import Unit, User
from ..services import history
from .auth import user_dto

router = APIRouter(tags=["Konta użytkowników"])
ADMIN = security.require(d.ADMINISTRATOR)


class UserIn(BaseModel):
    login: str = Field(min_length=3, max_length=60, pattern=r"^[A-Za-z0-9._-]+$")
    password: Optional[str] = Field(default=None, min_length=8, max_length=200)
    fullName: str = Field(min_length=1, max_length=200)
    email: str = Field(default="", max_length=200)
    role: Literal["OPERATOR", "ADMINISTRATOR", "NAJEMCA"]
    active: bool = True
    station: Optional[str] = Field(default=None, max_length=100)
    scope: Optional[str] = Field(default=None, max_length=100)
    company: Optional[str] = Field(default=None, max_length=200)
    phone: Optional[str] = Field(default=None, max_length=40)
    unitId: Optional[int] = None


def _apply(db: Session, u: User, body: UserIn) -> None:
    if body.role == d.NAJEMCA:
        if body.unitId is None or db.get(Unit, body.unitId) is None:
            raise ApiError(400, "UNIT_REQUIRED", "Konto najemcy musi być przypisane do lokalu.")
    other = db.query(User).filter(User.login == body.login, User.id != (u.id or -1)).first()
    if other is not None:
        raise ApiError(409, "LOGIN_TAKEN", "Login jest już zajęty.")
    u.login, u.full_name, u.email, u.role, u.active = body.login, body.fullName, body.email, body.role, body.active
    u.station = body.station if body.role == d.OPERATOR else None
    u.scope = body.scope if body.role == d.ADMINISTRATOR else None
    u.company = body.company if body.role == d.NAJEMCA else None
    u.phone = body.phone
    u.unit_id = body.unitId if body.role == d.NAJEMCA else None
    if body.password:
        u.password_hash = security.hash_password(body.password)
        u.failed_attempts, u.locked_until = 0, None


@router.get("/users", summary="Konta użytkowników")
async def list_users(_u: User = Depends(ADMIN), db: Session = Depends(get_db)):
    return [{**user_dto(u), "locked": bool(u.locked_until)} for u in db.query(User).order_by(User.role, User.login).all()]


@router.post("/users", status_code=201, summary="Zakłada konto")
async def add_user(body: UserIn, admin: User = Depends(ADMIN), db: Session = Depends(get_db)):
    if not body.password:
        raise ApiError(400, "PASSWORD_REQUIRED", "Hasło jest wymagane (min. 8 znaków).")
    u = User(login=body.login, password_hash="", full_name=body.fullName, role=body.role)
    _apply(db, u, body)
    db.add(u)
    db.flush()
    history.log(db, d.EV_KONFIGURACJA, f"Założono konto {u.login} ({u.role})", user=admin)
    db.commit()
    return user_dto(u)


@router.put("/users/{userId}", summary="Zmienia konto (rola, aktywność, hasło)")
async def put_user(userId: int, body: UserIn, admin: User = Depends(ADMIN), db: Session = Depends(get_db)):
    u = db.get(User, userId)
    if u is None:
        raise ApiError(404, "USER_NOT_FOUND", "Konto nie istnieje.")
    if u.id == admin.id and (body.role != d.ADMINISTRATOR or not body.active):
        raise ApiError(409, "CANNOT_DEMOTE_SELF", "Nie można odebrać sobie uprawnień administratora.")
    _apply(db, u, body)
    history.log(db, d.EV_KONFIGURACJA, f"Zmieniono konto {u.login} ({u.role}, "
                                       f"{'aktywne' if u.active else 'nieaktywne'})", user=admin)
    db.commit()
    return user_dto(u)


@router.delete("/users/{userId}", status_code=204, summary="Usuwa konto")
async def delete_user(userId: int, admin: User = Depends(ADMIN), db: Session = Depends(get_db)):
    u = db.get(User, userId)
    if u is None:
        raise ApiError(404, "USER_NOT_FOUND", "Konto nie istnieje.")
    if u.id == admin.id:
        raise ApiError(409, "CANNOT_DELETE_SELF", "Nie można usunąć własnego konta.")
    login = u.login
    db.delete(u)
    history.log(db, d.EV_KONFIGURACJA, f"Usunięto konto {login}", user=admin)
    db.commit()
