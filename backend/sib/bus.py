"""Komunikaty urządzeń (interfejs I3) – szyna publikuj/subskrybuj.

`MqttBus` łączy się z brokerem MQTT (Eclipse Mosquitto) – konfiguracja docelowa.
`InMemoryBus` ma ten sam interfejs i semantykę tematów (+, #, retain) i służy
do uruchomienia systemu bez brokera, razem z wbudowanym symulatorem bramy.
Treść komunikatów to JSON (rozdz. 4.5.7) w obu wariantach.
"""
import asyncio
import json
import logging
from typing import Callable

log = logging.getLogger("sib.bus")
Handler = Callable[[str, dict], None]


def topic_matches(pattern: str, topic: str) -> bool:
    p, t = pattern.split("/"), topic.split("/")
    for i, seg in enumerate(p):
        if seg == "#":
            return True
        if i >= len(t) or (seg != "+" and seg != t[i]):
            return False
    return len(p) == len(t)


class Bus:
    def __init__(self) -> None:
        self._subs: list[tuple[str, Handler]] = []
        self._loop: asyncio.AbstractEventLoop | None = None

    def start(self, loop: asyncio.AbstractEventLoop) -> None:
        self._loop = loop

    def stop(self) -> None:
        pass

    def _dispatch(self, topic: str, payload: dict) -> None:
        for pattern, handler in list(self._subs):
            if topic_matches(pattern, topic):
                try:
                    handler(topic, payload)
                except Exception:
                    log.exception("Błąd obsługi komunikatu %s", topic)

    def subscribe(self, pattern: str, handler: Handler) -> None:
        raise NotImplementedError

    def publish(self, topic: str, payload: dict, retain: bool = False) -> None:
        raise NotImplementedError


class InMemoryBus(Bus):
    def __init__(self) -> None:
        super().__init__()
        self._retained: dict[str, dict] = {}

    def subscribe(self, pattern: str, handler: Handler) -> None:
        self._subs.append((pattern, handler))
        for topic, payload in self._retained.items():
            if topic_matches(pattern, topic):
                self._schedule(lambda t=topic, p=payload: handler(t, p))

    def publish(self, topic: str, payload: dict, retain: bool = False) -> None:
        data = json.loads(json.dumps(payload, default=str))  # jak przez sieć: kopia JSON
        if retain:
            self._retained[topic] = data
        self._schedule(lambda: self._dispatch(topic, data))

    def _schedule(self, fn) -> None:
        if self._loop is not None and self._loop.is_running():
            self._loop.call_soon(fn)
        else:
            fn()


class MqttBus(Bus):
    def __init__(self, host: str, port: int, client_id: str) -> None:
        super().__init__()
        import paho.mqtt.client as mqtt  # zależność potrzebna tylko w trybie z brokerem

        self._client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=client_id)
        self._host, self._port = host, port
        self._client.on_connect = self._on_connect
        self._client.on_message = self._on_message

    def start(self, loop: asyncio.AbstractEventLoop) -> None:
        super().start(loop)
        self._client.connect_async(self._host, self._port, keepalive=30)
        self._client.loop_start()

    def stop(self) -> None:
        self._client.loop_stop()
        self._client.disconnect()

    def _on_connect(self, client, _userdata, _flags, reason_code, _props=None):
        log.info("Połączono z brokerem MQTT %s:%s (%s)", self._host, self._port, reason_code)
        for pattern, _ in self._subs:
            client.subscribe(pattern, qos=1)

    def _on_message(self, _client, _userdata, msg):
        try:
            payload = json.loads(msg.payload.decode("utf-8"))
        except ValueError:
            log.warning("Niepoprawny JSON w temacie %s", msg.topic)
            return
        if self._loop is not None:
            self._loop.call_soon_threadsafe(self._dispatch, msg.topic, payload)

    def subscribe(self, pattern: str, handler: Handler) -> None:
        self._subs.append((pattern, handler))
        if self._client.is_connected():
            self._client.subscribe(pattern, qos=1)

    def publish(self, topic: str, payload: dict, retain: bool = False) -> None:
        self._client.publish(topic, json.dumps(payload, default=str, ensure_ascii=False), qos=1, retain=retain)
