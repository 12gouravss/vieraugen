from fastapi.testclient import TestClient

from api import create_app
from vieraugen.demo_data import Demo
from vieraugen.service import Service
from vieraugen.workflows import load_all


def test_automation_waits_for_approval():
    demo, flows = Demo(2), load_all()
    svc = Service(flows, {w: dict(records=demo.records[w], history=demo.history(w)) for w in flows})
    c = TestClient(create_app(svc, "k"))
    assert c.get("/workflows").status_code == 401
    c.headers["x-api-key"] = "k"
    made = c.post("/actions/supplier_payment", json=demo.bad("supplier_payment", "iban")).json()
    assert c.get(f"/actions/{made['id']}").json()["may_execute"] is False
    for who, state, go in (("Ana", "waiting_second", False), ("Ben", "approved", True)):
        r = c.post(f"/actions/{made['id']}/decision", json=dict(reviewer=who, approved=True, seconds=9))
        assert r.json()["status"] == state
        assert c.get(f"/actions/{made['id']}").json()["may_execute"] is go
    assert c.post("/actions/nope", json={}).status_code == 404
    assert c.get("/actions/nope").status_code == 404
