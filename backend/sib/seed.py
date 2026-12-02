"""Dane wdrożenia referencyjnego (rozdz. 1.1): biurowiec, 2 kondygnacje, 8 lokali, 30 pomieszczeń.

To dane konfiguracyjne, nie kod – w innym budynku administrator tworzy je w edytorze planu.
Uruchomienie:  python -m sib.seed --reset   (usuwa bazę i tworzy dane od nowa)
"""
import sys

from sqlalchemy.orm import Session

from . import clock
from . import domain as d
from .db import Base, SessionLocal, engine
from .models import (Building, Channel, Contact, ContactAddress, Device, Floor, NotificationRule, Room, Schedule,
                     SchedulePeriod, SettingProfile, Unit, User)
from .security import hash_password
from .services.configuration import make_device_identity

UNITS = [
    ("L1", "Biuro Rachunkowe Bilans"), ("L2", "Studio Projektowe Forma"),
    ("L3", "Agencja Reklamowa Pixel"), ("L4", "Fundacja Zielony Kraków"),
    ("L5", "Software House Kodex"), ("L6", "Gabinet Stomatologiczny Uśmiech"),
    ("L7", "Kancelaria Lex"), ("L8", "Biuro Tłumaczeń Lingua"),
]
NAMES3 = ["Biuro – open space", "Gabinet", "Sala konferencyjna"]
NAMES4 = ["Recepcja", "Biuro", "Gabinet", "Pokój socjalny"]
OFFICE_KINDS = [d.TEMPERATURA, d.RUCH, d.CZ_DYM, d.OSWIETLENIE, d.OGRZEWANIE]
SPOTS = [(0.22, 0.28), (0.5, 0.28), (0.78, 0.28), (0.33, 0.7), (0.67, 0.7)]


def _rect(x0, y0, x1, y1):
    return [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]


def _add_devices(db: Session, room: Room, kinds: list[str]) -> None:
    xs = [p[0] for p in room.polygon]
    ys = [p[1] for p in room.polygon]
    x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
    for kind, (fx, fy) in zip(kinds, SPOTS):
        dev_id, address = make_device_identity(db, room, kind)
        db.add(Device(
            id=dev_id, floor_id=room.floor_id, room_id=room.id, kind=kind, address=address,
            interface_type=d.INTERFEJS_DOMYSLNY[kind], x=round(x0 + (x1 - x0) * fx, 2), y=round(y0 + (y1 - y0) * fy, 2),
            read_period_s=d.OKRES_DOMYSLNY[kind], active=True,
            hold_s=120 if kind == d.RUCH else None, accuracy=0.2 if kind == d.TEMPERATURA else None,
            sensitivity=3 if kind == d.CZ_DYM else None,
        ))
        db.flush()


