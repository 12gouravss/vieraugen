import json

import httpx
import pytest
from fastapi.testclient import TestClient

import mcp_server
from api import create_app
from vieraugen.callbacks import Sender, allowed, sign
from vieraugen.setup import build

HOOK = "https://hooks.example.com"


@pytest.fixture
def parts():
    svc, samples = build(examples=8)
    got, answers = [], []

    def receive(request):
        got.append(request)
        return httpx.Response(answers.pop(0) if answers else 200)

    clock = type("C", (), {"now": 1000.0, "__call__": lambda s: s.now})()
    sender = Sender(svc.store, "s3cret", [HOOK], httpx.Client(transport=httpx.MockTransport(receive)), clock)
    app = create_app(svc, samples, "auto", "review", [HOOK], "s3cret", sender)
    c = TestClient(app)
    return c, svc, sender, got, answers, clock


AUTO, REVIEW = {"x-api-key": "auto"}, {"x-api-key": "review"}


def bad_payment(c):
    return c.get("/workflows/supplier_payment/example?mistake=true", headers=AUTO).json()


def test_full_round_with_callback(parts):
    c, _, sender, got, answers, clock = parts
    r = c.post("/actions/supplier_payment", headers=AUTO, json={"item": bad_payment(c), "callback_url": HOOK + "/x"})
    made = r.json()
    assert r.status_code == 202 and made["risk"] == "high" and not made["may_execute"]
    sender.deliver_due()
    assert not got                                  # nothing is sent before the decision
    for who, state in (("Ana", "waiting_second"), ("Ben", "approved")):
        assert made["id"] in [q["id"] for q in c.get(f"/review/queue?name={who}", headers=REVIEW).json()]
        d = c.post(f"/review/{made['id']}", headers=REVIEW, json=dict(reviewer=who, approved=True, seconds=9))
        assert d.json()["status"] == state
    answers += [500]
    sender.deliver_due()
    assert len(got) == 1
    sender.deliver_due()
    assert len(got) == 1                            # waits before trying again
    clock.now += 10
    sender.deliver_due()
    sender.deliver_due()
    assert len(got) == 2                            # delivered, so no third message
    assert json.loads(got[1].content) == {"id": made["id"], "status": "approved", "may_execute": True}
    h = got[1].headers
    assert h["x-vieraugen-signature"] == sign("s3cret", h["x-vieraugen-time"], got[1].content)
    assert c.get(f"/actions/{made['id']}?wait=5", headers=AUTO).json()["may_execute"] is True
    assert c.get("/audit", headers=REVIEW).json()["unchanged"] is True


def test_automation_cannot_approve_itself(parts):
    c, *_ = parts
    made = c.post("/actions/supplier_payment", headers=AUTO, json={"item": bad_payment(c)}).json()
    body = dict(reviewer="robot", approved=True, seconds=1)
    assert c.post(f"/review/{made['id']}", headers=AUTO, json=body).status_code == 401
    assert c.get("/review/queue?name=x", headers=AUTO).status_code == 401
    assert c.get("/workflows").status_code == 401
    with pytest.raises(RuntimeError):
        create_app(key="same", review_key="same")


def test_repeated_request_is_not_created_twice(parts):
    c, *_ = parts
    item, h = bad_payment(c), {**AUTO, "Idempotency-Key": "order-1"}
    a, b = (c.post("/actions/supplier_payment", headers=h, json={"item": item}).json()["id"] for _ in range(2))
    assert a == b
    assert c.post("/actions/supplier_payment", headers=h, json={"item": {**item, "amount": 1}}).status_code == 409


@pytest.mark.parametrize("url", ["http://hooks.example.com/x", "https://hooks.example.com.evil.com/", "https://evil.com/",
                                 "https://hooks.example.com@evil.com/", "https://hooks.example.com:8443/", "file:///etc/passwd",
                                 "https://user:pw@hooks.example.com/", "https://hooks.example.com:x/"])
def test_callback_addresses_are_limited(parts, url):
    c, *_ = parts
    assert not allowed(url, [HOOK])
    assert c.post("/actions/supplier_payment", headers=AUTO, json={"item": bad_payment(c), "callback_url": url}).status_code == 422


def test_unknown_things(parts):
    c, *_ = parts
    assert c.post("/actions/nope", headers=AUTO, json={"item": {}}).status_code == 404
    assert c.get("/actions/nope", headers=AUTO).status_code == 404
    assert c.post("/review/nope", headers=REVIEW, json=dict(reviewer="a", approved=True, seconds=1)).status_code == 404


def test_mcp_offers_no_approval_and_works(parts, monkeypatch):
    import asyncio

    from mcp import Client
    c, *_ = parts
    monkeypatch.setenv("VIERAUGEN_KEY", "auto")
    monkeypatch.setattr(mcp_server.httpx, "request", lambda m, url, timeout, **k: c.request(m, url.replace("http://localhost:8000", ""), **k))

    async def talk():
        async with Client(mcp_server.server) as m:
            names = {t.name for t in (await m.list_tools()).tools}
            res = await m.call_tool("request_approval", {"workflow": "supplier_payment", "item": bad_payment(c)})
            return names, res

    names, res = asyncio.run(talk())
    assert names == {"list_workflows", "request_approval", "approval_status"}
    assert "waiting" in res.content[0].text
