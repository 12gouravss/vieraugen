"""Start VierAugen with the demo company or with your own folder.

Your folder:
  workflows/NAME.yaml   what can be approved and what to check
  records/ID.csv        your trusted records, one row per order, customer or person (needed for checks against records)
  history/ID.csv        past amounts, at least 50 rows (optional, switches on the check for unusual amounts)
  policies/ID.md        your rules for the language model (optional)
"""
import csv
import os
from pathlib import Path

from .demo_data import Demo
from .service import Service
from .text_agent import TextAgent
from .verifier import number
from .workflows import WorkflowError, load_all


class CsvRecords:
    """Trusted records from a CSV file. The file is read again when it changes, so an export can simply replace it."""

    def __init__(self, path, workflow):
        self.path, self.key, self.stamp, self.rows = Path(path), workflow["reference"]["key"], None, {}
        self.lists = {c["ref_field"] for c in workflow["checks"] if c["type"] == "allowed"}
        self.needed = {self.key} | self.lists | {c["field"] for c in workflow["checks"] if c["type"] in ("equals", "max_over")}
        self.refresh()

    def refresh(self):
        stamp = self.path.stat().st_mtime_ns
        if stamp == self.stamp:
            return
        with open(self.path, newline="", encoding="utf-8-sig") as f:
            reader = csv.DictReader(f)
            missing = self.needed - set(reader.fieldnames or [])
            if missing:
                raise WorkflowError(f"{self.path.name}: missing column(s) {', '.join(sorted(missing))}.")
            rows = {}
            for row in reader:
                row = {k: v for k, v in row.items() if k}
                for name in self.lists:
                    row[name] = [v.strip() for v in (row[name] or "").split(";") if v.strip()]
                if row[self.key] in rows:
                    raise WorkflowError(f"{self.path.name}: '{row[self.key]}' appears twice.")
                rows[row[self.key]] = row
        self.rows, self.stamp = rows, stamp

    def get(self, key, default=None):
        self.refresh()
        return self.rows.get(key, default)


def read_history(path, workflow):
    spec = workflow["unusual"]
    with open(path, newline="", encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    out = []
    for n, row in enumerate(rows, 2):
        amount, hour = number(row.get(spec["amount"])), number(row.get(spec["hour"]))
        if amount is None or amount <= 0 or hour is None or not row.get(spec["group"]):
            raise WorkflowError(f"{Path(path).name}, line {n}: '{spec['group']}', '{spec['amount']}' and '{spec['hour']}' are needed.")
        out.append({spec["group"]: row[spec["group"]], spec["amount"]: amount, spec["hour"]: hour})
    return out


def from_folder(folder, path=None, text_agent=None):
    folder = Path(folder)
    flows, data = load_all(folder), {}
    if not flows:
        raise WorkflowError(f"No workflow found in {folder / 'workflows'}.")
    for wid, wf in flows.items():
        records, history = folder / "records" / f"{wid}.csv", folder / "history" / f"{wid}.csv"
        if wf.get("reference") and not records.exists():
            raise WorkflowError(f"'{wid}' compares with records, but records/{wid}.csv is missing.")
        data[wid] = dict(records=CsvRecords(records, wf) if wf.get("reference") else None,
                         history=read_history(history, wf) if wf.get("unusual") and history.exists() else None)
    if text_agent:
        text_agent.policies = folder / "policies"
    return Service(flows, data, path, text_agent=text_agent)


def build(path=None, text_agent=None, examples=40):
    """The made-up demo company. The API and the app build the same records, so they can share a database."""
    demo, flows = Demo(1), load_all()
    samples = {w: [demo.normal(w) for _ in range(examples)] for w in sorted(demo.KINDS)}
    data = {w: dict(records=demo.records[w], history=demo.history(w)) for w in sorted(flows)}
    return Service(flows, data, path, text_agent=text_agent), samples


def open_service(path, get=os.environ.get):
    agent, home = TextAgent.from_settings(get), get("VIERAUGEN_HOME")
    return (from_folder(home, path, agent), None) if home else build(path, agent)