def seed(db: Session) -> None:
    b = Building(name="Biurowiec Kraków – Centrum", address="ul. Przykładowa 1, 30-001 Kraków",
                 timezone="Europe/Warsaw", config_activated_at=clock.now())
    db.add(b)
    db.flush()

    comfort = SettingProfile(name="Komfort", temperature=21.5, hysteresis=0.5, light_off_after_min=15)
    eco = SettingProfile(name="Ekonomia", temperature=17.0, hysteresis=1.0, light_off_after_min=5, is_default=True)
    db.add_all([comfort, eco])
    db.flush()

    work = Schedule(name="Godziny biurowe", kind=d.GODZINY_PRACY, periods=[
        SchedulePeriod(days=["PN", "WT", "ŚR", "CZ", "PT"], time_from="07:00", time_to="18:00", profile_id=comfort.id),
        SchedulePeriod(days=["SO"], time_from="09:00", time_to="14:00", profile_id=comfort.id),
    ])
    motion_office = Schedule(name="Dozwolony ruch – biura", kind=d.DOZWOLONY_RUCH, periods=[
        SchedulePeriod(days=["PN", "WT", "ŚR", "CZ", "PT"], time_from="06:00", time_to="21:00"),
        SchedulePeriod(days=["SO"], time_from="08:00", time_to="15:00"),
    ])
    motion_common = Schedule(name="Dozwolony ruch – części wspólne", kind=d.DOZWOLONY_RUCH, periods=[
        SchedulePeriod(days=list(d.DNI), time_from="06:00", time_to="22:00"),
    ])
    db.add_all([work, motion_office, motion_common])
    db.flush()

    units = {}
    for number, name in UNITS:
        u = Unit(building_id=b.id, number=number, name=name)
        db.add(u)
        units[number] = u
    db.flush()

    for fnum, fname, letters in ((0, "Parter", ("L1", "L2", "L3", "L4")), (1, "Piętro 1", ("L5", "L6", "L7", "L8"))):
        floor = Floor(building_id=b.id, number=fnum, name=fname, plan_width=40, plan_height=16, active=True)
        db.add(floor)
        db.flush()
        layout = [
            (letters[0], [(0, 0, 7, 7), (7, 0, 14, 7), (14, 0, 20, 7)]),
            (letters[1], [(20, 0, 25, 7), (25, 0, 30, 7), (30, 0, 35, 7), (35, 0, 40, 7)]),
            (letters[2], [(6, 9, 12, 16), (12, 9, 18, 16), (18, 9, 23, 16)]),
            (letters[3], [(23, 9, 29, 16), (29, 9, 35, 16), (35, 9, 40, 16)]),
        ]
        n = 0
        for unit_no, rects in layout:
            names = NAMES3 if len(rects) == 3 else NAMES4
            for rect, rname in zip(rects, names):
                n += 1
                room = Room(floor_id=floor.id, unit_id=units[unit_no].id, number=f"pok{n}", name=rname,
                            polygon=_rect(*rect), default_profile_id=eco.id, work_schedule_id=work.id,
                            motion_schedule_id=motion_office.id, active=True)
                db.add(room)
                db.flush()
                _add_devices(db, room, OFFICE_KINDS)
        for rect, rname, kinds in (((0, 7, 40, 9), "Korytarz", [d.TEMPERATURA, d.RUCH, d.CZ_DYM, d.OSWIETLENIE]),
                                   ((0, 9, 6, 16), "Klatka schodowa", [d.CZ_DYM, d.RUCH, d.OSWIETLENIE])):
            n += 1
            room = Room(floor_id=floor.id, unit_id=None, number=f"pok{n}", name=rname, polygon=_rect(*rect),
                        default_profile_id=eco.id, work_schedule_id=work.id,
                        motion_schedule_id=motion_common.id, return_after_min=60, active=True)
            db.add(room)
            db.flush()
            _add_devices(db, room, kinds)

    sms = Channel(name="SMS – bramka operatora", type=d.SMS, priority=1)
    mail = Channel(name="E-mail – serwer budynku", type=d.EMAIL, priority=2)
    voice = Channel(name="Telefon – połączenie głosowe", type=d.TELEFON, priority=3)
    db.add_all([sms, mail, voice])
    db.flush()

    psp = Contact(name="PSP – JRG nr 2", service_type=d.STRAZ_POZARNA, addresses=[
        ContactAddress(channel_id=sms.id, address="+48 600 100 200"),
        ContactAddress(channel_id=mail.id, address="dyzurny@jrg2.example.pl"),
        ContactAddress(channel_id=voice.id, address="+48 600 100 200"),
    ])
    securo = Contact(name="Ochrona – Agencja Securo", service_type=d.OCHRONA, addresses=[
        ContactAddress(channel_id=sms.id, address="+48 600 300 400"),
        ContactAddress(channel_id=mail.id, address="dyzur@securo.example.pl"),
        ContactAddress(channel_id=voice.id, address="+48 600 300 401"),
    ])
    service = Contact(name="Serwis techniczny – TechBud", service_type=d.SERWIS, addresses=[
        ContactAddress(channel_id=mail.id, address="serwis@techbud.example.pl"),
        ContactAddress(channel_id=sms.id, address="+48 600 500 600"),
    ])
    db.add_all([psp, securo, service])
    db.flush()
    db.add_all([
        NotificationRule(alarm_type=d.DYM, reaction_s=60, auto_notify=True, contacts=[psp, securo]),
        NotificationRule(alarm_type=d.RUCH_POZA_GODZINAMI, reaction_s=90, auto_notify=True, contacts=[securo]),
        NotificationRule(alarm_type=d.UTRATA_LACZNOSCI, reaction_s=300, auto_notify=True, contacts=[service]),
    ])

    db.add_all([
        User(login="admin", password_hash=hash_password("admin123"), full_name="Piotr Zieliński",
             email="admin@biurowiec.example.pl", role=d.ADMINISTRATOR, scope="pełna konfiguracja"),
        User(login="a.kowalska", password_hash=hash_password("operator123"), full_name="Anna Kowalska",
             email="a.kowalska@biurowiec.example.pl", role=d.OPERATOR, station="Konsola 1 – portiernia"),
        User(login="j.nowak", password_hash=hash_password("operator123"), full_name="Jan Nowak",
             email="j.nowak@biurowiec.example.pl", role=d.OPERATOR, station="Konsola 2 – ochrona"),
    ])
    for number, name in UNITS:
        db.add(User(login=f"najemca.{number.lower()}", password_hash=hash_password("najemca123"),
                    full_name=f"Najemca {number}", email=f"{number.lower()}@najemcy.example.pl", role=d.NAJEMCA,
                    company=name, phone="+48 12 000 00 00", unit_id=units[number].id))
    db.commit()


def reset_database() -> None:
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    with SessionLocal() as db:
        seed(db)


def ensure_seeded() -> None:
    Base.metadata.create_all(engine)
    with SessionLocal() as db:
        if db.query(Building).first() is None:
            seed(db)


if __name__ == "__main__":
    if "--reset" in sys.argv:
        reset_database()
        print("Baza danych utworzona od nowa z danymi wdrożenia referencyjnego.")
    else:
        ensure_seeded()
        print("Baza danych gotowa.")
