"""Brama urządzeń – symulator (komponent „Brama urządzeń”, rozdz. 4.2).

Zastępuje rzeczywiste czujniki i siłowniki: modeluje temperaturę pomieszczeń,
obecność osób, dym, oświetlenie i zawory ogrzewania. Z serwerem rozmawia wyłącznie
komunikatami MQTT z rozdz. 4.5.7 (odczyt, polecenie, potwierdzenie), więc ten sam
kod działa wbudowany w serwer (wewnętrzna szyna) i jako osobny proces z brokerem.
Metody set_smoke / trigger_motion / set_offline służą do demonstracji scenariuszy.
"""
import asyncio
import logging
import random
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Callable

log = logging.getLogger("sib.gateway")

CONFIG_TOPIC = "sib/konfiguracja/urzadzenia"
OUTSIDE_TEMP = 5.0
SENSOR_KINDS = ("TEMPERATURA", "RUCH", "DYM")


@dataclass
class SimRoom:
    key: str
    office: bool
    temp: float
    smoke: bool = False
    occupied: bool = False
    forced_until: datetime | None = None
    next_change: float = 0.0


@dataclass
class SimDevice:
    id: str
    kind: str
    topic: str
    room_key: str
    period: int
    offline: bool = False
    next_pub: float = 0.0
    on: bool = False
    brightness: int = 0
    setpoint: float | None = None
    valve: int = 0


