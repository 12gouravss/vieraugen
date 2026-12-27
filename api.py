"""REST API: any automation (n8n, SAP, a Python script, another AI agent) can ask for approval and wait for the answer.

Start with:  VIERAUGEN_KEY=choose-a-key uvicorn api:app
"""
import os
import secrets

from fastapi import Depends, FastAPI, Header, HTTPException
from pydantic import BaseModel

from vieraugen.demo_data import Demo
from vieraugen.service import DecisionError, Service
from vieraugen.workflows import load_all


class Decision(BaseModel):
    reviewer: str
    approved: bool
    seconds: float
    answer: str | None = None


def create_app(service=None, key=None):
    key = key or os.environ.get("VIERAUGEN_KEY")
    if not key:
        raise RuntimeError("Set VIERAUGEN_KEY before starting the API.")
    if service is None:
        demo, flows = Demo(), load_all()
        for w in flows:
            for _ in range(20):
                demo.normal(w)
        service = Service(flows, {w: dict(records=demo.records[w], history=demo.history(w)) for w in flows},
                          os.environ.get("VIERAUGEN_DB", "vieraugen.sqlite"))

    def check_key(x_api_key: str = Header(default="")):
        if not secrets.compare_digest(x_api_key.encode(), key.encode()):
            raise HTTPException(401, "Wrong or missing API key.")

    app = FastAPI(title="VierAugen", dependencies=[Depends(check_key)])

    @app.get("/workflows")
    def workflows():
        return {w: {"name": v.wf["name"], "fields": v.wf["fields"]} for w, v in service.verifiers.items()}

    @app.post("/actions/{workflow}", status_code=202)
    def submit(workflow: str, item: dict):
        try:
            return {"id": service.submit(workflow, item), "status": "waiting"}
        except DecisionError as e:
            raise HTTPException(404, str(e)) from e

    @app.get("/actions/{item_id}")
    def status(item_id: str):
        """The automation may act only when 'may_execute' is true."""
        try:
            row = service.store.get(item_id)
        except KeyError as e:
            raise HTTPException(404, "Unknown action.") from e
        return {"id": item_id, "status": row["status"], "may_execute": row["status"] == "approved",
                "risk": row["result"]["risk"], "findings": [f["message"] for f in row["result"]["findings"]]}

    @app.post("/actions/{item_id}/decision")
    def decide(item_id: str, d: Decision):
        try:
            out = service.decide(item_id, d.reviewer, d.approved, d.seconds, d.answer)
        except KeyError as e:
            raise HTTPException(404, "Unknown action.") from e
        except DecisionError as e:
            raise HTTPException(409, str(e)) from e
        return {"status": out["status"]}

    return app


def __getattr__(name):      # lets 'uvicorn api:app' work without needing a key at import time
    if name == "app":
        return create_app()
    raise AttributeError(name)
