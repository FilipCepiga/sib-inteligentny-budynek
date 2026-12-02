"""Klasy dziedziny (rozdz. 2.2–2.3) odwzorowane na tabele bazy danych.

Nazwy tabel odpowiadają klasom dziedziny, nazwy atrybutów – polom API (rozdz. 4.5).
Hierarchia Urządzenie → Czujnik/Siłownik → podklasy jest zapisana w jednej tabeli
(single-table inheritance) z kolumną `kind`; atrybuty podklas są opcjonalne.
"""
from __future__ import annotations

from datetime import datetime
from typing import Optional

from sqlalchemy import JSON, Boolean, Column, Float, ForeignKey, Integer, String, Table, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from . import domain as d
from .db import Base, TZDateTime


class Building(Base):
    __tablename__ = "budynek"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    address: Mapped[str] = mapped_column(String(300), default="")
    timezone: Mapped[str] = mapped_column(String(64), default="Europe/Warsaw")
    config_dirty: Mapped[bool] = mapped_column(Boolean, default=False)
    config_activated_at: Mapped[Optional[datetime]] = mapped_column(TZDateTime, nullable=True)

    floors: Mapped[list[Floor]] = relationship(back_populates="building", cascade="all, delete-orphan",
                                               order_by="Floor.number")
    units: Mapped[list[Unit]] = relationship(back_populates="building", cascade="all, delete-orphan",
                                             order_by="Unit.number")


class Floor(Base):
    """Kondygnacja z rzutem (Plan2D: wymiary w metrach + opcjonalny obraz tła)."""
    __tablename__ = "kondygnacja"
    id: Mapped[int] = mapped_column(primary_key=True)
    building_id: Mapped[int] = mapped_column(ForeignKey("budynek.id", ondelete="CASCADE"))
    number: Mapped[int] = mapped_column(Integer)
    name: Mapped[str] = mapped_column(String(100))
    plan_width: Mapped[float] = mapped_column(Float, default=40.0)
    plan_height: Mapped[float] = mapped_column(Float, default=20.0)
    plan_image: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    active: Mapped[bool] = mapped_column(Boolean, default=False)

    building: Mapped[Building] = relationship(back_populates="floors")
    rooms: Mapped[list[Room]] = relationship(back_populates="floor", cascade="all, delete-orphan",
                                             order_by="Room.id")


class Unit(Base):
    """Lokal."""
    __tablename__ = "lokal"
    id: Mapped[int] = mapped_column(primary_key=True)
    building_id: Mapped[int] = mapped_column(ForeignKey("budynek.id", ondelete="CASCADE"))
    number: Mapped[str] = mapped_column(String(20))
    name: Mapped[str] = mapped_column(String(200), default="")

    building: Mapped[Building] = relationship(back_populates="units")
    rooms: Mapped[list[Room]] = relationship(back_populates="unit")
    tenants: Mapped[list[User]] = relationship(back_populates="unit")


class SettingProfile(Base):
    """NastawyAutomatyki – współdzielony profil nastaw."""
    __tablename__ = "nastawy_automatyki"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100))
    temperature: Mapped[float] = mapped_column(Float)          # tempZadana
    hysteresis: Mapped[float] = mapped_column(Float, default=0.5)
    light_off_after_min: Mapped[int] = mapped_column(Integer, default=15)  # wyłączŚwiatłoPo
    is_default: Mapped[bool] = mapped_column(Boolean, default=False)


class Schedule(Base):
    """Harmonogram (godziny pracy lub dozwolonego ruchu)."""
    __tablename__ = "harmonogram"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100))
    kind: Mapped[str] = mapped_column(String(30))  # RodzajHarmonogramu

    periods: Mapped[list[SchedulePeriod]] = relationship(back_populates="schedule", cascade="all, delete-orphan",
                                                         order_by="SchedulePeriod.id")


class SchedulePeriod(Base):
    __tablename__ = "okres_harmonogramu"
    id: Mapped[int] = mapped_column(primary_key=True)
    schedule_id: Mapped[int] = mapped_column(ForeignKey("harmonogram.id", ondelete="CASCADE"))
    days: Mapped[list] = mapped_column(JSON)               # lista DzieńTygodnia
    time_from: Mapped[str] = mapped_column(String(5))      # "HH:MM"
    time_to: Mapped[str] = mapped_column(String(5))
    profile_id: Mapped[Optional[int]] = mapped_column(ForeignKey("nastawy_automatyki.id", ondelete="SET NULL"),
                                                      nullable=True)  # asocjacja „obowiązują”

    schedule: Mapped[Schedule] = relationship(back_populates="periods")
    profile: Mapped[Optional[SettingProfile]] = relationship()


