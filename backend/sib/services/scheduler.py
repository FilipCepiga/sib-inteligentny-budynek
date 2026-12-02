"""Komponent „Harmonogram zadań” (aktor Czas).

Odliczanie czasu reakcji T, kontrola łączności, przeterminowane polecenia,
automatyka harmonogramów i powrót z trybu manualnego. Działa na serwerze
niezależnie od tego, czy konsola operatora jest otwarta (rozdz. 4.1).
"""
import asyncio
import logging

from .. import clock
from ..db import session_scope
from . import alarms, control, monitoring

log = logging.getLogger("sib.scheduler")


def _run(name: str, fn) -> None:
    try:
        with session_scope() as db:
            fn(db)
    except Exception:
        log.exception("Zadanie czasowe %s zakończone błędem", name)


async def run() -> None:
    tick = 0
    while True:
        await asyncio.sleep(1)
        tick += 1
        _run("czas reakcji T", lambda db: alarms.check_deadlines(db, clock.now()))
        if tick % 5 == 0:
            _run("łączność", monitoring.check_connectivity)
            _run("polecenia bez potwierdzenia", control.sweep_timeouts)
            _run("automatyka", control.automation_tick)
