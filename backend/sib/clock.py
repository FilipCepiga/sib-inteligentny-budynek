"""Aktor „Czas” – zegar systemu w strefie czasowej budynku.

Przesunięcie (offset) służy wyłącznie do demonstracji (symulator): pozwala
pokazać pracę poza godzinami pracy bez czekania do nocy.
"""
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

_tz = ZoneInfo("Europe/Warsaw")
_offset = timedelta(0)


def tz() -> ZoneInfo:
    return _tz


def set_timezone(name: str) -> None:
    global _tz
    try:
        _tz = ZoneInfo(name)
    except Exception:  # nieznana strefa – zostaje poprzednia
        pass


def now() -> datetime:
    return datetime.now(_tz) + _offset


def set_offset(minutes: int) -> None:
    global _offset
    _offset = timedelta(minutes=minutes)


def offset_minutes() -> int:
    return int(_offset.total_seconds() // 60)


def iso(dt: datetime | None) -> str | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=_tz)
    return dt.astimezone(_tz).isoformat(timespec="seconds")


def parse(value: str) -> datetime:
    dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=_tz)
    return dt.astimezone(_tz)
