"""REST API. Any automation can ask for approval and is told the decision.

Two separate keys are needed, so an automation can never approve its own request:
  VIERAUGEN_KEY         for automations: submit and read
  VIERAUGEN_REVIEW_KEY  for review tools: queue and decisions
Optional: VIERAUGEN_CALLBACKS (allowed addresses, separated by commas), VIERAUGEN_SECRET (signs callbacks), VIERAUGEN_DB,
          VIERAUGEN_HOME (folder with your own workflows and data), LLM_API_KEY, LLM_BASE_URL, LLM_MODEL
"""
import asyncio
import os
import secrets
import threading
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request as HttpRequest
from pydantic import BaseModel, Field

from vieraugen import einvoice, reader
from vieraugen.callbacks import Sender, allowed
from vieraugen.service import DecisionError
from vieraugen.setup import open_service
from vieraugen.text_agent import Unavailable


class Request(BaseModel):
    item: dict
    callback_url: str | None = Field(None, max_length=2000)


class Decision(BaseModel):
    reviewer: str = Field(max_length=100)
    approved: bool
    seconds: float
    answer: str | None = None


def create_app(service=None, samples=None, key=None, review_key=None, origins=None, secret=None, sender=None):
    env = os.environ.get
    key, review_key = key or env("VIERAUGEN_KEY"), review_key or env("VIERAUGEN_REVIEW_KEY")
    if not key or not review_key or key == review_key:
        raise RuntimeError("Set VIERAUGEN_KEY and VIERAUGEN_REVIEW_KEY to two different values.")
    origins = origins if origins is not None else (env("VIERAUGEN_CALLBACKS") or "").split(",")
    secret = secret or env("VIERAUGEN_SECRET")
    if any(o.strip() for o in origins) and not secret:
        raise RuntimeError("Set VIERAUGEN_SECRET to sign callbacks.")
    if service is None:
        service, samples = open_service(env("VIERAUGEN_DB", "vieraugen.sqlite"))
    sender = sender or Sender(service.store, secret or "", origins)

    @asynccontextmanager
    async def life(_):
        threading.Thread(target=sender.run_forever, daemon=True).start()
        yield
        sender.stop.set()

    def needs(expected):
        def check(x_api_key: str = Header(default="")):
            if not secrets.compare_digest(x_api_key.encode(), expected.encode()):
                raise HTTPException(401, "Wrong or missing API key.")
        return [Depends(check)]

    app = FastAPI(title="VierAugen", version="2.0", lifespan=life)
    automation, reviewer = needs(key), needs(review_key)

    def find(item_id):
        try:
            return service.store.get(item_id)
        except KeyError as e:
            raise HTTPException(404, "Unknown action.") from e

    def view(row):
        return {"id": row["id"], "status": row["status"], "may_execute": row["status"] == "approved",
                "risk": (row["result"] or {}).get("risk"), "findings": [f["message"] for f in (row["result"] or {}).get("findings", [])]}

    @app.get("/health")
    def health():
        return {"ok": True}

    @app.get("/workflows", dependencies=automation)
    def workflows():
        return {w: {"name": v.wf["name"], "fields": v.wf["fields"]} for w, v in service.verifiers.items()}

    @app.get("/workflows/{workflow}/example", dependencies=automation)
    def example(workflow: str, mistake: bool = False):
        """A made-up request for trying things out."""
        if not samples or workflow not in samples:
            raise HTTPException(404, "No example for this workflow.")
        used = service.store.rows("SELECT COUNT(*) c FROM items WHERE workflow=?", workflow)[0]["c"]
        item = dict(samples[workflow][used % len(samples[workflow])])
        if mistake:
            item[{"supplier_payment": "iban", "customer_refund": "customer", "access_request": "employee"}[workflow]] = \
                "DE00 0000 0000 0000 0000 00" if workflow == "supplier_payment" else "Viktor Neumann"
        return item

    @app.post("/actions/{workflow}", status_code=202, dependencies=automation)
    def submit(workflow: str, r: Request, idempotency_key: str | None = Header(None, max_length=200)):
        if r.callback_url and not allowed(r.callback_url, origins):
            raise HTTPException(422, "This callback address is not on the allowed list.")
        if workflow not in service.verifiers:
            raise HTTPException(404, "Unknown workflow.")
        try:
            item_id = service.submit(workflow, r.item, callback_url=r.callback_url, request_key=idempotency_key)
        except DecisionError as e:
            raise HTTPException(409, str(e)) from e
        service.read_text(item_id)
        return view(service.store.get(item_id))

    @app.post("/einvoice", status_code=202, dependencies=automation)
    async def e_invoice(request: HttpRequest, idempotency_key: str | None = Header(None, max_length=200)):
        """Send an XRechnung, ZUGFeRD or normal PDF file as the raw request body. It is checked and put on the review desk.
        A normal PDF needs a language model (LLM settings)."""
        data = bytearray()
        async for part in request.stream():
            data += part
            if len(data) > einvoice.LIMIT:
                raise HTTPException(413, "The file is larger than 15 MB.")

        def work():
            try:
                inv = einvoice.read(bytes(data))
                item, found = einvoice.to_item(inv), einvoice.check(inv)
            except einvoice.NoMachineData:
                if not service.text_agent:
                    raise
                text = reader.text_of(bytes(data))
                out = reader.read_with_model(service.text_agent, text)
                item, found = reader.to_item(out, text), reader.findings(out, text)
            item_id = service.submit("e_invoice", item, request_key=idempotency_key, findings=found)
            service.read_text(item_id)
            return view(service.store.get(item_id))
        if "e_invoice" not in service.verifiers:
            raise HTTPException(404, "The workflow 'e_invoice' is not set up.")
        try:
            return await asyncio.to_thread(work)
        except einvoice.NotAnInvoice as e:
            raise HTTPException(422, str(e)) from e
        except Unavailable as e:
            raise HTTPException(503, "The language model cannot be reached. Please try again later.") from e
        except DecisionError as e:
            raise HTTPException(409, str(e)) from e

    @app.get("/actions/{item_id}", dependencies=automation)
    async def status(item_id: str, wait: int = Query(0, ge=0, le=30)):
        """Act only if may_execute is true. With ?wait=30 the answer is held back until a decision or 30 seconds have passed."""
        row = find(item_id)
        for _ in range(wait):
            if row["status"] in ("approved", "rejected"):
                break
            await asyncio.sleep(1)
            row = find(item_id)
        return view(row)

    @app.get("/review/queue", dependencies=reviewer)
    def queue(name: str = Query(max_length=100)):
        rows = [service.store.get(r["id"]) for r in service.queue(name)]
        out = []
        for row in rows:
            rule = service.rule_for(row["id"], name)
            q = service.question(row["id"]) if rule == "check_question" else None
            out.append({**view(row), "workflow": row["workflow"], "item": row["item"], "rule": rule,
                        "question": q and {"text": q["text"], "choices": q["choices"]}})
        return out

    @app.post("/review/{item_id}", dependencies=reviewer)
    def decide(item_id: str, d: Decision):
        find(item_id)
        try:
            return {"status": service.decide(item_id, d.reviewer, d.approved, d.seconds, d.answer)["status"]}
        except DecisionError as e:
            raise HTTPException(409, str(e)) from e

    @app.post("/review/attention-test/{workflow}", status_code=202, dependencies=reviewer)
    def attention_test(workflow: str, item: dict):
        """Put a wrong request into the queue on purpose. It can never be executed and shows whether reviewers still look closely."""
        try:
            return {"id": service.submit(workflow, item, is_test=True)}
        except DecisionError as e:
            raise HTTPException(404, str(e)) from e

    @app.post("/review/{item_id}/wrong-warning", dependencies=reviewer)
    def wrong_warning(item_id: str, reviewer: str = Query(max_length=100)):
        find(item_id)
        try:
            service.mark_wrong(item_id, reviewer)
        except DecisionError as e:
            raise HTTPException(409, str(e)) from e
        return {"ok": True}

    @app.get("/audit", dependencies=reviewer)
    def audit():
        return {"unchanged": service.store.audit_ok(),
                "entries": service.store.rows("SELECT at,item_id,event,detail FROM audit ORDER BY n DESC LIMIT 200")}

    return app


def __getattr__(name):      # lets 'uvicorn api:app' work without needing keys at import time
    if name == "app":
        return create_app()
    raise AttributeError(name)
