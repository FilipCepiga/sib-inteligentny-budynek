"""Brama urządzeń jako osobny program (węzeł „komputer przemysłowy na kondygnacji”, Rys. 18).

Uruchomienie:  SIB_MQTT_HOST=localhost python -m sib.gateway
Brama pobiera listę urządzeń z tematu sib/konfiguracja/urzadzenia (komunikat
zachowany – retained), publikuje odczyty i wykonuje polecenia serwera.
"""
import asyncio
import logging
import os
from datetime import datetime
from zoneinfo import ZoneInfo

from ..bus import MqttBus
from .simulator import GatewaySimulator


async def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    tz = ZoneInfo(os.getenv("SIB_TZ", "Europe/Warsaw"))
    host = os.getenv("SIB_MQTT_HOST", "localhost")
    port = int(os.getenv("SIB_MQTT_PORT", "1883"))
    bus = MqttBus(host, port, client_id=os.getenv("SIB_GATEWAY_ID", "brama-k0"))
    loop = asyncio.get_running_loop()
    bus.start(loop)
    GatewaySimulator(bus, lambda: datetime.now(tz)).start(loop)
    await asyncio.Event().wait()


if __name__ == "__main__":
    asyncio.run(main())
