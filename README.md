# SIB – System Inteligentnego Budynku (implementacja)

Implementacja systemu opisanego w dokumentacji *Temat 9 – SIB* (rozdz. 1–4: wizja, model dziedziny, SRS/IRS, architektura i IDD).
Monolit modułowy:

- **Serwer:** Python 3.12, FastAPI, SQLAlchemy 2. Udostępnia REST `/api/v1` i zdarzenia WebSocket `/api/v1/ws`.
- **Aplikacja webowa:** React + TypeScript. Jeden interfejs obsługuje trzy role: operator, administrator i najemca.
- **Komunikacja z urządzeniami:** MQTT przez bramę piętra.

## Wymagania

- **Python 3.12** lub nowszy (`python3 --version`)
- **Node.js 20** lub nowszy razem z npm (`node --version`)
- git

Docker jest potrzebny tylko do wariantu docelowego (sekcja „Wdrożenie docelowe”).

## Uruchomienie – szybki start (macOS / Linux)

```bash
git clone https://github.com/FilipCepiga/sib-inteligentny-budynek.git
cd sib-inteligentny-budynek
./start.sh
```

Następnie otwórz w przeglądarce **http://localhost:8000** i zaloguj się jednym z kont z sekcji „Konta demonstracyjne”.

Pierwsze uruchomienie trwa 1–2 minuty, bo skrypt:

1. tworzy środowisko Pythona (`backend/.venv`) i instaluje zależności z `backend/requirements.txt`,
2. instaluje zależności npm (`web/node_modules`),
3. buduje aplikację webową (`web/dist`),
4. zakłada bazę SQLite z budynkiem referencyjnym i kontami demonstracyjnymi.

Kolejne uruchomienia startują od razu. Serwer zatrzymuje się klawiszami `Ctrl+C`.

Opcje skryptu:

```bash
./start.sh 8080          # inny port (gdy 8000 jest zajęty)
./start.sh --reset       # usunięcie bazy i odtworzenie danych demonstracyjnych
REBUILD=1 ./start.sh     # ponowne zbudowanie aplikacji webowej po zmianach w web/src
./start.sh --lan         # dostęp z telefonu w tej samej sieci Wi-Fi
```

### Na telefonie

1. Telefon i komputer muszą być w tej samej sieci Wi-Fi (albo komputer na hotspocie telefonu).
2. Na komputerze: `./start.sh --lan`. Skrypt wypisze adres, np. `http://192.168.1.23:8000`.
3. Otwórz ten adres w przeglądarce telefonu. Jeśli macOS zapyta o połączenia przychodzące dla Pythona, kliknij *Zezwól*.
4. Opcjonalnie: Safari → *Udostępnij* → *Do ekranu początkowego* (Android/Chrome: *Zainstaluj aplikację*). Aplikacja dostaje ikonę i otwiera się na pełnym ekranie.

Na telefonie najlepiej wygląda panel najemcy, np. konto `najemca.l1` / `najemca123`.

Dokumentacja API (Swagger) jest dostępna pod **http://localhost:8000/api/v1/docs**.

## Uruchomienie ręczne (Windows lub bez skryptu)

Z katalogu głównego repozytorium:

```bash
# 1. aplikacja webowa
cd web
npm install
npm run build
cd ..

# 2. serwer
cd backend
python -m venv .venv
# Windows (PowerShell):  .venv\Scripts\Activate.ps1
# macOS / Linux:         source .venv/bin/activate
pip install -r requirements.txt
python -m uvicorn sib.main:app --host 127.0.0.1 --port 8000
```

Baza z danymi demonstracyjnymi zakłada się sama przy pierwszym starcie serwera. Reset danych: `python -m sib.seed --reset` (z katalogu `backend`, przy zatrzymanym serwerze).

## Jak działa tryb lokalny

- baza to SQLite w `backend/data.nosync/sib.db`;
- zamiast brokera działa wewnętrzna szyna o semantyce MQTT (tematy, `retain`, `#`);
- urządzenia obsługuje wbudowany symulator bramy;
- powiadomienia wysyła symulowany dostawca, a wiadomości są widoczne w zakładce *Symulator*.

Sufiks `.nosync` wyłącza katalogi `.venv`, `node_modules` i bazę z synchronizacji iCloud (na innych systemach nie ma znaczenia).

