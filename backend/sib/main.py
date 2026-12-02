"""Serwer SIB – monolit modułowy (rozdz. 4.1–4.2).

Uruchomienie lokalne:  uvicorn sib.main:app --port 8000
Dokumentacja OpenAPI:  http://localhost:8000/api/v1/docs
"""
import asyncio
import contextlib
import logging
from contextlib import asynccontextmanager

from fastapi import APIRouter, FastAPI
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from . import clock, config, errors, runtime, seed
from .api import alarms, auth, automation, building, devices, events, notify_config, simulator, users, ws
from .bus import MqttBus
from .db import session_scope
from .events import hub
from .models import Building
from .services import configuration, control, monitoring, scheduler

log = logging.getLogger("sib")


def on_device_message(topic: str, payload: dict) -> None:
    """Adapter MQTT: rozdziela komunikaty urządzeń według rodzaju (ostatni segment tematu)."""
    kind = topic.rsplit("/", 1)[-1]
    if kind == "odczyt":
        monitoring.handle_reading(topic, payload)
    elif kind == "potwierdzenie":
        control.handle_confirmation(topic, payload)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    seed.ensure_seeded()
    with session_scope() as db:
        b = db.query(Building).first()
        if b is not None:
            clock.set_timezone(b.timezone)
    loop = asyncio.get_running_loop()
    hub.bind(loop)
    if config.MQTT_HOST:
        runtime.bus = MqttBus(config.MQTT_HOST, config.MQTT_PORT, client_id="serwer-sib")
    runtime.bus.start(loop)
    runtime.bus.subscribe("#", on_device_message)
    if config.EMBEDDED_GATEWAY:
        from .gateway.simulator import GatewaySimulator

        runtime.gateway = GatewaySimulator(runtime.bus, clock.now)
        runtime.gateway.start(loop)
    with session_scope() as db:
        configuration.publish_device_config(db)
    task = loop.create_task(scheduler.run())
    log.info("Serwer SIB uruchomiony (baza: %s, szyna: %s, brama wbudowana: %s)",
             config.DATABASE_URL.split("://")[0], "MQTT" if config.MQTT_HOST else "wewnętrzna",
             config.EMBEDDED_GATEWAY)
    yield
    task.cancel()
    with contextlib.suppress(asyncio.CancelledError):
        await task
    if runtime.gateway:
        runtime.gateway.stop()
    runtime.bus.stop()


app = FastAPI(
    title="System Inteligentny Budynek – REST API",
    version="1.0.0",
    description="Interfejs I1 (REST) i I2 (WebSocket) serwera SIB – rozdz. 4.5 dokumentacji.",
    docs_url="/api/v1/docs", openapi_url="/api/v1/openapi.json", redoc_url=None,
    lifespan=lifespan,
)
errors.install(app)

api = APIRouter(prefix="/api/v1")
for module in (auth, building, devices, alarms, automation, notify_config, users, events, simulator, ws):
    api.include_router(module.router)
app.include_router(api)


@app.get("/api/v1/health", include_in_schema=False)
async def health():
    return {"status": "ok", "time": clock.iso(clock.now())}


# Aplikacja webowa (zbudowana) – w trybie docelowym serwuje ją nginx.
if config.WEB_DIST.exists():
    if (config.WEB_DIST / "assets").exists():
        app.mount("/assets", StaticFiles(directory=config.WEB_DIST / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    async def spa(path: str):
        if path.startswith("api/"):
            return JSONResponse(status_code=404, content={"error": {"code": "NOT_FOUND", "message": "Nie znaleziono."}})
        candidate = (config.WEB_DIST / path).resolve()
        if path and candidate.is_file() and config.WEB_DIST.resolve() in candidate.parents:
            return FileResponse(candidate)
        return FileResponse(config.WEB_DIST / "index.html")
