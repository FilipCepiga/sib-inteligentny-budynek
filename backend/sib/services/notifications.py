"""Komponent „Powiadomienia” (UC-04, US-3; interfejs I4, rozdz. 4.5.8).

Wysyłka na adres kontaktu w kanale o najwyższym priorytecie; przy błędzie lub braku
odpowiedzi – próba w kanale o kolejnym priorytecie. Dostawca zewnętrzny jest
wywoływany przez HTTP (SIB_NOTIFY_URL) albo symulowany (tryb lokalny / demonstracja).
"""
import json
import secrets
import urllib.error
import urllib.request
from collections import deque
from datetime import datetime

from sqlalchemy.orm import Session

from .. import clock, config
from .. import domain as d
from ..events import hub
from ..models import Alarm, Building, Contact, ContactAddress, Notification, NotificationRule, User
from . import history

PROVIDER_CHANNEL = {d.SMS: "SMS", d.EMAIL: "EMAIL", d.TELEFON: "VOICE"}


class SimulatedProvider:
    """Symulowany system powiadamiania: przyjmuje wiadomości i pozwala wywołać awarię kanału."""
    name = "symulowany"

    def __init__(self) -> None:
        self.down_types: set[str] = set()
        self.failing_addresses: set[str] = set()
        self.outbox: deque = deque(maxlen=200)

    def send(self, channel_type: str, to: str, text: str) -> tuple[str, str | None]:
        if channel_type in self.down_types:
            return d.BRAK_ODPOWIEDZI, "Brak odpowiedzi systemu powiadamiania"
        if to.strip() in self.failing_addresses:
            return d.BLAD, "Adres odrzucony przez system powiadamiania"
        msg_id = "msg-" + secrets.token_hex(3)
        self.outbox.appendleft({"messageId": msg_id, "channel": PROVIDER_CHANNEL[channel_type], "to": to,
                                "text": text, "acceptedAt": clock.iso(clock.now())})
        return d.PRZYJETE, None


class HttpProvider:
    """POST https://{dostawca}/v1/messages → 202 Accepted = potwierdzenie wysłania."""
    name = "http"

    def __init__(self, base_url: str) -> None:
        self.url = base_url.rstrip("/") + "/v1/messages"

    def send(self, channel_type: str, to: str, text: str) -> tuple[str, str | None]:
        body = json.dumps({"channel": PROVIDER_CHANNEL[channel_type], "to": to, "text": text}).encode()
        req = urllib.request.Request(self.url, data=body, method="POST",
                                     headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=config.NOTIFY_TIMEOUT_S) as resp:
                if resp.status == 202:
                    return d.PRZYJETE, None
                return d.BLAD, f"HTTP {resp.status}"
        except urllib.error.HTTPError as e:
            return d.BLAD, f"HTTP {e.code}"
        except (urllib.error.URLError, TimeoutError) as e:
            return d.BRAK_ODPOWIEDZI, str(e)


provider = HttpProvider(config.NOTIFY_URL) if config.NOTIFY_URL else SimulatedProvider()


def rule_for(db: Session, alarm_type: str) -> NotificationRule | None:
    return db.query(NotificationRule).filter(NotificationRule.alarm_type == alarm_type).one_or_none()


def sorted_addresses(contact: Contact) -> list[ContactAddress]:
    return sorted([a for a in contact.addresses if a.channel.active], key=lambda a: (a.channel.priority, a.id))


def fallback_phone(contact: Contact) -> str | None:
    for a in sorted(contact.addresses, key=lambda a: a.channel.priority):
        if a.channel.type in (d.TELEFON, d.SMS):
            return a.address
    return None


def channel_dto(ch) -> dict:
    return {"channelId": ch.id, "name": ch.name, "type": ch.type, "priority": ch.priority, "active": ch.active}


def recipients(db: Session, alarm: Alarm) -> list[dict]:
    rule = rule_for(db, alarm.type)
    out = []
    for c in (rule.contacts if rule else []):
        addrs = sorted_addresses(c)
        first = addrs[0] if addrs else None
        out.append({
            "contactId": c.id, "name": c.name, "serviceType": c.service_type,
            "address": first.address if first else None,
            "channel": channel_dto(first.channel) if first else None,
            "otherChannels": [{"address": a.address, "channel": channel_dto(a.channel)} for a in addrs[1:]],
            "available": first is not None, "selected": first is not None,
        })
    return out