class GatewaySimulator:
    def __init__(self, bus, now: Callable[[], datetime], seed: int | None = None) -> None:
        self.bus = bus
        self.now = now
        self.rng = random.Random(seed)
        self.devices: dict[str, SimDevice] = {}
        self.rooms: dict[str, SimRoom] = {}
        self._t = 0.0
        self._task: asyncio.Task | None = None
        self._loop: asyncio.AbstractEventLoop | None = None

    # ------------------------------------------------------------ cykl pracy
    def start(self, loop: asyncio.AbstractEventLoop) -> None:
        self._loop = loop
        self.bus.subscribe(CONFIG_TOPIC, self._on_config)
        self.bus.subscribe("#", self._on_any)
        self._task = loop.create_task(self._run())

    def stop(self) -> None:
        if self._task:
            self._task.cancel()

    async def _run(self) -> None:
        while True:
            await asyncio.sleep(1)
            try:
                self.step(1.0)
            except Exception:
                log.exception("Błąd kroku symulacji")

    def _on_config(self, _topic: str, payload: dict) -> None:
        new: dict[str, SimDevice] = {}
        for item in payload.get("devices", []):
            old = self.devices.get(item["deviceId"])
            dev = SimDevice(id=item["deviceId"], kind=item["kind"], topic=item["topic"], room_key=item["roomKey"],
                            period=int(item.get("readPeriod") or 15))
            if old is not None:
                for f in ("offline", "next_pub", "on", "brightness", "setpoint", "valve"):
                    setattr(dev, f, getattr(old, f))
            else:
                st = item.get("state") or {}
                dev.on = bool(st.get("on", False))
                dev.brightness = int(st.get("brightness") or 0)
                dev.setpoint = st.get("setpoint")
                dev.valve = int(st.get("valveOpening") or 0)
                dev.next_pub = self._t + self.rng.uniform(0.5, min(dev.period, 5))
            new[dev.id] = dev
            if dev.room_key not in self.rooms:
                self.rooms[dev.room_key] = SimRoom(key=dev.room_key, office=bool(item.get("office")),
                                                   temp=round(self.rng.uniform(18.6, 21.4), 2))
        self.devices = new
        log.info("Brama: wczytano konfigurację – %d urządzeń", len(new))

    def step(self, dt: float) -> None:
        self._t += dt
        now = self.now()
        self._occupancy(now)
        heat_by_room: dict[str, SimDevice] = {d.room_key: d for d in self.devices.values() if d.kind == "OGRZEWANIE"}
        for key, room in self.rooms.items():
            heater = heat_by_room.get(key)
            if heater is not None:
                if heater.on and heater.setpoint is not None:
                    heater.valve = max(0, min(100, int(round((heater.setpoint - room.temp) * 60))))
                else:
                    heater.valve = 0
            valve = heater.valve if heater else 0
            room.temp += (OUTSIDE_TEMP - room.temp) * 0.0004 * dt + valve / 100 * 0.010 * dt
        for dev in self.devices.values():
            if not dev.offline and self._t >= dev.next_pub:
                self._publish_reading(dev)

    def _occupancy(self, now: datetime) -> None:
        work = now.weekday() < 5 and 8 <= now.hour < 17
        for room in self.rooms.values():
            if room.forced_until is not None:
                if now < room.forced_until:
                    room.occupied = True
                    continue
                room.forced_until = None
                room.occupied = False
                room.next_change = self._t + self.rng.uniform(30, 120)
            if self._t >= room.next_change:
                p = (0.7 if room.office else 0.3) if work else 0.0
                room.occupied = self.rng.random() < p
                room.next_change = self._t + self.rng.uniform(60, 300)

    # ------------------------------------------------------------ komunikaty
    def _reading(self, dev: SimDevice) -> dict:
        room = self.rooms.get(dev.room_key)
        msg = {"deviceId": dev.id, "measuredAt": self.now().isoformat(timespec="seconds")}
        if dev.kind == "TEMPERATURA":
            msg.update(value=round((room.temp if room else 20.0) + self.rng.gauss(0, 0.04), 1), unit="°C")
        elif dev.kind == "RUCH":
            msg.update(value=1 if room and room.occupied else 0, unit=None)
        elif dev.kind == "DYM":
            msg.update(value=1 if room and room.smoke else 0, unit=None)
        elif dev.kind == "OŚWIETLENIE":
            msg.update(value=dev.brightness if dev.on else 0, unit="%",
                       state={"on": dev.on, "brightness": dev.brightness})
        else:
            msg.update(value=dev.valve, unit="%",
                       state={"on": dev.on, "setpoint": dev.setpoint, "valveOpening": dev.valve})
        return msg

    def _publish_reading(self, dev: SimDevice) -> None:
        self.bus.publish(f"{dev.topic}/odczyt", self._reading(dev))
        dev.next_pub = self._t + dev.period

    def _on_any(self, topic: str, payload: dict) -> None:
        if topic.endswith("/polecenie"):
            self._on_command(topic, payload)

    def _on_command(self, _topic: str, payload: dict) -> None:
        dev = self.devices.get(str(payload.get("deviceId")))
        if dev is None or dev.offline:
            return  # brak odpowiedzi urządzenia – serwer uzna polecenie za niepotwierdzone
        delay = self.rng.uniform(0.15, 0.5)
        if self._loop is not None:
            self._loop.call_later(delay, self._execute, dev, payload)
        else:
            self._execute(dev, payload)

    def _execute(self, dev: SimDevice, payload: dict) -> None:
        if dev.offline:
            return
        action, value = payload.get("action"), payload.get("value")
        if action == "ODCZYT":
            self._publish_reading(dev)
            return
        result, error = "WYKONANO", None
        if dev.kind == "OŚWIETLENIE":
            if action == "WŁĄCZ":
                dev.on = True
                dev.brightness = int(value) if value is not None else (dev.brightness or 80)
            elif action == "WYŁĄCZ":
                dev.on = False
            elif action == "USTAW" and value is not None:
                dev.brightness = max(0, min(100, int(value)))
                dev.on = dev.brightness > 0
            else:
                result, error = "BŁĄD", "nieobsługiwana akcja"
        elif dev.kind == "OGRZEWANIE":
            if action == "WŁĄCZ":
                dev.on = True
            elif action == "WYŁĄCZ":
                dev.on = False
                dev.valve = 0
            elif action == "USTAW" and value is not None:
                dev.setpoint = float(value)
            else:
                result, error = "BŁĄD", "nieobsługiwana akcja"
        else:
            result, error = "BŁĄD", "czujnik nie przyjmuje poleceń sterowania"
        self.bus.publish(f"{dev.topic}/potwierdzenie", {
            "commandId": payload.get("commandId"), "result": result,
            "executedAt": self.now().isoformat(timespec="seconds"), "error": error,
        })
        if result == "WYKONANO":
            self._publish_reading(dev)

    # ------------------------------------------------------------ demonstracja
    def _room_devices(self, room_key: str, kind: str) -> list[SimDevice]:
        return [d for d in self.devices.values() if d.room_key == room_key and d.kind == kind]

    def set_smoke(self, room_key: str, on: bool) -> None:
        room = self.rooms.get(room_key)
        if room is None:
            raise KeyError(room_key)
        room.smoke = on
        for dev in self._room_devices(room_key, "DYM"):
            if not dev.offline:
                self._publish_reading(dev)

    def trigger_motion(self, room_key: str, seconds: int = 120) -> None:
        room = self.rooms.get(room_key)
        if room is None:
            raise KeyError(room_key)
        room.forced_until = self.now() + timedelta(seconds=seconds)
        room.occupied = True
        for dev in self._room_devices(room_key, "RUCH"):
            if not dev.offline:
                self._publish_reading(dev)

    def set_temperature(self, room_key: str, value: float) -> None:
        room = self.rooms.get(room_key)
        if room is None:
            raise KeyError(room_key)
        room.temp = value
        for dev in self._room_devices(room_key, "TEMPERATURA"):
            if not dev.offline:
                self._publish_reading(dev)

    def set_offline(self, device_id: str, offline: bool) -> None:
        dev = self.devices[device_id]
        dev.offline = offline
        if not offline:
            self._publish_reading(dev)

    def status(self) -> dict:
        return {
            "devices": len(self.devices),
            "offline": sorted(d.id for d in self.devices.values() if d.offline),
            "rooms": {k: {"temp": round(r.temp, 2), "smoke": r.smoke, "occupied": r.occupied,
                          "forcedMotion": r.forced_until is not None} for k, r in self.rooms.items()},
        }
