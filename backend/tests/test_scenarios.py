"""Testy scenariuszy z dokumentacji (rozdz. 3.2, 3.3, 4.5)."""
from conftest import login, wait_for

API = "/api/v1"


def _rooms(client, headers, **params):
    return client.get(f"{API}/rooms", headers=headers, params=params).json()


def _room_by(client, headers, unit, name):
    return next(r for r in _rooms(client, headers) if r["unit"] and r["unit"]["number"] == unit and r["name"] == name)


def test_us1_lockout_after_5_failed_attempts(client):
    for _ in range(5):
        r = client.post(f"{API}/auth/login", json={"login": "j.nowak", "password": "zle"})
        assert r.status_code == 401
    r = client.post(f"{API}/auth/login", json={"login": "j.nowak", "password": "operator123"})
    assert r.status_code == 423 and r.json()["error"]["code"] == "ACCOUNT_LOCKED"


def test_unauthorized_has_error_structure(client):
    r = client.get(f"{API}/building")
    assert r.status_code == 401
    assert r.json()["error"]["code"] == "UNAUTHORIZED"


def test_us1_tenant_sees_only_own_unit(client, tenant, operator):
    rooms = _rooms(client, tenant)
    assert rooms and all(r["unit"]["number"] == "L7" for r in rooms)
    foreign = _room_by(client, operator, "L1", "Gabinet")
    r = client.get(f"{API}/rooms/{foreign['roomId']}/state", headers=tenant)
    assert r.status_code == 403 and r.json()["error"]["code"] == "FORBIDDEN_UNIT"


def test_room_state_structure(client, operator):
    room = _rooms(client, operator)[0]
    st = wait_for(lambda: (s := client.get(f"{API}/rooms/{room['roomId']}/state", headers=operator).json())
                  and all(x["value"] is not None for x in s["sensors"]) and s)
    for key in ("roomId", "number", "name", "floor", "unit", "status", "mode", "manualUntil", "lighting",
                "heating", "sensors", "activeAlarms", "generatedAt"):
        assert key in st
    assert {s["type"] for s in st["sensors"]} == {"TEMPERATURA", "RUCH", "DYM"}
    assert st["sensors"][0]["connectionState"] == "AKTYWNE"