def build_text(db: Session, alarm: Alarm, note: str | None) -> str:
    building = db.query(Building).first()
    label = d.ALARM_LABEL.get(alarm.type, alarm.type).upper()
    room = alarm.room
    if room is not None:
        unit = room.unit.number if room.unit else "część wspólna"
        where = f"{room.floor.name}, {unit}, pom. {room.number} ({room.name})"
    else:
        where = alarm.location
    text = f"ALARM {label}: {building.name if building else 'budynek'}, {where}, wykryto {alarm.detected_at:%H:%M}."
    if alarm.device_id:
        text += f" Urządzenie {alarm.device_id}."
    if note:
        text += f" {note.strip()}"
    return text


def send_one(db: Session, alarm: Alarm, contact: Contact, text: str, automatic: bool, now: datetime) -> Notification:
    attempts = []
    delivered_addr = None
    for addr in sorted_addresses(contact):
        result, error = provider.send(addr.channel.type, addr.address, text)
        attempts.append({"channel": addr.channel.name, "type": addr.channel.type, "address": addr.address,
                         "result": result, "error": error})
        if result == d.PRZYJETE:
            delivered_addr = addr
            break
    n = Notification(
        alarm_id=alarm.id, contact_id=contact.id, contact_name=contact.name,
        address_id=delivered_addr.id if delivered_addr else None,
        sent_to=({"channel": delivered_addr.channel.name, "type": delivered_addr.channel.type,
                  "address": delivered_addr.address} if delivered_addr else None),
        sent_at=clock.now(), text=text, automatic=automatic, delivered=delivered_addr is not None,
        attempts=attempts, fallback_phone=None if delivered_addr else fallback_phone(contact),
    )
    db.add(n)
    db.flush()
    return n


def notify(db: Session, alarm: Alarm, contact_ids: list[int], note: str | None,
           automatic: bool, user: User | None) -> list[Notification]:
    now = clock.now()
    alarm.state = d.PRZEKAZANY
    if automatic:
        alarm.auto_notified = True
    text = build_text(db, alarm, note)
    contacts = [db.get(Contact, cid) for cid in contact_ids]
    result = [send_one(db, alarm, c, text, automatic, now) for c in contacts if c is not None]
    summary = ", ".join(f"{n.contact_name} – {'wysłano' if n.delivered else 'NIE WYSŁANO'}" for n in result)
    who = "Automatyczne powiadomienie służb po upływie czasu reakcji" if automatic else "Powiadomiono służby"
    history.log(db, d.EV_ALARM, f"{who}: {summary or 'brak kontaktów'}", room=alarm.room, alarm_id=alarm.id,
                user=user, location=alarm.location)
    hub.emit("alarm.stateChanged", {"alarmId": alarm.id, "state": alarm.state,
                                    "changedBy": user.login if user else None, "automatic": automatic,
                                    "failed": sum(1 for n in result if not n.delivered)})
    return result


def notification_dto(n: Notification) -> dict:
    return {
        "notificationId": n.id, "contactId": n.contact_id, "contactName": n.contact_name,
        "sentTo": n.sent_to, "sentAt": clock.iso(n.sent_at), "automatic": n.automatic,
        "delivered": n.delivered, "attempts": n.attempts, "fallbackPhone": n.fallback_phone, "text": n.text,
    }


def test_address(db: Session, addr: ContactAddress, user: User) -> dict:
    """US-3: wiadomość testowa oznaczona „TEST – to nie jest alarm”; wpis KONFIGURACJA w historii."""
    building = db.query(Building).first()
    text = (f"TEST – to nie jest alarm. Wiadomość testowa systemu Inteligentny Budynek "
            f"({building.name if building else ''}) dla: {addr.contact.name}.")
    result, error = provider.send(addr.channel.type, addr.address, text)
    ok = result == d.PRZYJETE
    addr.test_state = "OK" if ok else "BŁĄD"
    addr.test_at = clock.now()
    addr.test_error = None if ok else f"{result}: {error}"
    history.log(db, d.EV_KONFIGURACJA,
                f"Test kanału {addr.channel.name} → {addr.address} ({addr.contact.name}): "
                f"{'wysłano' if ok else 'błąd – ' + (error or result)}", user=user, location="")
    return {"addressId": addr.id, "contactId": addr.contact_id, "channel": channel_dto(addr.channel),
            "address": addr.address, "result": "WYSŁANO" if ok else "BŁĄD", "error": addr.test_error,
            "testedAt": clock.iso(addr.test_at)}
