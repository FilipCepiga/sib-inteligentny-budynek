"""Numeracja obiektów (Alarm.id, PolecenieSterowania.id)."""
import re
import unicodedata

from sqlalchemy.orm import Session

from ..models import Counter


def next_number(db: Session, name: str) -> int:
    c = db.get(Counter, name)
    if c is None:
        c = Counter(name=name, value=0)
        db.add(c)
    c.value += 1
    db.flush()
    return c.value


def slug(text: str) -> str:
    text = text.replace("ł", "l").replace("Ł", "L")
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    text = re.sub(r"[^a-zA-Z0-9]+", "-", text).strip("-").lower()
    return text or "x"