def test_alarm_flow_smoke_confirm_notify_close(client, operator):
    room = _room_by(client, operator, "L5", "Gabinet")
    assert client.post(f"{API}/sim/smoke", headers=operator, json={"roomId": room["roomId"], "on": True}).status_code == 200
    alarm = wait_for(lambda: next((a for a in client.get(f"{API}/alarms", headers=operator).json()
                                   if a["roomId"] == room["roomId"] and a["type"] == "DYM"), None))
    assert alarm and alarm["state"] == "ZGŁOSZONY" and alarm["availableActions"] == ["CONFIRM"]
    aid = alarm["alarmId"]

    # 4.5.5 – nie można powiadomić przed potwierdzeniem
    r = client.post(f"{API}/alarms/{aid}/notifications", headers=operator, json={"contactIds": [1]})
    assert r.status_code == 409 and r.json()["error"]["code"] == "ALARM_NOT_CONFIRMED"

    r = client.post(f"{API}/alarms/{aid}/confirm", headers=operator, json={"comment": "Sprawdzam z ochroną."})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["state"] == "POTWIERDZONY" and body["reactionTimerStopped"] is True
    assert body["availableActions"] == ["NOTIFY_SERVICES", "CLOSE"]

    # 3b – drugi operator
    other = login(client, "admin", "admin123")
    r = client.post(f"{API}/alarms/{aid}/confirm", headers=operator)
    assert r.status_code == 409 and r.json()["error"]["code"] == "ALARM_ALREADY_CONFIRMED"
    assert r.json()["error"]["details"]["confirmedBy"] == "a.kowalska"
    assert client.post(f"{API}/alarms/{aid}/confirm", headers=other).status_code == 403  # rola

    rec = client.get(f"{API}/alarms/{aid}/recipients", headers=operator).json()
    ids = [x["contactId"] for x in rec["recipients"]]
    assert len(ids) == 2 and rec["recipients"][0]["channel"]["type"] == "SMS"

    r = client.post(f"{API}/alarms/{aid}/notifications", headers=operator, json={"contactIds": []})
    assert r.status_code == 400 and r.json()["error"]["code"] == "NO_CONTACT_SELECTED"

    # 6a – kanał SMS nie odpowiada → ponowienie e-mailem
    client.post(f"{API}/sim/channel", headers=operator, json={"type": "SMS", "down": True})
    r = client.post(f"{API}/alarms/{aid}/notifications", headers=operator,
                    json={"contactIds": ids, "note": "Dym widoczny na korytarzu."})
    client.post(f"{API}/sim/channel", headers=operator, json={"type": "SMS", "down": False})
    assert r.status_code == 201, r.text
    out = r.json()
    assert out["state"] == "PRZEKAZANY" and out["summary"] == {"delivered": 2, "failed": 0}
    n = out["notifications"][0]
    assert [a["result"] for a in n["attempts"]] == ["BRAK_ODPOWIEDZI", "PRZYJĘTE"]
    assert n["sentTo"]["type"] == "EMAIL" and "Dym widoczny" in n["text"]
    assert r.headers["location"] == f"/api/v1/alarms/{aid}/notifications"

    r = client.post(f"{API}/alarms/{aid}/close", headers=operator, json={"description": ""})
    assert r.status_code == 400 and r.json()["error"]["code"] == "DESCRIPTION_REQUIRED"
    r = client.post(f"{API}/alarms/{aid}/close", headers=operator, json={"description": "Przypalony toster."})
    assert r.status_code == 200 and r.json()["state"] == "ZAMKNIĘTY"
    hist = client.get(f"{API}/alarms/{aid}", headers=operator).json()["history"]
    assert len(hist) >= 4
    client.post(f"{API}/sim/smoke", headers=operator, json={"roomId": room["roomId"], "on": False})


def test_uc11_tenant_manual_mode_and_back(client, tenant):
    room = _rooms(client, tenant)[0]
    wait_for(lambda: client.get(f"{API}/rooms/{room['roomId']}/state", headers=tenant).json()["heating"]
             ["connectionState"] == "AKTYWNE")
    r = client.put(f"{API}/rooms/{room['roomId']}/mode", headers=tenant, json={
        "mode": "MANUALNY", "heating": {"setpoint": 23.5}, "lighting": {"on": True, "brightness": 60}})
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["room"]["mode"] == "MANUALNY" and out["manualUntil"] is not None
    assert out["unconfirmedDevices"] == []
    assert all(c["source"] == "NAJEMCA" and c["confirmed"] for c in out["commands"])
    assert out["room"]["heating"]["setpoint"] == 23.5 and out["room"]["lighting"]["brightness"] == 60
    r = client.put(f"{API}/rooms/{room['roomId']}/mode", headers=tenant, json={"mode": "AUTOMATYCZNY"})
    assert r.status_code == 200 and r.json()["room"]["mode"] == "AUTOMATYCZNY"


def test_uc02_requires_manual_switch(client, operator):
    room = _room_by(client, operator, "L2", "Recepcja")
    r = client.post(f"{API}/rooms/{room['roomId']}/commands", headers=operator,
                    json={"target": "OŚWIETLENIE", "action": "USTAW", "value": 40})
    assert r.status_code == 409 and r.json()["error"]["code"] == "ROOM_IN_AUTO_MODE"
    r = client.post(f"{API}/rooms/{room['roomId']}/commands", headers=operator,
                    json={"target": "OŚWIETLENIE", "action": "USTAW", "value": 40, "switchToManual": True})
    assert r.status_code == 200, r.text
    assert r.json()["room"]["mode"] == "MANUALNY"