class Room(Base):
    """Pomieszczenie – najmniejsza jednostka nadzoru i sterowania."""
    __tablename__ = "pomieszczenie"
    id: Mapped[int] = mapped_column(primary_key=True)
    floor_id: Mapped[int] = mapped_column(ForeignKey("kondygnacja.id", ondelete="CASCADE"))
    unit_id: Mapped[Optional[int]] = mapped_column(ForeignKey("lokal.id", ondelete="SET NULL"), nullable=True)
    number: Mapped[str] = mapped_column(String(30))
    name: Mapped[str] = mapped_column(String(200), default="")
    polygon: Mapped[list] = mapped_column(JSON)            # obrys: [[x, y], ...] w metrach
    mode: Mapped[str] = mapped_column(String(20), default=d.AUTOMATYCZNY)
    manual_until: Mapped[Optional[datetime]] = mapped_column(TZDateTime, nullable=True)
    return_after_min: Mapped[Optional[int]] = mapped_column(Integer, nullable=True, default=120)
    return_at_period_start: Mapped[bool] = mapped_column(Boolean, default=True)
    default_profile_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("nastawy_automatyki.id", ondelete="SET NULL"), nullable=True)
    work_schedule_id: Mapped[Optional[int]] = mapped_column(ForeignKey("harmonogram.id", ondelete="SET NULL"),
                                                            nullable=True)
    motion_schedule_id: Mapped[Optional[int]] = mapped_column(ForeignKey("harmonogram.id", ondelete="SET NULL"),
                                                              nullable=True)
    last_motion_at: Mapped[Optional[datetime]] = mapped_column(TZDateTime, nullable=True)
    active: Mapped[bool] = mapped_column(Boolean, default=False)

    floor: Mapped[Floor] = relationship(back_populates="rooms")
    unit: Mapped[Optional[Unit]] = relationship(back_populates="rooms")
    default_profile: Mapped[Optional[SettingProfile]] = relationship()
    work_schedule: Mapped[Optional[Schedule]] = relationship(foreign_keys=[work_schedule_id])
    motion_schedule: Mapped[Optional[Schedule]] = relationship(foreign_keys=[motion_schedule_id])
    devices: Mapped[list[Device]] = relationship(back_populates="room", order_by="Device.id")

    @property
    def location(self) -> str:
        unit = self.unit.number if self.unit else "część wspólna"
        return f"{self.floor.name} · {unit} · {self.number}"


class Device(Base):
    """Urządzenie (czujnik lub siłownik) z adresem sieciowym host:port/lokal/pokój/urządzenie."""
    __tablename__ = "urzadzenie"
    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    floor_id: Mapped[int] = mapped_column(ForeignKey("kondygnacja.id", ondelete="CASCADE"))
    room_id: Mapped[Optional[int]] = mapped_column(ForeignKey("pomieszczenie.id", ondelete="SET NULL"),
                                                   nullable=True)
    kind: Mapped[str] = mapped_column(String(20))
    address: Mapped[str] = mapped_column(String(200), unique=True)
    interface_type: Mapped[str] = mapped_column(String(30))
    x: Mapped[float] = mapped_column(Float)
    y: Mapped[float] = mapped_column(Float)
    connection_state: Mapped[str] = mapped_column(String(20), default=d.NIESPRAWDZONE)
    last_contact: Mapped[Optional[datetime]] = mapped_column(TZDateTime, nullable=True)
    read_period_s: Mapped[int] = mapped_column(Integer, default=15)   # Czujnik.okresOdczytu
    hold_s: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)          # CzujnikRuchu.podtrzymanie
    accuracy: Mapped[Optional[float]] = mapped_column(Float, nullable=True)        # CzujnikTemperatury.dokładność
    sensitivity: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)     # CzujnikDymu.czułość
    light_on: Mapped[bool] = mapped_column(Boolean, default=False)                 # SterownikOświetlenia.włączone
    brightness: Mapped[int] = mapped_column(Integer, default=0)                    # SterownikOświetlenia.jasność
    setpoint: Mapped[Optional[float]] = mapped_column(Float, nullable=True)        # SterownikOgrzewania.nastawa
    valve_opening: Mapped[int] = mapped_column(Integer, default=0)                 # SterownikOgrzewania.otwarcieZaworu
    heating_on: Mapped[bool] = mapped_column(Boolean, default=False)
    last_value: Mapped[Optional[float]] = mapped_column(Float, nullable=True)      # ostatni odczyt (pamięć podręczna)
    last_value_at: Mapped[Optional[datetime]] = mapped_column(TZDateTime, nullable=True)
    last_stored_at: Mapped[Optional[datetime]] = mapped_column(TZDateTime, nullable=True)
    active: Mapped[bool] = mapped_column(Boolean, default=False)

    room: Mapped[Optional[Room]] = relationship(back_populates="devices")

    @property
    def is_sensor(self) -> bool:
        return self.kind in d.SENSORY

    @property
    def topic(self) -> str:
        """Temat MQTT = adres sieciowy bez części host:port."""
        return self.address.split("/", 1)[1] if "/" in self.address else self.address


