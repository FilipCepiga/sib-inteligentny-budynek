#!/usr/bin/env bash
# Uruchomienie lokalne SIB: SQLite + wewnętrzna szyna + wbudowany symulator bramy.
# Użycie: ./start.sh [port]   (domyślnie 8000)   ·   ./start.sh --reset  (odtworzenie danych demo)
#         ./start.sh --lan     (dostęp z telefonu w tej samej sieci Wi-Fi)
set -euo pipefail
cd "$(dirname "$0")"
PORT=8000
RESET=0
HOST=127.0.0.1
for a in "$@"; do
  case "$a" in
    --reset) RESET=1 ;;
    --lan) HOST=0.0.0.0 ;;
    *) PORT="$a" ;;
  esac
done

PY=${PYTHON:-python3.12}
command -v "$PY" >/dev/null || PY=python3

# Środowisko Pythona (.nosync – iCloud nie synchronizuje)
if [ ! -x backend/.venv/bin/python ]; then
  "$PY" -m venv backend/.venv.nosync
  ln -sfn .venv.nosync backend/.venv
  backend/.venv/bin/pip install -q -r backend/requirements.txt
fi

# Aplikacja webowa
if [ ! -d web/dist ] || [ "${REBUILD:-0}" = "1" ]; then
  if [ ! -d web/node_modules ]; then
    mkdir -p web/node_modules.nosync
    ln -sfn node_modules.nosync web/node_modules
    (cd web && npm install --no-audit --no-fund)
    # npm 11 podmienia symlink na zwykły katalog – przenieś go z powrotem do .nosync
    if [ -d web/node_modules ] && [ ! -L web/node_modules ]; then
      rm -rf web/node_modules.nosync
      mv web/node_modules web/node_modules.nosync
      ln -sfn node_modules.nosync web/node_modules
    fi
  fi
  (cd web && npm run build)
fi

cd backend
[ "$RESET" = "1" ] && .venv/bin/python -m sib.seed --reset
echo "SIB: http://localhost:$PORT   (API: http://localhost:$PORT/api/v1/docs)"
if [ "$HOST" = "0.0.0.0" ]; then
  IP=$( (ipconfig getifaddr en0 || ipconfig getifaddr en1 || hostname -I | awk '{print $1}') 2>/dev/null | head -1)
  echo "Na telefonie (ta sama sieć Wi-Fi): http://${IP:-<adres-IP-komputera>}:$PORT"
fi
exec .venv/bin/python -m uvicorn sib.main:app --host "$HOST" --port "$PORT"
