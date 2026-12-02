"""Komponent „Uwierzytelnianie”: hasła, tokeny JWT, role i kontrola dostępu."""
import hashlib
import hmac
import os
import secrets
from datetime import datetime, timedelta, timezone

import jwt
from fastapi import Depends, Request
from sqlalchemy.orm import Session

from . import clock, config
from . import domain as d
from .db import get_db
from .errors import ApiError
from .models import Room, User

_ITER = 200_000


def hash_password(password: str) -> str:
    salt = os.urandom(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, _ITER)
    return f"pbkdf2_sha256${_ITER}${salt.hex()}${dk.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        _alg, iters, salt, digest = stored.split("$")
        dk = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), int(iters))
        return hmac.compare_digest(dk.hex(), digest)
    except ValueError:
        return False


# jti → chwila ostatniej aktywności (US-1: wylogowanie po 30 min bezczynności)
_last_seen: dict[str, datetime] = {}
_revoked: set[str] = set()


def create_token(user: User) -> str:
    jti = secrets.token_hex(12)
    now = datetime.now(timezone.utc)
    payload = {"sub": str(user.id), "role": user.role, "jti": jti,
               "iat": now, "exp": now + timedelta(hours=config.TOKEN_HOURS)}
    _last_seen[jti] = now
    return jwt.encode(payload, config.JWT_SECRET, algorithm="HS256")


def revoke(jti: str) -> None:
    _revoked.add(jti)
    _last_seen.pop(jti, None)


def decode_token(token: str, touch: bool = True) -> dict:
    try:
        payload = jwt.decode(token, config.JWT_SECRET, algorithms=["HS256"])
    except jwt.PyJWTError:
        raise ApiError(401, "UNAUTHORIZED", "Brak tokenu, token nieważny lub wygasły.")
    jti = payload.get("jti", "")
    if jti in _revoked:
        raise ApiError(401, "UNAUTHORIZED", "Sesja została zakończona.")
    now = datetime.now(timezone.utc)
    last = _last_seen.get(jti, now)  # po restarcie serwera sesja liczona od nowa
    if now - last > timedelta(minutes=config.IDLE_TIMEOUT_MIN):
        revoke(jti)
        raise ApiError(401, "SESSION_EXPIRED", "Sesja wygasła po 30 minutach bezczynności.")
    if touch:
        _last_seen[jti] = now
    return payload


def _token_from_request(request: Request) -> str | None:
    auth = request.headers.get("authorization", "")
    if auth.lower().startswith("bearer "):
        return auth[7:].strip()
    return request.query_params.get("token")  # tylko dla obrazów rzutu i WebSocket


async def current_user(request: Request, db: Session = Depends(get_db)) -> User:
    token = _token_from_request(request)
    if not token:
        raise ApiError(401, "UNAUTHORIZED", "Brak tokenu, token nieważny lub wygasły.")
    payload = decode_token(token)
    user = db.get(User, int(payload["sub"]))
    if user is None or not user.active:
        raise ApiError(401, "UNAUTHORIZED", "Konto jest nieaktywne.")
    request.state.jti = payload.get("jti")
    return user


def require(*roles: str):
    async def _dep(user: User = Depends(current_user)) -> User:
        if user.role not in roles:
            raise ApiError(403, "FORBIDDEN_ROLE", "Brak uprawnień do tej operacji.")
        return user
    return _dep


def check_room_access(user: User, room: Room) -> None:
    """Najemca – tylko pomieszczenia własnego lokalu (US-1, 4.5.3)."""
    if user.role == d.NAJEMCA and (user.unit_id is None or room.unit_id != user.unit_id):
        raise ApiError(403, "FORBIDDEN_UNIT", "Pomieszczenie nie należy do Twojego lokalu.")


def login(db: Session, login_: str, password: str) -> User:
    user = db.query(User).filter(User.login == login_).one_or_none()
    now = clock.now()
    bad = ApiError(401, "INVALID_CREDENTIALS", "Nieprawidłowy login lub hasło.")
    if user is None:
        raise bad
    if user.locked_until and user.locked_until > now:
        raise ApiError(423, "ACCOUNT_LOCKED",
                       f"Konto zablokowane do {user.locked_until.strftime('%H:%M')} po {config.LOCK_ATTEMPTS} "
                       "nieudanych próbach logowania.", {"lockedUntil": clock.iso(user.locked_until)})
    if not verify_password(password, user.password_hash):
        user.failed_attempts += 1
        if user.failed_attempts >= config.LOCK_ATTEMPTS:
            user.failed_attempts = 0
            user.locked_until = now + timedelta(minutes=config.LOCK_MINUTES)
        db.commit()
        raise bad
    if not user.active:
        raise ApiError(403, "ACCOUNT_INACTIVE", "Konto jest nieaktywne.")
    user.failed_attempts = 0
    user.locked_until = None
    db.commit()
    return user