class Reading(Base):
    """Odczyt – część czujnika (kompozycja)."""
    __tablename__ = "odczyt"
    id: Mapped[int] = mapped_column(primary_key=True)
    device_id: Mapped[str] = mapped_column(ForeignKey("urzadzenie.id", ondelete="CASCADE"), index=True)
    time: Mapped[datetime] = mapped_column(TZDateTime, index=True)
    value: Mapped[float] = mapped_column(Float)
    unit: Mapped[Optional[str]] = mapped_column(String(10), nullable=True)


class Command(Base):
    """PolecenieSterowania."""
    __tablename__ = "polecenie_sterowania"
    id: Mapped[str] = mapped_column(String(20), primary_key=True)
    device_id: Mapped[str] = mapped_column(ForeignKey("urzadzenie.id", ondelete="CASCADE"), index=True)
    time: Mapped[datetime] = mapped_column(TZDateTime, index=True)
    action: Mapped[str] = mapped_column(String(10))
    value: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    source: Mapped[str] = mapped_column(String(20))
    confirmed: Mapped[bool] = mapped_column(Boolean, default=False)
    result: Mapped[Optional[str]] = mapped_column(String(30), nullable=True)
    user_id: Mapped[Optional[int]] = mapped_column(ForeignKey("uzytkownik.id", ondelete="SET NULL"), nullable=True)

    device: Mapped[Device] = relationship()


rule_contacts = Table(
    "regula_kontakt", Base.metadata,
    Column("rule_id", ForeignKey("regula_powiadamiania.id", ondelete="CASCADE"), primary_key=True),
    Column("contact_id", ForeignKey("kontakt_sluzby.id", ondelete="CASCADE"), primary_key=True),
)


class Channel(Base):
    """Kanał powiadomień z priorytetem."""
    __tablename__ = "kanal"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100))
    type: Mapped[str] = mapped_column(String(10))
    priority: Mapped[int] = mapped_column(Integer, default=1)
    active: Mapped[bool] = mapped_column(Boolean, default=True)


class Contact(Base):
    """KontaktSłużby."""
    __tablename__ = "kontakt_sluzby"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    service_type: Mapped[str] = mapped_column(String(20))

    addresses: Mapped[list[ContactAddress]] = relationship(back_populates="contact", cascade="all, delete-orphan",
                                                           order_by="ContactAddress.id")


class ContactAddress(Base):
    """AdresKontaktowy – łączy kontakt z kanałem."""
    __tablename__ = "adres_kontaktowy"
    id: Mapped[int] = mapped_column(primary_key=True)
    contact_id: Mapped[int] = mapped_column(ForeignKey("kontakt_sluzby.id", ondelete="CASCADE"))
    channel_id: Mapped[int] = mapped_column(ForeignKey("kanal.id", ondelete="CASCADE"))
    address: Mapped[str] = mapped_column(String(200))
    test_state: Mapped[Optional[str]] = mapped_column(String(10), nullable=True)   # OK / BŁĄD (US-3)
    test_at: Mapped[Optional[datetime]] = mapped_column(TZDateTime, nullable=True)
    test_error: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)

    contact: Mapped[Contact] = relationship(back_populates="addresses")
    channel: Mapped[Channel] = relationship()


class NotificationRule(Base):
    """RegułaPowiadamiania – czas reakcji T i kontakty dla rodzaju alarmu."""
    __tablename__ = "regula_powiadamiania"
    id: Mapped[int] = mapped_column(primary_key=True)
    alarm_type: Mapped[str] = mapped_column(String(30), unique=True)
    reaction_s: Mapped[int] = mapped_column(Integer, default=300)   # czasReakcjiT
    auto_notify: Mapped[bool] = mapped_column(Boolean, default=True)

    contacts: Mapped[list[Contact]] = relationship(secondary=rule_contacts, order_by="Contact.id")


