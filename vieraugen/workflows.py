"""Workflows are described in YAML, so a new automation needs no new Python code."""
import re
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
CHECKS = {
    "exists": [],
    "equals": ["field"],
    "max_over": ["field", "tolerance_pct"],
    "limit": ["field", "max"],
    "allowed": ["field", "ref_field"],
    "unique": ["fields"],
    "hidden_instruction": ["field"],
    "remembered": ["field", "group", "first_message"],
}
NEEDS_REFERENCE = {"exists", "equals", "max_over", "allowed"}


class WorkflowError(ValueError):
    pass


def parse(text):
    try:
        wf = yaml.safe_load(text)
    except yaml.YAMLError as e:
        raise WorkflowError(f"This is not valid YAML: {e}") from e
    if not isinstance(wf, dict):
        raise WorkflowError("A workflow must be a set of named settings.")
    for key in ("id", "name", "department", "action", "fields", "checks"):
        if not wf.get(key):
            raise WorkflowError(f"'{key}' is missing.")
    if not isinstance(wf["fields"], dict) or not isinstance(wf["checks"], list):
        raise WorkflowError("'fields' must be named settings and 'checks' must be a list.")
    known = set(wf["fields"])

    def need(name, where):
        if name not in known:
            raise WorkflowError(f"{where} uses the field '{name}', which is not in 'fields'.")

    for n, check in enumerate(wf["checks"], 1):
        kind = check.get("type") if isinstance(check, dict) else None
        if kind not in CHECKS:
            raise WorkflowError(f"Check {n}: unknown type '{kind}'. Use one of {', '.join(CHECKS)}.")
        for key in [*CHECKS[kind], "message"]:
            if key not in check:
                raise WorkflowError(f"Check {n} ({kind}): '{key}' is missing.")
        if check.get("severity") not in ("high", "medium"):
            raise WorkflowError(f"Check {n} ({kind}): severity must be high or medium.")
        if kind in NEEDS_REFERENCE and not wf.get("reference"):
            raise WorkflowError(f"Check {n} ({kind}) needs a 'reference' section.")
        for name in check.get("fields", [check["field"]] if "field" in check else []):
            need(name, f"Check {n}")
        if kind == "remembered":
            need(check["group"], f"Check {n}")
    if wf.get("reference"):
        need(wf["reference"].get("key"), "'reference'")
    if wf.get("text"):
        need(wf["text"], "'text'")
    if wf.get("high_value"):
        need(wf["high_value"].get("field"), "'high_value'")
    if wf.get("unusual"):
        for part in ("amount", "group", "hour"):
            need(wf["unusual"].get(part), "'unusual'")
    try:
        wf["action"].format(**{f: "x" for f in known})
        for check in wf["checks"]:
            check["message"].format(**{f: "x" for f in known})
            check.get("first_message", "").format(**{f: "x" for f in known})
    except (KeyError, IndexError, ValueError, AttributeError) as e:
        raise WorkflowError(f"A text refers to an unknown field: {e}") from e
    return wf


def load_all(folder=ROOT):
    found = {}
    for path in sorted((Path(folder) / "workflows").glob("*.y*ml")):
        try:
            wf = parse(path.read_text(encoding="utf-8"))
        except WorkflowError as e:
            raise WorkflowError(f"{path.name}: {e}") from e
        if not re.fullmatch(r"[a-z0-9_]+", str(wf["id"])):
            raise WorkflowError(f"{path.name}: 'id' may only contain small letters, digits and _.")
        if wf["id"] in found:
            raise WorkflowError(f"{path.name}: the id '{wf['id']}' is used twice.")
        found[wf["id"]] = wf
    return found
