"""POST /auth/login, POST /auth/logout, GET /users/me (US-1)."""
from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from .. import config, security
from ..db import get_db
from ..models import User

router = APIRouter(tags=["Uwierzytelnianie"])


class LoginIn(BaseModel):
    login: str = Field(min_length=1, max_length=60)
    password: str = Field(min_length=1, max_length=200)


def user_dto(u: User) -> dict:
    return {
        "userId": u.id, "login": u.login, "fullName": u.full_name, "email": u.email, "role": u.role,
        "active": u.active, "station": u.station, "scope": u.scope, "company": u.company, "phone": u.phone,
        "unit": {"unitId": u.unit.id, "number": u.unit.number, "name": u.unit.name} if u.unit else None,
    }


@router.post("/auth/login", summary="Logowanie; zwraca token JWT, rolę i dane użytkownika")
async def login(body: LoginIn, db: Session = Depends(get_db)):
    user = security.login(db, body.login.strip(), body.password)
    return {"token": security.create_token(user), "role": user.role, "user": user_dto(user),
            "idleTimeoutMin": config.IDLE_TIMEOUT_MIN}


@router.post("/auth/logout", status_code=204, summary="Wylogowanie (unieważnia token)")
async def logout(request: Request, _user: User = Depends(security.current_user)):
    security.revoke(getattr(request.state, "jti", ""))


@router.get("/users/me", summary="Dane zalogowanego użytkownika i jego uprawnienia")
async def me(user: User = Depends(security.current_user)):
    return user_dto(user)