Tryb deweloperski frontendu z hot-reload: `cd web && npm run dev` (http://localhost:5173). Wymaga działającego serwera na :8000; vite przekazuje do niego `/api`.

Testy scenariuszy: `cd backend && .venv/bin/python -m pytest -q tests`.

## Wdrożenie docelowe (rozdz. 4.2)

```bash
docker compose up --build      # http://localhost:8080
```

Kontenery:

| Kontener | Rola |
|---|---|
| `db` | PostgreSQL 16 |
| `broker` | Mosquitto |
| `server` | Serwer FastAPI |
| `gateway` | Brama piętra jako osobny proces po MQTT (symuluje urządzenia) |
| `web` | nginx z aplikacją webową; przekazuje `/api` i WebSocket do serwera |

Zmienne środowiskowe serwera:

| Zmienna | Opis | Domyślnie |
|---|---|---|
| `SIB_DATABASE_URL` | adres bazy (SQLAlchemy) | SQLite w `data.nosync` |
| `SIB_MQTT_HOST`, `SIB_MQTT_PORT` | broker MQTT; ustawienie wyłącza wewnętrzną szynę i wbudowaną bramę | brak |
| `SIB_NOTIFY_URL` | dostawca powiadomień (`POST {url}/v1/messages` → 202) | dostawca symulowany |
| `SIB_JWT_SECRET` | klucz podpisu tokenów | wartość deweloperska |

Wariant docker-compose nie był uruchamiany w tym środowisku. Zweryfikowany jest tryb lokalny.

## Interfejs

- **Pulpit** – stan budynku w skrócie: aktywne alarmy z odliczaniem czasu reakcji, pomieszczenia w trybie ręcznym, urządzenia bez łączności, temperatury i stan kondygnacji.
- **Pasek boczny** z ikonami; zwijany przyciskiem obok nazwy, na węższych ekranach zwija się sam. Licznik przy pozycji *Konsola* pokazuje liczbę aktywnych alarmów.
- **Szybkie wyszukiwanie ⌘K / Ctrl+K** – przejście do ekranu, pomieszczenia, lokalu albo aktywnego alarmu.
- **Motyw jasny, ciemny lub automatyczny** (wg ustawień systemu) – przełącznik na dole paska bocznego.
- **Panel najemcy** w formie kafelków pomieszczeń, z kartą pomieszczenia (pierścień temperatury, przełączniki, suwaki).
- **Instalacja na telefonie** – w Safari *Udostępnij → Do ekranu początkowego*, w Chrome *Zainstaluj aplikację*; aplikacja uruchamia się bez paska przeglądarki.
- **Wersja na telefon** (ekrany do 700 px): dolny pasek zakładek *Pulpit · Konsola · Historia · Więcej*, duże tytuły, okna wysuwane od dołu, tabele jako listy kart, plan piętra przesuwany palcem, obsługa notcha / Dynamic Island i paska gestów. Na laptopie wygląd się nie zmienia.
- Na ekranie logowania rozwijana lista *Konta demonstracyjne* loguje jednym kliknięciem.

## Konta demonstracyjne

| Login | Hasło | Rola | Co widzi po zalogowaniu |
|---|---|---|---|
| `admin` | `admin123` | Administrator (Piotr Zieliński) | konfiguracja: plan budynku, urządzenia, harmonogramy, powiadamianie, konta, archiwum; także konsola, historia i symulator |
| `a.kowalska` | `operator123` | Operator (Anna Kowalska) | konsola z planem pięter i alarmami, historia zdarzeń, symulator |
| `j.nowak` | `operator123` | Operator (Jan Nowak) | jak wyżej |
| `najemca.l1` … `najemca.l8` | `najemca123` | Najemca lokalu L1…L8 | panel mobilny tylko z pomieszczeniami własnego lokalu (tryb ręczny/automatyczny, sterowanie) |

Zasady logowania (US-1): po 5 nieudanych próbach konto jest blokowane na 15 minut; po 30 minutach bezczynności następuje automatyczne wylogowanie. Hasła demonstracyjne służą wyłącznie do uruchomienia lokalnego.

Budynek referencyjny „Biurowiec Kraków – Centrum”:

- 2 piętra, 30 pomieszczeń, 8 lokali, ok. 144 urządzeń;
- 3 kanały powiadomień (SMS, e-mail, telefon) i 3 kontakty służb;
- reguły czasu reakcji T: DYM 60 s, RUCH 90 s, utrata łączności 300 s.

## Przypadki użycia → ekrany i API

| UC | Ekran (web/src) | Endpointy (backend/sib/api) |
|---|---|---|
| UC-01 Wyświetl stan pomieszczeń | `views/Dashboard.tsx`, `views/Console.tsx`, `components/FloorPlan.tsx`, `views/RoomPanel.tsx` | `GET /floors/{id}`, `GET /rooms/{id}/state`, WS `reading.new`, `room.changed` |
| UC-02 Steruj urządzeniem | `RoomPanel` → `DirectControl` | `POST /rooms/{id}/commands` (`ROOM_IN_AUTO_MODE` → `switchToManual`) |
| UC-03 Potwierdź alarm | `views/AlarmDialog.tsx` | `POST /alarms/{id}/confirm` |
| UC-04 Powiadom służby | `views/NotifyDialog.tsx` | `GET /alarms/{id}/recipients`, `POST /alarms/{id}/notifications` |
| UC-05 Zamknij alarm | `AlarmDialog` | `POST /alarms/{id}/close` |
| UC-06 Historia zdarzeń | `views/History.tsx` | `GET /events` |
| UC-07 Struktura budynku i plan | `views/admin/PlanEditor.tsx` | `/floors`, `/floors/{id}/plan`, `/rooms`, `POST /configuration/validate`, `/configuration/activate` |
| UC-08, UC-12, UC-13 Urządzenia | `PlanEditor`, `views/admin/Devices.tsx` | `/devices`, `POST /devices/{id}/test` |
| UC-09 Harmonogramy i progi | `views/admin/Automation.tsx` | `/setting-profiles`, `/schedules` |
| UC-10 Powiadamianie i konta | `views/admin/Notifications.tsx`, `views/admin/Users.tsx` | `/channels`, `/contacts`, `/notification-rules`, `/users` |
| UC-11 Tryb pracy pomieszczenia | `components/ModeControl.tsx`, `views/TenantPanel.tsx` | `PUT /rooms/{id}/mode` |
| UC-14 Sterowanie automatyczne | serwer: `services/control.py` (`automation_tick`) | — |
| UC-15 Wykrycie zagrożenia | serwer: `services/alarms.py`, `services/monitoring.py` | WS `alarm.raised` |
| UC-16 Archiwizacja | `views/admin/Archive.tsx` | `POST /events/archive` |

Wymagania US-1, US-2 i US-3 są zaimplementowane tak:

- **US-1:**
  - blokada konta po 5 nieudanych logowaniach na 15 min;
  - wylogowanie po 30 min bezczynności;
  - najemca widzi wyłącznie swój lokal.
- **US-2:** nowy alarm sygnalizowany dźwiękiem i miganiem; licznik czasu reakcji T; automatyczne powiadomienie po upływie T.
- **US-3:** kanał zastępczy według priorytetu; test kanału wiadomością „TEST – to nie jest alarm”.

## Symulator (poza zakresem systemu)

Zakładka *Symulator* zastępuje fizyczne urządzenia na potrzeby demonstracji:

- dym i ruch w pomieszczeniu;
- temperatura;
- odłączenie urządzenia;
- przesunięcie zegara, np. żeby sprawdzić ruch poza godzinami;
- awaria kanału lub adresu powiadomień.

Przykładowy przebieg:

1. Symulator → *Dym* w pok1.
2. Konsola pokazuje alarm DYM z odliczaniem T.
3. Operator potwierdza alarm.
4. Operator powiadamia PSP.
5. Operator zamyka alarm z opisem.

## Odstępstwa od dokumentacji

- **Baza i komunikacja lokalnie:** tryb lokalny używa SQLite i wewnętrznej szyny zamiast PostgreSQL i Mosquitto. Wariant docelowy jest dostępny w `docker-compose.yml`.
- **Format planu piętra:** plan przyjmuje pliki PNG, JPG i SVG zamiast PDF/DXF. Przeglądarka wyświetla je bez konwersji.
- **Rozszerzenia:**
  - akcja `ODCZYT`, czyli żądanie odczytu na żądanie;
  - dodatkowe typy zdarzeń WebSocket: `history.new`, `clock.changed`, `config.activated`.
- **Aktywacja konfiguracji:** nowe piętra, pomieszczenia i urządzenia powstają jako szkic. Aktywuje je jedna operacja „Aktywuj konfigurację”, poprzedzona walidacją z UC-07 krok 10.
