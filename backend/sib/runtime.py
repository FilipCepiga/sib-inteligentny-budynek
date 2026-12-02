"""Obiekty działające przez cały czas pracy serwera (ustawiane przy starcie w main.py)."""
from typing import TYPE_CHECKING, Optional

from .bus import Bus, InMemoryBus

if TYPE_CHECKING:
    from .gateway.simulator import GatewaySimulator

bus: Bus = InMemoryBus()
gateway: Optional["GatewaySimulator"] = None