class User(Base):
    """Użytkownik (Operator, Administrator, Najemca – rola w kolumnie role)."""
    __tablename__ = "uzytkownik"
    id: Mapped[int] = mapped_column(primary_key=True)
    login: Mapped[str] = mapped_column(String(60), unique=True)
    password_hash: Mapped[str] = mapped_column(String(200))
    full_name: Mapped[str] = mapped_column(String(200))
    email: Mapped[str] = mapped_column(String(200), default="")
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    role: Mapped[str] = mapped_column(String(20))
    station: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)   # Operator.stanowisko
    scope: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)     # Administrator.zakres
    company: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)   # Najemca.firma
    phone: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)      # Najemca.telefon
    unit_id: Mapped[Optional[int]] = mapped_column(ForeignKey("lokal.id", ondelete="SET NULL"), nullable=True)
    failed_attempts: Mapped[int] = mapped_column(Integer, default=0)
    locked_until: Mapped[Optional[datetime]] = mapped_column(TZDateTime, nullable=True)

    unit: Mapped[Optional[Unit]] = relationship(back_populates="tenants")


class Alarm(Base):
    __tablename__ = "alarm"
    id: Mapped[str] = mapped_column(String(20), primary_key=True)
    type: Mapped[str] = mapped_column(String(30))
    room_id: Mapped[Optional[int]] = mapped_column(ForeignKey("pomieszczenie.id", ondelete="SET NULL"),
                                                   nullable=True)
    device_id: Mapped[Optional[str]] = mapped_column(ForeignKey("urzadzenie.id", ondelete="SET NULL"),
                                                     nullable=True)
    location: Mapped[str] = mapped_column(String(200), default="")
    detected_at: Mapped[datetime] = mapped_column(TZDateTime, index=True)
    reaction_deadline: Mapped[datetime] = mapped_column(TZDateTime)   # /terminReakcji = czasWykrycia + T
    state: Mapped[str] = mapped_column(String(20), default=d.ZGLOSZONY, index=True)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)   # opisZdarzenia
    closed_at: Mapped[Optional[datetime]] = mapped_column(TZDateTime, nullable=True)
    confirmed_by_id: Mapped[Optional[int]] = mapped_column(ForeignKey("uzytkownik.id", ondelete="SET NULL"),
                                                           nullable=True)
    confirmed_at: Mapped[Optional[datetime]] = mapped_column(TZDateTime, nullable=True)
    auto_notified: Mapped[bool] = mapped_column(Boolean, default=False)
    overdue: Mapped[bool] = mapped_column(Boolean, default=False)

    room: Mapped[Optional[Room]] = relationship()
    device: Mapped[Optional[Device]] = relationship()
    confirmed_by: Mapped[Optional[User]] = relationship()
    notifications: Mapped[list[Notification]] = relationship(back_populates="alarm", cascade="all, delete-orphan",
                                                             order_by="Notification.id")


class Notification(Base):
    """Powiadomienie – część alarmu (kompozycja)."""
    __tablename__ = "powiadomienie"
    id: Mapped[int] = mapped_column(primary_key=True)
    alarm_id: Mapped[str] = mapped_column(ForeignKey("alarm.id", ondelete="CASCADE"), index=True)
    contact_id: Mapped[Optional[int]] = mapped_column(ForeignKey("kontakt_sluzby.id", ondelete="SET NULL"),
                                                      nullable=True)
    contact_name: Mapped[str] = mapped_column(String(200))
    address_id: Mapped[Optional[int]] = mapped_column(ForeignKey("adres_kontaktowy.id", ondelete="SET NULL"),
                                                      nullable=True)
    sent_to: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    sent_at: Mapped[datetime] = mapped_column(TZDateTime)
    text: Mapped[str] = mapped_column(Text)
    automatic: Mapped[bool] = mapped_column(Boolean, default=False)
    delivered: Mapped[bool] = mapped_column(Boolean, default=False)   # potwierdzoneWysłanie
    attempts: Mapped[list] = mapped_column(JSON, default=list)
    fallback_phone: Mapped[Optional[str]] = mapped_column(String(60), nullable=True)

    alarm: Mapped[Alarm] = relationship(back_populates="notifications")


class HistoryEvent(Base):
    """ZdarzenieHistorii – wpis niezmienny (brak kluczy obcych, by przetrwał usunięcie obiektów)."""
    __tablename__ = "zdarzenie_historii"
    id: Mapped[int] = mapped_column(primary_key=True)
    time: Mapped[datetime] = mapped_column(TZDateTime, index=True)
    type: Mapped[str] = mapped_column(String(30), index=True)
    description: Mapped[str] = mapped_column(Text)
    location: Mapped[str] = mapped_column(String(200), default="")
    room_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True, index=True)
    alarm_id: Mapped[Optional[str]] = mapped_column(String(20), nullable=True, index=True)
    user_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    user_login: Mapped[Optional[str]] = mapped_column(String(60), nullable=True)


class Counter(Base):
    """Liczniki numeracji (A-2026-00001, C-00001)."""
    __tablename__ = "licznik"
    name: Mapped[str] = mapped_column(String(30), primary_key=True)
    value: Mapped[int] = mapped_column(Integer, default=0)
