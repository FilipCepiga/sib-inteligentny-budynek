"""Konfiguracja serwera SIB (zmienne środowiskowe).

Domyślnie serwer działa w trybie lokalnym: SQLite, wewnętrzna szyna komunikatów
zamiast brokera MQTT i wbudowany symulator bramy urządzeń. W trybie docelowym
(docker-compose) ustawia się SIB_DATABASE_URL (PostgreSQL) i SIB_MQTT_HOST (Mosquitto).
"""
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
# Sufiks .nosync wyłącza folder z synchronizacji iCloud (baza SQLite w WAL).
DATA_DIR = Path(os.getenv("SIB_DATA_DIR", BASE_DIR / "data.nosync"))
DATABASE_URL = os.getenv("SIB_DATABASE_URL", f"sqlite:///{DATA_DIR / 'sib.db'}")

JWT_SECRET = os.getenv("SIB_JWT_SECRET", "sib-dev-secret-zmien-w-produkcji")
TOKEN_HOURS = 12
IDLE_TIMEOUT_MIN = 30          # US-1: wylogowanie po 30 min bezczynności
LOCK_ATTEMPTS = 5              # US-1: blokada po 5 nieudanych próbach
LOCK_MINUTES = 15

MQTT_HOST = os.getenv("SIB_MQTT_HOST")          # brak → wewnętrzna szyna
MQTT_PORT = int(os.getenv("SIB_MQTT_PORT", "1883"))
BROKER_ADDRESS = os.getenv("SIB_BROKER_ADDRESS", "broker.sib.local:1883")
EMBEDDED_GATEWAY = os.getenv("SIB_EMBEDDED_GATEWAY", "1" if not MQTT_HOST else "0") == "1"

NOTIFY_URL = os.getenv("SIB_NOTIFY_URL")        # brak → symulowany dostawca powiadomień
NOTIFY_TIMEOUT_S = 5

COMMAND_TIMEOUT_S = 10         # 4.5.7: brak potwierdzenia w 10 s → niepotwierdzone
MISSED_PERIODS = 3             # 4.5.7: 3 okresy bez odczytu → NIEDOSTĘPNE
READING_STORE_EVERY_S = 60     # odczyt bez zmiany wartości zapisywany co 60 s

PLAN_MAX_BYTES = 10 * 1024 * 1024
PLAN_FORMATS = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".svg": "image/svg+xml"}

WEB_DIST = Path(os.getenv("SIB_WEB_DIST", BASE_DIR.parent / "web" / "dist"))
