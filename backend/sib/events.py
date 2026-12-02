"""Komponent „Kanał zdarzeń” (interfejs I2, WebSocket, rozdz. 4.5.6).

Zdarzenia są rozsyłane po zakończeniu bieżącej operacji (call_soon), czyli po
zatwierdzeniu transakcji – konsola nie pobierze nieaktualnych danych.
Najemca dostaje wyłącznie zdarzenia pomieszczeń swojego lokalu.
"""
import asyncio
import logging
from dataclasses import dataclass, field

from . import clock

log = logging.getLogger("sib.events")


@dataclass(eq=False)
class Client:
    queue: asyncio.Queue
    room_ids: set[int] | None = None          # None = wszystkie (operator, administrator)
    alarms: bool = True
    meta: dict = field(default_factory=dict)


class Hub:
    def __init__(self) -> None:
        self.clients: set[Client] = set()
        self._loop: asyncio.AbstractEventLoop | None = None

    def bind(self, loop: asyncio.AbstractEventLoop) -> None:
        self._loop = loop

    def emit(self, type_: str, data: dict, room_id: int | None = None) -> None:
        msg = {"type": type_, "time": clock.iso(clock.now()), "data": data}
        if self._loop is not None and self._loop.is_running():
            self._loop.call_soon(self._dispatch, msg, room_id)
        else:
            self._dispatch(msg, room_id)

    def _dispatch(self, msg: dict, room_id: int | None) -> None:
        is_alarm = msg["type"].startswith("alarm.")
        for c in list(self.clients):
            if c.room_ids is not None:
                if is_alarm and not c.alarms:
                    continue
                if room_id is None or room_id not in c.room_ids:
                    continue
            try:
                c.queue.put_nowait(msg)
            except asyncio.QueueFull:
                log.warning("Kolejka klienta pełna – zdarzenie pominięte")


hub = Hub()