def test_uc07_validation_detects_overlap_and_activation(client, admin):
    floors = client.get(f"{API}/building", headers=admin).json()["floors"]
    fid = floors[0]["floorId"]
    # nachodzi na pok1 (0,0)-(7,7)
    r = client.post(f"{API}/floors/{fid}/rooms", headers=admin,
                    json={"name": "Test", "polygon": [[5, 5], [9, 5], [9, 6.5], [5, 6.5]]})
    assert r.status_code == 201
    rid = r.json()["roomId"]
    v = client.post(f"{API}/configuration/validate", headers=admin).json()
    assert not v["valid"] and any(e["code"] == "ROOM_OVERLAP" for e in v["errors"])
    r = client.post(f"{API}/configuration/activate", headers=admin)
    assert r.status_code == 422 and r.json()["error"]["code"] == "CONFIGURATION_INVALID"
    assert client.delete(f"{API}/rooms/{rid}", headers=admin).status_code == 204
    r = client.post(f"{API}/configuration/activate", headers=admin)
    assert r.status_code == 200, r.text


def test_uc12_add_device_and_test_connection(client, admin):
    floors = client.get(f"{API}/building", headers=admin).json()["floors"]
    fid = floors[1]["floorId"]
    r = client.post(f"{API}/devices", headers=admin, json={"floorId": fid, "kind": "TEMPERATURA", "x": 100, "y": 1})
    assert r.status_code == 422 and r.json()["error"]["code"] == "DEVICE_OUTSIDE_ROOM"
    r = client.post(f"{API}/devices", headers=admin, json={"floorId": fid, "kind": "TEMPERATURA", "x": 3, "y": 5})
    assert r.status_code == 201, r.text
    dev = r.json()
    assert dev["active"] is False and dev["connectionState"] == "NIESPRAWDZONE"
    assert client.post(f"{API}/configuration/activate", headers=admin).status_code == 200
    r = client.post(f"{API}/devices/{dev['deviceId']}/test", headers=admin)
    assert r.status_code == 200 and r.json()["connectionState"] == "AKTYWNE", r.text


def test_us3_channel_test(client, admin):
    contacts = client.get(f"{API}/contacts", headers=admin).json()
    addr = contacts[0]["addresses"][0]
    r = client.post(f"{API}/channels/{addr['channelId']}/test", headers=admin, json={"addressId": addr["addressId"]})
    assert r.status_code == 200 and r.json()["result"] == "WYSŁANO"
    st = client.get(f"{API}/sim/status", headers=admin).json()
    assert st["provider"]["outbox"][0]["text"].startswith("TEST – to nie jest alarm")
    ev = client.get(f"{API}/events", headers=admin, params={"type": "KONFIGURACJA", "q": "Test kanału"}).json()
    assert ev["total"] >= 1


def test_connection_loss_raises_alarm(client, admin):
    devs = client.get(f"{API}/devices", headers=admin, params={"kind": "DYM"}).json()
    dev = next(x for x in devs if x["active"] and x["connectionState"] == "AKTYWNE")
    assert client.put(f"{API}/devices/{dev['deviceId']}", headers=admin, json={"readPeriod": 1}).status_code == 200
    client.post(f"{API}/sim/device", headers=admin, json={"deviceId": dev["deviceId"], "offline": True})
    alarm = wait_for(lambda: next((a for a in client.get(f"{API}/alarms", headers=admin).json()
                                   if a["type"] == "UTRATA_ŁĄCZNOŚCI" and a["device"]["deviceId"] == dev["deviceId"]),
                                  None), timeout=15)
    client.post(f"{API}/sim/device", headers=admin, json={"deviceId": dev["deviceId"], "offline": False})
    client.put(f"{API}/devices/{dev['deviceId']}", headers=admin, json={"readPeriod": 15})
    assert alarm is not None
    others = [a for a in client.get(f"{API}/alarms", headers=admin).json() if a["type"] == "UTRATA_ŁĄCZNOŚCI"]
    assert len(others) == 1


def test_time_shift_does_not_age_devices(client, admin):
    client.post(f"{API}/sim/time", headers=admin, json={"offsetMin": 180})
    import time
    time.sleep(6)
    lost = [a for a in client.get(f"{API}/alarms", headers=admin).json() if a["type"] == "UTRATA_ŁĄCZNOŚCI"]
    client.post(f"{API}/sim/time", headers=admin, json={"offsetMin": 0})
    assert len(lost) <= 1
