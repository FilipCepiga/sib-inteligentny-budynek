import os
import sys
import tempfile
import time
from pathlib import Path

import pytest

_tmp = tempfile.mkdtemp(prefix="sib-test-")
os.environ["SIB_DATA_DIR"] = _tmp
os.environ["SIB_DATABASE_URL"] = f"sqlite:///{_tmp}/test.db"
os.environ.pop("SIB_MQTT_HOST", None)
os.environ["SIB_WEB_DIST"] = str(Path(_tmp) / "brak-dist")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi.testclient import TestClient  # noqa: E402

from sib.main import app  # noqa: E402


@pytest.fixture(scope="session")
def client():
    with TestClient(app) as c:
        time.sleep(1.5)  # brama symulatora wysyła pierwsze odczyty
        yield c


def login(client, user, password):
    r = client.post("/api/v1/auth/login", json={"login": user, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


@pytest.fixture(scope="session")
def operator(client):
    return login(client, "a.kowalska", "operator123")


@pytest.fixture(scope="session")
def admin(client):
    return login(client, "admin", "admin123")


@pytest.fixture(scope="session")
def tenant(client):
    return login(client, "najemca.l7", "najemca123")


def wait_for(fn, timeout=8.0, step=0.2):
    end = time.time() + timeout
    while time.time() < end:
        value = fn()
        if value:
            return value
        time.sleep(step)
    return fn()
